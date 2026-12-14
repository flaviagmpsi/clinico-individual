"""De que assunto é a pergunta, antes da busca (ADR-162, itens 7 e fatia 5).

A Decisions API escolhe entre os assuntos que a curadora mantém (o "quando usar" de cada um é o que ela lê), mais
duas saídas fixas: **livro** — pedido de leitura, que busca só nas fichas, de qualquer assunto — e **outro**. A busca
então procura só no assunto escolhido. Antes, o assunto só era sabido depois da busca, e uma dúvida de ética podia
trazer primeiro uma trilha de imposto. Na dúvida (confiança baixa, "outro", IA fora do ar), a busca segue no
acervo inteiro, como sempre foi: rotear só pode ajudar, nunca esconder a resposta.
"""

from dataclasses import dataclass, field

from consultor import ia
from consultor.models import Assunto, Documento

CONFIANCA_MINIMA = 0.6
LIVRO, OUTRO = "livro", "outro"
_FIXOS = {
    LIVRO: "Pedido de indicação de livro, leitura, autor ou material para estudar um tema.",
    OUTRO: "Nenhum dos outros, ou não dá para saber.",
}


@dataclass
class Rota:
    assunto: str = OUTRO
    confianca: float = 0.0
    areas: list[str] = field(default_factory=list)   # vazio: todas
    tipos: list[str] = field(default_factory=list)
    a_quem_perguntar: str = ""


def pergunta_de_assunto(nome: str = "assunto") -> dict:
    escolhas = [{"value": a.codigo, "description": f"{a.nome}: {a.quando_usar}"}
                for a in Assunto.objects.filter(arquivado=False)]
    escolhas += [{"value": valor, "description": descricao} for valor, descricao in _FIXOS.items()]
    return {"type": "choice", "name": nome,
            "instructions": "De que assunto é esta mensagem de uma psicóloga brasileira?", "choices": escolhas}


def rota_da_resposta(resposta: dict | None) -> Rota:
    escolha = (resposta or {}).get("choice")
    confianca = float((resposta or {}).get("confidence") or 0)
    if escolha == LIVRO:
        return Rota(LIVRO, confianca, tipos=[Documento.Tipo.FICHA] if confianca >= CONFIANCA_MINIMA else [])
    assunto = Assunto.objects.filter(codigo=escolha, arquivado=False).first() if escolha else None
    if assunto is None:
        return Rota(confianca=confianca)
    rota = Rota(assunto.codigo, confianca, a_quem_perguntar=assunto.a_quem_perguntar)
    if confianca >= CONFIANCA_MINIMA:
        rota.areas = [assunto.codigo]
    return rota


def rotear(texto: str) -> Rota:
    try:
        respostas = ia.decidir(texto, [pergunta_de_assunto()])
    except ia.IAIndisponivel:
        return Rota()
    return rota_da_resposta(respostas.get("assunto"))
