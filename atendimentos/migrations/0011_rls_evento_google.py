"""Tranca o mapa consulta→evento do Google ao seu dono (ADR-001).

Separada da criação pela mesma razão das anteriores: sem esta migração, o diff de uma tabela nova sem RLS salta à
vista. A linha liga uma consulta (dado clínico) ao evento que a projeta — pelo SQL cru de uma tabela sem policy
sairia a agenda de todos.
"""

from django.db import migrations

from core.rls import ativar_rls, desativar_rls

TABELA = "atendimentos_eventogoogle"


class Migration(migrations.Migration):
    dependencies = [("atendimentos", "0010_alter_consulta_estado_eventogoogle")]

    operations = [
        migrations.RunSQL(sql=ativar_rls(TABELA), reverse_sql=desativar_rls(TABELA)),
    ]
