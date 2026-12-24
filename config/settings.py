import os
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DEBUG = os.getenv("DEBUG", "False") == "True"

SECRET_KEY = os.getenv("SECRET_KEY", "")
if not SECRET_KEY:
    # Sem o `raise`, uma variável de ambiente esquecida no Render subia a aplicação com uma
    # chave que está no repositório — e quem conhece a chave assina cookie de sessão e token
    # de recuperação de senha de qualquer psicólogo. Falhar no arranque é barulhento; o padrão
    # inseguro era silencioso.
    if not DEBUG:
        raise RuntimeError("SECRET_KEY não definida. A aplicação não sobe sem ela.")
    SECRET_KEY = "inseguro-apenas-para-desenvolvimento-nao-use-com-DEBUG=False"
ALLOWED_HOSTS = [h.strip() for h in os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]
# O Render injeta `RENDER_EXTERNAL_HOSTNAME` com o domínio público do serviço. Sem isto, **todo** pedido volta
# 400 (`DisallowedHost`) — inclusive o de saúde, e aí o deploy nunca fica no ar: o Render tenta em laço.
# Não dá para resolver no `render.yaml` com `fromService`, que devolve o nome **interno** do serviço, e não o
# domínio por onde as pessoas chegam. `.onrender.com` entra junto para o caso de o domínio mudar.
_do_render = os.getenv("RENDER_EXTERNAL_HOSTNAME", "").strip()
if _do_render:
    ALLOWED_HOSTS += [_do_render, ".onrender.com"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "core",
    "contas",
    "assinaturas",
    "pacientes",
    "agenda",
    "atendimentos",
    "financeiro",
    "indicadores",
    "prontuarios",
    "documentos",
    "lembretes",
    "consultor",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # ADR-145: responde /saude/ antes de qualquer middleware que toque o banco, para o Neon poder dormir. Depois
    # do SecurityMiddleware, que aplica o SECURE_REDIRECT_EXEMPT da rota.
    "core.saude.SaudeMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # Depois da autenticação, porque deriva o escopo do usuário autenticado.
    "core.middleware.EscopoDoPsicologoMiddleware",
    # Depois do escopo (lê a assinatura do psicólogo) e antes do quiz: escolher entre assinar e testar vem primeiro.
    "assinaturas.middleware.AssinaturaMiddleware",
    # Depois do escopo: o quiz de cadastro grava no próprio psicólogo, e a view precisa do papel certo.
    "contas.middleware.CadastroCompletoMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
# Etapa 7 da rodada de UX de 2026-12-14: o envio recusado por token vencido ganha uma página em português, com saída.
CSRF_FAILURE_VIEW = "core.erros.formulario_vencido"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.contexto_de_template.ambiente",
            ],
        },
    },
]

# O psicólogo é o usuário e é a raiz do isolamento — a mesma entidade nos dois papéis.
AUTH_USER_MODEL = "contas.Psicologo"
TENANT_MODEL = "contas.Psicologo"

DATABASES = {
    "default": dj_database_url.config(
        default=os.getenv("DATABASE_URL", ""),
        conn_max_age=600,
        ssl_require=not DEBUG,
    )
}

# ⚠️ A `DATABASE_URL` da aplicação aponta para `hamilton_web`, que **não** tem BYPASSRLS.
# O papel dono fica reservado às migrações, numa URL separada. `core/checks.py` recusa o
# arranque se esta regra for violada com DEBUG=False. Ver ADR-001 e ADR-046.

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
    # ADR-130: maiúscula, minúscula, número e símbolo. Vale no cadastro, na troca e na recuperação — todo lugar
    # que chama `validate_password`.
    {"NAME": "contas.validacao_de_senha.SenhaForteValidator"},
]

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
# Mês e dia da semana em minúscula ("segunda-feira, 14 de dezembro"): o catálogo daqui passa na frente do Django.
LOCALE_PATHS = [BASE_DIR / "locale"]
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
# Fonte dos estáticos do projeto (hoje: os prints reais do tour de boas-vindas, ADR-138/E4).
STATICFILES_DIRS = [BASE_DIR / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Assinatura (ADR-094) -----------------------------------------------------------------------
# Enquanto a integração com o Asaas não existe (S-01), o pagamento é simulado. Nasce de `DEBUG` de propósito:
# não há `.env` que ligue em produção um botão que ativa a assinatura sem cobrar.
ASSINATURA_SIMULADA = DEBUG
# ADR-114: a rodada aberta de testes. Ligado, o sistema não exige assinatura nem conta os 7 dias — o psicólogo
# cria a conta, responde o quiz e usa. Nasce **desligado**: ligá-lo é ação explícita no ambiente, e a tela diz em
# voz alta que aquilo é uma rodada de testes gratuita, para ninguém confundir com o produto cobrado.
ACESSO_LIBERADO = os.getenv("ACESSO_LIBERADO", "False") == "True"
# O preço é decisão de negócio ainda em aberto (P-91). Vazio, a tela não inventa valor nenhum.
ASSINATURA_VALOR_MENSAL = os.getenv("ASSINATURA_VALOR_MENSAL") or None

# --- IA do registro de sessão (ADR-111) ---------------------------------------------------------
# Uma chave só, do Hamilton, faz as duas coisas: transcrever o áudio e escrever a síntese. Vazia, a
# tela não oferece o recurso — em vez de oferecer e falhar no clique.
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODELO = os.getenv("OPENAI_MODELO", "gpt-4o")
OPENAI_MODELO_DE_AUDIO = os.getenv("OPENAI_MODELO_DE_AUDIO", "whisper-1")
# Consultor (ADR-162): de que assunto é a pergunta, pela Decisions API, antes da busca.
OPENAI_MODELO_DE_DECISAO = os.getenv("OPENAI_MODELO_DE_DECISAO", "gpt-6-luna")
# Teto por sessão, em minutos de áudio. Não é economia: é para um áudio esquecido gravando não virar
# uma fatura sem que ninguém perceba.
IA_MINUTOS_MAXIMOS = int(os.getenv("IA_MINUTOS_MAXIMOS", "20"))
# Teto mensal por conta (ADR-114). A chave é uma só, e quem paga é quem hospeda: sem teto, um laço acidental ou
# um testador animado viram fatura que só aparece no fim do mês. Zero desliga o teto.
IA_SINTESES_POR_MES = int(os.getenv("IA_SINTESES_POR_MES", "100"))
# Teto de perguntas ao Consultor por conta e por mês (E10, decisão de 2026-12-02). Só para um uso fora do comum não
# virar fatura; cada pergunta custa centavos.
CONSULTOR_PERGUNTAS_POR_MES = int(os.getenv("CONSULTOR_PERGUNTAS_POR_MES", "100"))
# O vigia do acervo (E10, fatia 4) é chamado pelo mesmo agendador externo dos lembretes; sem um segredo próprio,
# usa o dos lembretes.
CONSULTOR_CRON_SEGREDO = os.getenv("CONSULTOR_CRON_SEGREDO", "")

# --- WhatsApp (Meta Cloud API) — lembretes (ADR-144) --------------------------------------------
# Fica DESLIGADO por padrão. Sem `WHATSAPP_ATIVO=True` + credenciais, o sistema roda em **modo simulado**:
# registra "enviaria X" e não chama a Meta. O cartão na conta Meta foi liberado em 2026-11-04 (sem ele, modelo fora
# da janela de 24h era recusado — erro 131042); ligar o envio real é só `WHATSAPP_ATIVO=True` no Environment. Os segredos moram no `.env`/Environment, nunca no Git. Ver WHATSAPP.md.
WHATSAPP_ATIVO = os.getenv("WHATSAPP_ATIVO", "False") == "True"
WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN", "")
WHATSAPP_PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
WHATSAPP_WABA_ID = os.getenv("WHATSAPP_WABA_ID", "")
WHATSAPP_APP_SECRET = os.getenv("WHATSAPP_APP_SECRET", "")
WHATSAPP_WEBHOOK_VERIFY_TOKEN = os.getenv("WHATSAPP_WEBHOOK_VERIFY_TOKEN", "")
WHATSAPP_API_VERSION = os.getenv("WHATSAPP_API_VERSION", "v26.0")
# O cron externo (gratuito) bate na rota /lembretes/disparar/ com este segredo no cabeçalho `X-Cron-Segredo`.
# Vazio = rota desligada (recusa tudo). Gere com `openssl rand -hex 24` e guarde fora do Git.
WHATSAPP_CRON_SEGREDO = os.getenv("WHATSAPP_CRON_SEGREDO", "")
# Simulado quando não está ativo OU faltam as credenciais mínimas de envio — assim o dev e o ar-sem-cartão nunca
# tentam enviar de verdade.
WHATSAPP_SIMULADO = not (WHATSAPP_ATIVO and WHATSAPP_TOKEN and WHATSAPP_PHONE_NUMBER_ID)

# --- Google Agenda — projeção das consultas (E8, ADR-020) ---------------------------------------
# Mão única: cada consulta futura vira evento num calendário dedicado na conta Google do psicólogo. DESLIGADO por
# padrão; sem `GOOGLE_AGENDA_ATIVO=True` + client id/secret, roda em **modo simulado** (o cliente fake registra o que
# faria e não chama o Google). As credenciais (projeto no Google Cloud, OAuth client de app web, escopo de calendário)
# moram no `.env`/Environment, nunca no Git. O redirect do OAuth é montado a partir do host do request.
GOOGLE_AGENDA_ATIVO = os.getenv("GOOGLE_AGENDA_ATIVO", "False") == "True"
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "")
# Simulado quando desligado OU sem credenciais — o dev e o ar-sem-credencial nunca chamam o Google de verdade.
GOOGLE_AGENDA_SIMULADO = not (GOOGLE_AGENDA_ATIVO and GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET)

# --- E-mail (ADR-114) ---------------------------------------------------------------------------
# Hoje serve só à recuperação de senha. Sem `EMAIL_HOST`, as mensagens vão para o console — em
# desenvolvimento é o que se quer, e em produção um envio silencioso que não chega seria pior que um
# erro: a pessoa pediria o link e esperaria para sempre. Por isso `core/checks.py` avisa no deploy.
EMAIL_HOST = os.getenv("EMAIL_HOST", "")
if EMAIL_HOST:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
    EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "True") == "True"
    EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "Polaris <nao-responda@polaris.local>")
# O link da recuperação vale por pouco tempo: numa caixa de e-mail invadida, um link velho ainda abre a conta.
PASSWORD_RESET_TIMEOUT = 60 * 60 * 2

LOGIN_URL = "contas:entrar"
LOGIN_REDIRECT_URL = "painel"
LOGOUT_REDIRECT_URL = "contas:entrar"

if not DEBUG:
    SECURE_SSL_REDIRECT = True
    # A verificação de saúde do Render chega pela rede interna, em HTTP. Sem esta isenção ela receberia 301 e
    # concluiria que o serviço caiu — derrubando o deploy de uma aplicação que está de pé.
    SECURE_REDIRECT_EXEMPT = [r"^saude/$"]
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
