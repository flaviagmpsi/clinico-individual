"""PDFs pequenos montados à mão para os testes: cada página é uma lista de (texto, tamanho da fonte).

Fonte padrão do PDF (Helvetica, sem embutir) com WinAnsi, o bastante para acento em português.
"""


def montar(paginas: list[list[tuple[str, float]]]) -> bytes:
    objetos: list[bytes] = []
    fonte = len(paginas) * 2 + 3
    ids_das_paginas = []
    for indice, linhas in enumerate(paginas):
        conteudo, y = [], 800
        for texto, tamanho in linhas:
            seguro = texto.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            conteudo.append(f"BT /F1 {tamanho} Tf 50 {y} Td ({seguro}) Tj ET")
            y -= tamanho * 1.6
        fluxo = "\n".join(conteudo).encode("cp1252")
        id_pagina, id_fluxo = 3 + indice * 2, 4 + indice * 2
        ids_das_paginas.append(id_pagina)
        objetos.append((id_pagina, f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {id_fluxo} 0 R "
                                   f"/Resources << /Font << /F1 {fonte} 0 R >> >> >>".encode()))
        objetos.append((id_fluxo, b"<< /Length %d >>\nstream\n" % len(fluxo) + fluxo + b"\nendstream"))
    filhos = " ".join(f"{i} 0 R" for i in ids_das_paginas)
    objetos = [(1, b"<< /Type /Catalog /Pages 2 0 R >>"),
               (2, f"<< /Type /Pages /Kids [{filhos}] /Count {len(paginas)} >>".encode()),
               *objetos,
               (fonte, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")]
    saida, posicoes = b"%PDF-1.4\n", {}
    for numero, corpo in objetos:
        posicoes[numero] = len(saida)
        saida += b"%d 0 obj\n" % numero + corpo + b"\nendobj\n"
    inicio_xref = len(saida)
    saida += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objetos) + 1)
    for numero in range(1, len(objetos) + 1):
        saida += b"%010d 00000 n \n" % posicoes[numero]
    saida += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objetos) + 1, inicio_xref)
    return saida
