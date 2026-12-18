"""Ajuste temporário da mensalidade: quanto o paciente paga nos meses de um período (ADR-157).

O Polaris não decide se a psicóloga recebe nas férias — cada uma combina de um jeito. A tela pergunta, e só quando
a resposta é "não recebo" mostra os meses atingidos, cada um com a conta proporcional já feita e o valor editável.
Volta sozinho: o mês fora do período segue o combinado.
"""

from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from atendimentos.servicos import mensalistas_no_periodo
from core.formatos import reais
from financeiro import servicos
from financeiro.models import AjusteDeMensalidade
from financeiro.views import _origem, _origem_de
from pacientes.models import Caso

RECEBE, NAO_RECEBE = "sim", "nao"


def _data(valor: str | None) -> date | None:
    try:
        return date.fromisoformat(valor or "")
    except ValueError:
        return None


def _ficha(caso: Caso) -> str:
    if caso.individual:
        return reverse("pacientes:detalhe", args=[caso.pacientes.first().pk])
    return reverse("pacientes:caso", args=[caso.pk])


def _campo(mes: date) -> str:
    return f"valor_{mes:%Y-%m}"


def _valor(texto: str) -> Decimal | None:
    """"480", "480,50" ou "1.200,00" — o jeito brasileiro. Com vírgula, o ponto é separador de milhar."""
    texto = (texto or "").strip()
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    try:
        valor = Decimal(texto)
    except InvalidOperation:
        return None
    return valor if valor >= 0 else None


class AjusteTemporario(LoginRequiredMixin, TemplateView):
    template_name = "financeiro/ajuste.html"

    def caso(self) -> Caso:
        return get_object_or_404(Caso.objects.prefetch_related("pacientes", "condicoes", "recorrencias"),
                                 pk=self.kwargs["caso_pk"])

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        caso = self.caso()
        dados = self.request.POST if self.request.method == "POST" else self.request.GET
        de, ate, recebe = _data(dados.get("de")), _data(dados.get("ate")), dados.get("recebe", "")
        erro = ""
        meses = []
        if de and ate and ate < de:
            erro = "O fim do período precisa ser no início ou depois dele."
        elif de and ate and recebe == NAO_RECEBE:
            meses = servicos.meses_do_ajuste(caso, de, ate)
        hoje = timezone.localdate()
        contexto.update(
            caso=caso, de=de, ate=ate, recebe=recebe, erro=kwargs.get("erro") or erro,
            meses=[(m, _campo(m.mes), dados.get(_campo(m.mes), "")) for m in meses],
            pediu_meses=bool(de and ate and recebe == NAO_RECEBE and not erro),
            condicao=caso.condicao_vigente(ate or hoje),
            ajustes=AjusteDeMensalidade.objects.filter(caso=caso, mes_referencia__gte=hoje.replace(day=1)),
            origem=_origem_de(self.request), ficha=_ficha(caso),
        )
        return contexto

    def post(self, request, *args, **kwargs):
        caso = self.caso()
        de, ate = _data(request.POST.get("de")), _data(request.POST.get("ate"))
        if not (de and ate) or ate < de:
            return self.render_to_response(self.get_context_data(erro="Diga o período: de quando a quando."))
        valores = {}
        for mes in servicos.meses_do_ajuste(caso, de, ate):
            valor = _valor(request.POST.get(_campo(mes.mes), ""))
            if valor is None:
                return self.render_to_response(self.get_context_data(
                    erro=f"O valor de {mes.rotulo} precisa ser um número, zero ou mais."))
            valores[mes.mes] = valor
        if not valores:
            messages.info(request, "Nenhum mês desse período é cobrado por mensalidade: não há o que ajustar.")
            return redirect(_origem(request) or _ficha(caso))
        try:
            servicos.gravar_ajuste(caso, de, ate, valores)
        except ValidationError as erro:
            return self.render_to_response(self.get_context_data(erro=erro.messages[0]))
        resumo = "; ".join(f"{servicos._MESES[m.month - 1]}: {reais(v)}" for m, v in valores.items())
        messages.success(request, f"Mensalidade ajustada para {caso} ({resumo}). Depois do período, volta ao combinado.")
        return redirect(_origem(request) or _ficha(caso))


class DesfazerAjuste(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        ajuste = get_object_or_404(AjusteDeMensalidade.objects.select_related("caso"), pk=pk)
        caso = ajuste.caso
        servicos.desfazer_ajuste(ajuste)
        messages.success(request, "O mês voltou ao valor combinado.")
        return redirect(reverse("financeiro:ajuste", args=[caso.pk]))


class SemAjusteNasFerias(LoginRequiredMixin, View):
    """"Sem ajuste" quando já há ajustes gravados nestas férias (ADR-170, revista no mesmo dia).

    A tela pergunta na hora: desfazer os ajustes, e todos ficam no combinado, ou manter, e eles ficam como exceção.
    O botão "Desfazer os ajustes destas férias" usa o mesmo caminho sem marcar nada. Mora no `financeiro` porque
    apaga ajuste, e a tela de férias (`atendimentos`) não pode importar o `financeiro`.
    """

    http_method_names = ["post"]

    def post(self, request, pausa_pk):
        from agenda.models import Pausa

        pausa = get_object_or_404(Pausa, pk=pausa_pk)
        partes = []
        if request.POST.get("ajustes") == "desfazer":
            voltaram = servicos.desfazer_ajustes_das_ferias(pausa.inicio, pausa.fim)
            if voltaram:
                partes.append("1 paciente voltou ao valor combinado" if voltaram == 1
                              else f"{voltaram} pacientes voltaram ao valor combinado")
        if request.POST.get("marcar") == "1":
            # Só o campo: as datas da pausa, que vão para o Google e para a agenda, não mudam.
            Pausa.objects.filter(pk=pausa.pk).update(mensalidade_sem_ajuste=True)
            partes.insert(0, "a mensalidade fica a combinada")
            if request.POST.get("ajustes") == "manter":
                partes.append("quem já tinha valor ajustado continua com ele")
        texto = "; ".join(partes) if partes else "nenhum ajuste a desfazer"
        messages.success(request, f"{pausa}: {texto}.")
        return redirect("atendimentos:ferias")


class AjusteDasFerias(LoginRequiredMixin, TemplateView):
    """"Ajustar todos" (rodada de UX de 2026-12-14): todos os que pagam por mês numa pausa, numa tela só.

    Cada um com os meses atingidos e o valor sugerido já preenchido (a mesma conta do ajuste de um por um), e uma
    caixinha marcada: desmarcar é dizer "deste eu recebo normalmente". Nada é gravado sem o Salvar.
    """

    template_name = "financeiro/ajuste_ferias.html"

    def periodo(self):
        dados = self.request.POST if self.request.method == "POST" else self.request.GET
        de, ate = _data(dados.get("de")), _data(dados.get("ate"))
        return (de, ate) if de and ate and de <= ate else (None, None)

    def linhas(self, de: date, ate: date) -> list:
        linhas = []
        for caso in mensalistas_no_periodo(de, ate):
            meses = servicos.meses_do_ajuste(caso, de, ate)
            if meses:
                linhas.append((caso, meses))
        return linhas

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        de, ate = self.periodo()
        dados = self.request.POST
        marcados = set(dados.getlist("ajustar")) if self.request.method == "POST" else None
        linhas = []
        for caso, meses in (self.linhas(de, ate) if de else []):
            campos = [(m, _campo_do_caso(caso, m.mes), dados.get(_campo_do_caso(caso, m.mes), "")) for m in meses]
            linhas.append((caso, campos, marcados is None or str(caso.pk) in marcados))
        contexto.update(de=de, ate=ate, linhas=linhas, erro=kwargs.get("erro", ""),
                        origem=_origem_de(self.request))
        return contexto

    def post(self, request, *args, **kwargs):
        de, ate = self.periodo()
        if not de:
            return self.render_to_response(self.get_context_data(erro="O período das férias veio errado."))
        marcados = set(request.POST.getlist("ajustar"))
        por_caso = {}
        for caso, meses in self.linhas(de, ate):
            if str(caso.pk) not in marcados:
                continue
            valores = {}
            for mes in meses:
                valor = _valor(request.POST.get(_campo_do_caso(caso, mes.mes), ""))
                if valor is None:
                    return self.render_to_response(self.get_context_data(
                        erro=f"O valor de {mes.rotulo} de {caso} precisa ser um número, zero ou mais."))
                valores[mes.mes] = valor
            por_caso[caso] = valores
        if not por_caso:
            messages.info(request, "Nenhum cadastro marcado: as mensalidades continuam as combinadas.")
            return redirect(_origem(request) or reverse("financeiro:mes"))
        try:
            total = servicos.gravar_ajustes_das_ferias(de, ate, por_caso)
        except ValidationError as erro:
            return self.render_to_response(self.get_context_data(erro=erro.messages[0]))
        messages.success(request, f"Mensalidade ajustada para {total} paciente{'s' if total != 1 else ''} nas férias. "
                                  "Depois do período, volta ao combinado.")
        return redirect(_origem(request) or reverse("financeiro:mes"))


def _campo_do_caso(caso: Caso, mes: date) -> str:
    return f"valor_{caso.pk}_{mes:%Y-%m}"
