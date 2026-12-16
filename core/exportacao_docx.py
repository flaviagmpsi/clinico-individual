"""A folha composta em DOCX (ADR-078). Carregado só na hora de exportar: ver a nota em `core.exportacao`."""

import io

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from core.exportacao import _AVISO_DE_RASCUNHO, PROGRAMA, _TRACOS, _assinaturas, _paragrafos


def _linha_embaixo(paragrafo, cor: str = "999999") -> None:
    borda = OxmlElement("w:pBdr")
    linha = OxmlElement("w:bottom")
    for atributo, valor in (("w:val", "single"), ("w:sz", "6"), ("w:space", "2"), ("w:color", cor)):
        linha.set(qn(atributo), valor)
    borda.append(linha)
    paragrafo._p.get_or_add_pPr().append(borda)


def _campo_do_word(paragrafo, instrucao: str) -> None:
    """Um campo calculado pelo Word — `PAGE`, `NUMPAGES` —, que é como o rodapé sabe o número da lauda."""
    for tipo, texto in (("begin", None), (None, instrucao), ("end", None)):
        corrida = paragrafo.add_run()
        if tipo:
            marca = OxmlElement("w:fldChar")
            marca.set(qn("w:fldCharType"), tipo)
        else:
            marca = OxmlElement("w:instrText")
            marca.set(qn("xml:space"), "preserve")
            marca.text = texto
        corrida._r.append(marca)


def _escrever(paragrafo, texto: str, **fonte):
    """O texto com as quebras de linha dele — no Word, quebra dentro do parágrafo, não parágrafo novo."""
    corrida = None
    for indice, linha in enumerate(texto.split("\n")):
        corrida = paragrafo.add_run(linha)
        for atributo, valor in fonte.items():
            setattr(corrida.font, atributo, valor)
        if indice < texto.count("\n"):
            corrida.add_break()
    return corrida


def gerar_docx(folha: dict) -> bytes:
    documento = Document()
    secao = documento.sections[0]
    secao.page_width, secao.page_height = Cm(21), Cm(29.7)
    secao.left_margin = secao.right_margin = secao.top_margin = Cm(2.5)
    secao.bottom_margin = Cm(2.3)

    normal = documento.styles["Normal"]
    normal.font.name, normal.font.size = "Times New Roman", Pt(12)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.space_after = Pt(6)

    rodape = secao.footer.paragraphs[0]
    rodape.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _campo_do_word(rodape, "PAGE")
    rodape.add_run("/")
    _campo_do_word(rodape, "NUMPAGES")
    if folha.get("rascunho"):
        aviso = secao.header.paragraphs[0]
        aviso.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _escrever(aviso, _AVISO_DE_RASCUNHO, bold=True, size=Pt(10)).font.color.rgb = RGBColor(0xB0, 0x28, 0x28)

    timbre = folha.get("timbre") or {}
    if timbre.get("nome") or timbre.get("endereco"):
        cabecalho = documento.add_paragraph()
        cabecalho.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cabecalho.paragraph_format.line_spacing = 1.1
        if timbre.get("nome"):
            _escrever(cabecalho, timbre["nome"], bold=True)
        if timbre.get("endereco"):
            if timbre.get("nome"):
                cabecalho.add_run().add_break()
            _escrever(cabecalho, timbre["endereco"], size=Pt(10))
        _linha_embaixo(cabecalho)
        cabecalho.paragraph_format.space_after = Pt(18)

    titulo = documento.add_paragraph()
    titulo.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _escrever(titulo, folha["titulo"], bold=True, size=Pt(13))
    if folha.get("subtitulo"):
        subtitulo = documento.add_paragraph()
        subtitulo.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _escrever(subtitulo, folha["subtitulo"], italic=True)

    blocos = folha.get("blocos", [])
    for posicao, (nome, texto) in enumerate(blocos):
        if nome:
            item = documento.add_paragraph()
            item.paragraph_format.space_before = Pt(14)
            item.paragraph_format.keep_with_next = True
            _escrever(item, nome.upper(), bold=True, size=Pt(11.5))
            _linha_embaixo(item, "BBBBBB")
        paragrafos = _paragrafos(texto)
        for indice, trecho in enumerate(paragrafos):
            paragrafo = documento.add_paragraph()
            paragrafo.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            ultimo = posicao == len(blocos) - 1 and indice == len(paragrafos) - 1
            _escrever(paragrafo, trecho + (f" {_TRACOS}" if folha.get("tracos") and ultimo else ""))

    if folha.get("local_e_data"):
        local = documento.add_paragraph()
        local.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        local.paragraph_format.space_before = Pt(26)
        local.paragraph_format.keep_with_next = True
        _escrever(local, folha["local_e_data"] + ".")

    assinaturas = _assinaturas(folha)
    tabela = documento.add_table(rows=1, cols=len(assinaturas))
    tabela.autofit = True
    for celula, linhas in zip(tabela.rows[0].cells, assinaturas):
        paragrafo = celula.paragraphs[0]
        paragrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragrafo.paragraph_format.space_before = Pt(44)
        paragrafo.paragraph_format.line_spacing = 1.15
        _escrever(paragrafo, "_" * 38 + "\n" + "\n".join(linhas))

    saida = io.BytesIO()
    _propriedades(documento, folha)
    documento.save(saida)
    return saida.getvalue()


def _propriedades(documento, folha: dict) -> None:
    """Autora, título e programa nas propriedades do arquivo, no lugar do que o modelo do python-docx traz."""
    propriedades = documento.core_properties
    propriedades.author = propriedades.last_modified_by = folha.get("assinatura_nome", "")
    propriedades.title = folha.get("titulo", "")
    propriedades.comments = ""
    # O "aplicativo" mora em outra parte do arquivo, que a biblioteca não expõe; o modelo dela diz "Microsoft
    # Macintosh Word".
    for parte in documento.part.package.iter_parts():
        if str(parte.partname) == "/docProps/app.xml":
            parte._blob = parte.blob.replace(b"Microsoft Macintosh Word", PROGRAMA.encode())
