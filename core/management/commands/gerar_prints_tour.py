"""Regenera os screenshots reais do tour de boas-vindas (E4/ADR-138) — todos num comando.

Sobe-se o `runserver` (DEBUG=True), cria-se a conta fictícia com `semear_tour`, e então:

    python manage.py gerar_prints_tour

O comando loga na conta do tour, visita cada tela, recorta o "herói" de cada passo e salva dois arquivos por passo
em `static/img/tour/<chave>-<computador|celular>.png`. O template `contas/_boas_vindas.html` serve o recorte certo
conforme a largura. Screenshot é estático: rode isto de novo quando a UI mudar. A legenda e o destaque do tour não
moram na imagem — ficam em `contas/boas_vindas.py`, editáveis sem recapturar.

Depende do Playwright (dev), importado só quando o comando roda — nunca em produção. Precisa do servidor no ar.
"""

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from contas.models import Psicologo
from core import contexto

DESBORRAR = """() => {
  document.querySelectorAll('.esconder-nomes').forEach(e => e.classList.remove('esconder-nomes'));
  document.querySelectorAll('.receita-oculta').forEach(e => e.classList.remove('receita-oculta'));
}"""
TIRAR_ANIVERSARIO = "() => { const a = document.getElementById('avisoAniversario'); if (a) a.remove(); }"

# Cada passo: a tela, o recorte de computador (seletor do herói, ou faixa superior do conteúdo com `altura`), e se o
# celular mostra a tela inteira (padrão) rolando o herói à vista.
PASSOS = [
    dict(chave="painel", url="/", desborrar=True, sel="[data-hoje]", sem_aniversario=True),
    dict(chave="pendencias", url="/", desborrar=True, sel=".pendencias .card", rolar=".pendencias",
         sem_aniversario=True),
    dict(chave="agenda", url="/agenda/", altura=660, sem_aniversario=True),
    dict(chave="horarios", url="/agenda/horarios/", altura=680, sem_aniversario=True),
    dict(chave="pacientes", url="/pacientes/", altura=640, sem_aniversario=True),
    dict(chave="prontuario", url=None, sel="details.assistida", sem_aniversario=True),  # url montada do banco
    dict(chave="financeiro", url="/financeiro/", altura=620, sem_aniversario=True),
    dict(chave="recibos", url="/financeiro/despesas/", altura=660, sem_aniversario=True),
    dict(chave="outros_ganhos", url="/financeiro/outros-ganhos/", altura=620, sem_aniversario=True),
    dict(chave="documentos", url="/documentos/", altura=660, sem_aniversario=True),
    dict(chave="aniversario", url="/", esperar="#avisoAniversario", sel="#avisoAniversario", pad=2),
]


class Command(BaseCommand):
    help = "Regenera os prints do tour de boas-vindas (E4). Precisa do runserver no ar. Só em desenvolvimento."

    def add_arguments(self, parser):
        parser.add_argument("--base-url", default="http://127.0.0.1:8000")
        parser.add_argument("--email", default="marina@exemplo.com")
        parser.add_argument("--senha", default="hamilton123")

    def handle(self, *args, **o):
        if not settings.DEBUG:
            raise CommandError("Recusado com DEBUG=False. Use o ambiente de desenvolvimento.")
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise CommandError("Playwright não está instalado (é dependência de desenvolvimento).")

        psicologo = Psicologo.objects.filter(email=o["email"]).first()
        if not psicologo:
            raise CommandError(f"Conta {o['email']} não existe. Rode `manage.py semear_tour` primeiro.")
        # O tour não pode abrir por cima das capturas:
        Psicologo.objects.filter(pk=psicologo.pk).update(boas_vindas_vistas_em=timezone.now())

        url_prontuario = self._url_do_prontuario(psicologo)
        destino = Path(settings.BASE_DIR) / "static" / "img" / "tour"
        destino.mkdir(parents=True, exist_ok=True)
        base = o["base_url"]

        with sync_playwright() as p:
            nav = p.chromium.launch(channel="chrome", headless=True)
            feitos = 0
            for faixa, largura, mobile, sufixo in (("computador", 1440, False, "computador"),
                                                   ("celular", 390, True, "celular")):
                ctx = nav.new_context(viewport={"width": largura, "height": 1024 if not mobile else 844},
                                      device_scale_factor=2, is_mobile=mobile)
                pg = ctx.new_page()
                self._login(pg, base, o["email"], o["senha"])
                for passo in PASSOS:
                    url = url_prontuario if passo["chave"] == "prontuario" else passo["url"]
                    if not url:
                        self.stderr.write(self.style.WARNING(f"  {passo['chave']}: sem URL, pulado."))
                        continue
                    pg.goto(f"{base}{url}", wait_until="networkidle")
                    if passo.get("esperar"):
                        try:
                            pg.wait_for_selector(passo["esperar"], state="visible", timeout=4000)
                        except Exception:
                            pass
                    if passo.get("desborrar"):
                        pg.evaluate(DESBORRAR)
                    if passo.get("sem_aniversario"):
                        pg.evaluate(TIRAR_ANIVERSARIO)
                    pg.wait_for_timeout(350)
                    arquivo = destino / f"{passo['chave']}-{sufixo}.png"
                    if mobile:
                        self._capturar_celular(pg, passo, arquivo)
                    else:
                        self._capturar_desktop(pg, passo, arquivo)
                    feitos += 1
                ctx.close()
            nav.close()
        self.stdout.write(self.style.SUCCESS(f"Prints do tour gerados ({feitos}) em {destino}."))

    def _login(self, pg, base, email, senha):
        pg.goto(f"{base}/conta/entrar/", wait_until="networkidle")
        pg.fill("#id_username", email)
        pg.fill("#id_password", senha)
        pg.click("button[type=submit]")
        pg.wait_for_load_state("networkidle")

    def _capturar_desktop(self, pg, passo, arquivo):
        pad = passo.get("pad", 18)
        if passo.get("sel"):
            alvo = pg.query_selector(passo["sel"])
            if alvo:
                b = alvo.bounding_box()
                clip = {"x": max(b["x"] - pad, 0), "y": max(b["y"] - pad, 0),
                        "width": b["width"] + 2 * pad, "height": b["height"] + 2 * pad}
                pg.screenshot(path=str(arquivo), clip=clip)
                return
        # faixa superior do conteúdo (título + cards de resumo + topo do card principal)
        alvo = pg.query_selector(".conteudo") or pg.query_selector("main")
        b = alvo.bounding_box()
        clip = {"x": max(b["x"] - pad, 0), "y": max(b["y"] - pad, 0),
                "width": min(b["width"] + 2 * pad, 1360), "height": passo.get("altura", 620)}
        pg.screenshot(path=str(arquivo), clip=clip)

    def _capturar_celular(self, pg, passo, arquivo):
        if passo.get("rolar"):
            alvo = pg.query_selector(passo["rolar"])
            if alvo:
                alvo.scroll_into_view_if_needed()
                pg.wait_for_timeout(200)
        pg.screenshot(path=str(arquivo), full_page=False)

    def _url_do_prontuario(self, psicologo):
        """Monta a URL de uma sessão realizada ainda sem registro (bloco de IA aberto), da conta do tour."""
        from prontuarios.models import Prontuario
        with contexto.como(psicologo.pk):
            from atendimentos.models import Consulta
            for consulta in Consulta.objects.filter(estado="REALIZADA").select_related("caso").order_by("-inicio"):
                paciente = consulta.caso.pacientes.first()
                if paciente and not Prontuario.objects.filter(consulta=consulta, paciente=paciente).exists():
                    return f"/prontuarios/{consulta.pk}/{paciente.pk}/"
            # se todas têm registro, usa a primeira realizada mesmo assim
            consulta = Consulta.objects.filter(estado="REALIZADA").select_related("caso").order_by("-inicio").first()
            if consulta:
                return f"/prontuarios/{consulta.pk}/{consulta.caso.pacientes.first().pk}/"
        return None
