"""Gênero do paciente em lista fechada, a conversão do que já estava guardado e a concordância dos textos
(escrita de interface, 2026-12-17)."""

import importlib

from django.test import SimpleTestCase

from pacientes.models import Paciente

migracao = importlib.import_module("pacientes.migrations.0016_tratamento_nos_textos")


class ConversaoDoTextoLivre(SimpleTestCase):
    def test_as_sugestoes_antigas_viram_a_opcao(self):
        casos = {
            "Mulher cisgênero": "MULHER", "Mulher transgênero": "MULHER", "feminino": "MULHER", "F": "MULHER",
            "Homem cisgênero": "HOMEM", "Homem transgênero": "HOMEM", "Masculino": "HOMEM",
            "Pessoa não binária": "NAO_BINARIO", "não-binário": "NAO_BINARIO",
            "gênero fluido": "GENERO_FLUIDO",
            "Prefiro não informar": "NAO_INFORMA",
        }
        for bruto, codigo in casos.items():
            self.assertEqual(migracao.codigo_do_texto(bruto), codigo, bruto)

    def test_o_que_nao_cabe_vira_outro(self):
        self.assertEqual(migracao.codigo_do_texto("Agênero"), "OUTRO")

    def test_vazio_continua_vazio(self):
        self.assertEqual(migracao.codigo_do_texto("   "), "")


class Concordancia(SimpleTestCase):
    def test_so_mulher_e_homem_mudam_o_texto(self):
        esperado = {"MULHER": "feminino", "HOMEM": "masculino", "NAO_BINARIO": "neutro", "GENERO_FLUIDO": "neutro",
                    "OUTRO": "neutro", "NAO_INFORMA": "neutro", "": "neutro"}
        for genero, tratamento in esperado.items():
            self.assertEqual(Paciente(genero=genero).tratamento, tratamento, genero)

    def test_estado_civil_concorda_com_o_paciente(self):
        self.assertEqual(Paciente(genero="MULHER", estado_civil="SOLTEIRO").estado_civil_exibido, "Solteira")
        self.assertEqual(Paciente(genero="HOMEM", estado_civil="VIUVO").estado_civil_exibido, "Viúvo")
        self.assertEqual(Paciente(genero="", estado_civil="CASADO").estado_civil_exibido, "Casada ou casado")
        self.assertEqual(Paciente(genero="MULHER", estado_civil="UNIAO_ESTAVEL").estado_civil_exibido, "União estável")
        self.assertEqual(Paciente(estado_civil="").estado_civil_exibido, "")

    def test_o_valor_guardado_do_estado_civil_nao_muda(self):
        self.assertEqual(Paciente.EstadoCivil.SOLTEIRO.value, "SOLTEIRO")

    def test_genero_exibido_usa_o_qual_de_outro(self):
        self.assertEqual(Paciente(genero="OUTRO", genero_descricao="Agênero").genero_exibido, "Agênero")
        self.assertEqual(Paciente(genero="OUTRO").genero_exibido, "Outro")
        self.assertEqual(Paciente(genero="MULHER").genero_exibido, "Mulher")


class QualSoParaOutro(SimpleTestCase):
    def test_qual_some_quando_o_genero_nao_e_outro(self):
        paciente = Paciente(nome="Teste", genero="MULHER", genero_descricao="sobra de antes", pais="Brasil")
        paciente.clean()
        self.assertEqual(paciente.genero_descricao, "")

