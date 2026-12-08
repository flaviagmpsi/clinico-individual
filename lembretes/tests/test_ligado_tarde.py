"""Lembrete ligado depois da hora do aviso (Flávia, 2026-12-08: "Sim, mandar").

A Alice ligou o lembrete de várias pacientes numa terça às 9h20; para as que tinham sessão naquele dia, a hora do
aviso já tinha passado e a sessão ficou sem lembrete. Agora, ligado (ou com a antecedência mudada) depois da hora
do aviso, ele sai no disparo seguinte, se a sessão ainda não começou. A sessão comum, com o lembrete ligado há
tempo, continua sem aviso atrasado (RF09).

Antecedência de 4h: a sessão daqui a 1h tem a hora do aviso 3h atrás.
"""

from datetime import datetime, timedelta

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


def _em(horas: float, minutos: int = 0) -> datetime:
    return (timezone.localtime() + timedelta(hours=horas, minutes=minutos)).replace(second=0, microsecond=0)


@override_settings(WHATSAPP_CRON_SEGREDO=SEGREDO, WHATSAPP_SIMULADO=True)
class LigadoTarde(TransactionTestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email="ana.tarde@exemplo.com", password=SENHA, nome_completo="Ana Ribeiro", cpf="11111111111",
            telefone="31988887777", crp_regiao="04", crp_numero="535353", whatsapp_ligado=True)
        with contexto.como(self.ana.pk):
            self.caso = cadastrar_paciente(Paciente(nome="Lia Prado", telefone="31999990003"))
            self.paciente = self.caso.pacientes.first()
        self.assertTrue(self.client.login(username=self.ana.email, password=SENHA))
        self.pagina = reverse("pacientes:whatsapp", args=[self.paciente.pk])

    def ligar(self, antecedencia=4):
        resposta = self.client.post(self.pagina, {"consentimento": "on", "whatsapp_lembrete_sessao": "on",
                                                  "whatsapp_antecedencia_horas": str(antecedencia)})
        self.assertEqual(resposta.status_code, 302)

    def recarregar(self):
        with contexto.como(self.ana.pk):
            self.paciente.refresh_from_db()

    def disparar(self) -> int:
        resposta = self.client.post(reverse("lembretes_disparar"), HTTP_X_CRON_SEGREDO=SEGREDO)
        self.assertEqual(resposta.status_code, 200, resposta.content)
        return resposta.json()["lembrete_compromisso"]

    def marcar(self, inicio):
        with contexto.como(self.ana.pk):
            cadastrar_avulsa(self.caso, estado="AGENDADA", inicio=inicio, cobrada=False)

    # ── A tela grava quando o lembrete foi ajustado ───────────────────────────────────────────────────────────

    def test_ligar_grava_a_hora(self):
        antes = timezone.now()
        self.ligar()
        self.recarregar()
        self.assertGreaterEqual(self.paciente.whatsapp_lembrete_ajustado_em, antes)

    def test_salvar_sem_mudar_nada_nao_mexe_na_hora(self):
        self.ligar()
        self.recarregar()
        primeira = self.paciente.whatsapp_lembrete_ajustado_em
        self.ligar()  # mesmos valores
        self.recarregar()
        self.assertEqual(self.paciente.whatsapp_lembrete_ajustado_em, primeira)

    def test_mudar_a_antecedencia_grava_a_hora(self):
        self.ligar(antecedencia=4)
        self.recarregar()
        primeira = self.paciente.whatsapp_lembrete_ajustado_em
        self.ligar(antecedencia=12)
        self.recarregar()
        self.assertGreater(self.paciente.whatsapp_lembrete_ajustado_em, primeira)

    # ── O disparo ─────────────────────────────────────────────────────────────────────────────────────────────

    def test_sessao_marcada_recebe_quando_o_lembrete_e_ligado_tarde(self):
        self.marcar(_em(1))
        self.ligar()
        self.assertEqual(self.disparar(), 1)
        self.assertEqual(self.disparar(), 0)  # uma vez só

    def test_sessao_da_frequencia_recebe_quando_o_lembrete_e_ligado_tarde(self):
        inicio = _em(1)
        with contexto.como(self.ana.pk):
            definir_frequencia(self.caso, frequencia=Recorrencia.Frequencia.SEMANAL, dia_semana=inicio.weekday(),
                               hora=inicio.time(), a_partir_de=inicio.date())
        self.ligar()
        self.assertEqual(self.disparar(), 1)
        with contexto.como(self.ana.pk):
            assunto = f"sessao:{self.paciente.pk}:{inicio.strftime('%Y%m%d%H%M')}"
            self.assertTrue(LembreteEnviado.objects.filter(assunto=assunto).exists())

    def test_lembrete_ligado_ha_tempo_segue_sem_aviso_atrasado(self):
        # Ligado antes da hora do aviso: a sessão marcada em cima da hora segue o RF09.
        self.ligar()
        self.recarregar()
        with contexto.como(self.ana.pk):
            self.paciente.whatsapp_lembrete_ajustado_em = timezone.now() - timedelta(days=2)
            self.paciente.save()
        self.marcar(_em(1))
        self.assertEqual(self.disparar(), 0)

    def test_sessao_que_ja_comecou_nao_recebe(self):
        self.marcar(_em(0, 15))
        self.ligar()
        with contexto.como(self.ana.pk):
            from atendimentos.models import Consulta
            Consulta.objects.filter(caso=self.caso).update(inicio=timezone.now() - timedelta(minutes=10))
        self.assertEqual(self.disparar(), 0)
