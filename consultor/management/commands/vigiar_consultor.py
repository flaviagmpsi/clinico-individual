"""Roda o vigia do acervo à mão (o agendador chama a rota `/consultor/vigiar/`). Útil para conferir e depurar."""

from django.core.management.base import BaseCommand

from consultor import curadoria, vigia


class Command(BaseCommand):
    help = "Confere as fontes oficiais, o calendário de revisão e avança a importação do CNES."

    def handle(self, *args, **opcoes):
        with curadoria.como_curadoria():
            relatorio = vigia.rodar()
        for chave, valor in relatorio.items():
            self.stdout.write(f"{chave}: {valor}")
