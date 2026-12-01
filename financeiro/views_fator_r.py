"""A tela da calculadora de Fator R / pró-labore (E9). Só para PJ.

A conta vive em `financeiro/fator_r.py`; aqui é só a casca: lê o pró-labore que o psicólogo digitou (opcional) e
entrega o resultado. Psicólogo PF não emite nota nem cai no Simples — a tela redireciona para o financeiro.
"""

from decimal import Decimal, InvalidOperation

from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import redirect
from django.utils import timezone
from django.views.generic import TemplateView

from financeiro import fator_r


def _para_decimal(valor: str | None) -> Decimal | None:
    """Aceita o pró-labore em reais como "3000", "3.000", "3000,50" ou "3.000,50". Lixo vira `None`."""
    if not valor:
        return None
    texto = valor.strip().replace("R$", "").replace(" ", "")
    if "," in texto:  # formato brasileiro: ponto é milhar, vírgula é decimal
        texto = texto.replace(".", "").replace(",", ".")
    try:
        numero = Decimal(texto)
    except InvalidOperation:
        return None
    return numero if numero >= 0 else None


class FatorRView(LoginRequiredMixin, TemplateView):
    template_name = "financeiro/fator_r.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not request.user.emite_nota_fiscal:
            return redirect("financeiro:mes")  # a calculadora é só para quem é PJ
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        pro_labore = _para_decimal(self.request.GET.get("pro_labore"))
        contexto["resultado"] = fator_r.calcular(self.request.user, pro_labore_informado=pro_labore)
        contexto["pro_labore_digitado"] = self.request.GET.get("pro_labore", "").strip()
        contexto["limiar_pct"] = int(fator_r.LIMIAR * 100)
        # Para o bloco de abas do financeiro (links ?mes=…) e o realce da aba atual.
        contexto["inicio"] = timezone.localdate().replace(day=1)
        contexto["aba"] = "fator_r"
        return contexto
