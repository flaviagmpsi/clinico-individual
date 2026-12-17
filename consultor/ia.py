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


def decidir(entrada: str, perguntas: list[dict]) -> dict[str, dict]:
    """Decisions API (ADR-162, item 7): perguntas de resposta fechada sobre o mesmo texto, numa chamada só.

    Devolve as respostas pelo `name` de cada pergunta, com `probability` e `confidence` já em número. A que o
    modelo recusou (`type: refusal`) não vem; quem chama trata a falta como "não sei" e segue sem a decisão. Resposta
    fora do formato vira `IAIndisponivel`: a decisão só ajuda, e nunca pode derrubar a pergunta.
    """
    if not disponivel():
        raise IAIndisponivel("Sem chave da OpenAI configurada.")
    from openai import OpenAI

    corpo = {"model": settings.OPENAI_MODELO_DE_DECISAO, "input": entrada, "questions": perguntas}
    try:
        # Rápida ou nada: a decisão só ajuda a busca, e sem ela a pergunta segue no acervo inteiro.
        cliente = OpenAI(api_key=chave(), timeout=10, max_retries=1)
        # O SDK ainda não tem `client.decisions`; a rota genérica manda o mesmo pedido, com a chave e as retentativas.
        resposta = cliente.post("/decisions", body=corpo, cast_to=object)
        respostas = {}
        for item in resposta["answers"]:
            if item["type"] == "refusal":
                continue
            respostas[item["name"]] = {**item, "probability": float(item.get("probability") or 0),
                                       "confidence": float(item.get("confidence") or 0)}
    except Exception as erro:   # rede, cota, ou um corpo que não é o combinado (texto, lista, número em texto…)
        raise IAIndisponivel(str(erro)) from erro
    return respostas


MODELO_DE_BUSCA_PADRAO = "gpt-4o-mini"

INSTRUCOES_DA_BUSCA = """Você prepara a busca de um assistente que responde dúvidas profissionais de psicólogas
brasileiras com base em normas: Código de Ética do Psicólogo, resoluções do CFP (documentos, prontuário, atendimento
on-line, psicoterapia, avaliação, publicidade, perícia), LGPD, leis de imposto e INSS, Receita Saúde, Simples Nacional,
leis de saúde mental (CAPS, RAPS, internação), notificação de violência, ECA.

Reescreva a dúvida em até 3 consultas curtas de busca, usando as palavras que essas normas usam. Exemplos:
- "um papel para provar no trabalho que veio à sessão" → "declaração de comparecimento documento psicológico"
- "a mãe da paciente adulta quer saber como ela está" → "sigilo profissional informações a terceiros familiares"
- "posso ganhar presente de paciente" → "vantagens além dos honorários vedações ao psicólogo"
Não responda à dúvida. Devolva só JSON: {"consultas": ["...", "..."]}"""


def consultas_de_busca(pergunta: str) -> list[str]:
    """A pergunta traduzida para o vocabulário das normas. Sem IA, ou se ela falhar, devolve [] (só a original)."""
    if not disponivel() or not (pergunta or "").strip():
        return []
    import json
    from openai import OpenAI

    try:
        resposta = OpenAI(api_key=chave(), timeout=20).chat.completions.create(
            model=getattr(settings, "OPENAI_MODELO_DE_BUSCA", MODELO_DE_BUSCA_PADRAO),
            messages=[{"role": "system", "content": INSTRUCOES_DA_BUSCA}, {"role": "user", "content": pergunta}],
            response_format={"type": "json_object"}, temperature=0)
        consultas = json.loads(resposta.choices[0].message.content or "{}").get("consultas", [])
    except Exception:   # a tradução é ajuda, nunca requisito: sem ela, busca-se pela pergunta original
        return []
    return [str(c).strip() for c in consultas if str(c).strip()][:3]
