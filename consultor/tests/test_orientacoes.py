"""As orientações da curadora entram no prompt abaixo das travas, com histórico (ADR-162, fatia 2)."""

from django.db import connection, transaction
from django.db.utils import ProgrammingError
from django.urls import reverse

from consultor import curadoria, respostas
from consultor.models import OrientacoesDaCuradoria
from consultor.tests import ComAssuntos
from consultor.tests.test_telas import SENHA, criar
from core import db


class Prompt(ComAssuntos):
    def test_sem_orientacoes_o_prompt_e_so_o_das_travas(self):
        self.assertEqual(respostas.instrucoes(), respostas.INSTRUCOES)

    def test_orientacao_vigente_entra_depois_das_travas(self):
        with curadoria.como_curadoria():
            OrientacoesDaCuradoria.objects.create(texto="Versão velha.")
            OrientacoesDaCuradoria.objects.create(texto="Indique primeiro o livro introdutório.")
        prompt = respostas.instrucoes()
        self.assertTrue(prompt.startswith(respostas.INSTRUCOES))
        self.assertIn("valem sempre, mesmo que alguma orientação diga o contrário", prompt)
        self.assertTrue(prompt.endswith("Indique primeiro o livro introdutório."))
        self.assertNotIn("Versão velha", prompt)


class Tela(ComAssuntos):
    def setUp(self):
        self.curadora = criar("curadora.orientacoes@t.com", "7120", is_staff=True, is_superuser=True)
        self.assertTrue(self.client.login(username=self.curadora.email, password=SENHA))

    def test_salvar_cria_versao_nova_e_guarda_quem_escreveu(self):
        self.client.post(reverse("consultor:orientacoes"), {"texto": "Primeira."})
        self.client.post(reverse("consultor:orientacoes"), {"texto": "Segunda."})
        self.assertEqual(OrientacoesDaCuradoria.vigente(), "Segunda.")
        self.assertEqual(OrientacoesDaCuradoria.objects.count(), 2)
        self.assertEqual(OrientacoesDaCuradoria.objects.first().criado_por, self.curadora)

    def test_salvar_o_mesmo_texto_nao_cria_versao(self):
        self.client.post(reverse("consultor:orientacoes"), {"texto": "Igual."})
        resposta = self.client.post(reverse("consultor:orientacoes"), {"texto": "Igual."}, follow=True)
        self.assertContains(resposta, "Nada mudou")
        self.assertEqual(OrientacoesDaCuradoria.objects.count(), 1)

    def test_voltar_a_uma_versao_antiga_grava_o_texto_dela_de_novo(self):
        self.client.post(reverse("consultor:orientacoes"), {"texto": "Antiga."})
        antiga = OrientacoesDaCuradoria.objects.get()
        self.client.post(reverse("consultor:orientacoes"), {"texto": "Nova."})
        self.client.post(reverse("consultor:orientacoes"), {"restaurar": antiga.pk})
        self.assertEqual(OrientacoesDaCuradoria.vigente(), "Antiga.")
        self.assertEqual(OrientacoesDaCuradoria.objects.count(), 3)

    def test_restaurar_com_valor_estranho_nao_quebra(self):
        self.client.post(reverse("consultor:orientacoes"), {"texto": "Atual."})
        resposta = self.client.post(reverse("consultor:orientacoes"), {"restaurar": "abc", "texto": "Atual."},
                                    follow=True)
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(OrientacoesDaCuradoria.vigente(), "Atual.")

    def test_psicologa_comum_recebe_404(self):
        ana = criar("ana.orientacoes@t.com", "7121")
        self.client.logout()
        self.assertTrue(self.client.login(username=ana.email, password=SENHA))
        self.assertEqual(self.client.get(reverse("consultor:orientacoes")).status_code, 404)
        self.assertEqual(self.client.post(reverse("consultor:orientacoes"), {"texto": "x"}).status_code, 404)


class TravaDoBanco(ComAssuntos):
    """Se a psicóloga pudesse gravar aqui, mudaria o jeito de responder a todas as contas."""

    def setUp(self):
        if connection.vendor != "postgresql":
            self.skipTest("RLS é do PostgreSQL.")
        with curadoria.como_curadoria():
            OrientacoesDaCuradoria.objects.create(texto="Original.")

    def _como_aplicacao(self, sql, administradora=False):
        with transaction.atomic():
            db.assumir_papel_da_aplicacao()
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('hamilton.administradora', %s, true)",
                               ["sim" if administradora else "nao"])
                cursor.execute(sql)
                return cursor.fetchall() if cursor.description else cursor.rowcount

    def test_psicologa_le(self):
        self.assertEqual(self._como_aplicacao("SELECT texto FROM consultor_orientacoesdacuradoria"),
                         [("Original.",)])

    def test_psicologa_nao_altera_nem_insere(self):
        self.assertEqual(self._como_aplicacao("UPDATE consultor_orientacoesdacuradoria SET texto = 'x'"), 0)
        with self.assertRaises(ProgrammingError):
            self._como_aplicacao("INSERT INTO consultor_orientacoesdacuradoria (texto, criado_em) VALUES ('x', now())")

    def test_curadoria_escreve(self):
        self.assertEqual(self._como_aplicacao("UPDATE consultor_orientacoesdacuradoria SET texto = 'y'",
                                              administradora=True), 1)
