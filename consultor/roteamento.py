"""De que assunto é a pergunta, antes da busca (ADR-162, item 7).

A Decisions API escolhe entre tributário, CRP e indicação de livro; a busca então procura só nos documentos daquele
assunto. Antes, o assunto só era sabido depois da busca, e uma dúvida de ética podia trazer primeiro uma trilha de
imposto. Na dúvida (confiança baixa, assunto "outro", IA fora do ar), a busca segue no acervo inteiro, como sempre
foi: rotear só pode ajudar, nunca esconder a resposta.
"""

from dataclasses import dataclass, field

from consultor import ia
from consultor.models import Documento

CONFIANCA_MINIMA = 0.6

ASSUNTOS = {
    "tributario": "Imposto, INSS, carnê-leão, livro-caixa, CNPJ, recibo, nota fiscal, burocracia de quem atende.",
    "crp": "Ética profissional, CRP e CFP: sigilo, documentos e prontuário, contrato, atendimento on-line, "
           "publicidade, dados pessoais.",
    "livro": "Pedido de indicação de livro, leitura, autor ou material para estudar um tema.",
    "outro": "Qualquer outro assunto: rede de saúde, CAPS, trabalho em equipe, teoria, ou não dá para saber.",
}
_AREAS = {
    "tributario": [Documento.Area.IMPOSTO],
    "crp": [Documento.Area.ETICA, Documento.Area.DOCUMENTOS, Documento.Area.CONTRATO, Documento.Area.LGPD],
}
_TIPOS = {"livro": [Documento.Tipo.FICHA]}


@dataclass
class Rota:
    assunto: str = "outro"
    confianca: float = 0.0
    areas: list[str] = field(default_factory=list)   # vazio: todas
    tipos: list[str] = field(default_factory=list)


def pergunta_de_assunto(nome: str = "assunto") -> dict:
    return {"type": "choice", "name": nome,
            "instructions": "De que assunto é esta dúvida de uma psicóloga brasileira?",
            "choices": [{"value": valor, "description": descricao} for valor, descricao in ASSUNTOS.items()]}


def rota_da_resposta(resposta: dict | None) -> Rota:
    if not resposta or resposta.get("choice") not in ASSUNTOS:
        return Rota()
    assunto, confianca = resposta["choice"], float(resposta.get("confidence") or 0)
    if confianca < CONFIANCA_MINIMA:
        return Rota(assunto=assunto, confianca=confianca)
    return Rota(assunto=assunto, confianca=confianca, areas=list(_AREAS.get(assunto, [])),
                tipos=list(_TIPOS.get(assunto, [])))


def rotear(texto: str) -> Rota:
    try:
        respostas = ia.decidir(texto, [pergunta_de_assunto()])
    except ia.IAIndisponivel:
        return Rota()
    return rota_da_resposta(respostas.get("assunto"))
