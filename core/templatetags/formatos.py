"""Formatação de exibição que o domínio guarda sem máscara.

CPF, CNPJ e telefone são gravados só com dígitos (a máscara é da tela, `core/formularios.py` a remove antes de
validar). Para mostrar na ficha e em listas com a mesma cara dos documentos, formatamos aqui, na apresentação —
nunca no banco. Entrada que não tem o tamanho esperado volta como veio, para não esconder dado estranho.
"""

from django import template

from core.formatos import reais as _reais

register = template.Library()


@register.filter
def cpf(valor: str) -> str:
    v = (valor or "").strip()
    return f"{v[:3]}.{v[3:6]}.{v[6:9]}-{v[9:]}" if len(v) == 11 and v.isdigit() else v


@register.filter
def cnpj(valor: str) -> str:
    v = (valor or "").strip()
    return f"{v[:2]}.{v[2:5]}.{v[5:8]}/{v[8:12]}-{v[12:]}" if len(v) == 14 and v.isdigit() else v


@register.filter(name="reais")
def reais(valor) -> str:
    """"R$ 4.030,01" — a mesma função de todo o sistema (`core.formatos`)."""
    return _reais(valor)


# --- Nome na pílula da conta (Etapa 4 da rodada de UX de 2026-12-14) ------------------------------------------
_LIGACOES = {"de", "da", "do", "das", "dos", "e"}


def _palavras(nome: str) -> list[str]:
    return [p for p in (nome or "").split() if p.lower() not in _LIGACOES]


@register.filter
def nome_curto(nome: str) -> str:
    """"Flávia Gonçalves Moreira" → "Flávia G. Moreira": o primeiro, as iniciais do meio e o último."""
    partes = _palavras(nome)
    if len(partes) <= 2:
        return " ".join(partes)
    return " ".join([partes[0], *[p[0] + "." for p in partes[1:-1]], partes[-1]])


@register.filter
def iniciais(nome: str) -> str:
    """"Flávia Gonçalves Moreira" → "FG": o primeiro nome e o seguinte, como se assina à mão."""
    partes = _palavras(nome)
    return "".join(p[0] for p in partes[:2]).upper()
