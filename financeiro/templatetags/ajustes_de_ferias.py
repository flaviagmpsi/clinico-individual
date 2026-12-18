"""Quem já tem a mensalidade ajustada num período de férias (ADR-170).

A tela de férias mora em `atendimentos`, que não pode importar o `financeiro` (ele já depende dela). A tag leva a
informação até o template sem essa volta: o template a carrega na hora de desenhar.
"""

from dataclasses import dataclass, field

from django import template

from financeiro.models import AjusteDeMensalidade

register = template.Library()


@dataclass
class AjustesNasFerias:
    pks: set = field(default_factory=set)
    total: int = 0

    @property
    def ajustados(self) -> int:
        return len(self.pks)

    @property
    def sem_ajuste(self) -> int:
        return self.total - self.ajustados


@register.simple_tag
def ajustes_nas_ferias(casos, inicio, fim) -> AjustesNasFerias:
    """Os casos com algum ajuste motivado por um período que cruza estas datas, e quantos ficam sem."""
    casos = list(casos or [])
    if not casos:
        return AjustesNasFerias()
    pks = set(AjusteDeMensalidade.objects.filter(caso__in=casos, periodo_inicio__lte=fim, periodo_fim__gte=inicio)
              .values_list("caso_id", flat=True))
    return AjustesNasFerias(pks=pks, total=len(casos))
