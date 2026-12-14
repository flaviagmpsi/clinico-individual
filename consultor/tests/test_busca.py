"""A busca no acervo e a trava do banco sobre ele (ADR-149, ADR-151)."""

from datetime import date
from unittest import mock

from django.db import connection, transaction
from django.db.utils import ProgrammingError
from django.test import SimpleTestCase, TestCase

from consultor import busca, curadoria
from consultor.models import Documento
from consultor.tests import ComAssuntos
from core import db

CODIGO = """Art. 9º É dever do psicólogo respeitar o sigilo profissional a fim de proteger, por meio da \
confidencialidade, a intimidade das pessoas, grupos ou organizações, a que tenha acesso no exercício profissional.
Art. 10. Nas situações em que se configure conflito entre as exigências decorrentes do disposto no Art. 9º e as \
afirmações dos princípios fundamentais deste Código, excetuando-se os casos previstos em lei, o psicólogo poderá \
decidir pela quebra de sigilo, baseando sua decisão na busca do menor prejuízo.
Art. 20. O psicólogo, ao promover publicamente seus serviços, por quaisquer meios, individual ou coletivamente, \
informará o seu nome completo, o CRP e seu número de registro."""


def guardar(citacao, texto=CODIGO, publicar=True, **extra):
    with curadoria.como_curadoria():
        documento, _ = curadoria.guardar_norma(
            citacao=citacao, titulo=f"Título de {citacao}", texto=texto, area=Documento.Area.ETICA,
            autoridade="CFP", publicar_ja=publicar, **extra)
    return documento


class Fusao(SimpleTestCase):
    def test_quem_aparece_nas_duas_listas_sobe(self):
        fundidos = busca.fundir([1, 2, 3], [3, 4])
        self.assertEqual(fundidos[0][0], 3)

    def test_empate_desfeito_pelo_id_para_a_ordem_ser_estavel(self):
        self.assertEqual([i for i, _ in busca.fundir([5], [4])], [4, 5])


class Busca(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.codigo = guardar("Código de Ética")

    def test_acha_pela_palavra_sem_acento_e_cita_o_dispositivo(self):
        resultado = busca.buscar("quebra de sigilo")
        self.assertTrue(resultado.resultados)
        self.assertEqual(resultado.resultados[0].trecho.citacao, "Código de Ética, Art. 10")

    def test_acento_digitado_ou_nao_da_no_mesmo(self):
        com = [r.trecho.id for r in busca.buscar("psicólogo publicidade serviços").resultados]
        sem = [r.trecho.id for r in busca.buscar("psicologo publicidade servicos").resultados]
        self.assertEqual(com, sem)

    def test_pergunta_sem_nada_no_acervo_volta_vazia(self):
        """É daqui que sai o "não encontrei" da resposta."""
        self.assertEqual(busca.buscar("alíquota do imposto sobre grandes fortunas").resultados, [])

    def test_pergunta_vazia_nao_consulta(self):
        self.assertEqual(busca.buscar("   ").resultados, [])

    def test_rascunho_nao_entra(self):
        guardar("Rascunho qualquer", texto="Art. 1º Telepatia é proibida.", publicar=False)
        self.assertEqual(busca.buscar("telepatia").resultados, [])

    def test_revogado_so_entra_quando_pedido(self):
        antigo = guardar("Res. antiga", texto="Art. 1º O atendimento por correspondência exige cadastro.")
        with curadoria.como_curadoria():
            curadoria.revogar(antigo, em=date(2024, 1, 1))
        self.assertEqual(busca.buscar("correspondência").resultados, [])
        self.assertTrue(busca.buscar("correspondência", incluir_revogados=True).resultados)

    def test_sem_vetor_degrada_para_palavra_e_avisa(self):
        with mock.patch.object(busca, "vetor_disponivel", return_value=False):
            resultado = busca.buscar("sigilo")
        self.assertEqual(resultado.modo, "palavra")
        self.assertIn("só por palavra", resultado.aviso)
        self.assertTrue(resultado.resultados)

    def test_ia_fora_do_ar_nao_derruba_a_busca(self):
        def falhar(_):
            raise busca.ia.IAIndisponivel("sem rede")
        with mock.patch.object(busca, "vetor_disponivel", return_value=True), \
                mock.patch.object(busca.ia, "disponivel", return_value=True), \
                mock.patch.object(busca.ia, "vetorizar", side_effect=falhar):
            resultado = busca.buscar("sigilo")
        self.assertEqual(resultado.modo, "palavra")
        self.assertTrue(resultado.resultados)


class Curadoria(TestCase):
    def test_mudar_o_texto_recorta_e_volta_a_rascunho(self):
        documento = guardar("Código", texto="Art. 1º Um.")
        self.assertTrue(documento.publicado)
        documento = guardar("Código", texto="Art. 1º Um.\nArt. 2º Dois.", publicar=False)
        self.assertFalse(documento.publicado)
        self.assertEqual(documento.trechos.count(), 2)

    def test_nao_publica_sem_trechos(self):
        with curadoria.como_curadoria():
            documento = Documento.objects.create(
                citacao="Vazio", titulo="Vazio", tipo=Documento.Tipo.MATERIAL, area_id=Documento.Area.ETICA,
                autoridade="Time", licenca=Documento.Licenca.PROPRIO, texto="sem nada")
            with self.assertRaises(curadoria.NaoPublicavel):
                curadoria.publicar(documento)

    def test_obra_protegida_so_entra_como_ficha(self):
        with curadoria.como_curadoria():
            documento = Documento.objects.create(
                citacao="Livro", titulo="Livro", tipo=Documento.Tipo.MATERIAL, area_id=Documento.Area.TEORIA,
                autoridade="Editora", licenca=Documento.Licenca.SO_FICHA, texto="# Capítulo\nTexto do livro.")
            curadoria.recortar(documento)
            with self.assertRaises(curadoria.NaoPublicavel):
                curadoria.publicar(documento)


class TravaDoBanco(ComAssuntos):
    """Todo mundo lê; só a curadoria escreve. SQL cru de propósito: é a terceira camada que se verifica."""

    def setUp(self):
        if connection.vendor != "postgresql":
            self.skipTest("RLS é do PostgreSQL.")
        self.documento = guardar("Código de Ética")

    def _como_aplicacao(self, sql, administradora=False):
        with transaction.atomic():
            db.assumir_papel_da_aplicacao()
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('hamilton.administradora', %s, true)",
                               ["sim" if administradora else "nao"])
                cursor.execute(sql)
                return cursor.fetchall() if cursor.description else cursor.rowcount

    def test_psicologa_le_o_acervo_sem_escopo_nenhum(self):
        linhas = self._como_aplicacao("SELECT count(*) FROM consultor_trecho")
        self.assertGreater(linhas[0][0], 0)

    def test_psicologa_nao_reescreve_uma_norma(self):
        """Se passasse, a próxima resposta a todas as contas citaria o texto adulterado."""
        alteradas = self._como_aplicacao("UPDATE consultor_trecho SET texto = 'adulterado'")
        self.assertEqual(alteradas, 0)

    def test_psicologa_nao_apaga_nem_insere(self):
        self.assertEqual(self._como_aplicacao("DELETE FROM consultor_documento"), 0)
        with self.assertRaises(ProgrammingError):
            self._como_aplicacao(
                "INSERT INTO consultor_documento (titulo, citacao, tipo, area, autoridade, licenca, fonte_url, "
                "texto, observacao, situacao, em_revisao, criado_em, atualizado_em) VALUES ('x','x','NORMA',"
                "'ETICA','x','ATO_OFICIAL','','x','','RASCUNHO',false,now(),now())")

    def test_curadoria_escreve(self):
        alteradas = self._como_aplicacao("UPDATE consultor_documento SET observacao = 'conferido'",
                                         administradora=True)
        self.assertEqual(alteradas, 1)
