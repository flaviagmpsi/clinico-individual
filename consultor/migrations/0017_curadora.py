"""A curadora do Consultor grava no acervo sem ser administradora da plataforma (ADR-164).

Até aqui, a escrita em toda tabela do acervo exigia a marca da administradora (ADR-115, migração 0003) — a mesma que
abre o prontuário de todas as contas. A Flávia cura o acervo pela conta em que atende, e não queria entrar como
superusuária para isso. Esta migração refaz a policy de escrita de cada tabela do acervo para aceitar **também** a
marca da curadora (`hamilton.curadora`), que o middleware põe para a conta com `curadora_do_consultor`. A leitura
continua de todos; as tabelas com dono não mudam, e nenhuma delas conhece a marca da curadora.

Tabela nova do acervo usa o `trancar` daqui, e não o da 0003, que só conhece a administradora.
"""

from django.db import migrations

from core.rls import VARIAVEL_ADMINISTRADORA, VARIAVEL_CURADORA

TABELAS = [
    "consultor_documento", "consultor_trecho",                                                   # 0003
    "consultor_municipio", "consultor_servicodarede", "consultor_importacaodocnes",               # 0009
    "consultor_orientacoesdacuradoria",                                                           # 0013
    "consultor_assunto",                                                                          # 0016
]

_E_ADMINISTRADORA = f"current_setting('{VARIAVEL_ADMINISTRADORA}', true) = 'sim'"
E_CURADORIA = f"({_E_ADMINISTRADORA} OR current_setting('{VARIAVEL_CURADORA}', true) = 'sim')"


def _escrita(tabela: str, condicao: str) -> str:
    return f"""
        DROP POLICY IF EXISTS escrita_da_curadoria ON {tabela};
        CREATE POLICY escrita_da_curadoria ON {tabela} FOR ALL
            USING ({condicao}) WITH CHECK ({condicao});
    """


def trancar(tabela: str) -> str:
    """Todos leem, só a curadoria escreve — administradora ou curadora do Consultor."""
    return f"""
        ALTER TABLE {tabela} ENABLE ROW LEVEL SECURITY;
        ALTER TABLE {tabela} FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS leitura_por_todos ON {tabela};
        CREATE POLICY leitura_por_todos ON {tabela} FOR SELECT USING (true);
        {_escrita(tabela, E_CURADORIA)}
    """


class Migration(migrations.Migration):
    dependencies = [("consultor", "0016_rls_dos_assuntos"), ("contas", "0018_curadora_do_consultor")]

    operations = [
        migrations.RunSQL(sql=_escrita(tabela, E_CURADORIA), reverse_sql=_escrita(tabela, _E_ADMINISTRADORA))
        for tabela in TABELAS
    ]
