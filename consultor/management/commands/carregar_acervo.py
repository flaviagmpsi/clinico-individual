"""Carrega no acervo as normas de `consultor/acervo/normas/*.txt` (ADR-149, ADR-151).

As normas moram no repositório, em texto, porque o texto delas é a fonte da verdade: dá para ver no diff o que
mudou entre uma versão e outra, e um banco novo sobe com o mesmo acervo. Rodar de novo é seguro — atualiza pela
citação e só recorta o que mudou.

    python manage.py carregar_acervo              # cria ou atualiza como rascunho
    python manage.py carregar_acervo --publicar   # e já publica (norma é ato oficial, texto literal)
"""

import re
from datetime import date
from pathlib import Path

from django.core.management.base import BaseCommand

from consultor import curadoria
from consultor.cortes import ler_arquivo_de_norma
from consultor.models import Documento

PASTA = Path(__file__).resolve().parents[2] / "acervo" / "normas"
# As trilhas da ADR-150 também são acervo: material do time, revisado, que o Consultor cita como qualquer fonte.
PASTA_DAS_TRILHAS = Path(__file__).resolve().parents[3] / "trilhas"
# Fichas de leitura (fatia 5): o que o time escreveu sobre uma publicação que não entra inteira no acervo — as
# Referências Técnicas do CFP (P-115: só link + ficha) e os guias do Ministério da Saúde. Mesmo formato das normas.
PASTA_DAS_FICHAS = Path(__file__).resolve().parents[2] / "acervo" / "fichas"
_REVISAR_ATE = re.compile(r"Revisar até:\*{0,2}\s*(\d{2})/(\d{2})/(\d{4})")


def ler_trilha(conteudo: str) -> dict:
    """O título (`# Trilha: …`) vira a citação; o bloco de status (`> …`) vira metadado e sai do texto."""
    linhas = conteudo.splitlines()
    titulo = linhas[0].lstrip("# ").strip()
    status = [linha for linha in linhas[1:] if linha.startswith(">")]
    corpo = [linha for linha in linhas[1:] if not linha.startswith(">") and linha.strip() != "---"]
    data = _REVISAR_ATE.search("\n".join(status))
    return {
        "titulo": titulo,
        "citacao": titulo[:120],
        "texto": "\n".join(corpo).strip(),
        "revisar_ate": date(int(data.group(3)), int(data.group(2)), int(data.group(1))) if data else None,
    }

# A área de cada norma, quando o arquivo não diz. Escolha pelo assunto de que a norma trata, não por quem a publicou.
AREA_POR_ARQUIVO = {
    "codigo-de-etica": Documento.Area.ETICA,
    "res-cfp-001-2009": Documento.Area.DOCUMENTOS,
    "res-cfp-006-2019": Documento.Area.DOCUMENTOS,
    "res-cfp-009-2024": Documento.Area.ETICA,
    "res-cfp-031-2022": Documento.Area.DOCUMENTOS,
    "lgpd-trechos": Documento.Area.LGPD,
}

# As trilhas eram todas de imposto (ADR-150); a fatia 5 trouxe a da rede e a do trabalho em equipe.
AREA_DA_TRILHA = {
    "04-rede-de-saude-mental": Documento.Area.REDE,
    "05-trabalho-em-equipe": Documento.Area.MULTIPROFISSIONAL,
}


def _data(valor: str):
    try:
        return date.fromisoformat(valor)
    except (TypeError, ValueError):
        return None


class Command(BaseCommand):
    help = "Carrega as normas de consultor/acervo/normas no acervo do Consultor."

    def add_arguments(self, parser):
        parser.add_argument("--publicar", action="store_true", help="Publica o que carregar.")
        parser.add_argument("--pasta", default=str(PASTA))

    def handle(self, *args, **opcoes):
        arquivos = sorted(Path(opcoes["pasta"]).glob("*.txt"))
        if not arquivos:
            self.stdout.write("Nenhuma norma encontrada.")
            return
        with curadoria.como_curadoria():
            for arquivo in arquivos:
                norma = ler_arquivo_de_norma(arquivo.read_text(encoding="utf-8"))
                meta = norma.metadados
                area = meta.get("area") or AREA_POR_ARQUIVO.get(arquivo.stem, Documento.Area.ETICA)
                # A observação do arquivo diz se há alteração posterior e se ela já está no texto; "compilada: não"
                # sozinho não diz nada (a maioria das resoluções nunca foi alterada).
                observacao = meta.get("observacao", "")
                documento, recado = curadoria.guardar_norma(
                    citacao=meta["citacao"], titulo=meta.get("titulo", meta["citacao"]), texto=norma.texto,
                    area=area, autoridade=meta.get("autoridade", ""), fonte_url=meta.get("fonte_url", ""),
                    publicado_na_fonte_em=_data(meta.get("publicada_em")), observacao=observacao,
                    publicar_ja=opcoes["publicar"])
                self._relatar(documento, recado)

            for arquivo in sorted(PASTA_DAS_TRILHAS.glob("*.md")):
                trilha = ler_trilha(arquivo.read_text(encoding="utf-8"))
                documento, recado = curadoria.guardar_norma(
                    citacao=trilha["citacao"], titulo=trilha["titulo"], texto=trilha["texto"],
                    area=AREA_DA_TRILHA.get(arquivo.stem, Documento.Area.IMPOSTO), autoridade="Time do Polaris",
                    tipo=Documento.Tipo.MATERIAL,
                    licenca=Documento.Licenca.PROPRIO, publicar_ja=opcoes["publicar"])
                if documento.revisar_ate != trilha["revisar_ate"]:
                    documento.revisar_ate = trilha["revisar_ate"]
                    documento.save()
                self._relatar(documento, recado)

            for arquivo in sorted(PASTA_DAS_FICHAS.glob("*.txt")):
                ficha = ler_arquivo_de_norma(arquivo.read_text(encoding="utf-8"))
                meta = ficha.metadados
                documento, recado = curadoria.guardar_norma(
                    citacao=meta["citacao"], titulo=meta.get("titulo", meta["citacao"]), texto=ficha.texto,
                    area=meta.get("area") or Documento.Area.TEORIA, autoridade=meta.get("autoridade", ""),
                    fonte_url=meta.get("fonte_url", ""), observacao=meta.get("observacao", ""),
                    tipo=Documento.Tipo.FICHA, licenca=Documento.Licenca.SO_FICHA, publicar_ja=opcoes["publicar"])
                self._relatar(documento, recado)

    def _relatar(self, documento, recado):
        self.stdout.write(f"{documento.citacao}: {documento.trechos.count()} trechos, "
                          f"{documento.get_situacao_display().lower()}. {recado}".rstrip())
