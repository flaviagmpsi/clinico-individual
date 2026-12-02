"""Mede a busca do Consultor contra o conjunto de perguntas de `consultor/avaliacao.json` (ADR-149, item 7).

Nesta fatia, só a **busca** existe; a resposta escrita vem depois. Então mede-se o que já dá para medir:
- **acerto** — para quem deve ser respondida, alguma das fontes esperadas aparece entre as `k` primeiras;
- **recusa** — para quem deve dar "não encontrei", fica registrado o que a busca devolveu. A busca sozinha não
  recusa (sempre acha *alguma* palavra em comum); quem decide que os trechos não sustentam a resposta é a etapa
  de geração com verificação por código. O número serve de linha de base para ela.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

from consultor import busca

ARQUIVO = Path(__file__).resolve().parent / "avaliacao.json"


def _bate(rotulo: str, esperado: str) -> bool:
    """"Art. 9º" bate com "Art. 9º", "Art. 9º, § 1º" e "Art. 9º (parte 2)" — mas não com "Art. 90"."""
    return rotulo == esperado or rotulo.startswith((esperado + ",", esperado + " "))


@dataclass
class Relatorio:
    k: int
    modo: str = ""
    acertos: list = field(default_factory=list)
    erros: list = field(default_factory=list)
    fonte_fora_do_acervo: list = field(default_factory=list)
    recusas: list = field(default_factory=list)

    @property
    def taxa_de_acerto(self) -> float:
        total = len(self.acertos) + len(self.erros)
        return len(self.acertos) / total if total else 0.0


def avaliar(*, k: int = 5, perguntas: list | None = None, documentos_no_acervo: set[str] | None = None) -> Relatorio:
    perguntas = perguntas if perguntas is not None else json.loads(ARQUIVO.read_text(encoding="utf-8"))["perguntas"]
    relatorio = Relatorio(k=k)
    for item in perguntas:
        resultado = busca.buscar(item["pergunta"], limite=k)
        relatorio.modo = resultado.modo
        achados = [(r.trecho.documento.citacao, r.trecho.rotulo) for r in resultado.resultados]
        if item["tipo"] == "nao_encontrei":
            relatorio.recusas.append((item, achados))
            continue
        fontes = item["fontes"]
        if documentos_no_acervo is not None and not any(doc in documentos_no_acervo for doc, _ in fontes):
            # A fonte que responderia ainda não foi carregada: não é erro da busca, é acervo incompleto.
            relatorio.fonte_fora_do_acervo.append(item)
            continue
        acertou = any(doc == achado_doc and _bate(rotulo, disp) for doc, disp in fontes for achado_doc, rotulo in achados)
        (relatorio.acertos if acertou else relatorio.erros).append((item, achados))
    return relatorio
