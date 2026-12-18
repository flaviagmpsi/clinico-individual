"""A conta fictícia do tutorial se recria com `--apagar` (para refazer os prints do tour, item 5.8 da continuidade).

Quebrava com `ProtectedError`: a conta do tour tem ganho de fora da clínica (ADR-136), e o recebimento protege a
receita, que a cascata a partir do psicólogo esbarrava.
"""
from io import StringIO

from django.core.management import call_command
from django.test import TransactionTestCase, override_settings

from contas.models import Psicologo
from core.management.commands.semear_tour import MODELO


@override_settings(DEBUG=True)
class RecriarContaDoTour(TransactionTestCase):
    def test_apagar_e_recriar(self):
        call_command("semear_tour", stdout=StringIO())
        call_command("semear_tour", apagar=True, stdout=StringIO())
        self.assertEqual(Psicologo.objects.filter(email=MODELO["email"]).count(), 1)
