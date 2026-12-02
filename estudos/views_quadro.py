"""Telas do mapa do caso (E11, ADR-152): a página com as três vistas e as chamadas que o quadro faz ao mexer.

A página carrega o estado inteiro do quadro de uma vez, e as três vistas (Quadro, Rede, Texto) são desenhadas no
navegador a partir dele. Cada gesto (criar, mover, ligar, arquivar) é uma chamada curta que grava pelo serviço e
devolve o estado novo: a tela nunca guarda nada que o servidor não tenha confirmado.
"""

import json
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, resolve_url
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.decorators.http import require_POST
from django.views.generic import TemplateView

from core import auditoria, exportacao
from estudos import quadro as mapa
from estudos import servicos
from estudos.models import Area, Cartao, NotaDeEstudo, Quadro, Seta, TipoDeCartao
from pacientes.models import Paciente


def _url_do_mapa(paciente_pk: int, quadro: Quadro | None = None) -> str:
    url = reverse("estudos:mapa", args=[paciente_pk])
    return url + ("?" + urlencode({"quadro": quadro.pk}) if quadro and not quadro.principal else "")


class Mapa(LoginRequiredMixin, TemplateView):
    """A aba "Estudo de caso": o quadro principal (ou o escolhido), ou o convite para começar o primeiro."""

    template_name = "estudos/mapa.html"

    def get_context_data(self, **kwargs):
        paciente = get_object_or_404(Paciente, pk=self.kwargs["pk"])
        quadros = list(mapa.quadros(paciente))
        escolhido = self.request.GET.get("quadro", "")
        quadro = next((q for q in quadros if str(q.pk) == escolhido), None) or next(
            (q for q in quadros if q.principal), quadros[0] if quadros else None)
        contexto = {**super().get_context_data(**kwargs), "paciente": paciente, "quadros": quadros, "quadro": quadro,
                    "tipos": mapa.tipos(), "total_de_notas": servicos.notas_ativas(paciente).count()}
        if quadro is None:
            return contexto
        auditoria.registrar(auditoria.Acao.VER, quadro)
        contexto["dados"] = {
            "estado": mapa.estado(quadro),
            "tipos": mapa.tipos(),
            "rotulos": mapa.rotulos_usados(quadro),
            "gaveta": mapa.gaveta(paciente),
            "urls": _urls(quadro),
            "csrf_cookie": settings.CSRF_COOKIE_NAME,
        }
        return contexto


def _urls(quadro: Quadro) -> dict:
    """Os endereços que o JavaScript chama. `0` é o lugar do id, trocado no navegador."""
    return {
        "cartoes": reverse("estudos:cartao_novo", args=[quadro.pk]),
        "cartao": reverse("estudos:cartao", args=[0]),
        "arquivar": reverse("estudos:cartao_arquivar", args=[0]),
        "restaurar": reverse("estudos:cartao_restaurar", args=[0]),
        "crescer": reverse("estudos:cartao_crescer", args=[0]),
        "setas": reverse("estudos:seta_nova", args=[quadro.pk]),
        "seta": reverse("estudos:seta", args=[0]),
        "seta_apagar": reverse("estudos:seta_apagar", args=[0]),
        "areas": reverse("estudos:area_nova", args=[quadro.pk]),
        "area": reverse("estudos:area", args=[0]),
        "area_remover": reverse("estudos:area_remover", args=[0]),
        "colocar_nota": reverse("estudos:colocar_nota", args=[quadro.pk]),
        "nota": reverse("estudos:nota", args=[0]),
        "nota_editar": reverse("estudos:editar", args=[0]),
        "caderno": reverse("estudos:caderno", args=[quadro.paciente_id]),
        "entrar": resolve_url(settings.LOGIN_URL),
    }


@login_required
@require_POST
def novo_quadro(request, pk):
    paciente = get_object_or_404(Paciente, pk=pk)
    modelo = request.POST.get("modelo") if request.POST.get("modelo") in (
        mapa.MODELO_EM_BRANCO, mapa.MODELO_FORMULACAO) else mapa.MODELO_FORMULACAO
    quadro, erro = mapa.validar(mapa.criar_quadro, paciente, request.POST.get("nome", "").strip(), modelo)
    if erro:
        messages.error(request, erro)
        return redirect("estudos:mapa", pk=paciente.pk)
    return redirect(_url_do_mapa(paciente.pk, quadro))


@login_required
@require_POST
def renomear_quadro(request, pk):
    quadro = get_object_or_404(Quadro, pk=pk)
    _, erro = mapa.validar(mapa.renomear_quadro, quadro, request.POST.get("nome", ""))
    if erro:
        messages.error(request, erro)
    return redirect(_url_do_mapa(quadro.paciente_id, quadro))


# ---------------------------------------------------------------- as chamadas do quadro (JSON)

def _corpo(request) -> dict:
    try:
        return json.loads(request.body or b"{}")
    except ValueError:
        return {}


def _inteiro(valor, padrao=None):
    try:
        return int(round(float(valor)))
    except (TypeError, ValueError):
        return padrao


def _responder(quadro: Quadro, resultado=None, erro: str = "", **extra) -> JsonResponse:
    if erro:
        return JsonResponse({"erro": erro}, status=400)
    corpo = {"estado": mapa.estado(quadro), **extra}
    if resultado is not None and getattr(resultado, "pk", None):
        corpo["id"] = resultado.pk
    return JsonResponse(corpo)


def _tipo(valor) -> str | None:
    return valor if valor in TipoDeCartao.values else None


class _Chamada(LoginRequiredMixin, View):
    """Base das chamadas: só POST, e quem não está logado recebe 403 em JSON, não a tela de login."""

    http_method_names = ["post"]
    raise_exception = True


class NovoCartao(_Chamada):
    def post(self, request, pk):
        quadro = get_object_or_404(Quadro, pk=pk)
        dados = _corpo(request)
        tipo = _tipo(dados.get("tipo")) or TipoDeCartao.LIVRE
        if "area" in dados:  # escrito na vista Texto: vai para baixo do último cartão da área
            area = get_object_or_404(Area, pk=dados["area"], quadro=quadro) if dados["area"] else None
            cartao, erro = mapa.validar(mapa.cartao_na_area, quadro, area, dados.get("texto", ""), tipo)
        else:
            cartao, erro = mapa.validar(mapa.criar_cartao, quadro, dados.get("texto", ""), tipo,
                                        _inteiro(dados.get("x"), 0), _inteiro(dados.get("y"), 0))
        return _responder(quadro, cartao, erro)


class EditarCartao(_Chamada):
    def post(self, request, pk):
        cartao = get_object_or_404(Cartao.objects.select_related("quadro"), pk=pk)
        dados = _corpo(request)
        erro = ""
        if "texto" in dados or "tipo" in dados:
            _, erro = mapa.validar(mapa.editar_cartao, cartao, dados.get("texto"), _tipo(dados.get("tipo")))
        if not erro and "x" in dados and "y" in dados:
            _, erro = mapa.validar(mapa.mover_cartao, cartao, _inteiro(dados["x"], cartao.x),
                                   _inteiro(dados["y"], cartao.y), _inteiro(dados.get("largura")))
        return _responder(cartao.quadro, erro=erro)


class ArquivarCartao(_Chamada):
    def post(self, request, pk):
        cartao = get_object_or_404(Cartao.objects.select_related("quadro"), pk=pk)
        mapa.arquivar_cartao(cartao)
        return _responder(cartao.quadro)


class RestaurarCartao(_Chamada):
    def post(self, request, pk):
        cartao = get_object_or_404(Cartao.objects.select_related("quadro"), pk=pk)
        mapa.restaurar_cartao(cartao)
        return _responder(cartao.quadro)


class CrescerCartao(_Chamada):
    def post(self, request, pk):
        cartao = get_object_or_404(Cartao.objects.select_related("quadro__paciente"), pk=pk)
        nota, erro = mapa.validar(mapa.crescer, cartao)
        if erro:
            return _responder(cartao.quadro, erro=erro)
        return _responder(cartao.quadro, nota=nota.pk)


class NovaSeta(_Chamada):
    def post(self, request, pk):
        quadro = get_object_or_404(Quadro, pk=pk)
        dados = _corpo(request)
        origem = get_object_or_404(Cartao, pk=_inteiro(dados.get("origem")), quadro=quadro)
        destino = get_object_or_404(Cartao, pk=_inteiro(dados.get("destino")), quadro=quadro)
        seta, erro = mapa.validar(mapa.criar_seta, quadro, origem, destino, dados.get("rotulo", ""),
                                  dados.get("sentido") if dados.get("sentido") in Seta.Sentido.values else None,
                                  bool(dados.get("duvida")))
        return _responder(quadro, seta, erro, rotulos=mapa.rotulos_usados(quadro))


class EditarSeta(_Chamada):
    def post(self, request, pk):
        seta = get_object_or_404(Seta.objects.select_related("quadro"), pk=pk)
        dados = _corpo(request)
        _, erro = mapa.validar(
            mapa.editar_seta, seta, dados.get("rotulo"),
            dados.get("sentido") if dados.get("sentido") in Seta.Sentido.values else None,
            bool(dados["duvida"]) if "duvida" in dados else None)
        return _responder(seta.quadro, erro=erro, rotulos=mapa.rotulos_usados(seta.quadro))


class ApagarSeta(_Chamada):
    def post(self, request, pk):
        seta = get_object_or_404(Seta.objects.select_related("quadro"), pk=pk)
        quadro = seta.quadro
        mapa.apagar_seta(seta)
        return _responder(quadro)


class NovaArea(_Chamada):
    def post(self, request, pk):
        quadro = get_object_or_404(Quadro, pk=pk)
        dados = _corpo(request)
        area, erro = mapa.validar(mapa.criar_area, quadro, dados.get("titulo") or "Nova área",
                                  _inteiro(dados.get("x"), 0), _inteiro(dados.get("y"), 0))
        return _responder(quadro, area, erro)


class EditarArea(_Chamada):
    def post(self, request, pk):
        area = get_object_or_404(Area.objects.select_related("quadro"), pk=pk)
        dados = _corpo(request)
        erro = ""
        if "titulo" in dados or "recolhida" in dados:
            _, erro = mapa.validar(mapa.editar_area, area, dados.get("titulo"),
                                   bool(dados["recolhida"]) if "recolhida" in dados else None)
        if not erro and "x" in dados and "y" in dados:
            _, erro = mapa.validar(mapa.mover_area, area, _inteiro(dados["x"], area.x), _inteiro(dados["y"], area.y),
                                   _inteiro(dados.get("largura")), _inteiro(dados.get("altura")))
        return _responder(area.quadro, erro=erro)


class RemoverArea(_Chamada):
    def post(self, request, pk):
        area = get_object_or_404(Area.objects.select_related("quadro"), pk=pk)
        quadro = area.quadro
        mapa.remover_area(area)
        return _responder(quadro)


class ColocarNota(_Chamada):
    def post(self, request, pk):
        quadro = get_object_or_404(Quadro, pk=pk)
        dados = _corpo(request)
        nota = get_object_or_404(NotaDeEstudo, pk=_inteiro(dados.get("nota")), paciente_id=quadro.paciente_id)
        cartao, erro = mapa.validar(mapa.colocar_nota, quadro, nota, _inteiro(dados.get("x"), 0),
                                    _inteiro(dados.get("y"), 0))
        return _responder(quadro, cartao, erro, gaveta=mapa.gaveta(quadro.paciente))


# ---------------------------------------------------------------- transformar texto em quadro

class Transformar(LoginRequiredMixin, TemplateView):
    """Colar um texto corrido, ver a prévia e só então gravar (ADR-152, item 3). Abre no painel lateral."""

    template_name = "estudos/transformar.html"

    def quadro(self) -> Quadro:
        return get_object_or_404(Quadro.objects.select_related("paciente"), pk=self.kwargs["pk"])

    def get_context_data(self, **kwargs):
        quadro = self.quadro()
        return {**super().get_context_data(**kwargs), "quadro": quadro, "paciente": quadro.paciente,
                "origem": _url_do_mapa(quadro.paciente_id, quadro)}

    def post(self, request, *args, **kwargs):
        quadro = self.quadro()
        texto = request.POST.get("texto", "")
        if request.POST.get("confirmar") and texto.strip():
            previa = mapa.gravar_texto(quadro, texto)
            messages.success(request, f"{len(previa.cartoes)} cartões e {len(previa.areas)} áreas no quadro.")
            return redirect(_url_do_mapa(quadro.paciente_id, quadro))
        contexto = self.get_context_data(texto=texto, previa=mapa.ler_texto(texto, quadro) if texto.strip() else None)
        return self.render_to_response(contexto)


# ---------------------------------------------------------------- baixar

class Baixar(LoginRequiredMixin, TemplateView):
    """As opções de baixar o quadro: a vista Texto para a supervisão, ou o `.canvas` para o Obsidian."""

    template_name = "estudos/baixar.html"

    def get_context_data(self, **kwargs):
        quadro = get_object_or_404(Quadro.objects.select_related("paciente"), pk=self.kwargs["pk"])
        return {**super().get_context_data(**kwargs), "quadro": quadro, "paciente": quadro.paciente,
                "iniciais": mapa.iniciais(quadro.paciente.nome),
                "origem": _url_do_mapa(quadro.paciente_id, quadro)}


@login_required
def baixar_arquivo(request, pk, formato):
    quadro = get_object_or_404(Quadro.objects.select_related("paciente"), pk=pk)
    data = timezone.localdate()
    if formato == "canvas":
        conteudo, tipo, extensao = mapa.json_canvas(quadro).encode("utf-8"), "application/json", "canvas"
    elif formato in ("pdf", "docx"):
        folha = mapa.folha_do_texto(quadro, request.user, com_nome=request.GET.get("nome") == "inteiro")
        if formato == "pdf":
            conteudo, tipo, extensao = exportacao.gerar_pdf(folha), exportacao.TIPO_PDF, "pdf"
        else:
            conteudo, tipo, extensao = exportacao.gerar_docx(folha), exportacao.TIPO_DOCX, "docx"
    else:
        return HttpResponse(status=404)
    auditoria.registrar(auditoria.Acao.EXPORTAR, quadro)
    resposta = HttpResponse(conteudo, content_type=tipo)
    # O nome do arquivo não leva o nome do paciente: arquivo baixado circula, e o nome de arquivo aparece em tudo.
    resposta["Content-Disposition"] = f'attachment; filename="estudo-de-caso-{quadro.pk}-{data:%Y-%m-%d}.{extensao}"'
    return resposta
