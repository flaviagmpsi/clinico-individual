"""O motor dos lembretes (ADR-144): o cron chama, ele decide quem está na hora e envia pelo adaptador.

Roda **fora** do ciclo de requisição de um usuário — a rota do cron é anônima. Então ele mesmo faz a ponte que o
middleware faz para uma requisição autenticada: lê a lista de psicólogos como `hamilton_web` (o único papel que
enxerga a tabela de login sem escopo), desce para `hamilton_app` e, por psicólogo, define o escopo no Python
(`contexto`) e no Postgres (`db.aplicar_escopo`) — as três camadas da ADR-001. Exige uma transação aberta: a rota
a tem pelo middleware; o comando a abre com `transaction.atomic`.

Idempotente (RF08): antes de enviar confere o `LembreteEnviado`; depois de enviar, registra. Em modo simulado o
adaptador não toca a Meta — ainda assim registramos, para o cron não ficar "reenviando" a cada 15 minutos.
"""

import hashlib
import logging
from collections import namedtuple
from datetime import datetime, time, timedelta

from django.conf import settings
from django.utils import timezone

from agenda.pausas import pausa_em
from atendimentos.hoje import sessoes_de_hoje
from atendimentos.models import Consulta
from atendimentos.servicos import sessoes_previstas, sessoes_remarcadas
from contas.models import Psicologo
from core import contexto, db
from core.generos import generizar
from financeiro.servicos import cobrancas_em_aberto
from lembretes import meta
from lembretes.models import LembreteEnviado
from pacientes.models import Paciente
from prontuarios.servicos import prontuarios_pendentes

logger = logging.getLogger("lembretes")

# Quanto tempo depois do "momento do lembrete" o sistema ainda dispara, se o cron não tiver pego na hora exata. Cobre
# atrasos/hiccups do cron (que roda a cada ~15 min) sem reenviar (a idempotência garante uma vez só) e, de quebra,
# honra o "não envia retroativo" (ADR-144, RF09): sessão cuja hora de lembrete passou faz tempo não recebe nada.
_MARGEM_LEMBRETE = timedelta(hours=1)


def disparar(agora=None) -> dict:
    """Varre os psicólogos com WhatsApp ligado e envia o que está na hora. Devolve a contagem por tipo.

    **Precisa de uma transação aberta** (SET LOCAL ROLE e set_config só valem dentro de uma)."""
    agora = agora or timezone.now()
    # Lida como a superfície anônima: `hamilton_web` enxerga a tabela de login inteira; é daqui que sai a lista.
    psicologos = list(Psicologo.objects.filter(whatsapp_ligado=True))
    db.assumir_papel_da_aplicacao()  # a partir daqui o domínio é acessível, trancado pela variável de tenant
    contagem = {"agenda_do_dia": 0, "pendencias_da_semana": 0, "lembrete_compromisso": 0, "aviso_pagamento": 0}
    for psicologo in psicologos:
        contexto.definir(psicologo.pk)
        db.aplicar_escopo(psicologo.pk)
        try:
            if _agenda_da_manha(psicologo, agora):
                contagem["agenda_do_dia"] += 1
            if _pendencias_da_semana(psicologo, agora):
                contagem["pendencias_da_semana"] += 1
            contagem["lembrete_compromisso"] += _lembretes_de_sessao(psicologo, agora)
            contagem["aviso_pagamento"] += _avisos_de_pagamento(psicologo, agora)
        finally:
            contexto.definir(None)
    return contagem


def _primeiro_nome(psicologo) -> str:
    return (psicologo.nome_completo or psicologo.email).split()[0]


def _horarios_em_texto(horarios: list) -> str:
    """Lê a lista de horários como uma frase: "09:00", "09:00 e 10:00", "09:00, 10:00 e 15:00"."""
    if len(horarios) <= 1:
        return horarios[0] if horarios else ""
    return f"{', '.join(horarios[:-1])} e {horarios[-1]}"


def _ja_saiu(assunto: str) -> bool:
    return LembreteEnviado.objects.filter(assunto=assunto).exists()


def _registrar(assunto: str, envio: meta.Envio) -> None:
    LembreteEnviado.objects.get_or_create(
        assunto=assunto, defaults={"simulado": envio.simulado, "wamid": envio.id_mensagem or ""})


def _agenda_da_manha(psicologo, agora) -> bool:
    """Resumo da agenda de hoje, uma vez por dia, a partir do horário configurado. Dia vazio não vira WhatsApp.

    Leva a agenda **como ela vai acontecer** na hora em que sai (Flávia, 2026-12-08): a remarcada conta só no
    horário novo, se for hoje (ADR-158, pela agenda do painel), e o que não vai acontecer — remarcada sem data nova,
    cancelada — não conta. Remarcada depois de o resumo sair não gera outro: é um por dia.
    """
    if not psicologo.whatsapp_agenda_manha:
        return False
    if pausa_em(timezone.localdate(agora)):  # ADR-157: de férias, a psicóloga não recebe a agenda do dia
        return False
    if timezone.localtime(agora).time() < psicologo.whatsapp_agenda_manha_hora:
        return False
    assunto = f"agenda_do_dia:{timezone.localdate(agora).isoformat()}"
    if _ja_saiu(assunto):
        return False
    sessoes = [item for item in sessoes_de_hoje(agora) if _vai_acontecer(item)]
    if not sessoes:
        return False
    # Todos os horários do dia, sem nome de paciente (ADR-144: o WhatsApp nunca leva conteúdo clínico). Ordenados —
    # "%H:%M" com zero à esquerda ordena na ordem do relógio.
    horarios = sorted(timezone.localtime(item.inicio).strftime("%H:%M") for item in sessoes)
    n = len(sessoes)
    contagem = "1 sessão" if n == 1 else f"{n} sessões"
    envio = meta.enviar_modelo(psicologo.telefone, "resumo_da_agenda",
                               [_primeiro_nome(psicologo), contagem, _horarios_em_texto(horarios)])
    if envio.ok:
        _registrar(assunto, envio)
        return True
    logger.warning("agenda_do_dia não saiu para o psicólogo %s: %s", psicologo.pk, envio.erro)
    return False


# A agenda do painel mostra estas com a situação ao lado, para a psicóloga ver o que mudou; o resumo conta sessões que
# vão acontecer, e estas não vão.
_NAO_ACONTECEM = {Consulta.Estado.REMARCADA, Consulta.Estado.CANCELADA_CLIENTE, Consulta.Estado.CANCELADA_PROFISSIONAL}


def _vai_acontecer(item) -> bool:
    return item.consulta is None or item.consulta.estado not in _NAO_ACONTECEM


def _pendencias_da_semana(psicologo, agora) -> bool:
    """Resumo das pendências, uma vez por semana, no dia e horário configurados (RF14).

    Sai **também com a semana em dia** ("0 prontuários e 0 cobranças"). Antes, a semana limpa não virava WhatsApp, e
    quem ligou o resumo passava semanas sem receber nada, sem ter como saber se estava funcionando (Alice,
    2026-12-04). Saber que está tudo em dia também é o resumo.
    """
    if not psicologo.whatsapp_pendencias_semana:
        return False
    if pausa_em(timezone.localdate(agora)):  # ADR-157: nem o resumo das pendências, enquanto durar a pausa
        return False
    local = timezone.localtime(agora)
    if local.weekday() != psicologo.whatsapp_pendencias_dia or local.time() < psicologo.whatsapp_pendencias_hora:
        return False
    assunto = f"pendencias:{local.date().isoformat()}"
    if _ja_saiu(assunto):
        return False
    # As mesmas contas do bloco Pendências do Painel, lidas das mesmas funções, sem passar pelo Painel (ADR-168):
    # prontuário por escrever, e cobrança vencida mais a que existe com prazo correndo.
    hoje = local.date()
    prontuarios = len(prontuarios_pendentes())
    cobrancas = sum(1 for c in cobrancas_em_aberto(hoje) if c.vencida(hoje) or c.pendente(hoje))
    envio = meta.enviar_modelo(psicologo.telefone, "pendencias_da_semana",
                               [_primeiro_nome(psicologo), prontuarios, cobrancas])
    if envio.ok:
        _registrar(assunto, envio)
        return True
    logger.warning("pendencias_da_semana não saiu para o psicólogo %s: %s", psicologo.pk, envio.erro)
    return False


def _primeiro_nome_de(paciente) -> str:
    return (paciente.nome_social or paciente.nome).split()[0]


def _meia_noite(dia):
    return timezone.make_aware(datetime.combine(dia, time.min))


def _lembretes_de_sessao(psicologo, agora) -> int:
    """Lembrete de confirmação ao paciente, X horas antes de cada sessão (RF07). Um por sessão (idempotente).

    As sessões vêm de três lugares, os mesmos que a agenda mostra como "vai acontecer": a frequência
    (`sessoes_previstas`), as avulsas marcadas como futuras (estado AGENDADA) e o horário novo das remarcadas
    (`sessoes_remarcadas`, ADR-068). Sem o terceiro, a remarcada ficava sem lembrete: a data original sai da previsão
    por já estar cadastrada, e a nova não estava em lugar nenhum. Cada participante do caso com **opt-in,
    consentimento e telefone** recebe (RF10). Dispara quando `agora` cai na janela do lembrete
    `[inicio - antecedência, + margem)` — o que também honra o "não retroativo" (RF09).

    **A remarcada é a exceção do RF09** (Flávia, 2026-12-04): a janela dela vai até a sessão começar. Remarcar com
    menos antecedência que a configurada ("amanhã" virou "hoje à tarde") faria a janela já ter passado quando a
    remarcação é registrada, e a sessão nova ficaria sem lembrete. Assim, ela sai no primeiro disparo depois de
    registrada a remarcação, desde que a sessão nova ainda não tenha começado. A chave leva dia e hora da sessão,
    então o lembrete que já saiu para a original nunca bloqueia o da nova.

    **Lembrete ligado tarde** (Flávia, 2026-12-08), mesma regra: se a psicóloga ligou o lembrete (ou mudou a
    antecedência) depois da hora do aviso de uma sessão, ele sai no primeiro disparo seguinte, desde que a sessão
    ainda não tenha começado. Antes, essa sessão ficava sem lembrete, e parecia que ligar não tinha funcionado.
    """
    hoje = timezone.localdate(agora)
    fim = hoje + timedelta(days=8)  # cobre a maior antecedência (168h = 7 dias)
    ocorrencias = [(s.inicio, s.caso, s.modalidade, False) for s in sessoes_previstas(hoje, fim)]
    ocorrencias += [(s.inicio, s.caso, s.modalidade, True) for s in sessoes_remarcadas(hoje, fim)]
    futuras = (Consulta.objects.filter(estado=Consulta.Estado.AGENDADA, inicio__gt=agora, inicio__lt=_meia_noite(fim))
               .select_related("caso").prefetch_related("caso__pacientes"))
    ocorrencias += [(c.inicio, c.caso, c.modalidade, False) for c in futuras]

    enviados = 0
    for inicio, caso, modalidade, remarcada in ocorrencias:
        for paciente in caso.pacientes.all():
            if not (paciente.whatsapp_lembrete_sessao and paciente.whatsapp_consentimento_em and paciente.telefone):
                continue
            momento = inicio - timedelta(hours=paciente.whatsapp_antecedencia_horas)
            ligado_tarde = (paciente.whatsapp_lembrete_ajustado_em is not None
                            and paciente.whatsapp_lembrete_ajustado_em > momento)
            limite = inicio if (remarcada or ligado_tarde) else min(momento + _MARGEM_LEMBRETE, inicio)
            if not (momento <= agora < limite):
                continue
            assunto = f"sessao:{paciente.pk}:{timezone.localtime(inicio).strftime('%Y%m%d%H%M')}"
            if _ja_saiu(assunto):
                continue
            local = timezone.localtime(inicio)
            envio = meta.enviar_modelo(paciente.telefone, "lembrete_compromisso", [
                _primeiro_nome_de(paciente), psicologo.nome_completo,
                local.strftime("%d/%m"), local.strftime("%H:%M"),
                "online" if modalidade == Paciente.Modalidade.ONLINE else "presencialmente"])
            if envio.ok:
                _registrar(assunto, envio)
                enviados += 1
            else:
                logger.warning("lembrete_compromisso não saiu para o paciente %s: %s", paciente.pk, envio.erro)
    return enviados


# ── A resposta do paciente (RF11, RF12) ─────────────────────────────────────────────────────────────────────────
#
# O paciente clica [Sim]/[Não] no `lembrete_compromisso`. A Meta chama o webhook, que corre anônimo (`hamilton_web`).
# A resposta volta com `context.id` = o `wamid` da mensagem que enviamos — é a chave que liga o clique de volta à
# sessão e, por ela, ao psicólogo dono. Como `wamid` é único no mundo, só um tenant tem aquele `LembreteEnviado`:
# descemos psicólogo a psicólogo (a mesma ponte do cron) e paramos no que reconhece a mensagem.
#
# RF12: a resposta **não cria nem altera** consulta, presença ou cobrança (ADR-060). Só avisa o psicólogo e agradece
# ao paciente. Nada clínico sai: ao psicólogo, primeiro nome + a hora; ao paciente, texto fixo de cortesia.

_Resposta = namedtuple("_Resposta", "context_id de confirmou")

_AGRADECE = "Agradecemos sua confirmação."


def _remarcar(psicologo) -> str:
    """A resposta ao "Não" concorda com quem atende; sem gênero escolhido, diz o nome."""
    quem = generizar(psicologo, "Sua psicóloga", "Seu psicólogo", psicologo.nome_completo or "Quem atende você")
    return f"Agradecemos o aviso. {quem} vai entrar em contato com você para remarcar."


def processar_webhook(payload: dict) -> dict:
    """Lê o que a Meta mandou e responde a cada Sim/Não. Idempotente — a Meta reenvia até receber 200.

    **Precisa de uma transação aberta** (a view anônima a tem pelo middleware), como o `disparar`."""
    respostas = [r for r in _respostas_do_payload(payload) if r.context_id]
    resultado = {"confirmou": 0, "nao_vem": 0, "ignoradas": 0}
    if not respostas:
        return resultado
    psicologos = list(Psicologo.objects.all())  # como `hamilton_web`: a lista de tenants sai daqui
    db.assumir_papel_da_aplicacao()
    for psicologo in psicologos:
        if not respostas:
            break
        contexto.definir(psicologo.pk)
        db.aplicar_escopo(psicologo.pk)
        try:
            respostas = [r for r in respostas if not _resolver(psicologo, r, resultado)]
        finally:
            contexto.definir(None)
    resultado["ignoradas"] = len(respostas)
    return resultado


def _respostas_do_payload(payload: dict):
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            valor = change.get("value") or {}
            numero = (valor.get("metadata") or {}).get("phone_number_id", "")
            # Confere que a mensagem chegou no **nosso** número. Em dev/simulado o id não está configurado — aí não há
            # o que conferir e seguimos (nenhum envio real acontece de qualquer modo).
            if settings.WHATSAPP_PHONE_NUMBER_ID and numero != settings.WHATSAPP_PHONE_NUMBER_ID:
                continue
            for mensagem in valor.get("messages") or []:
                resposta = _extrair(mensagem)
                if resposta:
                    yield resposta


def _extrair(mensagem: dict) -> _Resposta | None:
    """Tira da mensagem a resposta de botão. `None` para qualquer outra coisa (texto solto, mídia, status)."""
    context_id = (mensagem.get("context") or {}).get("id", "")
    de = mensagem.get("from", "")
    tipo = mensagem.get("type")
    if tipo == "button":
        rotulo = (mensagem.get("button") or {}).get("text", "")
    elif tipo == "interactive":
        rotulo = ((mensagem.get("interactive") or {}).get("button_reply") or {}).get("title", "")
    else:
        return None
    confirmou = _e_sim(rotulo)
    if confirmou is None:
        return None
    return _Resposta(context_id=context_id, de=de, confirmou=confirmou)


def _e_sim(rotulo: str) -> bool | None:
    """Os botões do modelo são **Sim**/**Não**. True para sim, False para não, `None` se não reconhecer."""
    texto = (rotulo or "").strip().lower()
    if texto.startswith("sim"):
        return True
    if texto.startswith("n"):  # "não"/"nao"
        return False
    return None


def _resolver(psicologo, resposta: _Resposta, resultado: dict) -> bool:
    """Tenta tratar a resposta neste tenant. True se a mensagem é daqui (tratada ou já tratada antes)."""
    lembrete = LembreteEnviado.objects.filter(wamid=resposta.context_id).first()
    if lembrete is None:
        return False  # não é deste psicólogo — tenta o próximo
    chave = f"resposta:{hashlib.sha1(resposta.context_id.encode()).hexdigest()[:24]}"
    if _ja_saiu(chave):
        return True  # a Meta reenviou; já respondemos
    paciente = _paciente_do_assunto(lembrete.assunto)
    if paciente is None:
        return True
    if paciente.telefone and resposta.de and not meta.mesmo_numero(resposta.de, paciente.telefone):
        # Não deveria acontecer — o `wamid` já identifica a mensagem com exatidão. Fica como diagnóstico, tolerante
        # ao 9º dígito para não disparar alarme falso por formatação (RF16). Seguimos: o `wamid` é a verdade.
        logger.warning("resposta de %s não casa com o telefone do paciente %s", resposta.de, paciente.pk)
    hora = _hora_do_assunto(lembrete.assunto)
    primeiro = _primeiro_nome_de(paciente)
    avisar = psicologo.whatsapp_ligado and psicologo.whatsapp_confirmacoes
    if resposta.confirmou:
        if avisar:
            meta.enviar_modelo(psicologo.telefone, "paciente_confirmou", [primeiro, hora])
        meta.enviar_texto(paciente.telefone, _AGRADECE)
        resultado["confirmou"] += 1
    else:
        if avisar:
            meta.enviar_modelo(psicologo.telefone, "paciente_nao_vem", [primeiro, hora])
        meta.enviar_texto(paciente.telefone, _remarcar(psicologo))
        resultado["nao_vem"] += 1
    _registrar(chave, meta.Envio(ok=True, simulado=settings.WHATSAPP_SIMULADO))
    return True


def _paciente_do_assunto(assunto: str):
    """O paciente que gerou o lembrete, a partir do assunto `sessao:{pk}:{carimbo}`."""
    partes = assunto.split(":")
    if len(partes) >= 2 and partes[0] == "sessao" and partes[1].isdigit():
        return Paciente.objects.filter(pk=int(partes[1])).first()
    return None


def _hora_do_assunto(assunto: str) -> str:
    """A hora da sessão (HH:MM) a partir do carimbo `YYYYMMDDHHMM` no assunto. Vazia se não der para ler."""
    partes = assunto.split(":")
    carimbo = partes[2] if len(partes) >= 3 else ""
    return f"{carimbo[8:10]}:{carimbo[10:12]}" if len(carimbo) >= 12 else ""


def _avisos_de_pagamento(psicologo, agora) -> int:
    """Aviso ao paciente no dia do vencimento de uma cobrança em aberto (RF13), identificando o psicólogo.

    Só no **dia do vencimento** (não retroativo, não antecipado) e só de cobrança ainda em aberto. Cada paciente do
    caso com **opt-in de aviso, consentimento e telefone** recebe; idempotente por cobrança e paciente — o cron
    roda a cada ~15 min e não repete. Nada clínico sai: só o primeiro nome do paciente, o nome do psicólogo e a data.
    """
    hoje = timezone.localdate(agora)
    enviados = 0
    for cobranca in cobrancas_em_aberto(hoje):
        if cobranca.vencimento != hoje:
            continue
        chave = f"mensalidade:{cobranca.mes:%Y%m}" if cobranca.e_mensalidade else f"sessao:{cobranca.consulta.pk}"
        for paciente in cobranca.caso.pacientes.all():
            if not (paciente.whatsapp_aviso_pagamento and paciente.whatsapp_consentimento_em and paciente.telefone):
                continue
            assunto = f"pagamento:{chave}:{paciente.pk}"
            if _ja_saiu(assunto):
                continue
            envio = meta.enviar_modelo(paciente.telefone, "aviso_pagamento", [
                _primeiro_nome_de(paciente), psicologo.nome_completo, cobranca.vencimento.strftime("%d/%m")])
            if envio.ok:
                _registrar(assunto, envio)
                enviados += 1
    return enviados
