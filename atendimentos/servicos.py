"""A agenda: prever sessões pela frequência e cadastrar o que aconteceu (ADR-060).

`agenda` guarda a regra e não conhece consulta; `atendimentos` guarda a consulta e é quem sabe cruzar uma com a
outra (regra 5 de dependência). Tudo aqui roda no escopo do psicólogo corrente.

- **Previsão é cálculo, não registro.** `sessoes_previstas` deriva as sessões da regra de frequência a cada
  chamada; nada é gravado até o psicólogo cadastrar.
- **Só o psicólogo cadastra** (ADR-052, ADR-060): presente, faltou sem avisar, cliente cancelou, profissional
  cancelou ou remarcada (ADR-065). Sessão prevista que passou sem cadastro é **pendente**, e é dada como
  confirmada até ele dizer o contrário.
- **Presença e falta só se cadastram depois** (ADR-131): dependem de a sessão ter acontecido. Remarcação e
  cancelamento são decisões da véspera e podem ser cadastrados antes — é como a remarcação acontece de verdade.
- **Colisão bloqueia** (ADR-024) entre consultas que ocupam o horário e entre regras de frequência. Sessão
  prevista não bloqueia cadastro: previsão não é registro.

E o fim do atendimento: o **desfecho** encerra a frequência, e **retomar** reabre (ADR-049, ADR-055).
"""

from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max, Q
from django.utils import timezone

from agenda import compromissos
from agenda.models import HorarioDisponivel, Pausa, Recorrencia
from agenda.pausas import dias_em_pausa
from atendimentos import google_sync
from atendimentos.models import DURACAO_MAXIMA, Consulta, Desfecho, HorarioOcupado
from core import contexto
from pacientes.models import Caso, CondicaoCobranca, Paciente

HORIZONTE_DE_CONFLITO_SEMANAS = 52
AVULSO = "AVULSO"  # não é valor de `Recorrencia`: é a ausência de regra (ADR-053)

# Primeira data que a busca de pendências considera. Qualquer regra começa depois dela; `Recorrencia.ocorrencias`
# parte da primeira sessão da regra, então a data antiga não custa iteração.
_DESDE_SEMPRE = date(2000, 1, 1)


def momento(dia: date, hora: time) -> datetime:
    return timezone.make_aware(datetime.combine(dia, hora))


def _psicologo():
    from contas.models import Psicologo

    return Psicologo.objects.get(pk=contexto.exigir())


def _sobrepoe(inicio_a: datetime, duracao_a: int, inicio_b: datetime, duracao_b: int) -> bool:
    return (inicio_a < inicio_b + timedelta(minutes=duracao_b)
            and inicio_b < inicio_a + timedelta(minutes=duracao_a))


# --- Previsão --------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class SessaoPrevista:
    """Uma sessão que a frequência prevê e que ainda não foi cadastrada. Não existe no banco."""

    regra: Recorrencia
    data: date

    @property
    def caso(self) -> Caso:
        return self.regra.caso

    @property
    def inicio(self) -> datetime:
        return momento(self.data, self.regra.hora)

    @property
    def duracao(self) -> int:
        return self.regra.duracao

    @property
    def fim(self) -> datetime:
        return self.inicio + timedelta(minutes=self.duracao)

    @property
    def data_iso(self) -> str:
        return self.data.isoformat()

    @property
    def modalidade(self) -> str:
        """Online ou presencial, pelo padrão do paciente (ADR-065)."""
        return modalidade_do_caso(self.caso)

    def pendente(self, agora: datetime | None = None) -> bool:
        """Já começou e ninguém cadastrou (ADR-052)."""
        return self.inicio <= (agora or timezone.now())


def sessoes_previstas(de: date, ate: date, *, caso: Caso | None = None) -> list[SessaoPrevista]:
    """As sessões que a frequência prevê entre `de` e `ate`, inclusive, e que ninguém cadastrou.

    Os dias de pausa (férias, ADR-157) não preveem nada: a sessão não some do banco porque nunca esteve lá.
    """
    regras = Recorrencia.objects.filter(inicio__lte=ate).filter(Q(fim__isnull=True) | Q(fim__gt=de))
    if caso is not None:
        regras = regras.filter(caso=caso)
    regras = list(regras.select_related("caso").prefetch_related("caso__pacientes"))
    cadastradas = set(
        Consulta.objects.filter(recorrencia__in=regras, data_prevista__gte=de, data_prevista__lte=ate)
        .values_list("recorrencia_id", "data_prevista")
    )
    em_pausa = dias_em_pausa(de, ate)
    previstas = [
        SessaoPrevista(regra, dia)
        for regra in regras
        for dia in regra.ocorrencias(de, ate)
        if (regra.pk, dia) not in cadastradas and dia not in em_pausa
    ]
    return sorted(previstas, key=lambda sessao: sessao.inicio)


@dataclass(frozen=True)
class SessaoRemarcada:
    """O destino de uma sessão remarcada (ADR-068): esperada naquele horário, ainda não cadastrada.

    Tem a mesma cara de `SessaoPrevista` para a tela poder tratar as duas juntas, mas não vem de uma
    frequência: vem da consulta que foi remarcada, e é ela que diz o horário, a duração e a modalidade.
    """

    origem: Consulta

    @property
    def caso(self) -> Caso:
        return self.origem.caso

    @property
    def inicio(self) -> datetime:
        return self.origem.remarcada_para

    @property
    def duracao(self) -> int:
        return self.origem.duracao

    @property
    def fim(self) -> datetime:
        return self.inicio + timedelta(minutes=self.duracao)

    @property
    def data(self) -> date:
        return timezone.localtime(self.inicio).date()

    @property
    def data_iso(self) -> str:
        return self.data.isoformat()

    @property
    def modalidade(self) -> str:
        return self.origem.modalidade

    def pendente(self, agora: datetime | None = None) -> bool:
        return self.inicio <= (agora or timezone.now())


def so_no_destino(consulta: Consulta) -> bool:
    """A remarcada com data nova aparece só no horário novo (ADR-158), em toda agenda: a aba, o painel e o resumo
    do dia por WhatsApp. Sem data nova, o horário velho é o único rastro e fica."""
    return consulta.estado == Consulta.Estado.REMARCADA and consulta.remarcada_para is not None


def sessoes_remarcadas(de: date, ate: date, *, caso: Caso | None = None) -> list[SessaoRemarcada]:
    """As sessões remarcadas **para** este período e que ainda não foram cadastradas."""
    consultas = (
        Consulta.objects.filter(estado=Consulta.Estado.REMARCADA,
                                remarcada_para__gte=momento(de, time.min),
                                remarcada_para__lt=momento(ate + timedelta(days=1), time.min))
        .select_related("caso").prefetch_related("caso__pacientes")
    )
    if caso is not None:
        consultas = consultas.filter(caso=caso)
    consultas = list(consultas)
    # A sessão nova, depois de cadastrada, deixa de ser espera: some daqui como a prevista some da previsão.
    cadastradas = set(
        Consulta.objects.filter(inicio__in=[c.remarcada_para for c in consultas])
        .values_list("caso_id", "inicio")
    )
    # A remarcada para dentro das férias é expectativa, como a prevista: a pausa a tira da agenda (ADR-157).
    em_pausa = dias_em_pausa(de, ate)
    esperadas = [SessaoRemarcada(c) for c in consultas
                 if (c.caso_id, c.remarcada_para) not in cadastradas and timezone.localtime(c.remarcada_para).date() not in em_pausa]
    return sorted(esperadas, key=lambda sessao: sessao.inicio)


def sessoes_pendentes(agora: datetime | None = None, *, caso: Caso | None = None,
                      esperadas: list | None = None) -> list[SessaoPrevista | SessaoRemarcada]:
    """O que já começou e ninguém cadastrou — pendência, nunca cadastro automático.

    São duas origens: a frequência, que prevê, e a remarcação, que marcou data nova (ADR-068). Quem já leu as duas
    num período que começa no início de tudo e passa de hoje (o Painel) entrega as `esperadas`; o que ainda não
    começou sai pelo mesmo filtro de sempre.
    """
    agora = agora or timezone.now()
    hoje = timezone.localdate(agora)
    if esperadas is None:
        esperadas = (sessoes_previstas(_DESDE_SEMPRE, hoje, caso=caso)
                     + sessoes_remarcadas(_DESDE_SEMPRE, hoje, caso=caso))
    return sorted([sessao for sessao in esperadas if sessao.pendente(agora)],
                  key=lambda sessao: sessao.inicio)


def agendadas_vencidas(agora: datetime | None = None, *, caso: Caso | None = None) -> list[Consulta]:
    """Sessões avulsas marcadas antes da hora cujo horário já passou e ninguém atualizou (ADR-139, ADR-142).

    Para o psicólogo são sessões **previstas**, iguais às da frequência; a diferença é só interna: a da frequência
    é cálculo, esta é uma consulta gravada (estado AGENDADA) porque a avulsa não tem regra que a preveja. Passado o
    horário sem virar presente/falta/cancelada, ela pede atualização — a mesma pendência da prevista que passou.
    """
    agora = agora or timezone.now()
    consultas = (Consulta.objects.filter(estado=Consulta.Estado.AGENDADA, inicio__lte=agora)
                 .select_related("caso").prefetch_related("caso__pacientes"))
    if caso is not None:
        consultas = consultas.filter(caso=caso)
    return list(consultas.order_by("inicio"))


# --- Calendário (ADR-073) ------------------------------------------------------------------------------------

PREVISTA = "PREVISTA"  # o "filtro de situação" das sessões esperadas, que não têm situação ainda


@dataclass(frozen=True)
class HorarioLivre:
    """Uma faixa da grade de horários em que ninguém está. Só existe onde há horário cadastrado (ADR-073)."""

    inicio: datetime
    duracao: int

    @property
    def fim(self) -> datetime:
        return self.inicio + timedelta(minutes=self.duracao)


def horarios_livres(dia: date, ocupados: list, blocos, duracao: int) -> list[HorarioLivre]:
    """Da grade do dia, as faixas de uma sessão em que ninguém está — de hora em hora, como na planilha.

    `ocupados` são os itens do dia que seguram o horário: consulta que ocupa (ADR-024) e sessão esperada.
    Consulta cancelada ou remarcada não segura — o horário dela está livre de novo.
    """
    livres = []
    for bloco in blocos:
        inicio, fim = momento(dia, bloco.inicio), momento(dia, bloco.fim)
        while inicio + timedelta(minutes=duracao) <= fim:
            if not any(_sobrepoe(inicio, duracao, item.inicio, item.duracao) for item in ocupados):
                livres.append(HorarioLivre(inicio, duracao))
            inicio += timedelta(hours=1)
    return livres


def hora_curta(instante: datetime) -> str:
    """`14h`, `8h30` — o jeito da planilha, sem os zeros que não dizem nada.

    Minúsculo desde a ADR-108: a caixa alta do cartão da agenda era do CSS da direção técnica anterior, e este
    `h` maiúsculo era o único pedaço que vinha do Python. Sem ela, um `H` solto destoava do resto da linha.
    """
    local = timezone.localtime(instante)
    return f"{local.hour}h" + (f"{local.minute:02d}" if local.minute else "")


@dataclass
class DiaDoCalendario:
    """Uma coluna do calendário: os cartões do dia em ordem de horário, cada um `(tipo, item, hora)`."""

    dia: date
    cartoes: list
    pausa: Pausa | None = None  # ADR-157: o dia cai nas férias — a coluna diz isso e não oferece horário livre
    # ADR-160: o de dia inteiro do Google (feriado, viagem, aniversário) vai no alto do dia, fora da ordem por hora.
    dia_inteiro: list = field(default_factory=list)
    # O que está em conflito com o Google: a sessão e o compromisso, os dois marcados até um deles sair (decisão 2).
    # Calculado a cada vez; nada disso é guardado. A tela pergunta `item in dia.em_conflito`.
    em_conflito: list = field(default_factory=list)

    @property
    def sessoes(self) -> list:
        """Só atendimento. Fora o horário livre, fica de fora o **compromisso** (ADR-122) e o do Google (ADR-160):
        ocupam a agenda, mas não são sessão, e contá-los estragaria a taxa de online, a presença e o faturamento."""
        return [item for tipo, item, _ in self.cartoes if tipo not in ("livre", "compromisso", "google")]

    @property
    def compromissos(self) -> list:
        return [item for tipo, item, _ in self.cartoes if tipo == "compromisso"]

    @property
    def visiveis(self) -> list:
        """Os cartões que a visão de mês realmente desenha — tudo menos o horário livre.

        Devolve as triplas inteiras, e não só o item, porque é sobre elas que o laço do mês roda. Antes ele
        percorria `cartoes` e pulava os livres por dentro do laço: o contador continuava subindo, e num dia com
        quatro horários livres a primeira sessão de verdade já caía no "+1" e sumia da tela.
        """
        return [cartao for cartao in self.cartoes if cartao[0] != "livre"]

    @property
    def vazio(self) -> bool:
        return not (self.cartoes or self.dia_inteiro)


# O que, num dia, pode bater com um compromisso do Google: a sessão (cadastrada que ocupa, prevista, remarcada) e o
# compromisso fora da clínica. O livre não: ele some sozinho onde o Google ocupa.
_PODE_CONFLITAR = ("consulta", "prevista", "remarcada", "compromisso")


def _conflitos(cartoes: list) -> list:
    do_google = [item for tipo, item, _ in cartoes if tipo == "google" and item.ocupa_horario]
    marcados = []
    for tipo, item, _ in cartoes:
        if tipo not in _PODE_CONFLITAR or (tipo == "consulta" and not item.ocupa_horario):
            continue
        for google in do_google:
            if google.sobrepoe(item.inicio, item.duracao):
                marcados += [x for x in (item, google) if x not in marcados]
    return marcados


def calendario(de: date, ate: date, *, situacao: str = "", duracao: int = 50,
               do_google: list = ()) -> list[DiaDoCalendario]:
    """Um dia por data entre `de` e `ate`: sessões cadastradas, esperadas e, sem filtro, os horários livres.

    Com filtro de situação a tela responde "onde estão as faltas?" — nem previsão nem horário livre cabem
    nessa pergunta. `PREVISTA` é o filtro das esperadas. `do_google` são os compromissos da agenda pessoal
    (`agenda.google_leitura`), lidos por quem chama: a leitura pode falhar, e o recado é da tela.
    """
    achadas = (
        Consulta.objects.filter(inicio__gte=momento(de, time.min),
                                inicio__lt=momento(ate + timedelta(days=1), time.min))
        .select_related("caso", "recorrencia").prefetch_related("caso__pacientes")
    )
    # ADR-142: a avulsa marcada antes da hora (AGENDADA) é uma prevista como a da frequência, e o filtro "Previstas"
    # traz as duas. Antes ele trazia só as da frequência, e o estado aparecia de novo no menu como "Prevista".
    if situacao == PREVISTA:
        achadas = achadas.filter(estado=Consulta.Estado.AGENDADA)
    elif situacao:
        achadas = achadas.filter(estado=situacao)
    consultas = list(achadas)
    # ADR-158: a remarcada com data nova aparece só no destino. Dois cartões da mesma sessão, um no horário
    # velho e outro no novo, faziam a psicóloga ver duas sessões na semana. Sem data nova, o horário velho é
    # o único rastro e fica. O filtro "Remarcada" pergunta justamente pelas originais e as mostra.
    if situacao != Consulta.Estado.REMARCADA:
        consultas = [c for c in consultas if not so_no_destino(c)]
    esperadas = []
    if situacao in ("", PREVISTA):
        esperadas = ([("prevista", s) for s in sessoes_previstas(de, ate)]
                     + [("remarcada", s) for s in sessoes_remarcadas(de, ate)])
    # ADR-122: compromisso fora da clínica aparece quando não há filtro de situação — ele não tem situação,
    # e devolvê-lo numa busca por "faltas" seria ruído.
    fora_da_clinica = [("compromisso", c) for c in compromissos.do_periodo(de, ate)] if not situacao else []
    # ADR-160: o do Google entra como o compromisso, só sem filtro de situação — ele também não tem situação.
    do_google = list(do_google) if not situacao else []
    google = [("google", c) for c in do_google if not c.dia_inteiro]
    itens = [("consulta", c) for c in consultas] + esperadas + fora_da_clinica + google

    blocos_por_dia: dict[int, list] = {}
    if not situacao:
        for bloco in HorarioDisponivel.objects.all():
            blocos_por_dia.setdefault(bloco.dia_semana, []).append(bloco)

    pausas = list(Pausa.objects.filter(inicio__lte=ate, fim__gte=de))
    dias = []
    for n in range((ate - de).days + 1):
        dia = de + timedelta(days=n)
        pausa = next((p for p in pausas if p.contem(dia)), None)
        do_dia = [par for par in itens if timezone.localtime(par[1].inicio).date() == dia]
        ocupados = [item for tipo, item in do_dia if tipo not in ("consulta", "google") or item.ocupa_horario]
        # Nas férias não há horário livre a oferecer: a grade continua declarada, mas ninguém atende.
        livres = [] if pausa else horarios_livres(dia, ocupados, blocos_por_dia.get(dia.weekday(), []), duracao)
        cartoes = [(tipo, item, hora_curta(item.inicio)) for tipo, item in do_dia]
        cartoes += [("livre", livre, hora_curta(livre.inicio)) for livre in livres]
        cartoes = sorted(cartoes, key=lambda cartao: cartao[1].inicio)
        dia_inteiro = [c for c in do_google if c.dia_inteiro and c.cobre(dia)]
        dias.append(DiaDoCalendario(dia, cartoes, pausa, dia_inteiro, _conflitos(cartoes)))
    return dias


# --- Frequência ------------------------------------------------------------------------------------------------

def _conflito_da_regra(nova: Recorrencia) -> str | None:
    """Confere a regra nova contra as outras regras em vigor. Consulta cadastrada é passado e não conflita."""
    datas = nova.ocorrencias(nova.inicio, nova.inicio + timedelta(weeks=HORIZONTE_DE_CONFLITO_SEMANAS))
    outras = (
        Recorrencia.objects.exclude(pk=nova.pk)
        .filter(dia_semana=nova.dia_semana)
        .filter(Q(fim__isnull=True) | Q(fim__gt=nova.inicio))
        .select_related("caso")
    )
    for outra in outras:
        for dia in datas:
            if outra.ocorre_em(dia) and _sobrepoe(
                momento(dia, nova.hora), nova.duracao, momento(dia, outra.hora), outra.duracao
            ):
                return (f"Horário ocupado: {outra.caso} tem sessão {outra.get_frequencia_display().lower()} "
                        f"às {outra.hora:%H:%M}. A primeira coincidência seria em {dia:%d/%m/%Y}.")
    # ADR-168: a sessão marcada antes da hora também ocupa. Sem isto, a frequência nova passava por cima dela.
    if datas:
        marcadas = (Consulta.objects.filter(estado=Consulta.Estado.AGENDADA,
                                            inicio__gte=momento(min(datas), time.min),
                                            inicio__lt=momento(max(datas) + timedelta(days=1), time.min))
                    .select_related("caso"))
        for marcada in marcadas:
            dia = timezone.localtime(marcada.inicio).date()
            if dia in datas and _sobrepoe(momento(dia, nova.hora), nova.duracao, marcada.inicio, marcada.duracao):
                return (f"Horário ocupado: {marcada.caso} tem sessão marcada às "
                        f"{timezone.localtime(marcada.inicio):%H:%M} de {dia:%d/%m/%Y}. Escolha outro horário ou tire "
                        "essa sessão da agenda antes.")
    return None


def _encerrar(regra: Recorrencia, a_partir_de: date, *, descartar_pendentes: bool = False) -> None:
    """Fecha a regra numa data. Previsão não é registro: nada além da regra muda, e o que foi cadastrado fica.

    Com `descartar_pendentes` (ADR-147), a regra termina logo **depois da última sessão cadastrada**, e não em
    `a_partir_de`: as sessões que ela só previa — e que o psicólogo nunca cadastrou — somem da pendência, porque o
    horário mudou e elas não aconteceram. É o caso de trocar o dia/horário (ou as semanas do quinzenal) e a sessão
    do horário antigo continuar aparecendo. Nenhum registro é criado; o que foi cadastrado continua válido, porque
    só se descarta o rabo **não cadastrado** depois da última sessão real."""
    corte = a_partir_de
    if descartar_pendentes:
        # Só conta o cadastrado antes da troca. Um cancelamento ou remarcação lançado para depois (ADR-131) não
        # é "a última sessão real" e escondia as pendentes de antes dele.
        ultima = regra.consultas.filter(data_prevista__lt=a_partir_de).aggregate(fim=Max("data_prevista"))["fim"]
        corte = min(a_partir_de, ultima + timedelta(days=1)) if ultima else regra.inicio
    if regra.inicio >= corte and not regra.consultas.exists():
        regra.delete()  # nunca chegou a valer e não deixou rastro
        return
    regra.fim = max(corte, regra.inicio)
    regra.save()


def pendentes_descartaveis(caso: Caso, hoje: date | None = None) -> list[SessaoPrevista]:
    """As sessões que a regra aberta só previu (passadas, sem cadastro) depois da última sessão cadastrada.

    São exatamente as que o descarte da troca de horário (ADR-147) remove — devolvidas para a tela mostrar ao
    psicólogo conferir antes de confirmar. Vazio quando não há regra aberta ou nada ficou pendente nela."""
    regra = caso.regra_aberta()
    if regra is None:
        return []
    hoje = hoje or timezone.localdate()
    ultima = regra.consultas.filter(data_prevista__lte=hoje).aggregate(fim=Max("data_prevista"))["fim"]
    de = (ultima + timedelta(days=1)) if ultima else regra.inicio
    return [SessaoPrevista(regra, dia) for dia in regra.ocorrencias(de, hoje)]


def _recusar_encerrado(caso: Caso) -> None:
    desfecho = caso.desfecho_aberto()
    if desfecho is not None:
        raise ValidationError(
            f"Este atendimento está encerrado ({desfecho.get_tipo_display().lower()} em {desfecho.data:%d/%m/%Y}). "
            "Retome-o antes de definir a frequência.")


@transaction.atomic
def definir_frequencia(
    caso: Caso,
    *,
    frequencia: str,
    dia_semana: int | None = None,
    hora: time | None = None,
    duracao: int | None = None,
    a_partir_de: date | None = None,
    hoje: date | None = None,
    primeira_sessao: date | None = None,
    semanas_do_mes: str = "",
    descartar_pendentes_anteriores: bool = False,
) -> Recorrencia | None:
    """Semanal, quinzenal ou avulso (ADR-053). Vale "desta data em diante" (ADR-022).

    Avulso não cria regra: encerra a vigente e deixa de prever sessões. Se a regra nova colidir com outra, nada é
    gravado — nem o encerramento da anterior.

    `primeira_sessao` é a data que o psicólogo informou no cadastro do paciente (ADR-120). Ela só é guardada
    quando **não** cai no dia da semana escolhido: caindo, a própria série semanal já a prevê, e gravá-la seria
    uma segunda fonte da verdade para o mesmo dia.
    """
    _recusar_encerrado(caso)
    hoje = hoje or timezone.localdate()
    a_partir_de = a_partir_de or hoje
    if a_partir_de < hoje:
        raise ValidationError("A mudança vale de hoje em diante. O passado não é reescrito.")

    atual = caso.regra_aberta()
    if atual is not None:
        _encerrar(atual, a_partir_de, descartar_pendentes=descartar_pendentes_anteriores)
    if frequencia == AVULSO:
        return None
    if dia_semana is None or hora is None:
        raise ValidationError("Semanal e quinzenal precisam de dia da semana e horário.")

    # ADR-120: guardada só quando é exceção de verdade — dentro da vigência e fora do dia da semana escolhido.
    # Caindo no dia certo, a série semanal já a prevê, e gravá-la criaria duas fontes para a mesma sessão.
    excecao = (primeira_sessao
               if primeira_sessao is not None
               and primeira_sessao >= a_partir_de
               and primeira_sessao.weekday() != dia_semana
               else None)
    nova = Recorrencia.objects.create(
        caso=caso, frequencia=frequencia, dia_semana=dia_semana, hora=hora,
        duracao=duracao or _psicologo().duracao_sessao, inicio=a_partir_de,
        primeira_sessao_em=excecao, semanas_do_mes=semanas_do_mes or "",
    )
    conflito = _conflito_da_regra(nova)
    if conflito:
        raise ValidationError(conflito)
    return nova


# --- Cadastro --------------------------------------------------------------------------------------------------

def _recusar_se_tem_pagamento(consulta: Consulta, acao: str) -> None:
    """Consulta com pagamento não deixa de ser cobrada (ADR-063): seria dinheiro recebido por sessão nenhuma.

    Nome reverso `pagamentos`, sem importar `financeiro`, que depende deste app (regra 5 de dependência).
    """
    if consulta.pk and consulta.pagamentos.exists():
        raise ValidationError(f"Esta sessão tem pagamento registrado. Exclua o pagamento antes de {acao}.")


def _recusar_se_tem_prontuario(consulta: Consulta, acao: str) -> None:
    """Sessão com prontuário aconteceu, e o prontuário tem guarda obrigatória (ADR-064).

    Nome reverso `prontuarios`, sem importar o app, que depende deste (regra 6 de dependência).
    """
    if consulta.pk and consulta.prontuarios.exists():
        raise ValidationError(f"Esta sessão tem prontuário. Não é possível {acao}.")


def _exigir_situacao(estado: str) -> None:
    if estado not in Consulta.Estado.values:
        raise ValidationError(
            "Escolha o que aconteceu: presente, faltou sem avisar, cliente cancelou, profissional cancelou "
            "ou remarcada.")


def _cobranca(estado: str, cobrada: bool | None) -> bool:
    """A cobrança decorre da situação (ADR-065). Só o cancelamento pelo cliente admite escolha."""
    _exigir_situacao(estado)
    if cobrada is None or estado not in Consulta.ESCOLHE_SE_COBRA:
        return Consulta.COBRA_POR_PADRAO[estado]
    return cobrada


def _remarcacao(estado: str, remarcada_para: datetime | None) -> datetime | None:
    """A data nova só existe na remarcada (ADR-068). Corrigir a situação para outra coisa a apaga."""
    return remarcada_para if estado == Consulta.Estado.REMARCADA else None


def _valor_da_sessao(estado: str, cobrada: bool | None, valor: Decimal | None) -> Decimal | None:
    """O valor **desta** sessão (ADR-070). Sessão que não entra na cobrança não tem valor nenhum.

    A exceção é a marcada antes da hora (AGENDADA): ainda não cobra, mas o valor combinado para ela fica guardado
    para quando ela acontecer. Antes ele se perdia, e a psicóloga tinha de digitá-lo de novo ao cadastrar."""
    if estado == Consulta.Estado.AGENDADA:
        return valor
    return valor if _cobranca(estado, cobrada) else None


def modalidade_do_caso(caso: Caso) -> str:
    """O padrão do paciente (ADR-065). No casal, o do primeiro participante."""
    participante = caso.pacientes.first()
    return participante.modalidade if participante else Paciente.Modalidade.PRESENCIAL


def _recusar_prevista_que_passou(estado: str, inicio: datetime, agora: datetime | None) -> None:
    """Prevista é a sessão que ainda vai acontecer (ADR-139, ADR-142). Depois do horário, o que se cadastra é como
    foi. Na tela o JavaScript já tira essa escolha; sem ele, a sessão voltava a ser gravada como prevista e
    continuava pendente."""
    if estado == Consulta.Estado.AGENDADA and inicio <= (agora or timezone.now()):
        raise ValidationError("Esta sessão já passou. Escolha como ela foi.")


def _recusar_sobre_prevista(caso: Caso, inicio: datetime, duracao: int, *, origem: Consulta | None = None) -> None:
    """Marcar uma sessão por cima de outra que a frequência ou uma remarcação prevê (ADR-168). A gravada já era
    recusada pelo modelo; a prevista é cálculo e passava sem aviso, e no dia o cadastro dela era recusado. A sessão
    nova de uma remarcação passa: ela **é** a sessão prevista naquele horário."""
    dia = timezone.localdate(inicio)
    for sessao in sessoes_previstas(dia, dia) + sessoes_remarcadas(dia, dia):
        if isinstance(sessao, SessaoRemarcada) and (
                (sessao.caso.pk == caso.pk and sessao.inicio == inicio)
                or (origem is not None and sessao.origem.pk == origem.pk)):
            continue
        if _sobrepoe(inicio, duracao, sessao.inicio, sessao.duracao):
            local = timezone.localtime(sessao.inicio)
            raise HorarioOcupado(
                f"Horário ocupado: {sessao.caso} tem sessão prevista às {local:%H:%M} de {local:%d/%m}. Escolha outro "
                "horário ou, se essa sessão não vai acontecer, cadastre-a como cancelada ou remarcada antes.",
                prevista=sessao)


def _recusar_destino_ocupado(consulta: Consulta) -> None:
    """O horário novo de uma remarcação também é uma sessão marcada (ADR-168): não pode cair sobre outra."""
    if consulta.estado != Consulta.Estado.REMARCADA or consulta.remarcada_para is None:
        return
    destino = consulta.remarcada_para
    fim = destino + timedelta(minutes=consulta.duracao)
    for outra in (Consulta.objects.exclude(pk=consulta.pk).filter(estado__in=Consulta.OCUPAM_O_HORARIO,
                                                                 inicio__lt=fim,
                                                                 inicio__gt=destino - timedelta(minutes=DURACAO_MAXIMA))
                  .select_related("caso")):
        if outra.fim > destino and not (outra.caso_id == consulta.caso_id and outra.inicio == destino):
            local = timezone.localtime(outra.inicio)
            raise HorarioOcupado(
                f"O horário novo está ocupado: já existe sessão de {outra.caso} às {local:%H:%M} de {local:%d/%m}. "
                "Escolha outro horário ou tire essa sessão da agenda antes.", consulta=outra)
    _recusar_sobre_prevista(consulta.caso, destino, consulta.duracao, origem=consulta if consulta.pk else None)


def _cadastrar(consulta: Consulta, agora: datetime | None) -> Consulta:
    _exigir_situacao(consulta.estado)
    if consulta.estado == Consulta.Estado.AGENDADA and consulta.recorrencia_id is None:
        _recusar_sobre_prevista(consulta.caso, consulta.inicio, consulta.duracao)
    _recusar_destino_ocupado(consulta)
    _recusar_prevista_que_passou(consulta.estado, consulta.inicio, agora)
    # ADR-131: remarcação e cancelamento podem ser cadastrados antes da sessão — são decisões da véspera.
    # Presença e falta, não: dependem de a sessão ter acontecido.
    if (consulta.estado in Consulta.EXIGEM_TER_ACONTECIDO
            and consulta.inicio > (agora or timezone.now())):
        raise ValidationError(
            "Presença e falta só se cadastram depois da sessão, e ela ainda não começou. "
            "Uma sessão que ainda vai acontecer fica como prevista; para uma remarcação ou um "
            "cancelamento combinados antes, escolha essa situação.")
    consulta.save()
    google_sync.ao_salvar(consulta)  # E8: projeta no Google depois do commit (best-effort)
    return consulta


@transaction.atomic
def cadastrar_prevista(
    regra: Recorrencia,
    data: date,
    *,
    estado: str,
    hora: time | None = None,
    duracao: int | None = None,
    modalidade: str | None = None,
    cobrada: bool | None = None,
    valor: Decimal | None = None,
    remarcada_para: datetime | None = None,
    agora: datetime | None = None,
) -> Consulta:
    """Cadastra uma sessão da frequência — é o que a tira da pendência.

    Continua possível depois do desfecho: a pendência de antes do encerramento não some com ele (ADR-055).
    """
    if not regra.ocorre_em(data):
        raise ValidationError("Esta data não é uma sessão prevista pela frequência.")
    if regra.consultas.filter(data_prevista=data).exists():
        raise ValidationError("Esta sessão já foi cadastrada.")
    consulta = Consulta(caso=regra.caso, recorrencia=regra, data_prevista=data, estado=estado,
                        inicio=momento(data, hora or regra.hora), duracao=duracao or regra.duracao,
                        cobrada=_cobranca(estado, cobrada),
                        modalidade=modalidade or modalidade_do_caso(regra.caso),
                        valor=_valor_da_sessao(estado, cobrada, valor),
                        remarcada_para=_remarcacao(estado, remarcada_para))
    return _cadastrar(consulta, agora)


@transaction.atomic
def cadastrar_avulsa(
    caso: Caso,
    *,
    estado: str,
    inicio: datetime,
    duracao: int | None = None,
    modalidade: str | None = None,
    cobrada: bool | None = None,
    valor: Decimal | None = None,
    remarcada_para: datetime | None = None,
    agora: datetime | None = None,
) -> Consulta:
    """Consulta fora da frequência: do paciente avulso, uma sessão extra, ou a remarcada que aconteceu."""
    desfecho = caso.desfecho_aberto()
    if desfecho is not None and timezone.localtime(inicio).date() > desfecho.data:
        raise ValidationError(
            f"Este atendimento está encerrado desde {desfecho.data:%d/%m/%Y}. "
            "Retome-o antes de cadastrar sessões depois dessa data.")
    consulta = Consulta(caso=caso, estado=estado, inicio=inicio,
                        duracao=duracao or _psicologo().duracao_sessao,
                        cobrada=_cobranca(estado, cobrada), modalidade=modalidade or modalidade_do_caso(caso),
                        valor=_valor_da_sessao(estado, cobrada, valor),
                        remarcada_para=_remarcacao(estado, remarcada_para))
    return _cadastrar(consulta, agora)


@transaction.atomic
def alterar_situacao(consulta: Consulta, estado: str, *, cobrada: bool | None = None,
                    modalidade: str | None = None, valor: Decimal | None = None,
                    remarcada_para: datetime | None = None) -> Consulta:
    """Corrige o que foi cadastrado. A data não muda: para isso, exclui-se o cadastro e cadastra-se de novo."""
    cobra = _cobranca(estado, cobrada)
    _recusar_prevista_que_passou(estado, consulta.inicio, None)
    if estado != Consulta.Estado.REALIZADA:
        _recusar_se_tem_prontuario(consulta, "mudar a situação")
    if not cobra:
        _recusar_se_tem_pagamento(consulta, "deixar de cobrá-la")
    consulta.estado = estado
    consulta.cobrada = cobra
    consulta.valor = _valor_da_sessao(estado, cobrada, valor)
    novo_destino = _remarcacao(estado, remarcada_para or consulta.remarcada_para)
    mudou_destino = novo_destino is not None and novo_destino != consulta.remarcada_para
    consulta.remarcada_para = novo_destino
    if mudou_destino:
        _recusar_destino_ocupado(consulta)
    if modalidade:
        consulta.modalidade = modalidade
    consulta.save()
    google_sync.ao_salvar(consulta)  # E8: cancelar/remarcar tira do Google; voltar a AGENDADA recoloca
    return consulta


@transaction.atomic
def excluir_consulta(consulta: Consulta) -> None:
    """Cadastro feito por engano. Se era da frequência, a sessão volta a ser pendente."""
    _recusar_se_tem_prontuario(consulta, "excluir o cadastro")
    _recusar_se_tem_pagamento(consulta, "excluir o cadastro")
    google_sync.ao_excluir(consulta)  # E8: captura o evento antes do CASCADE e o apaga do Google após o commit
    consulta.delete()


# --- Fim do atendimento ----------------------------------------------------------------------------------------

def marcadas_depois_do_encerramento(caso: Caso, data: date, agora: datetime | None = None) -> list[Consulta]:
    """As sessões marcadas para depois do encerramento: a avulsa marcada antes da hora (AGENDADA) e o horário novo
    de uma remarcada. A frequência termina sozinha com o desfecho; estas são gravadas e não terminavam, e a sessão
    seguia na agenda, no Google e no lembrete ao paciente (decisão da Flávia, 2026-12-18). Só o que ainda não começou
    e cai depois do dia do encerramento: o que já passou fica."""
    desde = max(agora or timezone.now(), momento(data + timedelta(days=1), time.min))
    return list(Consulta.objects.filter(
        Q(estado=Consulta.Estado.AGENDADA, inicio__gte=desde)
        | Q(estado=Consulta.Estado.REMARCADA, remarcada_para__gte=desde), caso=caso).order_by("inicio"))


def _tirar_marcadas(consultas: list[Consulta]) -> None:
    for consulta in consultas:
        if consulta.estado == Consulta.Estado.AGENDADA:
            excluir_consulta(consulta)
        else:
            # A remarcação continua no histórico; só o horário novo, que não vai acontecer, deixa de ser esperado.
            consulta.remarcada_para = None
            consulta.save()
            google_sync.ao_salvar(consulta)


@transaction.atomic
def registrar_desfecho(
    caso: Caso,
    *,
    tipo: str,
    iniciativa: str = "",
    motivo: str = "",
    data: date | None = None,
    agora: datetime | None = None,
) -> Desfecho:
    """Encerra o atendimento (ADR-049, ADR-055).

    A frequência termina hoje e nenhuma sessão nova é prevista; as marcadas para depois saem da agenda
    (`marcadas_depois_do_encerramento`). **O passado fica**: o que foi cadastrado e o que
    ficou pendente — o desfecho não cadastra nada no lugar do psicólogo (ADR-052).

    Na desistência e na interrupção a iniciativa decorre do tipo; em alta e encaminhamento, é informada.
    """
    agora = agora or timezone.now()
    hoje = timezone.localdate(agora)
    data = data or hoje
    if data > hoje:
        raise ValidationError("A data do encerramento não pode estar no futuro. Ele se registra quando acontece.")
    if caso.desfecho_aberto() is not None:
        raise ValidationError("Este atendimento já está encerrado.")

    desfecho = Desfecho.objects.create(
        caso=caso, tipo=tipo, iniciativa=iniciativa or Desfecho.INICIATIVA_DO_TIPO.get(tipo, ""),
        motivo=motivo, data=data)
    _tirar_marcadas(marcadas_depois_do_encerramento(caso, data, agora))

    for regra in caso.recorrencias.filter(Q(fim__isnull=True) | Q(fim__gt=hoje)):
        if regra.inicio > hoje and not regra.consultas.exists():
            regra.delete()  # nunca chegou a valer
        else:
            regra.fim = max(hoje, regra.inicio)
            regra.save()
    return desfecho


@transaction.atomic
def retomar(caso: Caso, *, hoje: date | None = None) -> Desfecho:
    """O paciente voltou: reabre **o mesmo** atendimento (ADR-055). A frequência nova é definida em seguida."""
    hoje = hoje or timezone.localdate()
    desfecho = caso.desfecho_aberto()
    if desfecho is None:
        raise ValidationError("Este atendimento não está encerrado.")
    desfecho.retomado_em = max(hoje, desfecho.data)
    desfecho.save(update_fields=["retomado_em"])
    return desfecho


# --- Pausa: férias e folgas (ADR-157) ---------------------------------------------------------------------------
#
# Mora aqui, e não em `agenda`, pelo mesmo motivo de `calendario`: a pausa é de `agenda`, mas o que ela atinge —
# consulta marcada, paciente que paga por mês — é de `atendimentos` e de `pacientes`, e a seta só desce.

def marcadas_no_periodo(de: date, ate: date, *, exceto: Pausa | None = None) -> list[Consulta]:
    """As sessões avulsas marcadas com antecedência (AGENDADA) que caem no período — as que a pausa não some sozinha.

    A prevista é cálculo e some; esta é registro, e só sai com a psicóloga dizendo (a tela já vem com "tirar"
    marcado). Tirar é excluir o plano, não cancelar: cancelamento entraria na estatística como algo que aconteceu.
    """
    return list(
        Consulta.objects.filter(estado=Consulta.Estado.AGENDADA,
                                inicio__gte=momento(de, time.min),
                                inicio__lt=momento(ate + timedelta(days=1), time.min))
        .select_related("caso").prefetch_related("caso__pacientes").order_by("inicio")
    )


def mensalistas_no_periodo(de: date, ate: date) -> list[Caso]:
    """Os atendimentos que pagam por mês em algum mês que o período toca — os que o atalho do ajuste lista.

    O Polaris não mexe na mensalidade sozinho (ADR-157): só mostra quem foi atingido, para a psicóloga decidir.
    """
    meses, mes = [], de.replace(day=1)
    while mes <= ate:
        meses.append(mes)
        mes = date(mes.year + (mes.month == 12), mes.month % 12 + 1, 1)
    casos = Caso.objects.prefetch_related("condicoes", "pacientes", "desfechos")
    atingidos = []
    for caso in casos:
        if caso.desfecho_aberto() is not None:
            continue
        for inicio_do_mes in meses:
            fim_do_mes = inicio_do_mes.replace(day=monthrange(inicio_do_mes.year, inicio_do_mes.month)[1])
            condicao = caso.condicao_vigente(fim_do_mes)
            if condicao is not None and condicao.modalidade == CondicaoCobranca.Modalidade.MENSAL:
                atingidos.append(caso)
                break
    return sorted(atingidos, key=str)


def _tirar_da_agenda(consultas: list[Consulta]) -> list[Consulta]:
    """Exclui as marcadas escolhidas. Devolve as que ficaram — com prontuário ou pagamento não se excluem."""
    ficaram = []
    for consulta in consultas:
        try:
            excluir_consulta(consulta)
        except ValidationError:
            ficaram.append(consulta)
    return ficaram


@transaction.atomic
def salvar_pausa(pausa: Pausa, *, tirar: list[Consulta] = (), hoje: date | None = None) -> list[Consulta]:
    """Cria ou altera uma pausa e tira da agenda as marcadas escolhidas. Devolve as que não puderam sair.

    Criar no passado é permitido — quem esqueceu de cadastrar as férias limpa assim as pendências que elas
    deixaram. Alterar segue a trava do modelo: terminada não muda; em andamento, só o fim e o nome.
    """
    hoje = hoje or timezone.localdate()
    if pausa.pk:
        _recusar_alteracao(pausa, hoje)
    pausa.save()
    return _tirar_da_agenda([c for c in tirar if pausa.contem(timezone.localtime(c.inicio).date())])


def _recusar_alteracao(pausa: Pausa, hoje: date) -> None:
    antes = Pausa.objects.get(pk=pausa.pk)
    if antes.terminou(hoje):
        raise ValidationError("Pausa que já terminou não muda: os dias dela voltariam como sessões a cadastrar.")
    if antes.comecou(hoje):
        if pausa.inicio != antes.inicio:
            raise ValidationError("A pausa já começou: o primeiro dia não muda. Para voltar antes, mude o último dia.")
        if pausa.fim < hoje - timedelta(days=1):
            raise ValidationError("O último dia pode ser ontem, no mínimo: os dias que já passaram de férias ficam.")


@transaction.atomic
def voltar_antes(pausa: Pausa, hoje: date | None = None) -> Pausa | None:
    """"Voltei": a agenda volta hoje. A pausa termina ontem — ou some, se ainda nem tinha passado um dia."""
    hoje = hoje or timezone.localdate()
    if pausa.terminou(hoje):
        raise ValidationError("Esta pausa já terminou.")
    if pausa.inicio >= hoje:
        pausa.delete()
        return None
    pausa.fim = hoje - timedelta(days=1)
    pausa.save()
    return pausa


@transaction.atomic
def apagar_pausa(pausa: Pausa, hoje: date | None = None) -> None:
    """Só a que ainda não começou. A que começou encurta (`voltar_antes`); a que terminou fica."""
    hoje = hoje or timezone.localdate()
    if pausa.comecou(hoje):
        raise ValidationError("A pausa já começou e não se apaga: os dias que passaram voltariam como pendência. "
                              "Use “Voltei” para encerrá-la hoje.")
    pausa.delete()
