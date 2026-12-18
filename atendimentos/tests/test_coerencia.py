"""A sessão marcada antes da hora (AGENDADA, "prevista") nas partes do sistema escritas antes dela.

A ADR-139 criou a consulta gravada no futuro e a ADR-142 a chamou de "prevista", igual à da frequência. Código
anterior supunha que toda consulta gravada já tinha acontecido. A conferência de 2026-12-18 achou onde: o encerramento,
o descarte da troca de horário (ADR-147), o valor digitado, o filtro da agenda e a prevista gravada depois do horário.
"""

from datetime import datetime, time, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from agenda.models import Recorrencia
from atendimentos import servicos
from atendimentos.models import Consulta, Desfecho
from contas.models import Psicologo
from core import contexto
from pacientes.models import Paciente
from pacientes.servicos import cadastrar_paciente

E = Consulta.Estado


def momento(dia, hora):
    return timezone.make_aware(datetime.combine(dia, time(hora)))


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ana = Psicologo.objects.create_user(
            email="ana.coerencia@exemplo.com", password="senha-de-teste-123", nome_completo="Ana",
            crp_regiao="04", crp_numero="737373")
        with contexto.como(cls.ana.pk):
            cls.caso = cadastrar_paciente(Paciente(nome="Paciente Ficticio"))
        cls.hoje = timezone.localdate()

    def marcar(self, dias, hora=15, **extra):
        """Uma avulsa marcada antes da hora, `dias` a partir de hoje (negativo: já passou)."""
        inicio = momento(self.hoje + timedelta(days=dias), hora)
        return servicos.cadastrar_avulsa(self.caso, estado=E.AGENDADA, inicio=inicio,
                                         agora=inicio - timedelta(days=30), **extra)


class Encerramento(Base):
    def test_a_alta_tira_da_agenda_a_sessao_marcada_para_depois(self):
        with contexto.como(self.ana.pk):
            depois = self.marcar(7)
            antes = self.marcar(-3)  # passou sem cadastro: o passado fica, como pendência
            servicos.registrar_desfecho(self.caso, tipo=Desfecho.Tipo.ALTA, iniciativa=Desfecho.Iniciativa.PACIENTE)
            self.assertFalse(Consulta.objects.filter(pk=depois.pk).exists())
            self.assertTrue(Consulta.objects.filter(pk=antes.pk).exists())

    def test_a_alta_tira_o_horario_novo_da_remarcada_e_guarda_a_remarcacao(self):
        with contexto.como(self.ana.pk):
            remarcada = servicos.cadastrar_avulsa(
                self.caso, estado=E.REMARCADA, inicio=momento(self.hoje - timedelta(days=1), 10),
                remarcada_para=momento(self.hoje + timedelta(days=5), 10))
            servicos.registrar_desfecho(self.caso, tipo=Desfecho.Tipo.ALTA, iniciativa=Desfecho.Iniciativa.PACIENTE)
            remarcada.refresh_from_db()
            self.assertEqual((remarcada.estado, remarcada.remarcada_para), (E.REMARCADA, None))
            self.assertEqual(servicos.sessoes_remarcadas(self.hoje, self.hoje + timedelta(days=10)), [])

    def test_a_tela_avisa_antes_quantas_saem(self):
        with contexto.como(self.ana.pk):
            self.marcar(7)
            self.marcar(14)
        self.client.force_login(self.ana)
        resposta = self.client.get(reverse("atendimentos:desfecho", args=[self.caso.pk]))
        self.assertContains(resposta, "2 sessões marcadas para depois de hoje")


class ValorEPrevistaQuePassou(Base):
    def test_o_valor_digitado_ao_marcar_fica_para_quando_acontecer(self):
        with contexto.como(self.ana.pk):
            marcada = self.marcar(3, valor=Decimal("250"))
        self.assertEqual(marcada.valor, Decimal("250"))
        self.assertFalse(marcada.cobrada)  # guardar o valor não cobra nada antes da hora

    def test_nao_se_grava_como_prevista_uma_sessao_que_ja_passou(self):
        with contexto.como(self.ana.pk):
            with self.assertRaisesMessage(ValidationError, "Esta sessão já passou"):
                servicos.cadastrar_avulsa(self.caso, estado=E.AGENDADA,
                                          inicio=momento(self.hoje - timedelta(days=1), 15))
            vencida = self.marcar(-1)
            with self.assertRaisesMessage(ValidationError, "Esta sessão já passou"):
                servicos.alterar_situacao(vencida, E.AGENDADA)
            servicos.alterar_situacao(vencida, E.REALIZADA)  # dizer como foi continua livre

    def test_o_filtro_previstas_traz_a_marcada_antes_da_hora(self):
        with contexto.como(self.ana.pk):
            marcada = self.marcar(2)
            dias = servicos.calendario(self.hoje, self.hoje + timedelta(days=6), situacao=servicos.PREVISTA)
        consultas = [item for dia in dias for tipo, item, _ in dia.cartoes if tipo == "consulta"]
        self.assertEqual(consultas, [marcada])


class DescarteDaTrocaDeHorario(Base):
    def test_cancelamento_lancado_para_a_frente_nao_esconde_as_pendentes(self):
        """ADR-147 com ADR-131: as duas sessões que passaram sem cadastro são descartáveis, mesmo com um
        cancelamento já lançado para a semana que vem."""
        ontem = self.hoje - timedelta(days=1)
        with contexto.como(self.ana.pk):
            regra = Recorrencia.objects.create(
                caso=self.caso, frequencia=Recorrencia.Frequencia.SEMANAL, dia_semana=ontem.weekday(),
                hora=time(9), duracao=50, inicio=ontem - timedelta(weeks=1))
            servicos.cadastrar_prevista(regra, ontem + timedelta(weeks=1), estado=E.CANCELADA_CLIENTE)
            descartaveis = servicos.pendentes_descartaveis(self.caso, self.hoje)
        self.assertEqual([s.data for s in descartaveis], [ontem - timedelta(weeks=1), ontem])
