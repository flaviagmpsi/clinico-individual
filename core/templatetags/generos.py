"""`{% generizar alguem "Bem-vinda" "Bem-vindo" "Boas-vindas" %}` nos templates — a mesma regra de `core.generos`.

Aceita `as nome` para guardar a palavra e usá-la mais de uma vez. As três formas são texto puro: o HTML em volta
fica fora da tag, porque a saída é escapada como qualquer variável.
"""

from django import template

from core.generos import generizar as _generizar

register = template.Library()


@register.simple_tag(name="generizar")
def generizar(alguem, feminino, masculino, neutro):
    return _generizar(alguem, feminino, masculino, neutro)
