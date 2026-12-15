"""O que a curadoria faz com o acervo: cortar, publicar, revogar (ADR-149, item 3; ADR-151).

Regra de negócio fica aqui, não na view: o comando que carrega as normas e a tela da curadoria passam pelo mesmo
caminho, então um documento publicado por qualquer um dos dois sai igual.

**Quem escreve no acervo é só a curadoria**, e quem garante isso é o banco: o RLS destas tabelas deixa todo mundo
ler e só a sessão marcada como administradora (ADR-115) gravar. Fora de uma requisição — num comando — a marca é
posta por `como_curadoria()`.
"""

from contextlib import contextmanager

from django.db import connection, transaction
from django.utils import timezone

from consultor import busca, ia
from consultor.cortes import cortar
from consultor.models import Documento, Trecho
from core.rls import VARIAVEL_ADMINISTRADORA


def pode_curar(usuario) -> bool:
    """A superusuária (ADR-115) e a curadora do Consultor (ADR-164) entram na curadoria. Esta é a trava da porta;
    a de verdade é a policy de escrita do acervo (`migrations/0017_curadora.py`)."""
    return bool(getattr(usuario, "is_superuser", False) or getattr(usuario, "curadora_do_consultor", False))


class NaoPublicavel(ValueError):
    """O documento não pode ir ao ar como está. A mensagem diz o que falta, em português."""


@contextmanager
def como_curadoria():
    """Abre uma transação em que esta sessão grava no acervo — para comandos, que não passam pelo middleware."""
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config(%s, 'sim', true)", [VARIAVEL_ADMINISTRADORA])
        yield


def recortar(documento: Documento) -> int:
    """Refaz os trechos a partir do texto. Documento publicado volta a rascunho: o que mudou precisa ser revisto."""
    cortes = cortar(documento.texto, e_norma=documento.tipo == Documento.Tipo.NORMA)
    with transaction.atomic():
        documento.trechos.all().delete()
        for ordem, corte in enumerate(cortes, 1):
            Trecho.objects.create(
                documento=documento, ordem=ordem, rotulo=corte.rotulo[:120], caminho=corte.caminho[:300],
                pagina=corte.pagina, texto=corte.texto)
        if documento.publicado:
            documento.situacao = Documento.Situacao.RASCUNHO
            documento.publicado_em = None
            documento.save()
    return len(cortes)


def vetorizar(documento: Documento) -> str:
    """Grava o vetor de cada trecho. Devolve um recado curto; nunca impede a publicação (ADR-012)."""
    if not busca.vetor_disponivel():
        return "Sem vetores neste banco: a busca deste documento será só por palavra."
    trechos = list(documento.trechos.order_by("ordem"))
    if not trechos:
        return ""
    # O caminho entra no texto do vetor porque o título do capítulo diz do que o artigo trata ("Do sigilo").
    textos = [" — ".join(filter(None, [documento.citacao, t.rotulo, t.caminho])) + "\n" + t.texto for t in trechos]
    try:
        vetores = ia.vetorizar(textos)
    except ia.IAIndisponivel:
        return "A IA não respondeu: o documento foi publicado e, por enquanto, a busca nele é só por palavra."
    with connection.cursor() as cursor:
        for trecho, vetor in zip(trechos, vetores):
            literal = "[" + ",".join(f"{x:.7f}" for x in vetor) + "]"
            cursor.execute("UPDATE consultor_trecho SET vetor = %s::vector WHERE id = %s", [literal, trecho.id])
    return ""


def publicar(documento: Documento, *, por=None) -> str:
    if not documento.trechos.exists():
        raise NaoPublicavel("O documento não tem trechos. Confira o texto e corte de novo.")
    if documento.licenca == Documento.Licenca.SO_FICHA and documento.tipo != Documento.Tipo.FICHA:
        raise NaoPublicavel("Obra com direito autoral entra só como ficha de leitura, não com o texto.")
    documento.situacao = Documento.Situacao.PUBLICADO
    documento.publicado_em = timezone.now()
    documento.publicado_por = por
    documento.em_revisao = False
    documento.save()
    return vetorizar(documento)


def despublicar(documento: Documento) -> None:
    documento.situacao = Documento.Situacao.RASCUNHO
    documento.publicado_em = None
    documento.save()


def revogar(documento: Documento, *, em, por: Documento | None = None) -> None:
    """A versão antiga não some: ganha data de fim e fica fora das respostas sobre a regra atual."""
    documento.revogado_em = em
    documento.revogado_por = por
    documento.save()


def guardar_norma(*, citacao: str, titulo: str, texto: str, area: str, autoridade: str, fonte_url: str = "",
                  publicado_na_fonte_em=None, observacao: str = "", licenca: str = Documento.Licenca.ATO_OFICIAL,
                  tipo: str = Documento.Tipo.NORMA, publicar_ja: bool = False, por=None) -> tuple[Documento, str]:
    """Cria ou atualiza pela citação; recorta; publica se pedido. Usado pelo comando que carrega o acervo."""
    documento = Documento.objects.filter(citacao=citacao).first() or Documento(citacao=citacao)
    texto_mudou = documento.texto != texto
    documento.titulo, documento.texto, documento.area_id = titulo[:300], texto, area
    documento.autoridade, documento.fonte_url, documento.observacao = autoridade, fonte_url, observacao[:300]
    documento.publicado_na_fonte_em, documento.licenca, documento.tipo = publicado_na_fonte_em, licenca, tipo
    documento.save()
    if texto_mudou or not documento.trechos.exists():
        recortar(documento)   # volta a rascunho se estava publicado
    if not publicar_ja:
        return documento, ""
    if documento.publicado:
        # Roda a cada deploy: o que não mudou não se republica nem se vetoriza de novo (custo e tempo de build).
        return documento, vetorizar(documento) if _falta_vetor(documento) else ""
    return documento, publicar(documento, por=por)


def _falta_vetor(documento: Documento) -> bool:
    if not busca.vetor_disponivel() or not ia.disponivel():
        return False
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM consultor_trecho WHERE documento_id = %s AND vetor IS NULL LIMIT 1",
                       [documento.pk])
        return cursor.fetchone() is not None
