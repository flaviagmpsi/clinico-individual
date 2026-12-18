"""O resumo da agenda do dia se reorganiza com a remarcação (Flávia, 2026-12-08).

Remarcada **antes** de o resumo sair, a mensagem traz a agenda como ela vai acontecer: o horário original sai, o
novo entra (se for hoje), e a contagem acompanha. A sessão que não vai acontecer — remarcada sem data nova ou
cancelada — não conta. Remarcada **depois** de o resumo sair, nada é reenviado: o resumo é um por dia.

As horas são fixas no dia de hoje; o resumo leva o dia inteiro, inclusive o que já passou, então elas não dependem
do relógio. O resumo está marcado para meia-noite, para qualquer disparo de hoje já estar "na hora".
"""

import logging
from datetime import datetime, time, timedelta

from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from agenda.models import Recorrencia
from atendimentos.models import Consulta
from atendimentos.servicos import alterar_situacao, cadastrar_avulsa, cadastrar_prevista, definir_frequencia
from contas.models import Psicologo
from core import contexto
from pacientes.models import Paciente
from pacientes.servicos import cadastrar_paciente

E = Consulta.Estado
SEGREDO = "segredo-do-cron"


def _hoje_as(hora: int, minuto: int = 0, dias: int = 0) -> datetime:
    return timezone.make_aware(datetime.combine(timezone.localdate() + timedelta(days=dias), time(hora, minuto)))


@override_settings(WHATSAPP_CRON_SEGREDO=SEGREDO, WHATSAPP_SIMULADO=True)
class ResumoDaAgendaComRemarcacao(TransactionTestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email="ana.agenda@exemplo.com", password="senha-de-teste-123", nome_completo="Ana Ribeiro",
            cpf="11111111111", telefone="31988887777", crp_regiao="04", crp_numero="545454", whatsapp_ligado=True,
            whatsapp_agenda_manha=True, whatsapp_agenda_manha_hora=time(0, 0))
        with contexto.como(self.ana.pk):
            self.caso = cadastrar_paciente(Paciente(nome="Lia Prado"))
            self.outro = cadastrar_paciente(Paciente(nome="Rui Matos"))

    def resumo(self):
        """Dispara e devolve o que o resumo levaria (contagem e horários), ou None se não saiu."""
        with self.assertLogs("lembretes.whatsapp", level="INFO") as logs:
            resposta = self.client.post(reverse("lembretes_disparar"), HTTP_X_CRON_SEGREDO=SEGREDO)
            # assertLogs exige ao menos uma linha; o "nada a enviar" não registra nada.
            logging.getLogger("lembretes.whatsapp").info("fim do disparo")
        self.assertEqual(resposta.status_code, 200, resposta.content)
        linhas = [linha for linha in logs.output if "resumo_da_agenda" in linha]
        return linhas[0].split(" com ", 1)[1] if linhas else None

    def frequencia(self, caso, hora):
        hoje = timezone.localdate()
        with contexto.como(self.ana.pk):
            definir_frequencia(caso, frequencia=Recorrencia.Frequencia.SEMANAL, dia_semana=hoje.weekday(),
                               hora=time(hora), a_partir_de=hoje)
            return caso.regra_aberta()

    def marcar(self, caso, inicio):
        with contexto.como(self.ana.pk):
            # Marcada na véspera: a sessão de hoje pode já ter passado quando o teste roda, e prevista só se
            # grava antes do horário (ADR-168).
            return cadastrar_avulsa(caso, estado=E.AGENDADA, inicio=inicio, cobrada=False,
                                    agora=inicio - timedelta(days=1))

    def test_remarcada_dentro_do_dia_troca_o_horario(self):
        regra = self.frequencia(self.caso, 10)
        self.marcar(self.outro, _hoje_as(14))
        with contexto.como(self.ana.pk):
            cadastrar_prevista(regra, timezone.localdate(), estado=E.REMARCADA, cobrada=False,
                               remarcada_para=_hoje_as(16))
        self.assertEqual(self.resumo(), "['Ana', '2 sessões', '14:00 e 16:00']")

    def test_remarcada_para_outro_dia_sai_do_resumo(self):
        regra = self.frequencia(self.caso, 10)
        self.marcar(self.outro, _hoje_as(14))
        with contexto.como(self.ana.pk):
            cadastrar_prevista(regra, timezone.localdate(), estado=E.REMARCADA, cobrada=False,
                               remarcada_para=_hoje_as(10, dias=2))
        self.assertEqual(self.resumo(), "['Ana', '1 sessão', '14:00']")

    def test_remarcada_de_outro_dia_para_hoje_entra_no_resumo(self):
        original = self.marcar(self.caso, _hoje_as(10, dias=2))
        with contexto.como(self.ana.pk):
            alterar_situacao(original, E.REMARCADA, cobrada=False, remarcada_para=_hoje_as(9, 30))
        self.marcar(self.outro, _hoje_as(14))
        self.assertEqual(self.resumo(), "['Ana', '2 sessões', '09:30 e 14:00']")

    def test_avulsa_marcada_remarcada_troca_o_horario(self):
        consulta = self.marcar(self.caso, _hoje_as(10))
        with contexto.como(self.ana.pk):
            alterar_situacao(consulta, E.REMARCADA, cobrada=False, remarcada_para=_hoje_as(18))
        self.assertEqual(self.resumo(), "['Ana', '1 sessão', '18:00']")

    def test_remarcada_sem_data_nova_nao_conta(self):
        regra = self.frequencia(self.caso, 10)
        self.marcar(self.outro, _hoje_as(14))
        with contexto.como(self.ana.pk):
            cadastrar_prevista(regra, timezone.localdate(), estado=E.REMARCADA, cobrada=False)
        self.assertEqual(self.resumo(), "['Ana', '1 sessão', '14:00']")

    def test_cancelada_nao_conta(self):
        consulta = self.marcar(self.caso, _hoje_as(10))
        self.marcar(self.outro, _hoje_as(14))
        with contexto.como(self.ana.pk):
            alterar_situacao(consulta, E.CANCELADA_PROFISSIONAL, cobrada=False)
        self.assertEqual(self.resumo(), "['Ana', '1 sessão', '14:00']")

    def test_dia_que_ficou_vazio_nao_manda_resumo(self):
        consulta = self.marcar(self.caso, _hoje_as(10))
        with contexto.como(self.ana.pk):
            alterar_situacao(consulta, E.REMARCADA, cobrada=False, remarcada_para=_hoje_as(10, dias=3))
        self.assertIsNone(self.resumo())

    def test_remarcada_depois_do_resumo_nao_reenvia(self):
        consulta = self.marcar(self.caso, _hoje_as(10))
        self.assertEqual(self.resumo(), "['Ana', '1 sessão', '10:00']")
        with contexto.como(self.ana.pk):
            alterar_situacao(consulta, E.REMARCADA, cobrada=False, remarcada_para=_hoje_as(16))
        self.assertIsNone(self.resumo())
