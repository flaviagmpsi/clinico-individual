from django import forms

from estudos import analisador


class NotaForm(forms.Form):
    titulo = forms.CharField(
        label="Título", max_length=120,
        help_text="É o nome que as outras notas usam para ligar a esta: [[Título]].",
        widget=forms.TextInput(attrs={"class": "form-control", "autocomplete": "off",
                                      "placeholder": "Ex.: Relação com a mãe"}))
    texto = forms.CharField(
        label="Texto", required=False,
        help_text="Digite [[ para ligar a outra nota ou a uma sessão. Use #etiqueta para marcar temas.",
        widget=forms.Textarea(attrs={"class": "form-control campo-nota", "rows": 16, "spellcheck": "true",
                                     "data-ligacoes": ""}))

    def clean_titulo(self):
        titulo = " ".join(self.cleaned_data["titulo"].split())
        motivo = analisador.motivo_de_titulo_invalido(titulo)
        if motivo:
            raise forms.ValidationError(motivo)
        return titulo
