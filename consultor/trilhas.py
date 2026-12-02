"""As trilhas de aprendizado como lições (E10, fatia 3; ADR-150).

Uma trilha é um `Documento` do tipo material. Os **trechos** dele (`cortes.py`) servem à busca: dividem a lição longa
em "(parte 1)", "(parte 2)" e tiram as linhas em branco. Para **ler**, isso não serve — os parágrafos grudavam (visto
na tela). Então a lição é montada do **texto original** do documento, cortado nos títulos `## `, com os parágrafos
como foram escritos.

O Consultor é banco de conhecimento, não lembrete (Flávia, 2026-12-02): guardar "onde você parou" serve só para a
própria psicóloga continuar a leitura quando ela quiser. Nada aqui avisa, cobra ou aparece fora da trilha.
"""

from dataclasses import dataclass

from consultor.models import Documento, LeituraDeTrilha


@dataclass
class Licao:
    numero: int
    titulo: str
    texto: str = ""


def publicadas():
    # Na ordem em que foram carregadas, que é a dos arquivos (`trilhas/01-…`, `02-…`): começar como autônoma vem
    # antes de abrir CNPJ. A ordem alfabética punha "Abrindo meu CNPJ" primeiro.
    return Documento.objects.filter(
        tipo=Documento.Tipo.MATERIAL, situacao=Documento.Situacao.PUBLICADO).order_by("pk")


def licoes(trilha: Documento) -> list[Licao]:
    """As lições da trilha, na ordem: cada título `## ` abre uma; `###` e o resto ficam dentro dela."""
    resultado: list[Licao] = []
    corpo: list[str] = []

    def fechar():
        if resultado:
            resultado[-1].texto = "\n".join(corpo).strip()
        corpo.clear()

    for linha in trilha.texto.replace("\r\n", "\n").split("\n"):
        if linha.startswith("## "):
            fechar()
            resultado.append(Licao(numero=len(resultado) + 1, titulo=linha[3:].strip()))
        elif resultado:
            corpo.append(linha)
    fechar()
    return resultado


def leitura(trilha: Documento) -> LeituraDeTrilha | None:
    """O que a conta do contexto já leu nesta trilha (o `TenantManager` já filtra pela conta)."""
    return LeituraDeTrilha.objects.filter(documento=trilha).first()


def lidas(trilha: Documento) -> set[str]:
    """Os títulos das lições lidas. Guardar o título, e não o número, sobrevive a uma lição nova no meio."""
    registro = leitura(trilha)
    return set(registro.lidas) if registro else set()


def marcar_lida(trilha: Documento, licao: Licao) -> None:
    registro = leitura(trilha) or LeituraDeTrilha(documento=trilha, lidas=[])
    if licao.titulo not in registro.lidas:
        registro.lidas = [*registro.lidas, licao.titulo]
        registro.save()


def recomecar(trilha: Documento) -> None:
    LeituraDeTrilha.objects.filter(documento=trilha).delete()


def proxima_para_ler(todas: list[Licao], ja_lidas: set[str]) -> Licao | None:
    """A primeira lição ainda não lida — por onde "Continuar" leva. None quando a trilha está toda lida."""
    return next((licao for licao in todas if licao.titulo not in ja_lidas), None)
