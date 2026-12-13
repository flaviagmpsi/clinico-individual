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

from agenda import google_api
from agenda.models import IntegracaoGoogle
from atendimentos import google_mudancas, google_sync

_SESSAO_STATE = "google_oauth_state"


def _integracao(request):
    return IntegracaoGoogle.objects.filter(psicologo=request.user).first()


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
        messages.success(request, f"Agenda ligada ao Google (modo simulado). {enviadas} item(ns) enviado(s).")
        return redirect("atendimentos:google")
    estado = secrets.token_urlsafe(24)
    request.session[_SESSAO_STATE] = estado
    return redirect(google_api.url_de_autorizacao(_redirect_uri(request), estado))


@login_required
def callback(request):
    """O retorno do consentimento do Google: troca o código por refresh token, cria o calendário e faz o backfill."""
    esperado = request.session.pop(_SESSAO_STATE, None)
    if not esperado or request.GET.get("state") != esperado:
        messages.error(request, "A autorização do Google não conferiu. Tente conectar de novo.")
        return redirect("atendimentos:google")
    if request.GET.get("error") or "code" not in request.GET:
        messages.error(request, "A conexão com o Google foi cancelada.")
        return redirect("atendimentos:google")
    try:
        refresh_token = google_api.trocar_codigo(request.GET["code"], _redirect_uri(request))
        integracao, _ = IntegracaoGoogle.objects.get_or_create(psicologo=request.user)
        integracao.refresh_token = refresh_token
        integracao.calendario_id = google_api.ClienteGoogle(refresh_token).criar_calendario(google_api.CALENDARIO_NOME)
        integracao.conectado = True
        integracao.conectado_em = timezone.now()
        integracao.ultimo_erro = ""
        integracao.save()
        google_sync.esquecer_mapas()  # calendário novo: os ids antigos apontariam para o que não existe mais
        enviadas = google_sync.ressincronizar()
        messages.success(request, f"Agenda ligada ao Google. {enviadas} item(ns) enviado(s) ao calendário Polaris — Atendimentos.")
    except google_api.ErroDoGoogle as erro:
        messages.error(request, f"Não deu para conectar ao Google: {erro}")
    return redirect("atendimentos:google")


@login_required
def desconectar(request):
    """Desliga "Mandar para o Google" (ADR-160): o calendário do Polaris sai da conta Google dela."""
    if request.method != "POST":
        return redirect("atendimentos:google")
    integracao = _integracao(request)
    if integracao and integracao.conectado:
        if google_sync.desligar(integracao):
            messages.success(request, "Desligado. O calendário Polaris — Atendimentos saiu da sua conta Google; "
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
    messages.success(request, f"Sincronização refeita. {enviadas} item(ns) conferido(s) no Google.")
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
