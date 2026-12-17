"""Trazer do Google (ADR-160, fatia 2) — com o cliente fake, sem rede.

- `Leitura` — só as agendas escolhidas, nunca a do Polaris; Google fora do ar vira recado.
- `NaAgenda` — o compromisso do Google na agenda, o de dia inteiro no alto, o livre que some, o conflito dos dois lados.
- `AoSalvar` — sessão e frequência por cima de um compromisso param e perguntam; "salvar mesmo assim" grava.
- `SemanaTipo` — o que se repete no Google tira a vaga e entra no mapa; o de uma vez só, não.
- `Chave` — ligar, escolher agendas, desligar; a credencial só sai quando as duas chaves estão desligadas.
- `NadaGuardado` — o título lido não aparece em tabela nenhuma.
"""

from datetime import datetime, time, timedelta

from django.db import connection
from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from agenda import google_api, google_leitura
from agenda.google_api import AgendaDoGoogle, ClienteFake, CompromissoLido
from agenda.grade import mapa_da_semana, vagas_da_semana
from agenda.models import HorarioDisponivel, IntegracaoGoogle, Recorrencia
from atendimentos import google_sync, servicos
from atendimentos.models import Consulta
from contas.models import Psicologo
from core import contexto
from pacientes.models import Paciente
from pacientes.servicos import cadastrar_paciente

E = Consulta.Estado
SEGREDO = "Consulta com a dra. Fulana de Tal"


class _Base(TransactionTestCase):
    """`TransactionTestCase`, como os testes de tela da agenda: o pedido faz `SET LOCAL ROLE`, e dentro da transação
    única do `TestCase` o papel restrito sobreviveria ao pedido e travaria o resto do teste."""

    def setUp(self):
        self.psi = Psicologo.objects.create_user(
            email="psi.trazer@exemplo.com", password="senha-de-teste-123", nome_completo="Psi Trazer",
            crp_regiao="04", crp_numero="515253")
        with contexto.como(self.psi.pk):
            self.caso = cadastrar_paciente(Paciente(nome="Marina Alves"))
        self.hoje = timezone.localdate()
        # Um dia útil adiante, sem cair hoje: o que é "futuro" não depende da hora em que o teste roda.
        self.dia = self.hoje + timedelta(days=2)
        self.fake = ClienteFake()
        self.fake.agendas = [AgendaDoGoogle("primary", "Minha agenda", principal=True),
                             AgendaDoGoogle("familia", "Família")]
        google_api._SIMULADO = self.fake
        self.escopo = contexto.como(self.psi.pk)
        self.escopo.__enter__()
        self.integracao = IntegracaoGoogle.objects.create(
            trazer=True, refresh_token="credencial-de-teste", agendas_trazidas=["primary"],
            escopos=" ".join(google_api.ESCOPOS_TRAZER))

    def tearDown(self):
        self.escopo.__exit__(None, None, None)

    def cliente(self, metodo, *args, **kwargs):
        """Pede à tela fora do escopo, como o navegador: o middleware abre o próprio e o limpa ao fim do pedido."""
        self.escopo.__exit__(None, None, None)
        try:
            return getattr(self.client, metodo)(*args, **kwargs)
        finally:
            self.escopo = contexto.como(self.psi.pk)
            self.escopo.__enter__()

    def instante(self, dia, hora, minuto=0):
        return timezone.make_aware(datetime.combine(dia, time(hora, minuto)))

    def no_google(self, titulo, dia, de, ate, agenda="primary", **kwargs):
        self.fake.compromissos.append(
            CompromissoLido(titulo, self.instante(dia, de), self.instante(dia, ate), agenda, **kwargs))


class Leitura(_Base):
    def test_desligado_nao_le_nada(self):
        self.integracao.trazer = False
        self.integracao.save()
        self.no_google("Médico", self.dia, 15, 16)
        self.assertEqual(google_leitura.ler(self.hoje, self.dia).compromissos, [])

    def test_so_as_agendas_escolhidas(self):
        self.no_google("Médico", self.dia, 15, 16)
        self.no_google("Aniversário da tia", self.dia, 18, 19, agenda="familia")
        titulos = [c.titulo for c in google_leitura.ler(self.hoje, self.dia).compromissos]
        self.assertEqual(titulos, ["Médico"])

    def test_o_calendario_do_polaris_nunca_entra(self):
        self.integracao.calendario_id = "cal-polaris"
        self.integracao.agendas_trazidas = ["primary", "cal-polaris"]
        self.integracao.save()
        self.no_google("Atendimento — Marina", self.dia, 15, 16, agenda="cal-polaris")
        self.assertEqual(google_leitura.ler(self.hoje, self.dia).compromissos, [])

    def test_o_calendario_do_polaris_nao_aparece_para_escolher(self):
        self.fake.criar_calendario(google_api.CALENDARIO_NOME)
        nomes = [a.nome for a in google_leitura.agendas_para_escolher()]
        self.assertEqual(nomes, ["Minha agenda", "Família"])

    def test_o_mesmo_convite_em_duas_agendas_vem_uma_vez(self):
        self.integracao.agendas_trazidas = ["primary", "familia"]
        self.integracao.save()
        self.no_google("Reunião", self.dia, 9, 10)
        self.no_google("Reunião", self.dia, 9, 10, agenda="familia")
        self.assertEqual(len(google_leitura.ler(self.hoje, self.dia).compromissos), 1)

    def test_google_fora_do_ar_vira_recado(self):
        class Falha(ClienteFake):
            def listar_compromissos(self, *args):
                raise google_api.ErroDoGoogle("indisponível")

        leitura = google_leitura.ler(self.hoje, self.dia, Falha())
        self.assertEqual(leitura.compromissos, [])
        self.assertIn("Não foi possível ler seu Google", leitura.recado)


class NaAgenda(_Base):
    def calendario(self):
        leitura = google_leitura.ler(self.dia, self.dia)
        return servicos.calendario(self.dia, self.dia, do_google=leitura.compromissos)[0]

    def test_o_compromisso_aparece_e_nao_conta_como_sessao(self):
        self.no_google("Médico", self.dia, 15, 16)
        dia = self.calendario()
        self.assertEqual([tipo for tipo, _, _ in dia.cartoes], ["google"])
        self.assertEqual(dia.sessoes, [])

    def test_dia_inteiro_vai_no_alto_e_nao_ocupa(self):
        self.fake.compromissos.append(CompromissoLido(
            "Feriado", self.instante(self.dia, 0), self.instante(self.dia + timedelta(days=1), 0), "primary",
            dia_inteiro=True, ocupa=False))
        HorarioDisponivel.objects.create(dia_semana=self.dia.weekday(), inicio=time(9), fim=time(11))
        dia = self.calendario()
        self.assertEqual([c.titulo for c in dia.dia_inteiro], ["Feriado"])
        self.assertEqual([tipo for tipo, _, _ in dia.cartoes], ["livre", "livre"])

    def test_o_horario_livre_some_onde_o_google_ocupa(self):
        HorarioDisponivel.objects.create(dia_semana=self.dia.weekday(), inicio=time(9), fim=time(11))
        self.no_google("Dentista", self.dia, 9, 10)
        dia = self.calendario()
        livres = [item.inicio for tipo, item, _ in dia.cartoes if tipo == "livre"]
        self.assertEqual(livres, [self.instante(self.dia, 10)])

    def test_disponivel_no_google_nao_ocupa(self):
        HorarioDisponivel.objects.create(dia_semana=self.dia.weekday(), inicio=time(9), fim=time(10))
        self.no_google("Lembrete", self.dia, 9, 10, ocupa=False)
        tipos = [tipo for tipo, _, _ in self.calendario().cartoes]
        self.assertEqual(sorted(tipos), ["google", "livre"])

    def test_conflito_marca_os_dois_lados(self):
        servicos.cadastrar_avulsa(self.caso, estado=E.AGENDADA, inicio=self.instante(self.dia, 15, 30))
        self.no_google("Médico", self.dia, 15, 16)
        dia = self.calendario()
        self.assertEqual({type(x).__name__ for x in dia.em_conflito}, {"Consulta", "CompromissoDoGoogle"})

    def test_a_tela_mostra_o_compromisso_e_o_conflito(self):
        servicos.cadastrar_avulsa(self.caso, estado=E.AGENDADA, inicio=self.instante(self.dia, 15, 30))
        self.no_google("Médico", self.dia, 15, 16)
        self.cliente("force_login", self.psi)
        resposta = self.cliente("get", reverse("atendimentos:agenda"), {"visao": "dia", "data": f"{self.dia:%Y-%m-%d}"})
        self.assertContains(resposta, "cartao do-google em-conflito")
        self.assertContains(resposta, "cartao esperada em-conflito")

    def test_google_fora_do_ar_a_agenda_abre_com_recado(self):
        class Falha(ClienteFake):
            def listar_compromissos(self, *args):
                raise google_api.ErroDoGoogle("indisponível")

        google_api._SIMULADO = Falha()
        self.cliente("force_login", self.psi)
        resposta = self.cliente("get", reverse("atendimentos:agenda"))
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "Não foi possível ler seu Google")


class AoSalvar(_Base):
    def setUp(self):
        super().setUp()
        self.cliente("force_login", self.psi)

    def avulsa(self, hora, **extra):
        return self.cliente("post", reverse("atendimentos:nova"), {
            "caso": self.caso.pk, "estado": E.AGENDADA, "data": f"{self.dia:%Y-%m-%d}", "hora": hora,
            "duracao": "50", **extra})

    def test_sessao_em_cima_do_medico_para_e_pergunta(self):
        self.no_google(SEGREDO, self.dia, 15, 16)
        resposta = self.avulsa("15:30")
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "bate com um compromisso do seu Google")
        self.assertContains(resposta, "abrir o Google Agenda nesse dia")
        self.assertContains(resposta, "Salvar mesmo assim")
        self.assertFalse(Consulta.objects.exists())

    def test_salvar_mesmo_assim_grava(self):
        self.no_google("Médico", self.dia, 15, 16)
        resposta = self.avulsa("15:30", salvar_mesmo_assim="1")
        self.assertEqual(resposta.status_code, 302)
        self.assertTrue(Consulta.objects.exists())

    def test_sem_conflito_grava_direto(self):
        self.no_google("Médico", self.dia, 15, 16)
        self.assertEqual(self.avulsa("16:00").status_code, 302)

    def test_dia_inteiro_nao_e_conflito(self):
        self.fake.compromissos.append(CompromissoLido(
            "Viagem", self.instante(self.dia, 0), self.instante(self.dia + timedelta(days=1), 0), "primary",
            dia_inteiro=True, ocupa=False))
        self.assertEqual(self.avulsa("15:00").status_code, 302)

    def test_google_desligado_nao_confere(self):
        self.integracao.trazer = False
        self.integracao.save()
        self.no_google("Médico", self.dia, 15, 16)
        self.assertEqual(self.avulsa("15:30").status_code, 302)

    def test_frequencia_confere_as_proximas_semanas(self):
        dia = self.hoje + timedelta(days=(1 - self.hoje.weekday()) % 7 + 14)  # uma terça daqui a umas duas semanas
        self.no_google("Pilates", dia, 15, 16)
        resposta = self.cliente("post", reverse("atendimentos:frequencia", args=[self.caso.pk]), {
            "frequencia": Recorrencia.Frequencia.SEMANAL, "dia_semana": str(Recorrencia.DiaSemana.TERCA),
            "hora": "15:00", "duracao": "50", "a_partir_de": f"{self.hoje:%Y-%m-%d}"})
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "Pilates")
        self.assertIsNone(self.caso.regra_aberta())


class SemanaTipo(_Base):
    def pilates_toda_terca(self):
        terca = self.hoje + timedelta(days=(1 - self.hoje.weekday()) % 7)
        for semana in range(5):
            self.no_google("Pilates", terca + timedelta(weeks=semana), 10, 11, serie_id="serie-pilates")

    def test_o_que_se_repete_tira_a_vaga(self):
        HorarioDisponivel.objects.create(dia_semana=Recorrencia.DiaSemana.TERCA, inicio=time(9), fim=time(12))
        self.pilates_toda_terca()
        [terca] = vagas_da_semana(50)
        self.assertEqual([v.hora for v in terca.vagas], [time(9), time(11)])

    def test_o_de_uma_vez_so_nao_tira_a_vaga(self):
        HorarioDisponivel.objects.create(dia_semana=Recorrencia.DiaSemana.TERCA, inicio=time(9), fim=time(12))
        terca = self.hoje + timedelta(days=(1 - self.hoje.weekday()) % 7)
        self.no_google("Médico", terca, 10, 11)
        [dia] = vagas_da_semana(50)
        self.assertEqual(len(dia.vagas), 3)

    def test_entra_no_mapa_dentro_da_grade(self):
        HorarioDisponivel.objects.create(dia_semana=Recorrencia.DiaSemana.TERCA, inicio=time(9), fim=time(12))
        self.pilates_toda_terca()
        [dia] = mapa_da_semana().dias
        rotulos = [r.rotulo for _, trechos in dia.blocos for t in trechos for r in t.regras]
        self.assertEqual(rotulos, ["Pilates (Google)"])


class Chave(_Base):
    def setUp(self):
        super().setUp()
        self.cliente("force_login", self.psi)

    def test_a_agenda_tem_a_aba_do_google(self):
        """A tela das chaves só abria por Configurações, e a Flávia procurou na Agenda e não achou."""
        for rota in ["atendimentos:agenda", "agenda:horarios", "atendimentos:ferias", "atendimentos:google"]:
            with self.subTest(rota=rota):
                resposta = self.cliente("get", reverse(rota))
                self.assertContains(resposta, f'href="{reverse("atendimentos:google")}"')
        resposta = self.cliente("get", reverse("atendimentos:google"))
        self.assertContains(resposta, "Trazer os compromissos do Google para o Polaris")

    def test_ligar_marca_so_a_principal(self):
        self.integracao.delete()
        self.cliente("post", reverse("atendimentos:google_trazer_ligar"))
        integracao = IntegracaoGoogle.objects.get()
        self.assertTrue(integracao.trazer)
        self.assertEqual(integracao.agendas_trazidas, ["primary"])

    def test_escolher_so_aceita_agenda_que_existe(self):
        self.cliente("post", reverse("atendimentos:google_trazer_agendas"), {"agenda": ["familia", "inventada"]})
        self.assertEqual(IntegracaoGoogle.objects.get().agendas_trazidas, ["familia"])

    def test_a_tela_lista_as_agendas_com_a_escolhida_marcada(self):
        resposta = self.cliente("get", reverse("atendimentos:google"))
        self.assertContains(resposta, "Família")
        self.assertContains(resposta, 'value="primary"\n                         checked', html=False)

    def test_desligar_sem_mandar_devolve_a_credencial(self):
        self.cliente("post", reverse("atendimentos:google_trazer_desligar"))
        integracao = IntegracaoGoogle.objects.get()
        self.assertEqual((integracao.trazer, integracao.agendas_trazidas, integracao.refresh_token), (False, [], ""))
        self.assertEqual(self.fake.revogados, ["revogado"])

    def test_desligar_com_mandar_ligado_mantem_a_credencial(self):
        self.integracao.conectado = True
        self.integracao.save()
        self.cliente("post", reverse("atendimentos:google_trazer_desligar"))
        integracao = IntegracaoGoogle.objects.get()
        self.assertEqual(integracao.refresh_token, "credencial-de-teste")
        self.assertEqual(self.fake.revogados, [])

    def test_desligar_mandar_com_trazer_ligado_mantem_a_leitura(self):
        self.integracao.conectado, self.integracao.calendario_id = True, "cal-polaris"
        self.integracao.save()
        google_sync.desligar(self.integracao)
        integracao = IntegracaoGoogle.objects.get()
        self.assertEqual((integracao.conectado, integracao.trazer), (False, True))
        self.assertEqual(integracao.refresh_token, "credencial-de-teste")
        self.assertEqual(self.fake.revogados, [])

    def test_permissao_de_ler_negada_nao_liga(self):
        self.integracao.delete()
        self.escopo.__exit__(None, None, None)
        sessao = self.client.session
        sessao["google_oauth_state"], sessao["google_oauth_pedido"] = "estado", "trazer"
        sessao.save()
        self.escopo = contexto.como(self.psi.pk)
        self.escopo.__enter__()
        original = google_api.trocar_codigo
        google_api.trocar_codigo = lambda *a, **k: google_api.Autorizacao("credencial", ESCOPO_MANDAR)
        try:
            resposta = self.cliente("get", reverse("atendimentos:google_callback"), {"state": "estado", "code": "c"},
                                       follow=True)
        finally:
            google_api.trocar_codigo = original
        self.assertContains(resposta, "não deu a permissão de ver seus eventos")
        self.assertFalse(IntegracaoGoogle.objects.filter(trazer=True).exists())


ESCOPO_MANDAR = google_api.ESCOPOS_MANDAR[0]


class NadaGuardado(_Base):
    def test_o_titulo_lido_nao_vai_para_tabela_nenhuma(self):
        """A regra mais dura da ADR-160: abrir a agenda, conferir um conflito e salvar mesmo assim não grava o
        título do Google em lugar nenhum — nem na sessão do Django, que é onde os recados da tela moram."""
        self.no_google(SEGREDO, self.dia, 15, 16)
        self.cliente("force_login", self.psi)
        self.cliente("get", reverse("atendimentos:agenda"), {"visao": "dia", "data": f"{self.dia:%Y-%m-%d}"})
        dados = {"caso": self.caso.pk, "estado": E.AGENDADA, "data": f"{self.dia:%Y-%m-%d}", "hora": "15:30",
                 "duracao": "50"}
        self.cliente("post", reverse("atendimentos:nova"), dados)
        self.cliente("post", reverse("atendimentos:nova"), {**dados, "salvar_mesmo_assim": "1"})
        with connection.cursor() as cursor:
            cursor.execute("""SELECT table_name, column_name FROM information_schema.columns
                              WHERE table_schema = 'public' AND data_type IN ('text', 'character varying', 'jsonb')""")
            colunas = cursor.fetchall()
            achados = []
            for tabela, coluna in colunas:
                cursor.execute(f'SELECT 1 FROM "{tabela}" WHERE "{coluna}"::text LIKE %s LIMIT 1', [f"%{SEGREDO}%"])
                if cursor.fetchone():
                    achados.append(f"{tabela}.{coluna}")
        self.assertEqual(achados, [])
