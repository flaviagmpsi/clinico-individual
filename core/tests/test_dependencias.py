"""Ninguém depende de `indicadores` (`claude.md` §4).

O `indicadores` só lê e monta números para mostrar. Se uma regra de outro app pede a conta a ele, mudar um bloco do
Painel muda essa regra sem ninguém perceber: foi o que aconteceu com o resumo de WhatsApp, que lia o Painel (ADR-168).
As telas (`views*.py`) podem mostrar os blocos de estatística ao lado de cada assunto (ADR-103); o resto não importa
`indicadores`.
"""
import ast
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

RAIZ = Path(settings.BASE_DIR)
FORA = {"indicadores", "config", "venv", "node_modules", "static", "staticfiles", "templates", "design"}


def _importa_indicadores(arquivo: Path) -> bool:
    arvore = ast.parse(arquivo.read_text(encoding="utf-8"))
    for no in ast.walk(arvore):
        if isinstance(no, ast.ImportFrom) and (no.module or "").split(".")[0] == "indicadores":
            return True
        if isinstance(no, ast.Import) and any(nome.name.split(".")[0] == "indicadores" for nome in no.names):
            return True
    return False


class NinguemDependeDeIndicadores(SimpleTestCase):
    def test_so_as_telas_leem_indicadores(self):
        culpados = []
        for arquivo in RAIZ.glob("*/**/*.py"):
            partes = arquivo.relative_to(RAIZ).parts
            if partes[0] in FORA or partes[0].startswith(".") or "tests" in partes or "migrations" in partes:
                continue
            if arquivo.name.startswith("views"):
                continue
            if _importa_indicadores(arquivo):
                culpados.append(str(arquivo.relative_to(RAIZ)))
        self.assertEqual(culpados, [])
