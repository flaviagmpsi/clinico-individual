"""'Existe CAPS na minha cidade?' — respondido por código, com o CNES, e nunca pela IA (E10, fatia 4).

Quando a pergunta fala de CAPS e cita uma cidade, o Consultor acrescenta à resposta um quadro com o que o CNES diz
estar **habilitado** naquele município, e de que mês é o dado. A IA não vê nem escreve esse quadro: ela poderia
inventar um serviço que não existe, e esse é o pior erro possível aqui (alguém em crise mandado para lugar nenhum).

A cidade sai **do texto da pergunta** (decisão de 2026-12-02), não da conta: muita psicóloga atende on-line gente
de outra cidade. Nome repetido em mais de um estado ("Bom Jesus") vira pedido para dizer o estado.
"""

import re

from consultor import cnes
from consultor.models import Municipio, ServicoDaRede

_FALA_DE_CAPS = re.compile(r"\b(caps|cersam|centros? de atencao psicossocial)\b")
_PALAVRA = re.compile(r"[a-z0-9]+(?:[-'][a-z0-9]+)*")
_MAIOR_NOME = 6   # palavras: "sao jose do vale do rio preto" ainda cabe? cabe em 7 — e é raro; 6 cobre quase todos

_ESTADOS = {
    "acre": "AC", "alagoas": "AL", "amazonas": "AM", "amapa": "AP", "bahia": "BA", "ceara": "CE",
    "distrito federal": "DF", "espirito santo": "ES", "goias": "GO", "maranhao": "MA", "minas gerais": "MG",
    "mato grosso do sul": "MS", "mato grosso": "MT", "para": "PA", "paraiba": "PB", "pernambuco": "PE", "piaui": "PI",
    "parana": "PR", "rio de janeiro": "RJ", "rio grande do norte": "RN", "rondonia": "RO", "roraima": "RR",
    "rio grande do sul": "RS", "santa catarina": "SC", "sergipe": "SE", "sao paulo": "SP", "tocantins": "TO",
}

# Qual tipo a pergunta procura, pela palavra que ela usa. Ordem importa: "caps ad iii" antes de "caps ad".
_TIPO_PEDIDO = [
    (re.compile(r"\bcaps ?ad ?(iii|3)\b"), ServicoDaRede.Tipo.CAPS_AD_III),
    (re.compile(r"\bcaps ?ad\b|alcool|droga"), ServicoDaRede.Tipo.CAPS_AD),
    (re.compile(r"\bcaps ?ij\b|infantil|infanto|crianca|adolescente"), ServicoDaRede.Tipo.CAPS_I_INFANTIL),
    (re.compile(r"\bcaps ?(iii|3)\b|24 ?h"), ServicoDaRede.Tipo.CAPS_III),
    (re.compile(r"\bcaps ?(ii|2)\b"), ServicoDaRede.Tipo.CAPS_II),
]
# "CAPS I" (tipo I) e "CAPS i" (infantojuvenil) só se distinguem pela caixa da letra — olhada no texto original.
_CAPS_INFANTIL_NA_CAIXA = re.compile(r"\bCAPS ?i\b")
_CAPS_I_NA_CAIXA = re.compile(r"\bCAPS ?(I|1)\b")

# Quem pergunta por "CAPS AD" aceita o AD III e o AD IV (também álcool e drogas, só que 24 h); por "CAPS III", o
# AD III não serve (é de álcool e drogas). Visto no teste com BH: tem AD III e AD IV, e dizia "não aparece CAPS AD".
_FAMILIA = {
    ServicoDaRede.Tipo.CAPS_AD: [ServicoDaRede.Tipo.CAPS_AD, ServicoDaRede.Tipo.CAPS_AD_III, ServicoDaRede.Tipo.CAPS_AD_IV],
    ServicoDaRede.Tipo.CAPS_AD_III: [ServicoDaRede.Tipo.CAPS_AD_III, ServicoDaRede.Tipo.CAPS_AD_IV],
}

TEXTO_SEM_O_TIPO = ("Quando a cidade não tem esse tipo de CAPS, a pessoa costuma ser atendida por outro CAPS da cidade, "
                    "pela atenção básica (UBS) ou pelo CAPS de referência da região de saúde. Confirme com a "
                    "Secretaria Municipal de Saúde.")
TEXTO_DO_ENDERECO = ("Endereço e telefone mudam: procure o serviço atual no site da Secretaria Municipal de Saúde. "
                     "\"Habilitado\" quer dizer reconhecido pelo Ministério da Saúde; um CAPS regional pode atender a "
                     "cidade mesmo estando cadastrado em outra.")


def _ufs_citadas(pergunta_original: str, sem_acento: str) -> set[str]:
    ufs = {sigla for sigla in re.findall(r"\b([A-Z]{2})\b", pergunta_original) if sigla in _ESTADOS.values()}
    for nome, sigla in _ESTADOS.items():
        if re.search(rf"\b{nome}\b", sem_acento):
            ufs.add(sigla)
    return ufs


def cidades_citadas(pergunta: str) -> list[Municipio]:
    """Os municípios cujo nome aparece na pergunta (o mais longo vence: "São José dos Campos", não "Campos")."""
    texto = cnes.sem_acento(pergunta)
    palavras = _PALAVRA.findall(texto)
    candidatos = {" ".join(palavras[i:i + n]) for n in range(1, _MAIOR_NOME + 1) for i in range(len(palavras) - n + 1)}
    achados = list(Municipio.objects.filter(nome_busca__in=[c for c in candidatos if len(c) >= 4]))
    if not achados:
        return []
    nomes = {m.nome_busca for m in achados}
    # Some o nome que é pedaço de outro nome achado ("campos" dentro de "sao jose dos campos").
    longos = {n for n in nomes if not any(n != outro and re.search(rf"\b{re.escape(n)}\b", outro) for outro in nomes)}
    achados = [m for m in achados if m.nome_busca in longos]
    # O nome de um estado não é cidade quando ele está ali para dizer o estado ("Goiânia, Goiás").
    if len({m.nome_busca for m in achados}) > 1:
        achados = [m for m in achados if m.nome_busca not in _ESTADOS] or achados
    ufs = _ufs_citadas(pergunta, texto)
    if ufs:
        no_estado = [m for m in achados if m.uf in ufs]
        achados = no_estado or achados
    return achados


def tipo_pedido(pergunta: str) -> str | None:
    if _CAPS_INFANTIL_NA_CAIXA.search(pergunta):
        return ServicoDaRede.Tipo.CAPS_I_INFANTIL
    texto = cnes.sem_acento(pergunta)
    for padrao, tipo in _TIPO_PEDIDO:
        if padrao.search(texto):
            return tipo
    if _CAPS_I_NA_CAIXA.search(pergunta):
        return ServicoDaRede.Tipo.CAPS_I
    return None


def montar(pergunta: str) -> dict:
    """O quadro do CNES para guardar na pergunta (JSON), ou {} quando a pergunta não pede isso."""
    if not _FALA_DE_CAPS.search(cnes.sem_acento(pergunta)):
        return {}
    cidades = cidades_citadas(pergunta)
    if not cidades:
        return {}
    if len(cidades) > 1:
        return {"situacao": "ambigua",
                "cidades": [f"{m.nome} ({m.uf})" for m in sorted(cidades, key=lambda m: (m.uf, m.nome))][:8]}
    cidade = cidades[0]
    competencia = cnes.competencia_vigente()
    if competencia is None:
        return {"situacao": "sem_dados", "cidade": f"{cidade.nome} ({cidade.uf})"}
    contagem = cnes.caps_no_municipio(cidade, competencia)
    rotulos = dict(ServicoDaRede.Tipo.choices)
    tem = [{"tipo": rotulos[t], "quantos": contagem[t]} for t, _ in ServicoDaRede.Tipo.choices if contagem.get(t)]
    pedido = tipo_pedido(pergunta)
    return {
        "situacao": "ok",
        "cidade": f"{cidade.nome} ({cidade.uf})",
        "competencia": cnes.rotulo_da_competencia(competencia),
        "tem": tem,
        "pedido": rotulos[pedido] if pedido else "",
        "falta_o_pedido": bool(pedido and not any(contagem.get(t) for t in _FAMILIA.get(pedido, [pedido]))),
        "sem_o_tipo": TEXTO_SEM_O_TIPO,
        "endereco": TEXTO_DO_ENDERECO,
    }
