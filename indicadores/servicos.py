"""O painel (ADR-027, ADR-061, ADR-069, ADR-072): a agenda de hoje, as pendências e os números do mês.

O painel responde **"o que eu faço agora"** — e só isso. Três coisas, cada uma num lugar só (ADR-072):

- as **sessões de hoje**, em ordem de horário;
- as **pendências** — sessão que passou sem cadastro, pagamento vencido, prontuário por escrever;
- o **resumo do mês** — sessões, receita, pacientes ativos.

"Dias sem sessão" não existe mais (ADR-072): com a sessão sempre cadastrada, esse número já é a própria agenda.

Tudo é derivado — de consultas, frequências, condições de cobrança e pagamentos. Nada aqui grava.
`indicadores` depende de todos os apps, e nenhum depende dele (regra 2 de dependência).
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.utils import timezone

from atendimentos.models import Consulta
from atendimentos.servicos import (agendadas_vencidas, sessoes_pendentes, sessoes_previstas,
                                   sessoes_remarcadas, so_no_destino)
from financeiro.despesas import previsto_por_mes
from financeiro.receitas_externas import receitas_do_mes, recebimentos_pendentes
from financeiro.servicos import (carregar, cobrancas_do_mes, cobrancas_em_aberto, recibos_pendentes,
                                 ultimo_dia)
from pacientes.models import Paciente
from pacientes.servicos import pacientes_ativos
from prontuarios.servicos import prontuarios_pendentes


def _meia_noite(dia: date) -> datetime:
    return timezone.make_aware(datetime.combine(dia, time.min))


@dataclass
class Resumo:
    sessoes_feitas: int
    sessoes_faltam: int
    recebido: Decimal
    a_receber: Decimal
    pacientes_ativos: int


@dataclass
class ItemDoDia:
    """Uma sessão de hoje: a que já foi cadastrada, a que a frequência prevê, a que foi remarcada para cá.

    Só a agenda do dia. Os avisos moram no bloco de pendências, uma vez cada (ADR-072).
    """

    inicio: datetime
    caso: object
    modalidade: str
    situacao: str
    consulta: Consulta | None = None
    espera: object | None = None

    @property
    def cadastrada(self) -> bool:
        return self.consulta is not None

    @property
    def online(self) -> bool:
        return self.modalidade == Paciente.Modalidade.ONLINE


@dataclass
class Pendencias:
    """Tudo o que espera o psicólogo, num bloco só (ADR-072).

    `sessoes` são as de **dias anteriores**: a de hoje que já passou aparece na agenda do dia como
    "a cadastrar", e repeti-la aqui seria o ruído que a ADR-072 tira.

    `vencidos` são os pagamentos que passaram da data — alerta. `pendentes` são os que existem e ainda têm
    prazo: decisão do usuário (rodada 80) de que a mensalidade do mês entra no painel no dia 1º, porque o
    paciente tem até o vencimento para pagá-la. Separados porque não pedem a mesma coisa: um é cobrar, o outro
    é aguardar. Os nomes são os dele (ADR-121).
    """

    sessoes: list
    pagamentos: list  # os vencidos — o nome do campo fica por compatibilidade com quem já o lê
    prontuarios: list
    pendentes: list = field(default_factory=list)
    recibos: list = field(default_factory=list)  # pagamentos com recibo a emitir (ADR-132)
    ganhos_externos: list = field(default_factory=list)  # receitas fora da clínica a receber (ADR-136)
    agendadas: list = field(default_factory=list)  # sessões agendadas que já passaram sem atualização (ADR-139)

    @property
    def total(self) -> int:
        return (len(self.sessoes) + len(self.pagamentos) + len(self.prontuarios)
                + len(self.pendentes) + len(self.recibos) + len(self.ganhos_externos)
                + len(self.agendadas))


@dataclass
class Painel:
    hoje: date
    mes: date
    resumo: Resumo
    hoje_itens: list
    pendencias: Pendencias


def _itens_de_hoje(agora: datetime, hoje: date) -> list[ItemDoDia]:
    """As sessões de hoje: as cadastradas, as previstas pela frequência e as remarcadas para cá."""
    itens = []
    cadastradas = (
        Consulta.objects.filter(inicio__gte=_meia_noite(hoje), inicio__lt=_meia_noite(hoje + timedelta(days=1)))
        .select_related("caso").prefetch_related("caso__pacientes")
    )
    for consulta in cadastradas:
        if so_no_destino(consulta):  # ADR-158: a remarcada aparece só no horário novo, como na aba Agenda
            continue
        itens.append(ItemDoDia(inicio=consulta.inicio, caso=consulta.caso, modalidade=consulta.modalidade,
                               situacao=consulta.get_estado_display(), consulta=consulta))
    for sessao in sessoes_previstas(hoje, hoje) + sessoes_remarcadas(hoje, hoje):
        itens.append(ItemDoDia(inicio=sessao.inicio, caso=sessao.caso, modalidade=sessao.modalidade,
                               situacao="a cadastrar" if sessao.pendente(agora) else "prevista", espera=sessao))
    return sorted(itens, key=lambda item: item.inicio)


def montar_painel(agora: datetime | None = None) -> Painel:
    agora = agora or timezone.now()
    hoje = timezone.localdate(agora)
    inicio, fim = date(hoje.year, hoje.month, 1), ultimo_dia(hoje.year, hoje.month)

    # Uma carga só para o mês (ADR-086): as cobranças e a previsão leem dela, e não do banco a cada item.
    carga = carregar(inicio, fim)
    cobrancas = cobrancas_do_mes(hoje.year, hoje.month, carga=carga)
    # Só as futuras: a que passou sem cadastro é pendência, não previsão (ADR-061).
    futuras = [sessao for sessao in sessoes_previstas(hoje, fim) if not sessao.pendente(agora)]
    previsto_por_sessao = previsto_por_mes(hoje, fim, agora, carga).get(inicio, Decimal("0"))

    feitas = Consulta.objects.filter(
        estado=Consulta.Estado.REALIZADA,
        inicio__gte=_meia_noite(inicio), inicio__lt=_meia_noite(fim + timedelta(days=1))).count()

    # ADR-136: o "quanto ganhei no mês" é completo — clínica mais os ganhos de fora (supervisão, ONG, CLT).
    ganhos = receitas_do_mes(hoje.year, hoje.month)
    recebido_externo = sum((o.valor for o in ganhos if o.recebida), Decimal("0"))
    a_receber_externo = sum((o.valor for o in ganhos if not o.recebida), Decimal("0"))

    resumo = Resumo(
        sessoes_feitas=feitas,
        sessoes_faltam=len(futuras),
        recebido=sum((cobranca.pago for cobranca in cobrancas), Decimal("0")) + recebido_externo,
        a_receber=sum((cobranca.saldo for cobranca in cobrancas), Decimal("0")) + previsto_por_sessao
                  + a_receber_externo,
        pacientes_ativos=pacientes_ativos().count(),
    )
    # Uma leitura só para as duas listas: `cobrancas_em_aberto` percorre todos os meses de uma vez (ADR-086),
    # e pedir vencidas e a receber em chamadas separadas leria o banco duas vezes pela mesma resposta.
    abertas = cobrancas_em_aberto(hoje)
    pendencias = Pendencias(
        sessoes=[s for s in sessoes_pendentes(agora) if timezone.localtime(s.inicio).date() < hoje],
        pagamentos=[c for c in abertas if c.vencida(hoje)],
        prontuarios=prontuarios_pendentes(),
        pendentes=[c for c in abertas if c.pendente(hoje)],
        recibos=recibos_pendentes(),
        ganhos_externos=recebimentos_pendentes(hoje),
        agendadas=agendadas_vencidas(agora),
    )
    return Painel(hoje=hoje, mes=inicio, resumo=resumo, hoje_itens=_itens_de_hoje(agora, hoje),
                  pendencias=pendencias)
