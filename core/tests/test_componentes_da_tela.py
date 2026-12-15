"""Os componentes da Etapa 5 da rodada de UX de 2026-12-14 (navegação e componentes).

- `PerguntaCurta` — pergunta de 2 ou 3 opções vira controle segmentado: radios de verdade, sem opção vazia, com o
  grupo nomeado pelo rótulo do campo.
- `MenuSuspenso` — o vazio de todo menu suspenso diz "Selecione".
- `NomeLevaAFicha` — o nome do paciente nas listas leva à ficha; o casal, à página do casal.
"""

from django import forms
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TransactionTestCase
from django.urls import reverse

from contas.models import Psicologo
from core import contexto
from core.formularios import SELECIONE, Segmentado, SelecioneNoVazio
from pacientes.models import Paciente
from pacientes.servicos import cadastrar_paciente
from pacientes.templatetags.links_de_paciente import ficha_do_caso

SENHA = "senha-de-teste-123"


class PerguntaDeTeste(SelecioneNoVazio, forms.Form):
    modalidade = forms.ChoiceField(label="Modalidade", required=False, widget=Segmentado(),
                                   choices=[("", "---------"), ("PRESENCIAL", "Presencial"), ("ONLINE", "Online")])
    estado_civil = forms.ChoiceField(label="Estado civil", required=False,
                                     choices=[("", "---------"), ("SOLTEIRO", "Solteiro(a)")])


class PerguntaCurta(SimpleTestCase):
    def test_vira_radios_no_segmentado_sem_a_opcao_vazia(self):
        html = str(PerguntaDeTeste()["modalidade"])
        self.assertIn('class="segmentado no-formulario" role="radiogroup"', html)
        self.assertEqual(html.count('type="radio"'), 2)
        self.assertNotIn("---------", html)
        self.assertNotIn("checked", html)  # nada pré-marcado quando não há valor

    def test_o_rotulo_do_campo_da_nome_ao_grupo(self):
        html = render_to_string("components/_campo.html", {"campo": PerguntaDeTeste()["modalidade"]})
        self.assertIn('id="rotulo-id_modalidade"', html)
        self.assertIn('aria-labelledby="rotulo-id_modalidade"', html)

    def test_o_valor_escolhido_volta_marcado(self):
        html = str(PerguntaDeTeste(data={"modalidade": "ONLINE"})["modalidade"])
        self.assertRegex(html, r'value="ONLINE"[^>]* checked')
        self.assertNotRegex(html, r'value="PRESENCIAL"[^>]* checked')


class MenuSuspenso(SimpleTestCase):
    def test_o_vazio_diz_selecione(self):
        html = str(PerguntaDeTeste()["estado_civil"])
        self.assertIn(f'<option value="" selected>{SELECIONE}</option>', html)
        self.assertNotIn("---------", html)


class NomeLevaAFicha(TransactionTestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email="ana.links@exemplo.com", password=SENHA, nome_completo="Ana Links", cpf="11111111111",
            telefone="31988887777", crp_regiao="04", crp_numero="131313")
        with contexto.como(self.ana.pk):
            self.marcos = Paciente(nome="Marcos Links")
            cadastrar_paciente(self.marcos)
            self.caso = self.marcos.casos.get()
        self.assertTrue(self.client.login(username=self.ana.email, password=SENHA))

    def test_o_caso_individual_leva_a_ficha_do_paciente(self):
        with contexto.como(self.ana.pk):
            self.assertEqual(ficha_do_caso(self.caso), reverse("pacientes:detalhe", args=[self.marcos.pk]))

    def test_a_linha_clicavel_nao_vai_para_a_ficha(self):
        """A linha da tabela continua levando à ação dela; só o nome leva à ficha."""
        resposta = self.client.get(reverse("financeiro:mes"))
        self.assertContains(resposta, ":not(.link-paciente)")


class ConfirmacaoDoPolaris(SimpleTestCase):
    """Etapa 6: nenhuma tela usa o `confirm()` do navegador; a confirmação é a janela do Polaris (`data-confirmar`)."""

    def test_nenhum_template_usa_confirm_do_navegador(self):
        from pathlib import Path
        raiz = Path(__file__).resolve().parents[2] / "templates"
        com_confirm = [str(a.relative_to(raiz)) for a in raiz.rglob("*.html")
                       if "confirm('" in a.read_text(encoding="utf-8") and "vitrine" not in a.parts]
        self.assertEqual(com_confirm, [])

    def test_as_acoes_que_apagam_pedem_confirmacao(self):
        from pathlib import Path
        raiz = Path(__file__).resolve().parents[2] / "templates"
        for arquivo, rota in [("atendimentos/editar.html", "atendimentos:excluir"),
                              ("agenda/horarios.html", "agenda:excluir"),
                              ("agenda/horarios.html", "agenda:compromisso_excluir"),
                              ("atendimentos/ferias.html", "atendimentos:ferias_apagar"),
                              ("consultor/conversas.html", "consultor:apagar"),
                              ("documentos/modelo.html", "documentos:excluir"),
                              ("prontuarios/escrever.html", "prontuarios:descartar"),
                              ("pacientes/detalhe.html", "pacientes:excluir")]:
            texto = (raiz / arquivo).read_text(encoding="utf-8")
            trecho = texto[texto.index(f"{{% url '{rota}'"):][:600]
            self.assertIn("data-confirmar=", trecho, f"{arquivo}: {rota}")
