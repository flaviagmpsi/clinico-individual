"""O caminho no topo da tela (ADR-088): a seção é um link para a raiz dela.

Cada app tem uma tela raiz — a lista, a agenda, o mês. Saber onde ela fica é coisa de navegação, não de domínio,
por isso mora em `core` e é resolvido pelo nome do app, sem importar nada dele.
"""

from django import template
from django.urls import NoReverseMatch, reverse

register = template.Library()

RAIZES = {
    "pacientes": "pacientes:lista",
    "atendimentos": "atendimentos:agenda",
    # ADR-098: `agenda` (a grade declarada) e `atendimentos` (o que acontece) são uma seção só, cuja raiz é a agenda.
    "agenda": "atendimentos:agenda",
    "prontuarios": "prontuarios:lista",
    "financeiro": "financeiro:mes",
    "documentos": "documentos:aba",
    "contas": "contas:perfil",
}
RAIZES_POR_NOME = {"painel": "painel"}

# As abas da ficha do paciente (rodada de UX de 2026-12-13): Anamnese, Prontuário e Documentos são telas de outros
# apps, mas a pessoa está **na ficha** — o dock fica em Pacientes e o caminho do topo leva à lista de pacientes.
# A lista de registros e a aba Documentos só são da ficha quando abertas para um paciente (`?paciente=`).
ABAS_DA_FICHA = {("prontuarios", "anamnese"), ("documentos", "prontuario")}
ABAS_DA_FICHA_COM_PACIENTE = {("prontuarios", "lista"), ("documentos", "aba")}


def _secao(rota, request) -> str:
    chave = (rota.app_name, rota.url_name)
    if chave in ABAS_DA_FICHA or (chave in ABAS_DA_FICHA_COM_PACIENTE and getattr(request, "GET", {}).get("paciente")):
        return "pacientes"
    if rota.url_name in RAIZES_POR_NOME:
        return rota.url_name
    return "atendimentos" if rota.app_name == "agenda" else rota.app_name


@register.simple_tag
def secao_do_dock(request) -> str:
    """Qual entrada do dock acende: painel, pacientes, atendimentos (a agenda), prontuarios ou financeiro."""
    rota = getattr(request, "resolver_match", None)
    return _secao(rota, request) if rota is not None else ""


@register.simple_tag
def raiz_da_secao(request) -> str:
    """A URL da tela raiz da seção em que a requisição está; vazio quando não há seção (login, tela pública)."""
    rota = getattr(request, "resolver_match", None)
    if rota is None:
        return ""
    secao = _secao(rota, request)
    nome = RAIZES_POR_NOME.get(secao) or RAIZES.get(secao)
    try:
        return reverse(nome) if nome else ""
    except NoReverseMatch:
        return ""
