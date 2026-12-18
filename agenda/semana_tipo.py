"""Seus horários em lista (ADR-169): a semana-tipo dia a dia e os compromissos que não se repetem.

A mesma semana do mapa (`grade.mapa_da_semana`), escrita como lista: uma coluna por dia, os itens em ordem de horário,
cada um com o que é (paciente, trabalho fora, pessoal, horário livre). O mapa responde "quanto do meu tempo está
tomado"; a lista responde "o que eu tenho em cada dia", que é a pergunta de quem abre a tela.

Nada aqui é gravado e nenhuma regra muda: o horário livre continua sendo o declarado menos o ocupado, e o que ocupa
continua o mesmo do mapa. O Google entra lido na hora, com o título real e sem nada gravado (ADR-160).
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time

from django.urls import reverse
from django.utils import timezone

from agenda import compromissos
from agenda.grade import Mapa, _hora, _minutos
from agenda.models import Compromisso, HorarioDisponivel, Recorrencia

# O que o filtro mostra, na ordem da barra. A chave vai na URL (`?filtro=`), o nome vai na tela.
FILTROS = [("tudo", "Tudo"), ("clinica", "Clínica"), ("trabalho", "Trabalho fora"), ("pessoal", "Pessoal"),
           ("livres", "Livres")]
_FILTRO_DO_TIPO = {"paciente": "clinica", "trabalho": "trabalho", "pessoal": "pessoal", "livre": "livres"}
# Para a cor, as mesmas classes do mapa: `tipo-fora` é o trabalho fora da clínica.
_CLASSE_DO_TIPO = {"paciente": "tipo-paciente", "trabalho": "tipo-fora", "pessoal": "tipo-pessoal",
                   "livre": "tipo-livre"}


def _fim(hora: time, duracao: int) -> time:
    return _hora(min(_minutos(hora) + duracao, 23 * 60 + 59))


@dataclass
class ItemDaSemana:
    tipo: str               # "paciente", "trabalho", "pessoal" ou "livre"
    inicio: time
    fim: time
    titulo: str
    detalhe: str = ""
    link: str = ""          # a ficha do paciente, ou editar o compromisso / o horário livre
    do_google: bool = False
    bloco: HorarioDisponivel | None = None  # no livre: o horário declarado inteiro, que o ✕ apaga
    chave_google: str = ""  # no do Google: o código que a marca "trabalho" guarda (ADR-169)
    pedacos: int = 1        # no livre: em quantos pedaços o horário declarado aparece no dia, para o ✕ avisar

    @property
    def filtro(self) -> str:
        return _FILTRO_DO_TIPO[self.tipo]

    @property
    def classe(self) -> str:
        return _CLASSE_DO_TIPO[self.tipo]


@dataclass
class DiaDaLista:
    numero: int
    nome: str
    itens: list = field(default_factory=list)


@dataclass
class ItemUnico:
    """Um compromisso que não se repete: o do Polaris (`Compromisso` "Uma vez só") ou um do Google."""

    tipo: str
    data: date
    inicio: time
    fim: time
    titulo: str
    link: str = ""
    do_google: bool = False
    encerrado: bool = False
    chave_google: str = ""  # o que se repetia e já acabou: fica em "Anteriores" para nada sumir da tela

    @property
    def filtro(self) -> str:
        return _FILTRO_DO_TIPO[self.tipo]

    @property
    def classe(self) -> str:
        return _CLASSE_DO_TIPO[self.tipo]

    @property
    def momento(self) -> datetime:
        return timezone.make_aware(datetime.combine(self.data, self.inicio))


@dataclass
class SemanaEmLista:
    dias: list
    proximos: list           # compromissos únicos que ainda vão acontecer
    anteriores: list         # os que já passaram, e o que se repetia e acabou
    contagem: dict           # filtro -> quantos itens

    def filtrada(self, filtro: str) -> "SemanaEmLista":
        """A mesma semana só com o tipo pedido, e só com os dias em que ele aparece: com filtro, "Nada neste dia." em
        quase todos os dias era ruído (2026-12-18, revendo a ADR-169). Em "Tudo", segunda a sexta continuam sempre."""
        if filtro == "tudo":
            return self
        def so(itens):
            return [item for item in itens if item.filtro == filtro]
        dias = [DiaDaLista(d.numero, d.nome, so(d.itens)) for d in self.dias if so(d.itens)]
        return SemanaEmLista(dias, so(self.proximos), so(self.anteriores), self.contagem)

    @property
    def vazia(self) -> bool:
        return not any(d.itens for d in self.dias)


def _frequencia(frequencia: str) -> str:
    return "quinzenal" if frequencia == "QUINZENAL" else "toda semana"


def _do_paciente(regra: Recorrencia) -> ItemDaSemana:
    from pacientes.templatetags.links_de_paciente import ficha_do_caso

    quinzenal = regra.frequencia == Recorrencia.Frequencia.QUINZENAL
    return ItemDaSemana("paciente", regra.hora, _fim(regra.hora, regra.duracao), regra.rotulo,
                        "quinzenal" if quinzenal else "", ficha_do_caso(regra.caso))


def _do_compromisso(c: Compromisso) -> ItemDaSemana:
    fim = _fim(c.hora, c.duracao)
    if c.trabalho:
        detalhe = f"Trabalho fora · {_frequencia(c.frequencia)} · até {fim:%H:%M}"
    else:
        detalhe = f"Pessoal · até {fim:%H:%M}" + (" · quinzenal" if c.frequencia == "QUINZENAL" else "")
    if c.fim:
        detalhe += f" · termina em {c.fim:%d/%m}"
    return ItemDaSemana("trabalho" if c.trabalho else "pessoal", c.hora, fim, c.titulo, detalhe,
                        reverse("agenda:compromisso_editar", args=[c.pk]))


def _do_google(fixo) -> ItemDaSemana:
    """O que se repete no Google: pessoal, a não ser que ela o tenha marcado como trabalho (ADR-169)."""
    fim = _fim(fixo.hora, fixo.duracao)
    if fixo.trabalho:
        detalhe = f"Trabalho fora · {_frequencia(fixo.frequencia)} · até {fim:%H:%M}"
    else:
        detalhe = f"Pessoal · até {fim:%H:%M}" + (" · quinzenal" if fixo.frequencia == "QUINZENAL" else "")
    return ItemDaSemana("trabalho" if fixo.trabalho else "pessoal", fixo.hora, fim, fixo.titulo, detalhe,
                        do_google=True, chave_google=fixo.serie_id)


def _livres(mapa: Mapa, blocos: list[HorarioDisponivel]) -> dict[int, list[ItemDaSemana]]:
    """Os pedaços livres de cada dia, cada um com o horário declarado de onde vem.

    Um horário declarado de 8h às 18h com pacientes no meio vira vários pedaços livres; clicar em qualquer um edita o
    horário inteiro, e o ✕ apaga o horário inteiro (a confirmação diz qual). Fora do declarado nunca há pedaço livre:
    o que a grade ganha por uso (ADR-124) é, por construção, ocupado.
    """
    por_dia = {}
    for dia in mapa.dias:
        for _, trechos in dia.blocos:
            for t in trechos:
                if not t.livre:
                    continue
                bloco = next((b for b in blocos if b.dia_semana == dia.numero
                              and _minutos(b.inicio) <= t.inicio and t.fim <= _minutos(b.fim)), None)
                if bloco is None:
                    continue
                por_dia.setdefault(dia.numero, []).append(ItemDaSemana(
                    "livre", t.hora_inicio, t.hora_fim, "livre", link=reverse("agenda:editar", args=[bloco.pk]),
                    bloco=bloco))
    for itens in por_dia.values():
        for item in itens:
            item.pedacos = sum(1 for outro in itens if outro.bloco.pk == item.bloco.pk)
    return por_dia


def _unicos(unicos_google, hoje: date, trabalho_google: set) -> tuple[list, list]:
    proximos, anteriores = [], []
    for c in Compromisso.objects.all():
        tipo = "trabalho" if c.trabalho else "pessoal"
        link = reverse("agenda:compromisso_editar", args=[c.pk])
        if c.unico:
            item = ItemUnico(tipo, c.inicio, c.hora, _fim(c.hora, c.duracao), c.titulo, link)
            (proximos if c.inicio >= hoje else anteriores).append(item)
        elif c.fim is not None and c.fim <= hoje:
            # O semanal que já acabou não está mais na semana-tipo: sem isto, ele sumiria da tela.
            anteriores.append(ItemUnico(tipo, c.fim, c.hora, _fim(c.hora, c.duracao), c.titulo, link,
                                        encerrado=True))
    for g in unicos_google:
        local = timezone.localtime(g.inicio)
        if local.date() < hoje:
            continue
        proximos.append(ItemUnico("trabalho" if g.chave in trabalho_google else "pessoal", local.date(),
                                  local.time().replace(second=0, microsecond=0),
                                  timezone.localtime(g.fim).time().replace(second=0, microsecond=0), g.titulo,
                                  do_google=True, chave_google=g.chave))
    proximos.sort(key=lambda i: (i.data, i.inicio))
    anteriores.sort(key=lambda i: (i.data, i.inicio), reverse=True)
    return proximos, anteriores


def semana_em_lista(mapa: Mapa, fixos_google: list = (), unicos_google: list = (),
                    trabalho_google: set = frozenset()) -> SemanaEmLista:
    """A semana-tipo em lista. Segunda a sexta sempre; sábado e domingo só quando têm alguma coisa."""
    hoje = timezone.localdate()
    blocos = list(HorarioDisponivel.objects.all())
    por_dia: dict[int, list[ItemDaSemana]] = {}
    pacientes = (Recorrencia.objects.filter(fim__isnull=True)
                 .select_related("caso").prefetch_related("caso__pacientes"))
    for regra in pacientes:
        por_dia.setdefault(regra.dia_semana, []).append(_do_paciente(regra))
    for c in compromissos.que_ocupam_a_grade():
        por_dia.setdefault(c.dia_semana, []).append(_do_compromisso(c))
    for fixo in fixos_google:
        por_dia.setdefault(fixo.dia_semana, []).append(_do_google(fixo))
    for numero, livres in _livres(mapa, blocos).items():
        por_dia.setdefault(numero, []).extend(livres)

    ordem = {"paciente": 0, "trabalho": 1, "pessoal": 2, "livre": 3}
    dias = []
    for numero, nome in Recorrencia.DiaSemana.choices:
        itens = sorted(por_dia.get(numero, []), key=lambda i: (i.inicio, ordem[i.tipo], i.titulo))
        if itens or numero < 5:
            dias.append(DiaDaLista(numero, nome.replace("-feira", ""), itens))

    proximos, anteriores = _unicos(unicos_google, hoje, trabalho_google)
    contagem = {chave: 0 for chave, _ in FILTROS}
    for item in [i for d in dias for i in d.itens] + proximos:
        contagem[item.filtro] += 1
        contagem["tudo"] += 1
    return SemanaEmLista(dias, proximos, anteriores, contagem)
