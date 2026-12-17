"""Dois silêncios que pareciam defeito (Alice, 2026-12-04).

1. O resumo semanal de pendências não saía quando a semana estava em dia — e quem o ligou não recebia nada. Agora
   sai no dia e na hora configurados, mesmo com zero (RF14).
2. O lembrete de sessão ligado para um paciente sem frequência nem sessão marcada nunca sai: o sistema não sabe
   quando é a sessão. A tela de WhatsApp do paciente agora diz isso.
"""

from datetime import datetime, time, timedelta

from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from agenda.models import Recorrencia
from atendimentos.servicos import cadastrar_avulsa, definir_frequencia
from contas.models import Psicologo
from core import contexto
from lembretes.models import LembreteEnviado
from pacientes.models import Paciente
from pacientes.servicos import cadastrar_paciente

SENHA = "senha-de-teste-123"
SEGREDO = "segredo-do-cron"


@override_settings(WHATSAPP_CRON_SEGREDO=SEGREDO, WHATSAPP_SIMULADO=True)
class ResumoSemanal(TransactionTestCase):
    def setUp(self):
        agora = timezone.localtime()
        # O resumo é de hoje, a partir de meia-noite: o disparo de agora já está "na hora".
        self.ana = Psicologo.objects.create_user(
            email="ana.resumo@exemplo.com", password=SENHA, nome_completo="Ana Ribeiro", cpf="11111111111",
            telefone="31988887777", crp_regiao="04", crp_numero="515151", whatsapp_ligado=True,
            whatsapp_pendencias_semana=True, whatsapp_pendencias_dia=agora.weekday(),
            whatsapp_pendencias_hora=time(0, 0))

    def disparar(self):
        resposta = self.client.post(reverse("lembretes_disparar"), HTTP_X_CRON_SEGREDO=SEGREDO)
        self.assertEqual(resposta.status_code, 200, resposta.content)
        return resposta.json()["pendencias_da_semana"]

    def test_semana_em_dia_tambem_recebe_o_resumo(self):
        with self.assertLogs("lembretes.whatsapp", level="INFO") as logs:
            self.assertEqual(self.disparar(), 1)
        # Zero prontuários e zero cobranças: a mensagem sai com os dois zeros.
        self.assertTrue(any("pendencias_da_semana" in linha and "0, 0]" in linha for linha in logs.output))
        self.assertEqual(self.disparar(), 0)  # uma vez por semana
        with contexto.como(self.ana.pk):
            self.assertEqual(LembreteEnviado.objects.filter(assunto__startswith="pendencias:").count(), 1)

    def test_em_outro_dia_da_semana_nao_sai(self):
        self.ana.whatsapp_pendencias_dia = (timezone.localdate().weekday() + 1) % 7
        with contexto.como(self.ana.pk):
            self.ana.save()
        self.assertEqual(self.disparar(), 0)

    def test_resumo_desligado_nao_sai(self):
        self.ana.whatsapp_pendencias_semana = False
        with contexto.como(self.ana.pk):
            self.ana.save()
        self.assertEqual(self.disparar(), 0)


class AvisoDePacienteSemHorario(TransactionTestCase):
    AVISO = "frequência nem sessão marcada na agenda"

    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email="ana.aviso@exemplo.com", password=SENHA, nome_completo="Ana Ribeiro", cpf="11111111111",
            telefone="31988887777", crp_regiao="04", crp_numero="525252")
        with contexto.como(self.ana.pk):
            self.caso = cadastrar_paciente(Paciente(nome="Lia Prado", telefone="31999990003"))
            self.paciente = self.caso.pacientes.first()
            self.paciente.whatsapp_lembrete_sessao = True
            self.paciente.whatsapp_consentimento_em = timezone.localdate()
            self.paciente.save()
        self.assertTrue(self.client.login(username=self.ana.email, password=SENHA))
        self.rota = reverse("pacientes:whatsapp", args=[self.paciente.pk])

    def test_sem_frequencia_nem_sessao_marcada_avisa(self):
        self.assertContains(self.client.get(self.rota), self.AVISO)

    def test_com_frequencia_nao_avisa(self):
        hoje = timezone.localdate()
        with contexto.como(self.ana.pk):
            definir_frequencia(self.caso, frequencia=Recorrencia.Frequencia.SEMANAL, dia_semana=hoje.weekday(),
                               hora=time(10), a_partir_de=hoje)
        self.assertNotContains(self.client.get(self.rota), self.AVISO)

    def test_com_sessao_marcada_nao_avisa(self):
        amanha = timezone.make_aware(datetime.combine(timezone.localdate() + timedelta(days=1), time(10)))
        with contexto.como(self.ana.pk):
            cadastrar_avulsa(self.caso, estado="AGENDADA", inicio=amanha, cobrada=False)
        self.assertNotContains(self.client.get(self.rota), self.AVISO)

    def test_com_lembrete_desligado_nao_avisa(self):
        with contexto.como(self.ana.pk):
            self.paciente.whatsapp_lembrete_sessao = False
            self.paciente.save()
        self.assertNotContains(self.client.get(self.rota), self.AVISO)
