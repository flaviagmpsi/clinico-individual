"""Máscara é coisa de tela; o banco guarda número puro.

O usuário digita `529.982.247-25` e `1.200,00`; o model exige `52998224725` e `1200.00`. A limpeza
acontece **antes** da validação do campo, e não em `clean_<campo>`: o `max_length=11` do CPF roda no
`_clean_fields`, antes de qualquer `clean_` nosso, e recusaria a máscara como "longo demais".

Por isso o mixin reescreve `self.data` no `__init__`. É a única etapa anterior à validação onde o
formulário ainda pode mexer no que chegou do navegador.
"""

import re

from django import forms
from django.core.exceptions import ValidationError

_NAO_DIGITO = re.compile(r"\D")


def apenas_digitos(valor: str) -> str:
    return _NAO_DIGITO.sub("", valor or "")


def decimal_brasileiro(valor: str) -> str:
    """`1.200,50` → `1200.50`. Deixa passar o que já está no formato do Python."""
    valor = (valor or "").strip()
    if "," not in valor:
        return valor
    return valor.replace(".", "").replace(",", ".")


class LimpaMascara:
    """Tira a máscara dos campos listados antes de validar.

    `CAMPOS_NUMERICOS` guardam só dígitos (CPF, CNPJ, telefone, CEP); `CAMPOS_DECIMAIS` são valores em
    reais, que chegam com ponto de milhar e vírgula decimal.
    """

    CAMPOS_NUMERICOS: tuple[str, ...] = ()
    CAMPOS_DECIMAIS: tuple[str, ...] = ()

    def campos_numericos(self) -> tuple[str, ...]:
        """Quem precisa decidir pelo que chegou — o CEP de fora do Brasil tem letra — sobrescreve isto."""
        return self.CAMPOS_NUMERICOS

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # O `max_length` do model vira `maxlength` no campo — e conta o número **puro**. Com a máscara, o CPF tem 14
        # caracteres e o limite é 11: o navegador cortava a digitação em "000.000.000" e chegavam 9 números. Quem
        # limita o tamanho do campo mascarado é a própria máscara.
        for campo in (*self.campos_numericos(), *self.CAMPOS_DECIMAIS):
            if campo in self.fields:
                self.fields[campo].widget.attrs.pop("maxlength", None)
        if not self.is_bound:
            return
        dados = self.data.copy()
        for campo, limpar in [(c, apenas_digitos) for c in self.campos_numericos()] + \
                             [(c, decimal_brasileiro) for c in self.CAMPOS_DECIMAIS]:
            chave = self.add_prefix(campo)
            if chave in dados:
                dados[chave] = limpar(dados[chave])
        self.data = dados


class _VariasCaixas(forms.Widget):
    """Várias caixas de texto com o mesmo nome. O desenho é de `components/_lista_de_textos.html`."""

    def value_from_datadict(self, data, files, name):
        return data.getlist(name) if hasattr(data, "getlist") else data.get(name) or []

    def format_value(self, value):
        return list(value or [])


class ListaDeTextos(forms.Field):
    """Uma lista curta de textos **escritos à mão**, um por caixa — sem lista pronta para escolher.

    Guarda numa coluna JSON. Tira espaço sobrando, caixa vazia e repetição (sem olhar maiúscula), e mantém a
    ordem em que a pessoa escreveu. Renderize com `components/_lista_de_textos.html`.

    ⚠️ **Hoje nenhum formulário usa este campo.** Ele nasceu para as abordagens (ADR-094), que voltaram a ser
    catálogo fechado na ADR-107 justamente porque texto livre não dá para contar. Fica aqui para o próximo caso
    em que a resposta certa seja mesmo escrever — e não é a de um dado que alguém vá querer somar depois.
    """

    widget = _VariasCaixas

    def __init__(self, *, maximo=8, tamanho=120, **kwargs):
        self.maximo, self.tamanho = maximo, tamanho
        super().__init__(**kwargs)

    def to_python(self, value):
        vistos, itens = set(), []
        for bruto in value or []:
            texto = " ".join(str(bruto).split())
            if texto and texto.casefold() not in vistos:
                vistos.add(texto.casefold())
                itens.append(texto)
        return itens

    def validate(self, value):
        super().validate(value)
        if len(value) > self.maximo:
            raise ValidationError(f"No máximo {self.maximo} itens.")
        if any(len(item) > self.tamanho for item in value):
            raise ValidationError(f"Cada item tem no máximo {self.tamanho} letras.")


class Segmentado(forms.RadioSelect):
    """Pergunta de 2 ou 3 opções como controle segmentado, no lugar do menu suspenso (Etapa 5 da rodada de UX).

    A opção vazia ("---------") some: num radio ela viraria um botão sem nome. Ninguém sai com nada pré-marcado
    quando o campo não tem valor, e o obrigatório continua barrado pelo formulário, como antes.
    """

    template_name = "widgets/segmentado.html"

    def __init__(self, attrs=None, choices=(), inteiro=False):
        super().__init__(attrs, choices)
        self.inteiro = inteiro

    def optgroups(self, name, value, attrs=None):
        grupos = super().optgroups(name, value, attrs)
        return [(grupo, [o for o in opcoes if o["value"] not in ("", None)], indice) for grupo, opcoes, indice in grupos]

    def get_context(self, name, value, attrs):
        contexto = super().get_context(name, value, attrs)
        contexto["widget"]["inteiro"] = self.inteiro
        return contexto


SELECIONE = "Selecione"


class SelecioneNoVazio:
    """O valor vazio de todo menu suspenso diz "Selecione" (Etapa 5 da rodada de UX), no lugar do "---------" que o
    Django escreve sozinho e dos "Escolha" e "—" que cada formulário inventava. Só o rótulo muda; o valor continua vazio.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            if isinstance(campo, forms.ModelChoiceField):
                if campo.empty_label is not None:
                    campo.empty_label = SELECIONE
            elif isinstance(campo, forms.ChoiceField) and type(campo.widget) is forms.Select:
                campo.choices = [(valor, SELECIONE if valor in ("", None) else rotulo) for valor, rotulo in campo.choices]


class Autocompletar:
    """Diz ao celular o que cada campo é, para ele oferecer o dado certo (pedido do celular, ADR-167).

    `AUTOCOMPLETAR` liga o campo ao seu dado ("name", "tel", "postal-code"…); todo campo fora dele fica com
    `autocomplete="off"`. O padrão é desligado de propósito: no cadastro de paciente, o navegador ofereceria o nome, o
    telefone e o endereço **de quem atende** para preencher o de outra pessoa. Só se liga onde a pessoa preenche os
    próprios dados: a conta dela e o link de cadastro que o paciente abre no próprio celular.
    """

    AUTOCOMPLETAR: dict[str, str] = {}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for nome, campo in self.fields.items():
            campo.widget.attrs.setdefault("autocomplete", self.AUTOCOMPLETAR.get(nome, "off"))


# O endereço da pessoa, nos nomes do padrão do HTML. O número da casa não tem nome próprio no padrão e fica desligado.
ENDERECO = {"cep": "postal-code", "logradouro": "address-line1", "complemento": "address-line2",
            "bairro": "address-level3", "cidade": "address-level2", "uf": "address-level1"}
