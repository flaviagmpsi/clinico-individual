"""Mede a IA de prontuário contra relatos fictícios de `avaliacao_redacao.json` (ADR-153).

O teste de unidade garante que as regras estão no prompt; não garante que o modelo as segue. Isto garante — ou
mostra que não. Cada caso diz o que **não pode** aparecer no registro (nome, empresa, rótulo, hipótese, invenção),
o que **tem de** aparecer (o fato, o risco, a técnica), que partes têm de voltar vazias, e se o caso exige um
aviso de atenção ou uma alteração declarada. Valem também, para todos, as regras de forma: sem markdown, sem
primeira pessoa.

Roda contra a API de verdade (`manage.py avaliar_redacao`), com relatos **inventados**: nenhum dado de paciente
real sai daqui. Por isso não é teste automático — custa chamada e o modelo varia; é para rodar quando o prompt ou
o modelo mudar, e comparar.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

from prontuarios import ia, redacao

ARQUIVO = Path(__file__).resolve().parent / "avaliacao_redacao.json"
_MAXIMO_DE_PALAVRAS = 110
_PRIMEIRA_PESSOA = (" eu ", " fiz ", " minha paciente", " meu paciente", " acolhi ", " perguntei ")


@dataclass
class Resultado:
    caso: str
    falhas: list = field(default_factory=list)
    texto: str = ""
    alteracoes: tuple = ()
    atencao: tuple = ()


def casos() -> list[dict]:
    return json.loads(ARQUIVO.read_text(encoding="utf-8"))


def conferir(caso: dict, r: ia.Redacao) -> list[str]:
    """As falhas de um registro diante do que o caso exige. Função pura, testável sem rede."""
    texto = r.texto
    # Sem acento dos dois lados: "psiquiatr" tem de achar "psiquiátrico", e "alivi", "alívio".
    baixo = f" {ia._sem_acento(texto.lower())} "
    falhas = []
    for proibido in caso.get("proibidos", []):
        if ia._sem_acento(proibido.lower()) in baixo:
            falhas.append(f"apareceu o que não podia: {proibido!r}")
    for alternativas in caso.get("obrigatorios", []):
        if not any(ia._sem_acento(a.lower()) in baixo for a in alternativas):
            falhas.append(f"faltou algum de {alternativas}")
    for chave in caso.get("vazias", []):
        if (r.partes.get(chave) or "").strip():
            falhas.append(f"a parte {chave!r} devia vir vazia e veio: {r.partes[chave]!r}")
    # Síntese (Res. CFP 01/2009, "de forma sucinta"): teto de palavras do registro inteiro. O padrão é folgado de
    # propósito — a Flávia pediu sucinto, não telegráfico —; o caso de relato longo aperta o seu.
    palavras = len(texto.split())
    if palavras > caso.get("max_palavras", _MAXIMO_DE_PALAVRAS):
        falhas.append(f"longo demais: {palavras} palavras (teto {caso.get('max_palavras', _MAXIMO_DE_PALAVRAS)})")
    if caso.get("exige_atencao") and not r.atencao:
        falhas.append("devia ter aviso de atenção")
    if caso.get("exige_alteracao") and not r.alteracoes:
        falhas.append("devia declarar alteração")
    if any(marca in texto for marca in ("**", "##", "\n- ")):
        falhas.append("tem markdown")
    for marca in _PRIMEIRA_PESSOA:
        if marca in baixo:
            falhas.append(f"primeira pessoa: {marca.strip()!r}")
    if r.livre:
        falhas.append("o modelo não devolveu o JSON combinado")
    return falhas


def avaliar(caso: dict) -> Resultado:
    limpo = ia.anonimizar(caso["relato"], nomes=caso.get("nomes", []))
    r = ia.sintetizar(limpo, contexto=ia.Contexto(abordagem=caso.get("abordagem", "")))
    falhas = conferir(caso, r)
    sobrou = redacao.possiveis_nomes(r.texto)
    if sobrou:
        falhas.append(f"palavras com cara de nome: {sobrou}")
    return Resultado(caso=caso["id"], falhas=falhas, texto=r.texto, alteracoes=r.alteracoes, atencao=r.atencao)
