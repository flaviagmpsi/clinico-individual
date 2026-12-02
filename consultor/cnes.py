"""Que CAPS existem em cada município, segundo o CNES (E10, fatia 4; consultor.md §2).

**De onde vem.** Dos arquivos mensais de **habilitações** (`HB<UF><AAMM>.dbc`) que o DATASUS publica por FTP. Eles
dizem, para cada estabelecimento, o município (código IBGE de 6 dígitos), a habilitação e até quando ela vale. A
modalidade do CAPS só aparece aqui: pelo nome não dá — em Belo Horizonte os CAPS se chamam "CERSAM" (visto na
API em 2026-12-02). A API de dados abertos do Ministério não traz a habilitação.

**O que se guarda.** Só município, tipo e o código CNES (para não contar duas vezes). Nada de nome, endereço ou
telefone: mudam, e o Consultor manda procurar o endereço atual na Secretaria de Saúde.

**Aos poucos.** A rota do vigia tem pouco tempo por chamada (o servidor corta em 120 s), então cada chamada importa
alguns estados. A competência nova só passa a valer quando os 27 estados estiverem dentro; até lá, vale a anterior.

O FTP e o formato `.dbc` ficam atrás de `FonteDoCnes`, para os testes não dependerem de rede.
"""

import struct
import tempfile
import unicodedata
from collections import Counter
from ftplib import FTP
from pathlib import Path

from django.db import transaction
from django.utils import timezone

from consultor.models import ImportacaoDoCnes, Municipio, ServicoDaRede

UFS = ["AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA", "PB", "PE", "PI", "PR",
       "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO"]

# Códigos de habilitação do CNES (tabela HABILITA.DBF do DATASUS, conferida em 2026-12-01). 0615 não é CAPS.
HABILITACAO_PARA_TIPO = {
    "0616": ServicoDaRede.Tipo.CAPS_I,
    "0617": ServicoDaRede.Tipo.CAPS_II,
    "0618": ServicoDaRede.Tipo.CAPS_III,
    "0619": ServicoDaRede.Tipo.CAPS_AD,
    "0620": ServicoDaRede.Tipo.CAPS_I_INFANTIL,
    "0635": ServicoDaRede.Tipo.CAPS_AD_III,
    "0637": ServicoDaRede.Tipo.CAPS_AD_IV,
}

ENDERECO_DO_FTP = "ftp.datasus.gov.br"
PASTA_DAS_HABILITACOES = "/dissemin/publicos/CNES/200508_/Dados/HB"
ENDERECO_DO_IBGE = "https://servicodados.ibge.gov.br/api/v1/localidades/municipios?view=nivelado"


def sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto or "") if not unicodedata.combining(c)).lower()


# --- o arquivo ------------------------------------------------------------------------------------------------------
def ler_dbf(dados: bytes) -> list[dict]:
    """Lê um DBF (o formato de dentro do `.dbc`). Só texto: é tudo o que os arquivos de habilitação têm."""
    quantos, tamanho_do_cabecalho, tamanho_do_registro = struct.unpack("<IHH", dados[4:12])
    campos, posicao = [], 32
    while dados[posicao] != 0x0D:
        nome = dados[posicao:posicao + 11].split(b"\0")[0].decode("latin-1")
        campos.append((nome, dados[posicao + 16]))
        posicao += 32
    registros = []
    for i in range(quantos):
        inicio = tamanho_do_cabecalho + i * tamanho_do_registro
        registro = dados[inicio:inicio + tamanho_do_registro]
        if registro[:1] == b"*":          # apagado
            continue
        valores, deslocamento = {}, 1
        for nome, tamanho in campos:
            valores[nome] = registro[deslocamento:deslocamento + tamanho].decode("latin-1").strip()
            deslocamento += tamanho
        registros.append(valores)
    return registros


def caps_habilitados(registros: list[dict], competencia: str) -> list[tuple[int, str, str]]:
    """(município, CNES, tipo) de cada CAPS com habilitação em vigor na competência."""
    achados = set()
    for registro in registros:
        tipo = HABILITACAO_PARA_TIPO.get(registro.get("SGRUPHAB", ""))
        fim = registro.get("CMPT_FIM", "")
        if tipo is None or (fim and fim != "999999" and fim < competencia):
            continue
        try:
            municipio = int(registro.get("CODUFMUN", ""))
        except ValueError:
            continue
        achados.add((municipio, registro.get("CNES", ""), tipo))
    return sorted(achados)


# --- as fontes de fora ----------------------------------------------------------------------------------------------
class FonteDoCnes:
    """O FTP do DATASUS. Os testes trocam por uma fonte falsa."""

    def ultima_competencia(self) -> str:
        with FTP(ENDERECO_DO_FTP, timeout=60) as ftp:
            ftp.login()
            ftp.cwd(PASTA_DAS_HABILITACOES)
            # Toma por base São Paulo, que sai sempre; "HBSP2610.dbc" → "202610".
            arquivos = [nome for nome in ftp.nlst() if nome.upper().startswith("HBSP") and nome.lower().endswith(".dbc")]
        if not arquivos:
            raise RuntimeError("O FTP do DATASUS não listou arquivos de habilitação.")
        return "20" + max(nome[4:8] for nome in arquivos)

    def habilitacoes(self, uf: str, competencia: str) -> bytes:
        """O DBF de habilitações de um estado, já descompactado."""
        import pyreaddbc   # só aqui: quem não importa o CNES não precisa da biblioteca

        nome = f"HB{uf}{competencia[2:]}.dbc"
        with tempfile.TemporaryDirectory() as pasta:
            dbc, dbf = Path(pasta) / nome, Path(pasta) / "saida.dbf"
            with FTP(ENDERECO_DO_FTP, timeout=60) as ftp, open(dbc, "wb") as arquivo:
                ftp.login()
                ftp.cwd(PASTA_DAS_HABILITACOES)
                ftp.retrbinary(f"RETR {nome}", arquivo.write)
            pyreaddbc.dbc2dbf(str(dbc), str(dbf))
            return dbf.read_bytes()

    def municipios(self) -> list[dict]:
        import json
        from urllib.request import Request, urlopen

        pedido = Request(ENDERECO_DO_IBGE, headers={"User-Agent": "Polaris"})
        with urlopen(pedido, timeout=60) as resposta:
            return json.loads(resposta.read().decode("utf-8"))


# --- importar -------------------------------------------------------------------------------------------------------
def importar_municipios(fonte: FonteDoCnes) -> int:
    """A lista do IBGE. Roda quando a tabela está vazia (municípios novos são raros)."""
    linhas = [
        Municipio(codigo=int(str(m["municipio-id"])[:6]), nome=m["municipio-nome"], uf=m["UF-sigla"],
                  nome_busca=sem_acento(m["municipio-nome"]))
        for m in fonte.municipios()
    ]
    with transaction.atomic():
        Municipio.objects.all().delete()
        Municipio.objects.bulk_create(linhas)
    return len(linhas)


def avancar_importacao(fonte: FonteDoCnes, *, estados_por_vez: int = 4) -> str:
    """Importa mais alguns estados da competência mais recente. Devolve o que fez, em uma frase."""
    competencia = fonte.ultima_competencia()
    importacao, _ = ImportacaoDoCnes.objects.get_or_create(competencia=competencia)
    if importacao.concluida_em:
        importacao.save(update_fields=["atualizado_em"])   # marca a hora da última conferência no FTP
        return f"CNES {competencia} já importado."
    faltam = [uf for uf in UFS if uf not in importacao.ufs_feitas]
    for uf in faltam[:estados_por_vez]:
        try:
            achados = caps_habilitados(ler_dbf(fonte.habilitacoes(uf, competencia)), competencia)
        except Exception as erro:   # FTP fora do ar, arquivo ainda não publicado: tenta de novo na próxima chamada
            importacao.erro = f"{uf}: {erro}"[:300]
            importacao.save(update_fields=["erro", "atualizado_em"])
            return f"CNES {competencia}: parou em {uf} ({erro})."
        with transaction.atomic():
            ServicoDaRede.objects.filter(competencia=competencia, municipio__uf=uf).delete()
            ServicoDaRede.objects.bulk_create(
                [ServicoDaRede(competencia=competencia, municipio_id=m, cnes=c, tipo=t) for m, c, t in achados],
                ignore_conflicts=True)
            importacao.ufs_feitas = [*importacao.ufs_feitas, uf]
            importacao.erro = ""
            importacao.save(update_fields=["ufs_feitas", "erro", "atualizado_em"])
    if len(importacao.ufs_feitas) == len(UFS):
        with transaction.atomic():
            importacao.concluida_em = timezone.now()
            importacao.save(update_fields=["concluida_em", "atualizado_em"])
            # A competência anterior sai só agora, quando a nova está inteira.
            ServicoDaRede.objects.exclude(competencia=competencia).delete()
        return f"CNES {competencia} concluído."
    return f"CNES {competencia}: {len(importacao.ufs_feitas)} de {len(UFS)} estados."


# --- consultar ------------------------------------------------------------------------------------------------------
def competencia_vigente() -> str | None:
    """A competência mais recente importada inteira — a que o Consultor cita."""
    ultima = ImportacaoDoCnes.objects.filter(concluida_em__isnull=False).order_by("-competencia").first()
    return ultima.competencia if ultima else None


def caps_no_municipio(municipio: Municipio, competencia: str) -> Counter:
    """Quantos CAPS de cada tipo o município tem habilitados na competência."""
    return Counter(ServicoDaRede.objects.filter(competencia=competencia, municipio=municipio)
                   .values_list("tipo", flat=True))


def rotulo_da_competencia(competencia: str) -> str:
    return f"{competencia[4:6]}/{competencia[:4]}"
