"""A tela de integração com o Google Agenda e o fluxo OAuth (E8, ADR-020).

Mora em `atendimentos` porque conectar dispara o **backfill** das consultas futuras (`google_sync.ressincronizar`).
A config vive em `agenda.IntegracaoGoogle`; o OAuth e o Calendar, em `agenda.google_api`. Nenhuma credencial no
código — `client id/secret` vêm do ambiente. Em **modo simulado** (sem credenciais) o "conectar" usa o cliente fake,
para a tela e o backfill serem testáveis sem o Google.
"""

import secrets

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.generic import TemplateView

from agenda import google_api, google_leitura
from agenda.models import IntegracaoGoogle
from atendimentos import google_mudancas, google_sync

_SESSAO_STATE = "google_oauth_state"
# Qual chave pediu a permissão: o retorno do Google é um só para as duas (ADR-160).
_SESSAO_PEDIDO = "google_oauth_pedido"
_MANDAR, _TRAZER = "mandar", "trazer"


def _integracao(request):
    return IntegracaoGoogle.objects.filter(psicologo=request.user).first()


def _itens(quantos: int, participio: str) -> str:
    """"1 item enviado", "3 itens enviados": o recado concorda com o número, sem "item(ns)" (ADR-166)."""
    if quantos == 1:
        return f"1 item {participio}"
    return f"{quantos} itens {participio}s"


def _redirect_uri(request) -> str:
    return request.build_absolute_uri(reverse("atendimentos:google_callback"))


class IntegracaoGoogleView(LoginRequiredMixin, TemplateView):
    template_name = "atendimentos/google.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto["integracao"] = _integracao(self.request)
        contexto["simulado"] = settings.GOOGLE_AGENDA_SIMULADO
        contexto["privacidades"] = IntegracaoGoogle.Privacidade.choices
        # Aqui a leitura do Google é feita na hora, sem JavaScript: é a tela de quem foi ver o Google de propósito.
        contexto["mudancas"] = google_mudancas.detectar()
        contexto["voltar"] = reverse("atendimentos:google")
        integracao = contexto["integracao"]
        if integracao and integracao.trazer:
            # Os nomes das agendas vêm do Google agora, como os títulos: o banco só tem os ids.
            try:
                contexto["agendas"] = google_leitura.agendas_para_escolher()
            except google_api.ErroDoGoogle:
                contexto["agendas_recado"] = "Não foi possível ler a lista das suas agendas no Google agora."
        return contexto


@login_required
def conectar(request):
    """Inicia a conexão. Em modo simulado, conecta direto com um calendário fake (para ver o fluxo e o backfill)."""
    integracao, _ = IntegracaoGoogle.objects.get_or_create(psicologo=request.user)
    if settings.GOOGLE_AGENDA_SIMULADO:
        cliente = google_api.cliente_para(integracao)
        integracao.calendario_id = cliente.criar_calendario(google_api.CALENDARIO_NOME)
        integracao.refresh_token = "simulado"
        integracao.conectado = True
        integracao.conectado_em = timezone.now()
        integracao.ultimo_erro = ""
        integracao.save()
        google_sync.esquecer_mapas()
        enviadas = google_sync.ressincronizar()
        messages.success(request, f"Agenda ligada ao Google (modo simulado). {_itens(enviadas, 'enviado')}.")
        return redirect("atendimentos:google")
    return _pedir_permissao(request, _MANDAR)


def _pedir_permissao(request, pedido: str):
    estado = secrets.token_urlsafe(24)
    request.session[_SESSAO_STATE] = estado
    request.session[_SESSAO_PEDIDO] = pedido
    escopos = google_api.ESCOPOS_TRAZER if pedido == _TRAZER else google_api.ESCOPOS_MANDAR
    return redirect(google_api.url_de_autorizacao(_redirect_uri(request), estado, escopos))


@login_required
def ligar_trazer(request):
    """Liga "Trazer" (ADR-160): pede ao Google a leitura da agenda dela. A tela já explicou o que vem antes."""
    if request.method != "POST":
        return redirect("atendimentos:google")
    integracao, _ = IntegracaoGoogle.objects.get_or_create(psicologo=request.user)
    if settings.GOOGLE_AGENDA_SIMULADO:
        integracao.refresh_token = integracao.refresh_token or "simulado"
        integracao.escopos = " ".join(google_api.ESCOPOS_TRAZER)
        integracao.trazer = True
        integracao.save()
        integracao.agendas_trazidas = google_leitura.agendas_iniciais()
        integracao.save()
        messages.success(request, "Trazendo do Google (modo simulado, com compromissos de exemplo).")
        return redirect("atendimentos:google")
    return _pedir_permissao(request, _TRAZER)


@login_required
def desligar_trazer(request):
    if request.method != "POST":
        return redirect("atendimentos:google")
    integracao = _integracao(request)
    if integracao and integracao.trazer:
        google_leitura.desligar_trazer(integracao)
        messages.success(request, "Desligado. O Polaris parou de ler seu Google; nada do que foi lido ficou guardado.")
    return redirect("atendimentos:google")


@login_required
def escolher_agendas(request):
    if request.method != "POST":
        return redirect("atendimentos:google")
    integracao = _integracao(request)
    if integracao and integracao.trazer:
        try:
            escolhidas = google_leitura.escolher_agendas(integracao, request.POST.getlist("agenda"))
        except google_api.ErroDoGoogle:
            messages.error(request, "O Google não respondeu agora. Tente de novo daqui a pouco.")
            return redirect("atendimentos:google")
        if escolhidas:
            messages.success(request, "Agendas atualizadas.")
        else:
            messages.warning(request, "Nenhuma agenda escolhida: o Polaris não vai trazer nada até você marcar uma.")
    return redirect("atendimentos:google")


@login_required
def callback(request):
    """O retorno do consentimento do Google: troca o código por refresh token, cria o calendário e faz o backfill."""
    esperado = request.session.pop(_SESSAO_STATE, None)
    pedido = request.session.pop(_SESSAO_PEDIDO, _MANDAR)
    if not esperado or request.GET.get("state") != esperado:
        messages.error(request, "A autorização do Google não conferiu. Tente conectar de novo.")
        return redirect("atendimentos:google")
    if request.GET.get("error") or "code" not in request.GET:
        messages.error(request, "A conexão com o Google foi cancelada.")
        return redirect("atendimentos:google")
    if pedido == _TRAZER:
        return _depois_de_permitir_trazer(request)
    try:
        autorizacao = google_api.trocar_codigo(request.GET["code"], _redirect_uri(request))
        refresh_token = autorizacao.refresh_token
        integracao, _ = IntegracaoGoogle.objects.get_or_create(psicologo=request.user)
        integracao.refresh_token = refresh_token
        integracao.escopos = autorizacao.escopos
        integracao.calendario_id = google_api.ClienteGoogle(refresh_token).criar_calendario(google_api.CALENDARIO_NOME)
        integracao.conectado = True
        integracao.conectado_em = timezone.now()
        integracao.ultimo_erro = ""
        integracao.save()
        google_sync.esquecer_mapas()  # calendário novo: os ids antigos apontariam para o que não existe mais
        enviadas = google_sync.ressincronizar()
        messages.success(request, f"Agenda ligada ao Google. {_itens(enviadas, 'enviado')} ao calendário “Polaris — Atendimentos”.")
    except google_api.ErroDoGoogle as erro:
        messages.error(request, f"Não deu para conectar ao Google. {erro}")
    return redirect("atendimentos:google")


def _depois_de_permitir_trazer(request):
    """O retorno da permissão de ler. A tela do Google deixa desmarcar cada pedido: sem a leitura, não liga."""
    try:
        autorizacao = google_api.trocar_codigo(request.GET["code"], _redirect_uri(request), google_api.ESCOPOS_TRAZER)
    except google_api.ErroDoGoogle as erro:
        messages.error(request, f"Não deu para ligar ao Google. {erro}")
        return redirect("atendimentos:google")
    integracao, _ = IntegracaoGoogle.objects.get_or_create(psicologo=request.user)
    if not google_api.concedeu_trazer(autorizacao.escopos):
        if integracao.conectado:  # a credencial nova continua valendo para "Mandar"
            integracao.refresh_token, integracao.escopos = autorizacao.refresh_token, autorizacao.escopos
            integracao.save()
        messages.error(request, "O Google não deu a permissão de ver seus eventos. Na tela dele, as duas caixas "
                                "precisam ficar marcadas. Tente ligar de novo.")
        return redirect("atendimentos:google")
    # A autorização incremental devolve uma credencial que vale para tudo o que ela já tinha dado: a de "Mandar" junto.
    integracao.refresh_token, integracao.escopos = autorizacao.refresh_token, autorizacao.escopos
    integracao.trazer = True
    integracao.save()
    try:
        integracao.agendas_trazidas = google_leitura.agendas_iniciais()
        integracao.save(update_fields=["agendas_trazidas"])
        messages.success(request, "Pronto: seus compromissos do Google aparecem na agenda. Escolha abaixo quais "
                                  "agendas entram.")
    except google_api.ErroDoGoogle:
        messages.warning(request, "Ligado, mas a lista das suas agendas não carregou agora. Escolha abaixo "
                                  "quais entram quando ela aparecer.")
    return redirect("atendimentos:google")


@login_required
def desconectar(request):
    """Desliga "Mandar para o Google" (ADR-160): o calendário do Polaris sai da conta Google dela."""
    if request.method != "POST":
        return redirect("atendimentos:google")
    integracao = _integracao(request)
    if integracao and integracao.conectado:
        if google_sync.desligar(integracao):
            messages.success(request, "Desligado. O calendário “Polaris — Atendimentos” saiu da sua conta Google, e "
                                      "sua agenda no Polaris continua igual.")
        else:
            messages.warning(request, "Desligado, mas o Google não deixou apagar o calendário agora. Apague "
                                      "\"Polaris — Atendimentos\" no Google Agenda, em Configurações › o calendário › "
                                      "Remover calendário.")
    return redirect("atendimentos:google")


@login_required
def sincronizar(request):
    if request.method != "POST":
        return redirect("atendimentos:google")
    enviadas = google_sync.ressincronizar(forcar=True)
    messages.success(request, f"Sincronização refeita. {_itens(enviadas, 'conferido')} no Google.")
    return redirect("atendimentos:google")


@login_required
def privacidade(request):
    if request.method != "POST":
        return redirect("atendimentos:google")
    integracao = _integracao(request)
    escolha = request.POST.get("privacidade")
    if integracao and escolha in IntegracaoGoogle.Privacidade.values:
        integracao.privacidade = escolha
        integracao.save()
        if integracao.conectado:
            google_sync.ressincronizar()  # reescreve os títulos dos eventos com a nova regra
        messages.success(request, "Como o nome aparece no evento foi atualizado.")
    return redirect("atendimentos:google")


def _voltar(request) -> str:
    """De volta à tela de onde o pedido veio — nunca a outra (ADR-140) e nunca a outro site."""
    alvo = request.POST.get("voltar") or request.GET.get("voltar") or ""
    if url_has_allowed_host_and_scheme(alvo, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return alvo
    return reverse("atendimentos:agenda")


@login_required
def mudancas(request):
    """O aviso do que ela mexeu no Google (ADR-160). A agenda pede depois de abrir, para a leitura não atrasá-la."""
    return render(request, "atendimentos/_mudancas_google.html",
                  {"mudancas": google_mudancas.detectar(), "voltar": _voltar(request)})


@login_required
def resolver_mudanca(request):
    if request.method != "POST":
        return redirect("atendimentos:agenda")
    try:
        messages.success(request, google_mudancas.resolver(request.POST.get("evento", ""),
                                                           request.POST.get("escolha", "")))
    except ValidationError as erro:
        messages.error(request, " ".join(erro.messages))
    return redirect(_voltar(request))
