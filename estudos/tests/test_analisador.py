"""A especificação de `mapa-do-caso.md`, em forma de prova: como o texto da nota é lido (ADR-148)."""

from datetime import date, time

from django.test import SimpleTestCase

from estudos import analisador
from estudos.texto import Destino, em_html


class Ligacoes(SimpleTestCase):
    def test_ligacao_simples_com_texto_exibido_e_secao(self):
        refs = analisador.ligacoes("Ver [[Relação com a mãe]], [[Luto|o luto]] e [[Hipóteses#Infância]].")
        self.assertEqual([(r.alvo, r.exibido, r.secao) for r in refs],
                         [("Relação com a mãe", "", ""), ("Luto", "o luto", ""), ("Hipóteses", "", "Infância")])
        self.assertEqual(refs[1].rotulo, "o luto")

    def test_espacos_extras_no_alvo_se_juntam(self):
        self.assertEqual(analisador.ligacoes("[[  Relação   com a mãe ]]")[0].alvo, "Relação com a mãe")

    def test_ligacao_vazia_ou_quebrada_nao_conta(self):
        self.assertEqual(analisador.ligacoes("[[]] [[|só texto]] [[sem fechar"), [])

    def test_codigo_e_ignorado(self):
        texto = "Fora [[A]]\n```\n[[B]] #c\n```\nE `[[C]]` em linha, depois [[D]]"
        self.assertEqual([r.alvo for r in analisador.ligacoes(texto)], ["A", "D"])
        self.assertEqual(analisador.etiquetas(texto), {})

    def test_cerca_de_codigo_sem_fechar_vai_ate_o_fim(self):
        self.assertEqual(analisador.ligacoes("[[A]]\n```\n[[B]]"), [analisador.ligacoes("[[A]]")[0]])


class Etiquetas(SimpleTestCase):
    def test_etiquetas_sem_diferenciar_maiusculas_guardando_a_primeira_grafia(self):
        self.assertEqual(analisador.etiquetas("#Luto e #luto, #família/mãe; (#trabalho)"),
                         {"luto": "Luto", "família/mãe": "família/mãe", "trabalho": "trabalho"})

    def test_titulo_numero_endereco_e_ligacao_nao_sao_etiqueta(self):
        texto = "# Título\n#1984 é número, #y1984 não. site.com/#parte e [[Nota#Seção]]"
        self.assertEqual(analisador.etiquetas(texto), {"y1984": "y1984"})


class Sessoes(SimpleTestCase):
    def test_le_data_e_hora(self):
        self.assertEqual(analisador.ler_sessao("Sessão 12/11/2026"), (date(2026, 11, 12), None))
        self.assertEqual(analisador.ler_sessao("sessao 2/3/2026 15:30"), (date(2026, 3, 2), time(15, 30)))
        self.assertEqual(analisador.ler_sessao("Sessão 12/11/2026 15h"), (date(2026, 11, 12), time(15, 0)))

    def test_o_que_nao_e_sessao(self):
        for alvo in ("Sessão de abertura", "Sessão 31/02/2026", "12/11/2026", "Sessão 12/11/2026 tarde"):
            self.assertIsNone(analisador.ler_sessao(alvo), alvo)


class Titulos(SimpleTestCase):
    def test_caracteres_da_ligacao_sao_recusados(self):
        self.assertIn("#", analisador.motivo_de_titulo_invalido("Mãe #1"))
        self.assertIn("|", analisador.motivo_de_titulo_invalido("A|B"))
        self.assertIsNotNone(analisador.motivo_de_titulo_invalido(""))

    def test_titulo_com_cara_de_sessao_e_recusado(self):
        self.assertIsNotNone(analisador.motivo_de_titulo_invalido("Sessão 12/11/2026"))
        self.assertIsNone(analisador.motivo_de_titulo_invalido("Sessão de abertura"))


class MencoesERenomear(SimpleTestCase):
    def test_mencao_e_palavra_inteira_sem_maiusculas_e_fora_de_ligacao(self):
        self.assertTrue(analisador.tem_mencao("Falou do irmão mais velho.", "Irmão mais velho"))
        self.assertFalse(analisador.tem_mencao("O irmão mais velhos", "irmão mais velho"))
        self.assertFalse(analisador.tem_mencao("Já ligado: [[Irmão mais velho]]", "irmão mais velho"))

    def test_titulo_curto_nao_gera_mencao(self):
        self.assertFalse(analisador.tem_mencao("O pai chegou", "Pai"))

    def test_ligar_mantem_a_grafia_escrita(self):
        self.assertEqual(analisador.ligar_primeira_mencao("Falou do irmão mais velho e do irmão mais velho.",
                                                         "Irmão mais velho"),
                         "Falou do [[Irmão mais velho|irmão mais velho]] e do irmão mais velho.")
        self.assertEqual(analisador.ligar_primeira_mencao("A Rotina da casa", "Rotina da casa"),
                         "A [[Rotina da casa]]")

    def test_renomear_mantem_secao_e_texto_exibido(self):
        texto = "[[Mãe]], [[mãe|a mãe]], [[Mãe#Infância]] e [[Pai]]"
        self.assertEqual(analisador.renomear(texto, "Mãe", "Relação com a mãe"),
                         "[[Relação com a mãe]], [[Relação com a mãe|a mãe]], [[Relação com a mãe#Infância]] e [[Pai]]")

    def test_trecho_em_volta_fica_no_paragrafo(self):
        texto = "Primeiro parágrafo.\n\nSegundo com [[Alvo]] dentro.\n\nTerceiro."
        self.assertEqual(analisador.trecho_da_ligacao(texto, "alvo"), "…Segundo com [[Alvo]] dentro.…")


class Html(SimpleTestCase):
    def desenhar(self, texto):
        return str(em_html(texto, lambda ref: Destino(f"/n/{ref.alvo}"), lambda chave: f"/e/{chave}"))

    def test_html_escrito_na_nota_nunca_vira_html(self):
        html = self.desenhar('<script>alert(1)</script> **<b>x</b>** [[<img src=x onerror=alert(1)>]]')
        self.assertNotIn("<script", html)
        self.assertNotIn("<img", html)
        self.assertNotIn("<b>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_formatacao_basica(self):
        html = self.desenhar("# Título\n\n- um\n- dois\n\n> citação\n\n**forte** e *leve* com `código` #tema")
        for trecho in ("<h3>Título</h3>", "<ul><li>um</li><li>dois</li></ul>", "<blockquote>citação</blockquote>",
                       "<strong>forte</strong>", "<em>leve</em>", "<code>código</code>",
                       '<a href="/e/tema" class="etiqueta-nota">#tema</a>'):
            self.assertIn(trecho, html)

    def test_ligacao_vira_link_com_o_rotulo(self):
        self.assertIn('<a href="/n/Mãe" class="ligacao">a mãe</a>', self.desenhar("Ver [[Mãe|a mãe]]"))

    def test_ligacao_dentro_de_codigo_fica_como_texto(self):
        html = self.desenhar("`[[Mãe]]`")
        self.assertIn("<code>[[Mãe]]</code>", html)
        self.assertNotIn("ligacao", html)
