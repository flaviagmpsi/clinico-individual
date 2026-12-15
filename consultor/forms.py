from django import forms

from core.formularios import SelecioneNoVazio
from django.db.models import Q
from django.utils.text import slugify

from consultor import pdf
from consultor.models import Assunto, Documento


def _com_classes(form: forms.Form) -> None:
    for campo in form.fields.values():
        classe = "form-select" if isinstance(campo.widget, forms.Select) else "form-control"
        campo.widget.attrs["class"] = f"{classe} {campo.widget.attrs.get('class', '')}".strip()


class DocumentoForm(SelecioneNoVazio, forms.ModelForm):
    # ADR-162: o PDF vira o texto do rascunho, com a página marcada. O arquivo em si não se guarda.
    arquivo_pdf = forms.FileField(
        label="Ou suba o PDF", required=False,
        widget=forms.ClearableFileInput(attrs={"accept": "application/pdf"}),
        help_text="O texto do PDF substitui o do campo abaixo. Confira o corte antes de publicar.")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["texto"].required = False
        # Assunto arquivado não se escolhe, mas o documento que já está nele continua podendo ser salvo.
        self.fields["area"].queryset = Assunto.objects.filter(Q(arquivado=False) | Q(codigo=self.instance.area_id))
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
        if dados.get("arquivo_pdf") and dados.get("licenca") == Documento.Licenca.SO_FICHA:
            self.add_error("arquivo_pdf", "O PDF de uma obra com direito autoral não entra: escreva a ficha no campo "
                                          "de texto.")
        elif dados.get("arquivo_pdf"):
            try:
                dados["texto"] = pdf.extrair(
                    dados["arquivo_pdf"], marcar_titulos=dados.get("tipo") != Documento.Tipo.NORMA)
            except pdf.PdfIlegivel as erro:
                self.add_error("arquivo_pdf", str(erro))
        elif not (dados.get("texto") or "").strip():
            self.add_error("texto", "Cole o texto da fonte ou suba o PDF.")
        return dados


class RevogarForm(SelecioneNoVazio, forms.Form):
    revogado_em = forms.DateField(label="Revogado em", widget=forms.DateInput(attrs={"type": "date"}))
    revogado_por = forms.ModelChoiceField(
        label="Pelo documento (opcional)", queryset=Documento.objects.all(), required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _com_classes(self)


class OrientacoesForm(forms.Form):
    texto = forms.CharField(
        label="Orientações", required=False, max_length=6000,
        widget=forms.Textarea(attrs={"rows": 14, "placeholder": "Ex.: Ao indicar livro, comece pelo mais introdutório."}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _com_classes(self)


class AssuntoForm(forms.ModelForm):
    class Meta:
        model = Assunto
        fields = ["nome", "quando_usar", "a_quem_perguntar", "arquivado"]
        widgets = {"quando_usar": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _com_classes(self)
        self.fields["arquivado"].widget.attrs["class"] = "form-check-input"

    def save(self, commit=True):
        """O código nasce do nome e nunca muda: é o que os documentos guardam."""
        if not self.instance.codigo:
            base = slugify(self.instance.nome).replace("-", "_").upper()[:16] or "ASSUNTO"
            codigo, numero = base, 2
            while Assunto.objects.filter(codigo=codigo).exists():
                codigo, numero = f"{base}_{numero}", numero + 1
            self.instance.codigo = codigo
        return super().save(commit)
