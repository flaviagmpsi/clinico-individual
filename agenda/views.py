"""A tela de horários: a semana-tipo em lista ou em mapa, os horários livres e os compromissos (ADR-029, ADR-169).

Mora em `agenda` porque só precisa de regra de frequência e de grade — nenhuma consulta. Nenhuma view filtra
por psicólogo: o `TenantManager` faz isso, e um id alheio na URL dá 404.
"""

from datetime import time

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views import View
from django.urls import reverse
from django.views.generic import CreateView, UpdateView


# ADR-161: as horas de trabalho de verdade (semana, mês, próximas semanas) precisam de consulta, e `agenda` não
# conhece consulta. Mesmo encaixe da ADR-095: a tela oferece o lugar, e quem sabe a conta (`indicadores`) se
# registra no `ready()` dele. A seta de dependência continua apontando para cá.
_acrescimos = []


def registrar_nos_horarios(funcao) -> None:
    """`funcao()` devolve um dicionário que entra no contexto das telas de Horários."""
    if funcao not in _acrescimos:
        _acrescimos.append(funcao)


# Os formulários que o "+ Adicionar" abre (ADR-169). "fora" é o compromisso sem categoria escolhida: o clique num
# pedaço livre do mapa abre o formulário com o horário, e a categoria fica para ela responder (ADR-161).
ABERTURAS = ("livre", "trabalho", "pessoal", "fora")


def contexto_dos_horarios(abrir: str = "", pedido=None) -> dict:
    """O que as telas de Horários mostram: a semana-tipo (lista e mapa), os únicos e os números.

    `abrir` diz qual formulário vem aberto: eles ficam recolhidos e só abrem pedidos — pelo "+ Adicionar", pelo
    clique num bloco, ou quando voltam com erro para corrigir. `pedido` traz a visão e o filtro da URL, como a Agenda.
    O Google é lido **uma vez** (quatro semanas): dali saem os fixos da semana-tipo e os únicos.
    """
    pedido = pedido or {}
    visao = pedido.get("visao") if pedido.get("visao") in VISOES else "lista"
    filtro = pedido.get("filtro") if pedido.get("filtro") in dict(FILTROS) else "tudo"
    leitura = google_leitura.ler_semanas_da_semana_tipo()
    trabalho = google_leitura.chaves_de_trabalho() if leitura.ligado else set()
    fixos = google_leitura.fixos_de(leitura, trabalho)
    mapa = mapa_da_semana(do_google=fixos)
    semana = semana_em_lista(mapa, fixos, google_leitura.unicos_de(leitura, fixos), trabalho)
    contexto = {"mapa": mapa, "grade": grade_da_semana(mapa), "abrir": abrir, "visao": visao, "filtro": filtro,
                "filtros": [(chave, nome, semana.contagem[chave]) for chave, nome in FILTROS],
                "semana": semana.filtrada(filtro), "nome_do_filtro": dict(FILTROS)[filtro], "recado_google": leitura.recado}
    for funcao in _acrescimos:
        contexto.update(funcao())
    return contexto


def _do_pedido(dados, **campos) -> dict:
    """Os valores do clique na grade (`?dia=2&hora=10:00…`), conferidos: o que não serve é ignorado, nunca erro."""
    inicial = {}
    for campo, chave in campos.items():
        valor = dados.get(chave, "")
        try:
            if campo == "dia_semana":
                numero = int(valor)
                if 0 <= numero <= 6:
                    inicial[campo] = numero
            elif campo == "duracao":
                minutos = int(valor)
                if 10 <= minutos <= 480:
                    inicial[campo] = minutos
            else:
                inicial[campo] = time.fromisoformat(valor)
        except ValueError:
            continue
    return inicial

from agenda import google_leitura
from agenda.forms import CompromissoForm, HorarioDisponivelForm
from agenda.grade import grade_da_semana, mapa_da_semana
from agenda.models import Compromisso, HorarioDisponivel
from agenda.semana_tipo import FILTROS, semana_em_lista

VISOES = ("lista", "mapa")


class Horarios(LoginRequiredMixin, CreateView):
    """O mapa da semana e, ao lado, o formulário de bloco novo — na mesma tela, para ver o efeito na hora."""

    model = HorarioDisponivel
    form_class = HorarioDisponivelForm
    template_name = "agenda/horarios.html"
    success_url = reverse_lazy("agenda:horarios")

    def get_initial(self):
        """Clicar numa hora vazia da grade traz o dia e a hora para o "+ Horário livre"."""
        inicial = super().get_initial()
        if self.request.GET.get("abrir") == "livre":
            inicial.update(_do_pedido(self.request.GET, dia_semana="dia", inicio="inicio", fim="fim"))
        return inicial

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        pedido = self.request.GET.get("abrir", "")
        abrir = "livre" if contexto["form"].errors else pedido if pedido in ABERTURAS else ""
        inicial = (_do_pedido(self.request.GET, dia_semana="dia", hora="hora", duracao="duracao")
                   if abrir == "fora" else {})
        if inicial:
            inicial["frequencia"] = Compromisso.Frequencia.SEMANAL
        if abrir in ("trabalho", "pessoal"):
            # A escolha no "+ Adicionar" já é a resposta dela à categoria (ADR-169, revisa a ADR-161).
            inicial["trabalho"] = abrir == "trabalho"
        contexto.update(contexto_dos_horarios(abrir, self.request.GET), compromisso=CompromissoForm(initial=inicial))
        return contexto

    def form_valid(self, form):
        resposta = super().form_valid(form)
        messages.success(self.request, f"Horário livre adicionado: {self.object}.")
        return resposta


class EditarHorario(LoginRequiredMixin, UpdateView):
    """Clicar num horário livre da lista edita o horário declarado inteiro (ADR-169). Nada além do que já se
    digitava: dia, início e fim; a sobreposição com outro horário livre continua recusada no modelo."""

    model = HorarioDisponivel
    form_class = HorarioDisponivelForm
    template_name = "agenda/horarios.html"
    success_url = reverse_lazy("agenda:horarios")

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto.update(contexto_dos_horarios("livre", self.request.GET), compromisso=CompromissoForm(),
                        editando_horario=self.object,
                        acao_horario=reverse("agenda:editar", args=[self.object.pk]))
        return contexto

    def form_valid(self, form):
        resposta = super().form_valid(form)
        messages.success(self.request, f"Horário livre atualizado: {self.object}.")
        return resposta


class ExcluirHorario(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        bloco = get_object_or_404(HorarioDisponivel, pk=pk)
        descricao = str(bloco)
        bloco.delete()
        messages.success(request, f"Horário livre apagado: {descricao}.")
        return redirect("agenda:horarios")


class NovoCompromisso(LoginRequiredMixin, CreateView):
    """Compromisso fora da clínica — mora na tela de Horários, a pedido do usuário (ADR-122).

    Em `agenda` e não em `atendimentos` porque ele não é atendimento: é tempo ocupado, e nenhum app clínico
    precisa saber que ele existe.
    """

    model = Compromisso
    form_class = CompromissoForm
    template_name = "agenda/horarios.html"
    success_url = reverse_lazy("agenda:horarios")

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto.update(contexto_dos_horarios("fora", self.request.GET), compromisso=contexto.pop("form"))
        contexto.setdefault("form", HorarioDisponivelForm())
        return contexto

    def form_valid(self, form):
        resposta = super().form_valid(form)
        messages.success(self.request, f"Compromisso adicionado: {self.object.titulo}.")
        return resposta


class CategoriaDoGoogle(LoginRequiredMixin, View):
    """Marca um compromisso do Google como trabalho fora, ou o devolve a pessoal (ADR-169).

    É a única coisa que se muda no Polaris sobre o que vem do Google: o resto se edita lá. Guarda só o código do
    evento; volta para a mesma visão e o mesmo filtro.
    """

    http_method_names = ["post"]

    def post(self, request):
        chave = request.POST.get("chave", "").strip()
        if not chave or len(chave) > 1024:
            messages.error(request, "Não foi possível mudar este compromisso do Google. Recarregue a página e tente de novo.")
        else:
            trabalho = request.POST.get("trabalho") == "True"
            google_leitura.marcar_trabalho(chave, trabalho)
            messages.success(request, "Este compromisso do Google agora conta como trabalho fora." if trabalho
                             else "Este compromisso do Google agora é pessoal e não conta nas horas.")
        volta = {campo: request.POST.get(campo, "") for campo in ("visao", "filtro")}
        consulta = "&".join(f"{campo}={valor}" for campo, valor in volta.items()
                            if valor in VISOES or valor in dict(FILTROS))
        return redirect(reverse("agenda:horarios") + (f"?{consulta}" if consulta else ""))


class ExcluirCompromisso(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        compromisso = get_object_or_404(Compromisso, pk=pk)
        titulo = compromisso.titulo
        compromisso.delete()
        messages.success(request, f"Compromisso removido: {titulo}.")
        return redirect("agenda:horarios")


class EditarCompromisso(LoginRequiredMixin, UpdateView):
    """O mesmo formulário, na mesma tela, preenchido com o que já existe.

    Editar e não versionar, ao contrário da frequência do paciente (ADR-022): aquela explica o passado — uma
    sessão de março precisa da regra que valia em março. Esta é um lembrete visual do próprio psicólogo, e
    guardar o histórico de uma supervisão que mudou de horário não serviria a ninguém.
    """

    model = Compromisso
    form_class = CompromissoForm
    template_name = "agenda/horarios.html"
    success_url = reverse_lazy("agenda:horarios")

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto.update(contexto_dos_horarios("fora", self.request.GET), compromisso=contexto.pop("form"),
                        editando=self.object,
                        acao_compromisso=reverse("agenda:compromisso_editar", args=[self.object.pk]))
        contexto.setdefault("form", HorarioDisponivelForm())
        return contexto

    def form_valid(self, form):
        resposta = super().form_valid(form)
        messages.success(self.request, f"Compromisso atualizado: {self.object.titulo}.")
        return resposta
