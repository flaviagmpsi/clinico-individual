"""As orientações da curadora: todos leem (a resposta de qualquer conta as usa), só a curadoria escreve.

Como o acervo (0003): se outro caminho pudesse reescrevê-las, mudaria o jeito de responder a todas as psicólogas.
"""

import importlib

from django.db import migrations

_acervo = importlib.import_module("consultor.migrations.0003_rls_do_acervo")

TABELA = "consultor_orientacoesdacuradoria"


class Migration(migrations.Migration):
    dependencies = [("consultor", "0012_orientacoes_da_curadoria")]

    operations = [migrations.RunSQL(sql=_acervo.trancar(TABELA), reverse_sql=_acervo.destrancar(TABELA))]
