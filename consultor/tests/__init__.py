import importlib

from django.test import TransactionTestCase

from consultor.models import Assunto

_INICIAIS = importlib.import_module("consultor.migrations.0015_assuntos").INICIAIS


class ComAssuntos(TransactionTestCase):
    """Os assuntos iniciais vêm de uma migração (0015) e o `TransactionTestCase` esvazia as tabelas a cada teste:
    aqui eles voltam antes de cada um, da mesma lista da migração. (`serialized_rollback` faria o mesmo, mas na suíte
    inteira colide com os content types que o `flush` recria.)"""

    @classmethod
    def _fixture_setup(cls):
        super()._fixture_setup()
        for codigo, nome, quando_usar, a_quem in _INICIAIS:
            Assunto.objects.get_or_create(codigo=codigo, defaults={
                "nome": nome, "quando_usar": quando_usar, "a_quem_perguntar": a_quem})
