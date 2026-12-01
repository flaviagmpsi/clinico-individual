"""Tranca as três tabelas do caderno de estudo de caso ao dono da sessão (ADR-001, ADR-148).

Migração separada da criação das tabelas de propósito: o dia em que um modelo novo esquecer o RLS, o diff mostra a
ausência desta migração.
"""

from django.db import migrations

from core.rls import ativar_rls, desativar_rls

TABELAS = ["estudos_notadeestudo", "estudos_ligacao", "estudos_etiquetadanota"]


class Migration(migrations.Migration):
    dependencies = [("estudos", "0001_initial")]

    operations = [
        migrations.RunSQL(sql=ativar_rls(tabela), reverse_sql=desativar_rls(tabela)) for tabela in TABELAS
    ]
