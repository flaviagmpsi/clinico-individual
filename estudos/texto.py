"""Transforma o Markdown da nota em HTML — no servidor, e seguro por construção (E11, ADR-148).

**Escapa primeiro, formata depois.** Todo o texto da nota passa por `escape()` antes de qualquer marcação ser
acrescentada; nenhum HTML escrito pela pessoa chega à tela. Por isso não há biblioteca de sanitização: o único HTML
que sai daqui é o que este módulo monta. O subconjunto é o que uma nota de estudo usa: títulos, listas, citação,
negrito, itálico, código, `[[ligações]]` e `#etiquetas`.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass

from django.utils.html import escape
from django.utils.safestring import SafeString, mark_safe

from estudos import analisador


@dataclass(frozen=True)
class Destino:
    """Como uma ligação aparece. `classe` é um dos estados do componente `.ligacao` do tema."""

    href: str = ""
    classe: str = "ligacao"
    dica: str = ""
    painel: bool = False


_NEGRITO = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*")
_ITALICO = re.compile(r"(?<![*\w])\*(?=\S)(.+?)(?<=\S)\*(?![*\w])")
_TITULO = re.compile(r"^(#{1,3})\s+(.*)$")
_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*)$")
_CITACAO = re.compile(r"^>\s?(.*)$")
_CERCA = re.compile(r"^```")


def _a(rotulo: str, destino: Destino) -> str:
    atributos = [f'class="{destino.classe}"']
    if destino.dica:
        atributos.append(f'title="{escape(destino.dica)}"')
    if not destino.href:
        return f"<span {' '.join(atributos)}>{escape(rotulo)}</span>"
    if destino.painel:
        atributos.append('data-painel="largo"')
    return f'<a href="{escape(destino.href)}" {" ".join(atributos)}>{escape(rotulo)}</a>'


def _formatar_texto(pedaco: str, etiqueta_href: Callable[[str], str]) -> str:
    html = escape(pedaco)
    html = _NEGRITO.sub(r"<strong>\1</strong>", html)
    html = _ITALICO.sub(r"<em>\1</em>", html)

    def etiqueta(m: re.Match) -> str:
        nome = m.group(1).strip("/-")
        if not nome or nome.replace("/", "").replace("-", "").isdigit():
            return m.group(0)
        resto = m.group(1)[len(nome):] if m.group(1).startswith(nome) else ""
        return f'<a href="{escape(etiqueta_href(nome.casefold()))}" class="etiqueta-nota">#{nome}</a>{resto}'

    return analisador._ETIQUETA.sub(etiqueta, html)


def _linha(texto: str, destino_de: Callable, etiqueta_href: Callable) -> str:
    """Uma linha de texto corrido: código em linha, ligações, e o resto com negrito, itálico e etiquetas."""
    pedacos, ultimo = [], 0
    marcas = sorted(
        [(m.start(), m.end(), "codigo", m) for m in analisador._CODIGO_EM_LINHA.finditer(texto)] +
        [(m.start(), m.end(), "ligacao", m) for m in analisador._LIGACAO.finditer(analisador.sem_codigo(texto))])
    for inicio, fim, tipo, m in marcas:
        if inicio < ultimo:
            continue
        pedacos.append(_formatar_texto(texto[ultimo:inicio], etiqueta_href))
        if tipo == "codigo":
            pedacos.append(f"<code>{escape(m.group(0)[1:-1])}</code>")
        else:
            ref = analisador._referencia(m)
            pedacos.append(_a(ref.rotulo, destino_de(ref)) if ref else escape(m.group(0)))
        ultimo = fim
    pedacos.append(_formatar_texto(texto[ultimo:], etiqueta_href))
    return "".join(pedacos)


def em_html(texto: str, destino_de: Callable[[analisador.Referencia], Destino],
            etiqueta_href: Callable[[str], str]) -> SafeString:
    blocos: list[str] = []
    paragrafo: list[str] = []
    lista: list[str] = []
    citacao: list[str] = []
    codigo: list[str] | None = None

    def linha(t: str) -> str:
        return _linha(t, destino_de, etiqueta_href)

    def fechar():
        if paragrafo:
            blocos.append("<p>" + "<br>".join(linha(t) for t in paragrafo) + "</p>")
            paragrafo.clear()
        if lista:
            blocos.append("<ul>" + "".join(f"<li>{linha(t)}</li>" for t in lista) + "</ul>")
            lista.clear()
        if citacao:
            blocos.append("<blockquote>" + "<br>".join(linha(t) for t in citacao) + "</blockquote>")
            citacao.clear()

    for bruta in (texto or "").replace("\r\n", "\n").split("\n"):
        if codigo is not None:
            if _CERCA.match(bruta):
                blocos.append("<pre><code>" + escape("\n".join(codigo)) + "</code></pre>")
                codigo = None
            else:
                codigo.append(bruta)
            continue
        if _CERCA.match(bruta):
            fechar()
            codigo = []
        elif not bruta.strip():
            fechar()
        elif m := _TITULO.match(bruta):
            fechar()
            nivel = len(m.group(1)) + 2   # h3–h5: o título da página e o da nota já ocupam os de cima
            blocos.append(f"<h{nivel}>{linha(m.group(2))}</h{nivel}>")
        elif m := _ITEM.match(bruta):
            if paragrafo or citacao:
                fechar()
            lista.append(m.group(1))
        elif m := _CITACAO.match(bruta):
            if paragrafo or lista:
                fechar()
            citacao.append(m.group(1))
        else:
            if lista or citacao:
                fechar()
            paragrafo.append(bruta)
    if codigo is not None:
        blocos.append("<pre><code>" + escape("\n".join(codigo)) + "</code></pre>")
    fechar()
    return mark_safe("\n".join(blocos))
