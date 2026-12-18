"""O que cada paciente deve, o que pagou e o que está pendente (ADR-062, ADR-063).

**O devido é cálculo, não registro.** A mensalidade vem da condição de cobrança do mês; a sessão, da consulta
cobrada e do valor por sessão vigente na data dela. Só o pagamento é gravado — pelo psicólogo, sempre.

**Três situações, não duas** (rodada 80): uma cobrança **existe** a partir de `desde` — o dia 1º, para a
mensalidade; o dia da sessão, para a sessão. Dali até virar alerta ela está **pendente**; sem o pago cobrir o
devido, vira **vencida** (N-08). Paga antes, nunca chega a vencer. São as palavras do usuário, e valem no código
e na tela (ADR-121).

**Quando o alerta acende** é `alerta_em`, e nem sempre é o vencimento: a sessão ganha três dias de tolerância
(ADR-123), porque ela nasce no registro e registrar com atraso é rotina do psicólogo, não dívida do paciente.
"""

from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from atendimentos.models import Consulta
from financeiro.models import AjusteDeMensalidade, MensalidadeQuitada, Pagamento
from pacientes.models import Caso, CondicaoCobranca

MENSALIDADE = "MENSALIDADE"
SESSAO = "SESSAO"

# ADR-123: a cobrança de sessão vence no dia do atendimento, mas só vira **alerta** três dias depois. Ela nasce
# no momento em que o psicólogo registra a sessão, e registrar com atraso é rotina — sem a tolerância, a sexta em
# que ele lança a semana inteira pintaria de vermelho sessões que o paciente pode ter pago em dinheiro na hora.
TOLERANCIA_DA_SESSAO = timedelta(days=3)
# A mensalidade fica "vence hoje" no próprio dia e só vira atraso no dia seguinte (Flávia, rodada de UX de
# 2026-12-13): o paciente tem o dia do vencimento inteiro para pagar, e pintar de vermelho pela manhã acusava
# quem ainda ia pagar à tarde.
TOLERANCIA_DA_MENSALIDADE = timedelta(days=1)

_MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho",
          "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
_DESDE_SEMPRE = date(2000, 1, 1)


def ultimo_dia(ano: int, mes: int) -> date:
    return date(ano, mes, monthrange(ano, mes)[1])


def mes_seguinte(dia: date) -> date:
    return date(dia.year + (dia.month == 12), dia.month % 12 + 1, 1)


def mes_anterior(dia: date) -> date:
    return date(dia.year - (dia.month == 1), (dia.month - 2) % 12 + 1, 1)


def _meia_noite(dia: date) -> datetime:
    return timezone.make_aware(datetime.combine(dia, time.min))


@dataclass
class Cobranca:
    """O que um paciente deve por uma mensalidade ou por uma sessão, e o que já pagou por ela. Não é gravada."""

    caso: Caso
    tipo: str
    vencimento: date
    devido: Decimal
    pagamentos: list = field(default_factory=list)
    mes: date | None = None
    consulta: Consulta | None = None
    # ADR-133: mês dado como quitado à mão — o saldo restante não é dívida (ex.: primeira mensalidade pela metade).
    quitada_manualmente: bool = False
    # ADR-157: o mês teve o valor trocado por um período (férias); `combinado` guarda o de sempre, para a tela dizer.
    ajustada: bool = False
    combinado: Decimal | None = None

    @property
    def pago(self) -> Decimal:
        return sum((pagamento.valor for pagamento in self.pagamentos), Decimal("0"))

    @property
    def saldo(self) -> Decimal:
        if self.quitada_manualmente:
            return Decimal("0")
        return max(self.devido - self.pago, Decimal("0"))

    @property
    def quitada(self) -> bool:
        return self.quitada_manualmente or self.pago >= self.devido

    @property
    def desde(self) -> date:
        """A partir de quando esta cobrança **existe** para o psicólogo — e não de quando ela vence.

        Decisão do usuário (rodada 80): a mensalidade de outubro já é um pagamento a receber no dia 1º, porque
        o paciente tem o mês inteiro para pagá-la até o vencimento. Antes disso ela não existe: não se cobra em
        setembro o mês que não começou. A sessão nasce no dia em que acontece, que é o próprio vencimento dela
        (ADR-063) — por isso sessão nunca aparece como "a receber", só como vencida.
        """
        return self.mes if self.tipo == MENSALIDADE else self.vencimento

    def em_aberto(self, hoje: date | None = None) -> bool:
        """Já existe, e o pago não cobre o devido. É a soma de "a receber" e "vencida"."""
        return not self.quitada and self.desde <= (hoje or timezone.localdate())

    @property
    def alerta_em(self) -> date:
        """O dia em que o atraso vira alerta vermelho.

        O dia seguinte ao vencimento na mensalidade, e três dias depois na sessão (ADR-123). O **vencimento**
        continua sendo o combinado — o dia do mês ou o do atendimento: é ele que a tela mostra. A tolerância diz
        só quando o sistema passa a gritar.
        """
        return self.vencimento + (TOLERANCIA_DA_SESSAO if self.tipo == SESSAO else TOLERANCIA_DA_MENSALIDADE)

    def vencida(self, hoje: date | None = None) -> bool:
        """Passou do prazo de alerta e o pago não cobre o devido. É o vermelho."""
        return not self.quitada and self.alerta_em <= (hoje or timezone.localdate())

    def pendente(self, hoje: date | None = None) -> bool:
        """Existe, não foi paga e **ainda não é alerta** — o pagamento com prazo correndo.

        É o que o usuário chama de pendente: "a partir do dia 1º já aparece o pagamento pendente" (ADR-121).
        """
        hoje = hoje or timezone.localdate()
        return self.em_aberto(hoje) and not self.vencida(hoje)

    def vence_hoje(self, hoje: date | None = None) -> bool:
        """A mensalidade em aberto no dia do vencimento. A sessão não tem: ela já nasce no dia em que vence."""
        return self.tipo == MENSALIDADE and not self.quitada and self.vencimento == (hoje or timezone.localdate())

    def dias_de_atraso(self, hoje: date | None = None) -> int:
        """Quantos dias passaram do vencimento. Zero quando não venceu — a tela usa para graduar o alerta."""
        return max((hoje or timezone.localdate()) - self.vencimento, timedelta(0)).days

    def dias_para_vencer(self, hoje: date | None = None) -> int:
        return max(self.vencimento - (hoje or timezone.localdate()), timedelta(0)).days

    @property
    def formas(self) -> list[str]:
        return sorted({pagamento.get_forma_display() for pagamento in self.pagamentos})

    @property
    def descricao(self) -> str:
        if self.tipo == MENSALIDADE:
            return f"Mensalidade de {_MESES[self.mes.month - 1]}/{self.mes.year}"
        return f"Sessão de {self.vencimento:%d/%m/%Y}"

    @property
    def url_pagar(self) -> str:
        if self.tipo == MENSALIDADE:
            return reverse("financeiro:pagar_mensalidade", args=[self.caso.pk, self.mes.year, self.mes.month])
        return reverse("financeiro:pagar_sessao", args=[self.consulta.pk])

    @property
    def e_mensalidade(self) -> bool:
        return self.tipo == MENSALIDADE

    @property
    def url_quitar(self) -> str:
        """Dar o mês como quitado à mão (ADR-133). Só mensalidade tem."""
        return reverse("financeiro:quitar_mensalidade", args=[self.caso.pk, self.mes.year, self.mes.month])

    @property
    def url_reabrir(self) -> str:
        return reverse("financeiro:reabrir_mensalidade", args=[self.caso.pk, self.mes.year, self.mes.month])


def _encerrado_o_mes_inteiro(caso: Caso, inicio: date, fim: date) -> bool:
    return any(d.data < inicio and (d.retomado_em is None or d.retomado_em > fim) for d in caso.desfechos.all())


@dataclass
class Carga:
    """Tudo o que o financeiro precisa de um período, lido de uma vez (ADR-086).

    O devido é cálculo (ADR-062), e o cálculo percorre casos, condições, desfechos, consultas e pagamentos. Feito
    cobrança a cobrança, cada uma ia ao banco: com alguns meses de uso, o painel passava de duzentas consultas.
    Aqui são meia dúzia, qualquer que seja o tamanho do período.
    """

    casos: list
    consultas: list
    mensais: dict  # (caso_id, primeiro dia do mês) -> pagamentos daquela mensalidade
    quitadas: set = field(default_factory=set)  # (caso_id, primeiro dia do mês) dados como quitados à mão (ADR-133)
    ajustes: dict = field(default_factory=dict)  # (caso_id, primeiro dia do mês) -> valor ajustado (ADR-157)

    def caso(self, pk: int):
        return next((caso for caso in self.casos if caso.pk == pk), None)


def carregar(de: date, ate: date, *, caso: Caso | None = None) -> Carga:
    casos = Caso.objects.prefetch_related("pacientes", "desfechos", "condicoes", "recorrencias")
    casos = list(casos.filter(pk=caso.pk) if caso is not None else casos)
    por_id = {item.pk: item for item in casos}
    consultas = (
        Consulta.objects.filter(cobrada=True, inicio__gte=_meia_noite(de),
                                inicio__lt=_meia_noite(ate + timedelta(days=1)))
        .prefetch_related("pagamentos")
    )
    consultas = list(consultas.filter(caso=caso) if caso is not None else consultas)
    for consulta in consultas:
        # O mesmo objeto de caso para todas as consultas dele: é nele que as condições já estão carregadas.
        if consulta.caso_id in por_id:
            consulta.caso = por_id[consulta.caso_id]
    mensais: dict = {}
    pagamentos = Pagamento.objects.filter(mes_referencia__gte=de.replace(day=1), mes_referencia__lte=ate)
    for pagamento in (pagamentos.filter(caso=caso) if caso is not None else pagamentos):
        mensais.setdefault((pagamento.caso_id, pagamento.mes_referencia), []).append(pagamento)
    # ADR-133: as mensalidades dadas como quitadas à mão, para a cobrança saber que o saldo delas não é dívida.
    quitadas_qs = MensalidadeQuitada.objects.filter(mes_referencia__gte=de.replace(day=1), mes_referencia__lte=ate)
    quitadas = {(q.caso_id, q.mes_referencia)
                for q in (quitadas_qs.filter(caso=caso) if caso is not None else quitadas_qs)}
    # ADR-157: o valor de um mês trocado por um período (férias). Lido junto, como as quitações.
    ajustes_qs = AjusteDeMensalidade.objects.filter(mes_referencia__gte=de.replace(day=1), mes_referencia__lte=ate)
    ajustes = {(a.caso_id, a.mes_referencia): a.valor
               for a in (ajustes_qs.filter(caso=caso) if caso is not None else ajustes_qs)}
    return Carga(casos=casos, consultas=consultas, mensais=mensais, quitadas=quitadas, ajustes=ajustes)


def mensalidade(caso: Caso, ano: int, mes: int, *, carga: Carga | None = None) -> Cobranca | None:
    """A mensalidade de um mês, ou `None` se o caso não paga por mês nele.

    Vale a condição vigente **no fim do mês**: a primeira condição pode começar no meio dele (ADR-050), e a
    mensalidade é cheia (ADR-062). Mês inteiro com o atendimento encerrado não gera mensalidade.
    """
    inicio, fim = date(ano, mes, 1), ultimo_dia(ano, mes)
    condicao = caso.condicao_vigente(fim)
    if condicao is None or condicao.modalidade != CondicaoCobranca.Modalidade.MENSAL:
        return None
    if _encerrado_o_mes_inteiro(caso, inicio, fim):
        return None
    pagamentos = (carga.mensais.get((caso.pk, inicio), []) if carga is not None
                  else list(Pagamento.objects.filter(caso=caso, mes_referencia=inicio)))
    quitada_manual = ((caso.pk, inicio) in carga.quitadas if carga is not None
                      else MensalidadeQuitada.objects.filter(caso=caso, mes_referencia=inicio).exists())
    if carga is not None:
        ajustado = carga.ajustes.get((caso.pk, inicio))
    else:
        ajustado = (AjusteDeMensalidade.objects.filter(caso=caso, mes_referencia=inicio)
                    .values_list("valor", flat=True).first())
    # ADR-157: o mês ajustado vale o que a psicóloga decidiu — inclusive zero, que nasce quitado e não vira aviso.
    devido = condicao.valor if ajustado is None else ajustado
    return Cobranca(caso=caso, tipo=MENSALIDADE, vencimento=condicao.vencimento_em(ano, mes), devido=devido,
                    pagamentos=pagamentos, mes=inicio, quitada_manualmente=quitada_manual,
                    ajustada=ajustado is not None, combinado=condicao.valor)


def sessao(consulta: Consulta) -> Cobranca | None:
    """O pagamento pendente de uma sessão cobrada. Vence no dia dela (ADR-063).

    O valor sai de um de dois lugares: o **desta** sessão, quando o psicólogo o digitou (ADR-070) — é a sessão
    extra de quem paga mensalidade, ou a de quem ainda não tem valor combinado —, ou a condição por sessão
    vigente na data. Quem paga mensalidade e não digitou valor não gera cobrança de sessão: já está na mensalidade.
    """
    if not consulta.cobrada:
        return None
    dia = timezone.localtime(consulta.inicio).date()
    devido = consulta.valor
    if devido is None:
        condicao = consulta.caso.condicao_vigente(dia)
        if condicao is None or condicao.modalidade != CondicaoCobranca.Modalidade.POR_SESSAO:
            return None
        devido = condicao.valor
    return Cobranca(caso=consulta.caso, tipo=SESSAO, vencimento=dia, devido=devido,
                    pagamentos=list(consulta.pagamentos.all()), consulta=consulta)


def _do_periodo(carga: Carga, de: date, ate: date) -> list:
    return [consulta for consulta in carga.consultas if de <= timezone.localtime(consulta.inicio).date() <= ate]


def cobrancas_do_mes(ano: int, mes: int, *, caso: Caso | None = None, carga: Carga | None = None) -> list[Cobranca]:
    """Mensalidades do mês e sessões cobradas no mês, de quem paga por sessão.

    Quem vai pedir vários meses — o fluxo do ano — traz a `carga` pronta e a reaproveita.
    """
    inicio, fim = date(ano, mes, 1), ultimo_dia(ano, mes)
    carga = carga or carregar(inicio, fim, caso=caso)
    cobrancas = [c for c in (mensalidade(item, ano, mes, carga=carga) for item in carga.casos) if c]
    cobrancas += [c for c in (sessao(consulta) for consulta in _do_periodo(carga, inicio, fim)) if c]
    return sorted(cobrancas, key=lambda c: (c.vencimento, str(c.caso)))


def cobrancas_em_aberto(hoje: date | None = None, *, caso: Caso | None = None,
                        carga: Carga | None = None) -> list[Cobranca]:
    """Tudo o que existe e não foi quitado, de qualquer mês: o que vai vencer **e** o que já venceu.

    Os dois juntos porque custam a mesma carga: separá-los em duas funções leria o banco duas vezes para
    responder a mesma pergunta. Quem quer só um lado filtra por `vencida()` ou `pendente()`.

    O Painel já leu desde sempre até o fim do mês para a receita e passa essa `carga` pronta (Etapa 8 da rodada de
    UX): a sessão depois de hoje fica de fora pelo recorte abaixo, e os meses depois do corrente pelo laço.
    """
    hoje = hoje or timezone.localdate()
    carga = carga or carregar(_DESDE_SEMPRE, hoje, caso=caso)
    abertas = []
    for item in carga.casos:
        mensais = [c for c in item.condicoes.all() if c.modalidade == CondicaoCobranca.Modalidade.MENSAL]
        if not mensais:
            continue
        primeira = min(condicao.vigente_desde for condicao in mensais)
        mes = date(primeira.year, primeira.month, 1)
        # Até o mês corrente, inclusive: a mensalidade dele já existe no dia 1º, mesmo que vença depois.
        while mes <= hoje:
            cobranca = mensalidade(item, mes.year, mes.month, carga=carga)
            if cobranca and cobranca.em_aberto(hoje):
                abertas.append(cobranca)
            mes = mes_seguinte(mes)
    for consulta in _do_periodo(carga, _DESDE_SEMPRE, hoje):
        cobranca = sessao(consulta)
        if cobranca and cobranca.em_aberto(hoje):
            abertas.append(cobranca)
    return sorted(abertas, key=lambda c: (c.vencimento, str(c.caso)))


def pagamentos_vencidos(hoje: date | None = None, *, caso: Caso | None = None) -> list[Cobranca]:
    """Só o que **venceu** e não foi quitado — o alerta."""
    hoje = hoje or timezone.localdate()
    return [c for c in cobrancas_em_aberto(hoje, caso=caso) if c.vencida(hoje)]


def pagamentos_pendentes(hoje: date | None = None, *, caso: Caso | None = None) -> list[Cobranca]:
    """Só o que existe e **ainda não venceu** — o pagamento com prazo correndo, em ordem de vencimento."""
    hoje = hoje or timezone.localdate()
    return [c for c in cobrancas_em_aberto(hoje, caso=caso) if c.pendente(hoje)]


def _recusar_invalido(data: date, forma: str) -> None:
    if forma not in Pagamento.Forma.values:
        raise ValidationError("Informe a forma de pagamento: Pix, cartão, dinheiro ou transferência.")
    if data > timezone.localdate():
        raise ValidationError("A data do pagamento não pode estar no futuro. Ele se registra quando é recebido.")


@transaction.atomic
def registrar_pagamento_mensalidade(
    caso: Caso, *, ano: int, mes: int, valor: Decimal, data: date, forma: str, observacao: str = "",
    recibo_emitido: bool = True,
) -> Pagamento:
    """Pagamento da mensalidade de um mês. Pagou menos, o resto fica pendente; pagou a mais, fica registrado."""
    _recusar_invalido(data, forma)
    if mensalidade(caso, ano, mes) is None:
        raise ValidationError(f"Não há mensalidade de {mes:02d}/{ano} para este atendimento.")
    return Pagamento.objects.create(caso=caso, mes_referencia=date(ano, mes, 1), valor=valor, data=data,
                                    forma=forma, observacao=observacao, recibo_emitido=recibo_emitido)


@transaction.atomic
def registrar_pagamento_sessao(
    consulta: Consulta, *, data: date, forma: str, valor: Decimal | None = None, observacao: str = "",
    recibo_emitido: bool = True,
) -> Pagamento:
    """Pagamento de uma sessão. Sem valor, vale o que falta pagar dela."""
    _recusar_invalido(data, forma)
    cobranca = sessao(consulta)
    if cobranca is None:
        raise ValidationError("Esta sessão não tem cobrança própria.")
    if valor is None:
        if cobranca.quitada:
            raise ValidationError("Esta sessão já está paga.")
        valor = cobranca.saldo
    return Pagamento.objects.create(caso=consulta.caso, consulta=consulta, valor=valor, data=data,
                                    forma=forma, observacao=observacao, recibo_emitido=recibo_emitido)


@dataclass
class ReciboPendente:
    """Um pagamento cujo recibo ainda não foi emitido — o que o lembrete mostra (ADR-132)."""

    pagamento: Pagamento

    @property
    def caso(self) -> Caso:
        return self.pagamento.caso

    @property
    def descricao(self) -> str:
        p = self.pagamento
        if p.mes_referencia:
            return f"Mensalidade de {_MESES[p.mes_referencia.month - 1]}/{p.mes_referencia.year}"
        return f"Sessão de {timezone.localtime(p.consulta.inicio):%d/%m/%Y}"

    @property
    def url_editar(self) -> str:
        return reverse("financeiro:editar_pagamento", args=[self.pagamento.pk])


def recibos_pendentes(*, caso: Caso | None = None) -> list[ReciboPendente]:
    """Os pagamentos que esperam recibo, do mais recente para o mais antigo (ADR-132)."""
    pagamentos = Pagamento.objects.filter(recibo_emitido=False).select_related("caso", "consulta")
    if caso is not None:
        pagamentos = pagamentos.filter(caso=caso)
    return [ReciboPendente(p) for p in pagamentos.prefetch_related("caso__pacientes")]


@transaction.atomic
def marcar_recibos(ids, *, emitido: bool = True) -> list[int]:
    """Marca de uma vez o recibo de vários pagamentos (rodada de UX de 2026-12-14). O Polaris não emite recibo — quem
    emite é o Receita Saúde (ADR-030); aqui só se registra que a psicóloga já emitiu, como no "sim, já emiti" da
    edição do pagamento (ADR-132). Devolve os ids que mudaram, para o Desfazer voltar só esses. Um por um, com
    `save()`, para a regra do model valer como em qualquer outra gravação."""
    mudaram = []
    for pagamento in Pagamento.objects.filter(pk__in=list(ids), recibo_emitido=not emitido):
        pagamento.recibo_emitido = emitido
        pagamento.save(update_fields=["recibo_emitido", "atualizado_em"])
        mudaram.append(pagamento.pk)
    return mudaram


@transaction.atomic
def editar_pagamento(pagamento: Pagamento, *, valor: Decimal, data: date, forma: str,
                     observacao: str = "", recibo_emitido: bool = True) -> Pagamento:
    """Corrige um pagamento e o estado do recibo (ADR-132). A referência — mês ou sessão — não muda."""
    _recusar_invalido(data, forma)
    pagamento.valor = valor
    pagamento.data = data
    pagamento.forma = forma
    pagamento.observacao = observacao
    pagamento.recibo_emitido = recibo_emitido
    pagamento.save(update_fields=["valor", "data", "forma", "observacao", "recibo_emitido", "atualizado_em"])
    return pagamento


@transaction.atomic
def quitar_mensalidade_a_mao(caso: Caso, ano: int, mes: int) -> None:
    """Dá o mês como quitado, mesmo sem o pago cobrir o valor cheio (ADR-133).

    Para o primeiro mês pela metade e casos parecidos: o saldo some da pendência, e o que já foi pago continua no
    faturamento. Só faz sentido numa mensalidade — e só se ela existir naquele mês.
    """
    if mensalidade(caso, ano, mes) is None:
        raise ValidationError(f"Não há mensalidade de {mes:02d}/{ano} para dar como quitada.")
    MensalidadeQuitada.objects.get_or_create(caso=caso, mes_referencia=date(ano, mes, 1))


@transaction.atomic
def reabrir_mensalidade(caso: Caso, ano: int, mes: int) -> None:
    """Desfaz a quitação à mão — a cobrança volta a contar o saldo (ADR-133)."""
    MensalidadeQuitada.objects.filter(caso=caso, mes_referencia=date(ano, mes, 1)).delete()


@transaction.atomic
def excluir_pagamento(pagamento: Pagamento) -> None:
    """Registro feito por engano. A cobrança volta a ficar pendente, se já venceu."""
    pagamento.delete()


# --- Ajuste temporário da mensalidade (ADR-157) -----------------------------------------------------------------

_CENTAVO = Decimal("0.01")


@dataclass(frozen=True)
class MesDoAjuste:
    """Um mês atingido pelo período, com a conta que a tela mostra antes de a psicóloga confirmar."""

    mes: date
    combinado: Decimal
    sessoes_no_mes: int
    sessoes_no_periodo: int
    sugerido: Decimal
    mes_inteiro: bool

    @property
    def rotulo(self) -> str:
        return f"{_MESES[self.mes.month - 1]}/{self.mes.year}"

    @property
    def sem_frequencia(self) -> bool:
        """Paciente sem horário fixo: não há sessão prevista para contar, e a sugestão é só o combinado."""
        return self.sessoes_no_mes == 0 and not self.mes_inteiro

    @property
    def explicacao(self) -> str:
        if self.mes_inteiro:
            return "o mês inteiro fica no período"
        if self.sem_frequencia:
            return "sem horário fixo não dá para contar as sessões: ajuste à mão, se combinou desconto"
        if not self.sessoes_no_periodo:
            return f"nenhuma das {self.sessoes_no_mes} sessões do mês cai no período"
        fora = self.sessoes_no_mes - self.sessoes_no_periodo
        return f"{fora} de {self.sessoes_no_mes} sessões ficam fora do período"


def _meses_entre(de: date, ate: date) -> list[date]:
    meses, mes = [], de.replace(day=1)
    while mes <= ate:
        meses.append(mes)
        mes = mes_seguinte(mes)
    return meses


def meses_do_ajuste(caso: Caso, de: date, ate: date) -> list[MesDoAjuste]:
    """Cada mês de mensalidade que o período toca, com o valor sugerido para "não recebo neste período".

    A sugestão é proporcional às sessões que a frequência previa no mês e que caem no período — a conta que a
    psicóloga faria de cabeça. As sessões vêm da regra **sem** descontar a pausa: é justamente a pausa que se mede.
    Mês sem mensalidade (quem paga por sessão, ou mês antes de combinar) fica de fora: ali não há o que ajustar.
    """
    if ate < de:
        raise ValidationError("O fim do período precisa ser no início ou depois dele.")
    regras = list(caso.recorrencias.all())
    meses = []
    for mes in _meses_entre(de, ate):
        fim_do_mes = ultimo_dia(mes.year, mes.month)
        condicao = caso.condicao_vigente(fim_do_mes)
        if condicao is None or condicao.modalidade != CondicaoCobranca.Modalidade.MENSAL:
            continue
        datas = sorted({dia for regra in regras for dia in regra.ocorrencias(mes, fim_do_mes)})
        no_periodo = [dia for dia in datas if de <= dia <= ate]
        mes_inteiro = de <= mes and fim_do_mes <= ate
        if mes_inteiro:
            sugerido = Decimal("0")
        elif datas:
            sugerido = (condicao.valor * (len(datas) - len(no_periodo)) / len(datas)).quantize(
                _CENTAVO, rounding=ROUND_HALF_UP)
        else:
            sugerido = condicao.valor
        meses.append(MesDoAjuste(mes, condicao.valor, len(datas), len(no_periodo), sugerido, mes_inteiro))
    return meses


@transaction.atomic
def gravar_ajuste(caso: Caso, de: date, ate: date, valores: dict) -> list[AjusteDeMensalidade]:
    """Grava o valor de cada mês (`{primeiro dia do mês: valor}`), trocando o ajuste que o mês já tivesse."""
    gravados = []
    for mes, valor in sorted(valores.items()):
        AjusteDeMensalidade.objects.filter(caso=caso, mes_referencia=mes).delete()
        gravados.append(AjusteDeMensalidade.objects.create(
            caso=caso, mes_referencia=mes, valor=valor, periodo_inicio=de, periodo_fim=ate))
    return gravados


@transaction.atomic
def gravar_ajustes_das_ferias(de: date, ate: date, por_caso: dict) -> int:
    """O "Ajustar todos" das férias (rodada de UX de 2026-12-14): o mesmo `gravar_ajuste` de cada paciente, todos
    numa transação só — ou grava tudo, ou nada. `por_caso` é `{caso: {primeiro dia do mês: valor}}`."""
    for caso, valores in por_caso.items():
        gravar_ajuste(caso, de, ate, valores)
    return len(por_caso)


@transaction.atomic
def desfazer_ajuste(ajuste: AjusteDeMensalidade) -> None:
    """Volta o mês ao valor combinado. O que já foi pago fica onde está."""
    ajuste.delete()


def ajustes_das_ferias(de: date, ate: date):
    """Os ajustes de quem paga por mês nestas férias: os motivados por um período que cruza as datas delas (ADR-170).
    É a mesma conta da linha "N com valor ajustado" da aba Férias, para o desfazer apagar o que a linha contou."""
    from atendimentos.servicos import mensalistas_no_periodo

    return AjusteDeMensalidade.objects.filter(caso__in=mensalistas_no_periodo(de, ate),
                                              periodo_inicio__lte=ate, periodo_fim__gte=de)


@transaction.atomic
def desfazer_ajustes_das_ferias(de: date, ate: date) -> int:
    """Volta ao combinado todos os meses ajustados nestas férias, um a um pelo mesmo caminho do desfazer de cada
    paciente. O que já foi pago fica onde está. Devolve quantos pacientes voltaram."""
    ajustes = list(ajustes_das_ferias(de, ate))
    for ajuste in ajustes:
        desfazer_ajuste(ajuste)
    return len({ajuste.caso_id for ajuste in ajustes})
