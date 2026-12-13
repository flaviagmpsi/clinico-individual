"""O compromisso diz se é trabalho (ADR-161).

Os que já existem viram trabalho: todos nasceram como trabalho fora da clínica (ADR-122). O `default` preenche as
linhas antigas no próprio `ADD COLUMN`, sem precisar ler a tabela — e por isso a RLS dela não atrapalha.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("agenda", "0013_refresh_token_cifrado"),
    ]

    operations = [
        migrations.AddField(
            model_name="compromisso",
            name="trabalho",
            field=models.BooleanField(
                default=True, verbose_name="É trabalho?",
                help_text="Trabalho conta nas suas horas trabalhadas. O que não é trabalho ocupa a agenda e não conta."),
        ),
    ]
