"""As áreas fixas do acervo viram assuntos que a curadora cria (ADR-162, fatia 5).

Nenhum dado dos documentos muda: a coluna `area` continua com os mesmos códigos ("ETICA", "REDE"…), que passam a ser
a chave da tabela de assuntos. A migração só cria os 8 assuntos iniciais e põe a chave estrangeira por cima.
"""

import django.db.models.deletion
from django.db import migrations, models

INICIAIS = [
    ("ETICA", "Ética e CRP", "Código de Ética, CRP e CFP: sigilo, publicidade, atendimento on-line, conduta.", ""),
    ("DOCUMENTOS", "Documentos e prontuário", "Prontuário, laudo, atestado, declaração, parecer e guarda de documentos.", ""),
    ("CONTRATO", "Contrato terapêutico", "Contrato com o paciente: faltas, remarcação, honorários, reajuste, férias.", ""),
    ("TEORIA", "Teoria e leitura", "Teoria, técnica e leituras para estudar um tema clínico.", "a sua supervisão"),
    ("IMPOSTO", "Imposto e burocracia", "Imposto de renda, carnê-leão, livro-caixa, INSS, CNPJ, recibo e nota fiscal.", "um contador"),
    ("REDE", "Rede de saúde (RAPS)", "Rede de Atenção Psicossocial: CAPS, UBS, encaminhamento e serviços da cidade.", ""),
    ("MULTIPROFISSIONAL", "Trabalho multiprofissional", "Trabalho em equipe com médico, psiquiatra, escola e outros profissionais.", ""),
    ("LGPD", "Proteção de dados", "LGPD: dados pessoais e sensíveis do paciente, consentimento e segurança.", ""),
]


def semear(apps, schema_editor):
    Assunto = apps.get_model("consultor", "Assunto")
    for codigo, nome, quando_usar, a_quem in INICIAIS:
        Assunto.objects.get_or_create(codigo=codigo, defaults={
            "nome": nome, "quando_usar": quando_usar, "a_quem_perguntar": a_quem})


class Migration(migrations.Migration):

    dependencies = [
        ("consultor", "0014_regra_da_curadoria"),
    ]

    operations = [
        migrations.CreateModel(
            name="Assunto",
            fields=[
                ("codigo", models.CharField(max_length=20, primary_key=True, serialize=False, verbose_name="Código")),
                ("nome", models.CharField(max_length=80, unique=True, verbose_name="Nome")),
                ("quando_usar", models.CharField(help_text="Do que tratam as dúvidas deste assunto. O Consultor lê isto para saber onde procurar.", max_length=300, verbose_name="Quando usar")),
                ("a_quem_perguntar", models.CharField(blank=True, help_text="Quando o acervo não responde. Vazio: a Orientação Técnica (COF) do CRP.", max_length=200, verbose_name="A quem perguntar")),
                ("arquivado", models.BooleanField(default=False, verbose_name="Arquivado")),
            ],
            options={
                "verbose_name": "Assunto do acervo",
                "verbose_name_plural": "Assuntos do acervo",
                "ordering": ["nome"],
            },
        ),
        migrations.RunPython(semear, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="documento",
            name="area",
            field=models.ForeignKey(db_column="area", on_delete=django.db.models.deletion.PROTECT, related_name="documentos", to="consultor.assunto", verbose_name="Assunto"),
        ),
    ]
