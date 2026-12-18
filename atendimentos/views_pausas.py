"""Férias e folgas: a tela que põe a agenda em pausa (ADR-157).

Mora em `atendimentos`, e não em `agenda`, porque mostra o que a pausa atinge — consulta marcada e paciente que
paga por mês — e `agenda` não conhece nenhum dos dois (regra 5). A pausa em si é de `agenda`.

O fluxo tem uma volta só quando é preciso: se há sessão marcada com antecedência dentro das datas, a tela mostra
quais são, com "tirar da agenda" já marcado, antes de gravar. Sem nenhuma, grava de primeira.
"""

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from agenda.forms import PausaForm
from agenda.models import Pausa
from atendimentos import servicos
from core.generos import generizar


def _com_atingidos(pausas, hoje, psicologo):
    """Cada pausa que ainda não terminou leva quem paga por mês nas datas dela, para o atalho do ajuste.

    ADR-170: e se a mensalidade fica sem ajuste — decidido nestas férias, ou de uma vez na conta. Aí a tela troca a
    lista por uma linha, e a lista fica a um clique para as exceções."""
    return [{"pausa": p, "mensalistas": [] if p.terminou(hoje) else servicos.mensalistas_no_periodo(p.inicio, p.fim),
             "sem_ajuste": p.mensalidade_sem_ajuste or psicologo.ferias_sem_ajuste,
             "sem_ajuste_pela_conta": psicologo.ferias_sem_ajuste and not p.mensalidade_sem_ajuste}
            for p in pausas]


class Ferias(LoginRequiredMixin, TemplateView):
    """A lista das pausas e o formulário de uma nova, na mesma tela. Editar usa a mesma tela, preenchida."""

    template_name = "atendimentos/ferias.html"

    def pausa(self):
        pk = self.kwargs.get("pk")
        return get_object_or_404(Pausa, pk=pk) if pk else None

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        hoje = timezone.localdate()
        pausas = list(Pausa.objects.order_by("-inicio"))
        editando = self.pausa()
        contexto.update(
            hoje=hoje,
            editando=editando,
            travada=editando is not None and editando.terminou(hoje),
            so_o_fim=editando is not None and editando.comecou(hoje) and not editando.terminou(hoje),
            ativas=_com_atingidos([p for p in pausas if not p.terminou(hoje)][::-1], hoje, self.request.user),
            terminadas=[p for p in pausas if p.terminou(hoje)][:6],
        )
        contexto.setdefault("form", PausaForm(instance=editando))
        return contexto

    def post(self, request, *args, **kwargs):
        editando = self.pausa()
        # O formulário grava numa cópia: se a trava recusar, a pausa da tela continua como estava.
        form = PausaForm(request.POST, instance=Pausa.objects.get(pk=editando.pk) if editando else None)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))
        pausa = form.save(commit=False)
        marcadas = servicos.marcadas_no_periodo(pausa.inicio, pausa.fim)
        if marcadas and not request.POST.get("revisado"):
            # A volta: mostra o que estava marcado nas datas, com "tirar" já marcado, e espera a confirmação.
            return self.render_to_response(self.get_context_data(form=form, marcadas=marcadas))
        escolhidas = set(request.POST.getlist("tirar"))
        tirar = [c for c in marcadas if str(c.pk) in escolhidas]
        try:
            ficaram = servicos.salvar_pausa(pausa, tirar=tirar)
        except ValidationError as erro:
            form.add_error(None, erro.messages[0])
            return self.render_to_response(self.get_context_data(form=form))
        saiu = len(tirar) - len(ficaram)
        texto = f"{pausa} na agenda. Nesses dias, nada é previsto e nenhum lembrete sai."
        if saiu:
            texto += f" {saiu} sess{'ão marcada saiu' if saiu == 1 else 'ões marcadas saíram'} da agenda."
        messages.success(request, texto)
        for consulta in ficaram:
            messages.warning(request, f"A sessão de {timezone.localtime(consulta.inicio):%d/%m às %H:%M} ficou: "
                                      "ela já tem prontuário ou pagamento.")
        return redirect("atendimentos:ferias")


class SemAjuste(LoginRequiredMixin, View):
    """"Sem ajuste para todos" nestas férias, ou voltar atrás (ADR-170).

    Não mexe em cobrança nenhuma: sem ajuste, a mensalidade é a combinada, como já era. Só guarda a decisão, para a
    tela parar de pedir o ajuste. Quem já foi ajustado continua ajustado. Grava só o campo, sem passar pelo `save`
    da pausa: a decisão não muda as datas, e as datas são o que vai para o Google e para a agenda.
    """

    http_method_names = ["post"]

    def post(self, request, pk):
        pausa = get_object_or_404(Pausa, pk=pk)
        sem_ajuste = request.POST.get("sem_ajuste") == "1"
        Pausa.objects.filter(pk=pausa.pk).update(mensalidade_sem_ajuste=sem_ajuste)
        messages.success(request, f"{pausa}: a mensalidade fica a combinada para quem paga por mês. Quem já tinha "
                                  "valor ajustado continua com ele." if sem_ajuste
                         else f"{pausa}: a lista de quem paga por mês voltou, para ajustar.")
        return redirect("atendimentos:ferias")


class VolteiAntes(LoginRequiredMixin, View):
    """A agenda volta hoje: a pausa termina ontem (ou some, se começava hoje ou depois)."""

    http_method_names = ["post"]

    def post(self, request, pk):
        pausa = get_object_or_404(Pausa, pk=pk)
        try:
            ficou = servicos.voltar_antes(pausa)
        except ValidationError as erro:
            messages.error(request, erro.messages[0])
        else:
            volta = generizar(request.user, "Bem-vinda de volta", "Bem-vindo de volta", "Férias encerradas")
            messages.success(request, f"{volta}: a agenda volta a prever sessões a partir de hoje."
                             if ficou else "Pausa desfeita: ela ainda não tinha começado.")
        return redirect("atendimentos:ferias")


class ApagarPausa(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        pausa = get_object_or_404(Pausa, pk=pk)
        descricao = str(pausa)
        try:
            servicos.apagar_pausa(pausa)
        except ValidationError as erro:
            messages.error(request, erro.messages[0])
        else:
            messages.success(request, f"{descricao}: apagada. As sessões desses dias voltam a ser previstas.")
        return redirect(reverse("atendimentos:ferias"))
