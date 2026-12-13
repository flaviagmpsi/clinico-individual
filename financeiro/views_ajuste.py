"""Ajuste temporário da mensalidade: quanto o paciente paga nos meses de um período (ADR-157).

O Polaris não decide se a psicóloga recebe nas férias — cada uma combina de um jeito. A tela pergunta, e só quando
a resposta é "não recebo" mostra os meses atingidos, cada um com a conta proporcional já feita e o valor editável.
Volta sozinho: o mês fora do período segue o combinado.
"""

from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from core.formatos import reais
from financeiro import servicos
from financeiro.models import AjusteDeMensalidade
from financeiro.views import _origem, _origem_de
from pacientes.models import Caso

RECEBE, NAO_RECEBE = "sim", "nao"


def _data(valor: str | None) -> date | None:
    try:
        return date.fromisoformat(valor or "")
    except ValueError:
        return None


def _ficha(caso: Caso) -> str:
    if caso.individual:
        return reverse("pacientes:detalhe", args=[caso.pacientes.first().pk])
    return reverse("pacientes:caso", args=[caso.pk])


def _campo(mes: date) -> str:
    return f"valor_{mes:%Y-%m}"


def _valor(texto: str) -> Decimal | None:
    """"480", "480,50" ou "1.200,00" — o jeito brasileiro. Com vírgula, o ponto é separador de milhar."""
    texto = (texto or "").strip()
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    try:
        valor = Decimal(texto)
    except InvalidOperation:
        return None
    return valor if valor >= 0 else None


class AjusteTemporario(LoginRequiredMixin, TemplateView):
    template_name = "financeiro/ajuste.html"

    def caso(self) -> Caso:
        return get_object_or_404(Caso.objects.prefetch_related("pacientes", "condicoes", "recorrencias"),
                                 pk=self.kwargs["caso_pk"])

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        caso = self.caso()
        dados = self.request.POST if self.request.method == "POST" else self.request.GET
        de, ate, recebe = _data(dados.get("de")), _data(dados.get("ate")), dados.get("recebe", "")
        erro = ""
        meses = []
        if de and ate and ate < de:
            erro = "O fim do período precisa ser no início ou depois dele."
        elif de and ate and recebe == NAO_RECEBE:
            meses = servicos.meses_do_ajuste(caso, de, ate)
        hoje = timezone.localdate()
        contexto.update(
            caso=caso, de=de, ate=ate, recebe=recebe, erro=kwargs.get("erro") or erro,
            meses=[(m, _campo(m.mes), dados.get(_campo(m.mes), "")) for m in meses],
            pediu_meses=bool(de and ate and recebe == NAO_RECEBE and not erro),
            condicao=caso.condicao_vigente(ate or hoje),
            ajustes=AjusteDeMensalidade.objects.filter(caso=caso, mes_referencia__gte=hoje.replace(day=1)),
            origem=_origem_de(self.request), ficha=_ficha(caso),
        )
        return contexto

    def post(self, request, *args, **kwargs):
        caso = self.caso()
        de, ate = _data(request.POST.get("de")), _data(request.POST.get("ate"))
        if not (de and ate) or ate < de:
            return self.render_to_response(self.get_context_data(erro="Diga o período: de quando a quando."))
        valores = {}
        for mes in servicos.meses_do_ajuste(caso, de, ate):
            valor = _valor(request.POST.get(_campo(mes.mes), ""))
            if valor is None:
                return self.render_to_response(self.get_context_data(
                    erro=f"O valor de {mes.rotulo} precisa ser um número, zero ou mais."))
            valores[mes.mes] = valor
        if not valores:
            messages.info(request, "Nenhum mês desse período é cobrado por mensalidade: não há o que ajustar.")
            return redirect(_origem(request) or _ficha(caso))
        try:
            servicos.gravar_ajuste(caso, de, ate, valores)
        except ValidationError as erro:
            return self.render_to_response(self.get_context_data(erro=erro.messages[0]))
        resumo = "; ".join(f"{servicos._MESES[m.month - 1]}: {reais(v)}" for m, v in valores.items())
        messages.success(request, f"Mensalidade ajustada para {caso} ({resumo}). Depois do período, volta ao combinado.")
        return redirect(_origem(request) or _ficha(caso))


class DesfazerAjuste(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        ajuste = get_object_or_404(AjusteDeMensalidade.objects.select_related("caso"), pk=pk)
        caso = ajuste.caso
        servicos.desfazer_ajuste(ajuste)
        messages.success(request, "O mês voltou ao valor combinado.")
        return redirect(reverse("financeiro:ajuste", args=[caso.pk]))
