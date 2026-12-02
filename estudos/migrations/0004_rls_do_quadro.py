"""Tranca as quatro tabelas do mapa do caso ao dono da sessão (ADR-001, ADR-152).

Separada da criação das tabelas, como a `0002_rls`: o dia em que um modelo novo esquecer o RLS, o diff mostra a
ausência desta migração.
"""

from django.db import migrations

from core.rls import ativar_rls, desativar_rls

TABELAS = ["estudos_quadro", "estudos_area", "estudos_cartao", "estudos_seta"]


class Migration(migrations.Migration):
    dependencies = [("estudos", "0003_quadro")]

    operations = [
        migrations.RunSQL(sql=ativar_rls(tabela), reverse_sql=desativar_rls(tabela)) for tabela in TABELAS
    ]
