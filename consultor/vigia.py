"""O vigia do acervo (E10, fatia 4; ADR-149, item 6).

Três rondas, todas pela mesma rota que o agendador externo chama (o padrão dos lembretes, ADR-144):

1. **Fontes oficiais** — a cada ~dia, baixa a página de onde saiu cada documento e compara a impressão digital do
   conteúdo. Mudou → o documento liga **na hora** o selo "pode estar desatualizado — em revisão" e entra na fila
   "A revisar". O texto novo **não entra sozinho**: a curadoria confere e aprova (decisão de 2026-12-01).
2. **Calendário** — documento com "revisar até" vencido (a tabela do IR todo janeiro) também liga o selo e vai para
   a fila, mesmo sem mudança na página.
3. **CNES** — a importação mensal dos CAPS por município (`consultor/cnes.py`), alguns estados por chamada.

O Diário Oficial (INLABS) fica para depois: exige conta que só a Flávia pode criar (decisão de 2026-12-02).
Nada aqui avisa a psicóloga de nada: o Consultor é banco de conhecimento, não lembrete. O selo é honestidade sobre a
fonte, e só aparece no trecho que ela estiver lendo.
"""

import hashlib
import re
from datetime import timedelta
from html import unescape
from urllib.request import Request, urlopen

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from consultor import cnes
from consultor.models import Documento, ImportacaoDoCnes, Municipio

INTERVALO_DA_FONTE = timedelta(hours=20)
FONTES_POR_RONDA = 5
_TAG = re.compile(r"<[^>]+>")
_SCRIPT = re.compile(r"(?is)<(script|style)\b.*?</\1>")


def baixar(endereco: str) -> tuple[bytes, str]:
    pedido = Request(endereco, headers={"User-Agent": "Mozilla/5.0 (Polaris; vigia do acervo)"})
    with urlopen(pedido, timeout=20) as resposta:
        return resposta.read(), resposta.headers.get("Content-Type", "")


def impressao_digital(conteudo: bytes, tipo: str) -> str:
    """O SHA-256 do **texto** da página (sem tags, scripts e espaços repetidos) ou dos bytes, se não for HTML.

    Comparar o HTML cru acusaria mudança a cada visita por causa de menus, contadores e scripts.
    """
    if "html" in (tipo or "").lower():
        texto = conteudo.decode("utf-8", errors="replace")
        texto = unescape(_TAG.sub(" ", _SCRIPT.sub(" ", texto)))
        conteudo = " ".join(texto.split()).encode("utf-8")
    return hashlib.sha256(conteudo).hexdigest()


def conferir_fonte(documento: Documento, *, baixador=None) -> str:
    """Confere a fonte de um documento. Devolve "primeira", "igual", "mudou" ou "erro"."""
    agora = timezone.now()
    documento.fonte_conferida_em = agora
    try:
        conteudo, tipo = (baixador or baixar)(documento.fonte_url)
    except Exception as erro:   # site fora do ar ou que recusa robô: não é mudança, fica registrado
        documento.fonte_erro = str(erro)[:200]
        documento.save(update_fields=["fonte_conferida_em", "fonte_erro", "atualizado_em"])
        return "erro"
    impressao = impressao_digital(conteudo, tipo)
    documento.fonte_erro = ""
    resultado = "igual"
    if not documento.fonte_impressao:
        resultado = "primeira"
    elif impressao != documento.fonte_impressao:
        resultado = "mudou"
        documento.em_revisao = True
        documento.fonte_mudou_em = agora
    documento.fonte_impressao = impressao
    documento.save(update_fields=["fonte_conferida_em", "fonte_erro", "fonte_impressao", "em_revisao",
                                  "fonte_mudou_em", "atualizado_em"])
    return resultado


def ronda_das_fontes(*, baixador=None, quantos: int = FONTES_POR_RONDA) -> dict:
    """Confere as fontes mais antigas (as nunca conferidas primeiro), poucas por chamada."""
    limite = timezone.now() - INTERVALO_DA_FONTE
    pendentes = (Documento.objects.filter(situacao=Documento.Situacao.PUBLICADO, fonte_url__startswith="http")
                 .filter(Q(fonte_conferida_em__isnull=True) | Q(fonte_conferida_em__lt=limite))
                 .order_by("fonte_conferida_em", "pk")[:quantos])
    contagem: dict[str, int] = {}
    for documento in pendentes:
        resultado = conferir_fonte(documento, baixador=baixador)
        contagem[resultado] = contagem.get(resultado, 0) + 1
    return contagem


def ronda_do_calendario(hoje=None) -> int:
    """Liga o selo nos documentos com "revisar até" vencido. Devolve quantos."""
    hoje = hoje or timezone.localdate()
    vencidos = Documento.objects.filter(situacao=Documento.Situacao.PUBLICADO, revisar_ate__lt=hoje, em_revisao=False)
    quantos = 0
    for documento in vencidos:
        documento.em_revisao = True
        documento.save(update_fields=["em_revisao", "atualizado_em"])
        quantos += 1
    return quantos


def fila_a_revisar():
    """O que a curadoria precisa conferir: fonte que mudou ou calendário vencido."""
    hoje = timezone.localdate()
    return (Documento.objects.filter(situacao=Documento.Situacao.PUBLICADO)
            .filter(Q(em_revisao=True) | Q(revisar_ate__lt=hoje))
            .order_by("-fonte_mudou_em", "revisar_ate", "citacao"))


def conferido_sem_mudanca(documento: Documento) -> None:
    """A curadoria olhou a fonte e o acervo continua certo: tira o selo. (Mudou de verdade? Edite o texto e publique.)"""
    documento.em_revisao = False
    documento.fonte_mudou_em = None
    documento.save(update_fields=["em_revisao", "fonte_mudou_em", "atualizado_em"])


def rodar(*, fonte_do_cnes=None, baixador=None) -> dict:
    """Uma chamada do agendador: um pouco de cada ronda. Quem chama já abriu `como_curadoria()`.

    Cada ronda roda no seu próprio ponto de salvamento: o CNES fora do ar (ou um erro dele no banco) não pode
    estragar a transação e levar junto a conferência das fontes e o calendário.
    """
    fonte_do_cnes = fonte_do_cnes or cnes.FonteDoCnes()
    relatorio: dict = {}
    try:
        with transaction.atomic():
            if not Municipio.objects.exists():
                relatorio["municipios"] = cnes.importar_municipios(fonte_do_cnes)
            ultima = ImportacaoDoCnes.objects.order_by("-competencia").first()
            if ultima and ultima.concluida_em and ultima.atualizado_em > timezone.now() - INTERVALO_DA_FONTE:
                # Em dia e conferido há pouco: não precisa listar o FTP a cada chamada do agendador.
                relatorio["cnes"] = f"CNES {ultima.competencia} em dia."
            else:
                relatorio["cnes"] = cnes.avancar_importacao(fonte_do_cnes)
    except Exception as erro:
        relatorio["cnes"] = f"falhou: {erro}"[:300]
    with transaction.atomic():
        relatorio["fontes"] = ronda_das_fontes(baixador=baixador)
    with transaction.atomic():
        relatorio["calendario"] = ronda_do_calendario()
    return relatorio
