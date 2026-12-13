"""Horas de trabalho de verdade, semana a semana e mês a mês (ADR-161).

O cenário é um dezembro de 2026 inteiro, visto de **quarta, 16/12, ao meio-dia**. Dezembro começa numa terça.

| Quem | Quando | Minutos |
|---|---|---|
| Paciente semanal | toda terça, 14h | 50 |
| Paciente quinzenal (1ª e 3ª) | quartas 2/12 e 16/12, 9h | 60 |
| Supervisão (é trabalho) | toda segunda, 10h | 90 |
| Médico (não é trabalho) | sexta 18/12, 8h | 60 |
| Avulsa marcada | quinta 24/12, 15h | 50 |

Registradas: terça 1/12 realizada, terça 8/12 falta, quarta 2/12 realizada. A terça 15/12 e a quarta 16/12 (9h)
já passaram e ninguém registrou.
"""

from datetime import date, datetime, time
from decimal import Decimal

from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from agenda.models import Compromisso, Recorrencia
from atendimentos import servicos as agenda
from atendimentos.models import Consulta
from contas.models import Psicologo
from core import contexto
from indicadores import horas, relatorios
from indicadores.periodo import Periodo
from pacientes.models import Paciente
from pacientes.servicos import cadastrar_paciente

E = Consulta.Estado
AGORA = timezone.make_aware(datetime(2026, 12, 16, 12, 0))


def _momento(dia, hora):
    return timezone.make_aware(datetime.combine(dia, time(hora)))


class Calendario(SimpleTestCase):
    def test_semanas_cortadas_na_virada_do_mes(self):
        self.assertEqual(date(2026, 12, 1).weekday(), 1)  # terça: a primeira semana começa em novembro
        self.assertEqual(horas.semanas_do_mes(2026, 12), [
            (date(2026, 12, 1), date(2026, 12, 6)), (date(2026, 12, 7), date(2026, 12, 13)),
            (date(2026, 12, 14), date(2026, 12, 20)), (date(2026, 12, 21), date(2026, 12, 27)),
            (date(2026, 12, 28), date(2026, 12, 31))])

    def test_mes_que_comeca_no_domingo_tem_uma_semana_de_um_dia(self):
        self.assertEqual(horas.semanas_do_mes(2026, 11)[0], (date(2026, 11, 1), date(2026, 11, 1)))

    def test_escrita(self):
        self.assertEqual([horas.escrever(m) for m in (0, 50, 60, 290)], ["0h", "0h50", "1h", "4h50"])


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ana = Psicologo.objects.create_user(
            email="ana.horas@exemplo.com", password="senha-de-teste-123", nome_completo="Ana",
            crp_regiao="04", crp_numero="767878")
        cls.bruno = Psicologo.objects.create_user(
            email="bruno.horas@exemplo.com", password="senha-de-teste-123", nome_completo="Bruno",
            crp_regiao="04", crp_numero="787979")
        with contexto.como(cls.ana.pk):
            semanal = cadastrar_paciente(Paciente(nome="Marcos"), valor=Decimal("200"))
            quinzenal = cadastrar_paciente(Paciente(nome="Júlia"), valor=Decimal("200"))
            terca = Recorrencia.objects.create(caso=semanal, frequencia=Recorrencia.Frequencia.SEMANAL, dia_semana=1,
                                               hora=time(14), duracao=50, inicio=date(2026, 11, 1))
            quarta = Recorrencia.objects.create(caso=quinzenal, frequencia=Recorrencia.Frequencia.QUINZENAL,
                                                dia_semana=2, hora=time(9), duracao=60, inicio=date(2026, 11, 1),
                                                semanas_do_mes="1E3")
            Compromisso.objects.create(titulo="Supervisão", trabalho=True, frequencia="SEMANAL", dia_semana=0,
                                       hora=time(10), duracao=90, inicio=date(2026, 11, 1))
            Compromisso.objects.create(titulo="Médico", trabalho=False, frequencia="UNICO", dia_semana=None,
                                       hora=time(8), duracao=60, inicio=date(2026, 12, 18))
            agenda.cadastrar_prevista(terca, date(2026, 12, 1), estado=E.REALIZADA, agora=AGORA)
            agenda.cadastrar_prevista(terca, date(2026, 12, 8), estado=E.FALTOU, agora=AGORA)
            agenda.cadastrar_prevista(quarta, date(2026, 12, 2), estado=E.REALIZADA, agora=AGORA)
            agenda.cadastrar_avulsa(semanal, estado=E.AGENDADA, inicio=_momento(date(2026, 12, 24), 15), agora=AGORA)


class MesSemanaASemana(Base):
    def setUp(self):
        with contexto.como(self.ana.pk):
            self.mes = horas.do_mes(2026, 12, AGORA)

    def test_cada_semana_tem_as_horas_que_teve_de_verdade(self):
        """A quinzenal aparece: a 1ª semana tem a sessão dela, a 2ª não. Nada de média."""
        totais = [(f.rotulo, f.horas.total) for f in self.mes.partes]
        self.assertEqual(totais, [("1 a 6 de dez", 110), ("7 a 13 de dez", 90), ("14 a 20 de dez", 200),
                                  ("21 a 27 de dez", 190), ("28 a 31 de dez", 140)])

    def test_feito_por_registrar_e_pela_frente_ficam_separados(self):
        semana_de_hoje = self.mes.partes[2]
        self.assertTrue(semana_de_hoje.atual)
        self.assertEqual((semana_de_hoje.horas.feitas, semana_de_hoje.horas.por_registrar,
                          semana_de_hoje.horas.pela_frente), (90, 110, 0))

    def test_as_semanas_somam_o_mes(self):
        total = self.mes.total
        self.assertEqual(sum(f.horas.total for f in self.mes.partes), total.total)
        self.assertEqual((total.feitas, total.por_registrar, total.pela_frente), (290, 110, 330))
        self.assertEqual((total.em_sessao, total.em_outros), (370, 360))

    def test_falta_e_o_que_nao_e_trabalho_nao_contam(self):
        # 8/12: a falta da terça não entra; a supervisão de segunda, sim.
        self.assertEqual(self.mes.partes[1].horas.em_sessao, 0)
        # 18/12: o médico ocupa a agenda e não aparece na conta da semana dele.
        self.assertEqual(self.mes.partes[2].horas.em_outros, 90)


class MudaComAAgenda(Base):
    def test_compromisso_novo_entra_na_hora_e_tirado_sai(self):
        with contexto.como(self.ana.pk):
            antes = horas.semana_e_mes(date(2026, 12, 23), AGORA).semana.horas.total
            reuniao = Compromisso.objects.create(titulo="Reunião", trabalho=True, frequencia="UNICO",
                                                 dia_semana=None, hora=time(17), duracao=60,
                                                 inicio=date(2026, 12, 23))
            com_reuniao = horas.semana_e_mes(date(2026, 12, 23), AGORA).semana.horas.total
            reuniao.delete()
            depois = horas.semana_e_mes(date(2026, 12, 23), AGORA).semana.horas.total
        self.assertEqual((antes, com_reuniao, depois), (190, 250, 190))

    def test_registrar_a_falta_tira_a_hora_por_registrar(self):
        with contexto.como(self.ana.pk):
            terca = Recorrencia.objects.get(dia_semana=1)
            agenda.cadastrar_prevista(terca, date(2026, 12, 15), estado=E.FALTOU, agora=AGORA)
            semana = horas.do_mes(2026, 12, AGORA).partes[2]
        self.assertEqual((semana.horas.por_registrar, semana.horas.total), (60, 150))


class SemanaEMes(Base):
    def test_a_semana_e_inteira_mesmo_atravessando_o_mes(self):
        with contexto.como(self.ana.pk):
            agora = horas.semana_e_mes(date(2026, 12, 30), AGORA, proximas=1)
        self.assertEqual((agora.semana.de, agora.semana.ate), (date(2026, 12, 28), date(2027, 1, 3)))
        self.assertEqual(agora.semana.horas.total, 140)
        self.assertEqual(agora.mes.horas.total, 730)
        self.assertEqual([f.rotulo for f in agora.todas], ["28 de dez a 3 de jan", "4 a 10 de jan"])

    def test_titulos_dizem_se_e_agora(self):
        with contexto.como(self.ana.pk):
            hoje = horas.semana_e_mes(date(2026, 12, 16), AGORA)
            outro = horas.semana_e_mes(date(2026, 11, 10), AGORA)
        self.assertEqual([t for t, _ in hoje.pares], ["Nesta semana", "Neste mês (dezembro)"])
        self.assertEqual([t for t, _ in outro.pares], ["Semana de 9 a 15 de nov", "Em novembro de 2026"])


class Relatorio(Base):
    """O relatório atesta o feito: hora prevista não é hora trabalhada."""

    def test_mensal_traz_so_o_feito_semana_a_semana(self):
        with contexto.como(self.ana.pk):
            agenda_do_mes = horas.do_mes(2026, 12, AGORA)
        r = type("R", (), {"agenda": type("A", (), {"horas": agenda_do_mes, "dia_mais_cheio": None,
                                                     "horario_mais_usado": None})()})()
        texto = relatorios._bloco_agenda(r)
        self.assertIn("Horas trabalhadas no mês: 4h50 (1h50 em sessão e 3h em outros trabalhos).", texto)
        self.assertIn("Semana a semana:", texto)
        self.assertIn("14 a 20 de dez: 1h30", texto)
        self.assertIn("21 a 27 de dez: 0h", texto)
        self.assertIn("Há ainda 1h50 de sessões por registrar", texto)

    def test_anual_traz_mes_a_mes_sem_semanas(self):
        with contexto.como(self.ana.pk):
            ano = horas.do_periodo(Periodo(2026, None), AGORA)
        self.assertEqual(len(ano.partes), 12)
        self.assertEqual(ano.partes[11].rotulo, "Dezembro")
        self.assertEqual(ano.partes[11].horas.feitas, 290)
        self.assertEqual(ano.total.feitas, sum(f.horas.feitas for f in ano.partes))


class Isolamento(Base):
    def test_as_horas_de_outra_psicologa_nao_aparecem(self):
        with contexto.como(self.bruno.pk):
            self.assertEqual(horas.do_mes(2026, 12, AGORA).total.total, 0)
