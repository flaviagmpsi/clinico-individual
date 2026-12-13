"""A agenda inteira no Google (ADR-160, fatia 1) — com o cliente fake, sem rede.

- `Repeticao` — a frequência e o compromisso viram **um** evento com a regra da RFC 5545, e não uma linha por semana.
- `Excecoes` — férias, remarcação e cancelamento saem da série; a remarcada aparece no horário novo.
- `Ganchos` — mudar frequência, férias, compromisso ou paciente chega ao Google depois do commit, sem `agenda`
  conhecer o Google.
- `Assinatura` — salvar de novo sem mudança não chama o Google.
- `Desligar` — o calendário sai da conta dela, a chave sai do banco.
"""

from datetime import date, datetime, time, timedelta

from django.test import TestCase
from django.utils import timezone

from agenda import google_api
from agenda.google_api import ClienteFake
from agenda.models import Compromisso, IntegracaoGoogle, Pausa, Recorrencia
from atendimentos import google_series, google_sync, servicos
from atendimentos.models import Consulta, EventoGoogle, SerieGoogle
from contas.models import Psicologo
from core import contexto
from pacientes.models import Paciente
from pacientes.servicos import cadastrar_paciente

E = Consulta.Estado
TERCA = Recorrencia.DiaSemana.TERCA


def proxima(dia_semana: int, a_partir_de: date) -> date:
    return a_partir_de + timedelta(days=(dia_semana - a_partir_de.weekday()) % 7)


class _Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.psi = Psicologo.objects.create_user(
            email="psi.series@exemplo.com", password="senha-de-teste-123", nome_completo="Psi Séries",
            crp_regiao="04", crp_numero="717273")
        with contexto.como(cls.psi.pk):
            cls.caso = cadastrar_paciente(Paciente(nome="Marina Alves"))

    def setUp(self):
        self.hoje = timezone.localdate()
        self.fake = ClienteFake()
        google_api._SIMULADO = self.fake  # o modo simulado dos testes usa o fake compartilhado
        self.escopo = contexto.como(self.psi.pk)
        self.escopo.__enter__()
        self.integracao = IntegracaoGoogle.objects.create(conectado=True, calendario_id="cal-1",
                                                          conectado_em=timezone.now())

    def tearDown(self):
        self.escopo.__exit__(None, None, None)

    def semanal(self, **kwargs):
        return servicos.definir_frequencia(self.caso, frequencia="SEMANAL", dia_semana=TERCA, hora=time(15),
                                           duracao=50, **kwargs)

    def evento_da_serie(self, regra):
        mapa = SerieGoogle.objects.get(chave=google_series.chave_da_regra(regra.pk))
        return self.fake.eventos[mapa.evento_id]


class Repeticao(_Base):
    def test_semanal_vira_um_evento_que_se_repete_toda_terca(self):
        regra = self.semanal()
        google_sync.projetar_regra(regra.pk)
        evento = self.evento_da_serie(regra)
        self.assertEqual(len(self.fake.eventos), 1)
        self.assertEqual(evento.titulo, "Atendimento — Marina")
        self.assertEqual(timezone.localtime(evento.inicio).date(), proxima(TERCA, self.hoje))
        self.assertEqual(timezone.localtime(evento.inicio).time(), time(15))
        self.assertEqual(evento.fim - evento.inicio, timedelta(minutes=50))
        self.assertEqual(evento.recorrencia, ("RRULE:FREQ=WEEKLY;BYDAY=TU",))

    def test_quinzenal_e_o_par_de_semanas_do_mes(self):
        regra = servicos.definir_frequencia(self.caso, frequencia="QUINZENAL", dia_semana=TERCA, hora=time(9),
                                            duracao=50, semanas_do_mes="2E4")
        google_sync.projetar_regra(regra.pk)
        evento = self.evento_da_serie(regra)
        self.assertEqual(evento.recorrencia, ("RRULE:FREQ=MONTHLY;BYDAY=2TU,4TU",))
        self.assertEqual(timezone.localtime(evento.inicio).date(), regra.ocorrencias_fixas(self.hoje, self.hoje + timedelta(days=70))[0])

    def test_regra_encerrada_ganha_fim_inclusivo_em_utc(self):
        regra = self.semanal()
        regra.fim = self.hoje + timedelta(days=30)
        regra.save()
        google_sync.projetar_regra(regra.pk)
        ultimo = timezone.make_aware(datetime.combine(regra.fim - timedelta(days=1), time(23, 59, 59)))
        esperado = ultimo.astimezone(google_series.fuso.utc).strftime("%Y%m%dT%H%M%SZ")
        self.assertEqual(self.evento_da_serie(regra).recorrencia, (f"RRULE:FREQ=WEEKLY;BYDAY=TU;UNTIL={esperado}",))

    def test_primeira_sessao_em_outro_dia_vai_a_parte(self):
        sexta = proxima(4, self.hoje + timedelta(days=1))
        regra = self.semanal(primeira_sessao=sexta)
        google_sync.projetar_regra(regra.pk)
        primeira = SerieGoogle.objects.get(chave=google_series.chave_da_primeira(regra.pk))
        evento = self.fake.eventos[primeira.evento_id]
        self.assertEqual(timezone.localtime(evento.inicio).date(), sexta)
        self.assertEqual(evento.recorrencia, ())

    def test_compromisso_quinzenal_repete_de_duas_em_duas_semanas(self):
        compromisso = Compromisso.objects.create(titulo="Supervisão do Arthur", frequencia="QUINZENAL",
                                                 dia_semana=2, hora=time(10), duracao=60, inicio=self.hoje)
        google_sync.projetar_compromisso(compromisso.pk)
        evento = next(iter(self.fake.eventos.values()))
        self.assertEqual(evento.titulo, "Supervisão do Arthur")
        self.assertEqual(evento.recorrencia, ("RRULE:FREQ=WEEKLY;INTERVAL=2;BYDAY=WE",))

    def test_compromisso_unico_e_um_evento_so(self):
        compromisso = Compromisso.objects.create(titulo="Reunião da ONG", frequencia="UNICO", hora=time(18),
                                                 duracao=90, inicio=self.hoje + timedelta(days=5))
        google_sync.projetar_compromisso(compromisso.pk)
        evento = next(iter(self.fake.eventos.values()))
        self.assertEqual(evento.recorrencia, ())
        self.assertEqual(timezone.localtime(evento.inicio).date(), self.hoje + timedelta(days=5))


class Excecoes(_Base):
    def _exdate(self, *dias):
        carimbos = ",".join(timezone.make_aware(datetime.combine(d, time(15))).strftime("%Y%m%dT%H%M%S") for d in dias)
        return f"EXDATE;TZID=America/Sao_Paulo:{carimbos}"

    def test_ferias_tiram_as_sessoes_daqueles_dias(self):
        regra = self.semanal()
        terca = proxima(TERCA, self.hoje + timedelta(days=7))
        Pausa.objects.create(inicio=terca - timedelta(days=1), fim=terca + timedelta(days=7))
        google_sync.projetar_regra(regra.pk)
        self.assertEqual(self.evento_da_serie(regra).recorrencia[1], self._exdate(terca, terca + timedelta(days=7)))

    def test_remarcada_sai_da_serie_e_aparece_no_horario_novo(self):
        regra = self.semanal()
        terca = proxima(TERCA, self.hoje + timedelta(days=1))
        novo = timezone.make_aware(datetime.combine(terca + timedelta(days=1), time(17)))
        consulta = servicos.cadastrar_prevista(regra, terca, estado=E.REMARCADA, remarcada_para=novo)
        google_sync.projetar_regra(regra.pk)
        google_sync.projetar(consulta)
        self.assertEqual(self.evento_da_serie(regra).recorrencia[1], self._exdate(terca))
        destino = self.fake.eventos[EventoGoogle.objects.get(consulta=consulta).evento_id]
        self.assertEqual(destino.inicio, novo)

    def test_presenca_nao_tira_da_serie(self):
        regra = self.semanal(a_partir_de=self.hoje)
        google_sync.projetar_regra(regra.pk)
        self.assertEqual(len(self.evento_da_serie(regra).recorrencia), 1)


class Ganchos(_Base):
    def test_definir_frequencia_chega_ao_google_depois_do_commit(self):
        with self.captureOnCommitCallbacks(execute=True):
            regra = self.semanal()
        self.assertTrue(SerieGoogle.objects.filter(chave=google_series.chave_da_regra(regra.pk)).exists())
        self.assertEqual(len(self.fake.eventos), 1)

    def test_trocar_o_horario_encerra_a_serie_velha_e_cria_a_nova(self):
        with self.captureOnCommitCallbacks(execute=True):
            velha = self.semanal()
        with self.captureOnCommitCallbacks(execute=True):
            nova = servicos.definir_frequencia(self.caso, frequencia="SEMANAL", dia_semana=3, hora=time(16),
                                               duracao=50, a_partir_de=self.hoje + timedelta(days=14))
        self.assertIn("UNTIL=", self.evento_da_serie(velha).recorrencia[0])
        self.assertEqual(self.evento_da_serie(nova).recorrencia, ("RRULE:FREQ=WEEKLY;BYDAY=TH",))

    def test_ferias_novas_atualizam_a_serie(self):
        with self.captureOnCommitCallbacks(execute=True):
            regra = self.semanal()
        terca = proxima(TERCA, self.hoje + timedelta(days=1))
        with self.captureOnCommitCallbacks(execute=True):
            servicos.salvar_pausa(Pausa(inicio=terca, fim=terca))
        self.assertEqual(len(self.evento_da_serie(regra).recorrencia), 2)

    def test_apagar_o_compromisso_apaga_o_evento(self):
        with self.captureOnCommitCallbacks(execute=True):
            compromisso = Compromisso.objects.create(titulo="Aula", frequencia="SEMANAL", dia_semana=0,
                                                     hora=time(8), duracao=120, inicio=self.hoje)
        self.assertEqual(len(self.fake.eventos), 1)
        with self.captureOnCommitCallbacks(execute=True):
            compromisso.delete()
        self.assertEqual(len(self.fake.eventos), 0)
        self.assertFalse(SerieGoogle.objects.exists())

    def test_sem_google_ligado_nada_e_mandado(self):
        self.integracao.conectado = False
        self.integracao.save()
        with self.captureOnCommitCallbacks(execute=True):
            self.semanal()
        self.assertEqual(len(self.fake.eventos), 0)

    def test_sincronizar_tira_o_que_sobrou(self):
        SerieGoogle.objects.create(chave="regra:999999", evento_id="fake-velho")
        self.fake.eventos["fake-velho"] = google_api.Evento("x", timezone.now(), timezone.now())
        google_sync.ressincronizar()
        self.assertNotIn("fake-velho", self.fake.eventos)
        self.assertFalse(SerieGoogle.objects.filter(chave="regra:999999").exists())


class Assinatura(_Base):
    def test_projetar_de_novo_sem_mudanca_nao_chama_o_google(self):
        chamadas = []

        class Contador(ClienteFake):
            def atualizar_evento(self, *args):
                chamadas.append(args)
                super().atualizar_evento(*args)

        cliente = Contador()
        regra = self.semanal()
        google_sync.projetar_regra(regra.pk, cliente)
        google_sync.projetar_regra(regra.pk, cliente)
        self.assertEqual(chamadas, [])
        google_sync.projetar_regra(regra.pk, cliente, forcar=True)
        self.assertEqual(len(chamadas), 1)


class Desligar(_Base):
    def test_desligar_apaga_o_calendario_e_a_chave(self):
        self.integracao.refresh_token = "chave-de-teste"
        self.integracao.save()
        google_sync.projetar_regra(self.semanal().pk)
        self.assertTrue(google_sync.desligar(self.integracao))
        self.assertEqual(self.fake.calendarios_apagados, ["cal-1"])
        self.assertEqual(self.fake.revogados, ["revogado"])
        self.assertFalse(SerieGoogle.objects.exists())
        integracao = IntegracaoGoogle.objects.get()
        self.assertFalse(integracao.conectado)
        self.assertEqual(integracao.refresh_token, "")

    def test_google_fora_do_ar_desliga_mesmo_assim(self):
        class Falha(ClienteFake):
            def apagar_calendario(self, calendario_id):
                raise google_api.ErroDoGoogle("indisponível")

        self.assertFalse(google_sync.desligar(self.integracao, Falha()))
        self.assertFalse(IntegracaoGoogle.objects.get().conectado)
