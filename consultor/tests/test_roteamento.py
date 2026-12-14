"""O assunto decide onde buscar, e só ajuda: na dúvida, o acervo inteiro (ADR-162, fatia 3)."""

import json
from unittest import mock

from django.test import SimpleTestCase, TestCase, override_settings

from consultor import ia, respostas, roteamento
from consultor.models import Assunto, Documento
from consultor.tests import ComAssuntos
from consultor.tests.test_busca import guardar

FICHA = "# Para quem\nPara quem atende com sigilo e quer estudar o tema do sigilo na clínica."
TRILHA = "# Sigilo fiscal\nO sigilo fiscal protege os dados do livro-caixa entregues à Receita."


class Rota(TestCase):
    """Os assuntos vêm do banco (os 8 iniciais da migração 0015, mais os que a curadora criar)."""

    def test_assunto_com_confianca_busca_so_nele_e_diz_a_quem_perguntar(self):
        rota = roteamento.rota_da_resposta({"choice": "IMPOSTO", "confidence": 0.9})
        self.assertEqual((rota.areas, rota.tipos, rota.a_quem_perguntar), (["IMPOSTO"], [], "um contador"))

    def test_livro_busca_so_em_ficha_de_qualquer_assunto(self):
        rota = roteamento.rota_da_resposta({"choice": "livro", "confidence": 0.9})
        self.assertEqual((rota.areas, rota.tipos), ([], [Documento.Tipo.FICHA]))

    def test_na_duvida_nao_filtra(self):
        Assunto.objects.filter(codigo="LGPD").update(arquivado=True)
        for resposta in [{"choice": "ETICA", "confidence": 0.5}, {"choice": "livro", "confidence": 0.5},
                         {"choice": "outro", "confidence": 0.99}, {"choice": "inventado", "confidence": 0.99},
                         {"choice": "LGPD", "confidence": 0.99}, None]:
            with self.subTest(resposta=resposta):
                rota = roteamento.rota_da_resposta(resposta)
                self.assertEqual((rota.areas, rota.tipos), ([], []))

    @mock.patch("consultor.ia.decidir", side_effect=ia.IAIndisponivel("fora do ar"))
    def test_ia_fora_do_ar_nao_filtra(self, _):
        self.assertEqual(roteamento.rotear("posso divulgar o preço?"), roteamento.Rota())

    def test_escolhas_sao_os_assuntos_ativos_mais_livro_e_outro(self):
        Assunto.objects.create(codigo="MANUAIS", nome="Manuais do CRP", quando_usar="Manuais orientativos do CRP.")
        Assunto.objects.filter(codigo="LGPD").update(arquivado=True)
        escolhas = roteamento.pergunta_de_assunto()["choices"]
        valores = [c["value"] for c in escolhas]
        self.assertIn("MANUAIS", valores)
        self.assertNotIn("LGPD", valores)
        self.assertEqual(valores[-2:], ["livro", "outro"])
        self.assertIn({"value": "MANUAIS", "description": "Manuais do CRP: Manuais orientativos do CRP."}, escolhas)


@override_settings(OPENAI_API_KEY="chave-de-teste")
class Adaptador(SimpleTestCase):
    @mock.patch("openai.OpenAI")
    def test_manda_o_modelo_de_decisao_e_descarta_a_recusa(self, cliente):
        cliente.return_value.post.return_value = {"answers": [
            {"type": "choice", "name": "assunto", "choice": "livro", "confidence": 0.8},
            {"type": "refusal", "name": "outra"}]}
        respostas_ = ia.decidir("texto", [{"type": "predicate", "name": "outra", "instructions": "?"}])
        self.assertEqual(list(respostas_), ["assunto"])
        caminho, = cliente.return_value.post.call_args.args
        corpo = cliente.return_value.post.call_args.kwargs["body"]
        self.assertEqual((caminho, corpo["model"], corpo["input"]), ("/decisions", "gpt-6-luna", "texto"))

    @mock.patch("openai.OpenAI")
    def test_resposta_fora_do_formato_vira_ia_indisponivel(self, cliente):
        """A API nunca foi testada de verdade (ADR-162): o que vier estranho não pode derrubar a pergunta."""
        for corpo in ["<html>erro</html>", {"answers": ["texto"]}, {"sem": "answers"},
                      {"answers": [{"type": "choice", "name": "assunto", "confidence": "alta"}]}]:
            with self.subTest(corpo=corpo):
                cliente.return_value.post.return_value = corpo
                with self.assertRaises(ia.IAIndisponivel):
                    ia.decidir("texto", [])

    @mock.patch("openai.OpenAI")
    def test_numero_em_texto_vira_numero(self, cliente):
        cliente.return_value.post.return_value = {"answers": [
            {"type": "predicate", "name": "regra_nova", "probability": "0.7"}]}
        self.assertEqual(ia.decidir("texto", [])["regra_nova"]["probability"], 0.7)

    @mock.patch("openai.OpenAI")
    def test_erro_do_provedor_vira_ia_indisponivel(self, cliente):
        cliente.return_value.post.side_effect = RuntimeError("429")
        with self.assertRaises(ia.IAIndisponivel):
            ia.decidir("texto", [])


@mock.patch("consultor.ia.disponivel", return_value=True)
@mock.patch("consultor.ia.redigir", return_value=json.dumps({"encontrou": False}))
class BuscaPorAssunto(ComAssuntos):
    """Três documentos com "sigilo": a norma de ética, a ficha de leitura e a trilha de imposto."""

    def setUp(self):
        guardar("Código de Ética")
        guardar("Ficha: Sigilo na clínica", texto=FICHA, tipo=Documento.Tipo.FICHA,
                licenca=Documento.Licenca.PROPRIO)
        guardar("Trilha de imposto", texto=TRILHA, tipo=Documento.Tipo.MATERIAL, licenca=Documento.Licenca.PROPRIO)
        Documento.objects.filter(citacao="Trilha de imposto").update(area="IMPOSTO")

    def documentos_enviados(self, redigir):
        pedido = redigir.call_args.args[1]
        return {citacao for citacao in ["Código de Ética", "Ficha: Sigilo", "Trilha de imposto"] if citacao in pedido}

    def responder(self, escolha, confianca=0.9):
        with mock.patch("consultor.ia.decidir", return_value={"assunto": {
                "name": "assunto", "choice": escolha, "confidence": confianca}}):
            respostas.redigir("O que é sigilo?")

    def test_etica_manda_so_a_norma_e_a_ficha_de_etica(self, redigir, _):
        self.responder("ETICA")
        self.assertEqual(self.documentos_enviados(redigir), {"Código de Ética", "Ficha: Sigilo"})

    def test_livro_manda_so_a_ficha(self, redigir, _):
        self.responder("livro")
        self.assertEqual(self.documentos_enviados(redigir), {"Ficha: Sigilo"})

    def test_imposto_manda_so_a_trilha_de_imposto(self, redigir, _):
        self.responder("IMPOSTO")
        self.assertEqual(self.documentos_enviados(redigir), {"Trilha de imposto"})

    def test_confianca_baixa_manda_o_acervo_inteiro(self, redigir, _):
        self.responder("IMPOSTO", confianca=0.3)
        self.assertEqual(self.documentos_enviados(redigir), {"Código de Ética", "Ficha: Sigilo", "Trilha de imposto"})

    def test_assunto_sem_nada_publicado_volta_ao_acervo_inteiro(self, redigir, _):
        self.responder("REDE")
        self.assertEqual(self.documentos_enviados(redigir), {"Código de Ética", "Ficha: Sigilo", "Trilha de imposto"})

    def test_a_trava_do_livro_esta_no_prompt(self, redigir, _):
        self.responder("livro")
        self.assertIn("Só indique livro, autor ou material de leitura que esteja num dos trechos", redigir.call_args.args[0])

    def test_sem_resposta_indica_a_quem_perguntar_do_assunto(self, redigir, _):
        with mock.patch("consultor.ia.decidir", return_value={"assunto": {
                "name": "assunto", "choice": "IMPOSTO", "confidence": 0.9}}):
            self.assertEqual(respostas.redigir("O que é sigilo?").a_quem_perguntar, "um contador")
