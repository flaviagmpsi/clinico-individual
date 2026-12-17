"""As telas do Consultor: a página da psicóloga (fatia 2) e a curadoria do acervo (fatia 1).

A curadoria (ADR-149, item 3) é tela da equipe do Polaris: a superusuária e a curadora do Consultor (ADR-164). Quem
não é da curadoria recebe 404, e não 403 — a psicóloga não precisa saber que ela existe. A trava de verdade está no
banco (RLS das migrações 0003 e 0017); esta é a da porta.
"""

import hmac
import logging
from collections import OrderedDict

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.db.models import Count, Max
from django.http import Http404, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.views.generic import TemplateView

from consultor import busca, cnes, curadoria, ia, regras, respostas, trilhas, vigia
from consultor.forms import AssuntoForm, DocumentoForm, OrientacoesForm, RevogarForm
from consultor.models import Assunto, Conversa, Documento, ImportacaoDoCnes, OrientacoesDaCuradoria, Pergunta
from core import db as core_db

_log = logging.getLogger(__name__)


class SoCuradoria(LoginRequiredMixin):
    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not curadoria.pode_curar(request.user):
            raise Http404
        return super().dispatch(request, *args, **kwargs)


class Acervo(SoCuradoria, TemplateView):
    template_name = "consultor/acervo.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        documentos = Documento.objects.select_related("area")
        situacao = self.request.GET.get("situacao", "")
        if situacao in Documento.Situacao.values:
            documentos = documentos.filter(situacao=situacao)
        contexto.update(documentos=documentos, situacao=situacao, situacoes=Documento.Situacao.choices)
        # Fatia 4: a fila do vigia e como ele está.
        andamento = ImportacaoDoCnes.objects.filter(concluida_em__isnull=True).order_by("-competencia").first()
        vigente = cnes.competencia_vigente()
        contexto.update(
            fila=list(vigia.fila_a_revisar()), hoje=timezone.localdate(),
            ultima_conferencia=Documento.objects.aggregate(m=Max("fonte_conferida_em"))["m"],
            fontes_com_erro=Documento.objects.exclude(fonte_erro="").count(),
            cnes_vigente=cnes.rotulo_da_competencia(vigente) if vigente else "",
            cnes_andamento=(f"importando {cnes.rotulo_da_competencia(andamento.competencia)}: "
                            f"{len(andamento.ufs_feitas)} de {len(cnes.UFS)} estados") if andamento else "")
        return contexto


class NovoDocumento(SoCuradoria, TemplateView):
    template_name = "consultor/documento_form.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto.setdefault("form", DocumentoForm())
        return contexto

    def post(self, request):
        form = DocumentoForm(request.POST, request.FILES)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))
        documento = form.save()
        quantos = curadoria.recortar(documento)
        messages.success(request, f"Rascunho criado com {quantos} trechos. Confira o corte antes de publicar.")
        return redirect("consultor:documento", pk=documento.pk)


class EditarDocumento(SoCuradoria, TemplateView):
    template_name = "consultor/documento_form.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        documento = get_object_or_404(Documento, pk=self.kwargs["pk"])
        contexto.setdefault("form", DocumentoForm(instance=documento))
        contexto["documento"] = documento
        return contexto

    def post(self, request, pk):
        documento = get_object_or_404(Documento, pk=pk)
        texto_antes = documento.texto
        form = DocumentoForm(request.POST, request.FILES, instance=documento)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))
        documento = form.save()
        if documento.texto != texto_antes:
            quantos = curadoria.recortar(documento)
            messages.info(request, f"O texto mudou: {quantos} trechos novos, e o documento voltou a rascunho.")
            if documento.regra_da_curadoria and (recado := regras.conferir_conflitos(documento)):
                messages.warning(request, recado)
        else:
            messages.success(request, "Dados do documento salvos.")
        return redirect("consultor:documento", pk=documento.pk)


class DetalheDoDocumento(SoCuradoria, TemplateView):
    template_name = "consultor/documento.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        documento = get_object_or_404(Documento, pk=self.kwargs["pk"])
        contexto.update(documento=documento, trechos=documento.trechos.all(),
                        revogar_form=RevogarForm(initial={"revogado_por": documento.revogado_por_id}))
        return contexto


class AcaoNoDocumento(SoCuradoria, View):
    """Publicar, despublicar, cortar de novo, revogar. Um POST só, para não haver ação por GET."""

    def post(self, request, pk):
        documento = get_object_or_404(Documento, pk=pk)
        acao = request.POST.get("acao")
        if acao == "publicar":
            try:
                recado = curadoria.publicar(documento, por=request.user)
            except curadoria.NaoPublicavel as erro:
                messages.error(request, str(erro))
            else:
                messages.success(request, "Publicado: já aparece nas buscas.")
                if recado:
                    messages.warning(request, recado)
        elif acao == "despublicar":
            curadoria.despublicar(documento)
            messages.info(request, "Voltou a rascunho: saiu das buscas.")
        elif acao == "recortar":
            quantos = curadoria.recortar(documento)
            messages.info(request, f"Cortado de novo em {quantos} trechos.")
        elif acao == "revogar":
            form = RevogarForm(request.POST)
            if form.is_valid():
                curadoria.revogar(documento, em=form.cleaned_data["revogado_em"],
                                  por=form.cleaned_data["revogado_por"])
                messages.info(request, "Marcado como revogado: continua no acervo, fora das respostas sobre a regra atual.")
            else:
                messages.error(request, "Informe a data da revogação.")
        elif acao == "conferido":
            vigia.conferido_sem_mudanca(documento)
            messages.success(request, "Conferido: o selo \"em revisão\" saiu.")
            return redirect("consultor:acervo")
        elif acao == "desfazer_revogacao":
            curadoria.revogar(documento, em=None, por=None)
            messages.info(request, "A revogação foi desfeita.")
        return redirect("consultor:documento", pk=documento.pk)


class BuscarNoAcervo(SoCuradoria, TemplateView):
    """Para a curadoria experimentar a busca antes de existir a tela de perguntas da psicóloga."""

    template_name = "consultor/buscar.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        pergunta = self.request.GET.get("q", "").strip()
        incluir_revogados = self.request.GET.get("revogados") == "1"
        contexto.update(pergunta=pergunta, incluir_revogados=incluir_revogados,
                        busca=busca.buscar(pergunta, incluir_revogados=incluir_revogados) if pergunta else None)
        return contexto


class Orientacoes(SoCuradoria, TemplateView):
    """O jeito de responder que a curadora escreve (ADR-162, item 5). Cada gravação é uma versão nova."""

    template_name = "consultor/orientacoes.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto.setdefault("form", OrientacoesForm(initial={"texto": OrientacoesDaCuradoria.vigente()}))
        contexto["versoes"] = OrientacoesDaCuradoria.objects.select_related("criado_por")[:20]
        return contexto

    def post(self, request):
        if request.POST.get("restaurar", "").isdigit():
            texto = get_object_or_404(OrientacoesDaCuradoria, pk=request.POST["restaurar"]).texto
        else:
            form = OrientacoesForm(request.POST)
            if not form.is_valid():
                return self.render_to_response(self.get_context_data(form=form))
            texto = form.cleaned_data["texto"]
        if texto.strip() == OrientacoesDaCuradoria.vigente():
            messages.info(request, "Nada mudou: a versão vigente continua a mesma.")
        else:
            OrientacoesDaCuradoria.objects.create(texto=texto.strip(), criado_por=request.user)
            messages.success(request, "Nova versão salva: vale a partir da próxima pergunta.")
        return redirect("consultor:orientacoes")


class Assuntos(SoCuradoria, TemplateView):
    """As categorias do acervo, que a curadora cria (ADR-162, fatia 5). `?editar=<código>` abre um para editar."""

    template_name = "consultor/assuntos.html"

    def _assunto(self, codigo):
        return get_object_or_404(Assunto, codigo=codigo) if codigo else None

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        editando = self._assunto(self.request.GET.get("editar"))
        contexto.setdefault("form", AssuntoForm(instance=editando))
        contexto.update(editando=editando, assuntos=Assunto.objects.annotate(quantos=Count("documentos")).order_by("nome"))
        return contexto

    def post(self, request):
        editando = self._assunto(request.POST.get("codigo"))
        form = AssuntoForm(request.POST, instance=editando)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form, editando=editando))
        assunto = form.save()
        messages.success(request, f"Assunto “{assunto.nome}” salvo.")
        return redirect("consultor:assuntos")


class ConversarComOConsultor(SoCuradoria, TemplateView):
    """O chat da curadora (ADR-162): pergunta como uma psicóloga, ou dita uma regra nova que vira rascunho.

    A conversa fica na sessão, só as últimas trocas: o que importa guardar — a regra — vira documento do acervo.
    """

    template_name = "consultor/conversar.html"
    CHAVE = "conversa_da_curadoria"
    TROCAS_GUARDADAS = 6

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto["trocas"] = self.request.session.get(self.CHAVE, [])
        return contexto

    def post(self, request):
        if request.POST.get("limpar"):
            request.session.pop(self.CHAVE, None)
            return redirect("consultor:conversar")
        texto = " ".join(request.POST.get("texto", "").split())
        if not texto:
            messages.error(request, "Escreva a pergunta ou a regra antes de enviar.")
            return redirect("consultor:conversar")
        # A curadora também atende: nome de paciente sai antes de ir à IA e à sessão, como na pergunta da psicóloga.
        texto, _ = respostas.tirar_nomes(texto, respostas.nomes_da_conta())
        trocas = request.session.get(self.CHAVE, [])
        intencao = regras.entender(texto, forcar_regra=bool(request.POST.get("e_regra")))
        troca = {"texto": texto}
        if intencao.e_regra:
            try:
                documento, recado = regras.criar_rascunho(texto, intencao.rota, por=request.user)
            except (ia.IAIndisponivel, regras.RegraIlegivel):
                troca["erro"] = ("Não foi possível escrever a regra agora. Tente de novo em instantes, ou crie o "
                                 "documento à mão em Documentos.")
            else:
                troca.update(documento_id=documento.pk, citacao=documento.citacao, conflitos=documento.conflitos,
                             aviso=recado)
        else:
            historico = [(t["texto"], t.get("resposta", "")) for t in trocas if "encontrou" in t][-3:]
            redacao = respostas.redigir(texto, historico, intencao.rota)
            troca.update(encontrou=redacao.encontrou, resposta=redacao.resposta, fontes=redacao.fontes,
                         a_quem=redacao.a_quem_perguntar, aviso=redacao.aviso)
        request.session[self.CHAVE] = (trocas + [troca])[-self.TROCAS_GUARDADAS:]
        return redirect("consultor:conversar")


# --- A página do Consultor (fatia 2): o que a psicóloga usa ---------------------------------------------------------
# Decisões de 2026-12-02: botão no topo que leva a esta página; na tela só o campo e dois links; o resto (o que ele
# sabe responder, exemplos, conversas) fica a um clique. Tudo aqui é da conta logada — o `TenantManager` e o RLS da
# migração 0005 garantem que uma conta nunca vê a conversa de outra.


TAMANHO_MAXIMO_DA_PERGUNTA = 1000

EXEMPLOS = [
    "Posso divulgar o preço da sessão no Instagram?",
    "O que pode constar numa declaração de comparecimento?",
    "Preciso de autorização dos responsáveis para atender um adolescente?",
    "Ainda preciso do cadastro e-Psi para atender on-line?",
    "Quando vale a pena abrir um CNPJ?",
    "O que posso lançar no livro-caixa?",
]


def temas_do_acervo() -> "OrderedDict[str, list[str]]":
    """O que o Consultor sabe responder, tirado do acervo publicado — cresce sozinho quando a curadoria publica."""
    temas: OrderedDict[str, list[str]] = OrderedDict()
    contagens: dict[tuple[str, str], int] = {}
    publicados = Documento.objects.filter(situacao=Documento.Situacao.PUBLICADO, revogado_em__isnull=True)
    for documento in publicados.select_related("area").order_by("area__nome", "citacao"):
        area = documento.area.nome
        temas.setdefault(area, [])
        if documento.tipo in (Documento.Tipo.MATERIAL, Documento.Tipo.FICHA):
            # O título inteiro de cada trilha e de cada ficha enchia o quadro (visto na tela): entram como contagem.
            chave = (area, documento.tipo)
            contagens[chave] = contagens.get(chave, 0) + 1
        else:
            temas[area].append(documento.citacao)
    for (area, tipo), quantas in contagens.items():
        plural = "s" if quantas > 1 else ""
        nome = f"trilha{plural} de aprendizado" if tipo == Documento.Tipo.MATERIAL else f"ficha{plural} de leitura"
        temas[area].append(f"{quantas} {nome}")
    return temas


class _PaginaDoConsultor(LoginRequiredMixin, TemplateView):
    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        # "Pergunte sobre esta lição" chega com o começo da pergunta na URL; ela completa e envia.
        pergunta_inicial = self.request.GET.get("pergunta", "")[:300]
        contexto.update(exemplos=EXEMPLOS, temas=temas_do_acervo(), restam=respostas.restam_no_mes(),
                        teto=respostas.teto_do_mes(), tamanho_maximo=TAMANHO_MAXIMO_DA_PERGUNTA,
                        pergunta_inicial=pergunta_inicial, pode_curar=curadoria.pode_curar(self.request.user))
        return contexto


class Consultor(_PaginaDoConsultor):
    template_name = "consultor/consultor.html"


class VerConversa(_PaginaDoConsultor):
    template_name = "consultor/conversa.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        conversa = get_object_or_404(Conversa, pk=self.kwargs["pk"])
        contexto.update(conversa=conversa, perguntas=conversa.perguntas.all())
        return contexto


def _e_do_chat(request) -> bool:
    """A página manda a pergunta por fetch (`_chat.html`) e quer JSON; sem JavaScript, é formulário comum."""
    return request.headers.get("X-Requested-With") == "fetch"


def _bloco_da_pergunta(request, pergunta) -> str:
    return render_to_string("consultor/_pergunta.html", {"p": pergunta}, request=request)


class Perguntar(LoginRequiredMixin, View):
    """Recebe a pergunta. No chat devolve o bloco da resposta em JSON; sem JavaScript, volta para a conversa."""

    def post(self, request):
        chat = _e_do_chat(request)
        texto = " ".join(request.POST.get("texto", "").split())
        conversa = None
        if request.POST.get("conversa"):
            conversa = get_object_or_404(Conversa, pk=request.POST["conversa"])
        voltar = redirect("consultor:conversa", pk=conversa.pk) if conversa else redirect("consultor:inicio")

        def recado(nivel, texto_do_recado):
            if chat:
                return JsonResponse({"erro": texto_do_recado})
            getattr(messages, nivel)(request, texto_do_recado)
            return voltar

        if not texto:
            return recado("error", "Escreva a sua dúvida antes de perguntar.")
        if len(texto) > TAMANHO_MAXIMO_DA_PERGUNTA:
            return recado("error", f"A pergunta passou de {TAMANHO_MAXIMO_DA_PERGUNTA} caracteres. "
                                   "Encurte e pergunte de novo.")
        try:
            # Ponto de salvamento próprio: uma falha aqui dentro não pode estragar a transação da requisição.
            with transaction.atomic():
                pergunta = respostas.perguntar(texto, conversa=conversa)
        except respostas.TetoAtingido:
            return recado("warning", f"Você já fez as {respostas.teto_do_mes()} perguntas deste mês. "
                                     "O Consultor volta no dia 1º.")
        except Exception:
            # Nada de página quebrada (a Flávia viu o site "bugar" numa pergunta, 2026-12-02): recado na conversa
            # e o erro no registro do servidor, com marcador para achar.
            _log.exception("CONSULTOR_PERGUNTA_FALHOU")
            return recado("error", "Não foi possível responder agora. Tente de novo em instantes; se continuar, "
                                   "avise a equipe do Polaris.")
        if chat:
            return JsonResponse({"html": _bloco_da_pergunta(request, pergunta), "conversa": pergunta.conversa_id,
                                 "url": reverse("consultor:conversa", args=[pergunta.conversa_id])})
        resposta = redirect("consultor:conversa", pk=pergunta.conversa_id)
        resposta["Location"] += f"#p{pergunta.pk}"
        return resposta


class Conversas(LoginRequiredMixin, TemplateView):
    template_name = "consultor/conversas.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto["conversas"] = Conversa.objects.all()
        return contexto


class ApagarConversa(LoginRequiredMixin, View):
    def post(self, request, pk):
        get_object_or_404(Conversa, pk=pk).delete()
        messages.success(request, "Conversa apagada.")
        return redirect("consultor:conversas")


class AvaliarPergunta(LoginRequiredMixin, View):
    """👍/👎: clicar de novo no mesmo desfaz. Serve para a curadoria ver onde o acervo falha."""

    def post(self, request, pk):
        pergunta = get_object_or_404(Pergunta, pk=pk)
        try:
            valor = int(request.POST.get("valor", ""))
        except ValueError:
            valor = None
        if valor in Pergunta.Avaliacao.values:
            pergunta.avaliacao = None if pergunta.avaliacao == valor else valor
            pergunta.save(update_fields=["avaliacao", "atualizado_em"])
        if _e_do_chat(request):
            return JsonResponse({"html": _bloco_da_pergunta(request, pergunta)})
        resposta = redirect("consultor:conversa", pk=pergunta.conversa_id)
        resposta["Location"] += f"#p{pergunta.pk}"
        return resposta


# --- As trilhas como lições (fatia 3, ADR-150) -----------------------------------------------------------------------
# Conteúdo para ler no ritmo da psicóloga. "Onde você parou" é só para ela continuar; nada aqui avisa nem lembra
# (o Consultor é banco de conhecimento, decisão de 2026-12-02).

class Trilhas(LoginRequiredMixin, TemplateView):
    template_name = "consultor/trilhas.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        itens = []
        for trilha in trilhas.publicadas():
            todas = trilhas.licoes(trilha)
            ja_lidas = trilhas.lidas(trilha)
            itens.append({"trilha": trilha, "total": len(todas),
                          "lidas": sum(1 for licao in todas if licao.titulo in ja_lidas)})
        contexto["itens"] = itens
        return contexto


def _trilha_e_licoes(pk):
    trilha = get_object_or_404(trilhas.publicadas(), pk=pk)
    return trilha, trilhas.licoes(trilha)


class Trilha(LoginRequiredMixin, TemplateView):
    """O sumário da trilha: as lições, as que já foram lidas e por onde continuar."""

    template_name = "consultor/trilha.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        trilha, todas = _trilha_e_licoes(self.kwargs["pk"])
        ja_lidas = trilhas.lidas(trilha)
        contexto.update(trilha=trilha, licoes=todas, ja_lidas=ja_lidas,
                        quantas_lidas=sum(1 for licao in todas if licao.titulo in ja_lidas),
                        continuar=trilhas.proxima_para_ler(todas, ja_lidas))
        return contexto


class Licao(LoginRequiredMixin, TemplateView):
    template_name = "consultor/licao.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        trilha, todas = _trilha_e_licoes(self.kwargs["pk"])
        numero = self.kwargs["numero"]
        if not 1 <= numero <= len(todas):
            raise Http404
        licao = todas[numero - 1]
        contexto.update(trilha=trilha, licao=licao, total=len(todas),
                        anterior=todas[numero - 2] if numero > 1 else None,
                        proxima=todas[numero] if numero < len(todas) else None,
                        lida=licao.titulo in trilhas.lidas(trilha))
        return contexto


class ConcluirLicao(LoginRequiredMixin, View):
    """"Próxima" e "Concluir a trilha": marca a lição como lida e segue. POST, para não haver escrita por GET."""

    def post(self, request, pk, numero):
        trilha, todas = _trilha_e_licoes(pk)
        if not 1 <= numero <= len(todas):
            raise Http404
        trilhas.marcar_lida(trilha, todas[numero - 1])
        if numero < len(todas):
            return redirect("consultor:licao", pk=pk, numero=numero + 1)
        messages.success(request, "Trilha concluída. Quando quiser rever, as lições continuam aqui.")
        return redirect("consultor:trilha", pk=pk)


class RecomecarTrilha(LoginRequiredMixin, View):
    def post(self, request, pk):
        trilha, _ = _trilha_e_licoes(pk)
        trilhas.recomecar(trilha)
        return redirect("consultor:trilha", pk=pk)


# --- O vigia (fatia 4): a rota que o agendador externo chama ---------------------------------------------------------
# Mesmo desenho dos lembretes (ADR-144): anônima, trancada por um segredo compartilhado, e cada chamada faz só um
# pouco (o servidor corta em 120 s). Pode ser chamada a cada 15 minutos: o que já está em dia não é refeito.



@csrf_exempt
def vigiar(request):
    segredo = (getattr(settings, "CONSULTOR_CRON_SEGREDO", "") or getattr(settings, "WHATSAPP_CRON_SEGREDO", "")
               or "").strip()
    apresentado = (request.headers.get("X-Cron-Segredo", "") or request.GET.get("segredo", "")).strip()
    if not segredo or not hmac.compare_digest(apresentado, segredo):
        return HttpResponseForbidden("segredo inválido")
    try:
        with curadoria.como_curadoria():
            # A rota é anônima: a requisição chega como `hamilton_web`, que não enxerga o acervo. Como os
            # lembretes, ela assume o papel da aplicação dentro da transação (`SET LOCAL`, some no fim).
            core_db.assumir_papel_da_aplicacao()
            relatorio = vigia.rodar()
    except Exception:
        _log.exception("CONSULTOR_VIGIA_FALHOU")
        return JsonResponse({"ok": False}, status=500)
    return JsonResponse({"ok": True, **relatorio})
