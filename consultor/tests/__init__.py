from django.test import TransactionTestCase


class ComAssuntos(TransactionTestCase):
    """Os assuntos iniciais vêm de uma migração (0015) e o `TransactionTestCase` esvazia as tabelas a cada teste:
    `serialized_rollback` os devolve, como em produção."""

    serialized_rollback = True
