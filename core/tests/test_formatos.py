"""O dinheiro escrito do jeito brasileiro, num lugar só (`core.formatos.reais`)."""

from decimal import Decimal

from django.template import Context, Template
from django.test import SimpleTestCase

from core.formatos import reais


class Reais(SimpleTestCase):
    def test_milhar_com_ponto_e_centavos_com_virgula(self):
        self.assertEqual(reais(Decimal("4030.01")), "R$ 4.030,01")
        self.assertEqual(reais(Decimal("1234567.8")), "R$ 1.234.567,80")

    def test_valor_pequeno_e_zero(self):
        self.assertEqual(reais(Decimal("7.5")), "R$ 7,50")
        self.assertEqual(reais(0), "R$ 0,00")

    def test_negativo_leva_o_sinal_antes(self):
        self.assertEqual(reais(Decimal("-120.5")), "-R$ 120,50")
        self.assertEqual(reais(Decimal("-0.004")), "R$ 0,00")

    def test_arredonda_meio_centavo_para_cima(self):
        self.assertEqual(reais(Decimal("10.005")), "R$ 10,01")

    def test_texto_no_jeito_brasileiro_ou_com_ponto(self):
        self.assertEqual(reais("1.200,00"), "R$ 1.200,00")
        self.assertEqual(reais("49.9"), "R$ 49,90")

    def test_o_que_nao_e_valor_volta_como_veio(self):
        self.assertEqual(reais("abc"), "abc")
        self.assertEqual(reais(None), "")

    def test_o_filtro_do_template_usa_a_mesma_funcao(self):
        saida = Template("{% load formatos %}{{ v|reais }}").render(Context({"v": Decimal("4030.01")}))
        self.assertEqual(saida, "R$ 4.030,01")
