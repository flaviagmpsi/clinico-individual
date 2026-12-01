"""Telas do caderno de estudo de caso (E11, ADR-148). Regra de negócio fica em `servicos`; aqui só tela."""

from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ValidationError
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import FormView, TemplateView

from core import auditoria
from estudos import servicos
from estudos.forms import NotaForm
from estudos.models import NotaDeEstudo
from estudos.texto import Destino, em_html
from pacientes.models import Paciente


def _origem(request) -> str:
    alvo = request.POST.get("origem") or request.GET.get("origem") or ""
    return alvo if alvo and url_has_allowed_host_and_scheme(alvo, allowed_hosts=None) else ""


def _caderno(paciente: Paciente, **parametros) -> str:
    url = reverse("estudos:caderno", args=[paciente.pk])
    return url + ("?" + urlencode(parametros) if parametros else "")


class _DoPaciente:
    def paciente(self) -> Paciente:
        if not hasattr(self, "_paciente"):
            self._paciente = get_object_or_404(Paciente, pk=self.kwargs["pk"])
        return self._paciente


class _DaNota:
    def nota(self) -> NotaDeEstudo:
        if not hasattr(self, "_nota"):
            self._nota = get_object_or_404(NotaDeEstudo.objects.select_related("paciente"), pk=self.kwargs["pk"])
        return self._nota


class Caderno(LoginRequiredMixin, _DoPaciente, TemplateView):
    """A aba "Estudo de caso" da ficha: as notas, as etiquetas com contagem, a busca e as arquivadas."""

    template_name = "estudos/caderno.html"

    def get_context_data(self, **kwargs):
        paciente = self.paciente()
        ordem = "frequencia" if self.request.GET.get("ordem") == "frequencia" else "nome"
        termo = self.request.GET.get("q", "").strip()
        chave = self.request.GET.get("etiqueta", "").strip().casefold()
        notas = servicos.notas_ativas(paciente).order_by("-atualizado_em")
        contexto = {
            **super().get_context_data(**kwargs),
            "paciente": paciente,
            "notas": notas,
            "etiquetas": servicos.etiquetas_do_paciente(paciente, ordem),
            "ordem": ordem,
            "termo": termo,
            "resultados": servicos.buscar(paciente, termo) if termo else None,
            "etiqueta": chave,
            "arquivadas": servicos.notas_arquivadas(paciente),
            "aqui": self.request.get_full_path(),
        }
        if chave:
            contexto["linha_do_tempo"] = servicos.linha_do_tempo(paciente, chave)
            contexto["etiqueta_escrita"] = next(
                (e.como_escrita for e in contexto["etiquetas"] if e.chave == chave), chave)
        return contexto


class _FormularioDeNota(LoginRequiredMixin, FormView):
    form_class = NotaForm
    template_name = "estudos/formulario.html"

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), "origem_url": _origem(self.request)}

    def gravar(self, form, nota=None):
        try:
            return servicos.salvar_nota(self.paciente(), form.cleaned_data["titulo"],
                                        form.cleaned_data["texto"], nota=nota)
        except ValidationError as erro:
            mensagens = erro.message_dict.get("titulo") if hasattr(erro, "error_dict") else None
            form.add_error("titulo", (mensagens or erro.messages)[0])
            return None


class NovaNota(_DoPaciente, _FormularioDeNota):
    def get_initial(self):
        return {"titulo": self.request.GET.get("titulo", "")}

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), "paciente": self.paciente(), "nota": None}

    def form_valid(self, form):
        resultado = self.gravar(form)
        if resultado is None:
            return self.form_invalid(form)
        nota, _ = resultado
        messages.success(self.request, f"Nota “{nota.titulo}” criada.")
        return redirect(_origem(self.request) or reverse("estudos:nota", args=[nota.pk]))


class EditarNota(_DaNota, _FormularioDeNota):
    def paciente(self) -> Paciente:
        return self.nota().paciente

    def get_initial(self):
        return {"titulo": self.nota().titulo, "texto": self.nota().texto}

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), "paciente": self.paciente(), "nota": self.nota()}

    def form_valid(self, form):
        resultado = self.gravar(form, nota=self.nota())
        if resultado is None:
            return self.form_invalid(form)
        nota, atualizadas = resultado
        if atualizadas:
            messages.success(self.request, f"Nota salva. A ligação foi atualizada em {atualizadas} "
                                           f"nota{'s' if atualizadas > 1 else ''}.")
        else:
            messages.success(self.request, "Nota salva.")
        return redirect(_origem(self.request) or reverse("estudos:nota", args=[nota.pk]))


class VerNota(LoginRequiredMixin, _DaNota, TemplateView):
    """A nota desenhada, com o que aponta para ela, as menções sem ligação e as ligações de saída."""

    template_name = "estudos/nota.html"

    def get(self, request, *args, **kwargs):
        resposta = super().get(request, *args, **kwargs)
        auditoria.registrar(auditoria.Acao.VER, self.nota())
        return resposta

    def destino_de(self, ref) -> Destino:
        nota = self.nota()
        aqui = reverse("estudos:nota", args=[nota.pk])
        destino = self._resolvidos.setdefault(ref.alvo.casefold(), servicos.resolver(nota.paciente, ref.alvo))
        if destino.consulta:
            return Destino(reverse("atendimentos:editar", args=[destino.consulta.pk]) + "?" +
                           urlencode({"origem": aqui}), "ligacao ligacao-sessao", "Abrir a sessão", painel=True)
        if destino.nota:
            if destino.nota.arquivada:
                return Destino(reverse("estudos:nota", args=[destino.nota.pk]), "ligacao ligacao-arquivada",
                               "Nota arquivada")
            dica = "" if destino.nota.paciente_id == nota.paciente_id else f"Nota de {destino.nota.paciente.nome}"
            return Destino(reverse("estudos:nota", args=[destino.nota.pk]), "ligacao", dica)
        if destino.ambigua:
            return Destino("", "ligacao ligacao-ambigua",
                           "Mais de um destino com esse nome. Para sessão, acrescente a hora (ex.: 15:00).")
        return Destino(reverse("estudos:nova", args=[nota.paciente_id]) + "?" +
                       urlencode({"titulo": ref.alvo, "origem": aqui}),
                       "ligacao ligacao-por-criar", "Nota ainda não criada — clique para criar", painel=True)

    def get_context_data(self, **kwargs):
        nota = self.nota()
        self._resolvidos = {}
        return {
            **super().get_context_data(**kwargs),
            "nota": nota,
            "paciente": nota.paciente,
            "html": em_html(nota.texto, self.destino_de,
                            lambda chave: _caderno(nota.paciente, etiqueta=chave)),
            "entrada": servicos.ligacoes_de_entrada(nota),
            "mencoes": servicos.mencoes_sem_ligacao(nota),
            "saida": servicos.ligacoes_de_saida(nota),
            "aqui": self.request.get_full_path(),
        }


class Arquivar(LoginRequiredMixin, _DaNota, View):
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        nota = self.nota()
        servicos.arquivar(nota)
        messages.success(request, f"Nota “{nota.titulo}” arquivada. Ela continua guardada e volta pela lista "
                                  "de arquivadas.")
        return redirect(_caderno(nota.paciente))


class Restaurar(LoginRequiredMixin, _DaNota, View):
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        nota = self.nota()
        servicos.restaurar(nota)
        messages.success(request, f"Nota “{nota.titulo}” de volta ao caderno.")
        return redirect("estudos:nota", pk=nota.pk)


class LigarMencao(LoginRequiredMixin, _DaNota, View):
    """O botão "Ligar" de uma menção sem ligação: a primeira ocorrência na outra nota vira `[[Título]]`."""

    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        nota = self.nota()
        origem = get_object_or_404(NotaDeEstudo, pk=self.kwargs["origem_pk"], paciente=nota.paciente)
        if servicos.ligar_mencao(nota, origem):
            messages.success(request, f"“{origem.titulo}” agora liga a esta nota.")
        return redirect("estudos:nota", pk=nota.pk)


@login_required
def sugestoes(request, pk):
    """A lista que abre ao digitar `[[` no texto da nota."""
    paciente = get_object_or_404(Paciente, pk=pk)
    return JsonResponse({"itens": servicos.sugestoes(paciente, request.GET.get("q", ""))})


@login_required
def exportar(request, pk):
    """O caderno do paciente como `.zip` de arquivos Markdown, que abre no Obsidian. Fica na trilha (ADR-057)."""
    paciente = get_object_or_404(Paciente, pk=pk)
    conteudo, notas = servicos.exportar_zip(paciente)
    for nota in notas:
        auditoria.registrar(auditoria.Acao.EXPORTAR, nota)
    resposta = HttpResponse(conteudo, content_type="application/zip")
    resposta["Content-Disposition"] = (
        f'attachment; filename="estudo-de-caso-{paciente.pk}-{timezone.localdate():%Y-%m-%d}.zip"')
    return resposta
