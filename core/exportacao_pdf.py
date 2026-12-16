"""A folha composta em PDF (ADR-078). Carregado só na hora de exportar: ver a nota em `core.exportacao`."""

import io
from xml.sax.saxutils import escape

from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfgen import canvas
from reportlab.platypus import HRFlowable, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from core.exportacao import PROGRAMA, _TRACOS, _assinaturas, _paragrafos

def _latim(texto: str) -> str:
    """As fontes-padrão do PDF vão até o Windows-1252. O que passar disso vira "?", em vez de erro."""
    return (texto or "").encode("cp1252", "replace").decode("cp1252")


def _marcado(texto: str) -> str:
    return escape(_latim(texto)).replace("\n", "<br/>")


class _LaudasNumeradas(canvas.Canvas):
    """Numera "1/3" no rodapé — o total só se sabe no fim, então as páginas são guardadas e fechadas juntas."""

    rascunho = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._laudas = []

    def showPage(self):
        self._laudas.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._laudas)
        for estado in self._laudas:
            self.__dict__.update(estado)
            self._fechar_lauda(total)
            super().showPage()
        super().save()

    def _fechar_lauda(self, total: int) -> None:
        largura, altura = A4
        self.setFont("Times-Roman", 9)
        self.drawCentredString(largura / 2, 1.2 * cm, f"{self._pageNumber}/{total}")
        if self.rascunho:
            self.saveState()
            self.setFont("Helvetica-Bold", 84)
            self.setFillColorRGB(0.78, 0.16, 0.16, alpha=0.12)
            self.translate(largura / 2, altura / 2)
            self.rotate(30)
            self.drawCentredString(0, 0, "RASCUNHO")
            self.restoreState()


def gerar_pdf(folha: dict) -> bytes:
    base = ParagraphStyle("base", fontName="Times-Roman", fontSize=12, leading=19)
    estilos = {
        "timbre_nome": ParagraphStyle("timbre_nome", parent=base, fontName="Times-Bold", alignment=TA_CENTER, leading=15),
        "timbre": ParagraphStyle("timbre", parent=base, fontSize=10, leading=13, alignment=TA_CENTER, textColor="#444444"),
        "titulo": ParagraphStyle("titulo", parent=base, fontName="Times-Bold", fontSize=13, alignment=TA_CENTER),
        "subtitulo": ParagraphStyle("subtitulo", parent=base, fontName="Times-Italic", alignment=TA_CENTER),
        "item": ParagraphStyle("item", parent=base, fontName="Times-Bold", fontSize=11.5, spaceBefore=14, spaceAfter=2),
        "texto": ParagraphStyle("texto", parent=base, alignment=TA_JUSTIFY, spaceAfter=8),
        "local": ParagraphStyle("local", parent=base, alignment=TA_RIGHT, spaceBefore=26),
        "assinatura": ParagraphStyle("assinatura", parent=base, alignment=TA_CENTER, leading=15),
    }
    historia = []

    timbre = folha.get("timbre") or {}
    if timbre.get("nome") or timbre.get("endereco"):
        if timbre.get("nome"):
            historia.append(Paragraph(_marcado(timbre["nome"]), estilos["timbre_nome"]))
        if timbre.get("endereco"):
            historia.append(Paragraph(_marcado(timbre["endereco"]), estilos["timbre"]))
        historia += [Spacer(1, 4), HRFlowable(width="100%", thickness=0.6, color="#999999"), Spacer(1, 18)]

    historia.append(Paragraph(_marcado(folha["titulo"]), estilos["titulo"]))
    if folha.get("subtitulo"):
        historia.append(Paragraph(_marcado(folha["subtitulo"]), estilos["subtitulo"]))
    historia.append(Spacer(1, 16))

    blocos = folha.get("blocos", [])
    for posicao, (titulo, texto) in enumerate(blocos):
        if titulo:
            historia.append(Paragraph(_marcado(titulo.upper()), estilos["item"]))
            historia.append(HRFlowable(width="100%", thickness=0.4, color="#bbbbbb", spaceAfter=4))
        paragrafos = _paragrafos(texto)
        for indice, paragrafo in enumerate(paragrafos):
            ultimo = posicao == len(blocos) - 1 and indice == len(paragrafos) - 1
            fecho = f" {_TRACOS}" if folha.get("tracos") and ultimo else ""
            historia.append(Paragraph(_marcado(paragrafo) + fecho, estilos["texto"]))

    fecho = []
    if folha.get("local_e_data"):
        fecho.append(Paragraph(_marcado(folha["local_e_data"]) + ".", estilos["local"]))
    fecho.append(Spacer(1, 46))
    # Cada assinatura tem o traço do tamanho de uma assinatura — 7,5 cm —, e não da largura da folha. Entre duas,
    # uma coluna vazia separa os traços.
    celulas, larguras, tracos = [], [], []
    for linhas in _assinaturas(folha):
        if celulas:
            celulas.append("")
            larguras.append(1.2 * cm)
        tracos.append(len(celulas))
        celulas.append(Paragraph("<br/>".join(_marcado(linha) for linha in linhas), estilos["assinatura"]))
        larguras.append(7.5 * cm)
    tabela = Table([celulas], colWidths=larguras, hAlign="CENTER")
    tabela.setStyle(TableStyle([("TOPPADDING", (0, 0), (-1, 0), 4)]
                               + [("LINEABOVE", (coluna, 0), (coluna, 0), 0.7, "#111111") for coluna in tracos]))
    fecho.append(tabela)
    # A assinatura não fica sozinha numa lauda: o último parágrafo do texto vai junto com ela. Folha só com
    # assinatura é o que permite trocar o conteúdo que veio antes.
    if historia and isinstance(historia[-1], Paragraph):
        fecho.insert(0, historia.pop())
        # Se esse parágrafo era o único do item, o título do item vem junto — título não fica órfão no pé da lauda.
        if len(historia) >= 2 and isinstance(historia[-1], HRFlowable):
            fecho[0:0] = [historia[-2], historia[-1]]
            del historia[-2:]
    historia.append(KeepTogether(fecho))

    saida = io.BytesIO()
    documento = SimpleDocTemplate(saida, pagesize=A4, leftMargin=2.5 * cm, rightMargin=2.5 * cm, topMargin=2.5 * cm,
                                  bottomMargin=2.3 * cm, title=_latim(folha["titulo"]),
                                  author=_latim(folha.get("assinatura_nome", "")), creator=PROGRAMA, producer=PROGRAMA)
    tela = type("Laudas", (_LaudasNumeradas,), {"rascunho": bool(folha.get("rascunho"))})
    documento.build(historia, canvasmaker=tela)
    return saida.getvalue()


