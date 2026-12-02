"""O acervo é de todos para ler e só da curadoria para escrever (ADR-151).

Não há dono por linha — o acervo é conteúdo do Polaris, igual para todas as contas. Mas "sem dono" não pode virar
"sem trava": sem RLS, qualquer caminho que chegasse a SQL dentro de uma requisição autenticada poderia reescrever
uma norma, e a próxima resposta a todas as psicólogas citaria o texto adulterado.

A escrita exige a mesma marca da administradora da plataforma (ADR-115), posta pelo middleware para a superusuária
e por `consultor.curadoria.como_curadoria()` nos comandos.
"""

from django.db import migrations

from core.rls import VARIAVEL_ADMINISTRADORA

TABELAS = ["consultor_documento", "consultor_trecho"]
E_CURADORIA = f"current_setting('{VARIAVEL_ADMINISTRADORA}', true) = 'sim'"


def trancar(tabela: str) -> str:
    return f"""
        ALTER TABLE {tabela} ENABLE ROW LEVEL SECURITY;
        ALTER TABLE {tabela} FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS leitura_por_todos ON {tabela};
        CREATE POLICY leitura_por_todos ON {tabela} FOR SELECT USING (true);
        DROP POLICY IF EXISTS escrita_da_curadoria ON {tabela};
        CREATE POLICY escrita_da_curadoria ON {tabela} FOR ALL
            USING ({E_CURADORIA}) WITH CHECK ({E_CURADORIA});
    """


def destrancar(tabela: str) -> str:
    return f"""
        DROP POLICY IF EXISTS leitura_por_todos ON {tabela};
        DROP POLICY IF EXISTS escrita_da_curadoria ON {tabela};
        ALTER TABLE {tabela} NO FORCE ROW LEVEL SECURITY;
        ALTER TABLE {tabela} DISABLE ROW LEVEL SECURITY;
    """


class Migration(migrations.Migration):
    dependencies = [("consultor", "0002_busca")]

    operations = [
        migrations.RunSQL(sql=trancar(tabela), reverse_sql=destrancar(tabela)) for tabela in TABELAS
    ]
