"""Tirar de um texto os nomes que o sistema conhece, antes de ele sair para uma IA (ADR-111, ADR-149).

Mora no `core` porque dois apps precisam dela e um não pode depender do outro: o prontuário (`prontuarios/ia.py`)
e o Consultor (`consultor/respostas.py`). O algoritmo é o mesmo do prontuário, copiado sem mudança — a explicação
de cada escolha está nas docstrings abaixo.

⚠️ Pendência: `prontuarios/ia.anonimizar` ainda tem a cópia original. Quando ninguém estiver mexendo naquele
arquivo, ele deve passar a importar daqui, para as duas não divergirem.
"""

import re
import unicodedata

SUBSTITUTO = "[nome omitido]"
_CONECTIVOS = {"de", "da", "do", "das", "dos", "e", "di", "du", "del", "van", "von", "la", "le"}


def _sem_acento(texto: str) -> str:
    """Tira acento **mantendo uma posição para cada posição** do texto original.

    A versão ingênua — normalizar a string inteira — pode mudar o tamanho ("ﬁ" vira "fi"). Como a busca acontece
    no texto sem acento e o recorte no original, um caractere a mais desalinharia tudo dali em diante.
    """
    dobrados = []
    for c in texto:
        limpo = "".join(x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x))
        dobrados.append(limpo[:1] or c)
    return "".join(dobrados)


def _pedacos_do_nome(nome: str) -> list[str]:
    """As partes de um nome que valem procurar, da mais longa para a mais curta (sem "de", "da" e afins)."""
    partes = [p for p in re.split(r"\s+", nome.strip()) if len(p) > 2 and p.casefold() not in _CONECTIVOS]
    return sorted(partes, key=len, reverse=True)


def anonimizar(texto: str, *, nomes: list[str], substituto: str = SUBSTITUTO) -> str:
    """Troca por `substituto` os nomes conhecidos que aparecem no texto.

    Nome composto é procurado sem olhar maiúscula ("vitória campos" em sequência não é frase de ninguém). Nome de
    **uma palavra só** exige inicial maiúscula: muito nome brasileiro também é substantivo comum (Vitória, Rosa,
    Campos), e ignorar a caixa corromperia o texto em silêncio. O buraco conhecido — o primeiro nome sozinho e em
    minúscula — é coberto pela instrução do prompt.
    """
    if not texto:
        return texto
    compostos: list[str] = []
    isolados: list[str] = []
    for nome in nomes:
        nome = " ".join((nome or "").split())
        if not nome:
            continue
        if len(nome.split()) > 1:
            compostos.append(nome)
        elif len(nome) > 2:
            isolados.append(nome)
        isolados.extend(_pedacos_do_nome(nome))

    resultado = texto
    for alvo in sorted(set(compostos), key=len, reverse=True):
        resultado = _trocar(resultado, alvo, substituto, so_com_maiuscula=False)
    for alvo in sorted(set(isolados), key=len, reverse=True):
        resultado = _trocar(resultado, alvo, substituto, so_com_maiuscula=True)
    return resultado


def _trocar(texto: str, alvo: str, substituto: str, *, so_com_maiuscula: bool) -> str:
    padrao = re.compile(rf"\b{re.escape(_sem_acento(alvo))}\b", re.IGNORECASE)
    sem_acento = _sem_acento(texto)
    pedacos, fim = [], 0
    for achado in padrao.finditer(sem_acento):
        if so_com_maiuscula and not texto[achado.start()].isupper():
            continue
        pedacos.append(texto[fim:achado.start()])
        pedacos.append(substituto)
        fim = achado.end()
    if not pedacos:
        return texto
    pedacos.append(texto[fim:])
    return "".join(pedacos)
