"""Tirar de um texto os nomes que o sistema conhece, antes de ele sair para uma IA (ADR-111, ADR-149).

Mora no `core` porque dois apps precisam dela e um não pode depender do outro: o prontuário (`prontuarios/ia.py`)
e o Consultor (`consultor/respostas.py`). O prontuário importa daqui desde
2026-12-18; antes havia uma cópia em `prontuarios/ia.py`. A explicação de cada escolha está nas docstrings abaixo.
"""

import re
import unicodedata

SUBSTITUTO = "[nome omitido]"
_CONECTIVOS = {"de", "da", "do", "das", "dos", "e", "di", "du", "del", "van", "von", "la", "le"}


def _sem_acento(texto: str) -> str:
    """Tira acento **mantendo uma posição para cada posição** do texto original.

    A versão ingênua — normalizar a string inteira e filtrar os acentos — pode mudar o tamanho, porque há
    caracteres que se decompõem em vários ("ﬁ" vira "fi", "ß" vira "ss"). Como a busca acontece no texto sem
    acento e o recorte no texto original, um caractere a mais desalinharia tudo dali em diante e cortaria a
    frase no lugar errado. Dobrando caractere a caractere, os dois textos têm sempre o mesmo comprimento.
    """
    dobrados = []
    for c in texto:
        limpo = "".join(x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x))
        dobrados.append(limpo[:1] or c)
    return "".join(dobrados)


def _pedacos_do_nome(nome: str) -> list[str]:
    """As partes de um nome que valem procurar no texto, da mais longa para a mais curta.

    Conectivos ("de", "da") e pedaços de até duas letras ficam de fora: sozinhos não identificam ninguém e
    estragariam o texto ao redor.
    """
    partes = [p for p in re.split(r"\s+", nome.strip()) if len(p) > 2 and p.casefold() not in _CONECTIVOS]
    return sorted(partes, key=len, reverse=True)


def anonimizar(texto: str, *, nomes: list[str], substituto: str = SUBSTITUTO) -> str:
    """Tira do texto os nomes que o sistema conhece, antes de ele sair da máquina.

    Procura primeiro o nome inteiro e depois cada parte dele, da mais longa para a mais curta — assim "Maria
    Clara Souza" vira um substituto só, e não três emendados. Acento é sempre ignorado, porque a transcrição
    erra acento o tempo todo.

    **Maiúscula, porém, não é ignorada quando o alvo é uma palavra só** — e isso é uma decisão, não um descuido.
    Muito nome brasileiro também é substantivo comum: Vitória, Rosa, Campos, Leão, Pinto, Coelho. Ignorando a
    caixa, "contou uma vitória no trabalho" virava "contou uma [nome omitido] no trabalho", e o relato chegava
    corrompido ao modelo — em silêncio, porque ninguém compara o antes com o depois. Exigir inicial maiúscula
    separa o nome próprio do substantivo, que é como a escrita já os separa.
    O nome **composto** continua sendo procurado sem olhar a caixa: "vitória campos" em sequência não é frase
    de ninguém. Fica um buraco conhecido — o primeiro nome sozinho e em minúscula escapa —, e quem o fecha é a
    instrução do prompt, que manda o modelo não reproduzir nome próprio nenhum.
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
    """Troca `alvo` por `substituto` em `texto`, comparando sem acento e recortando o texto original."""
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
