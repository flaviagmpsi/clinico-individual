"""Do PDF que a curadora sobe ao texto do acervo (ADR-162).

O texto sai no formato que `consultor/cortes.py` já entende, e vira rascunho: a curadora confere antes de publicar.
Três limpezas, porque o PDF é desenhado para a folha, não para a leitura:
- **a página fica marcada** (`[página 12]`), para a citação dizer onde conferir no PDF original;
- **cabeçalho e rodapé saem**: a linha que se repete no alto ou no pé de metade das páginas (com o número da página
  trocando) é do desenho da folha, e, deixada, entraria no meio dos artigos;
- **título vira `##`** no material que não é norma: a linha curta em fonte maior que a do corpo. É o que deixa
  cortar a apostila pelas seções dela, e não em "Introdução (parte 1…80)". Norma se corta por artigo, sem isso.

PDF escaneado (só imagem) não tem texto para tirar: é recusado com o motivo. OCR fica para depois.
"""

import re
from collections import Counter

_LETRAS_POR_PAGINA = 40          # abaixo disso, em média, a página é imagem
_FATOR_DE_TITULO = 1.2           # fonte 20% maior que a do corpo
_TAMANHO_DE_TITULO = 120
_LINHAS_DA_BORDA = 2             # cabeçalho e rodapé moram nas 2 primeiras e 2 últimas linhas
_DIGITOS = re.compile(r"\d+")
# A extração roda dentro da requisição (o servidor corta em 120 s): acima disso, o PDF tem de vir em partes.
PAGINAS_MAXIMAS = 300
BYTES_MAXIMOS = 30 * 1024 * 1024


class PdfIlegivel(ValueError):
    """O arquivo não dá texto. A mensagem diz o porquê, em português."""


def _linhas_da_pagina(pagina) -> list[tuple[str, float]]:
    linhas = []
    for linha in pagina.extract_text_lines():
        texto = " ".join(linha["text"].split())
        if texto:
            linhas.append((texto, max(c["size"] for c in linha["chars"])))
    return linhas


def _chave(texto: str) -> str:
    return _DIGITOS.sub("#", texto).casefold()


def _bordas_repetidas(paginas: list[list[tuple[str, float]]], corpo: float) -> set[str]:
    """Só linha em fonte do corpo ou menor: o título "Capítulo 2" no alto da página não é cabeçalho."""
    if len(paginas) < 3:
        return set()
    vezes = Counter()
    for linhas in paginas:
        borda = linhas[:_LINHAS_DA_BORDA] + linhas[-_LINHAS_DA_BORDA:]
        vezes.update({_chave(texto) for texto, tamanho in borda if tamanho <= corpo})
    return {chave for chave, quantas in vezes.items() if quantas >= len(paginas) / 2}


def _tamanho_do_corpo(paginas: list[list[tuple[str, float]]]) -> float:
    pesos = Counter()
    for linhas in paginas:
        for texto, tamanho in linhas:
            pesos[round(tamanho, 1)] += len(texto)
    return pesos.most_common(1)[0][0]


def _juntar_hifen(linhas: list[str]) -> list[str]:
    """"confi-" + "dencialidade" → "confidencialidade": a palavra partida no fim da linha volta a ser uma."""
    juntas: list[str] = []
    for linha in linhas:
        anterior = juntas[-1] if juntas else ""
        if anterior.endswith("-") and anterior[-2:-1].isalpha() and linha[:1].islower():
            juntas[-1] = anterior[:-1] + linha
        else:
            juntas.append(linha)
    return juntas


def extrair(arquivo, *, marcar_titulos: bool) -> str:
    if arquivo.size > BYTES_MAXIMOS:
        raise PdfIlegivel(f"O PDF passa de {BYTES_MAXIMOS // (1024 * 1024)} MB. Divida em partes e suba uma de cada vez.")
    # Importado aqui, e não no topo: só a curadoria lê PDF, e carregar o leitor em todo arranque do servidor custava
    # ~0,3 s a cada vez que o Polaris acorda (Etapa 8 da rodada de UX).
    import pdfplumber

    try:
        with pdfplumber.open(arquivo) as documento:
            total = len(documento.pages)
            paginas = [_linhas_da_pagina(pagina) for pagina in documento.pages] if total <= PAGINAS_MAXIMAS else []
    except Exception as erro:   # o pdfminer levanta tipos variados para arquivo que não é PDF ou está corrompido
        raise PdfIlegivel("Este arquivo não pôde ser lido como PDF.") from erro
    if total > PAGINAS_MAXIMAS:
        raise PdfIlegivel(f"O PDF tem {total} páginas; o máximo é {PAGINAS_MAXIMAS}. Divida em partes e suba uma de "
                          "cada vez.")
    letras = sum(len(texto) for linhas in paginas for texto, _ in linhas)
    if not paginas or letras < _LETRAS_POR_PAGINA * len(paginas):
        raise PdfIlegivel("Este PDF não tem texto para ler: parece escaneado (só imagem). Suba uma versão com texto "
                          "selecionável, ou cole o texto no campo abaixo.")

    corpo = _tamanho_do_corpo(paginas)
    repetidas = _bordas_repetidas(paginas, corpo)
    saida: list[str] = []
    for numero, linhas in enumerate(paginas, 1):
        saida.append(f"[página {numero}]")
        texto_da_pagina = []
        for texto, tamanho in linhas:
            if _chave(texto) in repetidas or texto.isdigit():
                continue
            e_titulo = marcar_titulos and tamanho >= corpo * _FATOR_DE_TITULO and len(texto) <= _TAMANHO_DE_TITULO
            texto_da_pagina.append(f"## {texto}" if e_titulo else texto)
        saida += _juntar_hifen(texto_da_pagina)
    return "\n".join(saida)
