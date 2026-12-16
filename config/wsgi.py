"""A entrada do servidor de produção (gunicorn, ADR-114).

Duas coisas além do padrão do Django, as duas da Etapa 8 da rodada de UX (2026-12-16), sobre a demora de acordar no
plano grátis do Render:

- **As rotas carregam aqui**, e não na primeira visita. Com o `--preload` do `render.yaml`, o gunicorn monta o Polaris
  uma vez só e as duas cópias que atendem já nascem com tudo pronto — antes, cada uma montava o seu, ao mesmo tempo,
  no décimo de processador do plano grátis, e a primeira visita ainda esperava as rotas.
- **Uma linha no log diz quanto tempo levou**, para medir em produção, e não só por estimativa, o efeito de qualquer
  mudança no arranque. Não toca o banco: o Neon acorda na primeira visita, não aqui.
"""

import os
import sys
import time

_inicio = time.perf_counter()

from django.core.wsgi import get_wsgi_application  # noqa: E402

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
application = get_wsgi_application()

from django.urls import get_resolver  # noqa: E402

get_resolver().url_patterns
print(f"Polaris carregado em {time.perf_counter() - _inicio:.1f} s", file=sys.stderr, flush=True)
