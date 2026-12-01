"""O que outros apps mostram na tela da sessão sem que `atendimentos` dependa deles (ADR-095).

Hoje só o caderno de estudo de caso (`estudos`, ADR-148) se registra: a tela diz "citada em N notas de estudo".
Quem se registra entrega uma função `consulta -> [(texto, endereço)]`, no `ready()` do próprio app.
"""

from collections.abc import Callable

_CITACOES: list[Callable] = []


def registrar_citacoes(funcao: Callable) -> None:
    if funcao not in _CITACOES:
        _CITACOES.append(funcao)


def citacoes(consulta) -> list[tuple[str, str]]:
    return [item for funcao in _CITACOES for item in funcao(consulta)]
