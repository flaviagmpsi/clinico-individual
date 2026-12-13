"""Dinheiro escrito do jeito brasileiro, num lugar só: "R$ 4.030,01".

Toda tela, mensagem e exportação passa por aqui — o filtro `reais` dos templates (`core.templatetags.formatos`) e o
código Python que monta texto com valor. Duas cópias de formatação divergem com o tempo (uma já mostrava
"R$ 4030,01"), e o psicólogo lê esses números para conferir o mês.

Sem `locale` no servidor de propósito: o Render não garante o `pt_BR` instalado, e o resultado não pode depender
disso.
"""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

_CENTAVO = Decimal("0.01")


def _decimal(valor) -> Decimal | None:
    """Aceita número, `Decimal` e texto ("480", "480.5", "480,50", "1.200,00"). Nada disso: `None`."""
    if isinstance(valor, bool) or valor is None or valor == "":
        return None
    if isinstance(valor, str):
        texto = valor.strip().replace("R$", "").replace(" ", "")
        if "," in texto:
            texto = texto.replace(".", "").replace(",", ".")
        valor = texto
    try:
        return Decimal(str(valor))
    except (InvalidOperation, ValueError):
        return None


def reais(valor) -> str:
    """"R$ 4.030,01", "-R$ 12,50". O que não é valor volta como veio, para não esconder dado estranho."""
    numero = _decimal(valor)
    if numero is None:
        return "" if valor is None else str(valor)
    numero = numero.quantize(_CENTAVO, rounding=ROUND_HALF_UP)
    inteiro, centavos = divmod(abs(int(numero * 100)), 100)
    milhar = f"{inteiro:,}".replace(",", ".")
    sinal = "-" if numero < 0 else ""
    return f"{sinal}R$ {milhar},{centavos:02d}"
