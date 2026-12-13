"""O que a psicóloga arrastou direto no Google, e a pergunta "trazer para o Polaris?" (ADR-160, decisão 5).

O Polaris continua dono da sessão (ADR-020): nada que mude no Google muda o Polaris sozinho. Mas também não finge
que não viu — antes, a mudança feita lá sumia na próxima sincronia, e ela achava que tinha remarcado. Agora o
Polaris lê de volta **o próprio calendário** (o escopo `calendar.app.created` já permite, sem permissão nova),
compara com o que mandou e pergunta.

**Nada disto é guardado.** A diferença entre o Google e o Polaris é o próprio estado: "trazer" muda o Polaris para
bater com o Google, "manter" devolve o Google ao horário do Polaris, e nos dois casos a diferença some. Por isso
não há tabela de pendências — só a leitura, quando a agenda abre.

Os quatro jeitos de mexer lá, e o que cada um vira aqui:
- **Uma ocorrência da série** (o Google cria uma "exceção" com `originalStartTime`): só essa semana → remarcação
  (ADR-158); daqui em diante → nova frequência a partir daquela data (ADR-053).
- **A série inteira** ("todos os eventos"): daqui em diante.
- **"Este e os seguintes"**: o Google parte a série e cria outra com o id `<série>_R<data>`; vira daqui em diante.
- **A avulsa ou o horário novo de uma remarcada**: trazer muda o horário marcado.
"""

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from agenda.google_api import cliente_para
from agenda.models import IntegracaoGoogle, Recorrencia
from atendimentos import google_sync, servicos
from atendimentos.models import Consulta, EventoGoogle, SerieGoogle

log = logging.getLogger(__name__)


class Tipo:
    OCORRENCIA = "ocorrencia"  # uma sessão da frequência
    SERIE = "serie"            # a frequência inteira, ou "este e os seguintes"
    MARCADA = "marcada"        # a avulsa marcada antes, ou o horário novo de uma remarcada


@dataclass(frozen=True)
class Mudanca:
    evento_id: str
    tipo: str
    quem: str
    antes: datetime
    depois: datetime
    regra_id: int | None = None
    consulta_id: int | None = None
    # Onde ela mexeu, para "manter" saber como desfazer: na exceção de uma série, num evento inteiro do Polaris, ou
    # num pedaço novo que o Google criou ao partir a série.
    excecao: bool = False
    pedaco_novo: bool = False

    @property
    def data_original(self) -> date:
        return timezone.localtime(self.antes).date()

    @property
    def escolhas(self) -> tuple[tuple[str, str], ...]:
        if self.tipo == Tipo.OCORRENCIA:
            return (("essa", "Só essa semana"), ("daqui", "Daqui em diante"), ("manter", "Manter como está no Polaris"))
        if self.tipo == Tipo.SERIE:
            return (("daqui", "Trazer para o Polaris"), ("manter", "Manter como está no Polaris"))
        return (("trazer", "Trazer para o Polaris"), ("manter", "Manter como está no Polaris"))


def _primeira_ocorrencia_desde(regra: Recorrencia, dia: date) -> datetime:
    datas = regra.ocorrencias_fixas(dia, dia + timedelta(days=70)) or [dia]
    return servicos.momento(datas[0], regra.hora)


def _da_regra(chave: str) -> int | None:
    partes = chave.split(":")
    return int(partes[1]) if partes[0] == "regra" else None


def detectar(cliente=None) -> list[Mudanca]:
    """As diferenças entre o calendário do Polaris no Google e a agenda. Google fora do ar: lista vazia (ADR-012)."""
    integracao = IntegracaoGoogle.objects.filter(conectado=True).first()
    if integracao is None:
        return []
    cli = cliente or cliente_para(integracao)
    try:
        eventos = cli.listar_eventos(integracao.calendario_id)
    except Exception as erro:
        log.info("Google Agenda: não deu para ler o calendário do Polaris (%s).", erro)
        return []
    series = {m.evento_id: m.chave for m in SerieGoogle.objects.exclude(evento_id="")}
    marcadas = {m.evento_id: m.consulta for m in EventoGoogle.objects.exclude(evento_id="").select_related("consulta__caso")}
    regras = {r.pk: r for r in Recorrencia.objects.select_related("caso")}
    mudancas = []
    for evento in eventos:
        mudanca = _comparar(integracao, evento, series, marcadas, regras)
        if mudanca is not None:
            mudancas.append(mudanca)
    return sorted(mudancas, key=lambda m: m.antes)


def _comparar(integracao, evento, series, marcadas, regras) -> Mudanca | None:
    if evento.serie_id and evento.inicio_original:
        regra = regras.get(_da_regra(series.get(evento.serie_id, "")) or 0)
        if regra and evento.inicio != evento.inicio_original:
            return Mudanca(evento.id, Tipo.OCORRENCIA, str(regra.caso), evento.inicio_original, evento.inicio,
                           regra_id=regra.pk, excecao=True)
        return None
    if evento.id in marcadas:
        consulta = marcadas[evento.id]
        esperado = google_sync.evento_esperado_da_consulta(integracao, consulta)
        if esperado and evento.inicio != esperado.inicio:
            return Mudanca(evento.id, Tipo.MARCADA, str(consulta.caso), esperado.inicio, evento.inicio,
                           consulta_id=consulta.pk)
        return None
    chave = series.get(evento.id)
    if chave is None:
        return _pedaco_novo(evento, series, regras)
    regra = regras.get(_da_regra(chave) or 0)
    if regra is None:
        return None
    esperado = google_sync.eventos_esperados_da_regra(integracao, regra, regra.pk).get(chave)
    if esperado is None or evento.inicio == esperado.inicio:
        return None
    tipo = Tipo.OCORRENCIA if chave.endswith(":primeira") else Tipo.SERIE
    return Mudanca(evento.id, tipo, str(regra.caso), esperado.inicio, evento.inicio, regra_id=regra.pk)


def _pedaco_novo(evento, series, regras) -> Mudanca | None:
    """"Este e os seguintes" no Google: a série velha acaba ali, e nasce outra com o id `<velha>_R<data>`."""
    if "_R" not in evento.id:
        return None
    regra = regras.get(_da_regra(series.get(evento.id.split("_R")[0], "")) or 0)
    if regra is None:
        return None
    antes = _primeira_ocorrencia_desde(regra, timezone.localtime(evento.inicio).date() - timedelta(days=6))
    return Mudanca(evento.id, Tipo.SERIE, str(regra.caso), antes, evento.inicio, regra_id=regra.pk, pedaco_novo=True)


@transaction.atomic
def resolver(evento_id: str, escolha: str, cliente=None) -> str:
    """Aplica a escolha e devolve o recado para a tela. A mudança é relida do Google: o pedido não é confiado."""
    integracao = IntegracaoGoogle.objects.filter(conectado=True).first()
    if integracao is None:
        raise ValidationError("O Google Agenda não está ligado.")
    cli = cliente or cliente_para(integracao)
    mudanca = next((m for m in detectar(cli) if m.evento_id == evento_id), None)
    if mudanca is None:
        raise ValidationError("Essa mudança já não está no Google. A agenda foi atualizada.")
    if escolha not in dict(mudanca.escolhas):
        raise ValidationError("Escolha inválida para essa mudança.")
    if escolha == "manter":
        _manter(integracao, mudanca, cli)
        return "O Google voltou ao horário do Polaris."
    if escolha == "essa":
        _so_essa_semana(integracao, mudanca, cli)
        return f"Sessão remarcada para {timezone.localtime(mudanca.depois):%d/%m às %H:%M}."
    if escolha == "daqui":
        _daqui_em_diante(integracao, mudanca, cli)
        return (f"Frequência mudada: a partir de {mudanca.data_original:%d/%m}, "
                f"{timezone.localtime(mudanca.depois):%H:%M}.")
    _trazer_marcada(mudanca)
    return f"Sessão marcada para {timezone.localtime(mudanca.depois):%d/%m às %H:%M}."


def _duracao(mudanca: Mudanca) -> int:
    if mudanca.regra_id:
        return Recorrencia.objects.get(pk=mudanca.regra_id).duracao
    return Consulta.objects.get(pk=mudanca.consulta_id).duracao


def _manter(integracao, mudanca: Mudanca, cli) -> None:
    if mudanca.excecao:
        fim = mudanca.antes + timedelta(minutes=_duracao(mudanca))
        cli.ajustar_horario(integracao.calendario_id, mudanca.evento_id, mudanca.antes, fim)
    elif mudanca.pedaco_novo:
        cli.apagar_evento(integracao.calendario_id, mudanca.evento_id)
        google_sync.projetar_regra(mudanca.regra_id, cli, forcar=True)  # a série velha perde o fim que o Google pôs
    elif mudanca.regra_id:
        google_sync.projetar_regra(mudanca.regra_id, cli, forcar=True)
    else:
        google_sync.projetar(Consulta.objects.get(pk=mudanca.consulta_id), cli, forcar=True)


def _so_essa_semana(integracao, mudanca: Mudanca, cli) -> None:
    """Uma sessão da frequência em outro horário é remarcação (ADR-158): a de antes sai, a nova é esperada."""
    regra = Recorrencia.objects.get(pk=mudanca.regra_id)
    servicos.cadastrar_prevista(regra, mudanca.data_original, estado=Consulta.Estado.REMARCADA,
                                remarcada_para=mudanca.depois)
    if mudanca.excecao:
        # A remarcada vira um evento próprio no horário novo; a exceção arrastada sairia em dobro.
        cli.apagar_evento(integracao.calendario_id, mudanca.evento_id)


def _daqui_em_diante(integracao, mudanca: Mudanca, cli) -> None:
    regra = Recorrencia.objects.get(pk=mudanca.regra_id)
    novo = timezone.localtime(mudanca.depois)
    servicos.definir_frequencia(
        regra.caso, frequencia=regra.frequencia, dia_semana=novo.weekday(), hora=novo.time().replace(second=0),
        duracao=regra.duracao, a_partir_de=max(mudanca.data_original, timezone.localdate()),
        semanas_do_mes=regra.semanas_do_mes)
    if mudanca.excecao or mudanca.pedaco_novo:
        # A frequência nova ganha a própria série; o pedaço que o Google criou ficaria repetido.
        cli.apagar_evento(integracao.calendario_id, mudanca.evento_id)


def _trazer_marcada(mudanca: Mudanca) -> None:
    consulta = Consulta.objects.get(pk=mudanca.consulta_id)
    if consulta.estado == Consulta.Estado.REMARCADA:
        servicos.alterar_situacao(consulta, Consulta.Estado.REMARCADA, cobrada=consulta.cobrada,
                                  modalidade=consulta.modalidade, valor=consulta.valor, remarcada_para=mudanca.depois)
        return
    # A avulsa marcada não muda de data por edição (`alterar_situacao`): sai e entra de novo, como a tela faria.
    caso, duracao, modalidade, valor = consulta.caso, consulta.duracao, consulta.modalidade, consulta.valor
    servicos.excluir_consulta(consulta)
    servicos.cadastrar_avulsa(caso, estado=Consulta.Estado.AGENDADA, inicio=mudanca.depois, duracao=duracao,
                              modalidade=modalidade, valor=valor)
