"""O adaptador do Consultor com o provedor de IA (ADR-149, item 5; regra 3.4 do claude.md).

O domínio do Consultor conhece "transformar texto em vetor para achar trecho parecido". Não conhece provedor,
modelo nem chave — é o que deixa trocar a OpenAI por outro provedor mexendo só aqui.

Separado de `prontuarios/ia.py` de propósito: o Consultor não pode depender de `prontuarios` (fronteira de apps),
e o que um faz não se mistura com o outro — este nunca vê nada de paciente.
"""

from django.conf import settings

MODELO_DE_VETOR = "text-embedding-3-small"
DIMENSOES = 1536            # precisa bater com a coluna `consultor_trecho.vetor` (migração 0002)
_LOTE = 96                  # textos por chamada; a API aceita mais, mas um lote menor falha menor


class IAIndisponivel(RuntimeError):
    """Sem chave, ou o provedor recusou. Quem chama degrada para a busca só por palavra (ADR-012)."""


def chave() -> str:
    return (getattr(settings, "OPENAI_API_KEY", "") or "").strip()


def disponivel() -> bool:
    return bool(chave())


def vetorizar(textos: list[str]) -> list[list[float]]:
    """Um vetor por texto, na mesma ordem."""
    if not textos:
        return []
    if not disponivel():
        raise IAIndisponivel("Sem chave da OpenAI configurada.")
    from openai import OpenAI   # importado aqui: quem não usa IA não paga o custo de carregar a biblioteca

    cliente = OpenAI(api_key=chave())
    vetores: list[list[float]] = []
    try:
        for inicio in range(0, len(textos), _LOTE):
            resposta = cliente.embeddings.create(
                model=MODELO_DE_VETOR, input=textos[inicio:inicio + _LOTE], dimensions=DIMENSOES)
            vetores += [item.embedding for item in sorted(resposta.data, key=lambda item: item.index)]
    except Exception as erro:   # rede, cota, chave revogada: para quem chama, tudo é "sem vetor agora"
        raise IAIndisponivel(str(erro)) from erro
    return vetores


MODELO_PADRAO = "gpt-4o"


def redigir(instrucoes: str, pedido: str) -> str:
    """Pede ao modelo a resposta, em JSON, a partir da pergunta e dos trechos. Devolve o texto cru do modelo.

    Quem confere se o que voltou se apoia nos trechos é `consultor/respostas.py`, por código — aqui só se fala com
    o provedor.
    """
    if not disponivel():
        raise IAIndisponivel("Sem chave da OpenAI configurada.")
    from openai import OpenAI

    cliente = OpenAI(api_key=chave(), timeout=60)
    chamada = dict(
        model=getattr(settings, "OPENAI_MODELO", MODELO_PADRAO),
        messages=[{"role": "system", "content": instrucoes}, {"role": "user", "content": pedido}],
        response_format={"type": "json_object"},
    )
    try:
        # temperature baixa: a resposta tem de ficar perto da letra do trecho. Modelos que só aceitam o padrão
        # recusam o parâmetro — aí refazemos sem ele, como o prontuário faz.
        resposta = cliente.chat.completions.create(**chamada, temperature=0.1)
    except Exception as erro:
        if "temperature" not in str(erro).lower():
            raise IAIndisponivel(str(erro)) from erro
        try:
            resposta = cliente.chat.completions.create(**chamada)
        except Exception as erro:
            raise IAIndisponivel(str(erro)) from erro
    return (resposta.choices[0].message.content or "").strip()
