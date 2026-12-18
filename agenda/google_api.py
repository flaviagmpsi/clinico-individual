"""O cliente do Google Calendar atrás de um adaptador (ADR-3.4, como `prontuarios/ia.py`).

O domínio (`atendimentos.google_sync`) pede "cria o calendário dedicado", "cria/atualiza/apaga este evento" e
"troca este código por um refresh token". Só este módulo sabe de OAuth e de HTTP. Em **modo simulado** (sem
credenciais, `GOOGLE_AGENDA_SIMULADO`), o cliente é um **fake** que registra o que faria e não chama o Google — para
o dev e o ar-sem-credencial nunca tocarem a conta de ninguém, e para os testes rodarem sem rede nem bibliotecas.

As bibliotecas do Google são importadas **preguiçosamente**, dentro dos métodos reais — assim `manage.py check` e os
testes do núcleo rodam sem elas instaladas.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.conf import settings

CALENDARIO_NOME = "Polaris — Atendimentos"
# "Mandar" (ADR-020, ADR-160): só o calendário que o Polaris cria e os eventos dele. Não é escopo sensível.
ESCOPOS_MANDAR = ["https://www.googleapis.com/auth/calendar.app.created"]
# "Trazer" (ADR-160): ler os eventos das agendas dela e a lista das agendas, para ela escolher. **Só leitura**: o
# Polaris nunca escreve na agenda pessoal. São escopos sensíveis — tela "app não verificado" até a verificação (P-121).
ESCOPOS_TRAZER = ["https://www.googleapis.com/auth/calendar.events.readonly",
                  "https://www.googleapis.com/auth/calendar.calendarlist.readonly"]
ESCOPOS = ESCOPOS_MANDAR  # o nome antigo, para quem ainda o importa
_TOKEN_URI = "https://oauth2.googleapis.com/token"
# A agenda espera a resposta do Google para abrir: um Google lento vira recado, não tela parada (ADR-012).
_ESPERA_SEGUNDOS = 8


def concedeu_trazer(escopos: str) -> bool:
    """O Google deixou ler? A tela de permissão dele permite desmarcar cada pedido."""
    return all(escopo in (escopos or "").split() for escopo in ESCOPOS_TRAZER)


class ErroDoGoogle(Exception):
    """Falha ao falar com o Google. Quem chama degrada com honestidade (ADR-012) — nunca derruba o salvar."""


@dataclass
class Evento:
    """O que um evento precisa ter. O domínio monta isto; o cliente traduz para o corpo da API.

    `recorrencia` são as linhas RRULE / RDATE / EXDATE da RFC 5545 (ADR-160): a frequência vira **um** evento que se
    repete, e não uma linha por semana. Vazia, o evento acontece uma vez só, em `inicio`.
    """

    titulo: str
    inicio: datetime
    fim: datetime
    descricao: str = ""
    recorrencia: tuple[str, ...] = ()


@dataclass(frozen=True)
class EventoNoGoogle:
    """Um evento como está **agora** no calendário do Polaris, lido de volta para ver o que a psicóloga mexeu lá.

    `serie_id` e `inicio_original` só existem na ocorrência de uma série que foi mudada à parte (a "exceção" do
    Google): `inicio_original` é onde ela estava antes de ser arrastada.
    """

    id: str
    inicio: datetime
    fim: datetime
    serie_id: str = ""
    inicio_original: datetime | None = None
    recorrencia: tuple[str, ...] = ()


@dataclass(frozen=True)
class AgendaDoGoogle:
    """Uma agenda da conta dela (a principal, a do trabalho, a compartilhada pelo marido), para ela escolher."""

    id: str
    nome: str
    principal: bool = False


@dataclass(frozen=True)
class CompromissoLido:
    """Um evento da agenda pessoal, como o Google o devolve. **Vive só na memória da resposta** (ADR-160).

    Dia inteiro (feriado, viagem) vem com `dia_inteiro` e as datas à meia-noite. `ocupa` é falso para o que ela marcou
    como "disponível" no Google: aparece, mas não toma horário.
    """

    titulo: str
    inicio: datetime
    fim: datetime
    agenda_id: str
    dia_inteiro: bool = False
    ocupa: bool = True
    serie_id: str = ""
    evento_id: str = ""  # ADR-169: o código do evento, para a marca "trabalho" do que não se repete

    @property
    def chave(self) -> str:
        """O que a marca "trabalho" guarda (ADR-169): a série, quando se repete (vale para todas as vezes), ou o
        próprio evento. Nunca o título."""
        return self.serie_id or self.evento_id


# --- Fake: modo simulado e testes -----------------------------------------------------------------------------------

class ClienteFake:
    """Registra as chamadas em memória, sem rede. Inspecionável nos testes."""

    def __init__(self, demonstracao: bool = False):
        # Em modo simulado na tela, a agenda pessoal "lida" tem alguns exemplos, para o fluxo se ver sem o Google.
        # Nos testes, vazia: cada teste põe o que precisa em `agendas` e `compromissos`.
        self.demonstracao = demonstracao
        self.agendas: list[AgendaDoGoogle] = []
        self.compromissos: list[CompromissoLido] = []
        self.calendarios: list[tuple[str, str]] = []
        self.calendarios_apagados: list[str] = []
        self.eventos: dict[str, Evento] = {}
        self.apagados: list[str] = []
        self.revogados: list[str] = []
        # O que a psicóloga mexeu direto no Google, para os testes simularem: id → evento como ficou lá.
        self.no_google: dict[str, EventoNoGoogle] = {}
        self._sequencia = 0

    def criar_calendario(self, nome: str) -> str:
        cid = f"fake-cal-{len(self.calendarios) + 1}"
        self.calendarios.append((cid, nome))
        return cid

    def apagar_calendario(self, calendario_id: str) -> None:
        self.calendarios_apagados.append(calendario_id)
        self.eventos.clear()
        self.no_google.clear()

    def listar_eventos(self, calendario_id: str) -> list[EventoNoGoogle]:
        lidos = {eid: EventoNoGoogle(eid, e.inicio, e.fim, recorrencia=e.recorrencia)
                 for eid, e in self.eventos.items()}
        lidos.update(self.no_google)
        return list(lidos.values())

    def ajustar_horario(self, calendario_id: str, evento_id: str, inicio: datetime, fim: datetime) -> None:
        self.no_google.pop(evento_id, None)
        if evento_id in self.eventos:
            self.eventos[evento_id].inicio, self.eventos[evento_id].fim = inicio, fim

    def revogar(self) -> None:
        self.revogados.append("revogado")

    def listar_agendas(self) -> list[AgendaDoGoogle]:
        polaris = [AgendaDoGoogle(cid, nome) for cid, nome in self.calendarios]
        if self.demonstracao and not self.agendas:
            return [AgendaDoGoogle("primary", "Minha agenda (exemplo)", principal=True),
                    AgendaDoGoogle("exemplo-familia", "Família (exemplo)")] + polaris
        return self.agendas + polaris

    def listar_compromissos(self, agenda_id: str, de: datetime, ate: datetime) -> list[CompromissoLido]:
        todos = self.compromissos or (_exemplos(de, ate) if self.demonstracao else [])
        return [c for c in todos if c.agenda_id == agenda_id and c.inicio < ate and c.fim > de]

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
        self.no_google.pop(evento_id, None)


def _exemplos(de: datetime, ate: datetime) -> list[CompromissoLido]:
    """A agenda pessoal de mentira do modo simulado: um médico, um pilates toda semana e um aniversário."""
    from django.utils import timezone

    hoje = timezone.localdate()
    momento = lambda dia, hora: timezone.make_aware(datetime.combine(dia, time(hora)))
    amanha = hoje + timedelta(days=1 if hoje.weekday() < 4 else 7 - hoje.weekday())
    exemplos = [CompromissoLido("Consulta médica (exemplo)", momento(amanha, 15), momento(amanha, 16), "primary",
                                evento_id="exemplo-medico"),
                CompromissoLido("Aniversário da Bia (exemplo)", momento(amanha, 0), momento(amanha + timedelta(days=1), 0),
                                "exemplo-familia", dia_inteiro=True, ocupa=False)]
    terca = hoje + timedelta(days=(1 - hoje.weekday()) % 7)
    for semana in range(-1, 10):
        dia = terca + timedelta(weeks=semana)
        exemplos.append(CompromissoLido("Pilates (exemplo)", momento(dia, 7), momento(dia, 8), "primary",
                                        serie_id="exemplo-pilates"))
    return exemplos


# Um fake compartilhado no processo, para o modo simulado: evento_ids estáveis entre chamadas de uma mesma execução.
_SIMULADO = ClienteFake(demonstracao=True)


def corpo_do_evento(evento: Evento) -> dict:
    """O corpo da API. Público porque o domínio guarda uma assinatura dele, para não chamar o Google à toa."""
    corpo = _corpo_basico(evento)
    # Vai sempre, mesmo vazia: num update, a lista vazia desfaz a repetição que o evento tinha antes.
    corpo["recurrence"] = list(evento.recorrencia)
    return corpo


def _corpo_basico(evento: Evento) -> dict:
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
            import httplib2
            from google.oauth2.credentials import Credentials
            from google_auth_httplib2 import AuthorizedHttp
            from googleapiclient.discovery import build
        except ImportError as erro:  # pragma: no cover - só em produção, com as libs instaladas
            raise ErroDoGoogle(f"Bibliotecas do Google não instaladas: {erro}")
        # Sem `scopes`: a renovação devolve o que ela concedeu, "Mandar", "Trazer" ou os dois. Pedir um escopo fixo
        # aqui recortaria a credencial e o "Trazer" deixaria de ler.
        credenciais = Credentials(
            token=None, refresh_token=refresh_token, token_uri=_TOKEN_URI,
            client_id=settings.GOOGLE_CLIENT_ID, client_secret=settings.GOOGLE_CLIENT_SECRET)
        http = AuthorizedHttp(credenciais, http=httplib2.Http(timeout=_ESPERA_SEGUNDOS))
        self._api = build("calendar", "v3", http=http, cache_discovery=False)
        self._refresh_token = refresh_token

    def criar_calendario(self, nome: str) -> str:
        try:
            criado = self._api.calendars().insert(body={"summary": nome, "timeZone": settings.TIME_ZONE}).execute()
            return criado["id"]
        except Exception as erro:  # a API levanta HttpError e afins; o domínio só precisa de "falhou"
            raise ErroDoGoogle(str(erro))

    def criar_evento(self, calendario_id: str, evento: Evento) -> str:
        try:
            criado = self._api.events().insert(calendarId=calendario_id, body=corpo_do_evento(evento)).execute()
            return criado["id"]
        except Exception as erro:
            raise ErroDoGoogle(str(erro))

    def atualizar_evento(self, calendario_id: str, evento_id: str, evento: Evento) -> None:
        try:
            self._api.events().update(calendarId=calendario_id, eventId=evento_id,
                                      body=corpo_do_evento(evento)).execute()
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

    def apagar_calendario(self, calendario_id: str) -> None:
        """Some com o calendário "Polaris — Atendimentos" e tudo o que há nele (ADR-160: desligar "Mandar")."""
        try:
            self._api.calendars().delete(calendarId=calendario_id).execute()
        except Exception as erro:
            if any(c in str(erro) for c in ("410", "404")):  # a psicóloga já o tinha apagado lá
                return
            raise ErroDoGoogle(str(erro))

    def listar_eventos(self, calendario_id: str) -> list[EventoNoGoogle]:
        """Os eventos do calendário do Polaris como estão lá agora. Sem `singleEvents`: a série vem uma vez, e cada
        ocorrência mudada à parte vem sozinha, com o horário de antes em `originalStartTime`."""
        try:
            lidos, pagina = [], None
            while True:
                resposta = self._api.events().list(calendarId=calendario_id, singleEvents=False, showDeleted=False,
                                                   maxResults=2500, pageToken=pagina).execute()
                lidos.extend(_lido(item) for item in resposta.get("items", []) if item.get("status") != "cancelled")
                pagina = resposta.get("nextPageToken")
                if not pagina:
                    return [evento for evento in lidos if evento is not None]
        except Exception as erro:
            raise ErroDoGoogle(str(erro))

    def ajustar_horario(self, calendario_id: str, evento_id: str, inicio: datetime, fim: datetime) -> None:
        """Devolve um evento (ou uma ocorrência da série) ao horário do Polaris, sem mexer no resto dele."""
        corpo = {"start": {"dateTime": inicio.isoformat(), "timeZone": settings.TIME_ZONE},
                 "end": {"dateTime": fim.isoformat(), "timeZone": settings.TIME_ZONE}}
        try:
            self._api.events().patch(calendarId=calendario_id, eventId=evento_id, body=corpo).execute()
        except Exception as erro:
            raise ErroDoGoogle(str(erro))

    def listar_agendas(self) -> list[AgendaDoGoogle]:
        try:
            lidas, pagina = [], None
            while True:
                resposta = self._api.calendarList().list(
                    pageToken=pagina, fields="items(id,summary,summaryOverride,primary),nextPageToken").execute()
                lidas.extend(AgendaDoGoogle(item["id"], item.get("summaryOverride") or item.get("summary", ""),
                                            bool(item.get("primary"))) for item in resposta.get("items", []))
                pagina = resposta.get("nextPageToken")
                if not pagina:
                    return lidas
        except Exception as erro:
            raise ErroDoGoogle(str(erro))

    def listar_compromissos(self, agenda_id: str, de: datetime, ate: datetime) -> list[CompromissoLido]:
        """Os eventos de uma agenda dela entre `de` e `ate`, já abertos em ocorrências (`singleEvents`).

        `fields` pede só o que a agenda desenha: sem descrição, sem lugar, sem e-mail de convidado. O que não é
        pedido não chega, e o que não chega não pode vazar (ADR-160)."""
        campos = ("items(id,summary,start,end,status,transparency,eventType,recurringEventId,"
                  "attendees(self,responseStatus)),nextPageToken")
        try:
            lidos, pagina = [], None
            while True:
                resposta = self._api.events().list(
                    calendarId=agenda_id, timeMin=de.isoformat(), timeMax=ate.isoformat(), singleEvents=True,
                    orderBy="startTime", maxResults=250, pageToken=pagina, fields=campos).execute()
                lidos.extend(filter(None, (_compromisso(item, agenda_id) for item in resposta.get("items", []))))
                pagina = resposta.get("nextPageToken")
                if not pagina:
                    return lidos
        except Exception as erro:
            raise ErroDoGoogle(str(erro))

    def revogar(self) -> None:
        """Devolve a permissão ao Google, para a conexão sumir também da conta dela. Best-effort: quem chama ignora a
        falha, porque a chave já foi apagada do banco e não vale mais nada para o Polaris."""
        from urllib.parse import urlencode
        from urllib.request import Request, urlopen

        pedido = Request("https://oauth2.googleapis.com/revoke", data=urlencode({"token": self._refresh_token}).encode(),
                         headers={"Content-Type": "application/x-www-form-urlencoded"})
        urlopen(pedido, timeout=10).close()


def _instante(campo: dict) -> datetime | None:
    """`start`/`end` da API. Evento de dia inteiro (`date`) não é coisa do Polaris: ninguém o criou aqui."""
    valor = (campo or {}).get("dateTime")
    return datetime.fromisoformat(valor.replace("Z", "+00:00")) if valor else None


def _lido(item: dict) -> EventoNoGoogle | None:
    inicio, fim = _instante(item.get("start")), _instante(item.get("end"))
    if inicio is None or fim is None:
        return None
    return EventoNoGoogle(id=item["id"], inicio=inicio, fim=fim, serie_id=item.get("recurringEventId", ""),
                          inicio_original=_instante(item.get("originalStartTime")),
                          recorrencia=tuple(item.get("recurrence", ())))


def _compromisso(item: dict, agenda_id: str) -> CompromissoLido | None:
    """Um evento da agenda pessoal, ou nada. Fica de fora o que não toma tempo dela: o cancelado, o convite que ela
    recusou e o "onde vou trabalhar hoje" (`workingLocation`), que o Google guarda como evento."""
    if item.get("status") == "cancelled" or item.get("eventType") == "workingLocation":
        return None
    if any(p.get("self") and p.get("responseStatus") == "declined" for p in item.get("attendees", ())):
        return None
    titulo = item.get("summary") or "Ocupado"
    serie = item.get("recurringEventId", "")
    livre = item.get("transparency") == "transparent"
    inicio, fim = _instante(item.get("start")), _instante(item.get("end"))
    if inicio and fim:
        return CompromissoLido(titulo, inicio, fim, agenda_id, ocupa=not livre, serie_id=serie,
                               evento_id=item.get("id", ""))
    dia_de, dia_ate = (item.get("start") or {}).get("date"), (item.get("end") or {}).get("date")
    if not (dia_de and dia_ate):
        return None
    from django.utils import timezone
    meia_noite = lambda texto: timezone.make_aware(datetime.combine(date.fromisoformat(texto), time.min))
    return CompromissoLido(titulo, meia_noite(dia_de), meia_noite(dia_ate), agenda_id, dia_inteiro=True,
                           ocupa=False, serie_id=serie)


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


def url_de_autorizacao(redirect_uri: str, state: str, escopos: list[str] = ESCOPOS_MANDAR) -> str:
    """A URL do consentimento do Google. `access_type=offline` + `prompt=consent` garantem o refresh token.

    `include_granted_scopes` é a autorização incremental (ADR-160): ligar "Trazer" depois de "Mandar" pede só a
    leitura, e a credencial que volta vale para as duas."""
    from google_auth_oauthlib.flow import Flow
    fluxo = Flow.from_client_config(_config_do_cliente(redirect_uri), scopes=escopos, redirect_uri=redirect_uri)
    url, _ = fluxo.authorization_url(access_type="offline", prompt="consent", include_granted_scopes="true",
                                     state=state)
    return url


@dataclass(frozen=True)
class Autorizacao:
    refresh_token: str
    escopos: str  # separados por espaço, como o Google devolve


def trocar_codigo(codigo: str, redirect_uri: str, escopos: list[str] = ESCOPOS_MANDAR) -> Autorizacao:
    """Troca o código do callback pelo **refresh token** (o que fica guardado para agir depois sem o usuário)."""
    from google_auth_oauthlib.flow import Flow
    # Com a autorização incremental o Google devolve **mais** escopos do que este pedido (os de antes junto), e a
    # biblioteca do OAuth trata escopo diferente do pedido como erro. Aqui a diferença é esperada.
    os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")
    fluxo = Flow.from_client_config(_config_do_cliente(redirect_uri), scopes=escopos, redirect_uri=redirect_uri)
    try:
        token = fluxo.fetch_token(code=codigo)
    except Exception as erro:
        raise ErroDoGoogle(str(erro))
    refresh_token = getattr(fluxo.credentials, "refresh_token", None)
    if not refresh_token:
        raise ErroDoGoogle("O Google não completou a permissão. Tente ligar de novo.")
    concedidos = token.get("scope", "")
    return Autorizacao(refresh_token, " ".join(concedidos) if isinstance(concedidos, list) else concedidos)
