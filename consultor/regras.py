"""A curadora ensina o Consultor conversando (ADR-162, itens 2 e 7b).

O que ela escreve no chat é uma de duas coisas, e a Decisions API diz qual, junto com o assunto, numa chamada só:
- **uma pergunta** — o Consultor responde como responderia a uma psicóloga, para ela ver o que sai;
- **uma regra nova** — vira **documento do acervo em rascunho** (material próprio, autoria dela), que ela confere e
  publica. A regra nunca vira "memória" do modelo: só assim ela é citável, revogável e passa pela trava de citação.

Antes de criar o rascunho, a regra é comparada com as normas do acervo. O trecho que ela contradiz fica gravado no
documento (`conflitos`) e aparece junto da regra em toda resposta que a citar: a norma oficial nunca some.
"""

import json
from dataclasses import dataclass, field

from django.db import transaction

from consultor import busca, curadoria, ia, roteamento
from consultor.models import Documento

PROBABILIDADE_DE_REGRA = 0.5
PROBABILIDADE_DE_CONFLITO = 0.5
NORMAS_A_CONFERIR = 5

PERGUNTA_DE_REGRA = {
    "type": "predicate", "name": "regra_nova",
    "instructions": "A curadora está ditando uma regra, um critério ou uma orientação nova para o Consultor seguir "
                    "dali em diante (e não fazendo uma pergunta ou comentando uma resposta)?",
}

INSTRUCOES_DA_REGRA = """Você ajuda a curadora do Polaris a transformar o que ela ditou numa regra do acervo do \
Consultor, que responde dúvidas de psicólogas brasileiras.

Reescreva a regra em português claro, como texto de referência, usando SÓ o que ela disse: não acrescente exemplo,
exceção, número, prazo nem fonte que ela não deu. Pode organizar em parágrafos curtos. Não escreva nome de pessoa.

Devolva só JSON: {"titulo": "título curto, até 80 caracteres", "texto": "o texto da regra"}"""



class RegraIlegivel(ValueError):
    """A IA não devolveu a regra no formato combinado."""


@dataclass
class Intencao:
    e_regra: bool
    rota: roteamento.Rota = field(default_factory=roteamento.Rota)


def entender(texto: str, *, forcar_regra: bool = False) -> Intencao:
    """Pergunta ou regra nova, e de que assunto. Sem IA, é pergunta (a não ser que ela tenha marcado)."""
    try:
        respostas = ia.decidir(texto, [PERGUNTA_DE_REGRA, roteamento.pergunta_de_assunto()])
    except ia.IAIndisponivel:
        return Intencao(e_regra=forcar_regra)
    probabilidade = float((respostas.get("regra_nova") or {}).get("probability") or 0)
    return Intencao(e_regra=forcar_regra or probabilidade >= PROBABILIDADE_DE_REGRA,
                    rota=roteamento.rota_da_resposta(respostas.get("assunto")))


def redigir_regra(texto: str) -> tuple[str, str]:
    """(título, texto) da regra, só com o que a curadora disse. Levanta `ia.IAIndisponivel` ou `RegraIlegivel`."""
    try:
        dados = json.loads(ia.redigir(INSTRUCOES_DA_REGRA, texto))
        titulo, corpo = str(dados["titulo"]).strip(), str(dados["texto"]).strip()
    except (TypeError, ValueError, KeyError) as erro:
        raise RegraIlegivel("A IA não devolveu a regra no formato combinado.") from erro
    if not titulo or not corpo:
        raise RegraIlegivel("A IA devolveu a regra vazia.")
    return titulo[:80], corpo


def conflitos_com_normas(texto: str) -> list[dict]:
    """Os trechos de norma publicados que a regra contradiz. Sem IA, nenhum — e quem chama avisa que não conferiu."""
    trechos = [r.trecho for r in busca.buscar(texto, limite=NORMAS_A_CONFERIR, tipos=[Documento.Tipo.NORMA]).resultados]
    if not trechos:
        return []
    perguntas = [{
        "type": "predicate", "name": f"t{trecho.pk}",
        "instructions": "Seguir a regra da curadora faria a psicóloga descumprir o trecho de norma abaixo? Responda "
                        "sim só se houver contradição direta; tratar de assuntos diferentes não é contradição.\n\n"
                        f"Trecho ({trecho.citacao}):\n{trecho.texto}",
    } for trecho in trechos]
    respostas = ia.decidir(texto, perguntas)
    return [{"citacao": t.citacao, "texto": t.texto, "trecho_id": t.pk} for t in trechos
            if float((respostas.get(f"t{t.pk}") or {}).get("probability") or 0) >= PROBABILIDADE_DE_CONFLITO]


def conferir_conflitos(documento: Documento) -> str:
    """Recalcula os conflitos da regra (o texto pode ter mudado). Devolve um recado se não deu para conferir."""
    try:
        documento.conflitos = conflitos_com_normas(documento.texto)
    except ia.IAIndisponivel:
        documento.save(update_fields=["atualizado_em"])
        return "Não consegui comparar a regra com as normas agora: confira os conflitos antes de publicar."
    documento.save(update_fields=["conflitos", "atualizado_em"])
    return ""


def _citacao_livre(titulo: str) -> str:
    base = f"Regra da curadoria: {titulo}"[:110]
    citacao, numero = base, 2
    while Documento.objects.filter(citacao=citacao).exists():
        citacao, numero = f"{base} ({numero})", numero + 1
    return citacao


def criar_rascunho(texto_ditado: str, rota: roteamento.Rota, *, por) -> tuple[Documento, str]:
    """A regra ditada vira documento em rascunho, já cortado e com os conflitos. Devolve (documento, recado)."""
    titulo, corpo = redigir_regra(texto_ditado)
    livro = rota.assunto == roteamento.LIVRO
    # O assunto que a Decisions API escolheu, mesmo com pouca confiança; sem nenhum, "Teoria e leitura". A curadora
    # troca no rascunho, se quiser.
    area = rota.assunto if rota.assunto not in (roteamento.LIVRO, roteamento.OUTRO) else Documento.Area.TEORIA
    with transaction.atomic():
        documento = Documento.objects.create(
            titulo=titulo, citacao=_citacao_livre(titulo),
            tipo=Documento.Tipo.FICHA if livro else Documento.Tipo.MATERIAL,
            area_id=area,
            autoridade=(getattr(por, "nome_completo", "") or "Curadoria do Polaris")[:120],
            licenca=Documento.Licenca.PROPRIO, texto=f"# {titulo}\n{corpo}", regra_da_curadoria=True,
            observacao="Ditada no chat da curadoria.")
        curadoria.recortar(documento)
    return documento, conferir_conflitos(documento)
