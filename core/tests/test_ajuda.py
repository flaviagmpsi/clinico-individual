"""A ajuda da tela, o (?) (rodada de UX de 2026-12-13): a explicação sai do fixo e vai para um balão."""

from django.template import Context, Template
from django.test import SimpleTestCase


def renderizar(fonte: str, **contexto) -> str:
    return Template("{% load ajuda %}" + fonte).render(Context(contexto))


class Ajuda(SimpleTestCase):
    def test_o_botao_diz_o_que_e_e_aponta_para_o_balao(self):
        html = renderizar('{% ajuda "horarios" %}Declare quando você atende.{% fimajuda %}')
        self.assertIn('aria-controls="ajuda-horarios"', html)
        self.assertIn('aria-label="O que é isto?"', html)
        self.assertIn('aria-expanded="false"', html)
        self.assertIn('id="ajuda-horarios"', html)
        self.assertIn("Declare quando você atende.", html)
        self.assertIn(">Entendi<", html)

    def test_so_abre_sozinho_quando_pedido(self):
        """O (?) de cartão nunca abre sem pedido: a tela não pode abrir dois balões de uma vez."""
        self.assertIn("data-ajuda-sozinho", renderizar('{% ajuda "a" sozinho %}x{% fimajuda %}'))
        self.assertNotIn("data-ajuda-sozinho", renderizar('{% ajuda "a" %}x{% fimajuda %}'))

    def test_o_conteudo_e_template_e_aceita_link(self):
        html = renderizar('{% ajuda "a" %}Veja <a href="{{ url }}">a resolução</a>.{% fimajuda %}', url="/norma/")
        self.assertIn('<a href="/norma/">a resolução</a>', html)

    def test_a_mesma_ajuda_duas_vezes_nao_repete_o_id(self):
        html = renderizar('{% ajuda "a" %}x{% fimajuda %}{% ajuda "a" %}y{% fimajuda %}')
        self.assertIn('id="ajuda-a"', html)
        self.assertIn('id="ajuda-a-2"', html)

    def test_a_mesma_ajuda_em_duas_inclusoes_nao_repete_o_id(self):
        """A vitrine inclui as amostras duas vezes (Claro e Noturno): cada `include` isola o seu contexto."""
        from django.template import Engine

        motor = Engine(libraries={"ajuda": "core.templatetags.ajuda"}, loaders=[(
            "django.template.loaders.locmem.Loader",
            {"amostra.html": '{% load ajuda %}{% ajuda "a" %}x{% fimajuda %}'})])
        html = motor.from_string('{% include "amostra.html" %}{% include "amostra.html" %}').render(Context())
        self.assertIn('id="ajuda-a"', html)
        self.assertIn('id="ajuda-a-2"', html)

    def test_sem_chave_e_erro_de_template(self):
        from django.template import TemplateSyntaxError
        with self.assertRaises(TemplateSyntaxError):
            renderizar("{% ajuda %}x{% fimajuda %}")
