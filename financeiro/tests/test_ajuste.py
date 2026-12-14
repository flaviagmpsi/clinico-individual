"""Ajuste temporário da mensalidade (ADR-157).

O exemplo da decisão: férias de 20/12/2026 a 10/01/2027, paciente de terça, R$ 800 por mês. Dezembro tem cinco
terças e duas caem nas férias (3 de 5 → R$ 480); janeiro tem quatro e uma cai (3 de 4 → R$ 600). Fevereiro volta
aos R$ 800 sem ninguém mexer.
"""

from datetime import date, time
from decimal import Decimal

from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from agenda.models import Recorrencia
from contas.models import Psicologo
from core import contexto
from financeiro import servicos
from financeiro.models import AjusteDeMensalidade
from pacientes.models import CondicaoCobranca, Paciente
from pacientes.servicos import cadastrar_paciente

SENHA = "senha-de-teste-123"
MENSAL = CondicaoCobranca.Modalidade.MENSAL
DE, ATE = date(2026, 12, 20), date(2027, 1, 10)
DEZ, JAN, FEV = date(2026, 12, 1), date(2027, 1, 1), date(2027, 2, 1)


def criar_psicologo(email, crp):
    return Psicologo.objects.create_user(email=email, password=SENHA, nome_completo=email,
                                         crp_regiao="04", crp_numero=crp)


def mensalista(nome, *, com_frequencia=True):
    caso = cadastrar_paciente(Paciente(nome=nome), valor=Decimal("800"), modalidade=MENSAL,
                              dia_vencimento=10, vigente_desde=date(2026, 11, 1))
    if com_frequencia:
        Recorrencia.objects.create(caso=caso, frequencia=Recorrencia.Frequencia.SEMANAL,
                                   dia_semana=Recorrencia.DiaSemana.TERCA, hora=time(14), duracao=50,
                                   inicio=date(2026, 11, 1))
    return caso


class Sugestao(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ana = criar_psicologo("ana.ajuste@exemplo.com", "757575")
        with contexto.como(cls.ana.pk):
            cls.caso = mensalista("Terça Mensal")
            cls.avulso = mensalista("Sem Horário", com_frequencia=False)
            cls.por_sessao = cadastrar_paciente(Paciente(nome="Por Sessão"), valor=Decimal("200"),
                                                modalidade=CondicaoCobranca.Modalidade.POR_SESSAO,
                                                vigente_desde=date(2026, 11, 1))

    def test_proporcional_as_sessoes_que_caem_no_periodo(self):
        with contexto.como(self.ana.pk):
            meses = servicos.meses_do_ajuste(self.caso, DE, ATE)
        self.assertEqual([(m.mes, m.sessoes_no_mes, m.sessoes_no_periodo, m.sugerido) for m in meses],
                         [(DEZ, 5, 2, Decimal("480.00")), (JAN, 4, 1, Decimal("600.00"))])
        self.assertEqual(meses[0].explicacao, "3 de 5 sessões ficam fora do período")

    def test_mes_inteiro_no_periodo_sugere_zero(self):
        with contexto.como(self.ana.pk):
            (mes,) = servicos.meses_do_ajuste(self.caso, date(2027, 1, 1), date(2027, 1, 31))
        self.assertTrue(mes.mes_inteiro)
        self.assertEqual(mes.sugerido, Decimal("0"))

    def test_sem_horario_fixo_sugere_o_combinado_e_diz_por_que(self):
        with contexto.como(self.ana.pk):
            mes = servicos.meses_do_ajuste(self.avulso, DE, ATE)[0]
        self.assertTrue(mes.sem_frequencia)
        self.assertEqual(mes.sugerido, Decimal("800"))

    def test_quem_paga_por_sessao_nao_tem_mes_a_ajustar(self):
        with contexto.como(self.ana.pk):
            self.assertEqual(servicos.meses_do_ajuste(self.por_sessao, DE, ATE), [])


class Gravado(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ana = criar_psicologo("ana.ajustegrava@exemplo.com", "767676")
        with contexto.como(cls.ana.pk):
            cls.caso = mensalista("Terça Mensal")

    def test_vale_no_periodo_e_volta_sozinho_depois(self):
        with contexto.como(self.ana.pk):
            servicos.gravar_ajuste(self.caso, DE, ATE, {DEZ: Decimal("480"), JAN: Decimal("600")})
            dezembro, fevereiro = servicos.mensalidade(self.caso, 2026, 12), servicos.mensalidade(self.caso, 2027, 2)
            do_mes = [c for c in servicos.cobrancas_do_mes(2027, 1) if c.caso == self.caso][0]
            condicao = self.caso.condicao_vigente(date(2027, 1, 31))
        self.assertEqual((dezembro.devido, dezembro.ajustada, dezembro.combinado), (Decimal("480"), True, Decimal("800")))
        self.assertEqual(do_mes.devido, Decimal("600"))  # pela carga, o mesmo valor
        self.assertEqual((fevereiro.devido, fevereiro.ajustada), (Decimal("800"), False))
        self.assertEqual(condicao.valor, Decimal("800"))  # o combinado não muda

    def test_zero_nasce_quitado_e_nao_vira_pendencia(self):
        with contexto.como(self.ana.pk):
            servicos.gravar_ajuste(self.caso, JAN, date(2027, 1, 31), {JAN: Decimal("0")})
            janeiro = servicos.mensalidade(self.caso, 2027, 1)
            abertas = servicos.cobrancas_em_aberto(date(2027, 1, 20), caso=self.caso)
        self.assertTrue(janeiro.quitada)
        self.assertNotIn(JAN, [c.mes for c in abertas])

    def test_regravar_troca_e_desfazer_volta_ao_combinado(self):
        with contexto.como(self.ana.pk):
            servicos.gravar_ajuste(self.caso, DE, ATE, {DEZ: Decimal("480")})
            servicos.gravar_ajuste(self.caso, DE, ATE, {DEZ: Decimal("400")})
            self.assertEqual(AjusteDeMensalidade.objects.get().valor, Decimal("400"))
            servicos.desfazer_ajuste(AjusteDeMensalidade.objects.get())
            self.assertEqual(servicos.mensalidade(self.caso, 2026, 12).devido, Decimal("800"))


class TelaDoAjuste(TransactionTestCase):
    def setUp(self):
        self.ana = criar_psicologo("ana.telajuste@exemplo.com", "777777")
        self.bruno = criar_psicologo("bruno.telajuste@exemplo.com", "787878")
        with contexto.como(self.ana.pk):
            self.caso = mensalista("Terça Tela")
        with contexto.como(self.bruno.pk):
            self.caso_do_bruno = mensalista("Do Bruno")
        self.url = reverse("financeiro:ajuste", args=[self.caso.pk])

    def entrar(self, quem):
        self.assertTrue(self.client.login(username=quem.email, password=SENHA))

    def test_nao_recebo_mostra_a_conta_e_grava(self):
        self.entrar(self.ana)
        tela = self.client.get(self.url, {"de": DE.isoformat(), "ate": ATE.isoformat(), "recebe": "nao"})
        self.assertContains(tela, "480,00")
        self.assertContains(tela, "3 de 5 sessões ficam fora do período")
        self.client.post(self.url, {"de": DE.isoformat(), "ate": ATE.isoformat(), "recebe": "nao",
                                    "valor_2026-12": "450,00", "valor_2027-01": "600"})
        with contexto.como(self.ana.pk):
            self.assertEqual(dict(AjusteDeMensalidade.objects.values_list("mes_referencia", "valor")),
                             {DEZ: Decimal("450"), JAN: Decimal("600")})

    def test_recebo_normalmente_nao_grava_nada(self):
        self.entrar(self.ana)
        tela = self.client.get(self.url, {"de": DE.isoformat(), "ate": ATE.isoformat(), "recebe": "sim"})
        self.assertContains(tela, "Nada muda")
        with contexto.como(self.ana.pk):
            self.assertFalse(AjusteDeMensalidade.objects.exists())

    def test_caso_alheio_da_404(self):
        self.entrar(self.ana)
        url = reverse("financeiro:ajuste", args=[self.caso_do_bruno.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.post(url, {"de": DE.isoformat(), "ate": ATE.isoformat(), "valor_2026-12": "0"})
        with contexto.como(self.bruno.pk):
            self.assertFalse(AjusteDeMensalidade.objects.exists())


class AjustarTodos(TransactionTestCase):
    """O "Ajustar todos" das férias (rodada de UX de 2026-12-14): a mesma conta, todos numa tela, numa transação."""

    def setUp(self):
        self.ana = criar_psicologo("ana.todos@exemplo.com", "797979")
        self.bruno = criar_psicologo("bruno.todos@exemplo.com", "808080")
        with contexto.como(self.ana.pk):
            self.terca = mensalista("Terça Fictícia")
            self.outra = mensalista("Outra Fictícia")
            cadastrar_paciente(Paciente(nome="Por Sessão Fictícia"), valor=Decimal("200"),
                               modalidade=CondicaoCobranca.Modalidade.POR_SESSAO, vigente_desde=date(2026, 11, 1))
        with contexto.como(self.bruno.pk):
            mensalista("Do Bruno Fictício")
        self.assertTrue(self.client.login(username=self.ana.email, password=SENHA))
        self.url = reverse("financeiro:ajuste_ferias")
        self.periodo = {"de": DE.isoformat(), "ate": ATE.isoformat()}

    def test_lista_so_quem_paga_por_mes_com_a_sugestao_e_marcado(self):
        tela = self.client.get(self.url, self.periodo)
        self.assertEqual([caso for caso, _, marcado in tela.context["linhas"] if marcado], [self.outra, self.terca])
        self.assertContains(tela, "480,00")
        self.assertNotContains(tela, "Por Sessão Fictícia")
        self.assertNotContains(tela, "Do Bruno Fictício")

    def test_salva_so_os_marcados(self):
        self.client.post(self.url, {**self.periodo, "ajustar": [str(self.terca.pk)],
                                    f"valor_{self.terca.pk}_2026-12": "480,00", f"valor_{self.terca.pk}_2027-01": "0",
                                    f"valor_{self.outra.pk}_2026-12": "1", f"valor_{self.outra.pk}_2027-01": "1"})
        with contexto.como(self.ana.pk):
            gravados = set(AjusteDeMensalidade.objects.values_list("caso_id", "mes_referencia", "valor"))
        self.assertEqual(gravados, {(self.terca.pk, DEZ, Decimal("480")), (self.terca.pk, JAN, Decimal("0"))})

    def test_valor_errado_nao_grava_nenhum(self):
        valores = {f"valor_{self.terca.pk}_2026-12": "480", f"valor_{self.terca.pk}_2027-01": "600",
                   f"valor_{self.outra.pk}_2026-12": "abc", f"valor_{self.outra.pk}_2027-01": "600"}
        marcados = [str(self.terca.pk), str(self.outra.pk)]
        resposta = self.client.post(self.url, {**self.periodo, "ajustar": marcados, **valores})
        self.assertContains(resposta, "precisa ser um número")
        with contexto.como(self.ana.pk):
            self.assertFalse(AjusteDeMensalidade.objects.exists())
