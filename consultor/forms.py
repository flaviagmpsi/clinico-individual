from django import forms

from consultor.models import Documento


def _com_classes(form: forms.Form) -> None:
    for campo in form.fields.values():
        classe = "form-select" if isinstance(campo.widget, forms.Select) else "form-control"
        campo.widget.attrs["class"] = f"{classe} {campo.widget.attrs.get('class', '')}".strip()


class DocumentoForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _com_classes(self)

    class Meta:
        model = Documento
        fields = ["titulo", "citacao", "tipo", "area", "autoridade", "licenca", "fonte_url", "publicado_na_fonte_em",
                  "revisar_ate", "observacao", "texto"]
        widgets = {
            "publicado_na_fonte_em": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "revisar_ate": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "texto": forms.Textarea(attrs={"rows": 18, "class": "font-monospace"}),
        }

    def clean(self):
        dados = super().clean()
        # A regra de direito autoral do acervo (ADR-149): livro protegido entra só como ficha escrita pelo time.
        if dados.get("licenca") == Documento.Licenca.SO_FICHA and dados.get("tipo") != Documento.Tipo.FICHA:
            self.add_error("licenca", "Obra com direito autoral entra só como ficha de leitura, não com o texto.")
        return dados


class RevogarForm(forms.Form):
    revogado_em = forms.DateField(label="Revogado em", widget=forms.DateInput(attrs={"type": "date"}))
    revogado_por = forms.ModelChoiceField(
        label="Pelo documento (opcional)", queryset=Documento.objects.all(), required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _com_classes(self)
