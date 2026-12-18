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


class HorarioJaMarcado(Base):
    """Decisão da Flávia (2026-12-18): se o horário já tem sessão, o Polaris avisa, não salva e mostra a saída —
    escolher outro horário ou tirar da agenda a sessão que está lá."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        with contexto.como(cls.ana.pk):
            cls.outro = cadastrar_paciente(Paciente(nome="Outro Ficticio"))
        cls.dia = cls.hoje + timedelta(days=7)

    def semanal_do_outro(self, hora=15):
        return Recorrencia.objects.create(
            caso=self.outro, frequencia=Recorrencia.Frequencia.SEMANAL, dia_semana=self.dia.weekday(),
            hora=time(hora), duracao=50, inicio=self.hoje)

    def test_marcar_por_cima_da_sessao_prevista_de_outro_paciente_nao_salva(self):
        with contexto.como(self.ana.pk):
            self.semanal_do_outro()
            with self.assertRaises(servicos.HorarioOcupado) as erro:
                servicos.cadastrar_avulsa(self.caso, estado=E.AGENDADA, inicio=momento(self.dia, 15))
            self.assertFalse(Consulta.objects.filter(caso=self.caso).exists())
        self.assertIn("Outro Ficticio tem sessão prevista às 15:00", str(erro.exception))
        self.assertEqual(erro.exception.prevista.data, self.dia)

    def test_ao_lado_da_sessao_prevista_salva(self):
        with contexto.como(self.ana.pk):
            self.semanal_do_outro()
            servicos.cadastrar_avulsa(self.caso, estado=E.AGENDADA, inicio=momento(self.dia, 16))

    def test_a_sessao_nova_de_uma_remarcacao_entra_no_horario_que_ela_marcou(self):
        with contexto.como(self.ana.pk):
            destino = momento(self.dia, 11)
            servicos.cadastrar_avulsa(self.caso, estado=E.REMARCADA, inicio=momento(self.hoje - timedelta(days=1), 11),
                                      remarcada_para=destino)
            servicos.cadastrar_avulsa(self.caso, estado=E.AGENDADA, inicio=destino)

    def test_remarcar_para_um_horario_ocupado_nao_salva(self):
        with contexto.como(self.ana.pk):
            self.semanal_do_outro()
            with self.assertRaises(servicos.HorarioOcupado):
                servicos.cadastrar_avulsa(self.caso, estado=E.REMARCADA,
                                          inicio=momento(self.hoje - timedelta(days=1), 11),
                                          remarcada_para=momento(self.dia, 15))

    def test_frequencia_nova_nao_passa_por_cima_de_sessao_marcada(self):
        with contexto.como(self.ana.pk):
            self.marcar(7, hora=15)
            with self.assertRaisesMessage(ValidationError, "tem sessão marcada às 15:00"):
                servicos.definir_frequencia(self.outro, frequencia=Recorrencia.Frequencia.SEMANAL,
                                            dia_semana=self.dia.weekday(), hora=time(15), a_partir_de=self.hoje)

    def test_a_tela_mostra_a_saida(self):
        with contexto.como(self.ana.pk):
            regra = self.semanal_do_outro()
        self.client.force_login(self.ana)
        resposta = self.client.post(reverse("atendimentos:nova"), {
            "caso": self.caso.pk, "estado": E.AGENDADA, "data": f"{self.dia:%Y-%m-%d}", "hora": "15:00",
            "duracao": 50, "modalidade": "PRESENCIAL"})
        self.assertContains(resposta, "tem sessão prevista às 15:00")
        self.assertContains(resposta, reverse("atendimentos:cadastrar_prevista", args=[regra.pk, f"{self.dia:%Y-%m-%d}"]))
        self.assertContains(resposta, "Cadastrar essa sessão como cancelada ou remarcada")
