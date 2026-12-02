"""A IA de prontuário na linguagem do CFP, e o guia de como escrever (ADR-153).

O que estes testes protegem: que os nomes conhecidos **em volta** do paciente — o par do casal, o contato de
emergência, o pagador — também saem antes de o texto ir para fora; que o registro é montado por código, na ordem
do Manual, dizendo o que faltou; que a resposta fora do formato não derruba a tela; que o que sobra com cara de
nome vira aviso; e que o guia aparece para quem escreve à mão.

Nada aqui chama a OpenAI.
"""

import json
from datetime import datetime
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from atendimentos import servicos as agenda
from atendimentos.models import Consulta
from contas.models import Psicologo
from core import contexto
from pacientes.models import ContatoDeEmergencia, Paciente
from pacientes.servicos import cadastrar_paciente, criar_caso_coletivo
from prontuarios import guia, ia, redacao

SENHA = "senha-de-teste-123"


def momento(dia, hora=10):
    return timezone.make_aware(datetime(2026, 9, dia, hora))


def criar_psicologo(email, cpf, crp, **extra):
    return Psicologo.objects.create_user(
        email=email, password=SENHA, nome_completo=email, cpf=cpf,
        telefone="31988887777", crp_regiao="04", crp_numero=crp, **extra)


class LeituraDaResposta(SimpleTestCase):
    def _json(self, **partes):
        base = {"tema": "", "intervencoes": "", "resposta": "", "continuidade": "", "alteracoes": [], "atencao": []}
        base.update(partes)
        return json.dumps(base)

    def test_monta_o_texto_corrido_na_ordem_do_manual(self):
        """Tema e intervenções no primeiro parágrafo, a resposta no segundo, a continuidade no terceiro."""
        r = ia.ler_resposta(self._json(tema="T.", intervencoes="I.", resposta="R.", continuidade="C."))
        self.assertEqual(r.texto, "T. I.\n\nR.\n\nC.")
        self.assertEqual(r.nao_relatado, ())

    def test_o_que_o_relato_nao_trouxe_vira_aviso_e_nao_texto(self):
        """Antes o modelo escrevia uma frase de ausência no meio do registro; agora o código sabe o que faltou."""
        r = ia.ler_resposta(self._json(tema="T.", resposta="R."))
        self.assertEqual(r.texto, "T.\n\nR.")
        self.assertEqual(r.nao_relatado, ("Intervenções e procedimentos técnicos",
                                          "Encaminhamentos e próximos passos"))

    def test_alteracoes_e_atencao_chegam_limpas(self):
        r = ia.ler_resposta(self._json(tema="T.", alteracoes=["Fala literal resumida", "  "], atencao=["Risco"]))
        self.assertEqual(r.alteracoes, ("Fala literal resumida",))
        self.assertEqual(r.atencao, ("Risco",))

    def test_resposta_fora_do_formato_vem_inteira_com_aviso(self):
        """Falha de formato não derruba a tela (ADR-111): o texto volta, e a psicóloga é avisada."""
        r = ia.ler_resposta("Paciente relata desentendimento recente.")
        self.assertEqual(r.texto, "Paciente relata desentendimento recente.")
        self.assertTrue(r.atencao)
        self.assertEqual(r.nao_relatado, ())

    def test_sao_quatro_partes_com_os_titulos_dos_pontos(self):
        self.assertEqual([titulo for _, titulo in ia.PARTES], [titulo for titulo, _ in ia.PONTOS])


@override_settings(OPENAI_API_KEY="sk-de-mentira")
class SaidaEstruturada(SimpleTestCase):
    def _resposta(self, texto):
        resposta = MagicMock()
        resposta.choices[0].message.content = texto
        return resposta

    def test_pede_o_esquema_estrito(self):
        cliente = MagicMock()
        cliente.chat.completions.create.return_value = self._resposta('{"tema": "T."}')
        with patch("prontuarios.ia._cliente", return_value=cliente):
            ia.sintetizar("relato fictício")
        formato = cliente.chat.completions.create.call_args.kwargs["response_format"]
        self.assertEqual(formato["type"], "json_schema")
        self.assertTrue(formato["json_schema"]["strict"])

    def test_modelo_sem_esquema_cai_para_o_modo_json(self):
        erro = Exception("Error code: 400 - Invalid parameter: 'response_format' of type 'json_schema'")
        cliente = MagicMock()
        cliente.chat.completions.create.side_effect = [erro, self._resposta('{"tema": "T."}')]
        with patch("prontuarios.ia._cliente", return_value=cliente):
            r = ia.sintetizar("relato fictício")
        self.assertEqual(r.texto, "T.")
        self.assertEqual(cliente.chat.completions.create.call_args.kwargs["response_format"],
                         {"type": "json_object"})

    def test_resposta_toda_vazia_e_recusada_com_recado(self):
        cliente = MagicMock()
        cliente.chat.completions.create.return_value = self._resposta('{"tema": ""}')
        with patch("prontuarios.ia._cliente", return_value=cliente):
            with self.assertRaises(ia.IAIndisponivel):
                ia.sintetizar("relato fictício")


class PossiveisNomes(SimpleTestCase):
    def test_acha_maiuscula_no_meio_da_frase(self):
        texto = "Paciente relata conflito com Joana no trabalho. Relata também que a Petrobras mudou o horário."
        self.assertEqual(redacao.possiveis_nomes(texto), ["Joana", "Petrobras"])

    def test_ignora_comeco_de_frase_sigla_e_abordagem(self):
        texto = ("Paciente chegou cedo. Realizada psicoeducação. Encaminhada ao CAPS. Relata ter lido sobre "
                 "Gestalt-terapia.\n\nObservou-se: Melhora do sono.")
        self.assertEqual(redacao.possiveis_nomes(texto), [])

    def test_aviso_diz_o_que_conferir(self):
        avisos = redacao.avisos_de_sigilo("Paciente relata briga com [nome omitido] e com Joana.")
        self.assertEqual(len(avisos), 2)
        self.assertIn("[nome omitido]", avisos[0])
        self.assertIn("Joana", avisos[1])


class Guia(SimpleTestCase):
    def test_os_quatro_pontos_tem_exemplo_e_cuidado(self):
        self.assertEqual(len(guia.PONTOS), 4)
        for ponto in guia.PONTOS:
            with self.subTest(ponto=ponto.titulo):
                self.assertTrue(ponto.o_que_contar)
                self.assertTrue(ponto.exemplos)
                self.assertTrue(ponto.cuidado)

    def test_exemplos_do_prontuario_sao_impessoais(self):
        """O guia ensina terceira pessoa; o exemplo que usasse primeira pessoa ensinaria o contrário."""
        for ponto in guia.PONTOS:
            for exemplo in ponto.exemplos:
                with self.subTest(registro=exemplo.registro):
                    for marca in (" eu ", " fiz ", " expliquei ", " minha "):
                        self.assertNotIn(marca, f" {exemplo.registro.lower()} ")

    def test_procedimentos_so_da_propria_abordagem(self):
        grupos = guia.procedimentos_para(["TCC", "OUTRA"], {"TCC": "Terapia cognitivo-comportamental (TCC)"})
        self.assertEqual([g for g, _ in grupos], ["Em qualquer abordagem", "Terapia cognitivo-comportamental (TCC)"])
        self.assertEqual(len(guia.procedimentos_para(None, {})), 1)

    def test_toda_lista_de_abordagem_aponta_para_um_codigo_do_catalogo(self):
        from contas.abordagens import ABORDAGENS
        codigos = {codigo for codigo, _ in ABORDAGENS}
        self.assertLessEqual(set(guia.PROCEDIMENTOS_POR_ABORDAGEM), codigos)


class NomesAEsconder(TestCase):
    """ADR-153: na primeira versão, o par do casal, o contato e o pagador iam para a OpenAI com o próprio nome."""

    @classmethod
    def setUpTestData(cls):
        cls.ana = criar_psicologo("ana.nomes@exemplo.com", "11111111111", "717171")
        with contexto.como(cls.ana.pk):
            cls.maria = Paciente(nome="Maria Fictícia")
            cadastrar_paciente(cls.maria)
            cls.joao = Paciente(nome="João Inventado", nome_social="Jota")
            cadastrar_paciente(cls.joao)
            casal = criar_caso_coletivo([cls.maria, cls.joao], descricao="Casal")
            casal.pagador_paciente = None   # pagador de fora, no lugar do participante que vem por padrão
            casal.pagador_nome = "Pedro Pagante"
            casal.save()
            ContatoDeEmergencia.objects.create(paciente=cls.maria, nome="Clara Contato", parentesco="irmã",
                                               telefone="31988887777")

    def test_esconde_o_par_do_casal_o_contato_e_o_pagador(self):
        with contexto.como(self.ana.pk):
            nomes = redacao.nomes_a_esconder(self.maria, self.ana)
        for esperado in ("Maria Fictícia", "João Inventado", "Jota", "Pedro Pagante", "Clara Contato"):
            self.assertIn(esperado, nomes)
        relato = "Maria contou que o João, ou Jota, discutiu com Pedro; a Clara ligou."
        limpo = ia.anonimizar(relato, nomes=nomes)
        for nome in ("Maria", "João", "Jota", "Pedro", "Clara"):
            self.assertNotIn(nome, limpo)

    def test_nao_repete_nome(self):
        with contexto.como(self.ana.pk):
            nomes = redacao.nomes_a_esconder(self.maria, self.ana)
        self.assertEqual(len(nomes), len(set(nomes)))


@override_settings(OPENAI_API_KEY="sk-de-mentira")
class TelaDeEscrever(TransactionTestCase):
    """`TransactionTestCase` pelo motivo de sempre nas telas: o middleware usa `SET LOCAL ROLE`."""

    def setUp(self):
        self.ana = criar_psicologo("ana.guia@exemplo.com", "11111111111", "727272", abordagens=["TCC"])
        with contexto.como(self.ana.pk):
            self.marcos = Paciente(nome="Marcos Guia")
            caso = cadastrar_paciente(self.marcos)
            self.sessao = agenda.cadastrar_avulsa(caso, estado=Consulta.Estado.REALIZADA, inicio=momento(3))
        self.assertTrue(self.client.login(username=self.ana.email, password=SENHA))

    def url(self, nome="prontuarios:escrever"):
        return reverse(nome, args=[self.sessao.pk, self.marcos.pk])

    def test_o_guia_aparece_mesmo_com_a_ia_desligada(self):
        self.assertFalse(self.ana.usa_ia_no_prontuario)
        resposta = self.client.get(self.url())
        self.assertContains(resposta, "Como escrever o registro desta sessão")
        self.assertContains(resposta, "Como fica no prontuário")
        self.assertContains(resposta, "reestruturação cognitiva")   # a lista da própria abordagem

    def test_redigir_devolve_a_conferencia_e_grava_so_o_texto(self):
        Psicologo.objects.filter(pk=self.ana.pk).update(usa_ia_no_prontuario=True)
        devolvida = ia.Redacao(partes={"tema": "Paciente relata desentendimento recente.", "intervencoes": "",
                                       "resposta": "", "continuidade": ""},
                               alteracoes=("Nome de terceiro substituído por 'a parceira'",))
        with patch("prontuarios.ia.sintetizar", return_value=devolvida):
            resposta = self.client.post(self.url("prontuarios:redigir"), {"relato": "relato fictício"})
        self.assertEqual(resposta.status_code, 200)
        corpo = resposta.json()
        self.assertEqual(corpo["texto"], "Paciente relata desentendimento recente.")
        self.assertEqual(corpo["alteracoes"], ["Nome de terceiro substituído por 'a parceira'"])
        self.assertIn("Encaminhamentos e próximos passos", corpo["nao_relatado"])
        self.assertEqual(corpo["atencao"], [])
