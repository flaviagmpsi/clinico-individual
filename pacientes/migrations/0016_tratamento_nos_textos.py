"""Gênero vira lista fechada, e o estado civil ganha rótulo neutro (escrita de interface, 2026-12-17).

O que já estava guardado como texto livre vira a opção correspondente:

- "Mulher cisgênero", "Mulher transgênero", "Feminino"… → Mulher;
- "Homem cisgênero", "Homem transgênero", "Masculino"… → Homem;
- "Pessoa não binária", "não-binário"… → Não binário; o que fala em fluido → Gênero fluido;
- "Prefiro não informar" continua, agora como opção;
- qualquer outro texto vira "Outro", e o texto original fica no "Qual?" (`genero_descricao`): nada digitado se perde.

A marca de cis ou trans é a única coisa que sai, por decisão da Flávia: mulher trans é mulher, e o cadastro deixa de
pedir o que nem o relatório nem os textos usam. Desfazer volta cada opção ao seu rótulo, e "Outro" ao texto do "Qual?";
a marca de cis ou trans não volta. O estado civil só troca o rótulo ("Solteiro(a)" → "Solteira ou solteiro"); o valor
guardado é o mesmo.
"""

import unicodedata

from django.db import migrations, models
from django.db.models import F

ROTULOS = {"MULHER": "Mulher", "HOMEM": "Homem", "NAO_BINARIO": "Não binário",
           "GENERO_FLUIDO": "Gênero fluido", "NAO_INFORMA": "Prefiro não informar"}
_FEMININO = {"f", "fem", "feminino", "feminina", "cis feminino"}
_MASCULINO = {"m", "masc", "masculino", "cis masculino"}
_NAO_INFORMA = {"prefiro nao informar", "nao informado", "nao informar", "nao quero informar", "nao declarado"}


def _normal(texto: str) -> str:
    sem_acento = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return " ".join(sem_acento.lower().replace("-", " ").split())


def codigo_do_texto(bruto: str) -> str:
    texto = _normal(bruto)
    if not texto:
        return ""
    if texto.startswith("mulher") or texto in _FEMININO:
        return "MULHER"
    if texto.startswith("homem") or texto in _MASCULINO:
        return "HOMEM"
    if "nao binari" in texto:
        return "NAO_BINARIO"
    if "fluid" in texto:
        return "GENERO_FLUIDO"
    if texto in _NAO_INFORMA:
        return "NAO_INFORMA"
    return "OUTRO"


def converter(apps, schema_editor):
    Paciente = apps.get_model("pacientes", "Paciente")
    for bruto in set(Paciente.objects.exclude(genero="").values_list("genero", flat=True)):
        codigo = codigo_do_texto(bruto)
        if codigo == bruto:
            continue
        descricao = bruto.strip()[:60] if codigo == "OUTRO" and _normal(bruto) != "outro" else ""
        Paciente.objects.filter(genero=bruto).update(genero=codigo, genero_descricao=descricao)


def desfazer(apps, schema_editor):
    Paciente = apps.get_model("pacientes", "Paciente")
    for codigo, rotulo in ROTULOS.items():
        Paciente.objects.filter(genero=codigo).update(genero=rotulo)
    outros = Paciente.objects.filter(genero="OUTRO")
    outros.exclude(genero_descricao="").update(genero=F("genero_descricao"))
    outros.update(genero="Outro")


class Migration(migrations.Migration):

    dependencies = [
        ("pacientes", "0015_paciente_whatsapp_lembrete_ajustado_em"),
    ]

    operations = [
        migrations.AddField(
            model_name="paciente",
            name="genero_descricao",
            field=models.CharField(blank=True, max_length=60, verbose_name="Qual gênero"),
        ),
        migrations.AlterField(
            model_name="paciente",
            name="estado_civil",
            field=models.CharField(blank=True, choices=[("SOLTEIRO", "Solteira ou solteiro"), ("CASADO", "Casada ou casado"), ("UNIAO_ESTAVEL", "União estável"), ("SEPARADO", "Separada ou separado"), ("DIVORCIADO", "Divorciada ou divorciado"), ("VIUVO", "Viúva ou viúvo")], max_length=15, verbose_name="Estado civil"),
        ),
        migrations.AlterField(
            model_name="paciente",
            name="genero",
            field=models.CharField(blank=True, choices=[("MULHER", "Mulher"), ("HOMEM", "Homem"), ("NAO_BINARIO", "Não binário"), ("GENERO_FLUIDO", "Gênero fluido"), ("OUTRO", "Outro"), ("NAO_INFORMA", "Prefiro não informar")], max_length=60, verbose_name="Gênero"),
        ),
        migrations.RunPython(converter, desfazer),
    ]
