"""RLS do rascunho automático (Etapa 6 da rodada de UX de 2026-12-14): é texto clínico, trancado ao dono como o resto."""

from django.db import migrations

from core.rls import ativar_rls, desativar_rls

TABELA = "prontuarios_rascunhoautomatico"


class Migration(migrations.Migration):
    dependencies = [("prontuarios", "0010_rascunho_automatico")]

    operations = [migrations.RunSQL(sql=ativar_rls(TABELA), reverse_sql=desativar_rls(TABELA))]
