"""O bloco "Horário de atendimento" da tela "Novo paciente" (ADR-095).

Decisão do usuário: o psicólogo cadastra os horários livres dele na aba Horários e, ao cadastrar o paciente,
**preenche um deles** com o horário desse paciente — ou informa um horário novo, que não estava entre os livres.
Sem isso o paciente nascia sem frequência e não aparecia na agenda.

**Dia da semana e horário ficam sempre à vista** (rodada 61): a primeira versão os escondia até se marcar a
frequência, e o usuário abriu a tela e não os encontrou. Os horários livres são atalhos que preenchem os dois campos.

Nada aqui é regra nova de agenda: o que se grava é a mesma frequência de sempre (`servicos.definir_frequencia`),
com a mesma checagem de colisão. Muda só **onde** se pergunta.
"""

from datetime import timedelta

from django import forms

from core.formularios import Segmentado, SelecioneNoVazio
from django.contrib import messages
from django.utils import timezone

from agenda import google_leitura
from agenda.grade import vagas_da_semana
from agenda.models import Recorrencia
from atendimentos import servicos
from core.generos import generizar

_TEXTO = {"class": "form-control"}
_SELECT = {"class": "form-select"}


class HorarioDoPacienteForm(SelecioneNoVazio, forms.Form):
    """Dia da semana e horário são **os campos** — sempre à vista. Os horários livres da tela são atalhos que os
    preenchem; quem digita um horário que não estava entre os livres está informando "outro horário", e é só isso.
    """

    frequencia = forms.ChoiceField(
        label="Com que frequência",
        choices=[(Recorrencia.Frequencia.SEMANAL, "Toda semana"),
                 (Recorrencia.Frequencia.QUINZENAL, "A cada duas semanas"),
                 (servicos.AVULSO, "Sem horário fixo — marco cada sessão à parte")],
        widget=forms.RadioSelect(attrs={"class": "form-check-input"}),
        error_messages={"required": "Escolha a frequência ou marque sem horário fixo."})
    dia_semana = forms.TypedChoiceField(
        label="Dia da semana", choices=[("", "Escolha")] + list(Recorrencia.DiaSemana.choices),
        coerce=int, empty_value=None, required=False, widget=forms.Select(attrs=_SELECT))
    hora = forms.TimeField(
        label="Horário", required=False, widget=forms.TimeInput(attrs={**_TEXTO, "type": "time"}, format="%H:%M"))
    semanas_do_mes = forms.ChoiceField(
        label="Semanas do mês", choices=Recorrencia.SemanasDoMes.choices,
        required=False, widget=Segmentado())

    def clean(self):
        dados = super().clean()
        if dados.get("frequencia") in (None, servicos.AVULSO):
            return dados
        if dados.get("dia_semana") is None:
            self.add_error("dia_semana", "Informe o dia da semana do atendimento.")
        if not dados.get("hora") and "hora" not in self.errors:
            self.add_error("hora", "Informe o horário do atendimento.")
        if dados.get("frequencia") == Recorrencia.Frequencia.QUINZENAL and not dados.get("semanas_do_mes"):
            self.add_error("semanas_do_mes", "Na quinzenal, escolha em quais duas semanas do mês.")
        return dados


class BlocoDeHorario:
    """O encaixe pedido por `pacientes.cadastro`."""

    template = "atendimentos/_horario_no_cadastro.html"

    def __init__(self, request, dados=None):
        self.request = request
        self.duracao = request.user.duracao_sessao
        self.dias = vagas_da_semana(self.duracao)
        self.form = HorarioDoPacienteForm(dados, prefix="horario")

    def is_valid(self) -> bool:
        return self.form.is_valid()

    def recusar(self, mensagem: str) -> None:
        self.form.add_error(None, mensagem)

    def salvar(self, paciente, caso) -> None:
        dados = self.form.cleaned_data
        if dados["frequencia"] == servicos.AVULSO:
            cada_sessao = generizar(paciente, "cada sessão dela", "cada sessão dele", "cada sessão")
            messages.info(self.request, f"{paciente.nome} ficou sem horário fixo, então não aparece na agenda "
                                        f"por frequência. Marque {cada_sessao} em “Nova sessão”.")
            return
        hoje = timezone.localdate()
        primeira = paciente.data_primeira_sessao
        # A regra começa **hoje**, para as sessões aparecerem já no painel e na agenda. A "data da primeira sessão"
        # só adia o começo quando é exceção de verdade — cai num dia da semana diferente do fixo (ADR-120,
        # "começamos nesta sexta, depois é toda terça"). Caindo no mesmo dia (ou vazia), a cadência semanal já a
        # prevê, e adiar a regra para uma data futura só escondia o paciente do painel até lá — era a queixa de
        # "cadastrei o horário e o painel ficou sem sessão, só aparecia depois de recadastrar".
        excecao_de_dia = bool(primeira and primeira >= hoje and primeira.weekday() != dados["dia_semana"])
        regra = servicos.definir_frequencia(
            caso, frequencia=dados["frequencia"], dia_semana=dados["dia_semana"], hora=dados["hora"],
            a_partir_de=primeira if excecao_de_dia else hoje, hoje=hoje,
            primeira_sessao=primeira if excecao_de_dia else None,
            semanas_do_mes=dados.get("semanas_do_mes", ""))
        self._dizer_quando_comeca(paciente, regra)
        self._avisar_do_google(paciente, regra)

    def _avisar_do_google(self, paciente, regra) -> None:
        """ADR-160: aqui o horário já foi gravado junto com o cadastro, então o conflito vira aviso, não pergunta.

        O recado **não traz o título** do compromisso: a mensagem passa pela sessão do Django, que mora no banco, e o
        título do Google nunca é gravado. A agenda mostra os dois lados marcados, com o título, lido na hora.
        """
        inicio = regra.inicio
        fim = inicio + timedelta(weeks=google_leitura.SEMANAS_DO_CONFLITO)
        horarios = [(servicos.momento(dia, regra.hora), regra.duracao) for dia in regra.ocorrencias(inicio, fim)]
        conflitos = google_leitura.conferir(horarios).conflitos
        if conflitos:
            datas = sorted({timezone.localtime(c.sessao).date() for c in conflitos})
            messages.warning(self.request, (
                f"O horário de {paciente.nome} bate com um compromisso do seu Google Agenda em {len(datas)} das "
                f"próximas {google_leitura.SEMANAS_DO_CONFLITO} semanas (a primeira em {datas[0]:%d/%m}). Na agenda os "
                "dois aparecem marcados como conflito: mude a frequência aqui ou tire o outro no Google."))

    def _dizer_quando_comeca(self, paciente, regra) -> None:
        """Diz a data da **primeira** sessão prevista — rodada 80.

        A regra vale de hoje em diante, então o dia da semana que já passou nesta semana só volta na próxima. Era
        a origem da queixa "cadastrei e a agenda ficou vazia": a sessão existia, só não naquela janela. Dizer a
        data aqui fecha a dúvida no instante em que ela nasce, em vez de deixar o psicólogo procurar.
        """
        if regra is None:
            return
        primeira = regra.primeira_sessao_em or regra.primeira_ocorrencia
        dia_da_semana = Recorrencia.DiaSemana(primeira.weekday()).label.lower()
        recado = (f"Primeira sessão de {paciente.nome} na agenda: {primeira:%d/%m} ({dia_da_semana}), "
                  f"{regra.hora:%H:%M}.")
        if regra.primeira_sessao_em is not None:
            # Dizer que a exceção foi entendida, e que o fixo continua valendo: sem isto, quem informou uma data
            # fora do dia escolhido fica sem saber se o sistema guardou uma coisa ou as duas (ADR-120).
            recado += (f" Dali em diante, toda {Recorrencia.DiaSemana(regra.dia_semana).label.lower()} "
                       f"às {regra.hora:%H:%M}.")
        messages.info(self.request, recado)
