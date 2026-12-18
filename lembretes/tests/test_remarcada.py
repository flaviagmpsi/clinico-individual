"""O lembrete passa da sessão original para a remarcada (ADR-068, ADR-144; Flávia, 2026-12-04).

Pedido dela: "o lembrete da sessão remarcada [tem de passar] da sessão original pra nova sessão remarcada". Quatro
garantias, uma por classe de teste:
1. a original não recebe lembrete depois de remarcada — a da frequência e a avulsa marcada;
2. a nova recebe, mesmo que o lembrete da original já tenha saído, inclusive no mesmo dia;
3. remarcada com menos antecedência que a configurada recebe no próximo disparo, se ainda não começou;
4. remarcada de remarcada: só o último horário recebe.

As horas são relativas a agora, porque o cadastro da consulta confere datas contra o relógio de verdade. A
antecedência é de 4h: uma sessão comum entra na janela quando começa entre 3h e 4h daqui (a margem do cron é 1h);
uma remarcada, a qualquer momento até começar.
"""

from datetime import datetime, timedelta

from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from agenda.models import Recorrencia
from atendimentos.models import Consulta
from atendimentos.servicos import alterar_situacao, cadastrar_avulsa, cadastrar_prevista, definir_frequencia
from contas.models import Psicologo
from core import contexto
from lembretes.models import LembreteEnviado
from pacientes.models import Paciente
from pacientes.servicos import cadastrar_paciente

E = Consulta.Estado
SEGREDO = "segredo-do-cron"


def _em(horas: float, minutos: int = 0) -> datetime:
    """Um horário daqui a tanto, sem segundos (a consulta e a frequência guardam hora e minuto)."""
    return (timezone.localtime() + timedelta(hours=horas, minutes=minutos)).replace(second=0, microsecond=0)


def _chave(paciente, inicio: datetime) -> str:
    return f"sessao:{paciente.pk}:{timezone.localtime(inicio).strftime('%Y%m%d%H%M')}"


@override_settings(WHATSAPP_CRON_SEGREDO=SEGREDO, WHATSAPP_SIMULADO=True)
class Base(TransactionTestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email="ana.remarcada@exemplo.com", password="senha-de-teste-123", nome_completo="Ana Ribeiro",
            cpf="11111111111", telefone="31988887777", crp_regiao="04", crp_numero="414141", whatsapp_ligado=True)
        with contexto.como(self.ana.pk):
            self.caso = cadastrar_paciente(Paciente(nome="Lia Prado", telefone="31999990003"))
            self.paciente = self.caso.pacientes.first()
            self.paciente.whatsapp_lembrete_sessao = True
            self.paciente.whatsapp_consentimento_em = timezone.localdate()
            self.paciente.whatsapp_antecedencia_horas = 4
            self.paciente.save()

    def disparar(self) -> int:
        resposta = self.client.post(reverse("lembretes_disparar"), HTTP_X_CRON_SEGREDO=SEGREDO)
        self.assertEqual(resposta.status_code, 200, resposta.content)
        return resposta.json()["lembrete_compromisso"]

    def chaves(self) -> set:
        with contexto.como(self.ana.pk):
            return set(LembreteEnviado.objects.filter(assunto__startswith="sessao:").values_list("assunto", flat=True))

    def marcar(self, inicio) -> Consulta:
        with contexto.como(self.ana.pk):
            # Marcada na véspera: prevista só se grava antes do horário (ADR-168), e a hora do teste varia.
            return cadastrar_avulsa(self.caso, estado=E.AGENDADA, inicio=inicio, cobrada=False,
                                    agora=inicio - timedelta(days=1))

    def remarcar(self, consulta, para) -> Consulta:
        with contexto.como(self.ana.pk):
            return alterar_situacao(consulta, E.REMARCADA, cobrada=False, remarcada_para=para)


class AOriginalNaoRecebe(Base):
    """1. Original e nova estão as duas "na hora do lembrete": só a nova pode sair."""

    def test_sessao_da_frequencia_remarcada(self):
        original = _em(3, 30)
        nova = _em(1)
        with contexto.como(self.ana.pk):
            definir_frequencia(self.caso, frequencia=Recorrencia.Frequencia.SEMANAL,
                               dia_semana=original.weekday(), hora=original.time(), a_partir_de=original.date())
            cadastrar_prevista(self.caso.regra_aberta(), original.date(), estado=E.REMARCADA, cobrada=False,
                               remarcada_para=nova)

        self.assertEqual(self.disparar(), 1)
        self.assertEqual(self.chaves(), {_chave(self.paciente, nova)})

    def test_avulsa_marcada_que_virou_remarcada(self):
        original = _em(3, 30)
        nova = _em(1)
        self.remarcar(self.marcar(original), nova)

        self.assertEqual(self.disparar(), 1)
        self.assertEqual(self.chaves(), {_chave(self.paciente, nova)})


class ANovaRecebeMesmoComAOriginalJaAvisada(Base):
    """2. A chave de "um por sessão" leva o dia e a hora: a original já avisada não bloqueia a nova."""

    def test_no_mesmo_dia(self):
        original = _em(3, 30)
        consulta = self.marcar(original)
        self.assertEqual(self.disparar(), 1)  # o lembrete da original sai na hora dela

        nova = _em(1)  # remarcada para mais cedo, no mesmo dia (salvo perto da meia-noite)
        self.remarcar(consulta, nova)
        self.assertEqual(self.disparar(), 1)
        self.assertEqual(self.chaves(), {_chave(self.paciente, original), _chave(self.paciente, nova)})
        self.assertEqual(self.disparar(), 0)  # e uma vez só

    def test_em_outro_dia(self):
        original = _em(3, 30)
        consulta = self.marcar(original)
        self.assertEqual(self.disparar(), 1)

        nova = _em(26)  # amanhã: fora da janela de 4h, ainda não sai
        self.remarcar(consulta, nova)
        self.assertEqual(self.disparar(), 0)
        self.assertNotIn(_chave(self.paciente, nova), self.chaves())


class RemarcadaEmCimaDaHora(Base):
    """3. A janela da remarcada vai até a sessão começar (exceção ao RF09, só para ela)."""

    def test_remarcada_com_menos_antecedencia_sai_no_proximo_disparo(self):
        # Antecedência de 4h e a sessão nova daqui a 1h: a hora do lembrete passou há 3h, antes de a remarcação
        # existir. Pela regra comum (margem de 1h) ela ficaria sem lembrete.
        consulta = self.marcar(_em(48))
        nova = _em(1)
        self.remarcar(consulta, nova)
        self.assertEqual(self.disparar(), 1)
        self.assertEqual(self.chaves(), {_chave(self.paciente, nova)})

    def test_a_sessao_comum_continua_sem_retroativo(self):
        # A exceção é só da remarcada: a avulsa marcada em cima da hora segue o RF09.
        self.marcar(_em(1))
        self.assertEqual(self.disparar(), 0)

    def test_remarcada_que_ja_comecou_nao_recebe(self):
        consulta = self.marcar(_em(48))
        self.remarcar(consulta, _em(0, -10))
        self.assertEqual(self.disparar(), 0)


class RemarcadaDeRemarcada(Base):
    """4. Só o último horário recebe — os do meio estão "na hora" e mesmo assim não podem sair."""

    def test_mudando_a_data_da_remarcacao(self):
        consulta = self.remarcar(self.marcar(_em(48)), _em(1))
        ultima = _em(2, 30)
        self.remarcar(consulta, ultima)

        self.assertEqual(self.disparar(), 1)
        self.assertEqual(self.chaves(), {_chave(self.paciente, ultima)})

    def test_remarcando_a_sessao_nova(self):
        # A sessão nova é cadastrada, ela própria, como remarcada para outro horário.
        meio = _em(1)
        self.remarcar(self.marcar(_em(48)), meio)
        ultima = _em(2, 30)
        with contexto.como(self.ana.pk):
            cadastrar_avulsa(self.caso, estado=E.REMARCADA, inicio=meio, cobrada=False, remarcada_para=ultima)

        self.assertEqual(self.disparar(), 1)
        self.assertEqual(self.chaves(), {_chave(self.paciente, ultima)})
