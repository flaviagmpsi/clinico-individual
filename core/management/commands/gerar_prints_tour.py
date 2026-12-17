"""Regenera os screenshots reais do tour de boas-vindas (E4/ADR-138) — todos num comando.

Sobe-se o `runserver` (DEBUG=True), cria-se a conta fictícia com `semear_tour`, e então:

    python manage.py gerar_prints_tour            # todos os passos
    python manage.py gerar_prints_tour painel-hoje agenda-mes   # só estes

O comando loga na conta do tour, visita cada tela, recorta o pedaço de que o passo fala e salva dois arquivos por
passo em `static/img/tour/<chave>-<computador|celular>.png`. O template `contas/_boas_vindas.html` serve o recorte
certo conforme a largura. Screenshot é estático: rode isto de novo quando a UI mudar. O texto, a legenda e a ordem
do tour não moram na imagem — ficam em `contas/boas_vindas.py`, editáveis sem recapturar.

Cada chave daqui tem de existir em `contas.boas_vindas.PASSOS` (o teste `test_boas_vindas` confere).

Depende do Playwright (dev), importado só quando o comando roda — nunca em produção. Precisa do servidor no ar.
"""

import json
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
# Tira o que não é do passo (o aniversário do dia, o aviso de modo simulado do servidor local, o balão de ajuda que
# abre sozinho na primeira visita, a barra compacta que desce ao rolar — ela cobria o alto dos recortes do celular)
# e o grão do fundo: ele não muda nada no print e triplica o tamanho do PNG.
TIRAR_AVISOS = """() => {
  const a = document.getElementById('avisoAniversario'); if (a) a.remove();
  document.querySelectorAll('[data-barra-compacta]').forEach(e => e.remove());
  document.documentElement.style.setProperty('--grao-opacidade', '0');
  document.querySelectorAll('.alert-warning').forEach(e => { if (/Modo simulado/.test(e.textContent)) e.remove(); });
  document.querySelectorAll('.ajuda.aberta').forEach(e => e.classList.remove('aberta'));
}"""
FECHAR_PENDENCIAS = "() => document.querySelectorAll('.pendencia').forEach(d => d.open = false)"
ABRIR_GUIA = "() => { const g = document.getElementById('guia-registro'); if (g) g.open = true; }"

# O que a IA "devolve" no passo do registro gerado. A captura não chama a OpenAI: intercepta a resposta da tela e
# entrega este exemplo fictício, escrito no formato do ADR-153 (três parágrafos montados por código, síntese sem
# reconto), para o print sair sempre igual e sem custo. O relato abaixo é o que se "digitou".
RELATO_FICTICIO = (
    "Ele chegou dizendo que a semana foi muito corrida. Na segunda o chefe cobrou um relatório na frente de todo "
    "mundo na reunião e ele ficou com aquilo na cabeça, dormiu mal duas noites. Fui perguntando o que ele pensou na "
    "hora e ele percebeu que já achou que ia ser demitido. Expliquei como a ansiedade aparece no corpo e a gente "
    "treinou a respiração. Combinei que ele vai anotar as situações que deixarem ele tenso no trabalho e a gente "
    "olha isso na próxima.")
REGISTRO_FICTICIO = {
    "texto": (
        "Paciente relata situação de cobrança vivida no ambiente de trabalho, envolvendo a chefia, seguida de "
        "dificuldade para dormir. Realizado questionamento reflexivo acerca dos pensamentos presentes no momento da "
        "situação e psicoeducação sobre as manifestações corporais da ansiedade, com treino de respiração "
        "diafragmática.\n\n"
        "Paciente participativo; identificou a antecipação de consequências negativas associada à situação e "
        "realizou o exercício proposto durante a sessão.\n\n"
        "Combinado o registro, ao longo da semana, das situações de maior tensão no trabalho, para retomada na "
        "próxima sessão."),
    "alteracoes": [
        "Tirei o dia da semana e o lugar do episódio (a reunião): não são necessários ao registro.",
        "“Já achou que ia ser demitido” virou “antecipação de consequências negativas”, sem citar a fala.",
    ],
    "atencao": [],
    "nao_relatado": [],
}

# Cada passo: a tela (`url`, ou `url_de` para montar do banco), o que fazer antes (`antes`: JS; `clicar`: seletor
# que abre um painel; `esperar`: seletor), e o recorte de computador — `sel` (um seletor, ou vários: o recorte junta
# todos), `max_altura` para cortar um elemento alto, ou a faixa do alto do conteúdo (`altura`, `largura`). No
# celular a tela inteira, rolada até o primeiro `sel` (ou `rolar`).
PASSOS = [
    # Painel
    dict(chave="painel", url="/", antes=[DESBORRAR, FECHAR_PENDENCIAS], altura=700),
    dict(chave="painel-hoje", url="/", antes=[DESBORRAR], sel="[data-hoje]"),
    dict(chave="painel-pendencias", url="/", antes=[FECHAR_PENDENCIAS], sel=".pendencias .card"),
    dict(chave="painel-mes", url="/", antes=[DESBORRAR], sel="[data-hoje] ~ .row", pad=12),
    dict(chave="painel-estatisticas", url="/", sel=".conteudo > .card.mt-3", max_altura=760),
    # Pacientes
    dict(chave="pacientes", url="/pacientes/", altura=640),
    dict(chave="pacientes-novo", url="/pacientes/", clicar="a[data-painel][href^='/pacientes/novo/']",
         esperar=".folha", tela_inteira=True),
    dict(chave="pacientes-link", url="/pacientes/convites/", altura=520),
    dict(chave="ficha", url_de="ficha", altura=680),
    dict(chave="ficha-frequencia", url_de="ficha", sel=".col-lg-7 .card >> nth=0"),
    dict(chave="ficha-anamnese", url_de="anamnese", altura=640),
    dict(chave="ficha-prontuario", url_de="prontuarios_do_paciente", altura=600),
    dict(chave="ficha-documentos", url_de="documentos", altura=600),
    # Agenda
    dict(chave="agenda", url="/agenda/?visao=semana", altura=585, largura=1360),
    dict(chave="agenda-mes", url="/agenda/?visao=mes", altura=760, largura=1360),
    dict(chave="agenda-estatisticas", url="/agenda/?visao=semana",
         sel=".card:has-text('Sua agenda em')", max_altura=760),
    dict(chave="agenda-horarios", url="/agenda/horarios/", altura=700),
    dict(chave="agenda-ferias", url="/agenda/ferias/", altura=560),
    dict(chave="agenda-google", url="/agenda/google/", antes=[TIRAR_AVISOS], altura=620),
    # Prontuários
    dict(chave="prontuarios", url="/prontuarios/", altura=560),
    # No celular entra o começo com o botão grande (ADR-167); no computador ele não aparece e o recorte é só o cartão.
    dict(chave="prontuario-ia", url_de="registro", sel=["[data-comeco]", "details.assistida"]),
    dict(chave="prontuario-gerado", url_de="registro", gerar=True, sel=["label[for=relato]", "#formulario"],
         rolar="#formulario"),
    dict(chave="prontuario-guia", url_de="registro", antes=[ABRIR_GUIA], sel="#guia-registro", max_altura=820),
    # Financeiro
    dict(chave="financeiro", url="/financeiro/", altura=520),
    dict(chave="financeiro-cobrancas", url="/financeiro/", sel=".card:has-text('Cobranças do mês')", max_altura=620),
    dict(chave="financeiro-pagamento", url="/financeiro/", clicar="a[data-painel][href*='/financeiro/sessao/']",
         esperar=".folha", tela_inteira=True),
    dict(chave="financeiro-outros", url="/financeiro/outros-ganhos/", altura=520),
    dict(chave="financeiro-despesas", url="/financeiro/despesas/", altura=640),
    dict(chave="financeiro-fluxo", url="/financeiro/fluxo/", altura=760),
]


class Command(BaseCommand):
    help = "Regenera os prints do tour de boas-vindas (E4). Precisa do runserver no ar. Só em desenvolvimento."

    def add_arguments(self, parser):
        parser.add_argument("chaves", nargs="*", help="Só estes passos (padrão: todos).")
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

        passos = [p for p in PASSOS if not o["chaves"] or p["chave"] in o["chaves"]]
        if not passos:
            raise CommandError(f"Nenhum passo com essas chaves. Existem: {', '.join(p['chave'] for p in PASSOS)}")
        urls = self._urls_do_banco(psicologo)
        destino = Path(settings.BASE_DIR) / "static" / "img" / "tour"
        destino.mkdir(parents=True, exist_ok=True)
        base = o["base_url"]

        with sync_playwright() as p:
            nav = p.chromium.launch(channel="chrome", headless=True)
            feitos = 0
            for sufixo, largura, altura, mobile, escala in (("computador", 1440, 1000, False, 1.5),
                                                              ("celular", 390, 844, True, 2)):
                ctx = nav.new_context(viewport={"width": largura, "height": altura},
                                      device_scale_factor=escala, is_mobile=mobile, has_touch=mobile)
                ctx.route("**/redigir/", lambda rota: rota.fulfill(
                    status=200, content_type="application/json", body=json.dumps(REGISTRO_FICTICIO)))
                # O rascunho automático guardaria o texto gerado no computador, e a captura do celular abriria com
                # "Recuperei o que você estava escrevendo". A captura não grava rascunho nenhum: nem pelo pedido
                # comum, nem pelo `sendBeacon` de quando a página fica escondida, que a rota não intercepta.
                ctx.route("**/rascunho/", lambda rota: rota.fulfill(
                    status=200, content_type="application/json", body=json.dumps({"guardado": False})))
                ctx.add_init_script("Object.defineProperty(navigator, 'sendBeacon', {value: undefined})")
                pg = ctx.new_page()
                self._login(pg, base, o["email"], o["senha"])
                for passo in passos:
                    url = urls[passo["url_de"]] if passo.get("url_de") else passo["url"]
                    pg.goto(f"{base}{url}", wait_until="networkidle")
                    self._preparar(pg, passo)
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

    def _preparar(self, pg, passo):
        pg.evaluate(TIRAR_AVISOS)
        for script in passo.get("antes", []):
            pg.evaluate(script)
        if passo.get("clicar"):
            pg.locator(passo["clicar"]).first.click()
        if passo.get("gerar"):
            # No celular o cartão da IA começa fechado, embaixo do botão grande de gravar (ADR-167).
            pg.evaluate("() => { const c = document.querySelector('.assistida'); if (c) c.open = true; }")
            pg.fill("#relato", RELATO_FICTICIO)
            pg.click("[data-redigir]")
            pg.wait_for_selector("[data-conferencia]:not([hidden])", timeout=6000)
            # o campo rola para o fim ao receber o texto; o print mostra o começo
            pg.evaluate("() => document.querySelectorAll('textarea').forEach(t => t.scrollTop = 0)")
        if passo.get("esperar"):
            pg.wait_for_selector(passo["esperar"], state="visible", timeout=6000)
        # gráficos (Chart.js) e a folha que sobe têm animação: espera assentar
        pg.wait_for_timeout(900)

    def _caixa(self, pg, passo):
        """A caixa (em px da página) que junta todos os seletores do passo."""
        seletores = passo["sel"] if isinstance(passo["sel"], list) else [passo["sel"]]
        caixas = [pg.locator(s).first.bounding_box() for s in seletores if pg.locator(s).count()]
        caixas = [c for c in caixas if c]
        if not caixas:
            raise CommandError(f"{passo['chave']}: nada encontrado para {seletores}")
        x0 = min(c["x"] for c in caixas)
        y0 = min(c["y"] for c in caixas)
        x1 = max(c["x"] + c["width"] for c in caixas)
        y1 = max(c["y"] + c["height"] for c in caixas)
        return x0, y0, x1, y1

    def _capturar_desktop(self, pg, passo, arquivo):
        pad = passo.get("pad", 18)
        if passo.get("tela_inteira"):
            pg.screenshot(path=str(arquivo))
            return
        if passo.get("sel"):
            # do alto da página: com a página rolada, a barra do topo (fixa) sai por cima do recorte
            pg.evaluate("() => window.scrollTo(0, 0)")
            pg.wait_for_timeout(200)
            x0, y0, x1, y1 = self._caixa(pg, passo)
            scroll = pg.evaluate("() => window.scrollY")
            y0, y1 = y0 + scroll, y1 + scroll
            altura = min(y1 - y0 + 2 * pad, passo.get("max_altura", 10_000))
            clip = {"x": max(x0 - pad, 0), "y": max(y0 - pad, 0), "width": x1 - x0 + 2 * pad, "height": altura}
            pg.screenshot(path=str(arquivo), clip=clip, full_page=True)
            return
        # faixa superior do conteúdo (título + cartões de resumo + topo do cartão principal)
        alvo = pg.query_selector(".conteudo") or pg.query_selector("main")
        b = alvo.bounding_box()
        clip = {"x": max(b["x"] - pad, 0), "y": max(b["y"] - pad, 0),
                "width": min(b["width"] + 2 * pad, passo.get("largura", 1360)), "height": passo.get("altura", 620)}
        pg.screenshot(path=str(arquivo), clip=clip, full_page=True)

    def _capturar_celular(self, pg, passo, arquivo):
        rolar = passo.get("rolar") or (passo["sel"][0] if isinstance(passo.get("sel"), list) else passo.get("sel"))
        if rolar and not passo.get("tela_inteira"):
            alvo = pg.locator(rolar).first
            if alvo.count():
                topo = alvo.bounding_box()["y"] + pg.evaluate("() => window.scrollY")
                pg.evaluate(f"() => window.scrollTo(0, {max(topo - 64, 0)})")
                pg.wait_for_timeout(300)
        pg.screenshot(path=str(arquivo), full_page=False)

    def _urls_do_banco(self, psicologo):
        """As telas que dependem de um registro da conta do tour: a ficha do Marcos (tem anamnese, documento e
        prontuário) e uma sessão dele de hoje, ainda sem registro (o bloco de IA aberto)."""
        from atendimentos.models import Consulta
        from pacientes.models import Paciente
        from prontuarios.models import Prontuario
        with contexto.como(psicologo.pk):
            marcos = Paciente.objects.filter(nome="Marcos Vieira").first()
            if marcos is None:
                raise CommandError("A conta do tour não tem o Marcos Vieira. Rode `semear_tour` de novo.")
            consulta = next((c for c in Consulta.objects.filter(estado="REALIZADA", caso__participacoes__paciente=marcos)
                             .order_by("-inicio")
                             if not Prontuario.objects.filter(consulta=c, paciente=marcos).exists()), None)
            if consulta is None:
                raise CommandError("O Marcos não tem sessão realizada sem registro. Rode `semear_tour` de novo.")
            return {
                "ficha": f"/pacientes/{marcos.pk}/",
                "anamnese": f"/prontuarios/anamnese/{marcos.pk}/",
                "prontuarios_do_paciente": f"/prontuarios/?paciente={marcos.pk}",
                "documentos": f"/documentos/?paciente={marcos.pk}",
                "registro": f"/prontuarios/{consulta.pk}/{marcos.pk}/",
            }
