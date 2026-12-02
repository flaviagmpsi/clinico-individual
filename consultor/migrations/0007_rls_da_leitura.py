"""RLS da leitura das trilhas (ADR-001): o que uma conta leu é só dela."""

from django.db import migrations

from core.rls import ativar_rls, desativar_rls


class Migration(migrations.Migration):
    dependencies = [("consultor", "0006_leitura_de_trilha")]

    operations = [
        migrations.RunSQL(sql=ativar_rls("consultor_leituradetrilha"),
                          reverse_sql=desativar_rls("consultor_leituradetrilha")),
    ]
