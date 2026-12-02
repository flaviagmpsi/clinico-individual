"""Municípios, serviços da rede e importações do CNES: todos leem, só a curadoria escreve (como o acervo, 0003).

É dado público, igual para todas as contas. Mas "sem dono" não vira "sem trava": se um caminho qualquer pudesse
reescrever a lista de CAPS, o Consultor diria a todas as psicólogas que um serviço existe onde não existe.
"""

import importlib

from django.db import migrations

_acervo = importlib.import_module("consultor.migrations.0003_rls_do_acervo")

TABELAS = ["consultor_municipio", "consultor_servicodarede", "consultor_importacaodocnes"]


class Migration(migrations.Migration):
    dependencies = [("consultor", "0008_vigia")]

    operations = [
        migrations.RunSQL(sql=_acervo.trancar(tabela), reverse_sql=_acervo.destrancar(tabela)) for tabela in TABELAS
    ]
