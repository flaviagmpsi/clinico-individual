"""O cabeçalho da página e o menu da conta (Etapa 4 da rodada de UX de 2026-12-14).

- `NomeNaPilula` — o nome curto e as iniciais da pílula.
- `TemaPeloMenu` — o tema troca pelo menu e grava o mesmo campo de Configurações > Aparência.
- `Cabecalho` — título, Consultor e conta na primeira linha; o CRP no menu; sem a faixa fixa antiga.
Nomes fictícios.
"""

from django.test import SimpleTestCase, TransactionTestCase
from django.urls import reverse

from contas.models import Psicologo
from core.templatetags.formatos import iniciais, nome_curto

SENHA = "senha-de-teste-123"


class NomeNaPilula(SimpleTestCase):
    def test_nome_curto_abrevia_o_meio(self):
        self.assertEqual(nome_curto("Flávia Gonçalves Moreira"), "Flávia G. Moreira")
        self.assertEqual(nome_curto("Ana Maria da Silva Souza"), "Ana M. S. Souza")
        self.assertEqual(nome_curto("Marina Alves"), "Marina Alves")

    def test_iniciais_sao_as_duas_primeiras_palavras(self):
        self.assertEqual(iniciais("Flávia Gonçalves Moreira"), "FG")
        self.assertEqual(iniciais("Maria das Dores"), "MD")
        self.assertEqual(iniciais("Bia"), "B")


class Base(TransactionTestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email="ana.menu@exemplo.com", password=SENHA, nome_completo="Ana Lúcia Teixeira", cpf="71717171717",
            telefone="31988887777", crp_regiao="04", crp_numero="717171")
        self.assertTrue(self.client.login(username=self.ana.email, password=SENHA))


class TemaPeloMenu(Base):
    def test_com_javascript_grava_e_responde_sem_conteudo(self):
        resposta = self.client.post(reverse("contas:tema"), {"tema": "noturno"}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(resposta.status_code, 204)
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.tema, "noturno")
        # É o mesmo campo de Aparência: a próxima página já sai no Noturno, do servidor.
        self.assertContains(self.client.get(reverse("painel")), 'data-bs-theme="dark"')

    def test_sem_javascript_volta_para_a_mesma_tela_e_nunca_para_fora(self):
        pacientes = reverse("pacientes:lista")
        self.assertRedirects(self.client.post(reverse("contas:tema"), {"tema": "claro", "volta": pacientes}),
                             pacientes, fetch_redirect_response=False)
        self.assertRedirects(self.client.post(reverse("contas:tema"), {"tema": "claro", "volta": "https://exemplo.com/"}),
                             reverse("painel"), fetch_redirect_response=False)

    def test_valor_desconhecido_nao_muda_nada(self):
        self.client.post(reverse("contas:tema"), {"tema": "roxo"}, HTTP_X_REQUESTED_WITH="fetch")
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.tema, "sistema")


class Cabecalho(Base):
    def test_titulo_consultor_e_conta_na_primeira_linha_e_o_crp_no_menu(self):
        resposta = self.client.get(reverse("pacientes:lista"))
        self.assertContains(resposta, '<header class="topo-pagina" data-cabecalho>')
        self.assertContains(resposta, '<h1 class="titulo-pagina">Pacientes')
        self.assertContains(resposta, 'class="pilula-consultor')
        self.assertContains(resposta, "Ana L. Teixeira")
        self.assertContains(resposta, '<span class="crp">CRP 04/717171</span>')
        self.assertNotContains(resposta, 'class="topo ')
        self.assertNotContains(resposta, "bi-sliders")
        # A barra compacta existe, escondida até rolar.
        self.assertContains(resposta, 'data-barra-compacta aria-hidden="true"')

    def test_o_painel_abre_com_a_marca_e_a_saudacao(self):
        resposta = self.client.get(reverse("painel"))
        self.assertContains(resposta, 'data-titulo-compacto="Painel"')
        self.assertContains(resposta, '<h1 class="saudacao">Olá, Ana</h1>')
