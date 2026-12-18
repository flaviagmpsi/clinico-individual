"""Tranca a marca "trabalho" do Google ao dono (ADR-001, ADR-169).

Separada da criação, como as outras: o dia em que uma tabela nova esquecer o RLS, o diff mostra a ausência desta. A
linha guarda só o código de um evento do Google, mas é de uma pessoa, e pelo SQL cru de uma tabela sem policy sairiam
as de todos.
"""

from django.db import migrations

from core.rls import ativar_rls, desativar_rls

TABELA = "agenda_trabalhonogoogle"


class Migration(migrations.Migration):
    dependencies = [("agenda", "0017_trabalho_no_google")]

    operations = [migrations.RunSQL(sql=ativar_rls(TABELA), reverse_sql=desativar_rls(TABELA))]
