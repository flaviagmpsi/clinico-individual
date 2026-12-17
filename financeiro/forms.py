"""Formulário de pagamento. Sem campo de dono nem de referência: o dono vem da requisição (ADR-001), e a
referência — o mês ou a sessão — vem da URL, já filtrada pelo dono."""

from decimal import Decimal

from django import forms

from core.formularios import Autocompletar, LimpaMascara, SelecioneNoVazio
from financeiro import carne_leao
from financeiro.models import Despesa, Pagamento, ReceitaExterna

_TEXTO = {"class": "form-control"}


class PagamentoForm(Autocompletar, LimpaMascara, forms.Form):
    # O valor usa a máscara de dinheiro dos outros formulários (centavos primeiro, teclado só de números), e não o
    # campo numérico do navegador, que no celular abria um teclado sem vírgula e aceitava "e" (pedido do celular).
    CAMPOS_DECIMAIS = ("valor",)

    valor = forms.DecimalField(
        label="Valor", min_value=Decimal("0.01"), max_digits=10, decimal_places=2,
        widget=forms.TextInput(attrs={**_TEXTO, "inputmode": "numeric", "data-mascara": "valor", "placeholder": "0,00"}))
    data = forms.DateField(
        label="Pago em", widget=forms.DateInput(attrs={**_TEXTO, "type": "date"}, format="%Y-%m-%d"))
    forma = forms.ChoiceField(
        label="Forma de pagamento", choices=Pagamento.Forma.choices,
        widget=forms.RadioSelect(attrs={"class": "form-check-input"}))
    observacao = forms.CharField(
        label="Observação", required=False, widget=forms.Textarea(attrs={**_TEXTO, "rows": 2}))
    # ADR-132: pergunta obrigatória, sem opção marcada de saída — o psicólogo decide a cada pagamento. Marcado
    # "não", vira lembrete de recibo a emitir.
    recibo_emitido = forms.TypedChoiceField(
        label="Você já emitiu o recibo deste pagamento?",
        choices=[("sim", "Sim, já emiti"), ("nao", "Ainda não — me lembre depois")],
        coerce=lambda v: v == "sim", empty_value=None,
        widget=forms.RadioSelect(attrs={"class": "form-check-input"}),
        error_messages={"required": "Diga se o recibo já foi emitido: sim ou não."})

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Já no formato da tela: sem JavaScript, "220.00" ficaria escrito com ponto, e a máscara não roda para trocar.
        valor = self.initial.get("valor")
        if isinstance(valor, Decimal):
            self.initial["valor"] = f"{valor:.2f}".replace(".", ",")


class DespesaForm(LimpaMascara, forms.ModelForm):
    """A despesa tem **categoria** do carnê-leão (ADR-099) e nome livre (ADR-083).

    A categoria diz o que a Receita faz com o gasto; a descrição continua sendo do psicólogo, porque "aluguel" dele
    pode ser "sala da terça com a Bete" — e nenhum catálogo escreve isso por ele.
    """

    CAMPOS_DECIMAIS = ("valor",)

    class Meta:
        model = Despesa
        fields = ["categoria", "descricao", "valor", "vencimento", "mensal", "fim"]
        widgets = {
            "categoria": forms.Select(attrs={"class": "form-select", "autofocus": True}),
            "descricao": forms.TextInput(attrs={**_TEXTO,
                                                "placeholder": "Ex.: sala da rua Bahia, internet do consultório"}),
            "valor": forms.TextInput(attrs={**_TEXTO, "inputmode": "numeric", "data-mascara": "valor",
                                            "placeholder": "0,00"}),
            "vencimento": forms.DateInput(attrs={**_TEXTO, "type": "date"}, format="%Y-%m-%d"),
            "mensal": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "fim": forms.DateInput(attrs={**_TEXTO, "type": "date"}, format="%Y-%m-%d"),
        }
        help_texts = {
            "descricao": "O nome que você dá a ela. Aparece na lista e no fluxo de caixa.",
            "vencimento": "Na despesa que repete, é o primeiro vencimento: o dia vale para os meses seguintes.",
            "mensal": "Marque se ela aparece todo mês, como aluguel, internet e contador.",
            "fim": "Opcional. Só para despesa mensal que tem data para acabar.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["categoria"].choices = [("", "Selecione")] + list(carne_leao.ESCOLHAS)
        self.fields["categoria"].required = True
        # A tela precisa saber, para cada opção, o que a Receita diz dela — sem repetir o catálogo no template.
        self.categorias = carne_leao.por_grupo()

    def clean(self):
        dados = super().clean()
        if not dados.get("mensal"):
            dados["fim"] = None
        return dados


class ReceitaExternaForm(SelecioneNoVazio, LimpaMascara, forms.ModelForm):
    """Um ganho fora da clínica (ADR-136): supervisão, ONG, CLT, bico. Lançado à mão, sem vínculo com paciente."""

    CAMPOS_DECIMAIS = ("valor",)

    class Meta:
        model = ReceitaExterna
        fields = ["descricao", "valor", "forma", "vencimento", "mensal", "fim", "entra_no_carne_leao", "observacao"]
        widgets = {
            "descricao": forms.TextInput(attrs={**_TEXTO, "autofocus": True,
                                                "placeholder": "Ex.: supervisão da Bete, ONG Acolher, CLT no hospital"}),
            "valor": forms.TextInput(attrs={**_TEXTO, "inputmode": "numeric", "data-mascara": "valor",
                                            "placeholder": "0,00"}),
            "forma": forms.Select(attrs={"class": "form-select"}),
            "vencimento": forms.DateInput(attrs={**_TEXTO, "type": "date"}, format="%Y-%m-%d"),
            "mensal": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "fim": forms.DateInput(attrs={**_TEXTO, "type": "date"}, format="%Y-%m-%d"),
            "entra_no_carne_leao": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "observacao": forms.Textarea(attrs={**_TEXTO, "rows": 2}),
        }
        help_texts = {
            "vencimento": "A data prevista para receber, ou a data limite. No ganho que repete, o dia vale para os "
                          "meses seguintes.",
            "mensal": "Marque se ele cai todo mês, como salário CLT ou supervisão fixa.",
            "fim": "Opcional. Só para ganho mensal que tem data para acabar.",
        }

    def clean(self):
        dados = super().clean()
        if not dados.get("mensal"):
            dados["fim"] = None
        return dados

