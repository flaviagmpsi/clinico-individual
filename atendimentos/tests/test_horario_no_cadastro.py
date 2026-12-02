"""O horário de atendimento dentro do cadastro do paciente (ADR-095).

- `VagasDaSemana` — os horários livres saem da grade declarada, menos o que já tem paciente fixo.
- `HorarioNoCadastro` — a tela mostra os livres, grava a frequência junto com o paciente, aceita "outro horário",
  recusa horário ocupado sem gravar nada, e o paciente aparece na agenda.
"""

from datetime import time, timedelta

from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from agenda.grade import vagas_da_semana
from agenda.models import HorarioDisponivel, Recorrencia
from atendimentos import servicos
from contas.models import Psicologo
from core import contexto
from pacientes.models import Paciente
from pacientes.servicos import cadastrar_paciente

SENHA = "senha-de-teste-123"
TERCA, QUARTA = 1, 2
SEMANAL = Recorrencia.Frequencia.SEMANAL


class Base(TransactionTestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email="ana.horario@exemplo.com", password=SENHA, nome_completo="Ana Ribeiro", cpf="11111111111",
            telefone="31988887777", crp_regiao="04", crp_numero="818181")
        self.bruno = Psicologo.objects.create_user(
            email="bruno.horario@exemplo.com", password=SENHA, nome_completo="Bruno Carvalho", cpf="22222222222",
            telefone="31988887777", crp_regiao="04", crp_numero="828282")
        self.hoje = timezone.localdate()
        with contexto.como(self.ana.pk):
            # Terça das 14h às 17h: cabem 14h, 15h e 16h. A Maria já ocupa a das 15h.
            HorarioDisponivel.objects.create(dia_semana=TERCA, inicio=time(14), fim=time(17))
            self.caso_maria = cadastrar_paciente(Paciente(nome="Maria Fixa"))
            servicos.definir_frequencia(self.caso_maria, frequencia=SEMANAL, dia_semana=TERCA, hora=time(15))
        with contexto.como(self.bruno.pk):
            HorarioDisponivel.objects.create(dia_semana=QUARTA, inicio=time(9), fim=time(10))


class VagasDaSemana(Base):
    def test_a_grade_menos_o_que_ja_tem_paciente(self):
        with contexto.como(self.ana.pk):
            dias = vagas_da_semana(50)
        self.assertEqual([(d.nome, [v.codigo for v in d.vagas]) for d in dias],
                         [("Terça-feira", ["1-14:00", "1-16:00"])])

    def test_sessao_que_nao_cabe_no_fim_do_bloco_nao_e_oferecida(self):
        with contexto.como(self.ana.pk):
            dias = vagas_da_semana(90)  # 14h–15h30 esbarra na Maria; 16h–17h30 passa do bloco
        self.assertEqual(dias, [])

    def test_regra_encerrada_devolve_o_horario(self):
        with contexto.como(self.ana.pk):
            servicos.definir_frequencia(self.caso_maria, frequencia=servicos.AVULSO)
            dias = vagas_da_semana(50)
        self.assertEqual([v.codigo for v in dias[0].vagas], ["1-14:00", "1-15:00", "1-16:00"])

    def test_sem_grade_nao_ha_vaga(self):
        with contexto.como(self.bruno.pk):
            HorarioDisponivel.objects.all().delete()
            self.assertEqual(vagas_da_semana(50), [])


class HorarioNoCadastro(Base):
    def setUp(self):
        super().setUp()
        self.assertTrue(self.client.login(username=self.ana.email, password=SENHA))

    def cadastrar(self, nome="Paula Nova", **horario):
        dados = {"nome": nome, "uf": ""}
        dados.update({f"horario-{campo}": valor for campo, valor in horario.items()})
        return self.client.post(reverse("pacientes:novo"), dados)

    def regra_de(self, nome):
        with contexto.como(self.ana.pk):
            return Recorrencia.objects.filter(caso__pacientes__nome=nome).first()

    def test_a_tela_mostra_os_meus_horarios_livres_e_so_os_meus(self):
        resposta = self.client.get(reverse("pacientes:novo"))
        self.assertContains(resposta, "Horário de atendimento")
        self.assertContains(resposta, 'data-dia="1" data-hora="14:00"')
        self.assertContains(resposta, 'data-dia="1" data-hora="16:00"')
        self.assertNotContains(resposta, 'data-hora="15:00"')  # é da Maria
        self.assertNotContains(resposta, 'data-hora="09:00"')  # é do Bruno

    def test_dia_da_semana_e_horario_estao_sempre_na_tela(self):
        """O usuário abriu o cadastro e não achou onde pôr o dia e a hora: a primeira versão os escondia."""
        resposta = self.client.get(reverse("pacientes:novo"))
        self.assertContains(resposta, 'name="horario-dia_semana"')
        self.assertContains(resposta, 'name="horario-hora"')
        self.assertContains(resposta, "Terça-feira")
        conteudo = resposta.content.decode()
        self.assertNotIn("hidden", conteudo[conteudo.index("data-horario-no-cadastro"):conteudo.index("<script>", conteudo.index("data-horario-no-cadastro"))])

    def test_a_edicao_do_paciente_nao_tem_o_bloco(self):
        with contexto.como(self.ana.pk):
            maria = Paciente.objects.get(nome="Maria Fixa")
        self.assertNotContains(self.client.get(reverse("pacientes:editar", args=[maria.pk])), "Horário de atendimento")

    def test_escolher_um_horario_livre_grava_a_frequencia_com_o_paciente(self):
        resposta = self.cadastrar(frequencia="SEMANAL", dia_semana="1", hora="14:00")
        self.assertEqual(resposta.status_code, 302)
        regra = self.regra_de("Paula Nova")
        self.assertEqual((regra.frequencia, regra.dia_semana, regra.hora, regra.duracao, regra.inicio),
                         ("SEMANAL", TERCA, time(14), 50, self.hoje))
        # O horário deixou de ser livre, e o paciente está na agenda.
        self.assertNotContains(self.client.get(reverse("pacientes:novo")), 'data-hora="14:00"')
        proxima_terca = self.hoje + timedelta(days=(TERCA - self.hoje.weekday()) % 7)
        with contexto.como(self.ana.pk):
            previstas = servicos.sessoes_previstas(proxima_terca, proxima_terca)
        self.assertIn("Paula Nova", [str(s.caso) for s in previstas])

    def test_na_agenda_o_horario_livre_da_lugar_ao_atendimento(self):
        """Decisão do usuário: preenchido o horário livre, ele some da agenda e o atendimento aparece no lugar."""
        terca = self.hoje + timedelta(days=(TERCA - self.hoje.weekday()) % 7 + 7)  # a terça da semana que vem
        semana = f"{reverse('atendimentos:agenda')}?visao=semana&data={terca:%Y-%m-%d}"
        antes = self.client.get(semana).content.decode()
        self.assertIn("livre · 14h", antes)
        self.assertNotIn("Paula Nova", antes)

        self.cadastrar(frequencia="SEMANAL", dia_semana="1", hora="14:00")
        depois = self.client.get(semana).content.decode()
        self.assertNotIn("livre · 14h", depois)
        self.assertIn("Paula Nova · 14h", depois)
        self.assertIn("livre · 16h", depois)  # o outro horário livre continua livre
        # E na aba Horários o trecho passa a mostrar quem o ocupa.
        self.assertContains(self.client.get(reverse("agenda:horarios")), "Paula Nova")

    def _futura_num_dia(self, dia_semana):
        """A primeira data a 20 dias ou mais que cai em `dia_semana`. Fixar o dia da semana é o que importa aqui:
        a regra só adia o começo quando a primeira sessão cai **noutro** dia (ADR-120). Com "hoje + 20" solto, o
        teste quebrava toda quarta-feira, porque hoje + 20 caía na própria terça do horário."""
        base = self.hoje + timedelta(days=20)
        return base + timedelta(days=(dia_semana - base.weekday()) % 7)

    def test_a_regra_vale_da_primeira_sessao_quando_ela_e_futura_e_noutro_dia(self):
        primeira = self._futura_num_dia(QUARTA)  # o horário fixo é terça: a quarta é exceção de verdade
        self.client.post(reverse("pacientes:novo"), {
            "nome": "Paula Futura", "uf": "", "data_primeira_sessao": primeira.isoformat(),
            "horario-frequencia": "QUINZENAL", "horario-dia_semana": "1", "horario-hora": "16:00",
            "horario-semanas_do_mes": "1E3"})
        regra = self.regra_de("Paula Futura")
        self.assertEqual((regra.frequencia, regra.inicio, regra.primeira_sessao_em), ("QUINZENAL", primeira, primeira))

    def test_primeira_sessao_futura_no_mesmo_dia_nao_adia_a_regra(self):
        """c0deed5: caindo no dia do horário fixo, a série já prevê a sessão; a regra começa hoje, para o paciente
        aparecer no painel e na agenda desde já."""
        primeira = self._futura_num_dia(TERCA)
        self.client.post(reverse("pacientes:novo"), {
            "nome": "Paula Futura", "uf": "", "data_primeira_sessao": primeira.isoformat(),
            "horario-frequencia": "QUINZENAL", "horario-dia_semana": "1", "horario-hora": "16:00",
            "horario-semanas_do_mes": "1E3"})
        regra = self.regra_de("Paula Futura")
        self.assertEqual((regra.frequencia, regra.inicio, regra.primeira_sessao_em), ("QUINZENAL", self.hoje, None))

    def test_outro_horario_fora_dos_livres(self):
        resposta = self.cadastrar(frequencia="SEMANAL", dia_semana="4", hora="08:30")
        self.assertEqual(resposta.status_code, 302)
        regra = self.regra_de("Paula Nova")
        self.assertEqual((regra.dia_semana, regra.hora), (4, time(8, 30)))

    def test_frequencia_sem_dia_e_hora_nao_cadastra(self):
        resposta = self.cadastrar(frequencia="SEMANAL")
        self.assertContains(resposta, "Informe o dia da semana em que o paciente será atendido")
        self.assertContains(resposta, "Informe o horário do atendimento")
        self.assertFalse(Paciente.objetos_todos.filter(nome="Paula Nova").exists())

    def test_nao_responder_o_bloco_nao_cadastra(self):
        resposta = self.cadastrar()
        self.assertContains(resposta, "Escolha a frequência")
        self.assertFalse(Paciente.objetos_todos.filter(nome="Paula Nova").exists())

    def test_sem_horario_fixo_cadastra_sem_regra(self):
        self.assertEqual(self.cadastrar(frequencia="AVULSO").status_code, 302)
        self.assertTrue(Paciente.objetos_todos.filter(nome="Paula Nova").exists())
        self.assertIsNone(self.regra_de("Paula Nova"))

    def test_horario_ocupado_e_recusado_e_nem_o_paciente_e_gravado(self):
        resposta = self.cadastrar(frequencia="SEMANAL", dia_semana=str(TERCA), hora="15:20")
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "Horário ocupado")
        self.assertContains(resposta, "Maria Fixa")
        self.assertFalse(Paciente.objetos_todos.filter(nome="Paula Nova").exists())
        self.assertContains(resposta, 'value="Paula Nova"')  # o que foi digitado não se perde

    def test_sem_horario_fixo_ignora_dia_e_hora_que_ficaram_nos_campos(self):
        self.assertEqual(self.cadastrar(frequencia="AVULSO", dia_semana="1", hora="15:00").status_code, 302)
        self.assertIsNone(self.regra_de("Paula Nova"))


class PrimeiraSessaoForaDoDiaFixo(Base):
    """ADR-120: "começamos nesta sexta, depois é toda terça" — e as duas coisas aparecem na agenda.

    O caso veio de uso real: a psicóloga cadastrou a paciente numa sexta, informou a primeira sessão naquele dia e
    marcou o horário fixo na terça. A sexta não aparecia em lugar nenhum, e ela relatou a agenda como vazia.
    """

    def setUp(self):
        super().setUp()
        self.assertTrue(self.client.login(username=self.ana.email, password=SENHA))
        # Um dia da semana que **não** é o do horário fixo, sempre no futuro para não esbarrar na ADR-022.
        self.primeira = self.hoje + timedelta(days=1 if self.hoje.weekday() != TERCA - 1 else 2)
        while self.primeira.weekday() == TERCA:
            self.primeira += timedelta(days=1)

    def regra_de(self, nome):
        with contexto.como(self.ana.pk):
            return Recorrencia.objects.filter(caso__pacientes__nome=nome).first()

    def cadastrar_com_primeira_sessao(self, nome="Nicolly Nova"):
        return self.client.post(reverse("pacientes:novo"), {
            "nome": nome, "uf": "", "data_primeira_sessao": self.primeira.strftime("%d/%m/%Y"),
            "horario-frequencia": SEMANAL, "horario-dia_semana": str(TERCA), "horario-hora": "16:00",
        })

    def test_a_data_informada_fica_guardada_na_regra(self):
        self.assertEqual(self.cadastrar_com_primeira_sessao().status_code, 302)
        regra = self.regra_de("Nicolly Nova")
        self.assertEqual(regra.primeira_sessao_em, self.primeira)
        self.assertEqual(regra.dia_semana, TERCA)

    def test_a_sessao_do_dia_informado_aparece_na_agenda(self):
        """O que a usuária não encontrava. A terça seguinte continua lá — é o par que prova."""
        self.cadastrar_com_primeira_sessao()
        with contexto.como(self.ana.pk):
            previstas = servicos.sessoes_previstas(self.hoje, self.hoje + timedelta(days=30))
        datas = [timezone.localtime(s.inicio).date() for s in previstas if str(s.caso) == "Nicolly Nova"]
        self.assertIn(self.primeira, datas)
        self.assertTrue([d for d in datas if d.weekday() == TERCA], "a série semanal sumiu")

    def test_da_para_cadastrar_essa_sessao_pela_tela(self):
        """Sem isto, a sessão apareceria na agenda e o clique nela devolveria 404."""
        self.cadastrar_com_primeira_sessao()
        regra = self.regra_de("Nicolly Nova")
        rota = reverse("atendimentos:cadastrar_prevista", args=[regra.pk, self.primeira.isoformat()])
        self.assertEqual(self.client.get(rota).status_code, 200)

    def test_quem_nao_informa_data_continua_sem_excecao(self):
        """A garantia de que nada muda para quem não usa isto."""
        self.client.post(reverse("pacientes:novo"), {
            "nome": "Sem Data", "uf": "",
            "horario-frequencia": SEMANAL, "horario-dia_semana": str(TERCA), "horario-hora": "16:00"})
        self.assertIsNone(self.regra_de("Sem Data").primeira_sessao_em)
