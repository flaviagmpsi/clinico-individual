"""Marcar recibos como emitidos direto do painel, um ou todos (rodada de UX de 2026-12-14).

Decisão da Flávia: o botão "Marcar todos como emitidos (N)" entra ao lado do "✓ emitido" de cada linha — marcar um
por um continua possível. O Polaris não emite recibo (quem emite é o Receita Saúde, ADR-030): os dois só registram
que a psicóloga já emitiu, e oferecem Desfazer.
"""

from datetime import date
from decimal import Decimal

from django.test import TransactionTestCase
from django.urls import reverse

from contas.models import Psicologo
from core import contexto
from financeiro import servicos
from financeiro.models import Pagamento
from pacientes.models import CondicaoCobranca, Paciente
from pacientes.servicos import cadastrar_paciente

SENHA = "senha-de-teste-123"
PIX = Pagamento.Forma.PIX


def criar_psicologo(email, cpf, crp):
    return Psicologo.objects.create_user(email=email, password=SENHA, nome_completo="Teste", cpf=cpf,
                                         crp_regiao="04", crp_numero=crp)


class RecibosEmLote(TransactionTestCase):
    def setUp(self):
        self.ana = criar_psicologo("ana.lote@exemplo.com", "11111111111", "616161")
        self.bruno = criar_psicologo("bruno.lote@exemplo.com", "22222222222", "626262")
        self.da_ana = [self.pagar(self.ana, nome, mes) for nome, mes in [("Lote Um", 9), ("Lote Dois", 10)]]
        self.do_bruno = self.pagar(self.bruno, "Lote Alheio", 9)

    def pagar(self, quem, nome, mes):
        with contexto.como(quem.pk):
            caso = cadastrar_paciente(Paciente(nome=nome), valor=Decimal("300"),
                                      modalidade=CondicaoCobranca.Modalidade.MENSAL, dia_vencimento=10,
                                      vigente_desde=date(2026, 9, 1))
            return servicos.registrar_pagamento_mensalidade(caso, ano=2026, mes=mes, valor=Decimal("300"),
                                                            data=date(2026, mes, 2), forma=PIX, recibo_emitido=False)

    def pendentes(self, quem):
        with contexto.como(quem.pk):
            return {r.pagamento.pk for r in servicos.recibos_pendentes()}

    def entrar(self, quem):
        self.assertTrue(self.client.login(username=quem.email, password=SENHA))

    def test_marcar_um_tira_so_aquele_e_volta_para_onde_estava(self):
        self.entrar(self.ana)
        resposta = self.client.post(reverse("financeiro:recibos_emitidos"),
                                    {"pagamento": self.da_ana[0].pk, "origem": "/?aba=hoje"})
        self.assertRedirects(resposta, "/?aba=hoje", fetch_redirect_response=False)
        self.assertEqual(self.pendentes(self.ana), {self.da_ana[1].pk})

    def test_marcar_todos_tira_a_lista_inteira(self):
        self.entrar(self.ana)
        self.client.post(reverse("financeiro:recibos_emitidos"), {"todos": "1"})
        self.assertEqual(self.pendentes(self.ana), set())

    def test_desfazer_devolve_so_os_que_foram_marcados(self):
        self.entrar(self.ana)
        self.client.post(reverse("financeiro:recibos_emitidos"), {"todos": "1"})
        aviso = self.client.get(reverse("painel")).context["desfazer"]
        self.assertIn("2 recibos marcados como emitidos", aviso["texto"])
        self.client.post(aviso["url"])
        self.assertEqual(self.pendentes(self.ana), {p.pk for p in self.da_ana})

    def test_o_recibo_de_outra_conta_nao_muda(self):
        self.entrar(self.ana)
        self.client.post(reverse("financeiro:recibos_emitidos"), {"pagamento": self.do_bruno.pk})
        self.assertEqual(self.pendentes(self.bruno), {self.do_bruno.pk})

    def test_o_painel_mostra_os_dois_jeitos_de_marcar(self):
        self.entrar(self.ana)
        html = self.client.get(reverse("painel")).content.decode()
        self.assertIn("Marcar todos como emitidos (2)", html)
        self.assertEqual(html.count('name="pagamento"'), 2)
        self.assertIn("depois de emiti-los no Receita Saúde", html)

    def test_com_um_recibo_so_nao_ha_marcar_todos(self):
        self.entrar(self.ana)
        self.client.post(reverse("financeiro:recibos_emitidos"), {"pagamento": self.da_ana[0].pk})
        html = self.client.get(reverse("painel")).content.decode()
        self.assertNotIn("Marcar todos como emitidos", html)
        self.assertEqual(html.count('name="pagamento"'), 1)


class OrigemDaReceita(TransactionTestCase):
    """Decisão da Flávia (2026-12-14): "da clínica + de fora da clínica" só em Receitas; no painel, é tudo ganho dela."""

    def test_a_origem_aparece_em_receitas_e_nao_no_painel(self):
        from django.utils import timezone

        from financeiro import receitas_externas
        from financeiro.models import ReceitaExterna

        ana = criar_psicologo("ana.origem@exemplo.com", "33333333333", "636363")
        hoje = timezone.localdate()
        with contexto.como(ana.pk):
            supervisao = ReceitaExterna.objects.create(descricao="Supervisão", valor=Decimal("600"), forma=PIX,
                                                       vencimento=hoje.replace(day=1))
            receitas_externas.receber(supervisao, hoje.replace(day=1), recebido_em=hoje.replace(day=1))
        self.assertTrue(self.client.login(username=ana.email, password=SENHA))
        self.assertContains(self.client.get(reverse("financeiro:mes")), "class=\"origem-receita\"")
        self.assertNotContains(self.client.get(reverse("painel")), "class=\"origem-receita\"")
