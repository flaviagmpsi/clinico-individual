"""O formulário vencido (Etapa 7 da rodada de UX de 2026-12-14).

É o 403 que mais aparece de verdade: a página ficou aberta horas, a sessão ou o token mudou, e o "Salvar" volta
recusado. A página padrão do Django diz "CSRF verification failed", em inglês e sem saída.
"""

from django.shortcuts import render


def formulario_vencido(request, reason=""):
    return render(request, "403_csrf.html", status=403)
