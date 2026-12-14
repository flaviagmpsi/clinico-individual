"""Os cartões da lista de pacientes (ADR-109), na rodada de UX de 2026-12-14.

- `SituacaoDoCartao` — em escala de gravidade: em dia, atenção (vence em até três dias, ou sessão na folga) e
  atrasado, com o texto que o cartão mostra.
- `PresencaDoCartao` — o mês e desde o início, os mesmos números da ficha.
- `TelaDaLista` — o que chega à tela, e o isolamento entre psicólogos.

Setembro de 2026, conferido: 1º/09 é terça. Nomes e dados fictícios.
"""

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from atendimentos import servicos as agenda
from atendimentos.models import Consulta
from contas.models import Psicologo
from core import contexto
from financeiro import servicos as financeiro
from financeiro.models import Pagamento
from indicadores import estatisticas
from indicadores.fichas import fichas
from indicadores.periodo import MESES_POR_EXTENSO, Periodo
from pacientes.models import CondicaoCobranca, Paciente
from pacientes.servicos import cadastrar_paciente

SENHA = "senha-de-teste-123"
MENSAL = CondicaoCobranca.Modalidade.MENSAL
E = Consulta.Estado


def setembro(dia):
    return date(2026, 9, dia)


def as_10h(dia):
    return timezone.make_aware(datetime.combine(dia, time(10)))


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ana = Psicologo.objects.create_user(
            email="ana.cartoes@exemplo.com", password=SENHA, nome_completo="Ana Cartões",
            cpf="31313131313", telefone="31988887777", crp_regiao="04", crp_numero="737373")
        with contexto.como(cls.ana.pk):
            # Mensalista de R$ 500, vencendo todo dia 10, a partir de setembro: só a de setembro existe.
            cls.mensalista = Paciente(nome="Mensalista Fictícia")
            cls.caso_mensal = cadastrar_paciente(cls.mensalista, valor=Decimal("500"), modalidade=MENSAL,
                                                 dia_vencimento=10, vigente_desde=setembro(1))
            # Por sessão, R$ 200: uma sessão realizada em 03/09.
            cls.por_sessao = Paciente(nome="Por Sessão Fictício")
            cls.caso_sessao = cadastrar_paciente(cls.por_sessao, valor=Decimal("200"), vigente_desde=date(2026, 1, 1))
            agenda.cadastrar_avulsa(cls.caso_sessao, estado=E.REALIZADA, inicio=as_10h(setembro(3)))

    def ficha(self, paciente, hoje):
        with contexto.como(self.ana.pk):
            return fichas([paciente], hoje)[0]


class SituacaoDoCartao(Base):
    def test_mensalidade_longe_do_vencimento_e_a_receber_neutro(self):
        ficha = self.ficha(self.mensalista, setembro(5))
        self.assertEqual(ficha.situacao, "em-dia")
        self.assertEqual((ficha.a_receber, ficha.atencao), (Decimal("500"), ()))

    def test_mensalidade_nos_tres_dias_antes_do_vencimento_e_atencao(self):
        for dia, texto in ((7, "R$ 500,00 vence em 3 dias"), (8, "R$ 500,00 vence em 2 dias"),
                           (9, "R$ 500,00 vence amanhã"), (10, "R$ 500,00 vence hoje")):
            with self.subTest(dia=dia):
                ficha = self.ficha(self.mensalista, setembro(dia))
                self.assertEqual(ficha.situacao, "atencao")
                self.assertEqual(ficha.texto_da_atencao, texto)
                # O que está em atenção não se repete no "a receber" neutro.
                self.assertEqual(ficha.a_receber, Decimal("0"))

    def test_no_dia_seguinte_ao_vencimento_e_atrasado(self):
        ficha = self.ficha(self.mensalista, setembro(11))
        self.assertEqual(ficha.situacao, "atrasado")
        self.assertEqual(ficha.texto_do_atraso, "R$ 500,00 atrasado há 1 dia")
        self.assertEqual(self.ficha(self.mensalista, setembro(16)).texto_do_atraso, "R$ 500,00 atrasado há 6 dias")

    def test_sessao_na_folga_e_atencao_e_depois_atrasado(self):
        """ADR-123: a sessão só vira alerta três dias depois; nesse meio tempo ela é atenção, com a data."""
        ficha = self.ficha(self.por_sessao, setembro(4))
        self.assertEqual(ficha.situacao, "atencao")
        self.assertEqual(ficha.texto_da_atencao, "R$ 200,00 da sessão de 03/09")
        atrasada = self.ficha(self.por_sessao, setembro(6))
        self.assertEqual(atrasada.situacao, "atrasado")
        self.assertEqual(atrasada.texto_do_atraso, "R$ 200,00 atrasado há 3 dias")

    def test_atraso_e_atencao_juntos_o_pior_manda_e_os_dois_aparecem(self):
        with contexto.como(self.ana.pk):
            agenda.cadastrar_avulsa(self.caso_sessao, estado=E.REALIZADA, inicio=as_10h(setembro(8)))
        ficha = self.ficha(self.por_sessao, setembro(9))
        self.assertEqual(ficha.situacao, "atrasado")
        self.assertEqual(ficha.texto_do_atraso, "R$ 200,00 atrasado há 6 dias")
        self.assertEqual(ficha.texto_da_atencao, "R$ 200,00 da sessão de 08/09")

    def test_pago_fica_em_dia(self):
        with contexto.como(self.ana.pk):
            financeiro.registrar_pagamento_mensalidade(self.caso_mensal, ano=2026, mes=9, valor=Decimal("500"),
                                                       data=setembro(8), forma=Pagamento.Forma.PIX)
        ficha = self.ficha(self.mensalista, setembro(9))
        self.assertEqual((ficha.situacao, ficha.em_aberto, ficha.atencao, ficha.a_receber),
                         ("em-dia", Decimal("0"), (), Decimal("0")))


class PresencaDoCartao(Base):
    def test_mes_e_desde_o_inicio_sao_os_da_ficha(self):
        with contexto.como(self.ana.pk):
            agenda.cadastrar_avulsa(self.caso_sessao, estado=E.FALTOU, inicio=as_10h(date(2026, 8, 27)))
            ficha = fichas([self.por_sessao], setembro(20))[0]
            mes_da_ficha = estatisticas.presenca_do_paciente(self.por_sessao, Periodo(2026, 9))
            total_da_ficha = estatisticas.presenca_do_paciente(self.por_sessao)
        self.assertEqual((ficha.presenca_mes.percentual, ficha.presenca_total.percentual), (100, 50))
        self.assertEqual((ficha.presenca_mes, ficha.presenca_total), (mes_da_ficha, total_da_ficha))


class TelaDaLista(TransactionTestCase):
    """Na tela, com a data de hoje de verdade: o que importa é o que chega ao HTML."""

    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email="ana.lista@exemplo.com", password=SENHA, nome_completo="Ana Lista",
            cpf="41414141414", telefone="31988887777", crp_regiao="04", crp_numero="747474")
        self.bruno = Psicologo.objects.create_user(
            email="bruno.lista@exemplo.com", password=SENHA, nome_completo="Bruno Lista",
            cpf="51515151515", telefone="31988887777", crp_regiao="04", crp_numero="757575")
        hoje = timezone.localdate()
        with contexto.como(self.ana.pk):
            caso = cadastrar_paciente(Paciente(nome="Atrasada Fictícia"), valor=Decimal("300"),
                                      vigente_desde=date(2026, 1, 1))
            agenda.cadastrar_avulsa(caso, estado=E.REALIZADA,
                                    inicio=as_10h(hoje - timedelta(days=6)))
            cadastrar_paciente(Paciente(nome="Sem Sessão Fictícia"))
        with contexto.como(self.bruno.pk):
            alheio = cadastrar_paciente(Paciente(nome="Paciente do Bruno"), valor=Decimal("900"),
                                        vigente_desde=date(2026, 1, 1))
            agenda.cadastrar_avulsa(alheio, estado=E.REALIZADA, inicio=as_10h(hoje - timedelta(days=9)))

    def test_cartao_atrasado_com_texto_e_presenca_dos_dois_recortes(self):
        self.assertTrue(self.client.login(username=self.ana.email, password=SENHA))
        resposta = self.client.get(reverse("pacientes:lista"))
        self.assertContains(resposta, "R$ 300,00 atrasado há 6 dias")
        self.assertContains(resposta, "selo-atrasado")
        self.assertContains(resposta, "presença desde o início")
        self.assertContains(resposta, "Desde o início")
        self.assertContains(resposta, MESES_POR_EXTENSO[timezone.localdate().month - 1].capitalize())
        self.assertNotContains(resposta, "Paciente do Bruno")
        self.assertNotContains(resposta, "R$ 900,00")
