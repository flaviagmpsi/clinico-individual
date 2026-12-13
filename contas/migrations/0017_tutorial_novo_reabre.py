"""Reabre o tutorial uma vez para quem já tinha visto o antigo (E4, 2026-12-13).

O tour de 6 passos virou um passeio de 30 passos por cada aba. Quem já tinha fechado o antigo nunca veria o novo
abrir sozinho, só por Configurações › Rever o tutorial; a Flávia decidiu que todas as contas o vejam uma vez. Zerar
`boas_vindas_vistas_em` faz o painel abri-lo no próximo acesso, e fechá-lo marca de novo, como sempre.

É migração, e não comando rodado à mão, para valer no banco que o Render usa de fato, sem depender de um endereço
copiado para fora dele. A tabela tem `FORCE ROW LEVEL SECURITY`, que vale até para o papel dono que roda a migração:
por isso ela se declara administradora (ADR-115) com `set_config(..., true)`, que morre com a transação dela.
"""

from django.db import migrations


def reabrir_o_tutorial(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT set_config('hamilton.administradora', 'sim', true)")
    Psicologo = apps.get_model("contas", "Psicologo")
    Psicologo.objects.filter(boas_vindas_vistas_em__isnull=False).update(boas_vindas_vistas_em=None)


class Migration(migrations.Migration):

    dependencies = [
        ("contas", "0016_psicologo_whatsapp_agenda_manha_and_more"),
    ]

    operations = [
        migrations.RunPython(reabrir_o_tutorial, migrations.RunPython.noop),
    ]
