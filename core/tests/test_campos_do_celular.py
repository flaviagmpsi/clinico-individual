"""Os campos no celular (ADR-167): o teclado certo e o autocompletar só onde a pessoa preenche os próprios dados."""

from decimal import Decimal

from django.test import SimpleTestCase

from contas.forms import IdentificacaoForm, LoginForm
from financeiro.forms import PagamentoForm
from pacientes.forms import PacienteForm, ResponsavelLegalForm
from pacientes.forms_convite import CadastroPeloPacienteForm


def atributos(form, campo):
    return form.fields[campo].widget.attrs


class AutocompletarSoNosProprios(SimpleTestCase):
    def test_a_conta_oferece_os_dados_de_quem_atende(self):
        self.assertEqual(atributos(IdentificacaoForm(), "telefone")["autocomplete"], "tel")
        self.assertEqual(atributos(LoginForm(), "password")["autocomplete"], "current-password")

    def test_o_cadastro_de_paciente_nao_oferece_os_dados_de_quem_atende(self):
        for campo in ("nome", "telefone", "email", "cep", "logradouro"):
            self.assertEqual(atributos(PacienteForm(), campo)["autocomplete"], "off", campo)
        self.assertEqual(atributos(ResponsavelLegalForm(), "telefone")["autocomplete"], "off")

    def test_no_link_de_cadastro_o_paciente_preenche_os_dele_e_nao_os_dos_outros(self):
        form = CadastroPeloPacienteForm()
        self.assertEqual(atributos(form, "telefone")["autocomplete"], "tel")
        self.assertEqual(atributos(form, "cep")["autocomplete"], "postal-code")
        self.assertEqual(atributos(form, "resp_telefone")["autocomplete"], "off")
        self.assertEqual(atributos(form, "emergencia1_telefone")["autocomplete"], "off")


class TecladoCerto(SimpleTestCase):
    def test_telefone_abre_o_teclado_de_telefone(self):
        # O Django tira o `type` dos atributos e o guarda em `input_type`.
        self.assertEqual(PacienteForm().fields["telefone"].widget.input_type, "tel")
        self.assertEqual(IdentificacaoForm().fields["telefone"].widget.input_type, "tel")

    def test_o_valor_do_pagamento_usa_a_mascara_de_dinheiro(self):
        valor = atributos(PagamentoForm(), "valor")
        self.assertEqual(valor["inputmode"], "numeric")
        self.assertEqual(valor["data-mascara"], "valor")

    def test_o_valor_mascarado_chega_como_numero(self):
        form = PagamentoForm(data={"valor": "1.200,50", "data": "2026-12-10", "forma": "PIX", "recibo_emitido": "sim"})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["valor"], Decimal("1200.50"))

    def test_o_valor_inicial_ja_vem_com_virgula(self):
        self.assertIn('value="220,00"', str(PagamentoForm(initial={"valor": Decimal("220")})["valor"]))
