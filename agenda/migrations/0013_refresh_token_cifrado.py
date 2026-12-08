"""Cifra o refresh token do Google em repouso (ADR-159).

A coluna continua `text`; muda só o que se grava nela. A troca do campo não basta para as linhas que já existem,
então a segunda operação as relê (o campo devolve texto puro tal como está) e as grava de novo, agora cifradas.

A tabela tem `FORCE ROW LEVEL SECURITY`, que vale até para o papel dono que roda a migração: sem dono de sessão, a
policy não devolve linha nenhuma. Por isso a migração se declara administradora (ADR-115) com `set_config(...,
true)`, que morre com a transação da própria migração.
"""

import core.cifra
from django.db import migrations


def cifrar_as_chaves_existentes(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT set_config('hamilton.administradora', 'sim', true)")
    IntegracaoGoogle = apps.get_model("agenda", "IntegracaoGoogle")
    for integracao in IntegracaoGoogle.objects.exclude(refresh_token="").iterator():
        integracao.save(update_fields=["refresh_token"])


class Migration(migrations.Migration):

    dependencies = [
        ("agenda", "0012_rls_pausa"),
    ]

    operations = [
        migrations.AlterField(
            model_name="integracaogoogle",
            name="refresh_token",
            field=core.cifra.TextoCifrado(blank=True, verbose_name="Refresh token do OAuth"),
        ),
        migrations.RunPython(cifrar_as_chaves_existentes, migrations.RunPython.noop),
    ]
