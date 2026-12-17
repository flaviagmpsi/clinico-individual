"""A página do Consultor (fatia 2): responder só com o acervo, conferir por código, tirar nomes, isolar contas."""

import json
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from consultor import curadoria, respostas
from consultor.models import Conversa, Documento, Pergunta
from consultor.tests import ComAssuntos
from contas.models import Psicologo
from core import contexto
from pacientes.models import Paciente

SENHA = "Senha-de-teste-123!"

CODIGO = """Art. 9º É dever do psicólogo respeitar o sigilo profissional a fim de proteger, por meio da \
confidencialidade, a intimidade das pessoas, grupos ou organizações, a que tenha acesso no exercício profissional.
Art. 20. O psicólogo, ao promover publicamente seus serviços, por quaisquer meios, individual ou coletivamente, \
informará o seu nome completo, o CRP e seu número de registro."""


def trecho(texto, citacao="Código de Ética, Art. 9º"):
    documento = SimpleNamespace(titulo="Código de Ética", fonte_url="", revogado=False, em_revisao=False,
                                area=SimpleNamespace(a_quem_perguntar=""),
                                conflitos=[])
    return SimpleNamespace(texto=texto, citacao=citacao, caminho="", documento=documento, pk=1)


def criar(email, crp):
    pessoa = Psicologo.objects.create_user(
        email=email, password=SENHA, nome_completo=f"Pessoa {crp}", crp_regiao="04", crp_numero=crp)
    Psicologo.objects.filter(pk=pessoa.pk).update(quiz_concluido_em=timezone.now())
    return pessoa


class Conferencia(SimpleTestCase):
    """A trava que não deixa a IA citar o que não recebeu nem inventar texto entre aspas."""

    def setUp(self):
        self.trechos = [trecho("É dever do psicólogo respeitar o sigilo profissional."),
                        trecho("Informará o seu nome completo, o CRP e seu número de registro.",
                               citacao="Código de Ética, Art. 20")]

    def test_renumera_as_fontes_na_ordem_em_que_aparecem(self):
        bruto = json.dumps({"encontrou": True, "resposta": "Divulgue o CRP [2]. E guarde sigilo [1]."})
        encontrou, resposta, fontes = respostas.conferir(bruto, self.trechos)
        self.assertTrue(encontrou)
        self.assertEqual(resposta, "Divulgue o CRP [1]. E guarde sigilo [2].")
        self.assertEqual([f["citacao"] for f in fontes], ["Código de Ética, Art. 20", "Código de Ética, Art. 9º"])

    def test_citacao_literal_que_esta_no_trecho_passa(self):
        bruto = json.dumps({"encontrou": True,
                            "resposta": 'O Código diz que "é dever do psicólogo respeitar o sigilo" [1].'})
        self.assertTrue(respostas.conferir(bruto, self.trechos)[0])

    def test_citacao_entre_aspas_inventada_derruba_a_resposta(self):
        bruto = json.dumps({"encontrou": True,
                            "resposta": 'O Código diz que "o sigilo pode ser quebrado à vontade" [1].'})
        with self.assertRaises(respostas.RespostaSemApoio):
            respostas.conferir(bruto, self.trechos)

    def test_fonte_que_nao_foi_enviada_derruba_a_resposta(self):
        bruto = json.dumps({"encontrou": True, "resposta": "Guarde sigilo [3]."})
        with self.assertRaises(respostas.RespostaSemApoio):
            respostas.conferir(bruto, self.trechos)

    def test_resposta_sem_fonte_derruba(self):
        bruto = json.dumps({"encontrou": True, "resposta": "Guarde sigilo sempre."})
        with self.assertRaises(respostas.RespostaSemApoio):
            respostas.conferir(bruto, self.trechos)

    def test_formato_errado_derruba(self):
        with self.assertRaises(respostas.RespostaSemApoio):
            respostas.conferir("não é json", self.trechos)

    def test_nao_encontrou_e_aceito(self):
        self.assertEqual(respostas.conferir('{"encontrou": false, "resposta": ""}', self.trechos), (False, "", []))


class Nomes(SimpleTestCase):
    def test_tira_o_nome_e_conta(self):
        limpo, quantos = respostas.tirar_nomes("A Mariana Souza pediu sigilo à mãe.", ["Mariana Souza"])
        self.assertEqual(limpo, "A [nome omitido] pediu sigilo à mãe.")
        self.assertEqual(quantos, 1)

    def test_substantivo_comum_em_minuscula_fica(self):
        limpo, quantos = respostas.tirar_nomes("contou uma vitória no trabalho", ["Vitória Campos"])
        self.assertEqual((limpo, quantos), ("contou uma vitória no trabalho", 0))


@override_settings(CONSULTOR_PERGUNTAS_POR_MES=100)
class Pagina(ComAssuntos):
    def setUp(self):
        with curadoria.como_curadoria():
            curadoria.guardar_norma(citacao="Código de Ética", titulo="Código de Ética Profissional do Psicólogo",
                                    texto=CODIGO, area=Documento.Area.ETICA, autoridade="CFP", publicar_ja=True)
        self.ana = criar("ana.consultor2@t.com", "7201")
        with contexto.como(self.ana.pk):
            Paciente.objects.create(nome="Mariana Souza")
        self.assertTrue(self.client.login(username=self.ana.email, password=SENHA))

    def perguntar(self, texto, **extra):
        return self.client.post(reverse("consultor:perguntar"), {"texto": texto, **extra}, follow=True)

    def test_topo_tem_o_botao_e_a_pagina_abre_enxuta(self):
        resposta = self.client.get(reverse("consultor:inicio"))
        self.assertContains(resposta, 'href="/consultor/"')
        self.assertContains(resposta, "Saiba o que o Consultor pode responder")
        self.assertContains(resposta, "Veja as trilhas de aprendizado")
        self.assertContains(resposta, "Não escreva nome de paciente")

    def test_sobre_lista_os_temas_do_acervo_publicado(self):
        resposta = self.client.get(reverse("consultor:inicio"), {"sobre": "1"})
        self.assertContains(resposta, "Ética e CRP")
        self.assertContains(resposta, "Código de Ética")
        self.assertContains(resposta, "Não calcula o seu imposto")

    @mock.patch("consultor.ia.disponivel", return_value=True)
    @mock.patch("consultor.ia.redigir")
    def test_responde_com_fonte_e_nome_nao_sai_da_maquina(self, redigir, _):
        redigir.return_value = json.dumps(
            {"encontrou": True, "resposta": 'É dever "respeitar o sigilo profissional" [1].'})
        resposta = self.perguntar("A Mariana Souza pediu sigilo. Posso contar para a mãe?")

        enviado = redigir.call_args.args[1]
        self.assertNotIn("Mariana", enviado)
        self.assertIn("[nome omitido]", enviado)
        with contexto.como(self.ana.pk):
            pergunta = Pergunta.objects.get()
        self.assertTrue(pergunta.encontrou)
        self.assertEqual(pergunta.nomes_retirados, 1)
        self.assertNotIn("Mariana", pergunta.texto)
        self.assertContains(resposta, "Código de Ética, Art. 9º")
        self.assertContains(resposta, "1 nome retirado antes do envio")
        self.assertContains(resposta, 'href="#fonte-')

    @mock.patch("consultor.ia.disponivel", return_value=True)
    @mock.patch("consultor.ia.redigir")
    def test_citacao_inventada_vira_nao_encontrei_com_a_quem_perguntar(self, redigir, _):
        redigir.return_value = json.dumps(
            {"encontrou": True, "resposta": 'A norma diz que "pode contar tudo à família" [1].'})
        resposta = self.perguntar("Posso quebrar o sigilo?")
        self.assertContains(resposta, "A resposta não está nas fontes")
        self.assertContains(resposta, "Orientação Técnica (COF) do seu CRP")
        self.assertNotContains(resposta, "pode contar tudo")

    @mock.patch("consultor.ia.disponivel", return_value=True)
    @mock.patch("consultor.ia.redigir",
                return_value='{"encontrou": false, "tema": "etica", "resposta": ""}')
    def test_a_quem_perguntar_segue_o_assunto_que_a_ia_identificou(self, *_):
        resposta = self.perguntar("Como fica o sigilo profissional com adolescente? E quanto pago de INSS?")
        self.assertContains(resposta, "procure a Orientação Técnica (COF) do seu CRP.")
        self.assertNotContains(resposta, "um contador")

    @mock.patch("consultor.ia.disponivel", return_value=False)
    def test_sem_ia_mostra_os_trechos_mais_proximos(self, _):
        resposta = self.perguntar("Como fica o sigilo profissional?")
        self.assertContains(resposta, "Trechos mais próximos")
        self.assertContains(resposta, "A resposta escrita não está disponível agora")

    def test_pergunta_fora_do_acervo_diz_a_quem_perguntar(self):
        resposta = self.perguntar("Qual a alíquota do imposto sobre grandes fortunas?")
        self.assertContains(resposta, "A resposta não está nas fontes")
        self.assertContains(resposta, "um contador")

    @override_settings(CONSULTOR_PERGUNTAS_POR_MES=1)
    @mock.patch("consultor.ia.disponivel", return_value=False)
    def test_teto_do_mes(self, _):
        self.perguntar("Como fica o sigilo profissional?")
        resposta = self.perguntar("E a divulgação do CRP?")
        self.assertContains(resposta, "Você já fez as 1 perguntas deste mês")
        with contexto.como(self.ana.pk):
            self.assertEqual(Pergunta.objects.count(), 1)

    @mock.patch("consultor.ia.disponivel", return_value=True)
    @mock.patch("consultor.ia.redigir", return_value='{"encontrou": true, "resposta": "Guarde sigilo [1]."}')
    def test_avaliar_e_desfazer(self, *_):
        self.perguntar("Como fica o sigilo profissional?")
        with contexto.como(self.ana.pk):
            pergunta = Pergunta.objects.get()
        url = reverse("consultor:avaliar", args=[pergunta.pk])
        self.client.post(url, {"valor": "1"})
        with contexto.como(self.ana.pk):
            pergunta.refresh_from_db()
            self.assertEqual(pergunta.avaliacao, 1)
        self.client.post(url, {"valor": "1"})
        with contexto.como(self.ana.pk):
            pergunta.refresh_from_db()
            self.assertIsNone(pergunta.avaliacao)

    @mock.patch("consultor.ia.disponivel", return_value=False)
    def test_outra_conta_nao_ve_nem_apaga_a_conversa(self, _):
        self.perguntar("Como fica o sigilo profissional?")
        with contexto.como(self.ana.pk):
            conversa = Conversa.objects.get()
        bruno = criar("bruno.consultor2@t.com", "7202")
        self.client.logout()
        self.assertTrue(self.client.login(username=bruno.email, password=SENHA))
        self.assertEqual(self.client.get(reverse("consultor:conversa", args=[conversa.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("consultor:apagar", args=[conversa.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("consultor:conversas")), "sigilo")
        with contexto.como(self.ana.pk):
            self.assertTrue(Conversa.objects.exists())

    @mock.patch("consultor.ia.disponivel", return_value=False)
    def test_apagar_a_propria_conversa(self, _):
        self.perguntar("Como fica o sigilo profissional?")
        with contexto.como(self.ana.pk):
            conversa = Conversa.objects.get()
        self.client.post(reverse("consultor:apagar", args=[conversa.pk]))
        with contexto.como(self.ana.pk):
            self.assertFalse(Conversa.objects.exists())
            self.assertFalse(Pergunta.objects.exists())

    def test_pergunta_vazia_nao_conta(self):
        resposta = self.perguntar("   ")
        self.assertContains(resposta, "Escreva a sua dúvida")
        with contexto.como(self.ana.pk):
            self.assertFalse(Pergunta.objects.exists())

    def test_trilhas_lista_so_material_publicado(self):
        with curadoria.como_curadoria():
            Documento.objects.create(
                titulo="Trilha: Começando como autônoma", citacao="Trilha: Começando como autônoma",
                tipo=Documento.Tipo.MATERIAL, area_id=Documento.Area.IMPOSTO, autoridade="Time do Polaris",
                licenca=Documento.Licenca.PROPRIO, texto="## Lição 1\nTexto **forte**.",
                situacao=Documento.Situacao.PUBLICADO)
        resposta = self.client.get(reverse("consultor:trilhas"))
        self.assertContains(resposta, "Começando como autônoma")
        self.assertNotContains(resposta, "Código de Ética")


class Caput(ComAssuntos):
    """Parágrafo achado pela busca leva junto o caput do artigo (a IA recusava o § 1º sozinho)."""

    def test_paragrafo_traz_o_caput_logo_depois(self):
        # Artigo longo, como o da lei de verdade: só o longo é cortado em caput + parágrafos (`cortes.py`).
        enchimento = " ".join(["Os estabelecimentos de saúde públicos e privados notificam."] * 40)
        texto = (f"Art. 6º Os casos de violência autoprovocada são de notificação compulsória. {enchimento}\n"
                 "§ 1º Entende-se por violência autoprovocada a tentativa de suicídio.\n"
                 "Art. 7º Outro assunto.")
        with curadoria.como_curadoria():
            documento, _ = curadoria.guardar_norma(citacao="Lei X", titulo="Lei X", texto=texto,
                                                   area=Documento.Area.REDE, autoridade="PR", publicar_ja=True)
        rotulos = [t.rotulo for t in documento.trechos.order_by("ordem")]
        self.assertIn("Art. 6º, § 1º", rotulos)
        paragrafo = documento.trechos.get(rotulo="Art. 6º, § 1º")
        self.assertEqual([t.rotulo for t in respostas.com_caput([paragrafo])], ["Art. 6º, § 1º", "Art. 6º"])

    def test_caput_ja_presente_nao_repete(self):
        texto = "Art. 6º Caput do artigo.\n§ 1º Um parágrafo."
        with curadoria.como_curadoria():
            documento, _ = curadoria.guardar_norma(citacao="Lei Y", titulo="Lei Y", texto=texto,
                                                   area=Documento.Area.REDE, autoridade="PR", publicar_ja=True)
        todos = list(documento.trechos.order_by("ordem"))
        self.assertEqual(len(respostas.com_caput(todos)), len(todos))


@override_settings(CONSULTOR_PERGUNTAS_POR_MES=100)
class Chat(ComAssuntos):
    """A conversa sem recarregar (pedido de 2026-12-02), a memória da conversa e o erro que vira recado."""

    def setUp(self):
        with curadoria.como_curadoria():
            curadoria.guardar_norma(citacao="Código de Ética", titulo="Código de Ética Profissional do Psicólogo",
                                    texto=CODIGO, area=Documento.Area.ETICA, autoridade="CFP", publicar_ja=True)
        self.ana = criar("ana.chat@t.com", "7501")
        self.assertTrue(self.client.login(username=self.ana.email, password=SENHA))

    def enviar(self, texto, **extra):
        return self.client.post(reverse("consultor:perguntar"), {"texto": texto, **extra},
                                HTTP_X_REQUESTED_WITH="fetch")

    @mock.patch("consultor.ia.disponivel", return_value=True)
    @mock.patch("consultor.ia.redigir", return_value='{"encontrou": true, "tema": "etica", "resposta": "Guarde sigilo [1]."}')
    def test_chat_recebe_o_bloco_da_resposta_em_json(self, *_):
        dados = self.enviar("Como fica o sigilo profissional?").json()
        self.assertIn("Guarde sigilo", dados["html"])
        self.assertIn("Como fica o sigilo profissional?", dados["html"])
        self.assertEqual(dados["url"], reverse("consultor:conversa", args=[dados["conversa"]]))

    @mock.patch("consultor.ia.disponivel", return_value=True)
    @mock.patch("consultor.ia.redigir", return_value='{"encontrou": true, "tema": "etica", "resposta": "Guarde sigilo [1]."}')
    def test_a_pergunta_seguinte_leva_a_conversa_junto(self, redigir, _):
        conversa = self.enviar("Como fica o sigilo profissional?").json()["conversa"]
        self.enviar("E com adolescente?", conversa=conversa)
        pedido = redigir.call_args.args[1]
        self.assertIn("Conversa até aqui", pedido)
        self.assertIn("Como fica o sigilo profissional?", pedido)
        self.assertIn("Pergunta: E com adolescente?", pedido)

    def test_instrucao_aceita_resposta_parcial(self):
        self.assertIn("responda essa parte", respostas.INSTRUCOES)

    @mock.patch("consultor.respostas.perguntar", side_effect=RuntimeError("quebrou"))
    def test_falha_vira_recado_e_nunca_pagina_quebrada(self, _):
        with self.assertLogs("consultor.views", level="ERROR"):
            dados = self.enviar("Qualquer coisa?").json()
        self.assertIn("Não foi possível responder agora", dados["erro"])
        with self.assertLogs("consultor.views", level="ERROR"):
            resposta = self.client.post(reverse("consultor:perguntar"), {"texto": "Qualquer coisa?"}, follow=True)
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "Não foi possível responder agora")

    def test_pergunta_vazia_no_chat(self):
        self.assertIn("Escreva a sua dúvida", self.enviar("  ").json()["erro"])
