"""O nome do paciente leva à ficha dele, em qualquer tela (Etapa 5 da rodada de UX de 2026-12-14)."""

from django import template
from django.urls import reverse

register = template.Library()


@register.filter
def ficha_do_caso(caso) -> str:
    """A ficha de quem é atendido: a do paciente, no individual; a página do casal ou da família, no coletivo.

    Lê `caso.pacientes.all()`, que as listas já trazem em lote (`prefetch_related`): nenhuma consulta por linha.
    """
    pacientes = list(caso.pacientes.all())
    if len(pacientes) == 1:
        return reverse("pacientes:detalhe", args=[pacientes[0].pk])
    return reverse("pacientes:caso", args=[caso.pk])
