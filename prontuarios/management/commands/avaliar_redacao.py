"""`manage.py avaliar_redacao` — roda os relatos fictícios contra a OpenAI e mostra o que passou (ADR-153)."""

from django.core.management.base import BaseCommand, CommandError

from prontuarios import avaliacao, ia


class Command(BaseCommand):
    help = "Mede a IA de prontuário contra os relatos fictícios de prontuarios/avaliacao_redacao.json."

    def add_arguments(self, parser):
        parser.add_argument("--caso", help="Roda só o caso com este id.")
        parser.add_argument("--mostrar", action="store_true", help="Mostra o registro gerado de cada caso.")

    def handle(self, *args, caso=None, mostrar=False, **opcoes):
        if not ia.disponivel():
            raise CommandError("Sem OPENAI_API_KEY: a avaliação precisa da API de verdade.")
        casos = [c for c in avaliacao.casos() if not caso or c["id"] == caso]
        aprovados = 0
        for c in casos:
            try:
                r = avaliacao.avaliar(c)
            except ia.IAIndisponivel as erro:
                self.stdout.write(self.style.ERROR(f"✗ {c['id']}: {erro}"))
                continue
            if r.falhas:
                self.stdout.write(self.style.WARNING(f"✗ {r.caso}"))
                for falha in r.falhas:
                    self.stdout.write(f"    - {falha}")
            else:
                aprovados += 1
                self.stdout.write(self.style.SUCCESS(f"✓ {r.caso}"))
            if mostrar or r.falhas:
                self.stdout.write("    " + r.texto.replace("\n", "\n    "))
                for rotulo, itens in (("alterações", r.alteracoes), ("atenção", r.atencao)):
                    if itens:
                        self.stdout.write(f"    [{rotulo}] " + " | ".join(itens))
        self.stdout.write(f"\n{aprovados} de {len(casos)} casos sem falha.")
