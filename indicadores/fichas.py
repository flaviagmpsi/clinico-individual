"""A ficha resumida de cada paciente, para a lista em blocos (ADR-109).

Mora em `indicadores` porque junta coisas de três apps — `pacientes`, `agenda` e `financeiro` — e `indicadores` é
o único que pode depender de todos. Em `pacientes` ela criaria uma dependência ao contrário.

**Tudo em lote, nunca paciente a paciente.** A tela mostra dezenas de blocos; uma consulta por bloco seriam
dezenas de idas ao banco, e o Neon é remoto — o custo é de rede, não de CPU. Então: uma consulta para as
recorrências, uma carga só para o que está em aberto (`financeiro.servicos.cobrancas_em_aberto`, que já lê tudo de
uma vez), e o resto sai do que a lista já trouxe.
"""

from dataclasses import dataclass
from datetime import date, time, timedelta
from decimal import Decimal

from django.utils import timezone

from agenda.models import Recorrencia
from core.formatos import reais
from financeiro import servicos as financeiro
from pacientes.models import Caso, Paciente

# Rodada de UX de 2026-12-14: o cartão fica em **atenção** (amarelo) nos últimos dias antes do atraso — a
# mensalidade que vence em até três dias (ou hoje) e a sessão que está nos três dias de folga (ADR-123). Antes
# disso o "a receber" é neutro: avisar com um mês de antecedência faria todo paciente parecer problema.
JANELA_DE_ATENCAO = timedelta(days=3)

# A frequência vira cor no bloco. São três, e o rótulo vai escrito ao lado: quem não distingue cor lê "semanal".
SEMANAL = "semanal"
QUINZENAL = "quinzenal"
AVULSO = "avulso"


@dataclass(frozen=True)
class Ficha:
    """O que um bloco de paciente mostra. Nada aqui é gravado — é tudo derivado, como o resto do sistema."""

    paciente: Paciente
    frequencia: str
    dia_semana: int | None
    hora: time | None
    em_aberto: Decimal
    # A presença do mês corrente e a desde o início, as duas da **pessoa** (todas as sessões dela, individuais e
    # de casal), do mesmo jeito que a ficha conta (`presenca_do_paciente`): lista e ficha mostram o mesmo número.
    presenca_mes: object | None = None
    presenca_total: object | None = None
    # Rodada 80: a mensalidade do mês existe desde o dia 1º e ainda tem prazo. O bloco diz os dois números —
    # "vencido" é alerta, "a receber" não é. Somar os dois num só faria paciente em dia parecer devedor.
    a_receber: Decimal = Decimal("0")
    proximo_vencimento: date | None = None
    # O atraso mais antigo, para o texto do alerta: "atrasado há 6 dias".
    dias_de_atraso: int = 0
    # O que está a poucos dias de virar atraso (`JANELA_DE_ATENCAO`): fica fora de `a_receber`.
    atencao: tuple = ()
    hoje: date | None = None

    @property
    def quando(self) -> str:
        """"Segunda, 08:00 · semanal", ou o que der para dizer quando não há horário fixo."""
        if self.dia_semana is None or self.hora is None:
            return "sem horário fixo · avulso"
        dia = Recorrencia.DiaSemana(self.dia_semana).label.replace("-feira", "")
        return f"{dia}, {self.hora:%H:%M} · {self.frequencia}"

    @property
    def em_dia(self) -> bool:
        """Nada **vencido**. Quem tem mensalidade a vencer no fim do mês está em dia hoje."""
        return not self.em_aberto

    @property
    def situacao(self) -> str:
        """A gravidade do cartão — o pior manda: `atrasado`, `atencao` ou `em-dia` (que inclui o "a receber")."""
        if self.em_aberto:
            return "atrasado"
        return "atencao" if self.atencao else "em-dia"

    @property
    def texto_do_atraso(self) -> str:
        dias = self.dias_de_atraso
        return f"{reais(self.em_aberto)} atrasado há {dias} dia{'s' if dias != 1 else ''}"

    @property
    def texto_da_atencao(self) -> str:
        """"R$ 480,00 vence em 2 dias", "… vence hoje", ou, só sessão, "R$ 200,00 da sessão de 12/12"."""
        if not self.atencao:
            return ""
        total = reais(sum((cobranca.saldo for cobranca in self.atencao), Decimal("0")))
        mensalidades = [cobranca for cobranca in self.atencao if cobranca.e_mensalidade]
        if not mensalidades:
            if len(self.atencao) == 1:
                return f"{total} da sessão de {self.atencao[0].vencimento:%d/%m}"
            return f"{total} de {len(self.atencao)} sessões"
        dias = mensalidades[0].dias_para_vencer(self.hoje)
        quando = "hoje" if dias == 0 else "amanhã" if dias == 1 else f"em {dias} dias"
        return f"{total} vence {quando}"


def _recorrencia_vigente(recorrencias, hoje: date) -> Recorrencia | None:
    """A regra que vale hoje. `ordering` já traz da mais nova para a mais velha, então a primeira que serve vence."""
    for regra in recorrencias:
        if regra.inicio <= hoje and (regra.fim is None or regra.fim > hoje):
            return regra
    return None


def fichas(pacientes, hoje: date | None = None) -> list[Ficha]:
    """Uma ficha por paciente, na ordem em que os pacientes vieram."""
    hoje = hoje or timezone.localdate()
    pacientes = list(pacientes)
    if not pacientes:
        return []

    # --- de quem é cada caso: uma consulta para todos ------------------------------------------------------------
    casos = (Caso.objects.filter(participacoes__paciente__in=pacientes)
             .prefetch_related("participacoes", "recorrencias").distinct())
    caso_do_paciente: dict[int, Caso] = {}
    for caso in casos:
        for participacao in caso.participacoes.all():
            caso_do_paciente.setdefault(participacao.paciente_id, caso)

    # --- o que cada um deve: uma carga só, e não uma por paciente ------------------------------------------------
    vencido_por_caso: dict[int, Decimal] = {}
    a_receber_por_caso: dict[int, Decimal] = {}
    vencimento_por_caso: dict[int, date] = {}
    atraso_por_caso: dict[int, int] = {}
    atencao_por_caso: dict[int, list] = {}
    # A lista vem ordenada por vencimento: a primeira a chegar é a mais antiga (atraso) ou a mais próxima (prazo).
    for cobranca in financeiro.cobrancas_em_aberto(hoje):
        chave = cobranca.caso.pk
        if cobranca.vencida(hoje):
            vencido_por_caso[chave] = vencido_por_caso.get(chave, Decimal("0")) + cobranca.saldo
            atraso_por_caso.setdefault(chave, cobranca.dias_de_atraso(hoje))
        elif _em_atencao(cobranca, hoje):
            atencao_por_caso.setdefault(chave, []).append(cobranca)
        else:
            a_receber_por_caso[chave] = a_receber_por_caso.get(chave, Decimal("0")) + cobranca.saldo
            vencimento_por_caso.setdefault(chave, cobranca.vencimento)

    # A presença do cartão é a da ficha, nos mesmos dois recortes: duas consultas agrupadas para todos.
    from indicadores.estatisticas import presenca_por_paciente
    from indicadores.periodo import Periodo

    ids = [paciente.pk for paciente in pacientes]
    presenca_do_mes = presenca_por_paciente(ids, Periodo(hoje.year, hoje.month))
    presenca_total = presenca_por_paciente(ids)

    resultado = []
    for paciente in pacientes:
        caso = caso_do_paciente.get(paciente.pk)
        regra = _recorrencia_vigente(caso.recorrencias.all(), hoje) if caso else None
        resultado.append(Ficha(
            paciente=paciente,
            frequencia=regra.get_frequencia_display().lower() if regra else AVULSO,
            dia_semana=regra.dia_semana if regra else None,
            hora=regra.hora if regra else None,
            em_aberto=vencido_por_caso.get(caso.pk, Decimal("0")) if caso else Decimal("0"),
            presenca_mes=presenca_do_mes.get(paciente.pk),
            presenca_total=presenca_total.get(paciente.pk),
            a_receber=a_receber_por_caso.get(caso.pk, Decimal("0")) if caso else Decimal("0"),
            proximo_vencimento=vencimento_por_caso.get(caso.pk) if caso else None,
            dias_de_atraso=atraso_por_caso.get(caso.pk, 0) if caso else 0,
            atencao=tuple(atencao_por_caso.get(caso.pk, ())) if caso else (),
            hoje=hoje,
        ))
    return resultado


def _em_atencao(cobranca, hoje: date) -> bool:
    """A mensalidade que vence em até três dias, hoje incluído. A sessão pendente está sempre: ela só fica
    pendente nos três dias de folga depois de acontecer (ADR-123), e é justamente a janela antes do atraso."""
    if cobranca.e_mensalidade:
        return cobranca.vencimento - hoje <= JANELA_DE_ATENCAO
    return True
