"""A calculadora de Fator R / pró-labore (E9).

- `Janela` — os 12 meses fechados (exclui o mês corrente), lógica pura.
- `Calculo` — RBT12 soma só o que caiu na janela; pró-labore mínimo; Fator R e anexo com o pró-labore informado.
- `ContaNova` — menos de 12 meses marca `parcial`.
"""

from datetime import date, datetime
from decimal import Decimal

from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from contas.models import Psicologo
from core import contexto
from financeiro import fator_r
from financeiro.models import Pagamento
from pacientes.models import Paciente
from pacientes.servicos import cadastrar_paciente

PIX = Pagamento.Forma.PIX


class Janela(SimpleTestCase):
    def test_doze_meses_fechados_excluem_o_mes_corrente(self):
        inicio, fim = fator_r._janela(date(2026, 12, 15))
        self.assertEqual(inicio, date(2025, 12, 1))
        self.assertEqual(fim, date(2026, 11, 30))


class _Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.psi = Psicologo.objects.create_user(
            email="pj@exemplo.com", password="senha-de-teste-123", nome_completo="Clínica PJ",
            crp_regiao="04", crp_numero="919293", regime=Psicologo.Regime.PJ)
        # Conta antiga: 12 meses inteiros de histórico (não parcial).
        Psicologo.objects.filter(pk=cls.psi.pk).update(date_joined=timezone.make_aware(datetime(2024, 1, 1)))
        cls.psi.refresh_from_db()
        with contexto.como(cls.psi.pk):
            cls.caso = cadastrar_paciente(Paciente(nome="Paciente PJ"), valor=Decimal("500"))

    def _pagar(self, valor, data):
        return Pagamento.objects.create(caso=self.caso, mes_referencia=data.replace(day=1),
                                        valor=Decimal(valor), data=data, forma=PIX)


class Calculo(_Base):
    HOJE = date(2026, 12, 15)  # janela: 2025-12-01 .. 2026-11-30

    def _com_faturamento(self):
        with contexto.como(self.psi.pk):
            self._pagar("50000", date(2026, 6, 10))    # dentro
            self._pagar("70000", date(2026, 11, 30))   # dentro (borda)
            self._pagar("9999", date(2026, 12, 5))     # mês corrente: fora
            self._pagar("8888", date(2025, 11, 15))    # 13 meses atrás: fora

    def test_rbt12_soma_so_a_janela(self):
        self._com_faturamento()
        with contexto.como(self.psi.pk):
            r = fator_r.calcular(self.psi, hoje=self.HOJE)
        self.assertEqual(r.rbt12, Decimal("120000"))
        self.assertEqual(r.meses, 12)
        self.assertFalse(r.parcial)

    def test_pro_labore_minimo_e_28_por_cento(self):
        self._com_faturamento()
        with contexto.como(self.psi.pk):
            r = fator_r.calcular(self.psi, hoje=self.HOJE)
        # 28% de 120000 / 12 meses = 2800/mês
        self.assertEqual(r.pro_labore_minimo, Decimal("2800.00"))

    def test_pro_labore_alto_cai_no_anexo_iii(self):
        self._com_faturamento()
        with contexto.como(self.psi.pk):
            r = fator_r.calcular(self.psi, pro_labore_informado=Decimal("3000"), hoje=self.HOJE)
        self.assertEqual(r.fator_r_pct, Decimal("30.0"))
        self.assertEqual(r.anexo, fator_r.ANEXO_III)
        self.assertTrue(r.no_anexo_iii)

    def test_pro_labore_baixo_cai_no_anexo_v(self):
        self._com_faturamento()
        with contexto.como(self.psi.pk):
            r = fator_r.calcular(self.psi, pro_labore_informado=Decimal("2000"), hoje=self.HOJE)
        self.assertEqual(r.anexo, fator_r.ANEXO_V)
        self.assertFalse(r.no_anexo_iii)

    def test_o_minimo_bate_exatamente_o_limiar(self):
        self._com_faturamento()
        with contexto.como(self.psi.pk):
            r = fator_r.calcular(self.psi, pro_labore_informado=Decimal("2800"), hoje=self.HOJE)
        self.assertEqual(r.anexo, fator_r.ANEXO_III)  # 0.28 já é Anexo III

    def test_sem_faturamento_nao_calcula(self):
        with contexto.como(self.psi.pk):
            r = fator_r.calcular(self.psi, pro_labore_informado=Decimal("3000"), hoje=self.HOJE)
        self.assertEqual(r.rbt12, Decimal("0"))
        self.assertFalse(r.tem_faturamento)
        self.assertIsNone(r.fator_r)


class ContaNova(TestCase):
    def test_menos_de_doze_meses_e_parcial(self):
        psi = Psicologo.objects.create_user(
            email="nova@exemplo.com", password="senha-de-teste-123", nome_completo="Nova",
            crp_regiao="04", crp_numero="949596", regime=Psicologo.Regime.PJ)
        Psicologo.objects.filter(pk=psi.pk).update(date_joined=timezone.make_aware(datetime(2026, 9, 1)))
        psi.refresh_from_db()
        with contexto.como(psi.pk):
            r = fator_r.calcular(psi, hoje=date(2026, 12, 15))
        self.assertTrue(r.parcial)
        self.assertEqual(r.meses, 3)  # set, out, nov
