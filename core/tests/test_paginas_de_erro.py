"""Páginas de erro, sem conexão e "Tentar de novo" (Etapa 7 da rodada de UX de 2026-12-14).

A 500 precisa abrir **com o banco fora do ar**: é quando ela mais aparece. O teste derruba a conexão e roda num
`SimpleTestCase`, que recusa qualquer consulta — se o molde tocasse o banco, a página não sairia.
"""

from unittest import mock

from django.db import OperationalError
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from contas.models import Psicologo


def _banco_fora_do_ar(*args, **kwargs):
    raise OperationalError("could not connect to server")


class PaginaDeErroSemBanco(SimpleTestCase):
    def test_a_500_abre_com_o_banco_fora_do_ar(self):
        cliente = Client(raise_request_exception=False)
        with mock.patch("django.db.backends.base.base.BaseDatabaseWrapper.ensure_connection", _banco_fora_do_ar), \
             mock.patch("indicadores.views.Painel.dispatch", _banco_fora_do_ar):
            resposta = cliente.get(reverse("painel"))
        self.assertEqual(resposta.status_code, 500)
        texto = resposta.content.decode()
        self.assertIn("Algo deu errado do nosso lado", texto)
        self.assertIn("Tentar de novo", texto)
        self.assertIn("polaris.allos@gmail.com", texto)
        self.assertIn('lang="pt-br"', texto)


class PaginasDeErro(TestCase):
    def test_404_em_portugues_com_saida(self):
        resposta = self.client.get("/endereco-que-nao-existe/")
        self.assertEqual(resposta.status_code, 404)
        self.assertContains(resposta, "Esta página não existe ou mudou de lugar", status_code=404)
        self.assertContains(resposta, "Ir para o Painel", status_code=404)

    @override_settings(DEBUG=False)
    def test_formulario_vencido_explica_e_da_saida(self):
        Psicologo.objects.create_user(email="ana.csrf@exemplo.com", password="senha-de-teste-123",
                                      nome_completo="Ana", cpf="11111111111", telefone="31988887777",
                                      crp_regiao="04", crp_numero="919191")
        cliente = Client(enforce_csrf_checks=True)
        resposta = cliente.post(reverse("contas:entrar"), {"username": "x", "password": "y"})
        self.assertEqual(resposta.status_code, 403)
        self.assertContains(resposta, "A página ficou aberta muito tempo", status_code=403)
        self.assertNotContains(resposta, "CSRF verification failed", status_code=403)

    def test_403_e_400_tem_molde(self):
        from django.template.loader import render_to_string
        self.assertIn("Esta página não é da sua conta", render_to_string("403.html"))
        self.assertIn("Não deu para entender o pedido", render_to_string("400.html"))


class ConexaoETentarDeNovo(SimpleTestCase):
    def test_a_moldura_traz_a_faixa_de_conexao_e_o_aviso_de_falha(self):
        from pathlib import Path
        base = (Path(__file__).resolve().parents[2] / "templates" / "base.html").read_text(encoding="utf-8")
        self.assertIn('id="faixaConexao"', base)
        self.assertIn("window.Polaris.falhou", base)
