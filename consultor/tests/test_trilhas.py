"""As trilhas como lições (fatia 3): uma lição por título, parágrafos intactos, onde parou — só da própria conta."""

from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from consultor import curadoria, trilhas
from consultor.models import Documento, LeituraDeTrilha
from contas.models import Psicologo
from core import contexto

SENHA = "Senha-de-teste-123!"

TEXTO = "\n".join([
    "## Lição 1 — O que é ser autônoma",
    "",
    "Você trabalha em seu próprio nome.",
    "",
    "## Lição 2 — O INSS",
    "",
    "Primeira parte do **INSS**.",
    "",
    "Segunda parte do INSS.",
    "",
    "## Resumo",
    "",
    "Seu calendário.",
])


def criar(email, crp):
    pessoa = Psicologo.objects.create_user(
        email=email, password=SENHA, nome_completo=f"Pessoa {crp}", crp_regiao="04", crp_numero=crp)
    Psicologo.objects.filter(pk=pessoa.pk).update(quiz_concluido_em=timezone.now())
    return pessoa


def criar_trilha():
    with curadoria.como_curadoria():
        return Documento.objects.create(
            titulo="Trilha: Começando como autônoma", citacao="Trilha: Começando como autônoma",
            tipo=Documento.Tipo.MATERIAL, area=Documento.Area.IMPOSTO, autoridade="Time do Polaris",
            licenca=Documento.Licenca.PROPRIO, texto=TEXTO, situacao=Documento.Situacao.PUBLICADO)


class Licoes(TransactionTestCase):
    def test_cada_titulo_abre_uma_licao_e_os_paragrafos_ficam_separados(self):
        licoes = trilhas.licoes(criar_trilha())
        self.assertEqual([l.titulo for l in licoes], ["Lição 1 — O que é ser autônoma", "Lição 2 — O INSS", "Resumo"])
        self.assertIn("Primeira parte do **INSS**.\n\nSegunda parte", licoes[1].texto)

    def test_proxima_para_ler_e_a_primeira_nao_lida(self):
        licoes = trilhas.licoes(criar_trilha())
        self.assertEqual(trilhas.proxima_para_ler(licoes, {"Lição 1 — O que é ser autônoma"}).numero, 2)
        self.assertIsNone(trilhas.proxima_para_ler(licoes, {l.titulo for l in licoes}))


class Leitura(TransactionTestCase):
    def setUp(self):
        self.trilha = criar_trilha()
        self.ana = criar("ana.trilha@t.com", "7301")
        self.assertTrue(self.client.login(username=self.ana.email, password=SENHA))

    def test_lista_mostra_quantas_licoes(self):
        resposta = self.client.get(reverse("consultor:trilhas"))
        self.assertContains(resposta, "Começando como autônoma")
        self.assertContains(resposta, "3 lições")

    def test_uma_licao_por_vez_com_paragrafos_separados(self):
        resposta = self.client.get(reverse("consultor:licao", args=[self.trilha.pk, 2]))
        self.assertContains(resposta, "Lição 2 de 3")
        self.assertContains(resposta, "<p>Primeira parte do <strong>INSS</strong>.</p><p>Segunda parte do INSS.</p>")
        self.assertContains(resposta, "Anterior")
        self.assertContains(resposta, "?pergunta=")

    def test_licao_que_nao_existe_e_404(self):
        self.assertEqual(self.client.get(reverse("consultor:licao", args=[self.trilha.pk, 9])).status_code, 404)

    def test_proxima_marca_como_lida_e_continuar_leva_a_seguinte(self):
        resposta = self.client.post(reverse("consultor:concluir", args=[self.trilha.pk, 1]))
        self.assertRedirects(resposta, reverse("consultor:licao", args=[self.trilha.pk, 2]))
        sumario = self.client.get(reverse("consultor:trilha", args=[self.trilha.pk]))
        self.assertContains(sumario, "Continuar: lição 2")
        self.assertContains(sumario, "1 lida")

    def test_concluir_a_ultima_e_recomecar(self):
        for numero in (1, 2, 3):
            resposta = self.client.post(reverse("consultor:concluir", args=[self.trilha.pk, numero]))
        self.assertRedirects(resposta, reverse("consultor:trilha", args=[self.trilha.pk]))
        self.assertContains(self.client.get(reverse("consultor:trilha", args=[self.trilha.pk])),
                            "Você leu a trilha inteira")
        self.client.post(reverse("consultor:recomecar", args=[self.trilha.pk]))
        self.assertContains(self.client.get(reverse("consultor:trilha", args=[self.trilha.pk])), "Começar")

    def test_o_que_uma_conta_leu_nao_aparece_para_outra(self):
        self.client.post(reverse("consultor:concluir", args=[self.trilha.pk, 1]))
        bruno = criar("bruno.trilha@t.com", "7302")
        self.client.logout()
        self.assertTrue(self.client.login(username=bruno.email, password=SENHA))
        sumario = self.client.get(reverse("consultor:trilha", args=[self.trilha.pk]))
        self.assertContains(sumario, "Começar")
        self.assertNotContains(sumario, "1 lida")
        with contexto.como(bruno.pk):
            self.assertFalse(LeituraDeTrilha.objects.exists())

    def test_pergunte_sobre_a_licao_abre_o_consultor_com_a_pergunta_comecada(self):
        resposta = self.client.get(reverse("consultor:inicio"), {"pergunta": "Sobre a lição “Lição 2 — O INSS”: "})
        self.assertContains(resposta, "Sobre a lição “Lição 2 — O INSS”:")
        self.assertContains(resposta, "autofocus")
