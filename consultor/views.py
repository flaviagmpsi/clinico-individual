"""A curadoria do acervo (ADR-149, item 3): tela só da equipe do Polaris, não da psicóloga.

Quem não é da curadoria recebe 404, e não 403 — a psicóloga não precisa saber que esta tela existe. A trava de
verdade está no banco (RLS da migração 0003); esta é a da porta.
"""

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.views import View
from django.views.generic import TemplateView

from consultor import busca, curadoria
from consultor.forms import DocumentoForm, RevogarForm
from consultor.models import Documento


class SoCuradoria(LoginRequiredMixin):
    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not request.user.is_superuser:
            raise Http404
        return super().dispatch(request, *args, **kwargs)


class Acervo(SoCuradoria, TemplateView):
    template_name = "consultor/acervo.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        documentos = Documento.objects.all()
        situacao = self.request.GET.get("situacao", "")
        if situacao in Documento.Situacao.values:
            documentos = documentos.filter(situacao=situacao)
        contexto.update(documentos=documentos, situacao=situacao, situacoes=Documento.Situacao.choices)
        return contexto


class NovoDocumento(SoCuradoria, TemplateView):
    template_name = "consultor/documento_form.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto.setdefault("form", DocumentoForm())
        return contexto

    def post(self, request):
        form = DocumentoForm(request.POST)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))
        documento = form.save()
        quantos = curadoria.recortar(documento)
        messages.success(request, f"Rascunho criado com {quantos} trechos. Confira o corte antes de publicar.")
        return redirect("consultor:documento", pk=documento.pk)


class EditarDocumento(SoCuradoria, TemplateView):
    template_name = "consultor/documento_form.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        documento = get_object_or_404(Documento, pk=self.kwargs["pk"])
        contexto.setdefault("form", DocumentoForm(instance=documento))
        contexto["documento"] = documento
        return contexto

    def post(self, request, pk):
        documento = get_object_or_404(Documento, pk=pk)
        texto_antes = documento.texto
        form = DocumentoForm(request.POST, instance=documento)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))
        documento = form.save()
        if documento.texto != texto_antes:
            quantos = curadoria.recortar(documento)
            messages.info(request, f"O texto mudou: {quantos} trechos novos, e o documento voltou a rascunho.")
        else:
            messages.success(request, "Dados do documento salvos.")
        return redirect("consultor:documento", pk=documento.pk)


class DetalheDoDocumento(SoCuradoria, TemplateView):
    template_name = "consultor/documento.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        documento = get_object_or_404(Documento, pk=self.kwargs["pk"])
        contexto.update(documento=documento, trechos=documento.trechos.all(),
                        revogar_form=RevogarForm(initial={"revogado_por": documento.revogado_por_id}))
        return contexto


class AcaoNoDocumento(SoCuradoria, View):
    """Publicar, despublicar, cortar de novo, revogar. Um POST só, para não haver ação por GET."""

    def post(self, request, pk):
        documento = get_object_or_404(Documento, pk=pk)
        acao = request.POST.get("acao")
        if acao == "publicar":
            try:
                recado = curadoria.publicar(documento, por=request.user)
            except curadoria.NaoPublicavel as erro:
                messages.error(request, str(erro))
            else:
                messages.success(request, "Publicado: já aparece nas buscas.")
                if recado:
                    messages.warning(request, recado)
        elif acao == "despublicar":
            curadoria.despublicar(documento)
            messages.info(request, "Voltou a rascunho: saiu das buscas.")
        elif acao == "recortar":
            quantos = curadoria.recortar(documento)
            messages.info(request, f"Cortado de novo em {quantos} trechos.")
        elif acao == "revogar":
            form = RevogarForm(request.POST)
            if form.is_valid():
                curadoria.revogar(documento, em=form.cleaned_data["revogado_em"],
                                  por=form.cleaned_data["revogado_por"])
                messages.info(request, "Marcado como revogado: continua no acervo, fora das respostas sobre a regra atual.")
            else:
                messages.error(request, "Informe a data da revogação.")
        elif acao == "desfazer_revogacao":
            curadoria.revogar(documento, em=None, por=None)
            messages.info(request, "A revogação foi desfeita.")
        return redirect("consultor:documento", pk=documento.pk)


class BuscarNoAcervo(SoCuradoria, TemplateView):
    """Para a curadoria experimentar a busca antes de existir a tela de perguntas da psicóloga."""

    template_name = "consultor/buscar.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        pergunta = self.request.GET.get("q", "").strip()
        incluir_revogados = self.request.GET.get("revogados") == "1"
        contexto.update(pergunta=pergunta, incluir_revogados=incluir_revogados,
                        busca=busca.buscar(pergunta, incluir_revogados=incluir_revogados) if pergunta else None)
        return contexto
