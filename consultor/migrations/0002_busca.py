"""As duas colunas de busca do trecho, que só o banco conhece (ADR-149, ADR-151).

1. **`busca`** — `tsvector` gerado pelo próprio Postgres a partir do rótulo, do caminho e do texto, numa
   configuração de texto em português **sem acento** (`consultor_pt`): quem digita "prontuario" acha "prontuário".
   Coluna gerada em vez de gatilho ou de cálculo no Python: não há caminho de gravação que esqueça de atualizá-la.
2. **`vetor`** — o embedding, em `pgvector`. **Só é criado onde a extensão existe.** O Neon tem; o PostgreSQL
   local dos testes, em Windows, não. Sem a coluna, `consultor.busca` cai para a busca só por palavra e avisa — o
   mesmo padrão dos testes de RLS que se pulam em SQLite em vez de passar em falso.
"""

from django.db import migrations, transaction

CONFIGURACAO = "consultor_pt"

BUSCA = f"""
CREATE EXTENSION IF NOT EXISTS unaccent;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_ts_config WHERE cfgname = '{CONFIGURACAO}') THEN
        CREATE TEXT SEARCH CONFIGURATION {CONFIGURACAO} (COPY = portuguese);
        ALTER TEXT SEARCH CONFIGURATION {CONFIGURACAO}
            ALTER MAPPING FOR hword, hword_part, word WITH unaccent, portuguese_stem;
    END IF;
END $$;

ALTER TABLE consultor_trecho ADD COLUMN busca tsvector GENERATED ALWAYS AS (
    setweight(to_tsvector('{CONFIGURACAO}'::regconfig, coalesce(rotulo, '') || ' ' || coalesce(caminho, '')), 'B')
    || setweight(to_tsvector('{CONFIGURACAO}'::regconfig, texto), 'A')
) STORED;
CREATE INDEX consultor_trecho_busca ON consultor_trecho USING gin (busca);
"""

DESFAZ_BUSCA = """
DROP INDEX IF EXISTS consultor_trecho_busca;
ALTER TABLE consultor_trecho DROP COLUMN IF EXISTS busca;
"""


def criar_vetor(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")
        if cursor.fetchone() is None:
            return
        try:
            # Ponto de salvamento: sem permissão para criar a extensão, a migração segue sem o vetor em vez de
            # abortar a transação inteira.
            with transaction.atomic(using=schema_editor.connection.alias):
                cursor.execute("CREATE EXTENSION IF NOT EXISTS vector")
        except Exception:
            return
        cursor.execute("ALTER TABLE consultor_trecho ADD COLUMN vetor vector(1536)")
        cursor.execute(
            "CREATE INDEX consultor_trecho_vetor ON consultor_trecho USING hnsw (vetor vector_cosine_ops)")


def desfazer_vetor(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("DROP INDEX IF EXISTS consultor_trecho_vetor")
        cursor.execute("ALTER TABLE consultor_trecho DROP COLUMN IF EXISTS vetor")


class Migration(migrations.Migration):
    dependencies = [("consultor", "0001_initial")]

    operations = [
        migrations.RunSQL(sql=BUSCA, reverse_sql=DESFAZ_BUSCA),
        migrations.RunPython(criar_vetor, desfazer_vetor),
    ]
