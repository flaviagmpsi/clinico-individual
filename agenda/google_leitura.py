"""Trazer do Google (ADR-160, fatia 2): os compromissos da agenda pessoal, lidos na hora e nunca gravados.

A consulta médica e a reunião que a psicóloga põe no Google aparecem na agenda do Polaris, tiram o horário das vagas
e fazem o Polaris avisar quando ela marca uma sessão por cima. Três regras, e nenhuma é negociável:

- **O título nunca é gravado.** "Consulta médica" é dado de saúde dela, e título de reunião costuma trazer nome de
  terceiro. Tudo aqui vive na memória da resposta: nenhuma tabela, nenhum log, nenhuma trilha. O banco guarda só
  quais agendas entram (ids) e a credencial, cifrada.
- **O calendário do Polaris nunca entra**, nem se ela o escolher: as sessões que o Polaris mandou para lá voltariam
  como compromisso do Google e cada uma apareceria duas vezes (o "eco").
- **Google fora do ar não derruba nada** (ADR-012): sem leitura, a agenda mostra só o Polaris, com o recado.

Mora em `agenda` porque o compromisso do Google é só tempo ocupado, como o `Compromisso` (ADR-122): não conhece
paciente nem consulta. Quem o desenha ao lado das sessões é `atendimentos`, que já conhece `agenda`.
"""

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from django.utils import timezone

from agenda.google_api import CALENDARIO_NOME, AgendaDoGoogle, CompromissoLido, ErroDoGoogle, cliente_para
from agenda.models import IntegracaoGoogle, TrabalhoNoGoogle

log = logging.getLogger(__name__)

# A semana-tipo (vagas e mapa) só conta o que se repete: um médico de uma vez não pode tomar a terça das 15h para
# sempre. Olha quatro semanas para a frente; o que aparece em três delas é toda semana, em duas é quinzenal.
SEMANAS_DA_SEMANA_TIPO = 4
# A frequência nova é conferida contra as próximas 8 semanas (ADR-160): o bastante para pegar o que se repete, sem
# ler meses de agenda a cada salvar.
SEMANAS_DO_CONFLITO = 8


@dataclass(frozen=True)
class CompromissoDoGoogle:
    """Um compromisso da agenda pessoal, na forma que o calendário do Polaris desenha (como `CompromissoNoDia`)."""

    lido: CompromissoLido

    @property
    def titulo(self) -> str:
        return self.lido.titulo

    @property
    def inicio(self) -> datetime:
        return self.lido.inicio

    @property
    def fim(self) -> datetime:
        return self.lido.fim

    @property
    def duracao(self) -> int:
        return int((self.fim - self.inicio).total_seconds() // 60)

    @property
    def dia_inteiro(self) -> bool:
        return self.lido.dia_inteiro

    @property
    def chave(self) -> str:
        return self.lido.chave

    @property
    def ocupa_horario(self) -> bool:
        """O que ela marcou como "disponível" no Google e o de dia inteiro aparecem, mas não tomam horário."""
        return self.lido.ocupa and not self.lido.dia_inteiro

    def cobre(self, dia: date) -> bool:
        """Se o compromisso de dia inteiro está naquele dia (o fim do Google é exclusivo: viagem de 3 a 5 vai até 4)."""
        return timezone.localtime(self.inicio).date() <= dia < timezone.localtime(self.fim).date()

    def sobrepoe(self, inicio: datetime, duracao: int) -> bool:
        return self.ocupa_horario and self.inicio < inicio + timedelta(minutes=duracao) and inicio < self.fim


@dataclass
class Leitura:
    compromissos: list = field(default_factory=list)
    recado: str = ""
    ligado: bool = False

    @property
    def com_horario(self) -> list[CompromissoDoGoogle]:
        return [c for c in self.compromissos if not c.dia_inteiro]

    @property
    def de_dia_inteiro(self) -> list[CompromissoDoGoogle]:
        return [c for c in self.compromissos if c.dia_inteiro]


def integracao_que_traz() -> IntegracaoGoogle | None:
    return IntegracaoGoogle.objects.filter(trazer=True).exclude(refresh_token="").first()


def _momento(dia: date) -> datetime:
    return timezone.make_aware(datetime.combine(dia, time.min))


def _recado(erro: Exception) -> str:
    if "invalid_grant" in str(erro):
        return ("Não foi possível ler seu Google: a permissão foi retirada na sua conta Google. Ligue de novo em "
                "Agenda › Google. A agenda mostra só o Polaris.")
    return "Não foi possível ler seu Google agora. A agenda mostra só o Polaris; tente de novo daqui a pouco."


def ler(de: date, ate: date, cliente=None) -> Leitura:
    """Os compromissos das agendas escolhidas, de `de` a `ate` inclusive. Desligado: leitura vazia, sem chamar ninguém."""
    integracao = integracao_que_traz()
    if integracao is None:
        return Leitura()
    agendas = [a for a in integracao.agendas_trazidas if a and a != integracao.calendario_id]
    cli = cliente or cliente_para(integracao)
    lidos = []
    try:
        for agenda in agendas:
            lidos.extend(cli.listar_compromissos(agenda, _momento(de), _momento(ate + timedelta(days=1))))
    except ErroDoGoogle as erro:
        # Só o tipo do erro vai ao log: a mensagem do Google pode trazer o id da agenda, e nada do que foi lido sai.
        log.info("Trazer do Google: leitura falhou (%s).", type(erro).__name__)
        return Leitura(recado=_recado(erro), ligado=True)
    # O mesmo convite aparece em duas agendas dela (a principal e a do trabalho, compartilhada): um só.
    unicos = {(c.titulo, c.inicio, c.fim): c for c in lidos}
    compromissos = sorted((CompromissoDoGoogle(c) for c in unicos.values()), key=lambda c: c.inicio)
    return Leitura(compromissos=compromissos, ligado=True)


def agendas_para_escolher(cliente=None) -> list[AgendaDoGoogle]:
    """As agendas da conta dela, menos a do Polaris (US-E8-06). A principal primeiro."""
    integracao = IntegracaoGoogle.objects.exclude(refresh_token="").first()
    if integracao is None:
        return []
    agendas = (cliente or cliente_para(integracao)).listar_agendas()
    fora = {integracao.calendario_id}
    return sorted((a for a in agendas if a.id not in fora and a.nome != CALENDARIO_NOME),
                  key=lambda a: (not a.principal, a.nome.lower()))


@dataclass(frozen=True)
class Conflito:
    """Uma sessão do Polaris que cai em cima de um compromisso do Google (decisão 2 da ADR-160)."""

    sessao: datetime
    compromisso: CompromissoDoGoogle

    @property
    def link_do_dia(self) -> str:
        return link_do_dia(timezone.localtime(self.sessao).date())


@dataclass
class Conferencia:
    conflitos: list = field(default_factory=list)
    recado: str = ""


def conferir(horarios: list[tuple[datetime, int]], cliente=None) -> Conferencia:
    """As sessões `(início, duração)` que batem com um compromisso do Google. Só o futuro: o passado já aconteceu.

    Dia inteiro e "disponível" não contam (decisão 4). Google fora do ar: sem conflito, e o recado diz que não deu
    para conferir — nem bloquear, nem fingir que conferiu.
    """
    agora = timezone.now()
    futuros = [(inicio, duracao) for inicio, duracao in horarios if inicio + timedelta(minutes=duracao) > agora]
    if not futuros or integracao_que_traz() is None:
        return Conferencia()
    de = min(timezone.localtime(inicio).date() for inicio, _ in futuros)
    ate = max(timezone.localtime(inicio + timedelta(minutes=duracao)).date() for inicio, duracao in futuros)
    leitura = ler(de, ate, cliente)
    if leitura.recado:
        return Conferencia(recado="Não deu para conferir seu Google agora: o horário foi salvo sem essa conferência.")
    conflitos = [Conflito(inicio, c) for inicio, duracao in futuros for c in leitura.com_horario
                 if c.sobrepoe(inicio, duracao)]
    return Conferencia(conflitos=conflitos)


def link_do_dia(dia: date) -> str:
    """O Google Agenda aberto naquele dia, para ela tirar de lá o que não vale mais (o Polaris não apaga, decisão 2)."""
    return f"https://calendar.google.com/calendar/r/day/{dia.year}/{dia.month}/{dia.day}"


@dataclass(frozen=True)
class FixoDoGoogle:
    """O que se repete na agenda pessoal, com a cara de uma regra para a semana-tipo (`agenda.grade`)."""

    titulo: str
    dia_semana: int
    hora: time
    duracao: int
    frequencia: str = "SEMANAL"
    serie_id: str = ""  # para "Compromissos únicos" não repetir o que já está na semana-tipo
    trabalho: bool = False  # ADR-169: a psicóloga disse que é trabalho; o mapa o pinta como trabalho fora

    @property
    def rotulo(self) -> str:
        return f"{self.titulo} (Google)"


def fixos_da_semana(cliente=None) -> list[FixoDoGoogle]:
    """Os compromissos do Google que tomam um lugar fixo na semana: a mesma série, no mesmo dia e hora, em pelo menos
    duas das próximas quatro semanas. Tiram a vaga oferecida ao paciente novo e entram no mapa (US-E8-09)."""
    return fixos_de(ler_semanas_da_semana_tipo(cliente), chaves_de_trabalho())


def ler_semanas_da_semana_tipo(cliente=None) -> Leitura:
    """As próximas quatro semanas, de uma vez: Seus horários tira daqui os fixos e os únicos, numa leitura só."""
    hoje = timezone.localdate()
    return ler(hoje, hoje + timedelta(weeks=SEMANAS_DA_SEMANA_TIPO) - timedelta(days=1), cliente)


def chaves_de_trabalho() -> set[str]:
    """Os compromissos do Google que ela marcou como trabalho (ADR-169): só os códigos, nunca o que eles dizem."""
    return set(TrabalhoNoGoogle.objects.values_list("chave", flat=True))


def marcar_trabalho(chave: str, trabalho: bool) -> None:
    """Liga ou desliga a marca. Desligar é apagar a linha: sem marca, o que vem do Google é pessoal."""
    if trabalho:
        TrabalhoNoGoogle.objects.get_or_create(chave=chave)
    else:
        TrabalhoNoGoogle.objects.filter(chave=chave).delete()


def fixos_de(leitura: Leitura, trabalho: set[str] = frozenset()) -> list[FixoDoGoogle]:
    hoje = timezone.localdate()
    semanas = defaultdict(set)
    for c in leitura.com_horario:
        if not (c.lido.serie_id and c.ocupa_horario):
            continue
        local = timezone.localtime(c.inicio)
        chave = (c.lido.serie_id, c.titulo, local.weekday(), local.time().replace(second=0, microsecond=0), c.duracao)
        semanas[chave].add((local.date() - hoje).days // 7)
    fixos = []
    for (serie, titulo, dia_semana, hora, duracao), vistas in semanas.items():
        if len(vistas) >= 2:
            fixos.append(FixoDoGoogle(titulo, dia_semana, hora, duracao,
                                      "SEMANAL" if len(vistas) >= 3 else "QUINZENAL", serie, serie in trabalho))
    return sorted(fixos, key=lambda f: (f.dia_semana, f.hora))


def unicos_de(leitura: Leitura, fixos: list[FixoDoGoogle]) -> list[CompromissoDoGoogle]:
    """O que ocupa horário e não é fixo: o dentista, a reunião de uma vez. Vão para "Compromissos únicos"."""
    series = {fixo.serie_id for fixo in fixos if fixo.serie_id}
    return [c for c in leitura.com_horario if c.ocupa_horario and not (c.lido.serie_id and c.lido.serie_id in series)]


# --- A chave "Trazer" -------------------------------------------------------------------------------------------

def agendas_iniciais(cliente=None) -> list[str]:
    """Ao ligar, só a principal vem marcada (decisão 4): aniversário e feriado de todo mundo ela põe se quiser."""
    agendas = agendas_para_escolher(cliente)
    return [a.id for a in agendas if a.principal][:1] or [a.id for a in agendas][:1]


def escolher_agendas(integracao: IntegracaoGoogle, ids: list[str], cliente=None) -> list[str]:
    """Grava as agendas que entram, **só ids**, e só entre as que a conta dela tem (um id inventado não entra)."""
    validos = {a.id for a in agendas_para_escolher(cliente)}
    integracao.agendas_trazidas = [i for i in dict.fromkeys(ids) if i in validos]
    integracao.save(update_fields=["agendas_trazidas"])
    return integracao.agendas_trazidas


def desligar_trazer(integracao: IntegracaoGoogle, cliente=None) -> None:
    """Desliga "Trazer": a lista das agendas sai do banco. Com "Mandar" desligado, a credencial sai também e é
    devolvida ao Google; com ele ligado, fica, porque é a mesma das duas chaves e o Google não a devolve pela metade.
    Do Google, só as marcas "trabalho" (o código do evento, ADR-169) estavam guardadas, e saem também."""
    if not integracao.conectado and integracao.refresh_token:
        try:
            (cliente or cliente_para(integracao)).revogar()
        except Exception as erro:  # a chave sai do banco de qualquer jeito
            log.info("Trazer do Google: a revogação da chave falhou (%s).", type(erro).__name__)
        integracao.refresh_token = ""
        integracao.escopos = ""
    integracao.trazer = False
    integracao.agendas_trazidas = []
    integracao.save()
    # ADR-169: a marca "trabalho" só tem sentido com o Google lido; sai junto, para nada do Google ficar no banco.
    TrabalhoNoGoogle.objects.all().delete()
