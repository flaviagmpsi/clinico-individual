"""O cliente do Google Calendar atrás de um adaptador (ADR-3.4, como `prontuarios/ia.py`).

O domínio (`atendimentos.google_sync`) pede "cria o calendário dedicado", "cria/atualiza/apaga este evento" e
"troca este código por um refresh token". Só este módulo sabe de OAuth e de HTTP. Em **modo simulado** (sem
credenciais, `GOOGLE_AGENDA_SIMULADO`), o cliente é um **fake** que registra o que faria e não chama o Google — para
o dev e o ar-sem-credencial nunca tocarem a conta de ninguém, e para os testes rodarem sem rede nem bibliotecas.

As bibliotecas do Google são importadas **preguiçosamente**, dentro dos métodos reais — assim `manage.py check` e os
testes do núcleo rodam sem elas instaladas.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from django.conf import settings

CALENDARIO_NOME = "Polaris — Atendimentos"
# Só o calendário que o Polaris cria e os eventos dele (ADR-020). O escopo `calendar` inteiro daria acesso à agenda
# pessoal toda e cairia na verificação de escopo sensível do Google; `calendar.app.created` é o mínimo que faz o
# trabalho. Quem um dia quiser ler a agenda pessoal (v2) pede outro escopo, sob demanda.
ESCOPOS = ["https://www.googleapis.com/auth/calendar.app.created"]
_TOKEN_URI = "https://oauth2.googleapis.com/token"


class ErroDoGoogle(Exception):
    """Falha ao falar com o Google. Quem chama degrada com honestidade (ADR-012) — nunca derruba o salvar."""


@dataclass
class Evento:
    """O que um evento precisa ter. O domínio monta isto; o cliente traduz para o corpo da API."""

    titulo: str
    inicio: datetime
    fim: datetime
    descricao: str = ""


# --- Fake: modo simulado e testes -----------------------------------------------------------------------------------

class ClienteFake:
    """Registra as chamadas em memória, sem rede. Inspecionável nos testes."""

    def __init__(self):
        self.calendarios: list[tuple[str, str]] = []
        self.eventos: dict[str, Evento] = {}
        self.apagados: list[str] = []
        self._sequencia = 0

    def criar_calendario(self, nome: str) -> str:
        cid = f"fake-cal-{len(self.calendarios) + 1}"
        self.calendarios.append((cid, nome))
        return cid

    def criar_evento(self, calendario_id: str, evento: Evento) -> str:
        self._sequencia += 1
        eid = f"fake-evt-{self._sequencia}"
        self.eventos[eid] = evento
        return eid

    def atualizar_evento(self, calendario_id: str, evento_id: str, evento: Evento) -> None:
        self.eventos[evento_id] = evento

    def apagar_evento(self, calendario_id: str, evento_id: str) -> None:
        self.apagados.append(evento_id)
        self.eventos.pop(evento_id, None)


# Um fake compartilhado no processo, para o modo simulado: evento_ids estáveis entre chamadas de uma mesma execução.
_SIMULADO = ClienteFake()


def _corpo_do_evento(evento: Evento) -> dict:
    return {
        "summary": evento.titulo,
        "description": evento.descricao,
        "start": {"dateTime": evento.inicio.isoformat(), "timeZone": settings.TIME_ZONE},
        "end": {"dateTime": evento.fim.isoformat(), "timeZone": settings.TIME_ZONE},
        # O alarme por evento (ADR-020): o resumo matinal é config da conta do psicólogo, que o produto ensina a ligar.
        "reminders": {"useDefault": False, "overrides": [{"method": "popup", "minutes": 30}]},
    }


# --- Real: fala com o Google (libs importadas preguiçosamente) ------------------------------------------------------

class ClienteGoogle:
    """O cliente real. Constrói credenciais a partir do refresh token guardado e chama a API do Calendar."""

    def __init__(self, refresh_token: str):
        try:
            from google.oauth2.credentials import Credentials
            from googleapiclient.discovery import build
        except ImportError as erro:  # pragma: no cover - só em produção, com as libs instaladas
            raise ErroDoGoogle(f"Bibliotecas do Google não instaladas: {erro}")
        credenciais = Credentials(
            token=None, refresh_token=refresh_token, token_uri=_TOKEN_URI,
            client_id=settings.GOOGLE_CLIENT_ID, client_secret=settings.GOOGLE_CLIENT_SECRET, scopes=ESCOPOS)
        self._api = build("calendar", "v3", credentials=credenciais, cache_discovery=False)

    def criar_calendario(self, nome: str) -> str:
        try:
            criado = self._api.calendars().insert(body={"summary": nome, "timeZone": settings.TIME_ZONE}).execute()
            return criado["id"]
        except Exception as erro:  # a API levanta HttpError e afins; o domínio só precisa de "falhou"
            raise ErroDoGoogle(str(erro))

    def criar_evento(self, calendario_id: str, evento: Evento) -> str:
        try:
            criado = self._api.events().insert(calendarId=calendario_id, body=_corpo_do_evento(evento)).execute()
            return criado["id"]
        except Exception as erro:
            raise ErroDoGoogle(str(erro))

    def atualizar_evento(self, calendario_id: str, evento_id: str, evento: Evento) -> None:
        try:
            self._api.events().update(calendarId=calendario_id, eventId=evento_id,
                                      body=_corpo_do_evento(evento)).execute()
        except Exception as erro:
            raise ErroDoGoogle(str(erro))

    def apagar_evento(self, calendario_id: str, evento_id: str) -> None:
        try:
            self._api.events().delete(calendarId=calendario_id, eventId=evento_id).execute()
        except Exception as erro:
            # Evento já apagado no Google (410/404) não é erro para nós: o alvo já está no estado desejado.
            if any(c in str(erro) for c in ("410", "404")):
                return
            raise ErroDoGoogle(str(erro))


def cliente_para(integracao) -> ClienteFake | ClienteGoogle:
    """O cliente certo para o ambiente: fake em modo simulado, real quando há credenciais."""
    if settings.GOOGLE_AGENDA_SIMULADO:
        return _SIMULADO
    return ClienteGoogle(integracao.refresh_token)


# --- OAuth: autorização e troca de código ---------------------------------------------------------------------------

def _config_do_cliente(redirect_uri: str) -> dict:
    return {"web": {
        "client_id": settings.GOOGLE_CLIENT_ID, "client_secret": settings.GOOGLE_CLIENT_SECRET,
        "auth_uri": "https://accounts.google.com/o/oauth2/auth", "token_uri": _TOKEN_URI,
        "redirect_uris": [redirect_uri]}}


def url_de_autorizacao(redirect_uri: str, state: str) -> str:
    """A URL do consentimento do Google. `access_type=offline` + `prompt=consent` garantem o refresh token."""
    from google_auth_oauthlib.flow import Flow
    fluxo = Flow.from_client_config(_config_do_cliente(redirect_uri), scopes=ESCOPOS, redirect_uri=redirect_uri)
    url, _ = fluxo.authorization_url(access_type="offline", prompt="consent", include_granted_scopes="true",
                                     state=state)
    return url


def trocar_codigo(codigo: str, redirect_uri: str) -> str:
    """Troca o código do callback pelo **refresh token** (o que fica guardado para agir depois sem o usuário)."""
    from google_auth_oauthlib.flow import Flow
    fluxo = Flow.from_client_config(_config_do_cliente(redirect_uri), scopes=ESCOPOS, redirect_uri=redirect_uri)
    try:
        fluxo.fetch_token(code=codigo)
    except Exception as erro:
        raise ErroDoGoogle(str(erro))
    refresh_token = getattr(fluxo.credentials, "refresh_token", None)
    if not refresh_token:
        raise ErroDoGoogle("O Google não devolveu refresh token — reautorize com 'prompt=consent'.")
    return refresh_token
