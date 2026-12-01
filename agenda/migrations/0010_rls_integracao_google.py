"""Tranca a integração com o Google ao seu dono (ADR-001).

Separada da criação pela mesma razão das anteriores: o dia em que uma tabela nova esquecer o RLS, o diff mostra a
ausência desta migração. A linha guarda o refresh token do OAuth e o calendário de um psicólogo — pelo SQL cru de
uma tabela sem policy sairia a de todos.
"""

from django.db import migrations

from core.rls import ativar_rls, desativar_rls

TABELA = "agenda_integracaogoogle"


class Migration(migrations.Migration):
    dependencies = [("agenda", "0009_integracaogoogle")]

    operations = [
        migrations.RunSQL(sql=ativar_rls(TABELA), reverse_sql=desativar_rls(TABELA)),
    ]
