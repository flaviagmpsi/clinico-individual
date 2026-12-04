"""Os dias em que a agenda está em pausa (ADR-157), para quem calcula sessões e lembretes perguntar.

Uma leitura por chamada, e a resposta é um conjunto de datas: quem prevê sessão filtra por pertença, sem saber
o que é uma pausa nem consultar o banco de novo para cada dia.
"""

from datetime import date, timedelta

from agenda.models import Pausa


def dias_em_pausa(de: date, ate: date) -> set[date]:
    """Todo dia entre `de` e `ate`, inclusive, que cai dentro de alguma pausa."""
    dias: set[date] = set()
    for pausa in Pausa.objects.filter(inicio__lte=ate, fim__gte=de):
        dia = max(pausa.inicio, de)
        while dia <= min(pausa.fim, ate):
            dias.add(dia)
            dia += timedelta(days=1)
    return dias


def pausa_em(dia: date) -> Pausa | None:
    return Pausa.objects.filter(inicio__lte=dia, fim__gte=dia).first()
