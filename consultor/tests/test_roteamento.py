"""O assunto decide onde buscar, e só ajuda: na dúvida, o acervo inteiro (ADR-162, fatia 3)."""

import json
from unittest import mock

from django.test import SimpleTestCase, TransactionTestCase, override_settings

from consultor import ia, respostas, roteamento
from consultor.models import Documento
from consultor.tests.test_busca import guardar

FICHA = "# Para quem\nPara quem atende com sigilo e quer estudar o tema do sigilo na clínica."
TRILHA = "# Sigilo fiscal\nO sigilo fiscal protege os dados do livro-caixa entregues à Receita."


class Rota(SimpleTestCase):
    def test_tributario_com_confianca_busca_so_em_imposto(self):
        rota = roteamento.rota_da_resposta({"choice": "tributario", "confidence": 0.9})
        self.assertEqual((rota.areas, rota.tipos), ([Documento.Area.IMPOSTO], []))

    def test_crp_busca_em_etica_documentos_contrato_e_lgpd(self):
        self.assertEqual(roteamento.rota_da_resposta({"choice": "crp", "confidence": 0.9}).areas,
                         [Documento.Area.ETICA, Documento.Area.DOCUMENTOS, Documento.Area.CONTRATO,
                          Documento.Area.LGPD])

    def test_livro_busca_so_em_ficha_de_qualquer_area(self):
        rota = roteamento.rota_da_resposta({"choice": "livro", "confidence": 0.9})
        self.assertEqual((rota.areas, rota.tipos), ([], [Documento.Tipo.FICHA]))

    def test_na_duvida_nao_filtra(self):
        for resposta in [{"choice": "crp", "confidence": 0.5}, {"choice": "outro", "confidence": 0.99},
                         {"choice": "inventado", "confidence": 0.99}, None]:
            with self.subTest(resposta=resposta):
                rota = roteamento.rota_da_resposta(resposta)
                self.assertEqual((rota.areas, rota.tipos), ([], []))

    @mock.patch("consultor.ia.decidir", side_effect=ia.IAIndisponivel("fora do ar"))
    def test_ia_fora_do_ar_nao_filtra(self, _):
        self.assertEqual(roteamento.rotear("posso divulgar o preço?"), roteamento.Rota())

    def test_pergunta_enviada_tem_as_quatro_escolhas(self):
        pergunta = roteamento.pergunta_de_assunto()
        self.assertEqual(pergunta["type"], "choice")
        self.assertEqual([c["value"] for c in pergunta["choices"]], ["tributario", "crp", "livro", "outro"])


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
    def test_erro_do_provedor_vira_ia_indisponivel(self, cliente):
        cliente.return_value.post.side_effect = RuntimeError("429")
        with self.assertRaises(ia.IAIndisponivel):
            ia.decidir("texto", [])


@mock.patch("consultor.ia.disponivel", return_value=True)
@mock.patch("consultor.ia.redigir", return_value=json.dumps({"encontrou": False}))
class BuscaPorAssunto(TransactionTestCase):
    """Três documentos com "sigilo": a norma de ética, a ficha de leitura e a trilha de imposto."""

    def setUp(self):
        guardar("Código de Ética")
        guardar("Ficha: Sigilo na clínica", texto=FICHA, tipo=Documento.Tipo.FICHA,
                licenca=Documento.Licenca.PROPRIO)
        guardar("Trilha de imposto", texto=TRILHA, tipo=Documento.Tipo.MATERIAL, licenca=Documento.Licenca.PROPRIO)
        Documento.objects.filter(citacao="Trilha de imposto").update(area=Documento.Area.IMPOSTO)

    def documentos_enviados(self, redigir):
        pedido = redigir.call_args.args[1]
        return {citacao for citacao in ["Código de Ética", "Ficha: Sigilo", "Trilha de imposto"] if citacao in pedido}

    def responder(self, escolha, confianca=0.9):
        with mock.patch("consultor.ia.decidir", return_value={"assunto": {
                "name": "assunto", "choice": escolha, "confidence": confianca}}):
            respostas.redigir("O que é sigilo?")

    def test_crp_manda_so_a_norma_de_etica_e_a_ficha_de_area_etica(self, redigir, _):
        self.responder("crp")
        self.assertEqual(self.documentos_enviados(redigir), {"Código de Ética", "Ficha: Sigilo"})

    def test_livro_manda_so_a_ficha(self, redigir, _):
        self.responder("livro")
        self.assertEqual(self.documentos_enviados(redigir), {"Ficha: Sigilo"})

    def test_tributario_manda_so_a_trilha_de_imposto(self, redigir, _):
        self.responder("tributario")
        self.assertEqual(self.documentos_enviados(redigir), {"Trilha de imposto"})

    def test_confianca_baixa_manda_o_acervo_inteiro(self, redigir, _):
        self.responder("tributario", confianca=0.3)
        self.assertEqual(self.documentos_enviados(redigir), {"Código de Ética", "Ficha: Sigilo", "Trilha de imposto"})

    def test_assunto_sem_nada_publicado_volta_ao_acervo_inteiro(self, redigir, _):
        Documento.objects.filter(citacao="Trilha de imposto").update(area=Documento.Area.REDE)
        self.responder("tributario")
        self.assertEqual(self.documentos_enviados(redigir), {"Código de Ética", "Ficha: Sigilo", "Trilha de imposto"})

    def test_a_trava_do_livro_esta_no_prompt(self, redigir, _):
        self.responder("livro")
        self.assertIn("Só indique livro, autor ou material de leitura que esteja num dos trechos", redigir.call_args.args[0])
