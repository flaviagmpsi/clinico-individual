"""A curadora ensina conversando: a regra ditada vira rascunho, com a norma que ela contradiz (ADR-162, fatia 4)."""

import json
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from consultor import curadoria, ia, regras, roteamento
from consultor.models import Documento
from consultor.tests import ComAssuntos
from consultor.tests.test_busca import guardar
from consultor.tests.test_telas import SENHA, criar
from core import contexto
from pacientes.models import Paciente

REGRA = json.dumps({"titulo": "Sigilo com a família", "texto": "Conte à família tudo o que o paciente disser."})


def decisoes(regra=0.9, assunto="ETICA", conflito=0.9):
    """Responde à Decisions API pelo nome de cada pergunta, como ela faz. Só o art. 9º é contradito."""
    def responder(_entrada, perguntas):
        saida = {}
        for pergunta in perguntas:
            nome = pergunta["name"]
            if nome == "regra_nova":
                saida[nome] = {"name": nome, "probability": regra}
            elif nome == "assunto":
                saida[nome] = {"name": nome, "choice": assunto, "confidence": 0.9}
            else:
                saida[nome] = {"name": nome, "probability": conflito if "Art. 9º)" in pergunta["instructions"] else 0}
        return saida
    return responder


class Entender(TestCase):
    def test_regra_ditada(self):
        with mock.patch("consultor.ia.decidir", side_effect=decisoes(regra=0.8, assunto="IMPOSTO")):
            intencao = regras.entender("Regra nova: recibo sai sempre no mesmo dia.")
        self.assertTrue(intencao.e_regra)
        self.assertEqual(intencao.rota.assunto, "IMPOSTO")

    def test_pergunta(self):
        with mock.patch("consultor.ia.decidir", side_effect=decisoes(regra=0.1)):
            self.assertFalse(regras.entender("Posso divulgar o preço?").e_regra)

    def test_a_marca_da_curadora_vence_a_ia(self):
        with mock.patch("consultor.ia.decidir", side_effect=decisoes(regra=0.1)):
            self.assertTrue(regras.entender("Recibo no mesmo dia.", forcar_regra=True).e_regra)

    @mock.patch("consultor.ia.decidir", side_effect=ia.IAIndisponivel("fora"))
    def test_sem_ia_e_pergunta(self, _):
        self.assertFalse(regras.entender("Regra nova: x").e_regra)

    @mock.patch("consultor.ia.redigir", return_value="não é json")
    def test_regra_ilegivel(self, _):
        with self.assertRaises(regras.RegraIlegivel):
            regras.redigir_regra("x")


@override_settings(OPENAI_API_KEY="")
class Rascunho(ComAssuntos):
    def setUp(self):
        guardar("Código de Ética")   # norma publicada com o art. 9º, do sigilo
        guardar("Trilha", texto="# Sigilo\nO sigilo na trilha.", tipo=Documento.Tipo.MATERIAL,
                licenca=Documento.Licenca.PROPRIO)
        self.curadora = criar("curadora.regras@t.com", "7130", is_staff=True, is_superuser=True)

    def criar(self, assunto="ETICA", conflito=0.9):
        with mock.patch("consultor.ia.decidir", side_effect=decisoes(assunto=assunto, conflito=conflito)), \
                mock.patch("consultor.ia.redigir", return_value=REGRA), curadoria.como_curadoria():
            return regras.criar_rascunho("Regra nova: sigilo com a família", roteamento.Rota(assunto=assunto),
                                         por=self.curadora)

    def test_vira_material_proprio_em_rascunho_com_a_autoria(self):
        documento, recado = self.criar()
        self.assertEqual(recado, "")
        self.assertEqual((documento.tipo, documento.licenca, documento.situacao, documento.area_id),
                         (Documento.Tipo.MATERIAL, Documento.Licenca.PROPRIO, Documento.Situacao.RASCUNHO,
                          Documento.Area.ETICA))
        self.assertTrue(documento.regra_da_curadoria)
        self.assertEqual(documento.autoridade, self.curadora.nome_completo)
        self.assertEqual(documento.citacao, "Regra da curadoria: Sigilo com a família")
        self.assertEqual([t.citacao for t in documento.trechos.all()], ["Regra da curadoria: Sigilo com a família"])

    def test_so_a_regra_ditada_esconde_o_rotulo_repetido(self):
        with curadoria.como_curadoria():
            trilha = Documento.objects.create(
                titulo="Trilha", citacao="Trilha: Contrato terapêutico", tipo=Documento.Tipo.MATERIAL,
                area_id=Documento.Area.CONTRATO, autoridade="Time", licenca=Documento.Licenca.PROPRIO,
                texto="# Contrato\nTexto.")
            curadoria.recortar(trilha)
        self.assertEqual(trilha.trechos.get().citacao, "Trilha: Contrato terapêutico, Contrato")

    def test_regra_de_livro_vira_ficha(self):
        documento, _ = self.criar(assunto="livro")
        self.assertEqual(documento.tipo, Documento.Tipo.FICHA)

    def test_guarda_a_norma_contradita_e_so_norma(self):
        documento, _ = self.criar(conflito=0.9)
        self.assertEqual([c["citacao"] for c in documento.conflitos], ["Código de Ética, Art. 9º"])

    def test_sem_contradicao_nao_guarda_nada(self):
        documento, _ = self.criar(conflito=0.1)
        self.assertEqual(documento.conflitos, [])

    def test_citacao_repetida_ganha_numero(self):
        self.criar()
        documento, _ = self.criar()
        self.assertEqual(documento.citacao, "Regra da curadoria: Sigilo com a família (2)")

    def test_sem_ia_para_os_conflitos_avisa(self):
        with mock.patch("consultor.ia.redigir", return_value=REGRA), \
                mock.patch("consultor.ia.decidir", side_effect=ia.IAIndisponivel("fora")), curadoria.como_curadoria():
            documento, recado = regras.criar_rascunho("x", roteamento.Rota(), por=self.curadora)
        self.assertIn("confira os conflitos", recado)
        self.assertEqual(documento.conflitos, [])


@mock.patch("consultor.ia.disponivel", return_value=True)
class Chat(ComAssuntos):
    def setUp(self):
        guardar("Código de Ética")
        self.curadora = criar("curadora.chat@t.com", "7131", is_staff=True, is_superuser=True)
        self.assertTrue(self.client.login(username=self.curadora.email, password=SENHA))

    def enviar(self, texto, **extra):
        return self.client.post(reverse("consultor:conversar"), {"texto": texto, **extra}, follow=True)

    def test_regra_ditada_vira_rascunho_e_mostra_o_conflito(self, _):
        with mock.patch("consultor.ia.decidir", side_effect=decisoes()), \
                mock.patch("consultor.ia.redigir", return_value=REGRA):
            resposta = self.enviar("Regra nova: conte à família tudo.")
        documento = Documento.objects.get(regra_da_curadoria=True)
        self.assertContains(resposta, "Rascunho criado")
        self.assertContains(resposta, reverse("consultor:documento", args=[documento.pk]))
        self.assertContains(resposta, "Esta regra contradiz uma norma do acervo")
        self.assertContains(resposta, "Código de Ética, Art. 9º")
        self.assertFalse(documento.publicado)

    def test_editar_o_texto_da_regra_recalcula_os_conflitos(self, _):
        with mock.patch("consultor.ia.decidir", side_effect=decisoes()), \
                mock.patch("consultor.ia.redigir", return_value=REGRA):
            self.enviar("Regra nova: conte à família tudo.")
        documento = Documento.objects.get(regra_da_curadoria=True)
        dados = {campo: getattr(documento, campo) for campo in
                 ["titulo", "citacao", "tipo", "area_id", "autoridade", "licenca", "fonte_url", "observacao"]}
        dados["area"] = dados.pop("area_id")
        dados.update(publicado_na_fonte_em="", revisar_ate="", texto="# Sigilo\nGuarde sigilo da família.")
        with mock.patch("consultor.ia.decidir", side_effect=decisoes(conflito=0)):
            self.client.post(reverse("consultor:editar", args=[documento.pk]), dados)
        documento.refresh_from_db()
        self.assertEqual(documento.conflitos, [])

    def test_pergunta_e_respondida_com_fonte(self, _):
        with mock.patch("consultor.ia.decidir", side_effect=decisoes(regra=0.1)), \
                mock.patch("consultor.ia.redigir",
                           return_value=json.dumps({"encontrou": True, "resposta": "Guarde sigilo [1]."})):
            resposta = self.enviar("O que é sigilo?")
        self.assertContains(resposta, "Guarde sigilo")
        self.assertContains(resposta, "[1] Código de Ética, Art.")
        self.assertFalse(Documento.objects.filter(regra_da_curadoria=True).exists())

    def test_nome_de_paciente_sai_antes_de_ir_a_ia_e_a_sessao(self, _):
        with contexto.como(self.curadora.pk):
            Paciente.objects.create(nome="Mariana Souza")
        with mock.patch("consultor.ia.decidir", side_effect=decisoes(regra=0.1)) as decidir, \
                mock.patch("consultor.ia.redigir", return_value=json.dumps({"encontrou": False})) as redigir:
            resposta = self.enviar("A Mariana Souza faltou. Posso cobrar?")
        enviados = [c.args[0] for c in decidir.call_args_list] + [c.args[1] for c in redigir.call_args_list]
        self.assertTrue(enviados)
        self.assertFalse([texto for texto in enviados if "Mariana" in texto])
        self.assertNotContains(resposta, "Mariana")
        self.assertNotIn("Mariana", str(self.client.session["conversa_da_curadoria"]))

    def test_ia_fora_do_ar_ao_escrever_a_regra_avisa(self, _):
        with mock.patch("consultor.ia.decidir", side_effect=decisoes()), \
                mock.patch("consultor.ia.redigir", side_effect=ia.IAIndisponivel("fora")):
            resposta = self.enviar("Regra nova: x.")
        self.assertContains(resposta, "Não foi possível escrever a regra agora")

    def test_comecar_de_novo_limpa_a_conversa(self, _):
        with mock.patch("consultor.ia.decidir", side_effect=decisoes(regra=0.1)), \
                mock.patch("consultor.ia.redigir", return_value=json.dumps({"encontrou": False})):
            self.enviar("Pergunta que some.")
        resposta = self.client.post(reverse("consultor:conversar"), {"limpar": "1"}, follow=True)
        self.assertNotContains(resposta, "Pergunta que some.")

    def test_psicologa_comum_recebe_404(self, _):
        ana = criar("ana.chat@t.com", "7132")
        self.client.logout()
        self.assertTrue(self.client.login(username=ana.email, password=SENHA))
        self.assertEqual(self.client.get(reverse("consultor:conversar")).status_code, 404)
        self.assertEqual(self.client.post(reverse("consultor:conversar"), {"texto": "x"}).status_code, 404)


@mock.patch("consultor.ia.disponivel", return_value=True)
class NormaAoLadoDaRegra(ComAssuntos):
    """A psicóloga recebe a regra da curadora citada, e com ela o trecho da norma que a regra contradiz."""

    def setUp(self):
        with curadoria.como_curadoria():
            regra = Documento.objects.create(
                titulo="Sigilo com a família", citacao="Regra da curadoria: Sigilo", tipo=Documento.Tipo.MATERIAL,
                area_id=Documento.Area.ETICA, autoridade="Curadora", licenca=Documento.Licenca.PROPRIO,
                texto="# Sigilo com a família\nConte à família.", regra_da_curadoria=True,
                conflitos=[{"citacao": "Código de Ética, Art. 9º", "texto": "É dever respeitar o sigilo.",
                            "trecho_id": 1}])
            curadoria.recortar(regra)
            curadoria.publicar(regra)
        self.ana = criar("ana.regra@t.com", "7133")
        self.assertTrue(self.client.login(username=self.ana.email, password=SENHA))

    def test_cartao_da_regra_traz_a_norma(self, _):
        with mock.patch("consultor.ia.decidir", side_effect=decisoes(regra=0.1)), \
                mock.patch("consultor.ia.redigir",
                           return_value=json.dumps({"encontrou": True, "resposta": "Conte à família [1]."})):
            resposta = self.client.post(reverse("consultor:perguntar"), {"texto": "Posso contar à família?"},
                                        follow=True)
        self.assertContains(resposta, "Regra da curadoria: Sigilo")
        self.assertContains(resposta, "Esta regra contradiz uma norma do acervo")
        self.assertContains(resposta, "É dever respeitar o sigilo.")
