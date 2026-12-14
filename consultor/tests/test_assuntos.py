"""A curadora cria as categorias do acervo; nenhuma some (ADR-162, fatia 5)."""

from django.test import TestCase
from django.urls import reverse

from consultor.forms import DocumentoForm
from consultor.models import Assunto, Documento
from consultor.tests import ComAssuntos
from consultor.tests.test_telas import SENHA, criar


class Iniciais(TestCase):
    def test_as_oito_areas_de_antes_viram_assuntos_com_o_mesmo_codigo(self):
        self.assertEqual(sorted(Assunto.objects.values_list("codigo", flat=True)), sorted(Documento.Area.values))
        self.assertEqual(Assunto.objects.get(codigo="IMPOSTO").a_quem_perguntar, "um contador")


class Tela(ComAssuntos):
    def setUp(self):
        curadora = criar("curadora.assuntos@t.com", "7140", is_staff=True, is_superuser=True)
        self.assertTrue(self.client.login(username=curadora.email, password=SENHA))

    def salvar(self, **campos):
        dados = {"nome": "Manuais do CRP", "quando_usar": "Manuais orientativos do CRP.", "a_quem_perguntar": ""}
        dados.update(campos)
        return self.client.post(reverse("consultor:assuntos"), dados, follow=True)

    def test_cria_com_codigo_tirado_do_nome(self):
        resposta = self.salvar()
        self.assertContains(resposta, "Manuais do CRP")
        self.assertEqual(Assunto.objects.get(nome="Manuais do CRP").codigo, "MANUAIS_DO_CRP")

    def test_editar_nao_muda_o_codigo(self):
        self.salvar()
        self.salvar(codigo="MANUAIS_DO_CRP", nome="Manuais orientativos")
        self.assertEqual(Assunto.objects.get(codigo="MANUAIS_DO_CRP").nome, "Manuais orientativos")

    def test_nome_repetido_e_recusado(self):
        resposta = self.salvar(nome="Ética e CRP")
        self.assertContains(resposta, "já existe")

    def test_arquivado_sai_da_escolha_mas_o_documento_dele_continua_salvavel(self):
        self.salvar(codigo="LGPD", nome="Proteção de dados", quando_usar="LGPD.", arquivado="on")
        documento = Documento(area_id="LGPD")
        self.assertNotIn("LGPD", [a.codigo for a in DocumentoForm().fields["area"].queryset])
        self.assertIn("LGPD", [a.codigo for a in DocumentoForm(instance=documento).fields["area"].queryset])

    def test_psicologa_comum_recebe_404(self):
        ana = criar("ana.assuntos@t.com", "7141")
        self.client.logout()
        self.assertTrue(self.client.login(username=ana.email, password=SENHA))
        self.assertEqual(self.client.get(reverse("consultor:assuntos")).status_code, 404)
        self.assertEqual(self.client.post(reverse("consultor:assuntos"), {"nome": "x"}).status_code, 404)
