"""A agenda de hoje: as sessões do dia como elas vão acontecer.

Mora aqui, e não no `indicadores`, porque dois lugares leem a mesma resposta: o bloco "Hoje" do Painel e o resumo
da agenda que sai por WhatsApp de manhã. O `indicadores` só lê, e ninguém depende dele (`claude.md` §4); quando o
lembrete pedia a conta ao Painel, mudar um bloco do Painel podia mudar a mensagem sem ninguém perceber (ADR-168).
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.utils import timezone

from atendimentos.models import Consulta
from atendimentos.servicos import sessoes_previstas, sessoes_remarcadas, so_no_destino
from pacientes.models import Paciente


def _meia_noite(dia: date) -> datetime:
    return timezone.make_aware(datetime.combine(dia, time.min))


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


def sessoes_de_hoje(agora: datetime | None = None, *, esperadas: list | None = None) -> list[ItemDoDia]:
    """As sessões de hoje: as cadastradas, as previstas pela frequência e as remarcadas para cá.

    `esperadas` são as previstas e as remarcadas que quem chama já leu (o Painel lê desde sempre até o fim do mês, uma
    vez para a tela inteira); sem elas, lê só as de hoje. Daqui só se escolhem as de hoje."""
    agora = agora or timezone.now()
    hoje = timezone.localdate(agora)
    if esperadas is None:
        esperadas = sessoes_previstas(hoje, hoje) + sessoes_remarcadas(hoje, hoje)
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
