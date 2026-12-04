"""Tranca os ajustes temporários de mensalidade ao dono da sessão (ADR-001).

Separada da criação pela mesma razão das anteriores: o dia em que uma tabela nova esquecer o RLS, o diff mostra a
ausência desta migração. A linha diz quanto um paciente paga em cada mês — pelo SQL cru de uma tabela sem policy
sairia o de todos os assinantes.
"""

from django.db import migrations

from core.rls import ativar_rls, desativar_rls

TABELA = "financeiro_ajustedemensalidade"


class Migration(migrations.Migration):
    dependencies = [("financeiro", "0011_ajuste_de_mensalidade")]

    operations = [
        migrations.RunSQL(sql=ativar_rls(TABELA), reverse_sql=desativar_rls(TABELA)),
    ]
