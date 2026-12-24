"""A navegação (ADR-088): a barra com os nomes das abas, o caminho no topo e as sub-abas que acompanham o paciente."""

from pathlib import Path

from django.contrib.staticfiles import finders
from django.test import TransactionTestCase
from django.urls import reverse

from contas.models import Psicologo
from core import contexto
from core.templatetags.navegacao import raiz_da_secao
from pacientes.models import Paciente
from pacientes.servicos import cadastrar_paciente


def tema() -> str:
    """O CSS do tema, que mora em `static/css/polaris.css` desde a Etapa 1 da rodada de UX de 2026-12-14."""
    return Path(finders.find("css/polaris.css")).read_text(encoding="utf-8")

class Rota:
    """Uma rota resolvida de mentira, para exercitar `raiz_da_secao` sem passar por uma view."""

    def __init__(self, app_name, url_name):
        self.app_name, self.url_name = app_name, url_name


class Pedido:
    def __init__(self, rota):
        self.resolver_match = rota


SENHA = "senha-de-teste-123"


class Navegacao(TransactionTestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email="ana.nav@exemplo.com", password=SENHA, nome_completo="Ana Nav", cpf="11111111111",
            telefone="31988887777", crp_regiao="04", crp_numero="121212")
        with contexto.como(self.ana.pk):
            self.marcos = Paciente(nome="Marcos Nav")
            cadastrar_paciente(self.marcos)
        self.assertTrue(self.client.login(username=self.ana.email, password=SENHA))

    def test_a_barra_tem_o_nome_de_cada_aba_e_marca_a_secao(self):
        resposta = self.client.get(reverse("financeiro:mes"))
        # ADR-098: "Horários" saiu da barra e virou sub-aba da Agenda; ADR-100 trouxe "Configurações".
        # ADR-105: a barra é só das seções de trabalho — conta e saída moram no topo.
        # ADR-140: o nome de cada seção é um `.dock-nome` (balão ao passar o mouse; sempre visível no celular).
        for nome in ["Painel", "Pacientes", "Agenda", "Prontuários", "Financeiro"]:
            with self.subTest(nome=nome):
                self.assertContains(resposta, f'<span class="dock-nome">{nome}</span>')
        for fora in ["Configurações", "Seu perfil", "Sair"]:
            with self.subTest(fora_da_barra=fora):
                self.assertNotContains(resposta, f'<span class="dock-nome">{fora}</span>')
        # ADR-102: Documentos não é seção da barra — todo documento é sobre um paciente, e mora na ficha dele.
        self.assertNotContains(resposta, '<span class="dock-nome">Documentos</span>')
        # ADR-103: Estatísticas também não — cada número foi para a tela de que ele fala.
        self.assertNotContains(resposta, '<span class="dock-nome">Estatísticas</span>')
        # e a seção em que se está fica marcada (ADR-140: item ativo é `.dock-item ativo`)
        self.assertContains(resposta, f'href="{reverse("financeiro:mes")}" class="dock-item ativo"')

    def test_a_conta_mora_no_topo(self):
        """ADR-105: o nome leva ao perfil e diz isso; a engrenagem leva a Configurações, de onde se sai."""
        resposta = self.client.get(reverse("painel"))
        self.assertContains(resposta, f'href="{reverse("contas:perfil")}"')
        self.assertContains(resposta, "Seu perfil")            # a dica que aparece ao passar o mouse
        self.assertContains(resposta, f'href="{reverse("contas:configuracoes")}"')
        # e sair é um botão dentro de Configurações, não uma entrada da barra
        self.assertContains(self.client.get(reverse("contas:configuracoes")), "Sair da conta")

    def test_o_caminho_fica_so_nas_telas_de_dentro_e_leva_aos_niveis_anteriores(self):
        """Etapa 4 da rodada de 2026-12-14: o caminho acima do título, só onde a tela fica dentro de outra."""
        ficha = reverse("pacientes:detalhe", args=[self.marcos.pk])
        resposta = self.client.get(ficha)
        self.assertContains(resposta, f'<a href="{reverse("pacientes:lista")}">Pacientes</a><span class="separa">›</span>Marcos Nav')
        anamnese = self.client.get(reverse("prontuarios:anamnese", args=[self.marcos.pk]))
        self.assertContains(anamnese, f'<a href="{ficha}">Marcos Nav</a><span class="separa">›</span>Anamnese')
        # As abas do Financeiro e da Agenda não têm caminho: o cabeçalho abre direto no título.
        self.assertContains(self.client.get(reverse("financeiro:fluxo")), '<nav class="caminho" aria-label="Caminho"></nav>')

    def test_raiz_de_cada_secao(self):
        self.assertEqual(raiz_da_secao(Pedido(Rota("pacientes", "detalhe"))), reverse("pacientes:lista"))
        self.assertEqual(raiz_da_secao(Pedido(Rota("", "painel"))), reverse("painel"))
        self.assertEqual(raiz_da_secao(Pedido(Rota("desconhecido", "x"))), "")
        self.assertEqual(raiz_da_secao(Pedido(None)), "")

    def test_as_sub_abas_do_paciente_acompanham_o_paciente(self):
        # ADR-102: quatro sub-abas. O prontuário geral não é uma delas — mora dentro de Documentos —, mas traz as
        # mesmas quatro, para de lá se ir a qualquer outra.
        abas = [reverse("pacientes:detalhe", args=[self.marcos.pk]),
                reverse("prontuarios:anamnese", args=[self.marcos.pk]),
                reverse("prontuarios:lista") + f"?paciente={self.marcos.pk}",
                reverse("documentos:aba") + f"?paciente={self.marcos.pk}"]
        for rota in abas + [reverse("documentos:prontuario", args=[self.marcos.pk])]:
            with self.subTest(rota=rota):
                resposta = self.client.get(rota)
                self.assertEqual(resposta.status_code, 200)
                for outra in abas:
                    self.assertContains(resposta, f'href="{outra}"')
                self.assertNotContains(resposta, "Registros de sessão")
                self.assertNotContains(resposta, ">Prontuário geral</a>")  # o título da seção pode; a sub-aba não
        # Sem paciente, a lista de registros e a aba de documentos não mostram as sub-abas de ninguém.
        self.assertNotContains(self.client.get(reverse("prontuarios:lista")), 'aria-label="Partes da ficha"')
        self.assertNotContains(self.client.get(reverse("documentos:aba")), 'aria-label="Partes da ficha"')

    def test_as_quatro_abas_da_ficha_tem_o_mesmo_alto_e_o_dock_em_pacientes(self):
        """Rodada de UX de 2026-12-13: trocar de aba não muda o alto, e o dock não pula para Prontuários."""
        editar, lista = reverse("pacientes:editar", args=[self.marcos.pk]), reverse("pacientes:lista")
        abas = [reverse("pacientes:detalhe", args=[self.marcos.pk]),
                reverse("prontuarios:anamnese", args=[self.marcos.pk]),
                reverse("prontuarios:lista") + f"?paciente={self.marcos.pk}",
                reverse("documentos:aba") + f"?paciente={self.marcos.pk}",
                reverse("documentos:prontuario", args=[self.marcos.pk])]
        for rota in abas:
            with self.subTest(rota=rota):
                resposta = self.client.get(rota)
                # Etapa 4 da rodada de 2026-12-14: o nome sobe para o cabeçalho da página, e o "Voltar" sai.
                self.assertContains(resposta, '<h1 class="titulo-pagina">Marcos Nav')
                self.assertContains(resposta, f'href="{editar}"')
                self.assertNotContains(resposta, "Voltar à ficha")
                self.assertNotContains(resposta, f'href="{lista}" class="btn btn-sm btn-outline-secondary">Voltar</a>')
                self.assertContains(resposta, f'href="{lista}" class="dock-item ativo"')
                self.assertNotContains(resposta, f'href="{reverse("prontuarios:lista")}" class="dock-item ativo"')
                self.assertContains(resposta, f'<a href="{lista}">Pacientes</a>')
        # Sem paciente, a lista de registros é a tela da seção Prontuários, e é ela que acende.
        resposta = self.client.get(reverse("prontuarios:lista"))
        self.assertContains(resposta, f'href="{reverse("prontuarios:lista")}" class="dock-item ativo"')

    def test_o_dock_tem_nome_para_leitor_de_tela_e_icone_cheio_so_no_ativo(self):
        resposta = self.client.get(reverse("financeiro:mes"))
        for nome in ["Painel", "Pacientes", "Agenda", "Prontuários", "Financeiro"]:
            with self.subTest(nome=nome):
                self.assertContains(resposta, f'aria-label="{nome}"')
        self.assertContains(resposta, "icon_names=calendar_month,clinical_notes,group,payments,school")
        self.assertIn('.dock-item.ativo .simbolo { font-variation-settings: "FILL" 1', tema())

    def test_agenda_e_horarios_sao_uma_secao_so(self):
        """ADR-098: a barra tem uma entrada, e as duas telas trazem as mesmas sub-abas."""
        agenda, horarios = reverse("atendimentos:agenda"), reverse("agenda:horarios")
        for rota in (agenda, horarios):
            with self.subTest(rota=rota):
                resposta = self.client.get(rota)
                self.assertEqual(resposta.status_code, 200)
                self.assertContains(resposta, f'href="{agenda}"')
                self.assertContains(resposta, f'href="{horarios}"')
                self.assertContains(resposta, "Seus horários")
        # a barra lateral não tem mais a entrada separada, e os horários ficam dentro da agenda
        self.assertTrue(horarios.startswith(agenda))
        self.assertEqual(self.client.get(agenda).content.decode().count('<span class="nome">Horários</span>'), 0)
        # quem está nos horários tem a agenda como raiz da seção
        self.assertEqual(raiz_da_secao(Pedido(Rota("agenda", "horarios"))), agenda)

    def test_a_rota_antiga_dos_horarios_continua_levando_la(self):
        self.assertRedirects(self.client.get("/horarios/"), reverse("agenda:horarios"))

    def test_interacao_e_global_e_a_pagina_nao_depende_dela(self):
        """ADR-091: os três refinamentos moram no tema e no base — toda tela os herda, e nenhum esconde conteúdo."""
        resposta = self.client.get(reverse("pacientes:lista"))
        # O tema saiu do HTML para um arquivo com cache (Etapa 1 da rodada de 2026-12-14): a página o carrega, e
        # os refinamentos são procurados nele e no base.
        self.assertContains(resposta, "/static/css/polaris.")
        html = resposta.content.decode() + tema()
        for trecho in ["@keyframes entrar", "prefers-reduced-motion: reduce", "--tinta-fundo-leve", "linha-clicavel",
                       ".card:has(.stretched-link)"]:
            with self.subTest(trecho=trecho):
                self.assertIn(trecho, html)
        # A entrada é animação CSS com `backwards`: o estado normal do conteúdo é visível, com ou sem JavaScript.
        self.assertIn("animation: entrar var(--t-entrada) backwards", html)
        # A linha do paciente continua tendo um link de verdade: o clique na linha é conforto, não requisito.
        self.assertContains(resposta, f'<a href="{reverse("pacientes:detalhe", args=[self.marcos.pk])}"')

    def test_os_cards_de_documentos_sao_de_navegacao(self):
        resposta = self.client.get(reverse("documentos:aba"))
        self.assertGreaterEqual(resposta.content.decode().count("stretched-link\">Abrir"), 9)

