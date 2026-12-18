"""Férias sem ajuste (ADR-170): "sem ajuste para todos" nas férias e na conta, com exceção por paciente.

Nomes fictícios. "Sem ajuste" não muda cobrança nenhuma: o que os testes conferem é a decisão guardada, a tela que
para de pedir o ajuste, a exceção que continua ao alcance e o valor que fica o combinado.
"""

from datetime import date, timedelta
from decimal import Decimal

from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from agenda.models import Pausa
from atendimentos.tests.test_pausa import SENHA, criar_psicologo
from core import contexto
from financeiro.models import AjusteDeMensalidade
from pacientes.models import CondicaoCobranca, Paciente
from pacientes.servicos import cadastrar_paciente

MENSAL = CondicaoCobranca.Modalidade.MENSAL


class FeriasSemAjuste(TransactionTestCase):
    def setUp(self):
        self.ana = criar_psicologo("ana.semajuste@exemplo.com", "11111111111", "818181")
        self.bia = criar_psicologo("bia.semajuste@exemplo.com", "22222222222", "828282")
        hoje = timezone.localdate()
        self.inicio, self.fim = hoje + timedelta(days=10), hoje + timedelta(days=20)
        with contexto.como(self.ana.pk):
            self.casos = [cadastrar_paciente(Paciente(nome=nome), valor=Decimal("800"), modalidade=MENSAL,
                                             dia_vencimento=10, vigente_desde=date(2026, 1, 1))
                          for nome in ("Paciente Fictícia Um", "Paciente Fictício Dois", "Paciente Fictícia Três")]
            self.pausa = Pausa.objects.create(inicio=self.inicio, fim=self.fim)
        with contexto.como(self.bia.pk):
            self.pausa_da_bia = Pausa.objects.create(inicio=self.inicio, fim=self.fim)
        self.assertTrue(self.client.login(username=self.ana.email, password=SENHA))

    def tela(self):
        return self.client.get(reverse("atendimentos:ferias")).content.decode()

    def marcar(self, pausa, valor="1"):
        return self.client.post(reverse("atendimentos:ferias_sem_ajuste", args=[pausa.pk]), {"sem_ajuste": valor})

    def test_sem_decisao_a_tela_pede_o_ajuste_e_oferece_sem_ajuste(self):
        html = self.tela()
        self.assertIn("A mensalidade continua a mesma até você ajustar", html)
        self.assertIn("Sem ajuste para todos", html)
        self.assertNotIn("Mensalidade sem ajuste.", html)

    def test_sem_ajuste_nas_ferias_vira_uma_linha_e_a_lista_fica_ao_alcance(self):
        self.assertRedirects(self.marcar(self.pausa), reverse("atendimentos:ferias"))
        with contexto.como(self.ana.pk):
            self.pausa.refresh_from_db()
            self.assertTrue(self.pausa.mensalidade_sem_ajuste)
        html = self.tela()
        self.assertIn("Mensalidade sem ajuste.", html)
        self.assertIn("Os 3 que pagam por mês continuam pagando o combinado.", html)
        self.assertIn("Ver pacientes e ajustar alguém", html)
        self.assertIn("ajustar nas férias", html)  # a exceção continua a um clique
        self.assertIn("Voltar a pedir o ajuste", html)

    def test_voltar_atras_devolve_a_lista(self):
        self.marcar(self.pausa)
        self.marcar(self.pausa, "0")
        self.assertIn("A mensalidade continua a mesma até você ajustar", self.tela())

    def test_quem_ja_foi_ajustado_fica_e_a_linha_conta(self):
        with contexto.como(self.ana.pk):
            AjusteDeMensalidade.objects.create(caso=self.casos[0], mes_referencia=self.inicio.replace(day=1),
                                               valor=Decimal("400"), periodo_inicio=self.inicio, periodo_fim=self.fim)
        self.marcar(self.pausa)
        with contexto.como(self.ana.pk):
            self.assertEqual(AjusteDeMensalidade.objects.count(), 1)  # "sem ajuste" não apaga a exceção
        html = self.tela()
        self.assertIn("1 com valor ajustado; 2 pagam o combinado.", html)
        self.assertIn("valor ajustado", html)

    def test_pela_conta_vale_em_todas_as_ferias_e_diz_de_onde_veio(self):
        self.ana.ferias_sem_ajuste = True
        self.ana.save(update_fields=["ferias_sem_ajuste"])
        html = self.tela()
        self.assertIn("Mensalidade sem ajuste.", html)
        self.assertIn("Vem da sua conta", html)
        self.assertNotIn("Voltar a pedir o ajuste", html)  # quem desfaz é a opção da conta
        self.assertIn("ajustar nas férias", html)

    def test_configuracoes_liga_a_opcao(self):
        self.client.post(reverse("contas:configuracoes"),
                         {"usa_despesas": "on", "ferias_sem_ajuste": "on"})
        self.ana.refresh_from_db()
        self.assertTrue(self.ana.ferias_sem_ajuste)
        self.assertTrue(self.ana.usa_despesas)
        self.assertContains(self.client.get(reverse("contas:configuracoes")),
                            "Nas férias, meus pacientes continuam pagando a mesma mensalidade")

    def test_nao_alcanca_as_ferias_de_outra_conta(self):
        resposta = self.marcar(self.pausa_da_bia)
        self.assertEqual(resposta.status_code, 404)
        with contexto.como(self.bia.pk):
            self.pausa_da_bia.refresh_from_db()
            self.assertFalse(self.pausa_da_bia.mensalidade_sem_ajuste)

    def test_sem_ajuste_nao_mexe_no_valor(self):
        self.marcar(self.pausa)
        with contexto.como(self.ana.pk):
            self.assertFalse(AjusteDeMensalidade.objects.exists())


class DesfazerOsAjustes(FeriasSemAjuste):
    """ADR-170 revista no mesmo dia: com ajuste já gravado, "sem ajuste" pergunta, e há como desfazer todos."""

    def setUp(self):
        super().setUp()
        with contexto.como(self.ana.pk):
            for caso in self.casos[:2]:
                AjusteDeMensalidade.objects.create(caso=caso, mes_referencia=self.inicio.replace(day=1),
                                                   valor=Decimal("400"), periodo_inicio=self.inicio,
                                                   periodo_fim=self.fim)

    def sem_ajuste(self, pausa, **dados):
        return self.client.post(reverse("financeiro:ajuste_ferias_sem_ajuste", args=[pausa.pk]), dados)

    def test_com_ajuste_gravado_o_sem_ajuste_pergunta(self):
        html = self.tela()
        self.assertIn("2 pacientes já têm valor ajustado nestas férias.", html)
        self.assertIn("Desfazer os ajustes", html)
        self.assertIn("Manter os ajustes", html)

    def test_desfazer_ao_marcar_deixa_todos_no_combinado(self):
        self.assertRedirects(self.sem_ajuste(self.pausa, marcar="1", ajustes="desfazer"), reverse("atendimentos:ferias"))
        with contexto.como(self.ana.pk):
            self.assertFalse(AjusteDeMensalidade.objects.exists())
            self.pausa.refresh_from_db()
            self.assertTrue(self.pausa.mensalidade_sem_ajuste)
        self.assertIn("Os 3 que pagam por mês continuam pagando o combinado.", self.tela())

    def test_manter_ao_marcar_guarda_as_excecoes(self):
        self.sem_ajuste(self.pausa, marcar="1", ajustes="manter")
        with contexto.como(self.ana.pk):
            self.assertEqual(AjusteDeMensalidade.objects.count(), 2)
            self.pausa.refresh_from_db()
            self.assertTrue(self.pausa.mensalidade_sem_ajuste)
        html = self.tela()
        self.assertIn("2 com valor ajustado; 1 paga o combinado.", html)
        self.assertIn("Desfazer os ajustes destas férias", html)

    def test_o_botao_de_desfazer_volta_todos_ao_combinado(self):
        self.marcar(self.pausa)
        self.sem_ajuste(self.pausa, ajustes="desfazer")
        with contexto.como(self.ana.pk):
            self.assertFalse(AjusteDeMensalidade.objects.exists())
        self.assertNotIn("Desfazer os ajustes destas férias", self.tela())

    def test_ajuste_de_outro_periodo_nao_sai(self):
        with contexto.como(self.ana.pk):
            longe = self.fim + timedelta(days=90)
            AjusteDeMensalidade.objects.create(caso=self.casos[2], mes_referencia=longe.replace(day=1),
                                               valor=Decimal("0"), periodo_inicio=longe, periodo_fim=longe)
        self.sem_ajuste(self.pausa, ajustes="desfazer")
        with contexto.como(self.ana.pk):
            self.assertEqual(AjusteDeMensalidade.objects.count(), 1)

    def test_nao_alcanca_as_ferias_de_outra_conta(self):
        self.assertEqual(self.sem_ajuste(self.pausa_da_bia, marcar="1", ajustes="desfazer").status_code, 404)
        with contexto.como(self.ana.pk):
            self.assertEqual(AjusteDeMensalidade.objects.count(), 2)

    # Os testes herdados que supõem nenhum ajuste gravado não valem aqui.
    test_sem_decisao_a_tela_pede_o_ajuste_e_oferece_sem_ajuste = None
    test_sem_ajuste_nas_ferias_vira_uma_linha_e_a_lista_fica_ao_alcance = None
    test_voltar_atras_devolve_a_lista = None
    test_quem_ja_foi_ajustado_fica_e_a_linha_conta = None
    test_pela_conta_vale_em_todas_as_ferias_e_diz_de_onde_veio = None
    test_configuracoes_liga_a_opcao = None
    test_sem_ajuste_nao_mexe_no_valor = None
