"""Entrada e saída do sistema, o quiz de cadastro e o perfil do psicólogo."""

from datetime import timedelta

from django.contrib import messages
from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import LoginView, LogoutView
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponse
from django.shortcuts import redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views import View
from django.views.generic import CreateView, TemplateView, UpdateView

from contas import freio
from contas.boas_vindas import PASSOS as PASSOS_DO_TOUR
from contas.configuracoes import AparenciaForm, DespesasForm, RegimeNovoForm, WhatsappForm
from contas.forms import (ClinicaForm, ComoAtendeForm, CriarContaForm, IdentificacaoForm, LoginForm, PerfilForm,
                          RegimeForm)
from core.escopo import dispensa_escopo
from core.generos import generizar


class Entrar(LoginView):
    """A entrada, com freio contra tentativa de senha em massa (ADR-114).

    A conta travada recebe a **mesma** recusa de quem errou a senha, mais o recado do prazo: dizer "esta conta
    está travada" confirmaria ao atacante que o e-mail existe.
    """

    template_name = "registration/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def _email(self) -> str:
        return self.request.POST.get("username", "")

    travado = False

    def post(self, request, *args, **kwargs):
        if freio.ligado() and freio.travado(request, self._email()):
            self.travado = True
            formulario = self.get_form()
            formulario.is_valid()                      # para a tela desenhar o campo preenchido
            return self.form_invalid(formulario)
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        freio.limpar(self.request, self._email())
        self.request.session["mostrar_abertura"] = True   # E1: a estrela de abertura aparece uma vez, no painel
        return super().form_valid(form)

    def form_invalid(self, form):
        if freio.ligado() and not self.travado:
            freio.registrar_erro(self.request, self._email())
        return super().form_invalid(form)

    def get_context_data(self, **kwargs):
        return super().get_context_data(**kwargs) | {"travado": self.travado, "recado_do_freio": freio.recado()}


@method_decorator(dispensa_escopo, name="dispatch")
class Sair(LogoutView):
    """Sair apaga a linha da sessão, e `hamilton_app` não alcança `django_session` (ADR-046).

    É a única operação de um usuário autenticado que não toca dado de domínio, então ela
    dispensa o escopo e roda sob `hamilton_web`. O raciocínio completo está em `core/escopo.py`.
    """

    next_page = reverse_lazy("contas:entrar")


class GravaSemRepetir:
    """CPF ou e-mail que já é de outra conta vira mensagem no campo, e não erro 500.

    O formulário não tem como conferir antes: sob o escopo do psicólogo, o RLS esconde as outras contas (ADR-046) —
    que é exatamente o que se quer dele. Então quem sabe é a coluna única, e aqui a recusa do banco é traduzida. O
    `atomic` é o ponto de retorno: sem ele, a transação da requisição ficaria inutilizada depois do erro.
    """

    REPETIDOS = {"cpf": "Já existe uma conta com este CPF.", "email": "Já existe uma conta com este e-mail."}

    def form_valid(self, form):
        try:
            with transaction.atomic():
                return super().form_valid(form)
        except IntegrityError as erro:
            for campo, mensagem in self.REPETIDOS.items():
                if campo in str(erro) and campo in form.fields:
                    form.add_error(campo, mensagem)
                    return self.form_invalid(form)
            raise


class Perfil(GravaSemRepetir, LoginRequiredMixin, UpdateView):
    """O psicólogo edita a si mesmo — e só a si mesmo.

    Não há `get_object` filtrando por dono: `request.user` **é** o tenant (ADR-001), e a policy
    de `contas_psicologo` recusaria qualquer outra linha de todo jeito.
    """

    form_class = PerfilForm
    template_name = "contas/perfil.html"
    success_url = reverse_lazy("contas:perfil")

    def get_object(self, queryset=None):
        return self.request.user

    def form_valid(self, form):
        resposta = super().form_valid(form)
        if resposta.status_code == 302:  # gravou; CPF ou e-mail repetido volta para a tela com o erro no campo
            messages.success(self.request, "Perfil atualizado.")
        return resposta


class Configuracoes(LoginRequiredMixin, TemplateView):
    """O que o psicólogo liga, desliga e troca depois do cadastro (ADR-100)."""

    template_name = "contas/configuracoes.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        psicologo = self.request.user
        contexto.setdefault("despesas", DespesasForm(instance=psicologo))
        contexto.setdefault("aparencia", AparenciaForm(instance=psicologo))
        contexto.setdefault("regime", RegimeNovoForm(psicologo=psicologo))
        contexto.setdefault("whatsapp", WhatsappForm(instance=psicologo))
        contexto["mudancas"] = psicologo.mudancas_de_regime.all()
        contexto["boas_vindas"] = PASSOS_DO_TOUR  # "Rever o tutorial" abre o tour por cima desta tela
        return contexto

    def post(self, request, *args, **kwargs):
        if request.POST.get("acao") == "regime":
            return self._trocar_regime(request)
        if request.POST.get("acao") == "aparencia":
            formulario = AparenciaForm(request.POST, instance=request.user)
            if formulario.is_valid():
                formulario.save()
                messages.success(request, "Aparência salva.")
                return redirect("contas:configuracoes")
            return self.render_to_response(self.get_context_data(aparencia=formulario))
        if request.POST.get("acao") == "whatsapp":
            formulario = WhatsappForm(request.POST, instance=request.user)
            if formulario.is_valid():
                formulario.save()
                messages.success(request, "Lembretes por WhatsApp salvos.")
                return redirect("contas:configuracoes")
            return self.render_to_response(self.get_context_data(whatsapp=formulario))
        formulario = DespesasForm(request.POST, instance=request.user)
        if formulario.is_valid():
            formulario.save()
            messages.success(request, "Preferências salvas.")
            return redirect("contas:configuracoes")
        return self.render_to_response(self.get_context_data(despesas=formulario))

    def _trocar_regime(self, request):
        formulario = RegimeNovoForm(request.POST, psicologo=request.user)
        if formulario.is_valid():
            try:
                with transaction.atomic():
                    mudanca = formulario.aplicar()
            except ValidationError as erro:
                formulario.add_error(None, erro.messages[0])
                return self.render_to_response(self.get_context_data(regime=formulario))
            messages.success(request, f"Regime alterado: {mudanca}. O financeiro anterior a essa data não muda.")
            return redirect("contas:configuracoes")
        return self.render_to_response(self.get_context_data(regime=formulario))


# O quiz de cadastro (C-10, ADR-071). Cada passo grava o que coletou: quem larga no meio volta de onde parou,
# e não recomeça. O último marca `quiz_concluido_em`, que é o que libera o resto do sistema.
# ADR-094: a conta nasce só com login e CRP, então o quiz ganhou a pergunta "quem é você" — e a do endereço só
# aparece para quem atende presencialmente.
PASSOS = [
    (IdentificacaoForm, "Quem é você"),
    (RegimeForm, "Pessoa física ou jurídica, e as suas despesas"),
    (ComoAtendeForm, "Sua abordagem e como você atende"),
    (ClinicaForm, "Onde você atende presencialmente"),
]


@method_decorator(dispensa_escopo, name="dispatch")

def _recem_criada(psicologo, agora=None) -> bool:
    """Criada nos últimos minutos — a janela em que um duplo envio ainda é o mesmo gesto (ADR-126)."""
    return (agora or timezone.now()) - psicologo.date_joined <= timedelta(minutes=5)

class CriarConta(CreateView):
    """A porta de entrada (ADR-094): login e CRP. A conta passa a existir, o psicólogo já entra logado e vai
    escolher entre assinar e testar grátis; o quiz vem depois, já dentro do sistema.

    `dispensa_escopo` porque aqui ainda não há psicólogo autenticado de quem derivar o escopo — a criação
    roda sob o papel da web, como o login (ADR-046).
    """

    form_class = CriarContaForm
    template_name = "contas/criar_conta.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("painel")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        resposta = super().form_valid(form)
        login(self.request, self.object)
        return resposta

    def form_invalid(self, form):
        """Resgata o envio repetido (ADR-126).

        Dois cliques no botão criavam a conta no primeiro e devolviam "e-mail já cadastrado" no segundo — que
        chega sem o cookie de sessão do primeiro, e por isso nem o atalho de "já está logado" o alcança. Se a
        senha enviada é a da conta que ocupa aquele e-mail, quem está ali é o dono: em vez de recusar, entra.

        Só vale para conta **recém-criada**: fora dessa janela isto viraria um login sem o freio contra tentativa
        em massa (ADR-114), e o lugar de entrar é a tela de entrar.
        """
        if self._e_o_mesmo_envio(form):
            login(self.request, form.conta_existente())
            messages.info(self.request, "Sua conta já tinha sido criada: o botão foi clicado duas vezes. "
                                        "Você já está dentro.")
            return redirect(self.get_success_url())
        return super().form_invalid(form)

    def _e_o_mesmo_envio(self, form) -> bool:
        """A assinatura exata de um duplo clique: **tudo** igual ao que já foi gravado.

        E-mail, senha e CRP. O CRP entra porque sem ele a regra era larga demais: quem reenviasse com o CRP
        corrigido seria logado na conta antiga, e a correção que ele acabara de digitar sumiria sem aviso. Foi um
        teste de cadastro que mostrou isso — ele reenviava com outro CRP e esperava recusa, e estava certo.
        """
        conta = form.conta_existente()
        if conta is None or not _recem_criada(conta):
            return False
        senha = self.request.POST.get("password1") or ""
        mesmo_crp = ((self.request.POST.get("crp_regiao") or "").strip() == conta.crp_regiao
                     and (self.request.POST.get("crp_numero") or "").strip() == conta.crp_numero)
        return bool(senha) and mesmo_crp and conta.check_password(senha)

    def get_success_url(self):
        # ADR-114: na rodada aberta não há plano para escolher — a conta recém-criada vai direto ao quiz, que é
        # o que o sistema de fato precisa saber para propor as coisas certas.
        if getattr(settings, "ACESSO_LIBERADO", False):
            return reverse("contas:quiz", args=[1])
        return reverse("assinaturas:plano")


class QuizDeCadastro(GravaSemRepetir, LoginRequiredMixin, UpdateView):
    """O que o sistema precisa saber para propor as coisas certas — perguntado na primeira entrada (ADR-094)."""

    template_name = "contas/quiz.html"

    @property
    def passo(self) -> int:
        numero = self.kwargs["passo"]
        if not 1 <= numero <= len(PASSOS):
            raise Http404("Passo inexistente.")
        return numero

    def dispatch(self, request, *args, **kwargs):
        # Ninguém conclui o quiz pulando pergunta pela barra de endereço: sem nome e CPF, o documento sairia em
        # branco; sem abordagem e forma de atendimento, o sistema não sabe o que propor.
        if request.user.is_authenticated:
            pendente = self.primeira_pendente(request.user)
            if pendente is not None and self.passo > pendente:
                return redirect("contas:quiz", passo=pendente)
        return super().dispatch(request, *args, **kwargs)

    @staticmethod
    def primeira_pendente(psicologo) -> int | None:
        if not (psicologo.nome_completo and psicologo.cpf and psicologo.telefone):
            return 1
        if not psicologo.abordagens:
            return 3
        return None

    def get_form_class(self):
        return PASSOS[self.passo - 1][0]

    def get_object(self, queryset=None):
        return self.request.user

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto.update(passo=self.passo, total=len(PASSOS), titulo=PASSOS[self.passo - 1][1],
                        ultimo=self.passo == len(PASSOS), esconder_barra=True)
        return contexto

    def terminou(self) -> bool:
        """A última pergunta é o endereço do presencial — quem atende só online termina uma antes."""
        return self.passo == len(PASSOS) or (self.passo == len(PASSOS) - 1 and not self.object.atende_presencial)

    def form_valid(self, form):
        resposta = super().form_valid(form)
        if resposta.status_code == 302 and self.terminou():
            self.object.quiz_concluido_em = timezone.now()
            self.object.save()
            boas_vindas = generizar(self.request.user, "Bem-vinda ao Polaris", "Bem-vindo ao Polaris",
                                    "Boas-vindas ao Polaris")
            messages.success(self.request, f"Cadastro concluído. {boas_vindas}.")
        return resposta

    def get_success_url(self):
        if self.terminou():
            return reverse("painel")
        return reverse("contas:quiz", args=[self.passo + 1])


class MarcarBoasVindasVistas(LoginRequiredMixin, View):
    """ADR-138: o tour de boas-vindas foi fechado — marca para não aparecer de novo. Só por POST.

    Idempotente: grava a data só na primeira vez. Não é reabrível (decisão do usuário), então não há caminho de
    volta a zero pela tela.
    """

    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        if request.user.boas_vindas_vistas_em is None:
            request.user.boas_vindas_vistas_em = timezone.now()
            request.user.save(update_fields=["boas_vindas_vistas_em"])
        return HttpResponse(status=204)



class TrocarTema(LoginRequiredMixin, View):
    """O tema pelo menu da conta (Etapa 4 da rodada de UX de 2026-12-14). Grava no mesmo campo de Configurações >
    Aparência — uma preferência só. Com JavaScript a tela troca na hora e o pedido só confirma (204); sem ele, o
    formulário volta para a tela de onde veio."""

    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        from django.utils.http import url_has_allowed_host_and_scheme

        tema = request.POST.get("tema", "")
        if tema in dict(request.user.Tema.choices):
            request.user.tema = tema
            request.user.save(update_fields=["tema"])
        if request.headers.get("X-Requested-With") == "fetch":
            return HttpResponse(status=204)
        volta = request.POST.get("volta", "")
        if not url_has_allowed_host_and_scheme(volta, allowed_hosts={request.get_host()}):
            volta = reverse("painel")
        return redirect(volta)
