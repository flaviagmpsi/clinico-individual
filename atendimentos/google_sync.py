"""Projeta cada consulta futura como evento no Google Agenda do psicólogo (E8, ADR-020).

**Mão única e best-effort.** A consulta é a fonte da verdade e **sempre** salva; a projeção no Google é tentada
*depois*, protegida por `try/except` — se falhar, registra o erro na integração ("fora de sincronia") e a tela avisa,
sem nunca derrubar o salvar (ADR-012). Só **consultas futuras previstas** (AGENDADA) viram evento; cancelar, remarcar
ou o tempo passar remove o evento.

Mora em `atendimentos` porque conhece `Consulta`. Lê a config em `agenda.IntegracaoGoogle` e fala com o Google pelo
adaptador `agenda.google_api` (regra 5: `atendimentos` conhece `agenda`, nunca o contrário).
"""

import logging

from django.db import connection, transaction
from django.utils import timezone

from agenda.google_api import ErroDoGoogle, Evento, cliente_para
from agenda.models import IntegracaoGoogle
from atendimentos.models import Consulta, EventoGoogle
from core import contexto, db

log = logging.getLogger(__name__)


def ao_salvar(consulta: Consulta) -> None:
    """Hook do fim de criar/alterar uma consulta: projeta no Google **depois do commit** (best-effort).

    `on_commit` garante que a consulta já está gravada antes de tocar o Google, e que uma chamada lenta ou fora do ar
    não segura a transação aberta. Sem transação em curso, roda na hora.
    """
    _depois_do_commit(lambda: projetar(consulta))


def ao_excluir(consulta: Consulta) -> None:
    """Hook **antes** de excluir a consulta: captura o evento agora (o CASCADE levaria a linha) e o apaga após o commit."""
    mapa = EventoGoogle.objects.filter(consulta=consulta).first()
    evento_id = mapa.evento_id if mapa else ""
    if evento_id:
        _depois_do_commit(lambda: _apagar_evento_por_id(evento_id))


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


def _deve_estar_no_google(consulta: Consulta) -> bool:
    """O valor do recurso é o alarme do que **vai** acontecer: só a consulta prevista e ainda no futuro."""
    return (consulta.estado == Consulta.Estado.AGENDADA
            and consulta.inicio is not None and consulta.inicio >= timezone.now())


def _evento_de(integracao: IntegracaoGoogle, consulta: Consulta) -> Evento:
    nome = str(consulta.caso)  # nomes dos pacientes (ou a descrição do caso); a privacidade decide o que mostrar
    return Evento(titulo=integracao.titulo_do_evento(nome), inicio=consulta.inicio, fim=consulta.fim)


def projetar(consulta: Consulta, cliente=None) -> None:
    """Põe (ou tira) a consulta do Google conforme o estado dela. Best-effort: nunca propaga erro."""
    integracao = _integracao()
    if integracao is None:
        return
    try:
        cli = cliente or cliente_para(integracao)
        if _deve_estar_no_google(consulta):
            _upsert(integracao, consulta, cli)
        else:
            _apagar(integracao, consulta, cli)
        _marcar_ok(integracao)
    except Exception as erro:  # best-effort: o salvar da consulta já aconteceu e não pode falhar por causa do Google
        _marcar_falha(integracao, str(erro))


def remover(consulta: Consulta, cliente=None) -> None:
    """Apaga o evento da consulta **antes** de a consulta ser excluída (o CASCADE levaria a linha, não o evento)."""
    integracao = _integracao()
    if integracao is None:
        return
    try:
        _apagar(integracao, consulta, cliente or cliente_para(integracao))
        _marcar_ok(integracao)
    except Exception as erro:
        _marcar_falha(integracao, str(erro))


def ressincronizar(cliente=None) -> int:
    """Reprojeta todas as consultas futuras — para 'sincronizar agora' e para o backfill logo após conectar."""
    integracao = _integracao()
    if integracao is None:
        return 0
    cli = cliente or cliente_para(integracao)
    futuras = Consulta.objects.filter(estado=Consulta.Estado.AGENDADA, inicio__gte=timezone.now())
    for consulta in futuras:
        projetar(consulta, cliente=cli)
    return futuras.count()


def _upsert(integracao: IntegracaoGoogle, consulta: Consulta, cli) -> None:
    evento = _evento_de(integracao, consulta)
    mapa, _ = EventoGoogle.objects.get_or_create(consulta=consulta)
    if mapa.evento_id:
        cli.atualizar_evento(integracao.calendario_id, mapa.evento_id, evento)
    else:
        mapa.evento_id = cli.criar_evento(integracao.calendario_id, evento)
        mapa.save()


def _apagar(integracao: IntegracaoGoogle, consulta: Consulta, cli) -> None:
    mapa = EventoGoogle.objects.filter(consulta=consulta).first()
    if mapa is None:
        return
    if mapa.evento_id:
        cli.apagar_evento(integracao.calendario_id, mapa.evento_id)
    mapa.delete()


def _marcar_ok(integracao: IntegracaoGoogle) -> None:
    integracao.ultima_sincronia = timezone.now()
    integracao.ultimo_erro = ""
    integracao.save(update_fields=["ultima_sincronia", "ultimo_erro"])


def _apagar_evento_por_id(evento_id: str) -> None:
    """Apaga um evento do Google por id (a consulta e o mapa já foram embora pelo CASCADE). Best-effort."""
    integracao = _integracao()
    if integracao is None:
        return
    try:
        cliente_para(integracao).apagar_evento(integracao.calendario_id, evento_id)
        _marcar_ok(integracao)
    except Exception as erro:
        _marcar_falha(integracao, str(erro))


def _marcar_falha(integracao: IntegracaoGoogle, mensagem: str) -> None:
    # O erro fica na integração: `fora_de_sincronia` vira True e a tela oferece "sincronizar agora" (ADR-012).
    integracao.ultimo_erro = mensagem[:500]
    integracao.save(update_fields=["ultimo_erro"])
