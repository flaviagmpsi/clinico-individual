"""A política de privacidade é pública: o Google a abre sem login para publicar o app do Google Agenda (E8)."""

from django.test import TestCase
from django.urls import reverse


class PoliticaDePrivacidade(TestCase):
    def test_abre_sem_login(self):
        resposta = self.client.get(reverse("privacidade"))
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "Política de privacidade")

    def test_declara_o_uso_limitado_do_google(self):
        # O Google pede que a política diga que os dados das APIs dele seguem a Política de Dados do Usuário.
        self.assertContains(self.client.get(reverse("privacidade")), "Uso Limitado")

    def test_a_entrada_leva_a_politica(self):
        self.assertContains(self.client.get(reverse("contas:entrar")), reverse("privacidade"))
