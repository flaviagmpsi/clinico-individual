"""O PDF da curadora vira texto citável, com a página (ADR-162, fatia 1)."""

from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from django.urls import reverse

from consultor import cortes, pdf
from consultor.models import Documento
from consultor.tests import ComAssuntos
from consultor.tests.pdfs import montar
from consultor.tests.test_telas import SENHA, criar

CORPO = "texto do corpo, com letras bastantes para a página não parecer imagem escaneada"
ASSUNTOS = ["faltas", "remarcação", "reajuste", "férias"]


def pdf_enviado(conteudo):
    return SimpleUploadedFile("arquivo.pdf", conteudo, content_type="application/pdf")


def apostila():
    return montar([[("Apostila da curadora, versão 2026", 9), (f"Seção {n}", 16),
                    (f"Sobre {assunto}: {CORPO}.", 11), (f"Página {n} de {len(ASSUNTOS)}", 9)]
                   for n, assunto in enumerate(ASSUNTOS, 1)])


class Extracao(SimpleTestCase):
    def test_marca_a_pagina_e_os_titulos_e_tira_cabecalho_e_rodape(self):
        texto = pdf.extrair(pdf_enviado(apostila()), marcar_titulos=True)
        self.assertIn("[página 2]\n## Seção 2\nSobre remarcação:", texto)
        self.assertNotIn("Apostila da curadora", texto)
        self.assertNotIn("de 4", texto)

    def test_norma_nao_ganha_titulo_markdown(self):
        texto = pdf.extrair(pdf_enviado(apostila()), marcar_titulos=False)
        self.assertIn("\nSeção 2\n", texto)
        self.assertNotIn("##", texto)

    def test_junta_a_palavra_partida_no_fim_da_linha(self):
        arquivo = montar([[(f"Linha {CORPO} e a confi-", 11), ("dencialidade continua.", 11)]])
        self.assertIn("confidencialidade continua", pdf.extrair(pdf_enviado(arquivo), marcar_titulos=True))

    def test_pdf_sem_texto_e_recusado(self):
        with self.assertRaisesMessage(pdf.PdfIlegivel, "escaneado"):
            pdf.extrair(pdf_enviado(montar([[("x", 11)]] * 3)), marcar_titulos=True)

    @mock.patch("consultor.pdf.PAGINAS_MAXIMAS", 3)
    def test_pdf_longo_demais_pede_para_dividir(self):
        with self.assertRaisesMessage(pdf.PdfIlegivel, "tem 4 páginas; o máximo é 3"):
            pdf.extrair(pdf_enviado(apostila()), marcar_titulos=True)

    @mock.patch("consultor.pdf.BYTES_MAXIMOS", 100)
    def test_pdf_pesado_demais_pede_para_dividir(self):
        with self.assertRaisesMessage(pdf.PdfIlegivel, "Divida em partes"):
            pdf.extrair(pdf_enviado(apostila()), marcar_titulos=True)

    def test_arquivo_que_nao_e_pdf_e_recusado(self):
        with self.assertRaisesMessage(pdf.PdfIlegivel, "como PDF"):
            pdf.extrair(pdf_enviado(b"isto nao e um pdf"), marcar_titulos=True)


class PaginaNosCortes(SimpleTestCase):
    def test_cada_secao_leva_a_pagina_em_que_comeca(self):
        texto = pdf.extrair(pdf_enviado(apostila()), marcar_titulos=True)
        self.assertEqual([(c.rotulo, c.pagina) for c in cortes.cortar(texto, e_norma=False)],
                         [("Seção 1", 1), ("Seção 2", 2), ("Seção 3", 3), ("Seção 4", 4)])

    def test_artigo_leva_a_pagina_e_a_marca_nao_entra_no_texto(self):
        texto = "[página 1]\nArt. 1º Primeiro.\n[página 2]\nArt. 2º Segundo.\nParágrafo único. Detalhe."
        achados = cortes.cortar(texto, e_norma=True)
        self.assertEqual([(c.rotulo, c.pagina) for c in achados], [("Art. 1º", 1), ("Art. 2º", 2)])
        self.assertNotIn("[página", "".join(c.texto for c in achados))

    def test_frase_repetida_nao_puxa_o_trecho_para_a_primeira_pagina(self):
        texto = "[página 1]\n# A\nMesma frase.\n[página 2]\n# B\nMesma frase."
        self.assertEqual([c.pagina for c in cortes.cortar(texto, e_norma=False)], [1, 2])

    def test_texto_colado_continua_sem_pagina(self):
        self.assertEqual([c.pagina for c in cortes.cortar("# A\nTexto.", e_norma=False)], [None])


class Upload(ComAssuntos):
    def setUp(self):
        chefe = criar("curadora.pdf@t.com", "7110", is_staff=True, is_superuser=True)
        self.assertTrue(self.client.login(username=chefe.email, password=SENHA))

    def enviar(self, arquivo, **campos):
        dados = {"titulo": "Apostila de faltas", "citacao": "Apostila da curadora", "tipo": "MATERIAL",
                 "area": "CONTRATO", "autoridade": "Curadoria do Polaris", "licenca": "PROPRIO", "fonte_url": "",
                 "publicado_na_fonte_em": "", "revisar_ate": "", "observacao": "", "texto": "",
                 "arquivo_pdf": SimpleUploadedFile("apostila.pdf", arquivo, content_type="application/pdf")}
        dados.update(campos)
        return self.client.post(reverse("consultor:novo"), dados)

    def test_pdf_vira_rascunho_com_a_pagina_na_citacao(self):
        self.enviar(apostila())
        documento = Documento.objects.get()
        self.assertFalse(documento.publicado)
        self.assertEqual(documento.trechos.get(rotulo="Seção 2").citacao, "Apostila da curadora, Seção 2, p. 2")

    def test_pdf_escaneado_volta_ao_formulario_com_o_motivo(self):
        resposta = self.enviar(montar([[("x", 11)]] * 3))
        self.assertContains(resposta, "parece escaneado")
        self.assertFalse(Documento.objects.exists())

    def test_pdf_de_obra_com_direito_autoral_nao_entra(self):
        resposta = self.enviar(apostila(), tipo="FICHA", licenca="SO_FICHA")
        self.assertContains(resposta, "escreva a ficha")
        self.assertFalse(Documento.objects.exists())

    def test_sem_pdf_e_sem_texto_pede_um_dos_dois(self):
        resposta = self.enviar(b"", arquivo_pdf="")
        self.assertContains(resposta, "Cole o texto da fonte ou suba o PDF")
