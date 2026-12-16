"""Da folha composta ao arquivo: PDF e DOCX (ADR-078).

Mora em `core` porque serve a mais de um app — documentos psicológicos e prontuário — e não conhece nenhum: recebe
uma **folha**, que é um dicionário simples, e devolve bytes. Quem compõe a folha é o app dono do conteúdo.

A folha::

    {"titulo": "DECLARAÇÃO", "subtitulo": "", "blocos": [("", "Declara-se…"), ("Análise", "…")],
     "local_e_data": "Belo Horizonte, 31 de maio de 2025",
     "assinatura_nome": "Ana Ribeiro", "assinatura_crp": "CRP 04/123456", "segunda_assinatura": "",
     "tracos": False, "timbre": {"nome": "…", "endereco": "…"}, "rascunho": False}

**Forma, conforme a Res. CFP nº 06/2019:** título centralizado; texto justificado; no atestado, o espaço que sobra é
fechado com traços (Art. 10, §5º); encerramento com local, data, nome e CRP; **laudas numeradas** no rodapé
("1/3") — a rubrica e o carimbo são de punho, ou a assinatura é eletrônica. Rascunho sai marcado como rascunho:
arquivo solto não pode se passar por documento emitido.

O PDF usa as fontes-padrão do formato (Times), que cobrem o português inteiro. Caractere fora delas — um emoji
colado no texto — é trocado por "?" em vez de derrubar a geração.

**As bibliotecas de PDF e de Word moram em `exportacao_pdf` e `exportacao_docx`** e só carregam quando alguém exporta
(Etapa 8 da rodada de UX): juntas levavam perto de 1 s para carregar, em todo arranque do servidor, para servir uma
tela que quase ninguém abre logo depois de o Polaris acordar. Quem usa continua chamando `gerar_pdf`, `gerar_docx` e
`GERADORES` daqui.
"""

TIPO_PDF = "application/pdf"
TIPO_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
# Os traços que fecham o atestado, em grupos: um bloco único de 90 traços não cabe no resto da linha e o
# editor o joga inteiro para a linha de baixo, deixando um buraco justamente onde os traços deviam estar.
_TRACOS = " ".join(["----"] * 28)
_AVISO_DE_RASCUNHO = "RASCUNHO — documento ainda não emitido"
# Nas propriedades do arquivo, a autora é quem assina e o programa é o Polaris. Sem isso o PDF dizia "(anonymous)" e
# o nome de uma biblioteca, e o Word dizia "python-docx" — num documento que a psicóloga assina e entrega.
PROGRAMA = "Polaris"


def timbre_de(usuario) -> dict:
    """O cabeçalho da folha, a partir do perfil: nome da clínica e endereço. Vazio, não há timbre."""
    nome = getattr(usuario, "nome_clinica", "") or ""
    rua = getattr(usuario, "logradouro", "") or ""
    partes = []
    if rua:
        numero = getattr(usuario, "numero", "")
        complemento = getattr(usuario, "complemento", "")
        partes.append(rua + (f", {numero}" if numero else "") + (f" — {complemento}" if complemento else ""))
        if getattr(usuario, "bairro", ""):
            partes.append(usuario.bairro)
        if getattr(usuario, "cidade", ""):
            partes.append(usuario.cidade + (f"/{usuario.uf}" if getattr(usuario, "uf", "") else ""))
    return {"nome": nome, "endereco": " · ".join(partes)}


def _assinaturas(folha: dict) -> list:
    """Cada assinatura é a lista de linhas que vai embaixo do traço. A de quem recebe ou autoriza vem primeiro."""
    assinaturas = []
    if folha.get("segunda_assinatura"):
        assinaturas.append([folha["segunda_assinatura"]])
    assinaturas.append([linha for linha in [folha.get("assinatura_nome", ""), folha.get("assinatura_crp", "")] if linha])
    return assinaturas


def _paragrafos(texto: str) -> list:
    return [paragrafo for paragrafo in (texto or "").split("\n\n") if paragrafo.strip()]


def gerar_pdf(folha: dict) -> bytes:
    from core.exportacao_pdf import gerar_pdf as gerar

    return gerar(folha)


def gerar_docx(folha: dict) -> bytes:
    from core.exportacao_docx import gerar_docx as gerar

    return gerar(folha)


GERADORES = {"pdf": (gerar_pdf, TIPO_PDF), "docx": (gerar_docx, TIPO_DOCX)}
