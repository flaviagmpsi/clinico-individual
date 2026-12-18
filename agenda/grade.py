"""A grade de horários: o que o psicólogo declarou, o que já tem paciente e o que sobrou (ADR-029, ADR-056).

**A grade é a união de duas coisas** (ADR-124): os blocos que o psicólogo declarou **e** os horários em que ele
já atende alguém toda semana. O segundo não precisa ser declarado — atender um paciente às quartas às 10h *é*
trabalhar às quartas às 10h. Antes, só o declarado contava, e quem tinha declarado pouco via a própria agenda
descrita como "fora da grade".

O declarado continua mandando numa coisa só, e é a que importa para ele existir: **é só dentro dele que o
sistema oferece horário livre** para um paciente novo. Ninguém quer que o sistema proponha encaixar gente às 7h
da manhã só porque há um paciente às 8h.

A ocupação é **derivada** das regras de frequência em vigor — nunca mantida à mão. Só olha regra, nunca
consulta: `agenda` não conhece `atendimentos` (regra 5 de dependência), e a pergunta que a grade responde
("tenho vaga para paciente novo?") é sobre o compromisso fixo, não sobre a consulta cadastrada desta semana.

Aritmética em minutos desde a meia-noite, sem `datetime`: a grade é semanal e não tem data.
"""

from dataclasses import dataclass, field
from datetime import time

from agenda import compromissos, google_leitura
from agenda.models import HorarioDisponivel, Recorrencia

# Quinzenal ocupa metade: na outra semana o horário está livre (ADR-056). Avulso não tem regra e não ocupa.
PESO = {Recorrencia.Frequencia.SEMANAL: 1.0, Recorrencia.Frequencia.QUINZENAL: 0.5}


def _minutos(hora: time) -> int:
    return hora.hour * 60 + hora.minute


def _hora(minutos: int) -> time:
    return time(minutos // 60, minutos % 60)


def _unir(intervalos: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Junta intervalos sobrepostos **ou encostados** — "8h–12h" e "12h–14h" viram "8h–14h"."""
    unidos: list[list[int]] = []
    for inicio, fim in sorted(intervalos):
        if unidos and inicio <= unidos[-1][1]:
            unidos[-1][1] = max(unidos[-1][1], fim)
        else:
            unidos.append([inicio, fim])
    return [(a, b) for a, b in unidos]


def _faixas_do_dia(blocos, dia_semana: int) -> list[tuple[int, int]]:
    return _unir([(_minutos(b.inicio), _minutos(b.fim)) for b in blocos if b.dia_semana == dia_semana])


def _cabe(faixas, inicio: int, fim: int) -> bool:
    return any(a <= inicio and fim <= b for a, b in faixas)


def _ocupados_do_dia(regras, dia_semana: int) -> list[tuple[int, int]]:
    """As faixas que um atendimento fixo já ocupa naquele dia — grade por uso, e não por declaração."""
    return [(_minutos(r.hora), _minutos(r.hora) + r.duracao) for r in regras if r.dia_semana == dia_semana]


def faixas_da_grade(blocos, regras, dia_semana: int) -> list[tuple[int, int]]:
    """A grade do dia: o que foi declarado **mais** o que já tem paciente fixo (ADR-124)."""
    return _unir(_faixas_do_dia(blocos, dia_semana) + _ocupados_do_dia(regras, dia_semana))


def regras_abertas() -> list:
    """Os compromissos fixos que ainda valem — atendimento de paciente e trabalho fora da clínica."""
    return (list(Recorrencia.objects.filter(fim__isnull=True)
                 .select_related("caso").prefetch_related("caso__pacientes"))
            + compromissos.que_ocupam_a_grade())


def fora_da_grade(dia_semana: int, hora: time, duracao: int) -> bool:
    """Se a sessão cai, no todo ou em parte, fora da grade. **Sem grade, nunca** (ADR-056).

    A grade inclui onde já há paciente fixo (ADR-124): marcar um segundo paciente no mesmo horário de sempre não
    é "fora da grade", é a rotina. O aviso fica para o que é mesmo fora do expediente — e aí ele presta serviço.
    """
    blocos = list(HorarioDisponivel.objects.all())
    # **Sem grade declarada, nunca** (ADR-056) — e isto vem antes da união de propósito: quem escolheu não usar
    # a grade não pode ser lembrado dela a cada cadastro só porque tem pacientes. A união da ADR-124 serve a
    # quem declarou alguma coisa, e o que ela conserta é a acusação a quem declarou pouco.
    if not blocos:
        return False
    inicio = _minutos(hora)
    return not _cabe(faixas_da_grade(blocos, regras_abertas(), dia_semana), inicio, inicio + duracao)



@dataclass(frozen=True)
class FaixaDeTrabalho:
    """Um pedaço de grade que nasceu do uso, e não de declaração (ADR-124).

    Tem a mesma cara de `HorarioDisponivel` para a tela desenhar os dois do mesmo jeito, e `declarado = False`
    para ela não oferecer um botão de apagar o que não existe no banco.
    """

    inicio: time
    fim: time
    declarado: bool = False

    def __str__(self) -> str:
        return f"{self.inicio:%H:%M} às {self.fim:%H:%M}"

@dataclass
class Trecho:
    inicio: int
    fim: int
    regras: list = field(default_factory=list)

    @property
    def livre(self) -> bool:
        return not self.regras

    @property
    def hora_inicio(self) -> time:
        return _hora(self.inicio)

    @property
    def hora_fim(self) -> time:
        return _hora(self.fim)

    @property
    def duracao(self) -> int:
        return self.fim - self.inicio

    @property
    def ficha(self) -> str:
        """O link do nome (Etapa 5 da rodada de UX): a ficha, quando há um paciente só no trecho. Com dois quinzenais
        no mesmo horário não há uma ficha certa para abrir, e o bloco fica sem link."""
        pacientes = [regra for regra in self.regras if isinstance(regra, Recorrencia)]
        if len(pacientes) != 1:
            return ""
        from pacientes.templatetags.links_de_paciente import ficha_do_caso

        return ficha_do_caso(pacientes[0].caso)

    @property
    def tipo(self) -> str:
        """Para a cor na tela: "livre", "paciente" (há atendimento no trecho), "fora" (trabalho fora da clínica) ou
        "pessoal" (só o que não é trabalho: o médico, o pilates do Google — ADR-169)."""
        if self.livre:
            return "livre"
        if any(isinstance(regra, Recorrencia) for regra in self.regras):
            return "paciente"
        return "fora" if any(getattr(regra, "trabalho", False) for regra in self.regras) else "pessoal"


@dataclass
class DiaDaGrade:
    numero: int
    nome: str
    blocos: list = field(default_factory=list)  # [(HorarioDisponivel, [Trecho])]
    fora: list = field(default_factory=list)  # regras que não cabem inteiras na grade


def _horas(minutos: float) -> str:
    minutos = round(minutos)
    horas, resto = divmod(minutos, 60)
    return f"{horas}h{resto:02d}" if resto else f"{horas}h"


@dataclass
class Mapa:
    dias: list
    minutos_disponiveis: int        # a janela toda da semana-tipo (grade + onde já há paciente)
    minutos_ocupados: float         # tudo que está tomado: paciente **mais** compromisso, trabalho ou não
    tem_grade: bool
    # ADR-161: a semana-tipo responde só "quanto da grade cabe paciente" (livres e ocupação). As horas de trabalho
    # saíram daqui: aqui a quinzenal pesa meia sessão em toda semana, e a hora de trabalho precisa da semana real
    # (`indicadores.horas`).

    @property
    def ocupacao(self) -> int | None:
        """Ocupado sobre o total (ocupado + livre): quanto da semana já está tomado."""
        if not self.minutos_disponiveis:
            return None
        return round(100 * self.minutos_ocupados / self.minutos_disponiveis)

    @property
    def horas_disponiveis(self) -> str:
        return _horas(self.minutos_disponiveis)

    @property
    def horas_livres(self) -> str:
        return _horas(self.minutos_disponiveis - self.minutos_ocupados)


def _trechos(inicio: int, fim: int, regras) -> tuple[list[Trecho], float]:
    """Corta o bloco nos pontos onde começa ou termina uma sessão fixa, e soma a ocupação ponderada."""
    dentro = []
    cortes = {inicio, fim}
    for regra in regras:
        r_inicio = _minutos(regra.hora)
        r_fim = r_inicio + regra.duracao
        if r_inicio < fim and r_fim > inicio:
            cortes.update({max(inicio, r_inicio), min(fim, r_fim)})
            dentro.append((r_inicio, r_fim, regra))

    pontos = sorted(cortes)
    trechos: list[Trecho] = []
    ocupado = 0.0
    for a, b in zip(pontos, pontos[1:]):
        cobrindo = [regra for r_inicio, r_fim, regra in dentro if r_inicio < b and r_fim > a]
        # Duas quinzenais em semanas alternadas somam 1; nada passa de 1 porque a colisão impede.
        ocupado += (b - a) * min(1.0, sum(PESO[regra.frequencia] for regra in cobrindo))
        if trechos and trechos[-1].regras == cobrindo:
            trechos[-1].fim = b
        else:
            trechos.append(Trecho(a, b, cobrindo))
    return trechos, ocupado


def mapa_da_semana(do_google: list | None = None) -> Mapa:
    """A semana-tipo: cada bloco declarado cortado em livre e ocupado, e as sessões fixas fora da grade.

    Considera só a regra **aberta** de cada atendimento. Uma regra com fim marcado está saindo — a que
    a substitui é a que ocupa o horário daqui em diante; contar as duas mostraria o mesmo paciente duas vezes.
    """
    blocos = list(HorarioDisponivel.objects.all())
    # ADR-122: o compromisso fora da clínica ocupa a semana-tipo como qualquer atendimento fixo. Entra aqui,
    # e não numa lista à parte, porque a pergunta que o mapa responde é "quanto do meu tempo está tomado?".
    regras = regras_abertas()
    # ADR-160: o que se repete na agenda pessoal (o pilates de toda terça) aparece no mapa **onde cai dentro da
    # grade**, ocupando o trecho. Não estica a grade como o atendimento estica (ADR-124): o pilates das 7h não faz das
    # 7h horário de trabalho. O mapa responde "quanto do meu tempo de atender está tomado".
    if do_google is None:  # Seus horários já leu o Google uma vez e passa o que leu (ADR-169)
        do_google = google_leitura.fixos_da_semana()
    dias = []
    disponivel = 0
    ocupado = 0.0
    for numero, nome in Recorrencia.DiaSemana.choices:
        do_dia = [r for r in regras if r.dia_semana == numero]
        google_do_dia = [f for f in do_google if f.dia_semana == numero]
        dia = DiaDaGrade(numero, nome)
        declarados = {(b.inicio, b.fim): b for b in blocos if b.dia_semana == numero}
        # ADR-124: a semana desenhada é a união — o declarado e o que já tem paciente. Onde a união nasce só de
        # atendimento, o "bloco" não existe no banco e vira um `FaixaDeTrabalho`, que a tela desenha igual mas
        # não oferece para apagar: não há o que apagar, há paciente marcado ali.
        for inicio, fim in faixas_da_grade(blocos, do_dia, numero):
            trechos, ocupado_no_bloco = _trechos(inicio, fim, do_dia + google_do_dia)
            bloco = declarados.get((_hora(inicio), _hora(fim))) or FaixaDeTrabalho(_hora(inicio), _hora(fim))
            dia.blocos.append((bloco, trechos))
            disponivel += fim - inicio
            ocupado += ocupado_no_bloco
        # Nada mais fica "fora": onde há atendimento, há grade. A lista continua existindo para o caso de uma
        # regra que não caiba inteira na faixa — hoje impossível por construção, e barata de manter honesta.
        dia.fora = sorted(
            (r for r in do_dia
             if not _cabe(faixas_da_grade(blocos, do_dia, numero), _minutos(r.hora), _minutos(r.hora) + r.duracao)),
            key=lambda r: r.hora,
        )
        if dia.blocos or dia.fora:
            dias.append(dia)
    return Mapa(dias=dias, minutos_disponiveis=disponivel, minutos_ocupados=ocupado,
                tem_grade=bool(blocos or regras))



# --- A grade desenhada (rodada de UX de 2026-12-14) -------------------------------------------------------------
# O mesmo mapa da semana, em dias × horas. Linhas de 10 minutos, para a sessão de 50 caber sem arredondar.
PASSO = 10
_SEMANA_UTIL = range(5)
_ULTIMO_MINUTO = 23 * 60 + 59


@dataclass(frozen=True)
class BlocoDaGrade:
    """Um trecho do mapa posto na grade: onde fica, de que tipo é e o que vai escrito nele."""

    coluna: int
    linha_inicio: int
    linha_fim: int
    tipo: str  # "paciente", "fora" (compromisso fora da clínica) ou "livre"
    texto: str
    dia_semana: int
    inicio: time
    fim: time
    ficha: str = ""  # o link para a ficha, quando o bloco é de um paciente só

    @property
    def filtro(self) -> str:
        """A chave do filtro de Seus horários (ADR-169) que mostra este bloco."""
        return {"paciente": "clinica", "fora": "trabalho", "pessoal": "pessoal", "livre": "livres"}[self.tipo]

    @property
    def duracao(self) -> int:
        return _minutos(self.fim) - _minutos(self.inicio)


@dataclass(frozen=True)
class VazioDaGrade:
    """Uma hora sem grade num dia: clicar nela abre "+ Horário livre" com o dia e a hora."""

    coluna: int
    linha_inicio: int
    linha_fim: int
    dia_semana: int
    inicio: time
    fim: time


@dataclass
class GradeDaSemana:
    dias: list            # [(número, nome)], na ordem das colunas
    horas: list           # [(time, linha)] — o rótulo de cada hora cheia
    linhas: int
    blocos: list
    vazios: list


def _tipo_e_texto(trecho: Trecho) -> tuple[str, str]:
    if trecho.livre:
        return "livre", "livre"
    texto = ", ".join(regra.rotulo + (" · quinzenal" if regra.frequencia == Recorrencia.Frequencia.QUINZENAL else "")
                      for regra in trecho.regras)
    sufixo = {"paciente": "", "fora": " · trabalho fora", "pessoal": " · pessoal"}[trecho.tipo]
    return trecho.tipo, texto + sufixo


def grade_da_semana(mapa: Mapa) -> GradeDaSemana | None:
    """O mapa em dias × horas. Segunda a sexta sempre; sábado e domingo só quando têm grade."""
    if not mapa.dias:
        return None
    trechos_por_dia = {dia.numero: [t for _, trechos in dia.blocos for t in trechos] for dia in mapa.dias}
    todos = [t for trechos in trechos_por_dia.values() for t in trechos]
    if not todos:
        return None
    primeira = min(t.inicio for t in todos) // 60 * 60
    ultima = -(-max(t.fim for t in todos) // 60) * 60  # arredonda para cima, na hora cheia

    def linha(minutos: int) -> int:
        return 2 + (minutos - primeira) // PASSO  # a linha 1 é a do nome do dia

    # "Segunda", e não "Segunda-feira": a coluna é estreita, e o nome inteiro quebrava em duas linhas.
    nomes = {numero: nome.replace("-feira", "") for numero, nome in Recorrencia.DiaSemana.choices}
    numeros = sorted(set(_SEMANA_UTIL) | set(trechos_por_dia))
    dias = [(numero, nomes[numero]) for numero in numeros]
    blocos, vazios = [], []
    for coluna, (numero, _) in enumerate(dias, start=2):
        for hora in range(primeira, ultima, 60):
            fim = min(hora + 60, _ULTIMO_MINUTO)  # a grade que vai até 23h59 não tem "24h"
            vazios.append(VazioDaGrade(coluna, linha(hora), linha(hora + 60), numero, _hora(hora), _hora(fim)))
        for trecho in trechos_por_dia.get(numero, []):
            tipo, texto = _tipo_e_texto(trecho)
            blocos.append(BlocoDaGrade(coluna, linha(trecho.inicio), linha(trecho.fim), tipo, texto, numero,
                                       trecho.hora_inicio, trecho.hora_fim, trecho.ficha))
    horas = [(_hora(minutos), linha(minutos)) for minutos in range(primeira, ultima, 60)]
    return GradeDaSemana(dias=dias, horas=horas, linhas=(ultima - primeira) // PASSO, blocos=blocos, vazios=vazios)


@dataclass
class Vaga:
    dia_semana: int
    hora: time

    @property
    def codigo(self) -> str:
        """Como a vaga viaja num formulário: `1-14:00` é terça, 14h."""
        return f"{self.dia_semana}-{self.hora:%H:%M}"


@dataclass
class DiaComVagas:
    numero: int
    nome: str
    vagas: list = field(default_factory=list)


def vagas_da_semana(duracao: int) -> list[DiaComVagas]:
    """Os horários livres da grade em que cabe uma sessão fixa nova (ADR-095) — de hora em hora, como na agenda.

    Parte do começo de cada bloco declarado e anda de hora em hora, que é como o calendário já desenha os
    horários livres (ADR-073). A vaga é livre quando **nenhuma** regra de frequência aberta encosta nela —
    inclusive quinzenal: a semana alternada de um quinzenal existe, mas oferecê-la aqui pediria escolher também
    *qual* semana, e esse caso continua resolvido por "outro horário", onde a checagem de colisão decide.
    """
    blocos = list(HorarioDisponivel.objects.all())
    # O compromisso ocupa a vaga: sem isto, a tela ofereceria a terça das 10h para um paciente novo por cima
    # da supervisão (ADR-122).
    regras = list(Recorrencia.objects.filter(fim__isnull=True)) + compromissos.que_ocupam_a_grade()
    # ADR-160 (US-E8-09): o que se repete na agenda pessoal do Google também toma a vaga. O de uma vez só não toma,
    # como o compromisso único: quem pega esse caso é o aviso de conflito ao salvar.
    regras += google_leitura.fixos_da_semana()
    dias = []
    for numero, nome in Recorrencia.DiaSemana.choices:
        ocupados = [(_minutos(r.hora), _minutos(r.hora) + r.duracao) for r in regras if r.dia_semana == numero]
        dia = DiaComVagas(numero, nome)
        for bloco in (b for b in blocos if b.dia_semana == numero):
            inicio, fim = _minutos(bloco.inicio), _minutos(bloco.fim)
            while inicio + duracao <= fim:
                if not any(a < inicio + duracao and b > inicio for a, b in ocupados):
                    dia.vagas.append(Vaga(numero, _hora(inicio)))
                inicio += 60
        if dia.vagas:
            dias.append(dia)
    return dias
