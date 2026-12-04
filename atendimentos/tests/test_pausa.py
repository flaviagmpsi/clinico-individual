"""Férias e folgas: a agenda em pausa (ADR-157).

- `NaPrevisao` — nos dias da pausa nada é previsto (sessão, remarcada, compromisso), nada fica pendente, e no dia
  seguinte ao último tudo volta sozinho; o calendário marca o dia e não oferece horário livre.
- `MarcadasNaPausa` — a avulsa marcada com antecedência só sai com o sim da psicóloga, e sai sem virar cancelamento.
- `Trava` — pausa que já terminou não muda; a em andamento só encurta; a futura se apaga.
- `TelasDaPausa` — a tela pede a revisão das marcadas antes de gravar e não alcança pausa de outro psicólogo.
- `LembretesNaPausa` — nem confirmação ao paciente, nem agenda da manhã à psicóloga.
"""

from datetime import datetime, time, timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from agenda.models import Compromisso, HorarioDisponivel, Pausa, Recorrencia
from atendimentos import servicos
from atendimentos.models import Consulta
from contas.models import Psicologo
from core import contexto
from pacientes.models import CondicaoCobranca, Paciente
from pacientes.servicos import cadastrar_paciente

SENHA = "senha-de-teste-123"
SEMANAL = Recorrencia.Frequencia.SEMANAL
AGENDADA = Consulta.Estado.AGENDADA


def momento(dia, hora, minuto=0):
    return timezone.make_aware(datetime.combine(dia, time(hora, minuto)))


def criar_psicologo(email, cpf, crp, **extra):
    return Psicologo.objects.create_user(
        email=email, password=SENHA, nome_completo=email, cpf=cpf,
        telefone="31988887777", crp_regiao="04", crp_numero=crp, **extra)


def semanal_desde(caso, dia_semana, inicio, hora=9):
    """Regra gravada direto: o serviço só aceita frequência de hoje em diante, e o teste precisa do passado."""
    return Recorrencia.objects.create(caso=caso, frequencia=SEMANAL, dia_semana=dia_semana, hora=time(hora),
                                      duracao=50, inicio=inicio)


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ana = criar_psicologo("ana.pausa@exemplo.com", "11111111111", "717171")
        with contexto.como(cls.ana.pk):
            cls.caso = cadastrar_paciente(Paciente(nome="Maria Pausa"))

    def setUp(self):
        self.hoje = timezone.localdate()
        self.ontem = self.hoje - timedelta(days=1)


class NaPrevisao(Base):
    def test_dias_da_pausa_nao_preveem_e_a_agenda_volta_sozinha(self):
        inicio = self.hoje + timedelta(days=1)
        with contexto.como(self.ana.pk):
            semanal_desde(self.caso, inicio.weekday(), self.hoje)
            Pausa.objects.create(inicio=inicio, fim=inicio + timedelta(days=13))  # duas semanas
            datas = [s.data for s in servicos.sessoes_previstas(inicio, inicio + timedelta(weeks=3))]
            self.assertFalse(Consulta.objects.exists())  # nada foi gravado nem apagado
        self.assertEqual(datas, [inicio + timedelta(weeks=2), inicio + timedelta(weeks=3)])

    def test_ferias_que_ja_passaram_nao_deixam_pendencia(self):
        with contexto.como(self.ana.pk):
            semanal_desde(self.caso, self.ontem.weekday(), self.hoje - timedelta(weeks=3))
            self.assertEqual(len(servicos.sessoes_pendentes()), 3)
            # Esqueceu de cadastrar as férias: cadastrar depois limpa as pendências que elas deixaram.
            Pausa.objects.create(inicio=self.hoje - timedelta(days=10), fim=self.ontem)
            pendentes = servicos.sessoes_pendentes()
        self.assertEqual([s.data for s in pendentes], [self.ontem - timedelta(weeks=2)])

    def test_remarcada_para_dentro_das_ferias_sai_da_agenda(self):
        destino = momento(self.hoje + timedelta(days=5), 10)
        with contexto.como(self.ana.pk):
            servicos.cadastrar_avulsa(self.caso, estado=Consulta.Estado.REMARCADA,
                                      inicio=momento(self.ontem, 10), remarcada_para=destino)
            self.assertEqual(len(servicos.sessoes_remarcadas(self.hoje, self.hoje + timedelta(days=10))), 1)
            Pausa.objects.create(inicio=self.hoje + timedelta(days=3), fim=self.hoje + timedelta(days=7))
            self.assertEqual(servicos.sessoes_remarcadas(self.hoje, self.hoje + timedelta(days=10)), [])

    def test_compromisso_fora_da_clinica_tambem_para(self):
        inicio = self.hoje + timedelta(days=1)
        with contexto.como(self.ana.pk):
            Compromisso.objects.create(titulo="Supervisão", dia_semana=inicio.weekday(), hora=time(10),
                                       inicio=self.hoje)
            Pausa.objects.create(inicio=inicio, fim=inicio + timedelta(days=6))
            datas = [c.data for c in servicos.compromissos.do_periodo(inicio, inicio + timedelta(weeks=1))]
        self.assertEqual(datas, [inicio + timedelta(weeks=1)])

    def test_calendario_marca_o_dia_e_nao_oferece_horario_livre(self):
        dia = self.hoje + timedelta(days=2)
        with contexto.como(self.ana.pk):
            HorarioDisponivel.objects.create(dia_semana=dia.weekday(), inicio=time(8), fim=time(18))
            Pausa.objects.create(descricao="Férias", inicio=dia, fim=dia)
            antes, durante = servicos.calendario(dia - timedelta(days=7), dia - timedelta(days=7))[0], \
                servicos.calendario(dia, dia)[0]
        self.assertIsNone(antes.pausa)
        self.assertTrue(any(tipo == "livre" for tipo, _, _ in antes.cartoes))
        self.assertEqual(durante.pausa.descricao, "Férias")
        self.assertEqual(durante.cartoes, [])

    def test_pausas_que_se_cruzam_sao_recusadas_e_encostadas_aceitas(self):
        with contexto.como(self.ana.pk):
            Pausa.objects.create(inicio=self.hoje + timedelta(days=10), fim=self.hoje + timedelta(days=20))
            with self.assertRaises(ValidationError):
                Pausa.objects.create(inicio=self.hoje + timedelta(days=20), fim=self.hoje + timedelta(days=25))
            Pausa.objects.create(inicio=self.hoje + timedelta(days=21), fim=self.hoje + timedelta(days=25))


class MarcadasNaPausa(Base):
    def test_tirar_da_agenda_apaga_o_plano_sem_virar_cancelamento(self):
        dia = self.hoje + timedelta(days=4)
        with contexto.como(self.ana.pk):
            fica = servicos.cadastrar_avulsa(self.caso, estado=AGENDADA, inicio=momento(dia, 10))
            sai = servicos.cadastrar_avulsa(self.caso, estado=AGENDADA, inicio=momento(dia, 15))
            fora = servicos.cadastrar_avulsa(self.caso, estado=AGENDADA, inicio=momento(dia + timedelta(days=9), 10))
            pausa = Pausa(inicio=dia, fim=dia + timedelta(days=2))
            marcadas = servicos.marcadas_no_periodo(pausa.inicio, pausa.fim)
            self.assertEqual(marcadas, [fica, sai])
            # Só sai o que a psicóloga deixou marcado; a de fora do período nunca é tocada.
            servicos.salvar_pausa(pausa, tirar=[sai, fora])
            restantes = set(Consulta.objects.values_list("pk", flat=True))
            canceladas = Consulta.objects.exclude(estado=AGENDADA).count()
        self.assertEqual(restantes, {fica.pk, fora.pk})
        self.assertEqual(canceladas, 0)

    def test_quem_paga_por_mes_aparece_para_o_ajuste(self):
        with contexto.como(self.ana.pk):
            mensal = cadastrar_paciente(Paciente(nome="Mensalista"), valor=300,
                                        modalidade=CondicaoCobranca.Modalidade.MENSAL, dia_vencimento=10,
                                        vigente_desde=self.hoje.replace(day=1))
            atingidos = servicos.mensalistas_no_periodo(self.hoje, self.hoje + timedelta(days=5))
        self.assertEqual(atingidos, [mensal])


class Trava(Base):
    def test_futura_se_apaga(self):
        with contexto.como(self.ana.pk):
            pausa = Pausa.objects.create(inicio=self.hoje + timedelta(days=3), fim=self.hoje + timedelta(days=5))
            servicos.apagar_pausa(pausa)
            self.assertFalse(Pausa.objects.exists())

    def test_em_andamento_nao_se_apaga_mas_volta_antes(self):
        with contexto.como(self.ana.pk):
            pausa = Pausa.objects.create(inicio=self.hoje - timedelta(days=3), fim=self.hoje + timedelta(days=5))
            with self.assertRaises(ValidationError):
                servicos.apagar_pausa(pausa)
            servicos.voltar_antes(pausa)
            pausa.refresh_from_db()
        self.assertEqual(pausa.fim, self.ontem)  # os dias vividos de férias ficam; hoje a agenda volta

    def test_voltar_antes_de_comecar_desfaz_a_pausa(self):
        with contexto.como(self.ana.pk):
            pausa = Pausa.objects.create(inicio=self.hoje, fim=self.hoje + timedelta(days=5))
            self.assertIsNone(servicos.voltar_antes(pausa))
            self.assertFalse(Pausa.objects.exists())

    def test_terminada_nao_muda(self):
        with contexto.como(self.ana.pk):
            pausa = Pausa.objects.create(inicio=self.hoje - timedelta(days=10), fim=self.ontem)
            pausa.fim = self.hoje - timedelta(days=5)
            with self.assertRaises(ValidationError):
                servicos.salvar_pausa(pausa)
            with self.assertRaises(ValidationError):
                servicos.apagar_pausa(Pausa.objects.get())
            self.assertEqual(Pausa.objects.get().fim, self.ontem)

    def test_em_andamento_nao_muda_o_primeiro_dia_nem_encurta_para_tras(self):
        with contexto.como(self.ana.pk):
            pausa = Pausa.objects.create(inicio=self.hoje - timedelta(days=5), fim=self.hoje + timedelta(days=5))
            pausa.inicio = self.hoje - timedelta(days=8)
            with self.assertRaises(ValidationError):
                servicos.salvar_pausa(pausa)
            pausa = Pausa.objects.get()
            pausa.fim = self.hoje - timedelta(days=3)
            with self.assertRaises(ValidationError):
                servicos.salvar_pausa(pausa)
            pausa.fim = self.hoje + timedelta(days=10)  # esticar as férias pode
            servicos.salvar_pausa(pausa)


class TelasDaPausa(TransactionTestCase):
    def setUp(self):
        self.ana = criar_psicologo("ana.telapausa@exemplo.com", "11111111111", "727272")
        self.bruno = criar_psicologo("bruno.telapausa@exemplo.com", "22222222222", "737373")
        self.hoje = timezone.localdate()
        self.dia = self.hoje + timedelta(days=6)
        with contexto.como(self.ana.pk):
            self.caso = cadastrar_paciente(Paciente(nome="Maria Tela"))
            self.marcada = servicos.cadastrar_avulsa(self.caso, estado=AGENDADA, inicio=momento(self.dia, 10))
        with contexto.como(self.bruno.pk):
            self.pausa_do_bruno = Pausa.objects.create(inicio=self.dia, fim=self.dia)

    def entrar(self, quem):
        self.assertTrue(self.client.login(username=quem.email, password=SENHA))

    def test_marcada_nas_datas_pede_revisao_e_sai_com_o_sim(self):
        self.entrar(self.ana)
        dados = {"descricao": "Férias", "inicio": self.dia.isoformat(), "fim": (self.dia + timedelta(days=3)).isoformat()}
        revisao = self.client.post(reverse("atendimentos:ferias"), dados)
        self.assertEqual(revisao.status_code, 200)
        self.assertContains(revisao, 'name="tirar"')
        with contexto.como(self.ana.pk):
            self.assertFalse(Pausa.objects.exists())  # nada gravado antes da confirmação
        confirmado = self.client.post(reverse("atendimentos:ferias"),
                                      {**dados, "revisado": "1", "tirar": [str(self.marcada.pk)]})
        self.assertRedirects(confirmado, reverse("atendimentos:ferias"))
        with contexto.como(self.ana.pk):
            self.assertEqual(Pausa.objects.count(), 1)
            self.assertFalse(Consulta.objects.exists())
        agenda = self.client.get(f"{reverse('atendimentos:agenda')}?visao=dia&data={self.dia:%Y-%m-%d}")
        self.assertContains(agenda, "bi-sun")

    def test_pausa_alheia_nao_aparece_nem_se_alcanca(self):
        self.entrar(self.ana)
        tela = self.client.get(reverse("atendimentos:ferias"))
        self.assertContains(tela, "Nenhuma pausa marcada")
        self.assertEqual(self.client.get(reverse("atendimentos:ferias_editar", args=[self.pausa_do_bruno.pk]))
                         .status_code, 404)
        self.client.post(reverse("atendimentos:ferias_apagar", args=[self.pausa_do_bruno.pk]))
        with contexto.como(self.bruno.pk):
            self.assertTrue(Pausa.objects.exists())

    def test_tela_exige_login(self):
        resposta = self.client.get(reverse("atendimentos:ferias"))
        self.assertEqual(resposta.status_code, 302)


@override_settings(WHATSAPP_CRON_SEGREDO="segredo-do-cron", WHATSAPP_SIMULADO=True)
class LembretesNaPausa(TransactionTestCase):
    def setUp(self):
        self.ana = criar_psicologo("ana.lembrepausa@exemplo.com", "11111111111", "747474",
                                   whatsapp_ligado=True, whatsapp_agenda_manha=True,
                                   whatsapp_agenda_manha_hora=time(0, 0))
        self.hoje = timezone.localdate()
        self.rota = reverse("lembretes_disparar")
        inicio = timezone.localtime() + timedelta(hours=1, minutes=30)
        with contexto.como(self.ana.pk):
            caso = cadastrar_paciente(Paciente(nome="João Pausa", telefone="31999990000"))
            paciente = caso.pacientes.first()
            paciente.whatsapp_lembrete_sessao = True
            paciente.whatsapp_consentimento_em = self.hoje
            paciente.whatsapp_antecedencia_horas = 2
            paciente.save()
            # Sessão prevista pela frequência daqui a 1h30 — a que dispararia a confirmação.
            Recorrencia.objects.create(caso=caso, frequencia=SEMANAL, dia_semana=inicio.weekday(),
                                       hora=inicio.time().replace(second=0, microsecond=0), duracao=50,
                                       inicio=self.hoje - timedelta(weeks=2))

    def disparar(self):
        return self.client.post(self.rota, HTTP_X_CRON_SEGREDO="segredo-do-cron").json()

    def test_sem_pausa_sai_tudo(self):
        resultado = self.disparar()
        self.assertEqual((resultado["lembrete_compromisso"], resultado["agenda_do_dia"]), (1, 1))

    def test_na_pausa_nada_sai(self):
        with contexto.como(self.ana.pk):
            Pausa.objects.create(inicio=self.hoje - timedelta(days=1), fim=self.hoje + timedelta(days=1))
        resultado = self.disparar()
        self.assertEqual((resultado["lembrete_compromisso"], resultado["agenda_do_dia"]), (0, 0))
