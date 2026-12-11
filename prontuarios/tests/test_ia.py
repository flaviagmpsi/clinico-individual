"""A escrita assistida do registro de sessão (ADR-111).

O que estes testes protegem, em ordem de gravidade: que **nenhum nome conhecido sai da máquina**, que a IA não
recebe dado de identificação, e que o recurso só aparece com as duas chaves — a do servidor e a da psicóloga.

Nada aqui chama a OpenAI. A anonimização e a montagem do contexto são funções puras justamente para poderem ser
testadas sem rede; as views são testadas com a chamada trocada por uma que não sai da máquina.
"""

from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from prontuarios import ia


class Anonimizacao(SimpleTestCase):
    def test_tira_o_nome_inteiro_e_cada_parte_dele(self):
        texto = "Maria Clara Souza chegou atrasada; Maria falou da mãe, e Souza é o sobrenome do pai."
        limpo = ia.anonimizar(texto, nomes=["Maria Clara Souza"])
        for pedaco in ("Maria", "Clara", "Souza"):
            self.assertNotIn(pedaco, limpo)
        self.assertIn("chegou atrasada", limpo)

    def test_o_nome_inteiro_vira_um_substituto_so(self):
        """Trocar parte por parte deixaria três marcas emendadas onde havia um nome."""
        limpo = ia.anonimizar("Falei com Ana Ribeiro ontem.", nomes=["Ana Ribeiro"])
        self.assertEqual(limpo.count("[nome omitido]"), 1)
        self.assertEqual(limpo, "Falei com [nome omitido] ontem.")

    def test_ignora_acento_porque_a_transcricao_erra_acento_o_tempo_todo(self):
        for escrito in ("Antônio", "ANTONIO", "Antonio"):
            with self.subTest(escrito=escrito):
                limpo = ia.anonimizar(f"o paciente {escrito} disse", nomes=["Antônio"])
                self.assertEqual(limpo, "o paciente [nome omitido] disse")

    def test_nome_que_tambem_e_palavra_comum_so_sai_com_inicial_maiuscula(self):
        """Achado real: uma paciente chamada Vitória tinha o relato corrompido.

        "contou uma vitória no trabalho" virava "contou uma [nome omitido] no trabalho", e o relato chegava
        assim ao modelo — em silêncio, porque ninguém compara o antes com o depois. Exigir inicial maiúscula
        separa o nome próprio do substantivo, que é como a escrita já os separa.
        """
        casos = [
            ("Vitória Campos", "A Vitória contou uma vitória e falou dos campos do avô.",
             "A [nome omitido] contou uma vitória e falou dos campos do avô."),
            ("Rosa Leão", "A Rosa ganhou uma rosa e tem coração de leão.",
             "A [nome omitido] ganhou uma rosa e tem coração de leão."),
            ("Rafael Pinto", "O Rafael desenhou um pinto.",
             "O [nome omitido] desenhou um pinto."),
        ]
        for nome, antes, esperado in casos:
            with self.subTest(nome=nome):
                self.assertEqual(ia.anonimizar(antes, nomes=[nome]), esperado)

    def test_o_nome_composto_sai_mesmo_em_minuscula(self):
        """"vitória campos" em sequência não é frase de ninguém — aí a caixa pode ser ignorada com segurança."""
        self.assertEqual(ia.anonimizar("falei com vitória campos ontem", nomes=["Vitória Campos"]),
                         "falei com [nome omitido] ontem")

    def test_dobrar_acento_nao_muda_o_tamanho_do_texto(self):
        """A busca é no texto sem acento e o recorte no original: um caractere a mais desalinharia tudo.

        Há caracteres que se decompõem em vários — a ligadura "ﬁ" vira "fi" —, e a versão ingênua da função
        cortava a frase no lugar errado dali em diante.
        """
        for texto in ("ação", "ﬁcou", "coração ﬁel", "Ana ﬁcou à toa"):
            with self.subTest(texto=texto):
                self.assertEqual(len(ia._sem_acento(texto)), len(texto))

    def test_o_texto_em_volta_do_nome_fica_intato_mesmo_com_ligadura(self):
        self.assertEqual(ia.anonimizar("Ana ﬁcou à toa hoje", nomes=["Ana"]),
                         "[nome omitido] ﬁcou à toa hoje")

    def test_nao_come_pedaco_de_palavra_maior(self):
        """"Ana" dentro de "ananás" não é a paciente — `\\b` existe para isso."""
        limpo = ia.anonimizar("Ana trouxe ananás e falou de bananas.", nomes=["Ana"])
        self.assertIn("ananás", limpo)
        self.assertIn("bananas", limpo)
        self.assertNotIn("Ana ", limpo)

    def test_conectivo_e_pedaco_curto_ficam_de_fora(self):
        """Trocar "de" e "da" destruiria o texto e não esconderia ninguém."""
        limpo = ia.anonimizar("A paciente falou da escola e de casa.", nomes=["Ana de Souza da Silva"])
        self.assertIn("da escola", limpo)
        self.assertIn("de casa", limpo)

    def test_esconde_varios_nomes_de_uma_vez(self):
        limpo = ia.anonimizar("Bruno contou que Helena ligou.", nomes=["Bruno Carvalho", "Helena Castro"])
        self.assertNotIn("Bruno", limpo)
        self.assertNotIn("Helena", limpo)

    def test_texto_vazio_e_nome_vazio_nao_quebram(self):
        self.assertEqual(ia.anonimizar("", nomes=["Ana"]), "")
        self.assertEqual(ia.anonimizar("nada a esconder", nomes=["", "  ", None]), "nada a esconder")


class ContextoDaIA(SimpleTestCase):
    def test_o_contexto_nao_carrega_nada_que_identifique_alguem(self):
        """Se um dia alguém acrescentar um campo com nome aqui, este teste cai."""
        campos = set(ia.Contexto.__dataclass_fields__)
        self.assertEqual(campos, {"abordagem", "modalidade", "frequencia", "numero_da_sessao"})

    def test_o_texto_do_contexto_omite_o_que_esta_vazio(self):
        self.assertEqual(ia.Contexto().como_texto(), "")
        texto = ia.Contexto(abordagem="Gestalt-terapia", numero_da_sessao=3).como_texto()
        self.assertIn("Gestalt-terapia", texto)
        self.assertIn("3ª sessão", texto)
        self.assertNotIn("Modalidade", texto)


class PromptDoSistema(SimpleTestCase):
    def test_proibe_identificacao_e_hipotese(self):
        """As duas regras que, se sumirem do prompt, produzem documento errado sem ninguém perceber."""
        prompt = ia.PROMPT_DO_SISTEMA
        for proibido in ("NÃO escreva bloco de identificação", "CPF", "CRP",
                         "hipóteses diagnósticas não compartilhadas", "transcrição literal"):
            self.assertIn(proibido, prompt)

    def test_sao_quatro_pontos(self):
        """O quinto do original virou instrução do que não dizer; se voltar a cinco, é engano (ADR-111)."""
        self.assertEqual(len(ia.PONTOS), 4)

    def test_proibe_inventar_e_da_a_frase_exata_para_o_que_falta(self):
        """Num teste real, o modelo completou um tópico que o relato não mencionava. A frase exata resolveu.

        Sem ela, o modelo escrevia o que seria "clinicamente coerente" — invenção num documento que é meio de
        prova. Se esta instrução sair do prompt, o comportamento volta e ninguém percebe até ser tarde. Desde a
        ADR-153, a parte não relatada volta vazia no JSON, e é o código que diz à psicóloga o que faltou.
        """
        prompt = ia.PROMPT_DO_SISTEMA
        self.assertIn("NÃO invente NADA", prompt)
        self.assertIn("ausência de menção não é negação", prompt)
        self.assertIn('vazia ""', prompt)

    def test_generaliza_sem_concluir_e_nunca_amacia_risco(self):
        """ADR-153. Generalizar demais vira interpretação ("conflitos nas relações amorosas" a partir de uma
        briga), que o Manual do CFP reserva à psicóloga; e generalizar nunca pode apagar ideação suicida."""
        prompt = ia.PROMPT_DO_SISTEMA
        self.assertIn("GENERALIZE SEM CONCLUIR", prompt)
        self.assertIn("transforma um episódio num padrão", prompt)
        self.assertIn("NUNCA AMACIAR RISCO", prompt)
        self.assertIn("Generalizar nunca apaga risco", prompt)

    def test_pede_sintese_e_nao_reconto(self):
        """Res. CFP 01/2009 ("de forma sucinta") e Manual do CFP (2025, p. 17). Na primeira versão da ADR-153 a
        instrução de tamanho saiu sem querer, e a Flávia achou o registro gerado detalhado demais."""
        prompt = ia.PROMPT_DO_SISTEMA
        self.assertIn("de forma sucinta", prompt)
        self.assertIn("SÍNTESE, NÃO RECONTO", prompt)
        self.assertIn("Sai a circunstância", prompt)
        self.assertIn("A única exceção é risco", prompt)

    def test_hipotese_sem_a_palavra_e_plano_particular_ficam_de_fora(self):
        """ADR-153, avaliação de 2026-12-02: "levar pra supervisão" entrou no registro como continuidade, e a
        frequência de um pensamento de morte virou "recorrente" quando o relato dizia "às vezes"."""
        prompt = ia.PROMPT_DO_SISTEMA
        self.assertIn("levar o caso à supervisão", prompt)
        self.assertIn("também são hipótese, mesmo sem a", prompt)
        self.assertIn("diagnóstico dado", prompt)   # o do outro profissional fica: é fato do atendimento
        self.assertIn('"às vezes" não vira', prompt)

    def test_linguagem_do_cfp(self):
        """Manual do CFP (2025), págs. 17-19 e 51; Res. CFP 06/2019, Art. 6º."""
        prompt = ia.PROMPT_DO_SISTEMA
        for regra in ("Impessoal, em terceira pessoa", "Diga de quem veio a informação", "DESCREVA o observado",
                      "Sem juízo de valor", "Nunca faça afirmação, conclusão ou julgamento sobre terceiro",
                      "concluir e diagnosticar são atos exclusivos"):
            with self.subTest(regra=regra):
                self.assertIn(regra, prompt)

    def test_pede_evolucao_em_texto_corrido_sem_titulos(self):
        """ADR-137: o modelo de prontuário do CFP (2025) pede a evolução como síntese datada em texto corrido,
        sem subtítulos. O prompt não pode voltar a impor os quatro títulos em negrito dentro de uma sessão."""
        prompt = ia.PROMPT_DO_SISTEMA
        self.assertIn("texto corrido", prompt.lower())
        self.assertIn("NÃO use títulos", prompt)
        # Os antigos rótulos de seção não voltam como estrutura obrigatória da resposta.
        self.assertNotIn("**Avaliação da demanda e enquadre", prompt)
        self.assertNotIn("**Procedimentos técnico-científicos e interven", prompt)

    def test_proibe_atribuir_tecnica_a_escola_teorica(self):
        """Outro achado real: o modelo escreveu "psicoeducação de acordo com os princípios da Gestalt-terapia".

        Psicoeducação é TCC. Ele pegou a abordagem passada como contexto e a grudou em técnicas que não são
        dela — uma falsidade clínica num documento que a psicóloga assina.
        """
        self.assertIn("NÃO afirme que uma técnica pertence", ia.PROMPT_DO_SISTEMA)
        self.assertIn("não atribua técnicas a ela",
                      ia.Contexto(abordagem="Gestalt-terapia").como_texto())


class SemChave(SimpleTestCase):
    @override_settings(OPENAI_API_KEY="")
    def test_sem_chave_o_recurso_se_declara_indisponivel(self):
        self.assertFalse(ia.disponivel())
        with self.assertRaises(ia.IAIndisponivel):
            ia.sintetizar("qualquer relato")

    @override_settings(OPENAI_API_KEY="sk-de-mentira")
    def test_com_chave_mas_sem_relato_tambem_recusa(self):
        self.assertTrue(ia.disponivel())
        with self.assertRaises(ia.IAIndisponivel):
            ia.sintetizar("   ")

    def test_o_recado_de_erro_e_em_portugues_e_diz_o_que_fazer(self):
        self.assertIn("sem crédito", ia._recado(Exception("Error code: 429 - insufficient_quota")))
        self.assertIn("recusada", ia._recado(Exception("invalid_api_key")))
        self.assertIn("à mão", ia._recado(Exception("qualquer outra coisa")))

    def test_o_recado_generico_traz_a_causa_e_a_grava_no_log(self):
        # Sem isso, a falha no ar só dizia "não consegui falar com a OpenAI", e a causa sumia (2026-12-11).
        class NotFoundError(Exception):
            status_code, code = 404, "model_not_found"

        with self.assertLogs("prontuarios.ia", level="WARNING") as log:
            recado = ia._recado(NotFoundError("The model `gpt-x` does not exist"))
        self.assertIn("OPENAI_MODELO", recado)
        self.assertIn("NotFoundError 404 model_not_found", recado)
        self.assertIn("does not exist", log.output[0])
        with self.assertLogs("prontuarios.ia", level="WARNING"):
            self.assertIn("[ConnectionError]", ia._recado(ConnectionError("Connection error.")))

    def test_chave_e_modelo_colados_com_sujeira_sao_limpos(self):
        # Cada uma destas sujeiras derrubava a chamada com o recado genérico (2026-12-11).
        for sujo in ('"sk-abc123"', " sk-abc123\n", "sk-abc\n123", "sk-abc123​", "﻿sk-abc123"):
            with self.subTest(sujo=repr(sujo)), override_settings(OPENAI_API_KEY=sujo):
                self.assertEqual(ia.chave(), "sk-abc123")
        with override_settings(OPENAI_MODELO="gpt-4o "):
            self.assertEqual(ia._modelo(), "gpt-4o")
        with override_settings(OPENAI_MODELO=""):
            self.assertEqual(ia._modelo(), ia._MODELO_PADRAO)

    def test_modelo_recusado_cai_para_o_padrao(self):
        class NotFoundError(Exception):
            pass

        pedidos = []

        def criar(**kw):
            pedidos.append(kw["model"])
            if kw["model"] != ia._MODELO_PADRAO:
                raise NotFoundError("The model `gpt-4.0` does not exist or you do not have access to it.")
            return "resposta"

        cliente = type("C", (), {})()
        cliente.chat = type("Chat", (), {})()
        cliente.chat.completions = type("Comp", (), {"create": staticmethod(criar)})()
        with patch.object(ia, "_cliente", return_value=cliente), self.assertLogs("prontuarios.ia", "WARNING"):
            self.assertEqual(ia._completar({"model": "gpt-4.0", "messages": []}), "resposta")
        self.assertEqual(pedidos, ["gpt-4.0", ia._MODELO_PADRAO])


@override_settings(OPENAI_API_KEY="sk-de-mentira")
class AudioSemFala(SimpleTestCase):
    """Microfone mudo: o Whisper inventa uma legenda, e ela não pode virar relato (visto em 2026-12-09)."""

    def _transcrever(self, texto_da_api):
        cliente = MagicMock()
        cliente.audio.transcriptions.create.return_value = MagicMock(text=texto_da_api)
        with patch("prontuarios.ia._cliente", return_value=cliente):
            return ia.transcrever(b"bytes de audio", nome="a.webm")

    def test_a_legenda_inventada_sobre_silencio_vira_vazio(self):
        self.assertEqual(self._transcrever("Legendas pela comunidade Amara.org"), "")
        self.assertEqual(self._transcrever(" Obrigado por assistir! "), "")

    def test_a_fala_de_verdade_fica_e_so_a_legenda_sai(self):
        texto = self._transcrever("Paciente chegou ansiosa. Legendas pela comunidade Amara.org")
        self.assertEqual(texto, "Paciente chegou ansiosa.")

    def test_palavra_parecida_nao_e_confundida_com_a_legenda(self):
        texto = "Ela agradeceu e disse que vai assistir à aula. Fiz acolhimento."
        self.assertEqual(ia.sem_alucinacao(texto), texto)

    def test_gerar_com_so_a_legenda_na_caixa_recusa_sem_chamar_a_ia_e_explica_o_microfone(self):
        cliente = MagicMock()
        with patch("prontuarios.ia._cliente", return_value=cliente):
            with self.assertRaises(ia.IAIndisponivel) as erro:
                ia.sintetizar("Legendas pela comunidade Amara.org")
        self.assertIn("microfone", str(erro.exception))
        cliente.chat.completions.create.assert_not_called()

    def test_a_legenda_somada_ao_relato_digitado_nao_vai_para_a_ia(self):
        cliente = MagicMock()
        cliente.chat.completions.create.return_value.choices[0].message.content = "corpo do registro"
        with patch("prontuarios.ia._cliente", return_value=cliente):
            ia.sintetizar("Fiz acolhimento.\n\nLegendas pela comunidade Amara.org")
        enviado = cliente.chat.completions.create.call_args.kwargs["messages"][1]["content"]
        self.assertIn("Fiz acolhimento.", enviado)
        self.assertNotIn("Amara", enviado)


@override_settings(OPENAI_API_KEY="sk-de-mentira")
class FallbackDeTemperature(SimpleTestCase):
    """Modelos mais novos (ex.: gpt-6-luna) só aceitam temperature=1 — o sistema refaz sem ela, não derruba a tela."""

    def _resposta(self, texto):
        resposta = MagicMock()
        resposta.choices[0].message.content = texto
        return resposta

    def test_modelo_que_recusa_temperature_refaz_sem_ela(self):
        erro = Exception("Error code: 400 - Unsupported value: 'temperature' does not support 0.2")
        cliente = MagicMock()
        cliente.chat.completions.create.side_effect = [erro, self._resposta("corpo do registro")]
        with patch("prontuarios.ia._cliente", return_value=cliente):
            resultado = ia.sintetizar("relato fictício de sessão")
        self.assertEqual(resultado.texto, "corpo do registro")   # fora do JSON, volta inteiro (ADR-153)
        self.assertEqual(cliente.chat.completions.create.call_count, 2)
        # o retry não manda temperature
        self.assertNotIn("temperature", cliente.chat.completions.create.call_args_list[1].kwargs)

    def test_erro_que_nao_e_de_temperature_nao_refaz(self):
        cliente = MagicMock()
        cliente.chat.completions.create.side_effect = Exception("insufficient_quota")
        with patch("prontuarios.ia._cliente", return_value=cliente):
            with self.assertRaises(ia.IAIndisponivel):
                ia.sintetizar("relato fictício de sessão")
        self.assertEqual(cliente.chat.completions.create.call_count, 1)
