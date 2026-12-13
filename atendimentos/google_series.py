"""Como uma frequência ou um compromisso vira **um** evento que se repete no Google Agenda (ADR-160).

Antes, só a avulsa marcada com antecedência ia ao Google: a sessão da frequência é cálculo (ADR-060) e não havia
consulta para projetar. Agora cada regra é uma série com a regra de repetição da RFC 5545 — "toda terça 15h" vira
`RRULE:FREQ=WEEKLY;BYDAY=TU` — e o que não acontece naquele horário sai dela como exceção (`EXDATE`). Nada é
materializado no banco: o Google expande a série, o Polaris continua só prevendo.

Este módulo só **monta** o evento; quem manda ao Google é `google_sync`. Separado para a conta da repetição poder ser
lida e testada sem o vaivém da sincronia.
"""

from datetime import date, datetime, time, timedelta
from datetime import timezone as fuso

from django.conf import settings
from django.utils import timezone

from agenda.google_api import Evento
from agenda.models import Compromisso, Pausa, Recorrencia
from atendimentos.models import Consulta

_DIAS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")  # na ordem de `date.weekday()`
# A ocorrência que não acontece naquele horário sai da série. Presente e falta ficam: o horário foi usado, e a série
# no Google é o histórico do que estava marcado.
_NAO_ACONTECEM = (Consulta.Estado.CANCELADA_CLIENTE, Consulta.Estado.CANCELADA_PROFISSIONAL, Consulta.Estado.REMARCADA)
# Basta para achar a primeira ocorrência de qualquer regra: a quinzenal cai ao menos uma vez a cada 5 semanas.
_JANELA = timedelta(days=70)


def chave_da_regra(regra_id: int) -> str:
    return f"regra:{regra_id}"


def chave_da_primeira(regra_id: int) -> str:
    """A primeira sessão fora do dia fixo (ADR-120) vai como evento à parte: o Google desenha mal uma série cujo
    primeiro dia não segue a regra, e a data avulsa da RFC (`RDATE`) não é dita com clareza na documentação dele."""
    return f"regra:{regra_id}:primeira"


def chave_do_compromisso(compromisso_id: int) -> str:
    return f"compromisso:{compromisso_id}"


def _instante(dia: date, hora: time) -> datetime:
    return timezone.make_aware(datetime.combine(dia, hora))


def _carimbo(instante: datetime) -> str:
    return timezone.localtime(instante).strftime("%Y%m%dT%H%M%S")


def _ate(fim: date | None) -> str:
    """O `UNTIL` da regra. O `fim` do Polaris é exclusivo (a regra não vale nesse dia) e o da RFC é inclusivo, e a
    RFC pede o instante em UTC quando o começo tem fuso."""
    if fim is None:
        return ""
    ultimo = timezone.make_aware(datetime.combine(fim - timedelta(days=1), time(23, 59, 59)))
    return ";UNTIL=" + ultimo.astimezone(fuso.utc).strftime("%Y%m%dT%H%M%SZ")


def _excecoes(instantes: list[datetime]) -> tuple[str, ...]:
    if not instantes:
        return ()
    return (f"EXDATE;TZID={settings.TIME_ZONE}:" + ",".join(_carimbo(i) for i in sorted(instantes)),)


def _dias_de_pausa(ocorrencias_de, desde: date) -> set[date]:
    """As ocorrências que caem nas férias (ADR-157), daqui em diante. A pausa é da agenda inteira."""
    dias: set[date] = set()
    for pausa in Pausa.objects.filter(fim__gte=desde):
        dias.update(ocorrencias_de(max(pausa.inicio, desde), pausa.fim))
    return dias


def _evento(titulo: str, dia: date, hora: time, duracao: int, recorrencia: tuple[str, ...] = ()) -> Evento:
    inicio = _instante(dia, hora)
    return Evento(titulo=titulo, inicio=inicio, fim=inicio + timedelta(minutes=duracao), recorrencia=recorrencia)


def _regra_de_repeticao(regra: Recorrencia) -> str:
    dia = _DIAS[regra.dia_semana]
    if regra.frequencia == Recorrencia.Frequencia.QUINZENAL:
        # A quinzenal do Polaris é um par de semanas do mês (ADR-146), e a RFC diz isso igualzinho: 1ª e 3ª terça.
        primeira, segunda = regra._ordinais
        return f"RRULE:FREQ=MONTHLY;BYDAY={primeira}{dia},{segunda}{dia}" + _ate(regra.fim)
    return f"RRULE:FREQ=WEEKLY;BYDAY={dia}" + _ate(regra.fim)


def evento_da_regra(regra: Recorrencia, titulo: str, desde: date) -> Evento | None:
    """A série de uma frequência, a partir de `desde` (o dia em que o Google foi conectado). `None`: nada a mostrar."""
    busca = max(regra.inicio, desde)
    fixas = regra.ocorrencias_fixas(busca, busca + _JANELA)
    if not fixas:
        return None
    fora = _dias_de_pausa(regra.ocorrencias_fixas, busca)
    fora.update(regra.consultas.filter(estado__in=_NAO_ACONTECEM, data_prevista__gte=busca)
                .values_list("data_prevista", flat=True))
    # Toda exceção precisa ser uma ocorrência de verdade da regra, ou o Google recusa a série inteira.
    excecoes = [_instante(dia, regra.hora) for dia in fora if dia >= fixas[0] and regra.ocorrencias_fixas(dia, dia)]
    return _evento(titulo, fixas[0], regra.hora, regra.duracao,
                   (_regra_de_repeticao(regra), *_excecoes(excecoes)))


def evento_da_primeira(regra: Recorrencia, titulo: str, desde: date) -> Evento | None:
    """A primeira sessão em outro dia da semana (ADR-120), se ainda vem e vai acontecer naquele horário."""
    dia = regra.primeira_sessao_em
    if dia is None or dia < desde or not regra._dentro_da_vigencia(dia):
        return None
    if Pausa.objects.filter(inicio__lte=dia, fim__gte=dia).exists():
        return None
    if regra.consultas.filter(estado__in=_NAO_ACONTECEM, data_prevista=dia).exists():
        return None
    return _evento(titulo, dia, regra.hora, regra.duracao)


def evento_do_compromisso(compromisso: Compromisso, desde: date) -> Evento | None:
    """Supervisão, ONG, reunião (ADR-122): o título é o que a psicóloga escreveu, e vai como está."""
    titulo = compromisso.titulo
    if compromisso.unico:
        dia = compromisso.inicio
        if dia < desde or Pausa.objects.filter(inicio__lte=dia, fim__gte=dia).exists():
            return None
        return _evento(titulo, dia, compromisso.hora, compromisso.duracao)
    busca = max(compromisso.inicio, desde)
    datas = compromisso.ocorrencias(busca, busca + _JANELA)
    if not datas:
        return None
    passo = 2 if compromisso.frequencia == Compromisso.Frequencia.QUINZENAL else 1
    regra = f"RRULE:FREQ=WEEKLY;INTERVAL={passo};BYDAY={_DIAS[compromisso.dia_semana]}" + _ate(compromisso.fim)
    fora = _dias_de_pausa(compromisso.ocorrencias, busca)
    excecoes = [_instante(dia, compromisso.hora) for dia in fora if dia >= datas[0]]
    return _evento(titulo, datas[0], compromisso.hora, compromisso.duracao, (regra, *_excecoes(excecoes)))
