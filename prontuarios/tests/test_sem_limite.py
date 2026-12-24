"""Registrar sessão não tem limite; só a escrita pela IA tem (ADR-114).

O teto mensal existe por causa da fatura da OpenAI. Estes testes garantem que ele nunca alcance o que é da psicóloga:
criar, salvar e editar prontuário, à mão ou a partir do texto que a IA já escreveu.
"""

from datetime import timedelta
from unittest.mock import patch

from django.test import override_settings
from django.urls import reverse

from atendimentos import servicos as agenda
from core import contexto
from prontuarios import redacao, servicos
from prontuarios.models import VersaoProntuario
from prontuarios.tests.test_telas import REALIZADA, BaseTelasProntuario, momento

TETO = 40
SESSOES = 45


@override_settings(IA_SINTESES_POR_MES=TETO, OPENAI_API_KEY="chave-de-teste")
class RegistrarNaoTemLimite(BaseTelasProntuario):
    def setUp(self):
        super().setUp()
        self.ana.usa_ia_no_prontuario = True
        self.ana.save(update_fields=["usa_ia_no_prontuario"])
        with contexto.como(self.ana.pk):
            caso = self.sessao.caso
            # Três por dia, a partir do dia 5: a base já ocupa os dias 3 e 4.
            self.sessoes = [
                agenda.cadastrar_avulsa(caso, estado=REALIZADA,
                                        inicio=momento(5, 9) + timedelta(days=n // 3, hours=2 * (n % 3)))
                for n in range(SESSOES)]
        self.entrar(self.ana)

    def gastar_o_teto_da_ia(self):
        with contexto.como(self.ana.pk):
            for sessao in self.sessoes[:TETO]:
                servicos.confirmar(sessao, self.marcos, texto="Escrito pela IA.", origem=VersaoProntuario.Origem.IA)
            self.assertTrue(redacao.passou_do_teto())

    def salvar(self, sessao, texto, acao="confirmar"):
        resposta = self.client.post(self.escrever(sessao), {"texto": texto, "acao": acao})
        self.assertEqual(resposta.status_code, 302)

    def textos(self, sessao):
        return list(VersaoProntuario.objetos_todos.filter(prontuario__consulta=sessao)
                    .order_by("numero").values_list("texto", flat=True))

    def test_mais_de_40_registros_a_mao_no_mesmo_mes(self):
        for n, sessao in enumerate(self.sessoes):
            self.salvar(sessao, f"Registro {n}.")
        self.assertEqual(VersaoProntuario.objetos_todos.filter(confirmada_em__isnull=False).count(), SESSOES)
        self.assertEqual(self.textos(self.sessoes[-1]), [f"Registro {SESSOES - 1}."])

    def test_com_o_teto_da_ia_gasto_continua_criando_salvando_e_editando(self):
        self.gastar_o_teto_da_ia()
        self.salvar(self.sessoes[40], "Rascunho à mão.", acao="rascunho")
        for sessao in self.sessoes[40:]:
            self.salvar(sessao, "Registro à mão.")
            self.assertEqual(self.textos(sessao), ["Registro à mão."])
        self.salvar(self.sessoes[0], "Editado depois do teto.")
        self.assertEqual(self.textos(self.sessoes[0]), ["Escrito pela IA.", "Editado depois do teto."])

    def test_o_teto_para_so_a_ia_e_o_aviso_diz_que_da_para_registrar(self):
        self.gastar_o_teto_da_ia()
        with patch("prontuarios.redacao.redigir") as redigir:
            resposta = self.client.post(
                reverse("prontuarios:redigir", args=[self.sessoes[40].pk, self.marcos.pk]), {"relato": "Relato."})
        self.assertEqual(resposta.status_code, 429)
        redigir.assert_not_called()   # recusado antes de gastar
        self.assertIn("Só a escrita pela IA parou", resposta.json()["erro"])
        self.assertIn("sem limite", resposta.json()["erro"])
        self.assertEqual(self.textos(self.sessoes[40]), [])
