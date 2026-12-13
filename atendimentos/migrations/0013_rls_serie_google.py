"""Tranca o mapa frequência/compromisso→série do Google ao seu dono (ADR-001).

Separada da criação, como a 0011: sem esta migração, o diff de uma tabela nova sem RLS salta à vista.
"""

from django.db import migrations

from core.rls import ativar_rls, desativar_rls

TABELA = "atendimentos_seriegoogle"


class Migration(migrations.Migration):
    dependencies = [("atendimentos", "0012_serie_google")]

    operations = [
        migrations.RunSQL(sql=ativar_rls(TABELA), reverse_sql=desativar_rls(TABELA)),
    ]
