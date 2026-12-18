"""A ajuda da tela: o (?) ao lado do título, com a explicação que antes ficava fixa embaixo dele.

Rodada de UX de 2026-12-13: explicação longa e fixa empurra o trabalho para baixo e, lida uma vez, vira ruído. Ela
passa a morar num balão que **abre sozinho na primeira visita** à tela e depois só quando a pessoa pede. O "já vi"
fica no navegador (localStorage), como o aviso de aniversário do painel — sem campo novo no banco. Num computador
novo, cada explicação abre uma vez de novo.

    {% load ajuda %}
    <h1>Seus horários {% ajuda "horarios" sozinho %}Declare quando você atende…{% fimajuda %}</h1>

`sozinho` só no (?) do título da página: o de um cartão nunca abre sem pedido, para a tela não abrir dois balões de
uma vez — e o painel não tem nenhum, porque lá quem explica na primeira visita é o tutorial.

Sem JavaScript, o balão aparece aberto, como texto da página: a explicação nunca some (ADR-012).
"""

from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

register = template.Library()


class AjudaNode(template.Node):
    def __init__(self, chave: str, sozinho: bool, conteudo):
        self.chave, self.sozinho, self.conteudo = chave, sozinho, conteudo

    def render(self, context) -> str:
        # A mesma ajuda pode aparecer duas vezes numa página (a vitrine mostra Claro e Noturno): o id do balão
        # precisa ser único para o aria-controls apontar para o certo.
        # Na base do `render_context`, e não no topo: cada `{% include %}` empilha uma camada isolada, e a vitrine
        # inclui as mesmas amostras duas vezes — no topo, a contagem recomeçava a cada inclusão.
        vistas = context.render_context.dicts[0].setdefault("ajudas_na_pagina", {})
        vistas[self.chave] = vistas.get(self.chave, 0) + 1
        alvo = self.chave if vistas[self.chave] == 1 else f"{self.chave}-{vistas[self.chave]}"
        return format_html(
            '<span class="ajuda" data-ajuda="{chave}"{sozinho}>'
            '<button type="button" class="ajuda-botao" aria-expanded="false" aria-controls="ajuda-{alvo}" '
            'aria-label="O que é isto?" title="O que é isto?">?</button>'
            '<span class="ajuda-balao" id="ajuda-{alvo}" role="note">'
            '<span class="ajuda-texto">{conteudo}</span>'
            '<button type="button" class="ajuda-fechar">Entendi</button>'
            "</span></span>",
            chave=self.chave, alvo=alvo, sozinho=mark_safe(" data-ajuda-sozinho") if self.sozinho else "",
            conteudo=mark_safe(self.conteudo.render(context).strip()),
        )


@register.tag(name="ajuda")
def ajuda(parser, token):
    partes = token.split_contents()
    if len(partes) < 2:
        raise template.TemplateSyntaxError('Use {% ajuda "chave" %}…{% fimajuda %}.')
    chave = partes[1].strip("\"'")
    sozinho = "sozinho" in partes[2:]
    conteudo = parser.parse(("fimajuda",))
    parser.delete_first_token()
    return AjudaNode(chave, sozinho, conteudo)
