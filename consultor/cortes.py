"""Corta o texto de uma fonte em trechos citáveis (ADR-149, item 3).

**Norma se corta por dispositivo.** A citação precisa sair "Res. CFP 06/2019, Art. 9º, § 1º" e o cartão de fonte
precisa mostrar exatamente aquele texto — um corte por tamanho (a cada mil caracteres) partiria o artigo no meio e
juntaria o fim de um com o começo do outro, e a fonte citada deixaria de sustentar a frase.

A regra: um artigo curto é um trecho só, com caput, incisos e parágrafos. Um artigo longo vira um trecho para o
caput (com seus incisos) e um para cada parágrafo. O que vem antes do primeiro artigo (ementa, preâmbulo,
princípios do Código de Ética) e os anexos se cortam pelos títulos, e por tamanho quando não há título.

Material que não é norma (artigo, material do time, ficha) se corta pelos títulos em Markdown (`#`, `##`…).

Tudo aqui é texto puro, sem banco — é o que deixa testar cada forma de escrever uma norma sem montar nada.
"""

import re
from dataclasses import dataclass, replace

TAMANHO_MAXIMO = 1500   # caracteres; acima disso, o artigo se divide em caput + parágrafos
MARCA_DE_PAGINA = re.compile(r"^\[página (\d+)\]$")   # posta por `consultor/pdf.py`

# O "-A" de "Art. 5º-A" vem colado; "Art. 1º - Aprovar" é travessão seguido do texto, não artigo acrescido.
_ARTIGO = re.compile(r"^Art\.?\s*(\d+)\s*(?:º|°|o\b|ª)?(-[A-Z](?![A-Za-zÀ-ú]))?\s*[.\-–—]?\s*")
_PARAGRAFO = re.compile(r"^(§\s*(\d+)\s*(?:º|°|o\b)?|Par[áa]grafo\s+[úu]nico)", re.IGNORECASE)
_DIVISAO = re.compile(r"^(T[ÍI]TULO|CAP[ÍI]TULO|SE[ÇC][ÃA]O|SUBSE[ÇC][ÃA]O|LIVRO|PARTE)\b\s*([IVXLC\d]+)?", re.IGNORECASE)
_ANEXO = re.compile(r"^\[?ANEXO\b", re.IGNORECASE)
_TITULO_MD = re.compile(r"^(#{1,6})\s+(.*)$")
_ROMANO = re.compile(r"(?=[IVXLC])(C[D]|D?C{0,3})(X[CL]|L?X{0,3})(I[XV]|V?I{0,3})")


@dataclass(frozen=True)
class Corte:
    rotulo: str
    texto: str
    caminho: str = ""
    pagina: int | None = None


@dataclass(frozen=True)
class ArquivoDeNorma:
    metadados: dict
    texto: str


# --- leitura do arquivo do acervo -------------------------------------------------------------------------------
def ler_arquivo_de_norma(conteudo: str) -> ArquivoDeNorma:
    """Lê o formato de `consultor/acervo/normas/*.txt`: cabeçalho `chave: valor`, uma linha `---`, o texto."""
    cabecalho, separador, texto = conteudo.partition("\n---\n")
    if not separador:
        raise ValueError("O arquivo da norma precisa de um cabeçalho, uma linha `---` e o texto.")
    metadados = {}
    for linha in cabecalho.splitlines():
        if ":" in linha:
            chave, valor = linha.split(":", 1)
            metadados[chave.strip().lower()] = valor.strip()
    return ArquivoDeNorma(metadados=metadados, texto=texto.strip())


# --- norma ------------------------------------------------------------------------------------------------------
def _linhas(texto: str) -> list[str]:
    return [linha.strip() for linha in texto.replace("\r\n", "\n").split("\n") if linha.strip()]


def _numero_ordinal(numero: str) -> str:
    """Até o nono, ordinal; do décimo em diante, cardinal — a regra da LC 95/1998, art. 10, I."""
    return f"{numero}º" if int(numero) < 10 else numero


def _rotulo_do_artigo(linha: str) -> str | None:
    encontrado = _ARTIGO.match(linha)
    if not encontrado:
        return None
    letra = (encontrado.group(2) or "").replace(" ", "")
    return f"Art. {_numero_ordinal(encontrado.group(1))}{letra}"


def _rotulo_do_paragrafo(linha: str) -> str | None:
    encontrado = _PARAGRAFO.match(linha)
    if not encontrado:
        return None
    if encontrado.group(2):
        return f"§ {_numero_ordinal(encontrado.group(2))}"
    return "Parágrafo único"


def _e_titulo_em_caixa_alta(linha: str) -> bool:
    # "RESOLVE:" e "O CONSELHO FEDERAL DE PSICOLOGIA, (...) RESOLVE:" abrem o texto que vem; não são título.
    if linha.rstrip().endswith((":", ",")):
        return False
    letras = [c for c in linha if c.isalpha()]
    return len(letras) >= 4 and all(c.isupper() for c in letras) and not _rotulo_do_artigo(linha)


def _frase(titulo: str) -> str:
    """"PRINCÍPIOS FUNDAMENTAIS" → "Princípios fundamentais": rótulo é frase normal, sem caixa alta (ADR-140)."""
    titulo = titulo.strip(" .:-–—")
    if not titulo.isupper():
        return titulo
    # O numeral romano continua numeral: "CAPÍTULO II" vira "Capítulo II", não "Capítulo ii".
    palavras = [p if _ROMANO.fullmatch(p) else p.lower() for p in titulo.split()]
    frase = " ".join(palavras)
    return frase[:1].upper() + frase[1:]


def _por_tamanho(rotulo: str, paragrafos: list[str], caminho: str) -> list[Corte]:
    """Junta parágrafos até o tamanho máximo. Um parágrafo maior que o máximo fica inteiro — cortar frase, nunca."""
    blocos, atual = [], []
    for paragrafo in paragrafos:
        if atual and len("\n".join(atual + [paragrafo])) > TAMANHO_MAXIMO:
            blocos.append(atual)
            atual = []
        atual.append(paragrafo)
    if atual:
        blocos.append(atual)
    if len(blocos) == 1:
        return [Corte(rotulo, "\n".join(blocos[0]), caminho)]
    return [Corte(f"{rotulo} (parte {i})", "\n".join(bloco), caminho) for i, bloco in enumerate(blocos, 1)]


def _cortar_fora_dos_artigos(linhas: list[str], rotulo_padrao: str) -> list[Corte]:
    """Preâmbulo e anexos: corta em cada título em caixa alta; sem título, por tamanho."""
    cortes, rotulo, atual = [], rotulo_padrao, []
    for linha in linhas:
        if _e_titulo_em_caixa_alta(linha) and len(linha) <= 120:
            if atual:
                cortes += _por_tamanho(rotulo, atual, "")
            rotulo, atual = _frase(linha), [linha]
        else:
            atual.append(linha)
    if atual:
        cortes += _por_tamanho(rotulo, atual, "")
    return cortes


def _cortar_artigo(rotulo: str, linhas: list[str], caminho: str) -> list[Corte]:
    inteiro = "\n".join(linhas)
    if len(inteiro) <= TAMANHO_MAXIMO:
        return [Corte(rotulo, inteiro, caminho)]
    # Longo: caput (com incisos) num trecho, cada parágrafo (com os seus incisos) noutro.
    partes: list[tuple[str, list[str]]] = [(rotulo, [])]
    for linha in linhas:
        paragrafo = _rotulo_do_paragrafo(linha)
        if paragrafo:
            partes.append((f"{rotulo}, {paragrafo}", []))
        partes[-1][1].append(linha)
    cortes = []
    for rotulo_da_parte, linhas_da_parte in partes:
        if linhas_da_parte:
            cortes += _por_tamanho(rotulo_da_parte, linhas_da_parte, caminho)
    return cortes


def cortar_norma(texto: str) -> list[Corte]:
    linhas = _linhas(texto)
    preambulo: list[str] = []
    artigos: list[dict] = []   # artigos e blocos sob título solto, na ordem do texto
    anexo: list[str] = []
    divisoes: dict[str, str] = {}
    pendente_de_titulo: str | None = None   # "CAPÍTULO II" cujo nome ("DO SIGILO") vem na linha seguinte

    ordem = ["LIVRO", "PARTE", "TITULO", "CAPITULO", "SECAO", "SUBSECAO", "SOLTO"]

    def abrir_divisao(nivel: str, nome: str) -> None:
        # Capítulo novo apaga a seção do capítulo anterior; título novo apaga os dois.
        for mais_fundo in ordem[ordem.index(nivel):]:
            divisoes.pop(mais_fundo, None)
        divisoes[nivel] = nome

    def caminho_atual() -> str:
        return " · ".join(divisoes.values())

    ultimo_numero = 0
    for linha in linhas:
        if anexo or (artigos and _ANEXO.match(linha)):
            anexo.append(linha)
            continue
        rotulo = _rotulo_do_artigo(linha)
        divisao = _DIVISAO.match(linha)
        titulo_solto = _e_titulo_em_caixa_alta(linha) and len(linha) <= 120
        if rotulo:
            if not artigos:
                # Os títulos que fecham o preâmbulo ("DAS RESPONSABILIDADES DO PSICÓLOGO") são do primeiro artigo,
                # não do preâmbulo: sem isto viravam um trecho com nada além do título.
                titulos_do_fim = []
                while preambulo and _e_titulo_em_caixa_alta(preambulo[-1]):
                    titulos_do_fim.insert(0, preambulo.pop())
                if titulos_do_fim:
                    abrir_divisao("SOLTO", " — ".join(_frase(titulo) for titulo in titulos_do_fim))
            numero = int(_ARTIGO.match(linha).group(1))
            if numero < ultimo_numero:
                # A numeração recomeçou: o que veio antes é a resolução que aprova o texto (o Código de Ética
                # abre com os três artigos da Res. 010/2005 e depois tem os seus próprios Art. 1º a 25). Sem isto,
                # haveria dois "Art. 1º" e a citação não diria qual.
                for anterior in artigos:
                    if anterior["artigo"]:
                        anterior["rotulo"] = f"Resolução de aprovação, {anterior['rotulo']}"
            ultimo_numero = numero
            pendente_de_titulo = None
            artigos.append({"rotulo": rotulo, "linhas": [linha], "caminho": caminho_atual(), "artigo": True})
        elif divisao and artigos:
            nivel = divisao.group(1).upper().replace("Í", "I").replace("Ç", "C").replace("Ã", "A")
            abrir_divisao(nivel, _frase(linha))
            pendente_de_titulo = nivel
        elif pendente_de_titulo and titulo_solto:
            divisoes[pendente_de_titulo] = f"{divisoes[pendente_de_titulo]} — {_frase(linha)}"
            pendente_de_titulo = None
        elif artigos and titulo_solto:
            # Título sem "Capítulo" na frente, entre artigos ("DAS DISPOSIÇÕES GERAIS", "APRESENTAÇÃO"): abre uma
            # divisão e um bloco próprio. O texto que vier antes do próximo artigo é desse bloco, não do artigo de
            # cima — senão a Apresentação e os Princípios do Código grudavam no Art. 3º da resolução.
            abrir_divisao("SOLTO", _frase(linha))
            artigos.append({"rotulo": _frase(linha), "linhas": [], "caminho": "", "artigo": False})
        elif artigos:
            pendente_de_titulo = None
            artigos[-1]["linhas"].append(linha)
        else:
            preambulo.append(linha)

    # Nome e cargo de quem assinou, depois do último artigo ("HUMBERTO VERONA / Conselheiro Presidente"), não
    # respondem pergunta nenhuma — e viravam um trecho com o nome de uma pessoa por rótulo.
    while artigos and not artigos[-1]["artigo"] and len(" ".join(artigos[-1]["linhas"])) < 80:
        artigos.pop()

    cortes = _cortar_fora_dos_artigos(preambulo, "Preâmbulo") if preambulo else []
    for entrada in artigos:
        if not entrada["linhas"]:
            continue
        if entrada["artigo"]:
            cortes += _cortar_artigo(entrada["rotulo"], entrada["linhas"], entrada["caminho"])
        else:
            cortes += _por_tamanho(entrada["rotulo"], entrada["linhas"], entrada["caminho"])
    if anexo:
        cortes += _cortar_fora_dos_artigos(anexo, "Anexo")
    return cortes


# --- material que não é norma -----------------------------------------------------------------------------------
def cortar_por_secao(texto: str) -> list[Corte]:
    """Corta pelos títulos em Markdown; o caminho guarda os títulos de cima ("Contrato · Faltas")."""
    cortes, pilha, atual = [], [], []
    rotulo = "Introdução"

    def fechar():
        if atual:
            cortes.extend(_por_tamanho(rotulo, atual, " · ".join(t for _, t in pilha[:-1])))

    for linha in _linhas(texto):
        titulo = _TITULO_MD.match(linha)
        if titulo:
            fechar()
            nivel, nome = len(titulo.group(1)), titulo.group(2).strip()
            while pilha and pilha[-1][0] >= nivel:
                pilha.pop()
            pilha.append((nivel, nome))
            rotulo, atual = nome, []
        else:
            atual.append(linha)
    fechar()
    return cortes


def cortar(texto: str, *, e_norma: bool) -> list[Corte]:
    """Corta o texto; se ele veio de um PDF (`[página N]`, ver `consultor/pdf.py`), cada trecho leva a página em que
    começa. A marca sai do texto antes do corte: no meio de um artigo, ela o partiria em dois."""
    linhas, paginas, pagina = [], [], None
    for linha in _linhas(texto):
        marca = MARCA_DE_PAGINA.match(linha)
        if marca:
            pagina = int(marca.group(1))
            continue
        linhas.append(linha)
        paginas.append(pagina)
    limpo = "\n".join(linhas)
    cortes = cortar_norma(limpo) if e_norma else cortar_por_secao(limpo)
    if pagina is None:
        return cortes
    # Os cortes saem na ordem do texto: cada um é procurado depois do anterior, para a frase repetida em duas
    # páginas não puxar o trecho para a primeira.
    com_pagina, cursor = [], 0
    for corte in cortes:
        primeira = corte.texto.split("\n", 1)[0][:40]
        achada = next((i for i in range(cursor, len(linhas)) if linhas[i].startswith(primeira)), None)
        if achada is None:
            achada = min(cursor, len(linhas) - 1)
        else:
            cursor = achada + 1
        com_pagina.append(replace(corte, pagina=paginas[achada]))
    return com_pagina
