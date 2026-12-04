"""Tranca as pausas da agenda ao dono da sessão (ADR-001).

Separada da criação pela mesma razão das anteriores: o dia em que uma tabela nova esquecer o RLS, o diff mostra a
ausência desta migração. A pausa diz quando o psicólogo está de férias — rotina dele, que pelo SQL cru de uma tabela
sem policy sairia de todos os assinantes.
"""

from django.db import migrations

from core.rls import ativar_rls, desativar_rls

TABELA = "agenda_pausa"


class Migration(migrations.Migration):
    dependencies = [("agenda", "0011_pausa")]

    operations = [
        migrations.RunSQL(sql=ativar_rls(TABELA), reverse_sql=desativar_rls(TABELA)),
    ]
