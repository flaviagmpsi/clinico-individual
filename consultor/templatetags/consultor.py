"""Filtros das telas do Consultor.

Os dois escapam o texto **antes** de acrescentar marcação: a resposta vem de uma IA e o acervo de quem cura, e nada
disso pode virar HTML por conta própria.
"""

import re

from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()

_REFERENCIA = re.compile(r"\[(\d{1,2})\]")
_NEGRITO = re.compile(r"\*\*(.+?)\*\*")
_ITALICO = re.compile(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])")


@register.filter
def com_referencias(texto: str, pergunta_id):
    """Transforma "[1]" em link para o cartão da fonte 1 da mesma resposta (`#fonte-<pergunta>-1`)."""
    seguro = escape(texto or "")
    prefixo = f"fonte-{int(pergunta_id)}"
    com_links = _REFERENCIA.sub(
        lambda m: f'<a class="ref-fonte" href="#{prefixo}-{m.group(1)}">[{m.group(1)}]</a>', seguro)
    return mark_safe("<br>".join(com_links.split("\n")))


def _em_linha(texto: str) -> str:
    texto = _NEGRITO.sub(r"<strong>\1</strong>", texto)
    return _ITALICO.sub(r"<em>\1</em>", texto)


def _tabela(linhas: list[str]) -> str:
    celulas = [[c.strip() for c in linha.strip().strip("|").split("|")] for linha in linhas
               if not re.fullmatch(r"\|?[\s:|-]+\|?", linha.strip())]
    if not celulas:
        return ""
    cabeca, *corpo = celulas
    html = ['<div class="table-responsive"><table class="table table-sm"><thead><tr>']
    html += [f"<th>{_em_linha(c)}</th>" for c in cabeca]
    html.append("</tr></thead><tbody>")
    for linha in corpo:
        html.append("<tr>" + "".join(f"<td>{_em_linha(c)}</td>" for c in linha) + "</tr>")
    html.append("</tbody></table></div>")
    return "".join(html)


@register.filter
def texto_do_acervo(texto: str):
    """Um markdown mínimo — título, negrito, itálico, lista, tabela, parágrafo —, o bastante para as trilhas.

    Não é um interpretador de markdown completo, de propósito: o acervo só usa isso, e um interpretador inteiro
    seria mais uma dependência para um texto que já sai escapado.
    """
    linhas = escape(texto or "").split("\n")
    html: list[str] = []
    paragrafo: list[str] = []
    lista: list[str] = []
    tabela: list[str] = []

    def fechar():
        if paragrafo:
            html.append(f"<p>{_em_linha(' '.join(paragrafo))}</p>")
            paragrafo.clear()
        if lista:
            html.append("<ul>" + "".join(f"<li>{_em_linha(item)}</li>" for item in lista) + "</ul>")
            lista.clear()
        if tabela:
            html.append(_tabela(tabela))
            tabela.clear()

    for linha in linhas:
        limpa = linha.strip()
        if limpa.startswith("|"):
            if paragrafo or lista:
                fechar()
            tabela.append(limpa)
            continue
        if tabela:
            fechar()
        if not limpa:
            fechar()
        elif limpa.startswith("#"):
            fechar()
            html.append(f'<p class="fw-semibold mb-1">{_em_linha(limpa.lstrip("#").strip())}</p>')
        elif re.match(r"^(-|\d+\.)\s", limpa):
            if paragrafo:
                fechar()
            lista.append(re.sub(r"^(-|\d+\.)\s+", "", limpa))
        elif lista and linha.startswith("  "):
            lista[-1] += " " + limpa
        else:
            if lista:
                fechar()
            paragrafo.append(limpa)
    fechar()
    return mark_safe("".join(html))
