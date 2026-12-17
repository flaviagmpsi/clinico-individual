"""A concordância de gênero (`core.generos`) e as datas em minúscula (escrita de interface, 2026-12-17)."""

from datetime import date
from types import SimpleNamespace

from django.template import Context, Template
from django.test import SimpleTestCase
from django.utils import translation
from django.utils.formats import date_format

from core.generos import generizar, tratamento_de


class Generizar(SimpleTestCase):
    def test_escolhe_a_forma_pelo_tratamento(self):
        for tratamento, esperado in (("feminino", "Bem-vinda"), ("masculino", "Bem-vindo"), ("neutro", "Boas-vindas")):
            alguem = SimpleNamespace(tratamento=tratamento)
            self.assertEqual(generizar(alguem, "Bem-vinda", "Bem-vindo", "Boas-vindas"), esperado)

    def test_sem_tratamento_conhecido_e_neutro(self):
        # Visitante anônimo, objeto sem o atributo, valor estranho: nunca se chuta um gênero.
        for alguem in (None, object(), SimpleNamespace(tratamento="outro"), ""):
            self.assertEqual(tratamento_de(alguem), "neutro")

    def test_aceita_o_proprio_valor(self):
        self.assertEqual(generizar("feminino", "a", "o", "-"), "a")

    def test_tag_de_template(self):
        modelo = Template('{% load generos %}{% generizar pessoa "Esta paciente" "Este paciente" "Este cadastro" %}')
        for tratamento, esperado in (("feminino", "Esta paciente"), ("neutro", "Este cadastro")):
            pessoa = SimpleNamespace(tratamento=tratamento)
            self.assertEqual(modelo.render(Context({"pessoa": pessoa})), esperado)


class DatasEmMinuscula(SimpleTestCase):
    """O catálogo de `locale/` passa na frente do Django: mês e dia da semana saem em minúscula em todo lugar."""

    def setUp(self):
        translation.activate("pt-br")

    def test_mes_e_dia_da_semana(self):
        dia = date(2026, 12, 14)
        self.assertEqual(date_format(dia, r"l, j \d\e F \d\e Y"), "segunda-feira, 14 de dezembro de 2026")
        self.assertEqual(date_format(dia), "14 de dezembro de 2026")
        self.assertEqual(date_format(dia, "D"), "seg")
        self.assertEqual(date_format(date(2026, 12, 19), "D"), "sáb")

    def test_capfirst_abre_o_titulo(self):
        saida = Template('{{ d|date:"F \\d\\e Y"|capfirst }}').render(Context({"d": date(2026, 12, 14)}))
        self.assertEqual(saida, "Dezembro de 2026")

    def test_o_resto_da_traducao_continua_a_do_django(self):
        self.assertEqual(translation.gettext("This field is required."), "Este campo é obrigatório.")
