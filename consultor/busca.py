"""Achar no acervo os trechos que respondem a uma pergunta (ADR-149).

**Busca híbrida, sem infraestrutura nova.** Duas listas, do mesmo Postgres:
- **por palavra** — o índice de texto em português sem acento (`consultor_pt`), que acha "sigilo" quando a norma
  diz "sigilo" e acha "Art. 9º" quando alguém pergunta pelo artigo;
- **por sentido** — o vetor (`pgvector`), que acha "posso contar para a mãe?" no artigo do sigilo, que não usa
  nenhuma dessas palavras.
As duas se juntam por posição (*reciprocal rank fusion*): cada trecho soma 1/(60 + posição) em cada lista. Não
precisa calibrar uma nota contra a outra, e o trecho que aparece bem nas duas sobe.

**Degradar com honestidade (ADR-012).** Sem a extensão `vector` no banco, ou sem chave da IA, a busca continua só
por palavra e diz isso no resultado (`modo`). Nunca falha a tela por causa do vetor.

Só entra documento **publicado**. Documento revogado fica de fora, a não ser que se peça — a resposta pode
mencionar a regra antiga, mas nunca como regra atual (ADR-149, item 3).
"""

from dataclasses import dataclass, field

from django.db import connection

from consultor import ia
from consultor.models import Documento, Trecho

CONFIGURACAO_DE_TEXTO = "consultor_pt"
_POR_LISTA = 30
_K_DA_FUSAO = 60
_FRACAO_COMUM = 0.12   # palavra em mais de 12% dos trechos não ajuda a escolher entre eles (de 0,10 a 0,15 dá igual)


@dataclass
class Resultado:
    trecho: Trecho
    pontuacao: float
    posicao_por_palavra: int | None = None
    posicao_por_sentido: int | None = None


@dataclass
class Busca:
    resultados: list[Resultado] = field(default_factory=list)
    modo: str = "palavra"           # "palavra" ou "híbrida"
    aviso: str = ""                 # por que não foi híbrida, quando não foi


_tem_coluna_de_vetor: bool | None = None


def vetor_disponivel() -> bool:
    """A coluna `vetor` existe neste banco? (Só existe onde a extensão `vector` existe — ADR-151.)"""
    global _tem_coluna_de_vetor
    if _tem_coluna_de_vetor is None:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM information_schema.columns "
                "WHERE table_name = 'consultor_trecho' AND column_name = 'vetor'")
            _tem_coluna_de_vetor = cursor.fetchone() is not None
    return _tem_coluna_de_vetor


def _filtro(incluir_revogados: bool, areas=(), tipos=()) -> tuple[str, list]:
    condicao = "d.situacao = %s"
    parametros: list = [Documento.Situacao.PUBLICADO]
    if not incluir_revogados:
        condicao += " AND d.revogado_em IS NULL"
    if areas:
        condicao += " AND d.area = ANY(%s)"
        parametros.append(list(areas))
    if tipos:
        condicao += " AND d.tipo = ANY(%s)"
        parametros.append(list(tipos))
    return condicao, parametros


def _por_palavra(pergunta: str, filtro: tuple[str, list]) -> list[int]:
    """Os trechos com as palavras **raras** da pergunta, os mais concentrados nelas primeiro.

    Três escolhas, cada uma medida no conjunto de avaliação (31 → 43 acertos em 60, só por palavra):
    - **qualquer palavra, não todas** — exigir todas (`plainto_tsquery`) não deixa passar quase nada numa
      pergunta escrita em frase;
    - **sem as palavras comuns do acervo** — "psicólogo", "paciente", "documento" estão em boa parte dos trechos
      e puxavam para cima os artigos longos, que têm todas elas. Sai a palavra que aparece em mais de
      `_FRACAO_COMUM` dos trechos publicados; se não sobrar nenhuma, voltam todas;
    - **ponderar pelo tamanho** (normalização 8 do `ts_rank_cd`: divide pelo número de palavras distintas do
      trecho) — o artigo curto que fala só daquilo vence o longo que fala de tudo.
    """
    condicao, parametros = filtro
    with connection.cursor() as cursor:
        cursor.execute(
            f"""
            WITH termos AS (
                SELECT DISTINCT unnest(tsvector_to_array(to_tsvector(%s::regconfig, %s))) AS lexema
            ), frequencia AS (
                SELECT word, ndoc FROM ts_stat(
                    'SELECT t.busca FROM consultor_trecho t JOIN consultor_documento d ON d.id = t.documento_id
                      WHERE d.situacao = ''PUBLICADO''')
            ), total AS (
                SELECT greatest(count(*), 1)::float AS n
                  FROM consultor_trecho t JOIN consultor_documento d ON d.id = t.documento_id
                 WHERE d.situacao = 'PUBLICADO'
            ), presentes AS (
                SELECT termos.lexema, frequencia.ndoc / total.n AS fracao
                  FROM termos JOIN frequencia ON frequencia.word = termos.lexema, total
            ), escolhidos AS (
                SELECT lexema FROM presentes WHERE fracao <= %s
                UNION ALL
                SELECT lexema FROM presentes WHERE NOT EXISTS (SELECT 1 FROM presentes WHERE fracao <= %s)
            ), q AS (
                SELECT string_agg(quote_literal(lexema), ' | ')::tsquery AS consulta FROM escolhidos
            )
            SELECT t.id
              FROM consultor_trecho t
              JOIN consultor_documento d ON d.id = t.documento_id, q
             WHERE {condicao} AND q.consulta IS NOT NULL AND t.busca @@ q.consulta
             ORDER BY ts_rank_cd(t.busca, q.consulta, 8) DESC, t.id
             LIMIT %s
            """,
            [CONFIGURACAO_DE_TEXTO, pergunta, _FRACAO_COMUM, _FRACAO_COMUM, *parametros, _POR_LISTA],
        )
        return [linha[0] for linha in cursor.fetchall()]


def _por_sentido(vetor: list[float], filtro: tuple[str, list]) -> list[int]:
    condicao, parametros = filtro
    literal = "[" + ",".join(f"{x:.7f}" for x in vetor) + "]"
    with connection.cursor() as cursor:
        cursor.execute(
            f"""
            SELECT t.id
              FROM consultor_trecho t
              JOIN consultor_documento d ON d.id = t.documento_id
             WHERE {condicao} AND t.vetor IS NOT NULL
             ORDER BY t.vetor <=> %s::vector, t.id
             LIMIT %s
            """,
            [*parametros, literal, _POR_LISTA],
        )
        return [linha[0] for linha in cursor.fetchall()]


def fundir(*listas: list[int], k: int = _K_DA_FUSAO) -> list[tuple[int, float]]:
    """Reciprocal rank fusion: cada id soma 1/(k + posição) em cada lista em que aparece."""
    pontos: dict[int, float] = {}
    for lista in listas:
        for posicao, identificador in enumerate(lista, 1):
            pontos[identificador] = pontos.get(identificador, 0.0) + 1.0 / (k + posicao)
    return sorted(pontos.items(), key=lambda item: (-item[1], item[0]))


def buscar(pergunta: str, *, limite: int = 8, incluir_revogados: bool = False, areas=(), tipos=()) -> Busca:
    """`areas` e `tipos` restringem a busca a um assunto (ADR-162); vazios, ela corre o acervo publicado inteiro."""
    pergunta = (pergunta or "").strip()
    if not pergunta:
        return Busca()

    filtro = _filtro(incluir_revogados, areas, tipos)
    por_palavra = _por_palavra(pergunta, filtro)
    por_sentido: list[int] = []
    busca = Busca()
    if not vetor_disponivel():
        busca.aviso = "Busca só por palavra: este banco não tem a extensão de vetores."
    elif not ia.disponivel():
        busca.aviso = "Busca só por palavra: a IA não está configurada."
    else:
        try:
            por_sentido = _por_sentido(ia.vetorizar([pergunta])[0], filtro)
            busca.modo = "híbrida"
        except ia.IAIndisponivel:
            busca.aviso = "Busca só por palavra: a IA não respondeu agora."

    fundidos = fundir(por_palavra, por_sentido)[:limite]
    trechos = Trecho.objects.select_related("documento").in_bulk([i for i, _ in fundidos])
    for identificador, pontos in fundidos:
        busca.resultados.append(Resultado(
            trecho=trechos[identificador],
            pontuacao=pontos,
            posicao_por_palavra=por_palavra.index(identificador) + 1 if identificador in por_palavra else None,
            posicao_por_sentido=por_sentido.index(identificador) + 1 if identificador in por_sentido else None,
        ))
    return busca
