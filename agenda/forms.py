"""Formulários da agenda. Sem campo de dono: ele vem do contexto da requisição (ADR-001)."""

from django import forms

from core.formularios import Segmentado, SelecioneNoVazio
from django.utils import timezone

from agenda.models import Compromisso, HorarioDisponivel, Pausa


class HorarioDisponivelForm(SelecioneNoVazio, forms.ModelForm):
    class Meta:
        model = HorarioDisponivel
        fields = ["dia_semana", "inicio", "fim"]
        widgets = {
            "dia_semana": forms.Select(attrs={"class": "form-select"}),
            "inicio": forms.TimeInput(attrs={"class": "form-control", "type": "time"}, format="%H:%M"),
            "fim": forms.TimeInput(attrs={"class": "form-control", "type": "time"}, format="%H:%M"),
        }


class CompromissoForm(SelecioneNoVazio, forms.ModelForm):
    """O compromisso da agenda (ADR-122). O dia da semana some no de uma vez só — quem manda é a data.

    "É trabalho?" (ADR-161) é obrigatória e, no compromisso novo, vem sem nada marcado: a resposta decide se ele
    entra nas horas trabalhadas, e um padrão escolhido pelo sistema faria a conta mentir sem ninguém perceber.
    """

    # ADR-169: a mesma pergunta da ADR-161, com os nomes da tela. O campo no banco continua `trabalho`.
    trabalho = forms.TypedChoiceField(
        label="Tipo",
        choices=[(True, "Trabalho fora"), (False, "Pessoal")],
        coerce=lambda valor: valor in (True, "True"),
        widget=Segmentado(),
        help_text="Trabalho fora conta nas suas horas de trabalho. Pessoal só ocupa o horário.",
        error_messages={"required": "Escolha se é trabalho fora ou pessoal."},
    )

    class Meta:
        model = Compromisso
        fields = ["titulo", "trabalho", "frequencia", "dia_semana", "inicio", "hora", "duracao", "fim"]
        widgets = {
            "titulo": forms.TextInput(attrs={"class": "form-control", "placeholder": "Supervisão do Arthur"}),
            "frequencia": Segmentado(attrs={"data-frequencia": ""}),
            "dia_semana": forms.Select(attrs={"class": "form-select"}),
            "inicio": forms.DateInput(attrs={"class": "form-control", "type": "date"}, format="%Y-%m-%d"),
            "hora": forms.TimeInput(attrs={"class": "form-control", "type": "time"}, format="%H:%M"),
            "duracao": forms.NumberInput(attrs={"class": "form-control", "min": 10, "max": 480, "step": 5}),
            "fim": forms.DateInput(attrs={"class": "form-control", "type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, **kwargs):
        # Seus horários põe este formulário e o do horário livre na mesma página, e os dois têm `inicio` e `fim`: sem
        # um prefixo nos ids, o rótulo "A partir de" apontava para o campo "Das" do outro formulário.
        kwargs.setdefault("auto_id", "id_compromisso_%s")
        super().__init__(*args, **kwargs)
        self.fields["inicio"].initial = timezone.localdate()
        self.fields["dia_semana"].required = False
        self.fields["fim"].required = False
        if self.instance.pk is None and "trabalho" not in (kwargs.get("initial") or {}):
            # O `default=True` do modelo é para o que já existia, não para a tela. Quem vem do "+ Adicionar" já
            # escolheu a categoria no menu (ADR-169), e ela vem marcada.
            self.initial["trabalho"] = None

    def clean(self):
        dados = super().clean()
        if dados.get("frequencia") == Compromisso.Frequencia.UNICO:
            dados["dia_semana"] = None
        elif dados.get("dia_semana") is None:
            self.add_error("dia_semana", "Diga em que dia da semana ele acontece.")
        fim, inicio = dados.get("fim"), dados.get("inicio")
        if fim and inicio and fim < inicio:
            self.add_error("fim", "A data de término não pode ser anterior à de início.")
        return dados


class PausaForm(forms.ModelForm):
    """Férias e folgas (ADR-157): de quando a quando a agenda não prevê nada."""

    class Meta:
        model = Pausa
        fields = ["descricao", "inicio", "fim"]
        widgets = {
            "descricao": forms.TextInput(attrs={"class": "form-control", "placeholder": "Férias"}),
            "inicio": forms.DateInput(attrs={"class": "form-control", "type": "date"}, format="%Y-%m-%d"),
            "fim": forms.DateInput(attrs={"class": "form-control", "type": "date"}, format="%Y-%m-%d"),
        }

    def clean(self):
        dados = super().clean()
        inicio, fim = dados.get("inicio"), dados.get("fim")
        if inicio and fim and fim < inicio:
            self.add_error("fim", "O último dia precisa ser o primeiro ou depois dele.")
        return dados
