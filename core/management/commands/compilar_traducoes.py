"""Compila `locale/**/django.po` em `.mo` sem o gettext do sistema (escrita de interface, 2026-12-17).

O `compilemessages` do Django precisa do `msgfmt` do GNU gettext, que nem o Windows nem o build do Render têm. O
catálogo do Polaris é pequeno (só os nomes de mês e de dia da semana em minúscula), então o formato `.mo` se escreve
aqui, com a biblioteca padrão. Rode depois de mudar um `.po` e faça commit dos dois arquivos.
"""

import ast
import struct
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand


def ler_po(caminho: Path) -> dict[str, str]:
    """`{chave: tradução}`; com contexto, a chave é `contexto\\x04msgid`, como o gettext procura."""
    entradas, atual, campo = {}, {}, None
    for linha in caminho.read_text(encoding="utf-8").splitlines() + [""]:
        linha = linha.strip()
        if not linha:
            if "msgid" in atual:
                chave = atual["msgid"] if "msgctxt" not in atual else f"{atual['msgctxt']}\x04{atual['msgid']}"
                entradas[chave] = atual.get("msgstr", "")
            atual, campo = {}, None
        elif linha.startswith("#"):
            continue
        elif linha.startswith('"'):
            atual[campo] += ast.literal_eval(linha)
        else:
            campo, valor = linha.split(" ", 1)
            atual[campo] = ast.literal_eval(valor)
    return entradas


def escrever_mo(entradas: dict[str, str], destino: Path) -> None:
    chaves = sorted(entradas)
    ids = [chave.encode("utf-8") for chave in chaves]
    textos = [entradas[chave].encode("utf-8") for chave in chaves]
    inicio_ids = 7 * 4 + 16 * len(chaves)
    tabela_ids, tabela_textos, corpo = [], [], b""
    for dado in ids:
        tabela_ids.append((len(dado), inicio_ids + len(corpo)))
        corpo += dado + b"\0"
    for dado in textos:
        tabela_textos.append((len(dado), inicio_ids + len(corpo)))
        corpo += dado + b"\0"
    cabecalho = struct.pack("Iiiiiii", 0x950412DE, 0, len(chaves), 7 * 4, 7 * 4 + 8 * len(chaves), 0, 0)
    tabelas = b"".join(struct.pack("ii", *par) for par in tabela_ids + tabela_textos)
    destino.write_bytes(cabecalho + tabelas + corpo)


class Command(BaseCommand):
    help = "Compila os .po de LOCALE_PATHS em .mo, sem depender do gettext do sistema."

    def handle(self, *args, **opcoes):
        for pasta in settings.LOCALE_PATHS:
            for po in sorted(Path(pasta).rglob("*.po")):
                escrever_mo(ler_po(po), po.with_suffix(".mo"))
                self.stdout.write(f"{po.with_suffix('.mo')}")
