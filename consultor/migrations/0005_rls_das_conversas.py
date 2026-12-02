"""RLS das conversas com o Consultor (ADR-001): a pergunta é da conta que perguntou, e de mais ninguém.

Ao contrário do acervo (0003, todo mundo lê), aqui vale a regra de sempre: só o dono vê, altera e apaga.
"""

from django.db import migrations

from core.rls import ativar_rls, desativar_rls

TABELAS = ["consultor_conversa", "consultor_pergunta"]


class Migration(migrations.Migration):
    dependencies = [("consultor", "0004_conversas")]

    operations = [
        migrations.RunSQL(sql=ativar_rls(tabela), reverse_sql=desativar_rls(tabela)) for tabela in TABELAS
    ]
