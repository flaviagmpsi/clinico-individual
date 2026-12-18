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
from atendimentos.servicos import _DESDE_SEMPRE  # o mesmo "desde sempre" das pendências: a leitura tem de cobri-las
from atendimentos.servicos import (agendadas_vencidas, sessoes_pendentes, sessoes_previstas,
                                   sessoes_remarcadas, so_no_destino)
from financeiro.despesas import Fluxo, fluxo_de_caixa, previsto_por_mes
from financeiro.receitas_externas import recebimentos_pendentes
from financeiro.servicos import (carregar, cobrancas_em_aberto, recibos_pendentes,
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
        # A sessão marcada antes da hora (AGENDADA, "prevista") está gravada mas não foi cadastrada: falta dizer como
        # foi. Contá-la como cadastrada mostrava "Corrigir" no lugar de "Cadastrar sessão", e sem a situação não nasce
        # o prontuário (relato da Flávia, 2026-12-17).
        return self.consulta is not None and self.consulta.estado != Consulta.Estado.AGENDADA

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
    receita: Fluxo | None = None


def _itens_de_hoje(agora: datetime, hoje: date, esperadas: list) -> list[ItemDoDia]:
    """As sessões de hoje: as cadastradas, as previstas pela frequência e as remarcadas para cá.

    `esperadas` são as previstas e as remarcadas já lidas por `montar_painel`; aqui só se escolhem as de hoje."""
    itens = []
    cadastradas = (
        Consulta.objects.filter(inicio__gte=_meia_noite(hoje), inicio__lt=_meia_noite(hoje + timedelta(days=1)))
        .select_related("caso").prefetch_related("caso__pacientes")
    )
    for consulta in cadastradas:
        if so_no_destino(consulta):  # ADR-158: a remarcada aparece só no horário novo, como na aba Agenda
            continue
        if consulta.estado == Consulta.Estado.AGENDADA:
            situacao = "a cadastrar" if consulta.inicio <= agora else "prevista"
        else:
            situacao = consulta.get_estado_display()
        itens.append(ItemDoDia(inicio=consulta.inicio, caso=consulta.caso, modalidade=consulta.modalidade,
                               situacao=situacao, consulta=consulta))
    for sessao in (sessao for sessao in esperadas if sessao.data == hoje):
        itens.append(ItemDoDia(inicio=sessao.inicio, caso=sessao.caso, modalidade=sessao.modalidade,
                               situacao="a cadastrar" if sessao.pendente(agora) else "prevista", espera=sessao))
    return sorted(itens, key=lambda item: item.inicio)


def montar_painel(agora: datetime | None = None) -> Painel:
    agora = agora or timezone.now()
    hoje = timezone.localdate(agora)
    inicio, fim = date(hoje.year, hoje.month, 1), ultimo_dia(hoje.year, hoje.month)

    # Uma leitura de cada coisa para a tela inteira (Etapa 8 da rodada de UX): o Painel pedia o financeiro duas vezes
    # e a previsão quatro, e cada pedido a mais é uma ida ao Neon. As contas são as mesmas; só mudou quem lê.
    # - O financeiro, desde sempre até o fim do mês: a receita do mês recorta o mês, as cobranças em aberto vão até hoje.
    # - A previsão e as remarcações, desde sempre até o fim do mês: recortadas por data para as pendências (até
    #   agora), as sessões de hoje e o que falta no mês.
    carga = carregar(_DESDE_SEMPRE, fim)
    previstas = sessoes_previstas(_DESDE_SEMPRE, fim)
    esperadas = previstas + sessoes_remarcadas(_DESDE_SEMPRE, fim)
    previstas_do_resto_do_mes = [sessao for sessao in previstas if sessao.data >= hoje]
    # Só as futuras: a que passou sem cadastro é pendência, não previsão (ADR-061).
    futuras = [sessao for sessao in previstas_do_resto_do_mes if not sessao.pendente(agora)]

    # As avulsas marcadas antes da hora (AGENDADA) até o fim do mês, numa leitura só: as que passaram são pendência
    # (antes de hoje; a de hoje mora em "Hoje", ADR-072), as que vêm contam como previstas no que falta e no Total do
    # mês (ADR-142). Antes o Painel as lia só para a pendência, e sem cortar hoje: a de hoje aparecia duas vezes.
    marcadas = agendadas_vencidas(_meia_noite(fim + timedelta(days=1)))
    marcadas_futuras = [c for c in marcadas if c.inicio > agora]

    feitas = Consulta.objects.filter(
        estado=Consulta.Estado.REALIZADA,
        inicio__gte=_meia_noite(inicio), inicio__lt=_meia_noite(fim + timedelta(days=1))).count()

    # ADR-136: o "quanto ganhei no mês" é completo — clínica mais os ganhos de fora (supervisão, ONG, CLT). É a
    # mesma conta do Fluxo de caixa e da aba Receitas: um total do mês só no sistema (rodada de UX de 2026-12-13).
    previstos = previsto_por_mes(hoje, fim, agora, carga, sessoes=previstas_do_resto_do_mes,
                                 marcadas=marcadas_futuras)
    receita = fluxo_de_caixa(hoje.year, hoje.month, agora, carga=carga, previstos=previstos)

    resumo = Resumo(
        sessoes_feitas=feitas,
        sessoes_faltam=len(futuras) + len(marcadas_futuras),
        recebido=receita.recebidas_total,
        a_receber=receita.a_receber_total,
        pacientes_ativos=pacientes_ativos().count(),
    )
    # Uma leitura só para as duas listas: `cobrancas_em_aberto` percorre todos os meses de uma vez (ADR-086),
    # e pedir vencidas e a receber em chamadas separadas leria o banco duas vezes pela mesma resposta.
    abertas = cobrancas_em_aberto(hoje, carga=carga)
    pendencias = Pendencias(
        sessoes=[s for s in sessoes_pendentes(agora, esperadas=esperadas)
                 if timezone.localtime(s.inicio).date() < hoje],
        pagamentos=[c for c in abertas if c.vencida(hoje)],
        prontuarios=prontuarios_pendentes(),
        pendentes=[c for c in abertas if c.pendente(hoje)],
        recibos=recibos_pendentes(),
        ganhos_externos=recebimentos_pendentes(hoje),
        agendadas=[c for c in marcadas if timezone.localtime(c.inicio).date() < hoje],
    )
    return Painel(hoje=hoje, mes=inicio, resumo=resumo, hoje_itens=_itens_de_hoje(agora, hoje, esperadas),
                  pendencias=pendencias, receita=receita)
