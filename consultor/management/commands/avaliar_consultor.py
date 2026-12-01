"""Roda o conjunto de avaliação do Consultor e imprime o resultado (ADR-149, item 7).

    python manage.py avaliar_consultor          # k = 5
    python manage.py avaliar_consultor --k 3 --detalhes
"""

from django.core.management.base import BaseCommand

from consultor.avaliacao import avaliar
from consultor.models import Documento


class Command(BaseCommand):
    help = "Mede se a busca do Consultor acha a fonte certa para cada pergunta do conjunto de avaliação."

    def add_arguments(self, parser):
        parser.add_argument("--k", type=int, default=5)
        parser.add_argument("--detalhes", action="store_true", help="Mostra o que a busca achou em cada erro.")

    def handle(self, *args, **opcoes):
        publicados = set(Documento.objects.filter(situacao=Documento.Situacao.PUBLICADO)
                         .values_list("citacao", flat=True))
        relatorio = avaliar(k=opcoes["k"], documentos_no_acervo=publicados)
        total = len(relatorio.acertos) + len(relatorio.erros)
        self.stdout.write(f"Busca {relatorio.modo}, k = {relatorio.k}")
        self.stdout.write(f"Fonte certa entre as {relatorio.k} primeiras: {len(relatorio.acertos)}/{total} "
                          f"({relatorio.taxa_de_acerto:.0%})")
        if relatorio.fonte_fora_do_acervo:
            self.stdout.write(f"Sem a fonte no acervo (não contam): "
                              f"{', '.join(i['id'] for i in relatorio.fonte_fora_do_acervo)}")
        for item, achados in relatorio.erros:
            esperado = "; ".join(f"{d}, {r}" for d, r in item["fontes"])
            self.stdout.write(f"  ✗ {item['id']}: {item['pergunta']}  → esperava {esperado}")
            if opcoes["detalhes"]:
                for doc, rotulo in achados:
                    self.stdout.write(f"      achou {doc}, {rotulo}")
        vazias = sum(1 for _, achados in relatorio.recusas if not achados)
        self.stdout.write(f"Perguntas que devem dar \"não encontrei\": {len(relatorio.recusas)}; "
                          f"a busca voltou vazia em {vazias} (o resto fica para a verificação da resposta).")
