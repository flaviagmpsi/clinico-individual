"""Lê o texto de uma nota de estudo: `[[ligações]]`, `#etiquetas` e menções (E11, ADR-148).

Puro texto, sem banco: é aqui que mora a especificação de `mapa-do-caso.md`, e os testes deste módulo são a prova
dela. Comportamento tirado do que o Obsidian faz para quem usa (ajuda oficial), não do código dele.

Tudo o que está em código — bloco cercado por ``` ou trecho entre crases — é ignorado, como no Obsidian: quem
escreve `[[x]]` dentro de código está mostrando a sintaxe, não ligando.
"""

import re
from dataclasses import dataclass
from datetime import date, time

# Um nome com estes caracteres não funcionaria como ligação: `#` abre seção, `|` abre o texto exibido, `^` abre
# bloco, `[` e `]` fecham a ligação, `:` o Obsidian também recusa.
CARACTERES_PROIBIDOS = "#|^:[]"

_LIGACAO = re.compile(r"\[\[([^\[\]\n]+?)\]\]")
_CODIGO_CERCADO = re.compile(r"^```[^\n]*(?:\n.*?(?:^```[^\n]*$|\Z)|\Z)", re.S | re.M)
_CODIGO_EM_LINHA = re.compile(r"`[^`\n]+`")
# A etiqueta começa depois de espaço, do começo da linha ou de pontuação de abertura — nunca no meio de palavra ou
# de endereço (`site.com/#parte`) — e não aceita espaço, o que separa `#etiqueta` de um título `# Título`.
_ETIQUETA = re.compile(r"(?<![^\s(\[,;*_>])#([\w\-/]+)", re.U)
_SESSAO = re.compile(
    r"^sess[aã]o\s+(\d{1,2})/(\d{1,2})/(\d{4})(?:\s+(?:às\s+)?(\d{1,2})(?:[:h](\d{2})?)?h?)?$", re.I)

TAMANHO_MAXIMO_ETIQUETA = 80
# Título curto demais vira ruído nas menções: "Eu" ou "Pai" apareceria em toda nota.
TAMANHO_MINIMO_PARA_MENCAO = 4


@dataclass(frozen=True)
class Referencia:
    """Uma `[[ligação]]` como escrita: onde está, para onde aponta e o que mostra."""

    inicio: int
    fim: int
    alvo: str
    secao: str = ""
    exibido: str = ""

    @property
    def rotulo(self) -> str:
        return self.exibido or self.alvo


def motivo_de_titulo_invalido(titulo: str) -> str | None:
    if not titulo:
        return "Dê um título à nota."
    proibidos = sorted({c for c in titulo if c in CARACTERES_PROIBIDOS})
    if proibidos:
        return ("O título não pode ter " + " ".join(proibidos) +
                " — esses sinais têm função dentro da ligação [[ ]].")
    if ler_sessao(titulo):
        return "Esse título é o nome de uma sessão. Escolha outro, para a ligação não confundir os dois."
    return None


def _apagar(texto: str, padrao: re.Pattern) -> str:
    """Troca o que casa por espaços do mesmo tamanho, para as posições continuarem valendo no texto original."""
    return padrao.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), texto)


def sem_codigo(texto: str) -> str:
    return _apagar(_apagar(texto, _CODIGO_CERCADO), _CODIGO_EM_LINHA)


def _referencia(m: re.Match) -> Referencia | None:
    miolo = m.group(1)
    destino, _, exibido = miolo.partition("|")
    alvo, _, secao = destino.partition("#")
    alvo = " ".join(alvo.split())
    if not alvo:
        return None
    return Referencia(m.start(), m.end(), alvo, secao.strip(), exibido.strip())


def ligacoes(texto: str) -> list[Referencia]:
    return [r for m in _LIGACAO.finditer(sem_codigo(texto)) if (r := _referencia(m))]


def etiquetas(texto: str) -> dict[str, str]:
    """`{chave sem maiúsculas: como foi escrita da primeira vez}`, na ordem em que aparecem."""
    limpo = _apagar(sem_codigo(texto), _LIGACAO)
    encontradas: dict[str, str] = {}
    for m in _ETIQUETA.finditer(limpo):
        nome = m.group(1).strip("/-")
        # Como no Obsidian: `#1984` não é etiqueta, `#y1984` é.
        if not nome or nome.replace("/", "").replace("-", "").isdigit() or len(nome) > TAMANHO_MAXIMO_ETIQUETA:
            continue
        encontradas.setdefault(nome.casefold(), nome)
    return encontradas


def ler_sessao(alvo: str) -> tuple[date, time | None] | None:
    """`Sessão 12/11/2026` ou `Sessão 12/11/2026 15:00` → a data (e a hora, se houver). Outra coisa → `None`."""
    m = _SESSAO.match(" ".join(alvo.split()))
    if not m:
        return None
    dia, mes, ano, hora, minuto = m.groups()
    try:
        data = date(int(ano), int(mes), int(dia))
        horario = time(int(hora), int(minuto or 0)) if hora else None
    except ValueError:
        return None
    return data, horario


def _mencoes(texto: str, titulo: str) -> list[re.Match]:
    if len(titulo) < TAMANHO_MINIMO_PARA_MENCAO:
        return []
    limpo = _apagar(sem_codigo(texto), _LIGACAO)
    padrao = re.compile(r"(?<!\w)" + re.escape(titulo) + r"(?!\w)", re.I | re.U)
    return list(padrao.finditer(limpo))


def tem_mencao(texto: str, titulo: str) -> bool:
    return bool(_mencoes(texto, titulo))


def ligar_primeira_mencao(texto: str, titulo: str) -> str:
    """O botão "Ligar" das menções sem ligação: a primeira ocorrência vira `[[Título]]`, mantendo a grafia."""
    achadas = _mencoes(texto, titulo)
    if not achadas:
        return texto
    m = achadas[0]
    escrito = texto[m.start():m.end()]
    ligacao = f"[[{titulo}]]" if escrito == titulo else f"[[{titulo}|{escrito}]]"
    return texto[:m.start()] + ligacao + texto[m.end():]


def renomear(texto: str, antigo: str, novo: str) -> str:
    """Troca o destino das ligações para `antigo` por `novo`, mantendo seção e texto exibido."""
    pedacos, ultimo = [], 0
    for ref in ligacoes(texto):
        if ref.alvo.casefold() != antigo.casefold():
            continue
        destino = novo + (f"#{ref.secao}" if ref.secao else "")
        pedacos += [texto[ultimo:ref.inicio], f"[[{destino}" + (f"|{ref.exibido}" if ref.exibido else "") + "]]"]
        ultimo = ref.fim
    return "".join(pedacos) + texto[ultimo:] if pedacos else texto


def trecho_em_volta(texto: str, inicio: int, fim: int, folga: int = 110) -> str:
    """O pedaço do parágrafo em volta de uma ocorrência, para "o que aponta para cá" mostrar o contexto."""
    comeco = texto.rfind("\n\n", 0, inicio)
    comeco = 0 if comeco < 0 else comeco + 2
    final = texto.find("\n\n", fim)
    final = len(texto) if final < 0 else final
    comeco, final = max(comeco, inicio - folga), min(final, fim + folga)
    trecho = " ".join(texto[comeco:final].split())
    return ("…" if comeco > 0 else "") + trecho + ("…" if final < len(texto) else "")


def trecho_da_ligacao(texto: str, alvo: str) -> str:
    for ref in ligacoes(texto):
        if ref.alvo.casefold() == alvo.casefold():
            return trecho_em_volta(texto, ref.inicio, ref.fim)
    return ""


def trecho_da_mencao(texto: str, titulo: str) -> str:
    achadas = _mencoes(texto, titulo)
    return trecho_em_volta(texto, achadas[0].start(), achadas[0].end()) if achadas else ""


def trecho_da_palavra(texto: str, palavra: str) -> str:
    i = texto.casefold().find(palavra.casefold())
    return trecho_em_volta(texto, i, i + len(palavra)) if i >= 0 else ""
