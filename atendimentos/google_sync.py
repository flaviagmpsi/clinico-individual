"""Manda a agenda do Polaris para o Google Agenda da psicóloga (E8, ADR-020, ADR-160).

**O que vai:** a avulsa marcada com antecedência, o horário novo da remarcada, cada frequência como **um evento que
se repete** (com férias e remarcações como exceção) e os compromissos fora da clínica. Tudo num calendário só dele,
"Polaris — Atendimentos". O Polaris continua dono da sessão: o Google é cópia (ADR-020).

**Best-effort.** A consulta, a frequência, a pausa e o compromisso **sempre** salvam; o Google é tentado *depois* do
commit, e a falha vira "fora de sincronia" na integração, com "sincronizar agora" na tela (ADR-012).

**Assinatura.** Cada mapa guarda um resumo do que foi mandado. Salvar uma sessão recalcula a série do paciente, e,
se nada mudou, o Google não é chamado. É o que permite recalcular à vontade sem pesar na tela.

Mora em `atendimentos` porque conhece `Consulta`. Lê a config em `agenda.IntegracaoGoogle` e fala com o Google pelo
adaptador `agenda.google_api` (regra 5: `atendimentos` conhece `agenda`, nunca o contrário).
"""

import hashlib
import json
import logging
from datetime import date, timedelta

from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone

from agenda.google_api import Evento, cliente_para, corpo_do_evento
from agenda.models import Compromisso, IntegracaoGoogle, Pausa, Recorrencia
from atendimentos import google_series
from atendimentos.models import Consulta, EventoGoogle, SerieGoogle
from core import contexto, db

log = logging.getLogger(__name__)


# --- Ganchos: quem salva chama, a projeção roda depois do commit ---------------------------------------------------

def ao_salvar(consulta: Consulta) -> None:
    """Fim de criar/alterar uma consulta: ela, a série da frequência dela e a remarcada que ela cumpriu."""
    _depois_do_commit(lambda: _com_integracao(lambda i, cli: _depois_de_salvar_consulta(i, consulta, cli)))


def ao_excluir(consulta: Consulta) -> None:
    """**Antes** de excluir a consulta: guarda o evento agora (o CASCADE levaria a linha) e o apaga após o commit."""
    mapa = EventoGoogle.objects.filter(consulta=consulta).first()
    evento_id = mapa.evento_id if mapa else ""
    regra_id = consulta.recorrencia_id

    def depois(integracao, cli):
        if evento_id:
            cli.apagar_evento(integracao.calendario_id, evento_id)
        if regra_id:
            _projetar_regra(integracao, regra_id, cli)  # a sessão excluída volta para a série

    _depois_do_commit(lambda: _com_integracao(depois))


def ao_mudar_regra(regra_id: int) -> None:
    _depois_do_commit(lambda: _com_integracao(lambda i, cli: _projetar_regra(i, regra_id, cli)))


def ao_mudar_compromisso(compromisso_id: int) -> None:
    _depois_do_commit(lambda: _com_integracao(lambda i, cli: _projetar_compromisso(i, compromisso_id, cli)))


def ao_mudar_pausa() -> None:
    """Férias mexem em toda série e em toda remarcada que cai nelas. A assinatura poupa o que não mudou."""
    _depois_do_commit(lambda: _com_integracao(_reconciliar_tudo))


def _depois_do_commit(tarefa) -> None:
    """Agenda `tarefa` para depois do commit **no escopo do psicólogo de agora**.

    2026-12-02: o `on_commit` puro quebrava toda requisição que salvava uma consulta. A transação da requisição é a do
    middleware, e ela só faz commit **depois** de o middleware zerar o escopo; o callback rodava sem dono, o
    `TenantManager` levantava `EscopoNaoDefinido` e a psicóloga via erro numa sessão que tinha sido salva. E, fechada
    a transação, o banco também já esqueceu o papel e o dono (são `SET LOCAL`). Por isso o dono é guardado agora, e o
    callback reabre uma transação com papel e escopo próprios. `robust=True`: o Google é best-effort e nunca pode
    derrubar a resposta de algo que já foi gravado (ADR-012).
    """
    psicologo_id = contexto.exigir()

    def rodar():
        try:
            with contexto.como(psicologo_id):
                if connection.in_atomic_block:
                    # ainda dentro de uma transação com papel e escopo (teste, ou bloco aninhado): só a tarefa
                    tarefa()
                    return
                with transaction.atomic():
                    db.assumir_papel_da_aplicacao()
                    db.aplicar_escopo(psicologo_id)
                    tarefa()
        except Exception:
            log.exception("Google Agenda: a projeção depois do commit falhou (psicólogo %s).", psicologo_id)

    transaction.on_commit(rodar, robust=True)


def _integracao() -> IntegracaoGoogle | None:
    """A integração conectada do psicólogo do escopo (uma por psicólogo), ou `None` se não há/ não conectou."""
    return IntegracaoGoogle.objects.filter(conectado=True).first()


def _com_integracao(trabalho, cliente=None):
    """Roda `trabalho(integracao, cliente)` se o Google está ligado, e registra o resultado na integração."""
    integracao = _integracao()
    if integracao is None:
        return None
    try:
        resultado = trabalho(integracao, cliente or cliente_para(integracao))
        _marcar_ok(integracao)
        return resultado
    except Exception as erro:  # best-effort: o que foi salvo no Polaris não pode falhar por causa do Google
        log.warning("Google Agenda: a sincronia falhou (%s).", erro)
        _marcar_falha(integracao, str(erro))
        return None


def _desde(integracao: IntegracaoGoogle) -> date:
    """De quando as séries começam no Google: o dia da conexão. Fixo, para a série não mudar de início todo dia."""
    if integracao.conectado_em:
        return timezone.localtime(integracao.conectado_em).date()
    return timezone.localdate()


# --- O que deve estar no Google -------------------------------------------------------------------------------------

def _deve_estar_no_google(consulta: Consulta) -> bool:
    """O valor do recurso é o alarme do que **vai** acontecer: a avulsa prevista, ou o horário novo da remarcada."""
    agora = timezone.now()
    if consulta.estado == Consulta.Estado.AGENDADA:
        return consulta.inicio is not None and consulta.inicio >= agora
    if consulta.estado == Consulta.Estado.REMARCADA:
        destino = getattr(consulta, "remarcada_para", None)
        return destino is not None and destino >= agora
    return False


def _destino_ainda_esperado(consulta: Consulta) -> bool:
    """A remarcada sai do Google quando a sessão nova é cadastrada, ou quando cai nas férias (ADR-157)."""
    if consulta.estado != Consulta.Estado.REMARCADA:
        return True
    if Consulta.objects.filter(caso_id=consulta.caso_id, inicio=consulta.remarcada_para).exists():
        return False
    dia = timezone.localtime(consulta.remarcada_para).date()
    return not Pausa.objects.filter(inicio__lte=dia, fim__gte=dia).exists()


def _evento_de(integracao: IntegracaoGoogle, consulta: Consulta) -> Evento:
    nome = str(consulta.caso)  # nomes dos pacientes (ou a descrição do caso); a privacidade decide o que mostrar
    inicio = consulta.remarcada_para if consulta.estado == Consulta.Estado.REMARCADA else consulta.inicio
    return Evento(titulo=integracao.titulo_do_evento(nome), inicio=inicio,
                  fim=inicio + timedelta(minutes=consulta.duracao))


def evento_esperado_da_consulta(integracao: IntegracaoGoogle, consulta: Consulta) -> Evento | None:
    if _deve_estar_no_google(consulta) and _destino_ainda_esperado(consulta):
        return _evento_de(integracao, consulta)
    return None


def eventos_esperados_da_regra(integracao: IntegracaoGoogle, regra: Recorrencia | None,
                               regra_id: int) -> dict[str, Evento | None]:
    """A série e a primeira sessão fora do dia, por chave. Regra que sumiu do banco: as duas saem do Google."""
    if regra is None:
        return {google_series.chave_da_regra(regra_id): None, google_series.chave_da_primeira(regra_id): None}
    titulo = integracao.titulo_do_evento(str(regra.caso))
    desde = _desde(integracao)
    return {google_series.chave_da_regra(regra_id): google_series.evento_da_regra(regra, titulo, desde),
            google_series.chave_da_primeira(regra_id): google_series.evento_da_primeira(regra, titulo, desde)}


# --- Mandar ---------------------------------------------------------------------------------------------------------

def _assinar(integracao: IntegracaoGoogle, evento: Evento) -> str:
    corpo = {"calendario": integracao.calendario_id, **corpo_do_evento(evento)}
    return hashlib.sha256(json.dumps(corpo, sort_keys=True, default=str).encode()).hexdigest()


def _gravar(integracao: IntegracaoGoogle, mapa, evento: Evento | None, cli, *, forcar: bool = False) -> None:
    """Põe o mapa e o evento no estado certo: cria, atualiza, apaga — ou não faz nada, se nada mudou."""
    if evento is None:
        if mapa.pk:
            if mapa.evento_id:
                cli.apagar_evento(integracao.calendario_id, mapa.evento_id)
            mapa.delete()
        return
    assinatura = _assinar(integracao, evento)
    if mapa.evento_id and mapa.assinatura == assinatura and not forcar:
        return
    if mapa.evento_id:
        cli.atualizar_evento(integracao.calendario_id, mapa.evento_id, evento)
    else:
        mapa.evento_id = cli.criar_evento(integracao.calendario_id, evento)
    mapa.assinatura = assinatura
    mapa.save()


def _projetar_consulta(integracao, consulta: Consulta, cli, *, forcar: bool = False) -> None:
    mapa = EventoGoogle.objects.filter(consulta=consulta).first() or EventoGoogle(consulta=consulta)
    _gravar(integracao, mapa, evento_esperado_da_consulta(integracao, consulta), cli, forcar=forcar)


def _projetar_chave(integracao, chave: str, evento: Evento | None, cli, *, forcar: bool = False) -> None:
    mapa = SerieGoogle.objects.filter(chave=chave).first() or SerieGoogle(chave=chave)
    _gravar(integracao, mapa, evento, cli, forcar=forcar)


def _projetar_regra(integracao, regra_id: int, cli, *, forcar: bool = False) -> None:
    regra = Recorrencia.objects.filter(pk=regra_id).select_related("caso").first()
    for chave, evento in eventos_esperados_da_regra(integracao, regra, regra_id).items():
        _projetar_chave(integracao, chave, evento, cli, forcar=forcar)


def _projetar_compromisso(integracao, compromisso_id: int, cli, *, forcar: bool = False) -> None:
    compromisso = Compromisso.objects.filter(pk=compromisso_id).first()
    evento = google_series.evento_do_compromisso(compromisso, _desde(integracao)) if compromisso else None
    _projetar_chave(integracao, google_series.chave_do_compromisso(compromisso_id), evento, cli, forcar=forcar)


def _depois_de_salvar_consulta(integracao, consulta: Consulta, cli) -> None:
    _projetar_consulta(integracao, consulta, cli)
    if consulta.recorrencia_id:
        _projetar_regra(integracao, consulta.recorrencia_id, cli)
    # A sessão nova de uma remarcada, quando cadastrada, tira o horário esperado da remarcada do Google.
    for origem in Consulta.objects.filter(estado=Consulta.Estado.REMARCADA, caso_id=consulta.caso_id,
                                          remarcada_para=consulta.inicio).exclude(pk=consulta.pk):
        _projetar_consulta(integracao, origem, cli)


def _reconciliar_tudo(integracao, cli, *, forcar: bool = False) -> int:
    """Deixa o calendário do Polaris igual à agenda: põe o que falta, corrige o que mudou, tira o que sobrou."""
    agora = timezone.now()
    desde = _desde(integracao)
    consultas = Consulta.objects.filter(
        Q(estado=Consulta.Estado.AGENDADA, inicio__gte=agora)
        | Q(estado=Consulta.Estado.REMARCADA, remarcada_para__gte=agora)
        | Q(evento_google__isnull=False)  # as que estão lá e talvez não devessem mais
    ).select_related("caso").distinct()
    for consulta in consultas:
        _projetar_consulta(integracao, consulta, cli, forcar=forcar)

    esperadas: dict[str, Evento | None] = {}
    for regra in Recorrencia.objects.filter(Q(fim__isnull=True) | Q(fim__gt=desde)).select_related("caso"):
        esperadas.update(eventos_esperados_da_regra(integracao, regra, regra.pk))
    for compromisso in Compromisso.objects.filter(Q(fim__isnull=True) | Q(fim__gt=desde)):
        esperadas[google_series.chave_do_compromisso(compromisso.pk)] = (
            google_series.evento_do_compromisso(compromisso, desde))
    for mapa in SerieGoogle.objects.exclude(chave__in=list(esperadas)):
        esperadas[mapa.chave] = None  # a frequência ou o compromisso sumiu ou acabou antes da conexão
    for chave, evento in esperadas.items():
        _projetar_chave(integracao, chave, evento, cli, forcar=forcar)
    return EventoGoogle.objects.count() + SerieGoogle.objects.count()


# --- Entradas públicas (telas e testes) -----------------------------------------------------------------------------

def projetar(consulta: Consulta, cliente=None, *, forcar: bool = False) -> None:
    """Põe (ou tira) a consulta do Google conforme o estado dela. Best-effort: nunca propaga erro."""
    _com_integracao(lambda i, cli: _projetar_consulta(i, consulta, cli, forcar=forcar), cliente)


def projetar_regra(regra_id: int, cliente=None, *, forcar: bool = False) -> None:
    _com_integracao(lambda i, cli: _projetar_regra(i, regra_id, cli, forcar=forcar), cliente)


def projetar_compromisso(compromisso_id: int, cliente=None) -> None:
    _com_integracao(lambda i, cli: _projetar_compromisso(i, compromisso_id, cli), cliente)


def ressincronizar(cliente=None, *, forcar: bool = False) -> int:
    """Para "sincronizar agora" e para o envio logo após conectar. Devolve quantos itens estão no Google.

    `forcar` manda tudo de novo mesmo sem mudança no Polaris — é o que desfaz o que a psicóloga mexeu direto lá.
    """
    return _com_integracao(lambda i, cli: _reconciliar_tudo(i, cli, forcar=forcar), cliente) or 0


def esquecer_mapas() -> None:
    """Ao conectar de novo, o calendário é outro: os ids guardados apontariam para um calendário que não existe."""
    EventoGoogle.objects.all().delete()
    SerieGoogle.objects.all().delete()


def desligar(integracao: IntegracaoGoogle, cliente=None) -> bool:
    """Desliga "Mandar para o Google" (ADR-160): apaga o calendário do Polaris da conta dela e a chave guardada.

    Um calendário parado continuaria tocando alarme de sessão cancelada e guardando nome de paciente no Google sem
    motivo. Devolve se o calendário foi apagado; se o Google falhar, a desconexão acontece mesmo assim e a tela diz
    que ela pode apagar o calendário à mão.

    Com "Trazer" ainda ligado a credencial fica: é a mesma das duas chaves, e o Google não deixa devolver só um
    pedaço dela. O que "Mandar" fazia some (o calendário e os mapas); a leitura continua.
    """
    apagou = True
    if integracao.conectado and integracao.calendario_id:
        cli = cliente or cliente_para(integracao)
        try:
            cli.apagar_calendario(integracao.calendario_id)
        except Exception as erro:
            log.warning("Google Agenda: não deu para apagar o calendário ao desligar (%s).", erro)
            apagou = False
        if not integracao.trazer:
            try:
                cli.revogar()
            except Exception as erro:  # a chave sai do banco de qualquer jeito; revogar é cortesia com a conta dela
                log.info("Google Agenda: a revogação da chave falhou (%s).", erro)
    esquecer_mapas()
    integracao.conectado = False
    if not integracao.trazer:
        integracao.refresh_token = ""
        integracao.escopos = ""
    integracao.calendario_id = ""
    integracao.ultimo_erro = ""
    integracao.save()
    return apagou


def _marcar_ok(integracao: IntegracaoGoogle) -> None:
    integracao.ultima_sincronia = timezone.now()
    integracao.ultimo_erro = ""
    integracao.save(update_fields=["ultima_sincronia", "ultimo_erro"])


def _marcar_falha(integracao: IntegracaoGoogle, mensagem: str) -> None:
    # O erro fica na integração: `fora_de_sincronia` vira True e a tela oferece "sincronizar agora" (ADR-012).
    integracao.ultimo_erro = mensagem[:500]
    integracao.save(update_fields=["ultimo_erro"])
