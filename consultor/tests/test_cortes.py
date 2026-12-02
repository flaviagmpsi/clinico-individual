"""O corte por dispositivo (ADR-149, item 3): a citação precisa apontar para o texto que a sustenta."""

from django.test import SimpleTestCase

from consultor import cortes
from consultor.cortes import cortar_norma, cortar_por_secao, ler_arquivo_de_norma

NORMA = """RESOLUÇÃO CFP Nº 99/2099
Dispõe sobre um assunto de teste.
O CONSELHO FEDERAL DE PSICOLOGIA, no uso de suas atribuições,
RESOLVE:
CAPÍTULO I
DAS DISPOSIÇÕES GERAIS
Art. 1º Esta resolução trata do teste.
Art. 2º O prontuário é obrigatório.
Parágrafo único. Vale também para o atendimento on-line.
CAPÍTULO II
DO SIGILO
Art. 9º É vedado revelar o que se ouve na sessão.
§ 1º Salvo nos casos previstos.
§ 2º Sempre com o mínimo necessário.
Art. 10. Esta resolução entra em vigor na data da publicação.
"""


class Norma(SimpleTestCase):
    def setUp(self):
        self.cortes = cortar_norma(NORMA)
        self.por_rotulo = {c.rotulo: c for c in self.cortes}

    def test_o_que_vem_antes_do_primeiro_artigo_e_preambulo(self):
        self.assertEqual(self.cortes[0].rotulo, "Preâmbulo")
        self.assertIn("RESOLVE", self.cortes[0].texto)
        self.assertIn("Dispõe sobre", self.cortes[0].texto)

    def test_artigo_curto_e_um_trecho_so_com_seus_paragrafos(self):
        self.assertIn("Art. 2º", self.por_rotulo)
        self.assertIn("Parágrafo único", self.por_rotulo["Art. 2º"].texto)
        self.assertIn("§ 2º", self.por_rotulo["Art. 9º"].texto)

    def test_ordinal_ate_o_nono_cardinal_depois(self):
        """LC 95/1998, art. 10, I: "Art. 9º", mas "Art. 10"."""
        self.assertIn("Art. 9º", self.por_rotulo)
        self.assertIn("Art. 10", self.por_rotulo)

    def test_o_caminho_traz_o_capitulo_e_o_nome_dele(self):
        self.assertEqual(self.por_rotulo["Art. 9º"].caminho, "Capítulo II — Do sigilo")
        self.assertEqual(self.por_rotulo["Art. 1º"].caminho, "Capítulo I — Das disposições gerais")

    def test_o_titulo_do_capitulo_nao_vira_texto_do_artigo_de_cima(self):
        self.assertNotIn("CAPÍTULO II", self.por_rotulo["Art. 2º"].texto)

    def test_artigo_longo_se_divide_em_caput_e_paragrafos(self):
        longo = "Art. 5º " + "caput " * 200 + "\n§ 1º " + "primeiro " * 200 + "\nParágrafo único " + "x " * 10
        rotulos = [c.rotulo for c in cortar_norma(longo)]
        self.assertEqual(rotulos, ["Art. 5º", "Art. 5º, § 1º", "Art. 5º, Parágrafo único"])

    def test_nada_do_texto_se_perde_no_corte(self):
        juntado = "\n".join(c.texto for c in self.cortes)
        for linha in NORMA.splitlines():
            if linha.strip() and not linha.startswith(("CAPÍTULO", "DAS ", "DO ")):
                self.assertIn(linha.strip(), juntado)

    def test_titulo_solto_antes_do_primeiro_artigo_vai_para_o_caminho(self):
        """O Código de Ética abre os artigos com "DAS RESPONSABILIDADES DO PSICÓLOGO", sem "Capítulo"."""
        texto = "PRINCÍPIOS FUNDAMENTAIS\nI. O psicólogo baseará o seu trabalho no respeito.\n" \
                "DAS RESPONSABILIDADES DO PSICÓLOGO\nArt. 1º São deveres fundamentais."
        resultado = cortar_norma(texto)
        self.assertEqual([c.rotulo for c in resultado], ["Princípios fundamentais", "Art. 1º"])
        self.assertEqual(resultado[1].caminho, "Das responsabilidades do psicólogo")

    def test_numeracao_que_recomeca_separa_a_resolucao_do_codigo(self):
        """O Código de Ética abre com os três artigos da Res. 010/2005 e depois tem o seu próprio Art. 1º."""
        texto = ("Art. 1º - Aprovar o Código.\nArt. 2º - Entra em vigor.\nCÓDIGO DE ÉTICA\nAPRESENTAÇÃO\n"
                 "Texto da apresentação.\nPRINCÍPIOS FUNDAMENTAIS\nI. O respeito.\nDAS RESPONSABILIDADES\n"
                 "Art. 1º – São deveres.\nArt. 2º – É vedado.\nFULANA DE TAL\nPresidente")
        rotulos = [c.rotulo for c in cortar_norma(texto)]
        self.assertEqual(rotulos, ["Resolução de aprovação, Art. 1º", "Resolução de aprovação, Art. 2º",
                                   "Apresentação", "Princípios fundamentais", "Art. 1º", "Art. 2º"])

    def test_travessao_depois_do_numero_nao_vira_artigo_acrescido(self):
        self.assertEqual(cortar_norma("Art. 1º - Aprovar o Código.")[0].rotulo, "Art. 1º")
        self.assertEqual(cortar_norma("Art. 5º-A Incluído depois.")[0].rotulo, "Art. 5º-A")

    def test_anexo_vem_depois_dos_artigos_e_nao_vira_parte_do_ultimo(self):
        texto = "Art. 1º Algo.\nANEXO I\nMODELO DE DECLARAÇÃO\nTexto do modelo."
        rotulos = [c.rotulo for c in cortar_norma(texto)]
        self.assertEqual(rotulos[0], "Art. 1º")
        self.assertNotIn("Texto do modelo", cortar_norma(texto)[0].texto)

    def test_bloco_grande_sem_artigo_se_corta_por_tamanho_sem_partir_paragrafo(self):
        paragrafos = [("palavra " * 100).strip() for _ in range(5)]
        resultado = cortes._por_tamanho("Anexo", paragrafos, "")
        self.assertGreater(len(resultado), 1)
        self.assertTrue(all("(parte" in c.rotulo for c in resultado))
        self.assertTrue(all(len(c.texto) <= cortes.TAMANHO_MAXIMO for c in resultado))


class Material(SimpleTestCase):
    def test_corta_pelos_titulos_e_guarda_o_caminho(self):
        texto = "# Contrato\nIntrodução.\n## Faltas\nFalta avisada não se cobra.\n## Reajuste\nUma vez por ano."
        resultado = cortar_por_secao(texto)
        self.assertEqual([c.rotulo for c in resultado], ["Contrato", "Faltas", "Reajuste"])
        self.assertEqual(resultado[1].caminho, "Contrato")


class Arquivo(SimpleTestCase):
    def test_le_cabecalho_e_texto(self):
        norma = ler_arquivo_de_norma("titulo: Uma norma\ncitacao: Res. CFP 1/2000\n---\nArt. 1º Texto.")
        self.assertEqual(norma.metadados["citacao"], "Res. CFP 1/2000")
        self.assertEqual(norma.texto, "Art. 1º Texto.")

    def test_sem_separador_recusa(self):
        with self.assertRaises(ValueError):
            ler_arquivo_de_norma("Art. 1º Texto sem cabeçalho.")
