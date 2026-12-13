"""O que a psicóloga arrastou no Google e a pergunta "trazer para o Polaris?" (ADR-160, decisão 5).

O fake guarda em `no_google` o evento como ficou lá depois de ela mexer; o resto vem do que o Polaris mandou.
"""

from datetime import datetime, time, timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from agenda import google_api
from agenda.google_api import ClienteFake, EventoNoGoogle
from agenda.models import IntegracaoGoogle, Recorrencia
from atendimentos import google_mudancas, google_series, google_sync, servicos
from atendimentos.models import Consulta, EventoGoogle, SerieGoogle
from contas.models import Psicologo
from core import contexto
from pacientes.models import Paciente
from pacientes.servicos import cadastrar_paciente

E = Consulta.Estado
TERCA = Recorrencia.DiaSemana.TERCA


class _Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.psi = Psicologo.objects.create_user(
            email="psi.mudancas@exemplo.com", password="senha-de-teste-123", nome_completo="Psi Mudanças",
            crp_regiao="04", crp_numero="616263")
        with contexto.como(cls.psi.pk):
            cls.caso = cadastrar_paciente(Paciente(nome="Marina Alves"))

    def setUp(self):
        self.hoje = timezone.localdate()
        self.fake = ClienteFake()
        google_api._SIMULADO = self.fake
        self.escopo = contexto.como(self.psi.pk)
        self.escopo.__enter__()
        IntegracaoGoogle.objects.create(conectado=True, calendario_id="cal-1", conectado_em=timezone.now())

    def tearDown(self):
        self.escopo.__exit__(None, None, None)

    def instante(self, dias: int, hora: int):
        return timezone.make_aware(datetime.combine(self.hoje + timedelta(days=dias), time(hora)))

    def serie_semanal(self):
        regra = servicos.definir_frequencia(self.caso, frequencia="SEMANAL", dia_semana=TERCA, hora=time(15),
                                            duracao=50)
        google_sync.projetar_regra(regra.pk)
        serie_id = SerieGoogle.objects.get(chave=google_series.chave_da_regra(regra.pk)).evento_id
        return regra, serie_id

    def arrastar_ocorrencia(self, regra, serie_id, horas=2):
        """Como o Google guarda uma ocorrência arrastada: uma exceção com o horário de antes."""
        dia = regra.ocorrencias_fixas(self.hoje + timedelta(days=1), self.hoje + timedelta(days=15))[0]
        antes = servicos.momento(dia, regra.hora)
        depois = antes + timedelta(hours=horas)
        self.fake.no_google["inst-1"] = EventoNoGoogle("inst-1", depois, depois + timedelta(minutes=50),
                                                       serie_id=serie_id, inicio_original=antes)
        return dia, antes, depois


class Detectar(_Base):
    def test_nada_mudado_nada_a_perguntar(self):
        self.serie_semanal()
        self.assertEqual(google_mudancas.detectar(), [])

    def test_ocorrencia_arrastada_pergunta_so_essa_ou_daqui_em_diante(self):
        regra, serie_id = self.serie_semanal()
        _, antes, depois = self.arrastar_ocorrencia(regra, serie_id)
        [mudanca] = google_mudancas.detectar()
        self.assertEqual(mudanca.tipo, google_mudancas.Tipo.OCORRENCIA)
        self.assertEqual((mudanca.antes, mudanca.depois), (antes, depois))
        self.assertEqual([valor for valor, _ in mudanca.escolhas], ["essa", "daqui", "manter"])

    def test_avulsa_arrastada_pergunta_se_traz(self):
        consulta = servicos.cadastrar_avulsa(self.caso, estado=E.AGENDADA, inicio=self.instante(3, 10))
        google_sync.projetar(consulta)
        evento_id = EventoGoogle.objects.get(consulta=consulta).evento_id
        self.fake.no_google[evento_id] = EventoNoGoogle(evento_id, self.instante(3, 11), self.instante(3, 12))
        [mudanca] = google_mudancas.detectar()
        self.assertEqual(mudanca.tipo, google_mudancas.Tipo.MARCADA)

    def test_este_e_os_seguintes_vira_mudanca_da_frequencia(self):
        regra, serie_id = self.serie_semanal()
        self.fake.no_google[f"{serie_id}_R20990101T150000"] = EventoNoGoogle(
            f"{serie_id}_R20990101T150000", self.instante(8, 18), self.instante(8, 19),
            recorrencia=("RRULE:FREQ=WEEKLY;BYDAY=WE",))
        [mudanca] = google_mudancas.detectar()
        self.assertEqual(mudanca.tipo, google_mudancas.Tipo.SERIE)
        self.assertTrue(mudanca.pedaco_novo)

    def test_google_fora_do_ar_nao_derruba_nada(self):
        class Falha(ClienteFake):
            def listar_eventos(self, calendario_id):
                raise google_api.ErroDoGoogle("indisponível")

        self.assertEqual(google_mudancas.detectar(Falha()), [])


class Resolver(_Base):
    def test_so_essa_semana_vira_remarcacao(self):
        regra, serie_id = self.serie_semanal()
        dia, _, depois = self.arrastar_ocorrencia(regra, serie_id)
        with self.captureOnCommitCallbacks(execute=True):
            google_mudancas.resolver("inst-1", "essa")
        consulta = Consulta.objects.get(recorrencia=regra, data_prevista=dia)
        self.assertEqual((consulta.estado, consulta.remarcada_para), (E.REMARCADA, depois))
        self.assertIn("inst-1", self.fake.apagados)
        self.assertEqual(google_mudancas.detectar(), [])

    def test_daqui_em_diante_muda_a_frequencia(self):
        regra, serie_id = self.serie_semanal()
        dia, _, _ = self.arrastar_ocorrencia(regra, serie_id, horas=2)
        with self.captureOnCommitCallbacks(execute=True):
            google_mudancas.resolver("inst-1", "daqui")
        nova = self.caso.regra_aberta()
        self.assertEqual((nova.hora, nova.inicio), (time(17), dia))
        self.assertEqual(Recorrencia.objects.get(pk=regra.pk).fim, dia)

    def test_manter_devolve_o_google_ao_horario_do_polaris(self):
        regra, serie_id = self.serie_semanal()
        self.arrastar_ocorrencia(regra, serie_id)
        google_mudancas.resolver("inst-1", "manter")
        self.assertNotIn("inst-1", self.fake.no_google)
        self.assertEqual(Consulta.objects.count(), 0)

    def test_trazer_a_avulsa_muda_o_horario_marcado(self):
        consulta = servicos.cadastrar_avulsa(self.caso, estado=E.AGENDADA, inicio=self.instante(3, 10))
        google_sync.projetar(consulta)
        evento_id = EventoGoogle.objects.get(consulta=consulta).evento_id
        self.fake.no_google[evento_id] = EventoNoGoogle(evento_id, self.instante(3, 11), self.instante(3, 12))
        with self.captureOnCommitCallbacks(execute=True):
            google_mudancas.resolver(evento_id, "trazer")
        self.assertEqual(Consulta.objects.get().inicio, self.instante(3, 11))

    def test_mudanca_que_ja_nao_existe_e_recusada(self):
        self.serie_semanal()
        with self.assertRaises(ValidationError):
            google_mudancas.resolver("inst-que-nao-existe", "essa")


class Telas(_Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.psi)

    def test_agenda_pede_o_aviso_quando_o_google_esta_ligado(self):
        resposta = self.client.get(reverse("atendimentos:agenda"))
        self.assertContains(resposta, 'id="mudancasGoogle"')

    def test_o_aviso_mostra_a_mudanca_e_as_escolhas(self):
        regra, serie_id = self.serie_semanal()
        self.arrastar_ocorrencia(regra, serie_id)
        resposta = self.client.get(reverse("atendimentos:google_mudancas"), {"voltar": "/agenda/"})
        self.assertContains(resposta, "Você mudou uma sessão direto no Google")
        self.assertContains(resposta, "Só essa semana")

    def test_resolver_volta_para_a_tela_de_origem_e_nunca_para_fora(self):
        regra, serie_id = self.serie_semanal()
        self.arrastar_ocorrencia(regra, serie_id)
        resposta = self.client.post(reverse("atendimentos:google_mudanca"),
                                    {"evento": "inst-1", "escolha": "manter", "voltar": "https://exemplo.com/"})
        self.assertRedirects(resposta, reverse("atendimentos:agenda"), fetch_redirect_response=False)
