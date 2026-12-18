"""Horas de trabalho, de verdade: semana a semana e mês a mês (ADR-161).

A pergunta é da psicóloga: "quantas horas eu trabalho nesta semana, e neste mês?". A semana-tipo de Meus horários
não responde, porque é uma média — a quinzenal pesa meia sessão em toda semana, e a semana real tem a sessão
inteira ou nenhuma. Aqui a conta é feita **dia a dia**, com o que está de fato na agenda.

**O que é trabalho:** sessão sempre; compromisso só quando a psicóloga disse que é trabalho (`Compromisso.trabalho`),
e o compromisso do Google que ela marcou como trabalho (ADR-169, lido na hora). O que não é trabalho ocupa a agenda e
não entra em conta nenhuma.

**Cada hora cai numa de três partes**, e a tela mostra as três separadas, porque um número só esconderia de onde vem:
- **feita** — sessão registrada como realizada, ou compromisso de trabalho cujo horário já chegou;
- **por registrar** — sessão cujo horário passou e ninguém registrou ainda (a prevista, a remarcada para ali, a
  avulsa marcada). Provavelmente aconteceu, mas só o registro diz; falta e cancelamento saem da conta quando
  registrados;
- **pela frente** — o que está na agenda e ainda não chegou.

A agenda e Meus horários mostram as três (o que se tem de trabalho); o relatório, que atesta o que foi feito, só a
primeira. Nada aqui é gravado: é cálculo sobre a agenda, como a sessão prevista (ADR-060). As férias (ADR-157) já
saem da previsão e dos compromissos, então também saem daqui.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from django.utils import timezone

from agenda import compromissos, google_leitura
from atendimentos import servicos
from atendimentos.models import Consulta
from indicadores.periodo import MESES_POR_EXTENSO

_MESES_CURTOS = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
E = Consulta.Estado


def escrever(minutos: float) -> str:
    """"6h30", "2h", "0h". A mesma escrita da grade e dos cartões, para os números se lerem juntos."""
    horas, resto = divmod(round(minutos), 60)
    return f"{horas}h{resto:02d}" if resto else f"{horas}h"


@dataclass
class Horas:
    """Minutos de trabalho de um intervalo, separados por de onde vêm."""

    sessao_feita: int = 0
    sessao_por_registrar: int = 0
    sessao_pela_frente: int = 0
    outro_feito: int = 0       # compromisso de trabalho que já aconteceu
    outro_pela_frente: int = 0

    def __add__(self, outra: "Horas") -> "Horas":
        return Horas(*(a + b for a, b in zip(self._partes, outra._partes)))

    @property
    def _partes(self) -> tuple:
        return (self.sessao_feita, self.sessao_por_registrar, self.sessao_pela_frente,
                self.outro_feito, self.outro_pela_frente)

    # --- em minutos -------------------------------------------------------------------------------------------
    @property
    def feitas(self) -> int:
        return self.sessao_feita + self.outro_feito

    @property
    def por_registrar(self) -> int:
        return self.sessao_por_registrar

    @property
    def pela_frente(self) -> int:
        return self.sessao_pela_frente + self.outro_pela_frente

    @property
    def total(self) -> int:
        return self.feitas + self.por_registrar + self.pela_frente

    @property
    def em_sessao(self) -> int:
        return self.sessao_feita + self.sessao_por_registrar + self.sessao_pela_frente

    @property
    def em_outros(self) -> int:
        return self.outro_feito + self.outro_pela_frente

    # --- escritas, para a tela e a folha ---------------------------------------------------------------------
    @property
    def texto_total(self) -> str:
        return escrever(self.total)

    @property
    def texto_feitas(self) -> str:
        return escrever(self.feitas)

    @property
    def texto_por_registrar(self) -> str:
        return escrever(self.por_registrar)

    @property
    def texto_pela_frente(self) -> str:
        return escrever(self.pela_frente)

    @property
    def texto_em_sessao(self) -> str:
        return escrever(self.em_sessao)

    @property
    def texto_em_outros(self) -> str:
        return escrever(self.em_outros)

    @property
    def texto_sessao_feita(self) -> str:
        return escrever(self.sessao_feita)

    @property
    def texto_outro_feito(self) -> str:
        return escrever(self.outro_feito)


@dataclass
class Faixa:
    """Uma semana (de segunda a domingo, cortada na virada do mês) ou um mês, com as horas dela."""

    de: date
    ate: date
    rotulo: str
    horas: Horas = field(default_factory=Horas)
    atual: bool = False  # contém hoje — a tela destaca


@dataclass
class HorasDoPeriodo:
    """O período inteiro e as partes dele: as semanas, quando é um mês; os meses, quando é um ano."""

    total: Horas
    partes: list[Faixa]
    por_mes: bool

    @property
    def maior_parte(self) -> int:
        """O total da parte mais cheia, para as barrinhas serem proporcionais entre si."""
        return max((faixa.horas.total for faixa in self.partes), default=0)

    @property
    def maior_parte_feita(self) -> int:
        return max((faixa.horas.feitas for faixa in self.partes), default=0)


# --- A conta ----------------------------------------------------------------------------------------------------

def _itens(de: date, ate: date, agora: datetime) -> list[tuple[date, str, int]]:
    """Cada pedaço de trabalho entre `de` e `ate`: (dia, parte de `Horas`, minutos).

    As mesmas fontes que o calendário desenha (`servicos.calendario`), para o número bater com o que se vê: consulta
    gravada, sessão prevista pela frequência, remarcada esperada no horário novo e compromisso.
    """
    inicio = servicos.momento(de, time.min)
    fim = servicos.momento(ate + timedelta(days=1), time.min)
    itens = []

    gravadas = Consulta.objects.filter(inicio__gte=inicio, inicio__lt=fim,
                                       estado__in=[E.REALIZADA, E.AGENDADA]).values_list("inicio", "estado", "duracao")
    for momento, estado, duracao in gravadas:
        if estado == E.REALIZADA:
            parte = "sessao_feita"
        else:  # a avulsa marcada (ADR-139): ainda não aconteceu, ou passou e ninguém atualizou
            parte = "sessao_por_registrar" if momento <= agora else "sessao_pela_frente"
        itens.append((timezone.localtime(momento).date(), parte, duracao))

    for esperada in servicos.sessoes_previstas(de, ate) + servicos.sessoes_remarcadas(de, ate):
        parte = "sessao_por_registrar" if esperada.pendente(agora) else "sessao_pela_frente"
        itens.append((timezone.localtime(esperada.inicio).date(), parte, esperada.duracao))

    for ocorrencia in compromissos.do_periodo(de, ate):
        if not ocorrencia.compromisso.trabalho:
            continue  # ADR-161: ocupa a agenda, não conta
        parte = "outro_feito" if ocorrencia.inicio <= agora else "outro_pela_frente"
        itens.append((ocorrencia.data, parte, ocorrencia.duracao))

    # ADR-169: o do Google só entra se ela o marcou como trabalho. Sem marca nenhuma, nem se chama o Google; se a
    # leitura falhar, as horas saem sem ele, e a tela já mostra o recado da leitura dela.
    trabalho = google_leitura.chaves_de_trabalho()
    if trabalho:
        for google in google_leitura.ler(de, ate).com_horario:
            if google.ocupa_horario and google.chave in trabalho:
                parte = "outro_feito" if google.inicio <= agora else "outro_pela_frente"
                itens.append((timezone.localtime(google.inicio).date(), parte, google.duracao))
    return itens


def _somar(itens, de: date, ate: date) -> Horas:
    horas = Horas()
    for dia, parte, minutos in itens:
        if de <= dia <= ate:
            setattr(horas, parte, getattr(horas, parte) + minutos)
    return horas


def horas_entre(de: date, ate: date, agora: datetime | None = None) -> Horas:
    agora = agora or timezone.now()
    return _somar(_itens(de, ate, agora), de, ate)


def _ultimo_dia_do_mes(ano: int, mes: int) -> date:
    return date(ano + (mes == 12), mes % 12 + 1, 1) - timedelta(days=1)


def segunda_de(dia: date) -> date:
    return dia - timedelta(days=dia.weekday())


def _rotulo_da_semana(de: date, ate: date) -> str:
    mes = _MESES_CURTOS[ate.month - 1]
    if de == ate:
        return f"{de.day} de {mes}"
    if de.month == ate.month:
        return f"{de.day} a {ate.day} de {mes}"
    return f"{de.day} de {_MESES_CURTOS[de.month - 1]} a {ate.day} de {mes}"


def semanas_do_mes(ano: int, mes: int) -> list[tuple[date, date]]:
    """As semanas de segunda a domingo, **cortadas na virada do mês** (ADR-161).

    Cortadas para que as semanas somem exatamente o mês: dezembro de 2026 começa numa terça, e a semana dela começa
    em novembro — os dias de novembro ficam no relatório de novembro.
    """
    primeiro, ultimo = date(ano, mes, 1), _ultimo_dia_do_mes(ano, mes)
    semanas, cursor = [], primeiro
    while cursor <= ultimo:
        fim = min(segunda_de(cursor) + timedelta(days=6), ultimo)
        semanas.append((cursor, fim))
        cursor = fim + timedelta(days=1)
    return semanas


def do_mes(ano: int, mes: int, agora: datetime | None = None) -> HorasDoPeriodo:
    """O mês, semana a semana."""
    agora = agora or timezone.now()
    hoje = timezone.localdate(agora)
    primeiro, ultimo = date(ano, mes, 1), _ultimo_dia_do_mes(ano, mes)
    itens = _itens(primeiro, ultimo, agora)
    partes = [Faixa(de, ate, _rotulo_da_semana(de, ate), _somar(itens, de, ate), de <= hoje <= ate)
              for de, ate in semanas_do_mes(ano, mes)]
    return HorasDoPeriodo(total=_somar(itens, primeiro, ultimo), partes=partes, por_mes=True)


def do_ano(ano: int, agora: datetime | None = None) -> HorasDoPeriodo:
    """O ano, mês a mês. Sem semanas: doze meses de semanas seriam uma lista que ninguém lê."""
    agora = agora or timezone.now()
    hoje = timezone.localdate(agora)
    itens = _itens(date(ano, 1, 1), date(ano, 12, 31), agora)
    partes = []
    for mes in range(1, 13):
        de, ate = date(ano, mes, 1), _ultimo_dia_do_mes(ano, mes)
        partes.append(Faixa(de, ate, MESES_POR_EXTENSO[mes - 1].capitalize(), _somar(itens, de, ate),
                            de <= hoje <= ate))
    return HorasDoPeriodo(total=_somar(itens, date(ano, 1, 1), date(ano, 12, 31)), partes=partes, por_mes=False)


def do_periodo(periodo, agora: datetime | None = None) -> HorasDoPeriodo:
    """Para o seletor de mês/ano das estatísticas (`indicadores.periodo.Periodo`)."""
    return do_mes(periodo.ano, periodo.mes, agora) if periodo.por_mes else do_ano(periodo.ano, agora)


@dataclass
class SemanaEMes:
    """O par que abre a Agenda e Meus horários: a semana e o mês do dia em foco."""

    semana: Faixa
    mes: Faixa
    proximas: list[Faixa] = field(default_factory=list)  # as semanas seguintes, para ver a variação

    @property
    def pares(self) -> list[tuple[str, Faixa]]:
        """(título, faixa) da semana e do mês, com o título dizendo se é o agora ou outro período navegado."""
        semana = "Nesta semana" if self.semana.atual else f"Semana de {self.semana.rotulo}"
        mes = f"Neste mês ({self.mes.rotulo.split(' de ')[0]})" if self.mes.atual else f"Em {self.mes.rotulo}"
        return [(semana, self.semana), (mes, self.mes)]

    @property
    def todas(self) -> list[Faixa]:
        """Esta semana e as seguintes, em ordem — a lista de Meus horários."""
        return [self.semana, *self.proximas]

    @property
    def maior_proxima(self) -> int:
        return max((faixa.horas.total for faixa in self.todas), default=0)


def semana_e_mes(dia: date | None = None, agora: datetime | None = None, *, proximas: int = 0) -> SemanaEMes:
    """A semana inteira (segunda a domingo) e o mês do `dia`, e, se pedido, as `proximas` semanas inteiras.

    A semana aqui **não** é cortada no mês: quem pergunta "quanto trabalho nesta semana" quer a semana inteira, mesmo
    a que atravessa a virada. O corte é só do relatório mensal, onde as semanas precisam somar o mês.
    """
    agora = agora or timezone.now()
    hoje = timezone.localdate(agora)
    dia = dia or hoje
    segunda = segunda_de(dia)
    primeiro, ultimo = dia.replace(day=1), _ultimo_dia_do_mes(dia.year, dia.month)
    fim_das_semanas = segunda + timedelta(days=7 * (proximas + 1) - 1)
    de, ate = min(segunda, primeiro), max(fim_das_semanas, ultimo)
    itens = _itens(de, ate, agora)

    def semana(inicio: date) -> Faixa:
        fim = inicio + timedelta(days=6)
        return Faixa(inicio, fim, _rotulo_da_semana(inicio, fim), _somar(itens, inicio, fim), inicio <= hoje <= fim)

    return SemanaEMes(
        semana=semana(segunda),
        mes=Faixa(primeiro, ultimo, f"{MESES_POR_EXTENSO[dia.month - 1]} de {dia.year}",
                  _somar(itens, primeiro, ultimo), primeiro <= hoje <= ultimo),
        proximas=[semana(segunda + timedelta(days=7 * n)) for n in range(1, proximas + 1)],
    )


def contexto_dos_horarios() -> dict:
    """O encaixe de Meus horários (`agenda.views.registrar_nos_horarios`): esta semana, o mês e as quatro seguintes.

    Quatro semanas a mais porque é o ciclo da quinzenal (1ª e 3ª, 2ª e 4ª — ADR-146): dá para ver a semana cheia e a
    vazia lado a lado, que é a variação que a média da semana-tipo escondia.
    """
    return {"horas_agora": semana_e_mes(proximas=4)}
