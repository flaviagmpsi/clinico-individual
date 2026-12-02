"""Regras do caderno de estudo de caso (E11, ADR-148).

Três regras atravessam tudo aqui:

1. **Um paciente, um caderno.** Toda consulta parte do paciente. A única porta para fora é a ligação entre
   participantes do **mesmo caso** de casal ou família — e só para ligar, nunca para buscar ou contar.
2. **Ligação e etiqueta são índice derivado do texto**, refeito a cada salvamento. A fonte da verdade é o texto
   da nota, que é auditado.
3. **Nada se apaga.** A nota se arquiva e volta; a guarda do registro documental termina com o descarte da conta.
"""

import io
import re
import zipfile
from dataclasses import dataclass
from datetime import date

from django.db import transaction
from django.db.models import Count, QuerySet
from django.utils import timezone

from atendimentos.models import Consulta
from estudos import analisador
from estudos.models import EtiquetaDaNota, Ligacao, NotaDeEstudo
from pacientes.models import Paciente


# ---------------------------------------------------------------- o que cabe no caderno

def notas_ativas(paciente: Paciente) -> QuerySet:
    return NotaDeEstudo.objects.filter(paciente=paciente, arquivada_em__isnull=True)


def notas_arquivadas(paciente: Paciente) -> QuerySet:
    return NotaDeEstudo.objects.filter(paciente=paciente, arquivada_em__isnull=False).order_by("-arquivada_em")


def participantes_ligaveis(paciente: Paciente) -> QuerySet:
    """Quem divide um caso de casal ou família com o paciente: a nota pode ligar à nota dessas pessoas."""
    return (Paciente.objects.filter(participacoes__caso__participacoes__paciente=paciente)
            .exclude(pk=paciente.pk).distinct().order_by("nome"))


def sessoes(paciente: Paciente) -> QuerySet:
    """As sessões cadastradas do paciente, em qualquer caso dele. A só prevista ainda não aconteceu (ADR-060)."""
    return (Consulta.objects.filter(caso__participacoes__paciente=paciente)
            .exclude(estado=Consulta.Estado.AGENDADA).distinct().order_by("-inicio"))


def rotulo_da_sessao(consulta: Consulta, com_hora: bool = False) -> str:
    local = timezone.localtime(consulta.inicio)
    return f"Sessão {local:%d/%m/%Y}" + (f" {local:%H:%M}" if com_hora else "")


# ---------------------------------------------------------------- para onde aponta uma ligação

@dataclass(frozen=True)
class Resolvido:
    nota: NotaDeEstudo | None = None
    consulta: Consulta | None = None
    ambigua: bool = False


def resolver(paciente: Paciente, alvo: str) -> Resolvido:
    sessao = analisador.ler_sessao(alvo)
    if sessao:
        dia, hora = sessao
        candidatas = [c for c in sessoes(paciente).filter(inicio__date=dia)
                      if hora is None or timezone.localtime(c.inicio).time().replace(second=0) == hora]
        if len(candidatas) == 1:
            return Resolvido(consulta=candidatas[0])
        return Resolvido(ambigua=len(candidatas) > 1)
    propria = NotaDeEstudo.objects.filter(paciente=paciente, titulo__iexact=alvo).first()
    if propria:
        return Resolvido(nota=propria)
    de_outros = list(NotaDeEstudo.objects.filter(
        paciente__in=participantes_ligaveis(paciente), titulo__iexact=alvo, arquivada_em__isnull=True)[:2])
    if len(de_outros) == 1:
        return Resolvido(nota=de_outros[0])
    return Resolvido(ambigua=len(de_outros) > 1)


# ---------------------------------------------------------------- gravar

def reindexar(nota: NotaDeEstudo) -> None:
    """Refaz ligações e etiquetas a partir do texto.

    `QuerySet.delete()` aqui é de propósito: estas tabelas são índice, não registro — o conteúdo clínico mora no
    texto da nota, e é a gravação dela que entra na trilha de auditoria.
    """
    nota.ligacoes_de_saida.all().delete()
    nota.etiquetas.all().delete()
    for posicao, ref in enumerate(analisador.ligacoes(nota.texto)):
        destino = resolver(nota.paciente, ref.alvo)
        Ligacao(origem=nota, posicao=posicao, alvo=ref.alvo[:255], destino_nota=destino.nota,
                destino_consulta=destino.consulta, ambigua=destino.ambigua).save()
    for chave, como in analisador.etiquetas(nota.texto).items():
        EtiquetaDaNota(nota=nota, chave=chave, como_escrita=como).save()


@transaction.atomic
def salvar_nota(paciente: Paciente, titulo: str, texto: str, nota: NotaDeEstudo | None = None
                ) -> tuple[NotaDeEstudo, int]:
    """Cria ou altera uma nota. Devolve a nota e quantas **outras** notas tiveram a ligação atualizada.

    Renomear atualiza as ligações nas outras notas, como no Obsidian — cada uma pelo `save()`, para a trilha
    registrar a alteração. Uma nota nova também resolve as ligações que já apontavam para o título dela.
    """
    antigo = None if nota is None else NotaDeEstudo.objects.get(pk=nota.pk).titulo
    if nota is None:
        nota = NotaDeEstudo(paciente=paciente)
    nota.titulo, nota.texto = titulo, texto
    nota.save()

    atualizadas = 0
    if antigo is not None and antigo.casefold() != nota.titulo.casefold():
        atualizadas = _renomear_ligacoes(nota, antigo)
    reindexar(nota)
    _resolver_pendentes(paciente, nota.titulo)
    return nota, atualizadas


def _renomear_ligacoes(nota: NotaDeEstudo, antigo: str) -> int:
    contagem = 0
    origens = NotaDeEstudo.objects.filter(ligacoes_de_saida__destino_nota=nota).exclude(pk=nota.pk).distinct()
    for origem in origens:
        novo_texto = analisador.renomear(origem.texto, antigo, nota.titulo)
        if novo_texto != origem.texto:
            origem.texto = novo_texto
            origem.save()
            reindexar(origem)
            contagem += 1
    # Ligação da nota para ela mesma também acompanha o nome novo.
    proprio = analisador.renomear(nota.texto, antigo, nota.titulo)
    if proprio != nota.texto:
        nota.texto = proprio
        nota.save()
    return contagem


def _resolver_pendentes(paciente: Paciente, titulo: str) -> None:
    """As notas que esperavam um título (ligação "por criar" ou ambígua) são reindexadas quando ele passa a existir.
    Só podem esperar por ele as do próprio paciente e as dos participantes do mesmo caso."""
    alcance = [paciente.pk, *participantes_ligaveis(paciente).values_list("pk", flat=True)]
    for origem in NotaDeEstudo.objects.filter(
            paciente__in=alcance, ligacoes_de_saida__alvo__iexact=titulo,
            ligacoes_de_saida__destino_nota__isnull=True).distinct():
        reindexar(origem)


def arquivar(nota: NotaDeEstudo) -> None:
    nota.arquivada_em = timezone.now()
    nota.save(update_fields=["arquivada_em"])


def restaurar(nota: NotaDeEstudo) -> None:
    nota.arquivada_em = None
    nota.save(update_fields=["arquivada_em"])


# ---------------------------------------------------------------- o que aponta para onde

@dataclass(frozen=True)
class Mencao:
    nota: NotaDeEstudo
    trecho: str


def ligacoes_de_entrada(nota: NotaDeEstudo) -> list[Mencao]:
    origens = (NotaDeEstudo.objects.filter(ligacoes_de_saida__destino_nota=nota, arquivada_em__isnull=True)
               .exclude(pk=nota.pk).select_related("paciente").distinct().order_by("-atualizado_em"))
    resultado = []
    for origem in origens:
        alvo = origem.ligacoes_de_saida.filter(destino_nota=nota).values_list("alvo", flat=True).first()
        resultado.append(Mencao(origem, analisador.trecho_da_ligacao(origem.texto, alvo or nota.titulo)))
    return resultado


def mencoes_sem_ligacao(nota: NotaDeEstudo) -> list[Mencao]:
    """Notas do mesmo paciente que escrevem o título desta sem `[[ ]]` — candidatas a virar ligação."""
    ja_ligam = Ligacao.objects.filter(destino_nota=nota).values("origem")
    candidatas = notas_ativas(nota.paciente).exclude(pk=nota.pk).exclude(pk__in=ja_ligam).order_by("-atualizado_em")
    return [Mencao(o, analisador.trecho_da_mencao(o.texto, nota.titulo))
            for o in candidatas if analisador.tem_mencao(o.texto, nota.titulo)]


@transaction.atomic
def ligar_mencao(nota: NotaDeEstudo, origem: NotaDeEstudo) -> bool:
    novo_texto = analisador.ligar_primeira_mencao(origem.texto, nota.titulo)
    if novo_texto == origem.texto:
        return False
    origem.texto = novo_texto
    origem.save()
    reindexar(origem)
    return True


@dataclass(frozen=True)
class Saida:
    alvo: str
    nota: NotaDeEstudo | None
    consulta: Consulta | None
    ambigua: bool

    @property
    def por_criar(self) -> bool:
        return self.nota is None and self.consulta is None and not self.ambigua


def ligacoes_de_saida(nota: NotaDeEstudo) -> list[Saida]:
    vistas, resultado = set(), []
    for lig in nota.ligacoes_de_saida.select_related("destino_nota__paciente", "destino_consulta"):
        if lig.alvo.casefold() in vistas:
            continue
        vistas.add(lig.alvo.casefold())
        resultado.append(Saida(lig.alvo, lig.destino_nota, lig.destino_consulta, lig.ambigua))
    return resultado


# ---------------------------------------------------------------- padrões, por código (ADR-148: sem IA)

@dataclass(frozen=True)
class Etiqueta:
    chave: str
    como_escrita: str
    quantidade: int


def etiquetas_do_paciente(paciente: Paciente, ordem: str = "nome") -> list[Etiqueta]:
    linhas = (EtiquetaDaNota.objects.filter(nota__paciente=paciente, nota__arquivada_em__isnull=True)
              .values("chave").annotate(quantidade=Count("nota", distinct=True)))
    # Como no Obsidian: o painel mostra a grafia usada da primeira vez.
    primeira = {}
    for chave, como in (EtiquetaDaNota.objects.filter(nota__paciente=paciente, nota__arquivada_em__isnull=True)
                        .order_by("nota__criado_em", "id").values_list("chave", "como_escrita")):
        primeira.setdefault(chave, como)
    etiquetas = [Etiqueta(l["chave"], primeira.get(l["chave"], l["chave"]), l["quantidade"]) for l in linhas]
    if ordem == "frequencia":
        return sorted(etiquetas, key=lambda e: (-e.quantidade, e.chave))
    return sorted(etiquetas, key=lambda e: e.chave)


@dataclass(frozen=True)
class Marco:
    data: date
    nota: NotaDeEstudo
    pela_sessao: bool


def linha_do_tempo(paciente: Paciente, chave: str) -> list[Marco]:
    """Quando a etiqueta aparece: pela data das sessões ligadas na nota, ou pela data da nota se ela não cita sessão.

    É o "o que se repete ao longo do tratamento", contado — nunca interpretado.
    """
    marcos = []
    notas = notas_ativas(paciente).filter(etiquetas__chave=chave.casefold()).distinct()
    for nota in notas:
        inicios = list(nota.ligacoes_de_saida.filter(destino_consulta__isnull=False)
                       .values_list("destino_consulta__inicio", flat=True).distinct())
        if inicios:
            marcos += [Marco(timezone.localtime(i).date(), nota, True) for i in inicios]
        else:
            marcos.append(Marco(timezone.localtime(nota.criado_em).date(), nota, False))
    return sorted(marcos, key=lambda m: (m.data, m.nota.titulo))


def buscar(paciente: Paciente, termo: str) -> list[Mencao]:
    termo = " ".join(termo.split())
    if not termo:
        return []
    achadas = notas_ativas(paciente).filter(titulo__icontains=termo) | notas_ativas(paciente).filter(
        texto__icontains=termo)
    return [Mencao(n, analisador.trecho_da_palavra(n.texto, termo)) for n in achadas.distinct().order_by("titulo")]


# ---------------------------------------------------------------- a lista do `[[`

def sugestoes(paciente: Paciente, termo: str, limite: int = 12) -> list[dict]:
    """O que a lista que abre ao digitar `[[` oferece: notas do paciente, notas dos participantes do mesmo caso
    (com o nome da pessoa) e sessões cadastradas."""
    termo = " ".join(termo.split()).casefold()
    itens: list[dict] = []
    for nota in notas_ativas(paciente).order_by("-atualizado_em"):
        if termo in nota.titulo.casefold():
            itens.append({"tipo": "nota", "rotulo": nota.titulo, "inserir": nota.titulo, "pessoa": ""})
    for nota in (NotaDeEstudo.objects.filter(paciente__in=participantes_ligaveis(paciente), arquivada_em__isnull=True)
                 .select_related("paciente").order_by("titulo")):
        if termo in nota.titulo.casefold():
            itens.append({"tipo": "nota", "rotulo": nota.titulo, "inserir": nota.titulo,
                          "pessoa": nota.paciente.nome})
    lista = list(sessoes(paciente)[:200])
    por_dia: dict[date, int] = {}
    for c in lista:
        dia = timezone.localtime(c.inicio).date()
        por_dia[dia] = por_dia.get(dia, 0) + 1
    for c in lista:
        rotulo = rotulo_da_sessao(c, com_hora=por_dia[timezone.localtime(c.inicio).date()] > 1)
        if not termo or termo in rotulo.casefold() or termo in "sessão":
            itens.append({"tipo": "sessao", "rotulo": rotulo, "inserir": rotulo,
                          "pessoa": c.get_estado_display()})
    return itens[:limite]


# ---------------------------------------------------------------- exportação

_FORA_DE_NOME_DE_ARQUIVO = re.compile(r'[\\/:*?"<>|]')


def exportar_zip(paciente: Paciente) -> tuple[bytes, list[NotaDeEstudo]]:
    """O caderno inteiro como pasta de arquivos `.md` — abre direto no Obsidian, com as ligações funcionando.

    Arquivadas vão junto, numa pasta à parte: a guarda vale para elas também (ADR-148).
    """
    notas = list(NotaDeEstudo.objects.filter(paciente=paciente).order_by("titulo"))
    memoria = io.BytesIO()
    with zipfile.ZipFile(memoria, "w", zipfile.ZIP_DEFLATED) as pasta:
        pasta.writestr("LEIA-ME.md", (
            f"# Estudo de caso\n\nExportado do Polaris em {timezone.localdate():%d/%m/%Y}.\n\n"
            "Registro pessoal de estudo de caso: **não faz parte do prontuário** e é sigiloso. "
            "Guarde com o mesmo cuidado do prontuário.\n"))
        for nota in notas:
            pasta.writestr(nome_de_arquivo(nota), nota.texto)
        # Os quadros vão junto, no formato do Canvas do Obsidian, apontando para as notas desta mesma pasta.
        from estudos import quadro as mapa  # import tardio: `quadro` importa este módulo
        for quadro in mapa.quadros(paciente):
            nome = _FORA_DE_NOME_DE_ARQUIVO.sub("-", quadro.nome)
            pasta.writestr(f"Quadros/{nome} ({quadro.pk}).canvas", mapa.json_canvas(quadro))
    return memoria.getvalue(), notas


def nome_de_arquivo(nota: NotaDeEstudo) -> str:
    """Onde a nota fica na pasta exportada; o `.canvas` aponta para este mesmo caminho."""
    return ("Arquivadas/" if nota.arquivada else "") + _FORA_DE_NOME_DE_ARQUIVO.sub("-", nota.titulo) + ".md"
