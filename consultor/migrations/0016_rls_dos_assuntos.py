"""Os assuntos: todos leem (a resposta de qualquer conta roteia por eles), só a curadoria escreve. Como o acervo."""

import importlib

from django.db import migrations

_acervo = importlib.import_module("consultor.migrations.0003_rls_do_acervo")

TABELA = "consultor_assunto"


class Migration(migrations.Migration):
    dependencies = [("consultor", "0015_assuntos")]

    operations = [migrations.RunSQL(sql=_acervo.trancar(TABELA), reverse_sql=_acervo.destrancar(TABELA))]
