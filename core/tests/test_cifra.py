"""A cifra em repouso (ADR-159): o banco guarda ilegível, o model entrega legível.

- `Cifra` — ida e volta, vazio, texto puro de antes da cifra, e o `SECRET_KEY` trocado degradando para vazio.
- `ChaveDoGoogleNoBanco` — a chave que o Google entrega não aparece no banco, e volta inteira pelo model.
"""

from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings

from agenda.models import IntegracaoGoogle
from contas.models import Psicologo
from core import contexto
from core.cifra import cifrar, decifrar

CHAVE_DO_GOOGLE = "1//0g-chave-de-teste-que-nao-pode-aparecer-no-banco"


class Cifra(SimpleTestCase):
    def test_ida_e_volta(self):
        guardado = cifrar(CHAVE_DO_GOOGLE)
        self.assertNotIn(CHAVE_DO_GOOGLE, guardado)
        self.assertEqual(decifrar(guardado), CHAVE_DO_GOOGLE)

    def test_cada_gravacao_sai_diferente(self):
        self.assertNotEqual(cifrar(CHAVE_DO_GOOGLE), cifrar(CHAVE_DO_GOOGLE))

    def test_vazio_continua_vazio(self):
        self.assertEqual(cifrar(""), "")
        self.assertEqual(decifrar(""), "")

    def test_texto_de_antes_da_cifra_volta_como_esta(self):
        self.assertEqual(decifrar("simulado"), "simulado")

    def test_secret_key_trocado_vira_vazio_em_vez_de_erro(self):
        guardado = cifrar(CHAVE_DO_GOOGLE)
        with override_settings(SECRET_KEY="outro-segredo-qualquer"):
            self.assertEqual(decifrar(guardado), "")


class ChaveDoGoogleNoBanco(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.psi = Psicologo.objects.create_user(
            email="psi.cifra@exemplo.com", password="senha-de-teste-123", nome_completo="Psi Cifra",
            crp_regiao="04", crp_numero="919293")

    def _no_banco(self, integracao) -> str:
        with connection.cursor() as cursor:
            cursor.execute("SELECT refresh_token FROM agenda_integracaogoogle WHERE id = %s", [integracao.pk])
            return cursor.fetchone()[0]

    def test_o_banco_guarda_cifrado_e_o_model_entrega_legivel(self):
        with contexto.como(self.psi.pk):
            integracao = IntegracaoGoogle.objects.create(conectado=True, refresh_token=CHAVE_DO_GOOGLE)
            self.assertNotIn(CHAVE_DO_GOOGLE, self._no_banco(integracao))
            self.assertEqual(IntegracaoGoogle.objects.get(pk=integracao.pk).refresh_token, CHAVE_DO_GOOGLE)

    def test_gravar_de_novo_nao_cifra_duas_vezes(self):
        with contexto.como(self.psi.pk):
            integracao = IntegracaoGoogle.objects.create(conectado=True, refresh_token=CHAVE_DO_GOOGLE)
            lida = IntegracaoGoogle.objects.get(pk=integracao.pk)
            lida.save()
            self.assertEqual(IntegracaoGoogle.objects.get(pk=integracao.pk).refresh_token, CHAVE_DO_GOOGLE)

    def test_desconectar_grava_vazio(self):
        with contexto.como(self.psi.pk):
            integracao = IntegracaoGoogle.objects.create(conectado=True, refresh_token=CHAVE_DO_GOOGLE)
            integracao.refresh_token = ""
            integracao.save()
            self.assertEqual(self._no_banco(integracao), "")
