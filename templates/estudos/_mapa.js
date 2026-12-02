{% verbatim %}
// E11 / ADR-152: as três vistas do mapa do caso, desenhadas a partir do mesmo estado (`mc-dados`).
// Cada gesto grava no servidor e o desenho é refeito com o estado que ele devolve: a tela nunca guarda sozinha.
(function () {
  "use strict";
  var dadosEl = document.getElementById("mc-dados");
  if (!dadosEl) return;

  var D = JSON.parse(dadosEl.textContent);
  var E = D.estado;
  var TIPOS = {};
  D.tipos.forEach(function (t) { TIPOS[t.valor] = t; });

  var palco = document.getElementById("mc-quadro");
  var mundo = palco.querySelector(".mc-mundo");
  var svgQuadro = palco.querySelector(".mc-setas");
  var camadaSetas = palco.querySelector('[data-camada="setas"]');
  var camadaAreas = palco.querySelector('[data-camada="areas"]');
  var camadaCartoes = palco.querySelector('[data-camada="cartoes"]');
  var dica = palco.querySelector("[data-dica]");
  var zoomValor = palco.querySelector("[data-zoom-valor]");
  var rede = document.getElementById("mc-rede");
  var camadaRede = rede.querySelector('[data-camada="rede"]');
  var texto = document.getElementById("mc-texto");
  var camadaTexto = texto.querySelector('[data-camada="texto"]');
  var csrfDaPagina = document.querySelector("input[name=csrfmiddlewaretoken]").value;
  // A chave mais nova vem do cookie: entrar de novo em outra aba troca a chave, e a desta página ficaria velha.
  function csrf() {
    var nome = (D.csrf_cookie || "csrftoken") + "=";
    var achado = document.cookie.split(";").map(function (c) { return c.trim(); })
      .filter(function (c) { return c.indexOf(nome) === 0; })[0];
    return achado ? decodeURIComponent(achado.slice(nome.length)) : csrfDaPagina;
  }
  var NS = "http://www.w3.org/2000/svg";

  // As setas passam por cima das áreas e por baixo dos cartões: dentro de uma área, ainda dá para clicar nelas.
  mundo.insertBefore(svgQuadro, camadaCartoes);
  var rascunho = document.createElementNS(NS, "path");
  rascunho.setAttribute("class", "mc-rascunho-seta");
  svgQuadro.appendChild(rascunho);

  var vista = "quadro";
  var selecionado = null;
  var ocultos = {};
  var vq = { x: 40, y: 40, s: 1 };
  var vr = { x: 0, y: 0, s: 1 };
  var ajustouQuadro = false, ajustouRede = false;
  var gesto = null, pendente = false;
  var ponteiros = {};
  var posRede = {};

  // ------------------------------------------------------------ utilidades

  function url(nome, id) { return D.urls[nome].replace("/0/", "/" + id + "/"); }

  function el(tag, attrs, filhos) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    [].concat(filhos === undefined ? [] : filhos).forEach(function (f) {
      n.appendChild(typeof f === "string" ? document.createTextNode(f) : f);
    });
    return n;
  }
  function svg(tag, attrs) {
    var n = document.createElementNS(NS, tag);
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    return n;
  }
  function icone(nome) { return el("i", { "class": "bi " + nome, "aria-hidden": "true" }); }
  function porId(lista, id) { for (var i = 0; i < lista.length; i++) if (lista[i].id === id) return lista[i]; return null; }
  function cartao(id) { return porId(E.cartoes, id); }
  function area(id) { return porId(E.areas, id); }
  function seta(id) { return porId(E.setas, id); }
  function curto(t, n) { t = t || ""; return t.length > n ? t.slice(0, n - 1) + "…" : t; }

  function chamar(endereco, dados, opcoes) {
    return fetch(endereco, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
      body: JSON.stringify(dados || {})
    }).then(function (r) {
      // 403 sem JSON é a sessão que terminou (saiu da conta, ou a proteção contra envio forjado recusou o pedido).
      // Nada do que já estava no quadro se perdeu; só este gesto não foi gravado.
      if (r.status === 401 || r.status === 403) { var e = new Error(); e.sessao = true; throw e; }
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok || j.erro) throw new Error(j.erro || "");
        return j;
      });
    }).then(function (j) {
      if (j.rotulos) D.rotulos = j.rotulos;
      if (j.gaveta) D.gaveta = j.gaveta;
      if (j.estado) { E = j.estado; atualizar(opcoes || {}); }
      return j;
    }).catch(function (erro) {
      if (erro.sessao) {
        var volta = location.pathname + location.search + location.hash;
        aviso("Sua sessão terminou, e este último passo não foi salvo. O resto do quadro está guardado.", true,
              function () { location.href = D.urls.entrar + "?next=" + encodeURIComponent(volta); }, "Entrar de novo", true);
      } else {
        aviso(erro.message || "Não foi possível salvar. Confira a conexão e tente de novo.", true);
      }
      atualizar({ semTexto: true });
      return null;
    });
  }

  function aviso(mensagem, erro, acao, rotuloDaAcao, fica) {
    var antigo = document.getElementById("mc-aviso");
    if (antigo) antigo.remove();
    var a = el("div", { "class": "aviso-flutuante", id: "mc-aviso", role: erro ? "alert" : "status" },
               [icone(erro ? "bi-exclamation-triangle" : "bi-check-circle"), el("span", {}, mensagem)]);
    if (acao) {
      var b = el("button", { type: "button", "class": "desfazer ms-auto" }, rotuloDaAcao || "Desfazer");
      b.addEventListener("click", function () { a.remove(); acao(); });
      a.appendChild(b);
    }
    document.body.appendChild(a);
    if (fica) return;  // o aviso de sessão não some sozinho: sem ele, a pessoa não sabe por que nada grava
    var t = setTimeout(function () { a.remove(); }, erro ? 9000 : 6000);
    a.addEventListener("mouseenter", function () { clearTimeout(t); });
  }

  function atualizar(opcoes) {
    if (vista === "quadro") desenharQuadro();
    else if (vista === "rede") desenharRede();
    else if (!opcoes.semTexto) desenharTexto();
    desenharGaveta();
  }

  // A ordem em que se lê um quadro: de cima para baixo e, na mesma faixa, da esquerda para a direita.
  // É a mesma regra do servidor (`quadro.em_ordem_de_leitura`), para o texto baixado sair igual ao da tela.
  function emOrdem(itens) {
    var resto = itens.slice().sort(function (a, b) { return a.y - b.y || a.x - b.x; });
    var ordem = [];
    while (resto.length) {
      var topo = resto[0].y;
      var faixa = resto.filter(function (i) { return i.y - topo < 60; });
      ordem = ordem.concat(faixa.slice().sort(function (a, b) { return a.x - b.x; }));
      resto = resto.filter(function (i) { return faixa.indexOf(i) < 0; });
    }
    return ordem;
  }

  function linhaDaSeta(s) {
    var outro = cartao(s.destino);
    var rotulo = s.rotulo || "Liga a";
    rotulo = rotulo.charAt(0).toUpperCase() + rotulo.slice(1);
    return rotulo + (s.sentido === "ambos" ? " ↔ " : " → ") + (outro ? outro.resumo : "") +
      (s.sentido === "nenhum" ? " (sem direção)" : "") + (s.duvida ? " (dúvida)" : "");
  }

  function secoes() {
    var lista = emOrdem(E.areas).map(function (a) {
      return { titulo: a.titulo, area: a, cartoes: emOrdem(E.cartoes.filter(function (c) { return c.area === a.id; })) };
    });
    var soltos = E.cartoes.filter(function (c) { return !c.area; });
    if (soltos.length || !E.areas.length) {
      lista.push({ titulo: E.areas.length ? "Fora das áreas" : "Cartões", area: null, cartoes: emOrdem(soltos) });
    }
    return lista;
  }

  function vizinhos(id) {
    var v = {};
    v[id] = true;
    E.setas.forEach(function (s) {
      if (s.origem === id) v[s.destino] = true;
      if (s.destino === id) v[s.origem] = true;
    });
    return v;
  }

  // ------------------------------------------------------------ quadro

  function aplicarVista() {
    mundo.style.transform = "translate(" + vq.x + "px," + vq.y + "px) scale(" + vq.s + ")";
    // Grade mais espaçada quando o zoom se afasta: pontinho demais vira chuvisco e suja a tela.
    var passo = 24 * vq.s;
    while (passo < 16) passo *= 2;
    palco.style.backgroundSize = passo + "px " + passo + "px";
    palco.style.backgroundPosition = vq.x + "px " + vq.y + "px";
    palco.classList.toggle("mc-longe", vq.s < 0.6);
    palco.classList.toggle("mc-muito-longe", vq.s < 0.35);
    zoomValor.textContent = Math.round(vq.s * 100) + "%";
  }

  function paraMundo(cx, cy) {
    var r = palco.getBoundingClientRect();
    return { x: (cx - r.left - vq.x) / vq.s, y: (cy - r.top - vq.y) / vq.s };
  }

  function centroDaVista() {
    var r = palco.getBoundingClientRect();
    if (!r.width) return { x: 40, y: 40 };
    return paraMundo(r.left + r.width / 2, r.top + r.height / 2);
  }

  function zoomEm(fator, cx, cy) {
    var s = Math.min(2, Math.max(0.2, vq.s * fator)), k = s / vq.s;
    vq.x = cx - (cx - vq.x) * k;
    vq.y = cy - (cy - vq.y) * k;
    vq.s = s;
    aplicarVista();
  }

  function caixa(id) {
    var d = camadaCartoes.querySelector('[data-cartao="' + id + '"]');
    return d ? { x: d.offsetLeft, y: d.offsetTop, w: d.offsetWidth, h: d.offsetHeight } : null;
  }

  function ajustar() {
    var caixas = E.areas.map(function (a) { return { x: a.x, y: a.y, w: a.largura, h: a.recolhida ? 52 : a.altura }; });
    E.cartoes.forEach(function (c) { caixas.push(caixa(c.id) || { x: c.x, y: c.y, w: c.largura, h: 100 }); });
    var r = palco.getBoundingClientRect();
    if (!caixas.length || !r.width) { vq = { x: 40, y: 40, s: 1 }; aplicarVista(); return; }
    var x0 = Math.min.apply(null, caixas.map(function (b) { return b.x; }));
    var y0 = Math.min.apply(null, caixas.map(function (b) { return b.y; }));
    var x1 = Math.max.apply(null, caixas.map(function (b) { return b.x + b.w; }));
    var y1 = Math.max.apply(null, caixas.map(function (b) { return b.y + b.h; }));
    var s = Math.max(0.2, Math.min(1, (r.width - 60) / (x1 - x0), (r.height - 60) / (y1 - y0)));
    vq = { s: s, x: (r.width - (x1 - x0) * s) / 2 - x0 * s, y: (r.height - (y1 - y0) * s) / 2 - y0 * s };
    aplicarVista();
  }

  function mostrarCartao(id) {
    var c = cartao(id);
    if (!c) return;
    mostrarVista("quadro");
    var r = palco.getBoundingClientRect(), b = caixa(id) || { x: c.x, y: c.y, w: c.largura, h: 100 };
    vq.x = r.width / 2 - (b.x + b.w / 2) * vq.s;
    vq.y = r.height / 2 - (b.y + b.h / 2) * vq.s;
    aplicarVista();
    selecionado = id;
    aplicarFoco();
    var d = camadaCartoes.querySelector('[data-cartao="' + id + '"]');
    if (d) d.focus({ preventScroll: true });
  }

  function desenharQuadro() {
    if (gesto) { pendente = true; return; }
    camadaAreas.textContent = "";
    camadaCartoes.textContent = "";
    var recolhidas = {};
    E.areas.forEach(function (a) {
      if (a.recolhida) recolhidas[a.id] = true;
      var n = E.cartoes.filter(function (c) { return c.area === a.id; }).length;
      var div = el("div", {
        "class": "mc-area" + (a.recolhida ? " recolhida" : ""), "data-area": a.id,
        style: "left:" + a.x + "px;top:" + a.y + "px;width:" + a.largura + "px;height:" + a.altura + "px"
      });
      div.appendChild(el("div", { "class": "mc-area-topo", title: "Arraste para mover a área com os cartões dela" }, [
        el("div", { "class": "mc-area-titulo" }, a.titulo),
        el("span", { "class": "mc-area-contagem" }, n + (n === 1 ? " cartão" : " cartões")),
        el("button", { type: "button", "class": "mc-icone-botao", "data-area-acao": "recolher",
                       "aria-label": a.recolhida ? "Abrir a área " + a.titulo : "Recolher a área " + a.titulo,
                       "aria-expanded": a.recolhida ? "false" : "true" },
           icone(a.recolhida ? "bi-chevron-down" : "bi-chevron-up")),
        el("button", { type: "button", "class": "mc-icone-botao", "data-area-acao": "menu",
                       "aria-label": "Mais opções da área " + a.titulo }, icone("bi-three-dots"))
      ]));
      div.appendChild(el("div", { "class": "mc-area-alca", title: "Arraste para mudar o tamanho" }));
      camadaAreas.appendChild(div);
    });
    E.cartoes.forEach(function (c) {
      if (c.area && recolhidas[c.area]) return;
      var t = TIPOS[c.tipo];
      var div = el("div", {
        "class": "mc-cartao", "data-cartao": c.id, "data-tipo": c.tipo, tabindex: "0", role: "button",
        "aria-label": t.rotulo + ": " + c.resumo + ". Enter para editar.",
        style: "left:" + c.x + "px;top:" + c.y + "px;width:" + c.largura + "px"
      }, [
        el("div", { "class": "mc-tipo" }, [icone(t.icone), " " + t.rotulo]),
        el("div", { "class": "mc-texto" }, c.texto || c.nota_titulo)
      ]);
      if (c.nota) div.appendChild(el("a", { "class": "mc-longo", href: url("nota", c.nota) }, [icone("bi-file-text"), " Texto longo"]));
      div.appendChild(el("button", { type: "button", "class": "mc-alca", tabindex: "-1",
                                     "aria-label": "Ligar a outro cartão", title: "Arraste até outro cartão para ligar" }));
      camadaCartoes.appendChild(div);
    });
    desenharSetas();
    aplicarFoco();
    dica.hidden = E.cartoes.length >= 3;
  }

  function borda(b, px, py) {
    var cx = b.x + b.w / 2, cy = b.y + b.h / 2, dx = px - cx, dy = py - cy;
    if (!dx && !dy) return { x: cx, y: cy };
    var k = Math.min(dx ? (b.w / 2 + 5) / Math.abs(dx) : Infinity, dy ? (b.h / 2 + 5) / Math.abs(dy) : Infinity);
    return { x: cx + dx * k, y: cy + dy * k };
  }

  function desenharSetas() {
    camadaSetas.textContent = "";
    E.setas.forEach(function (s) {
      var a = caixa(s.origem), b = caixa(s.destino);
      if (!a || !b) return;
      var p1 = borda(a, b.x + b.w / 2, b.y + b.h / 2), p2 = borda(b, a.x + a.w / 2, a.y + a.h / 2);
      var d = "M" + p1.x + "," + p1.y + " L" + p2.x + "," + p2.y;
      var g = svg("g", { "class": "mc-seta" + (s.duvida ? " duvida" : ""), "data-seta": s.id });
      g.appendChild(svg("path", { "class": "mc-seta-linha", d: d }));
      g.appendChild(svg("path", { "class": "mc-seta-alvo", d: d }));
      if (s.rotulo || s.duvida) {
        var t = svg("text", { "class": "mc-seta-rotulo", x: (p1.x + p2.x) / 2, y: (p1.y + p2.y) / 2 - 6, "text-anchor": "middle" });
        t.textContent = (s.rotulo || "") + (s.duvida ? " (dúvida)" : "");
        g.appendChild(t);
      }
      camadaSetas.appendChild(g);
    });
  }

  function aplicarFoco() {
    var v = selecionado && cartao(selecionado) ? vizinhos(selecionado) : null;
    if (!v) selecionado = null;
    camadaCartoes.querySelectorAll(".mc-cartao").forEach(function (d) {
      var id = +d.dataset.cartao, c = cartao(id);
      d.classList.toggle("selecionado", id === selecionado);
      d.classList.toggle("esmaecido", v ? !v[id] : !!ocultos[c.tipo]);
    });
    camadaSetas.querySelectorAll(".mc-seta").forEach(function (g) {
      var s = seta(+g.dataset.seta);
      var ativa = !!v && (s.origem === selecionado || s.destino === selecionado);
      var fora = v ? !ativa : !!(ocultos[cartao(s.origem).tipo] || ocultos[cartao(s.destino).tipo]);
      g.classList.toggle("ativa", ativa);
      g.classList.toggle("esmaecida", fora);
      var linha = g.querySelector(".mc-seta-linha"), ponta = "url(#mc-ponta" + (ativa ? "-ativa" : "") + ")";
      if (s.sentido !== "nenhum") linha.setAttribute("marker-end", ponta); else linha.removeAttribute("marker-end");
      if (s.sentido === "ambos") linha.setAttribute("marker-start", ponta); else linha.removeAttribute("marker-start");
    });
    camadaAreas.querySelectorAll(".mc-area").forEach(function (a) { a.classList.toggle("esmaecida", !!v); });
  }

  // Dois toques seguidos no mesmo lugar valem como duplo clique — no mouse e no dedo.
  var ultimoToque = { t: 0 };
  function duplo(alvo, ev) {
    var agora = Date.now();
    var foi = agora - ultimoToque.t < 400 && ultimoToque.alvo === alvo &&
      Math.abs(ev.clientX - ultimoToque.x) + Math.abs(ev.clientY - ultimoToque.y) < 24;
    ultimoToque = foi ? { t: 0 } : { t: agora, alvo: alvo, x: ev.clientX, y: ev.clientY };
    return foi;
  }

  palco.addEventListener("pointerdown", function (ev) {
    if (ev.button > 0 || ev.target.closest(".mc-flutua, a, button:not(.mc-alca), input, textarea, select, [contenteditable]")) return;
    ponteiros[ev.pointerId] = { x: ev.clientX, y: ev.clientY };
    var ids = Object.keys(ponteiros);
    if (ids.length === 2) {
      var a = ponteiros[ids[0]], b = ponteiros[ids[1]];
      if (gesto && gesto.el) gesto.el.classList.remove("arrastado");
      gesto = { tipo: "pinca", d0: Math.hypot(a.x - b.x, a.y - b.y) || 1, s0: vq.s };
      return;
    }
    var p = paraMundo(ev.clientX, ev.clientY);
    var alca = ev.target.closest(".mc-alca");
    var cartaoEl = ev.target.closest(".mc-cartao");
    var areaEl = ev.target.closest(".mc-area");
    var base = { cx: ev.clientX, cy: ev.clientY, moveu: false };
    if (alca && cartaoEl) {
      gesto = Object.assign(base, { tipo: "seta", origem: +cartaoEl.dataset.cartao });
    } else if (cartaoEl) {
      var c = cartao(+cartaoEl.dataset.cartao);
      gesto = Object.assign(base, { tipo: "cartao", el: cartaoEl, c: c, dx: p.x - c.x, dy: p.y - c.y, x: c.x, y: c.y });
    } else if (areaEl && ev.target.closest(".mc-area-alca")) {
      var ar = area(+areaEl.dataset.area);
      gesto = Object.assign(base, { tipo: "tamanho", a: ar, el: areaEl, x0: p.x, y0: p.y, w: ar.largura, h: ar.altura });
    } else if (areaEl && ev.target.closest(".mc-area-topo")) {
      var ar2 = area(+areaEl.dataset.area);
      var filhos = E.cartoes.filter(function (k) { return k.area === ar2.id; }).map(function (k) {
        return { c: k, el: camadaCartoes.querySelector('[data-cartao="' + k.id + '"]') };
      });
      gesto = Object.assign(base, { tipo: "area", a: ar2, el: areaEl, dx: p.x - ar2.x, dy: p.y - ar2.y, x: ar2.x, y: ar2.y, filhos: filhos });
    } else {
      gesto = Object.assign(base, { tipo: "mover", vx: vq.x, vy: vq.y });
    }
    ev.preventDefault();
  });

  function aoMover(ev) {
    if (ponteiros[ev.pointerId]) ponteiros[ev.pointerId] = { x: ev.clientX, y: ev.clientY };
    if (!gesto || vista !== "quadro") return;
    if (gesto.tipo === "pinca") {
      var ids = Object.keys(ponteiros);
      if (ids.length < 2) return;
      var a = ponteiros[ids[0]], b = ponteiros[ids[1]], r = palco.getBoundingClientRect();
      var alvo = gesto.s0 * Math.hypot(a.x - b.x, a.y - b.y) / gesto.d0;
      zoomEm(alvo / vq.s, (a.x + b.x) / 2 - r.left, (a.y + b.y) / 2 - r.top);
      return;
    }
    if (!gesto.moveu && Math.abs(ev.clientX - gesto.cx) + Math.abs(ev.clientY - gesto.cy) < 4) return;
    gesto.moveu = true;
    var p = paraMundo(ev.clientX, ev.clientY);
    if (gesto.tipo === "mover") {
      palco.classList.add("movendo");
      vq.x = gesto.vx + ev.clientX - gesto.cx;
      vq.y = gesto.vy + ev.clientY - gesto.cy;
      aplicarVista();
    } else if (gesto.tipo === "cartao") {
      gesto.el.classList.add("arrastado");
      gesto.x = Math.round(p.x - gesto.dx);
      gesto.y = Math.round(p.y - gesto.dy);
      gesto.el.style.left = gesto.x + "px";
      gesto.el.style.top = gesto.y + "px";
      desenharSetas();
      aplicarFoco();
    } else if (gesto.tipo === "area") {
      var nx = Math.round(p.x - gesto.dx), ny = Math.round(p.y - gesto.dy);
      gesto.el.style.left = nx + "px";
      gesto.el.style.top = ny + "px";
      gesto.filhos.forEach(function (f) {
        if (!f.el) return;
        f.el.style.left = f.c.x + nx - gesto.a.x + "px";
        f.el.style.top = f.c.y + ny - gesto.a.y + "px";
      });
      gesto.x = nx; gesto.y = ny;
      desenharSetas();
      aplicarFoco();
    } else if (gesto.tipo === "tamanho") {
      gesto.w = Math.max(240, Math.round(gesto.a.largura + p.x - gesto.x0));
      gesto.h = Math.max(120, Math.round(gesto.a.altura + p.y - gesto.y0));
      gesto.el.style.width = gesto.w + "px";
      gesto.el.style.height = gesto.h + "px";
    } else if (gesto.tipo === "seta") {
      var o = caixa(gesto.origem);
      rascunho.setAttribute("d", "M" + (o.x + o.w) + "," + (o.y + o.h / 2) + " L" + p.x + "," + p.y);
      camadaCartoes.querySelectorAll(".alvo-da-seta").forEach(function (d) { d.classList.remove("alvo-da-seta"); });
      var sob = document.elementFromPoint(ev.clientX, ev.clientY);
      var alvoEl = sob && sob.closest(".mc-cartao");
      if (alvoEl && +alvoEl.dataset.cartao !== gesto.origem) alvoEl.classList.add("alvo-da-seta");
    }
  }

  function aoSoltar(ev) {
    delete ponteiros[ev.pointerId];
    var g = gesto;
    if (!g || vista !== "quadro") { gesto = null; return; }
    if (g.tipo === "pinca") { if (!Object.keys(ponteiros).length) gesto = null; return; }
    gesto = null;
    palco.classList.remove("movendo");
    if (g.tipo === "cartao") {
      g.el.classList.remove("arrastado");
      if (g.moveu) { g.c.x = g.x; g.c.y = g.y; chamar(url("cartao", g.c.id), { x: g.x, y: g.y }); }
      else if (duplo("c" + g.c.id, ev)) editarCartao(g.c.id);
      else { selecionado = selecionado === g.c.id ? null : g.c.id; aplicarFoco(); fecharPop(); }
    } else if (g.tipo === "area") {
      if (g.moveu) chamar(url("area", g.a.id), { x: g.x, y: g.y });
      else if (duplo("a" + g.a.id, ev)) renomearArea(g.a.id);
    } else if (g.tipo === "tamanho") {
      if (g.moveu) chamar(url("area", g.a.id), { x: g.a.x, y: g.a.y, largura: g.w, altura: g.h });
    } else if (g.tipo === "seta") {
      rascunho.setAttribute("d", "");
      camadaCartoes.querySelectorAll(".alvo-da-seta").forEach(function (d) { d.classList.remove("alvo-da-seta"); });
      var sob = document.elementFromPoint(ev.clientX, ev.clientY);
      var alvoEl = sob && sob.closest(".mc-cartao");
      if (alvoEl && +alvoEl.dataset.cartao !== g.origem) {
        chamar(D.urls.setas, { origem: g.origem, destino: +alvoEl.dataset.cartao }).then(function (j) {
          if (j) abrirPopSeta(j.id);
        });
      } else if (!g.moveu) {
        selecionado = g.origem;
        aplicarFoco();
      }
    } else if (g.tipo === "mover" && !g.moveu) {
      if (ev.target.closest && ev.target.closest(".mc-seta")) {
        abrirPopSeta(+ev.target.closest(".mc-seta").dataset.seta);
      } else if (duplo("vazio", ev)) {
        var p = paraMundo(ev.clientX, ev.clientY);
        novoCartao(Math.round(p.x - 120), Math.round(p.y - 24));
      } else {
        fecharPop();
        if (selecionado) { selecionado = null; aplicarFoco(); }
      }
    }
    if (pendente) { pendente = false; desenharQuadro(); }
  }

  palco.addEventListener("wheel", function (ev) {
    if (ev.target.closest(".mc-gaveta, .mc-pop")) return;
    ev.preventDefault();
    var r = palco.getBoundingClientRect();
    if (ev.shiftKey) { vq.x -= ev.deltaY; aplicarVista(); return; }
    zoomEm(Math.exp(-ev.deltaY * (ev.ctrlKey ? 0.01 : 0.0015)), ev.clientX - r.left, ev.clientY - r.top);
  }, { passive: false });

  palco.addEventListener("click", function (ev) {
    var b = ev.target.closest("[data-area-acao]");
    if (b) {
      var a = area(+b.closest(".mc-area").dataset.area);
      if (b.dataset.areaAcao === "recolher") chamar(url("area", a.id), { recolhida: !a.recolhida });
      else menuDaArea(a, b);
      return;
    }
    var z = ev.target.closest("[data-zoom]");
    if (z) {
      var r = palco.getBoundingClientRect();
      if (z.dataset.zoom === "ajustar") ajustar();
      else if (z.dataset.zoom === "1") zoomEm(1 / vq.s, r.width / 2, r.height / 2);
      else zoomEm(z.dataset.zoom === "+" ? 1.25 : 0.8, r.width / 2, r.height / 2);
    }
  });

  // Teclado: Enter edita o cartão em foco, setas do teclado o movem, Esc limpa o foco.
  var moverDepois = null;
  palco.addEventListener("keydown", function (ev) {
    var d = ev.target.closest && ev.target.closest(".mc-cartao");
    if (!d || ev.target !== d) return;
    var c = cartao(+d.dataset.cartao);
    if (ev.key === "Enter") { ev.preventDefault(); editarCartao(c.id); return; }
    if (ev.key === " ") { ev.preventDefault(); selecionado = selecionado === c.id ? null : c.id; aplicarFoco(); return; }
    var passos = { ArrowLeft: [-20, 0], ArrowRight: [20, 0], ArrowUp: [0, -20], ArrowDown: [0, 20] }[ev.key];
    if (!passos) return;
    ev.preventDefault();
    c.x += passos[0]; c.y += passos[1];
    d.style.left = c.x + "px"; d.style.top = c.y + "px";
    desenharSetas(); aplicarFoco();
    clearTimeout(moverDepois);
    moverDepois = setTimeout(function () {
      chamar(url("cartao", c.id), { x: c.x, y: c.y }).then(function () {
        var de = camadaCartoes.querySelector('[data-cartao="' + c.id + '"]');
        if (de) de.focus({ preventScroll: true });
      });
    }, 500);
  });

  // ------------------------------------------------------------ painel do cartão

  function fecharPainel() {
    var p = document.getElementById("painelLateral");
    if (p) p.remove();
  }

  function abrirPainel(titulo, corpo, rodape) {
    fecharPainel();
    var wrap = el("div", { "class": "painel-lateral largo", id: "painelLateral", role: "dialog", "aria-modal": "true", "aria-label": titulo });
    var folha = el("div", { "class": "folha", role: "document" }, [el("header", {}, el("h2", { "class": "m-0" }, titulo)), corpo, rodape]);
    wrap.appendChild(el("div", { "class": "veu" }));
    wrap.appendChild(folha);
    wrap.querySelector(".veu").addEventListener("click", fecharPainel);
    document.body.appendChild(wrap);
    return wrap;
  }

  function campoDeTipo(atual) {
    var grade = el("div", { "class": "mc-tipos-escolha", role: "radiogroup", "aria-label": "Tipo do cartão" });
    D.tipos.forEach(function (t) {
      var input = el("input", { type: "radio", name: "mc-tipo", value: t.valor });
      if (t.valor === atual) input.checked = true;
      grade.appendChild(el("label", { "class": "mc-tipo-opcao", "data-tipo": t.valor }, [input, icone(t.icone), t.rotulo]));
    });
    return grade;
  }

  function formularioDoCartao(c, salvar) {
    var corpo = el("div", { "class": "corpo" });
    var area = el("textarea", { "class": "form-control campo-nota", id: "mc-texto-cartao", rows: "6", maxlength: "2000",
                                placeholder: "O que você observou, pensou ou pretende fazer…", style: "min-height:9rem" });
    area.value = c ? c.texto : "";
    var erro = el("div", { "class": "invalid-feedback d-block", hidden: "" });
    corpo.appendChild(el("label", { "class": "form-label", "for": "mc-texto-cartao" }, "Texto do cartão"));
    corpo.appendChild(area);
    corpo.appendChild(erro);
    corpo.appendChild(el("p", { "class": "form-text small mb-3" }, "Curto, um pensamento por cartão. Para escrever mais, abra o texto longo."));
    corpo.appendChild(el("div", { "class": "form-label" }, "Tipo"));
    corpo.appendChild(campoDeTipo(c ? c.tipo : "livre"));

    if (c) {
      var ligadas = E.setas.filter(function (s) { return s.origem === c.id || s.destino === c.id; });
      corpo.appendChild(el("div", { "class": "form-label mt-3" }, ligadas.length ? "Ligações" : "Sem ligações ainda — arraste a bolinha do cartão até outro."));
      ligadas.forEach(function (s) {
        var outro = cartao(s.origem === c.id ? s.destino : s.origem);
        var b = el("button", { type: "button", "class": "btn btn-sm btn-outline-secondary w-100 text-start mb-1" },
                   (s.origem === c.id ? (s.rotulo || "liga a") + " → " : "← " + (s.rotulo || "liga a") + " · ") + curto(outro.resumo, 60) + (s.duvida ? " (dúvida)" : ""));
        b.addEventListener("click", function () { fecharPainel(); mostrarCartao(c.id); abrirPopSeta(s.id); });
        corpo.appendChild(b);
      });
    }

    var rodape = el("footer", {});
    if (c) {
      var arquivar = el("button", { type: "button", "class": "btn btn-outline-secondary me-auto" }, [icone("bi-archive"), " Arquivar"]);
      arquivar.addEventListener("click", function () { arquivarCartao(c.id); });
      var longo = el("button", { type: "button", "class": "btn btn-outline-secondary" }, [icone("bi-file-text"), c.nota ? " Abrir texto longo" : " Escrever texto longo"]);
      longo.addEventListener("click", function () { crescer(c); });
      rodape.appendChild(arquivar);
      rodape.appendChild(longo);
    }
    var cancelar = el("button", { type: "button", "class": "btn btn-outline-secondary" + (c ? "" : " ms-auto") }, "Cancelar");
    cancelar.addEventListener("click", fecharPainel);
    var ok = el("button", { type: "button", "class": "btn btn-primary" }, "Salvar");
    rodape.appendChild(cancelar);
    rodape.appendChild(ok);

    function enviar() {
      var valor = area.value.trim();
      var tipo = (corpo.querySelector('input[name="mc-tipo"]:checked') || {}).value || "livre";
      if (!valor && !(c && c.nota)) {
        erro.textContent = "Escreva alguma coisa no cartão.";
        erro.hidden = false;
        area.classList.add("is-invalid");
        area.focus();
        return;
      }
      ok.disabled = true;
      salvar(valor, tipo).then(function (j) { ok.disabled = false; if (j) fecharPainel(); });
    }
    ok.addEventListener("click", enviar);
    area.addEventListener("keydown", function (ev) { if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) enviar(); });
    return { corpo: corpo, rodape: rodape, foco: area };
  }

  function novoCartao(x, y) {
    if (x === undefined) { var m = centroDaVista(); x = Math.round(m.x - 120); y = Math.round(m.y - 40); }
    var f = formularioDoCartao(null, function (valor, tipo) {
      return chamar(D.urls.cartoes, { texto: valor, tipo: tipo, x: x, y: y }).then(function (j) {
        if (j) { selecionado = j.id; aplicarFoco(); }
        return j;
      });
    });
    abrirPainel("Novo cartão", f.corpo, f.rodape);
    f.foco.focus();
  }

  function editarCartao(id) {
    var c = cartao(id);
    if (!c) return;
    var f = formularioDoCartao(c, function (valor, tipo) {
      return chamar(url("cartao", id), { texto: valor, tipo: tipo });
    });
    abrirPainel(TIPOS[c.tipo].rotulo, f.corpo, f.rodape);
    f.foco.focus();
  }

  function arquivarCartao(id) {
    chamar(url("arquivar", id), {}).then(function (j) {
      if (!j) return;
      fecharPainel();
      if (selecionado === id) selecionado = null;
      aviso("Cartão arquivado. Ele continua guardado.", false, function () { chamar(url("restaurar", id), {}); });
    });
  }

  function crescer(c) {
    var volta = location.pathname + location.search + location.hash;
    if (c.nota) { location.href = url("nota_editar", c.nota) + "?origem=" + encodeURIComponent(volta); return; }
    chamar(url("crescer", c.id), {}).then(function (j) {
      if (j) location.href = url("nota_editar", j.nota) + "?origem=" + encodeURIComponent(volta);
    });
  }

  // ------------------------------------------------------------ setas e áreas: o balão

  function fecharPop() {
    document.querySelectorAll(".mc-pop").forEach(function (p) { p.remove(); });
  }

  function posicionarPop(pop, mx, my) {
    // Medido depois de entrar na tela: o balão nunca passa da borda do quadro.
    var largura = palco.clientWidth, altura = palco.clientHeight;
    pop.style.left = Math.max(12, Math.min(largura - pop.offsetWidth - 12, vq.x + mx * vq.s - pop.offsetWidth / 2)) + "px";
    pop.style.top = Math.max(12, Math.min(altura - pop.offsetHeight - 12, vq.y + my * vq.s + 14)) + "px";
  }

  function abrirPopSeta(id) {
    fecharPop();
    var s = seta(id);
    if (!s) return;
    var a = caixa(s.origem), b = caixa(s.destino);
    var pop = el("div", { "class": "mc-flutua mc-pop", role: "dialog", "aria-label": "Ligação entre dois cartões" });
    pop.appendChild(el("div", { "class": "small text-muted mb-2" }, curto(cartao(s.origem).resumo, 40) + " → " + curto(cartao(s.destino).resumo, 40)));
    var rotulo = el("input", { "class": "form-control form-control-sm", id: "mc-rotulo", maxlength: "60", placeholder: "Ex.: sustenta", autocomplete: "off" });
    rotulo.value = s.rotulo;
    pop.appendChild(el("label", { "class": "form-label", "for": "mc-rotulo" }, "O que esta ligação diz"));
    pop.appendChild(rotulo);
    var chips = el("div", { "class": "mc-chips my-2" });
    D.rotulos.slice(0, 8).forEach(function (r) {
      var c = el("button", { type: "button", "aria-pressed": String(r === s.rotulo) }, r);
      c.addEventListener("click", function () { rotulo.value = r; salvar({ rotulo: r }); });
      chips.appendChild(c);
    });
    pop.appendChild(chips);
    var sentido = el("div", { "class": "segmentado mb-2", role: "group", "aria-label": "Direção" });
    [["ida", "→ Ida", "De um cartão para o outro"], ["ambos", "↔ Mútua", "Nos dois sentidos"],
     ["nenhum", "— Nenhuma", "Sem direção"]].forEach(function (o) {
      var bt = el("button", { type: "button", "aria-pressed": String(s.sentido === o[0]), title: o[2], "aria-label": o[2] }, o[1]);
      bt.addEventListener("click", function () { salvar({ sentido: o[0] }); });
      sentido.appendChild(bt);
    });
    pop.appendChild(sentido);
    var duvida = el("input", { type: "checkbox", "class": "form-check-input", id: "mc-duvida" });
    duvida.checked = s.duvida;
    duvida.addEventListener("change", function () { salvar({ duvida: duvida.checked }); });
    pop.appendChild(el("div", { "class": "form-check mb-2" }, [duvida, el("label", { "class": "form-check-label", "for": "mc-duvida" }, "É uma dúvida (linha tracejada)")]));
    var apagar = el("button", { type: "button", "class": "btn btn-sm btn-link text-danger p-0" }, "Apagar a ligação");
    apagar.addEventListener("click", function () {
      fecharPop();
      var copia = { origem: s.origem, destino: s.destino, rotulo: s.rotulo, sentido: s.sentido, duvida: s.duvida };
      chamar(url("seta_apagar", id), {}).then(function (j) {
        if (j) aviso("Ligação apagada.", false, function () { chamar(D.urls.setas, copia); });
      });
    });
    var pronto = el("button", { type: "button", "class": "btn btn-sm btn-primary ms-auto" }, "Pronto");
    pronto.addEventListener("click", function () { salvarRotulo(); fecharPop(); });
    pop.appendChild(el("div", { "class": "d-flex align-items-center" }, [apagar, pronto]));

    function salvar(dados) {
      return chamar(url("seta", id), dados).then(function (j) { if (j) abrirPopSeta(id); });
    }
    function salvarRotulo() {
      var atual = seta(id);
      if (atual && rotulo.value.trim() !== atual.rotulo) chamar(url("seta", id), { rotulo: rotulo.value });
    }
    rotulo.addEventListener("keydown", function (ev) { if (ev.key === "Enter") { salvarRotulo(); fecharPop(); } });
    rotulo.addEventListener("change", salvarRotulo);

    palco.appendChild(pop);
    if (a && b) posicionarPop(pop, (a.x + a.w / 2 + b.x + b.w / 2) / 2, (a.y + a.h / 2 + b.y + b.h / 2) / 2);
    rotulo.focus();
    selecionado = s.origem;
    aplicarFoco();
  }

  function menuDaArea(a, botao) {
    fecharPop();
    var pop = el("div", { "class": "mc-flutua mc-pop", role: "dialog", "aria-label": "Opções da área" });
    var renomear = el("button", { type: "button", "class": "dropdown-item" }, [icone("bi-pencil"), " Renomear"]);
    renomear.addEventListener("click", function () { fecharPop(); renomearArea(a.id); });
    var tirar = el("button", { type: "button", "class": "dropdown-item" }, [icone("bi-bounding-box"), " Tirar a moldura (os cartões ficam)"]);
    tirar.addEventListener("click", function () {
      fecharPop();
      var copia = { titulo: a.titulo, x: a.x, y: a.y, largura: a.largura, altura: a.altura };
      chamar(url("area_remover", a.id), {}).then(function (j) {
        if (j) aviso("Moldura tirada. Os cartões continuam no quadro.", false, function () {
          chamar(D.urls.areas, copia).then(function (k) {
            if (k && k.id) chamar(url("area", k.id), { x: copia.x, y: copia.y, largura: copia.largura, altura: copia.altura });
          });
        });
      });
    });
    pop.appendChild(renomear);
    pop.appendChild(tirar);
    palco.appendChild(pop);
    posicionarPop(pop, a.x + a.largura - 150, a.y + 30);
    renomear.focus();
  }

  function renomearArea(id) {
    var div = camadaAreas.querySelector('[data-area="' + id + '"] .mc-area-titulo');
    var a = area(id);
    if (!div || !a) return;
    var input = el("input", { "class": "form-control form-control-sm", maxlength: "80", "aria-label": "Nome da área" });
    input.value = a.titulo;
    div.textContent = "";
    div.appendChild(input);
    input.focus();
    input.select();
    var feito = false;
    function fim(salvar) {
      if (feito) return;
      feito = true;
      if (salvar && input.value.trim() && input.value.trim() !== a.titulo) chamar(url("area", id), { titulo: input.value.trim() });
      else desenharQuadro();
    }
    input.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter") fim(true);
      if (ev.key === "Escape") { ev.stopPropagation(); fim(false); }
    });
    input.addEventListener("blur", function () { fim(true); });
  }

  function novaArea() {
    var m = centroDaVista();
    chamar(D.urls.areas, { titulo: "Nova área", x: Math.round(m.x - 300), y: Math.round(m.y - 200) }).then(function (j) {
      if (j && j.id) renomearArea(j.id);
    });
  }

  // ------------------------------------------------------------ gaveta de notas

  function desenharGaveta() {
    var g = palco.querySelector(".mc-gaveta");
    if (!g) return;
    var lista = g.querySelector(".mc-lista");
    lista.textContent = "";
    var aqui = D.gaveta.filter(function (i) { return i.cartao && i.quadro === E.quadro.id; });
    var fora = D.gaveta.filter(function (i) { return !i.cartao; });
    var outro = D.gaveta.filter(function (i) { return i.cartao && i.quadro !== E.quadro.id; });
    function grupo(titulo, itens, rotulo, acao) {
      if (!itens.length) return;
      lista.appendChild(el("h3", {}, titulo));
      itens.forEach(function (i) {
        var b = el("button", { type: "button", "class": "btn btn-sm btn-outline-secondary" }, rotulo);
        b.addEventListener("click", function () { acao(i); });
        lista.appendChild(el("div", { "class": "mc-gaveta-item" }, [icone("bi-file-text"),
          el("span", {}, el("a", { href: url("nota", i.id) }, i.titulo)), b]));
      });
    }
    grupo("Neste quadro", aqui, "Mostrar", function (i) { mostrarCartao(i.cartao); });
    grupo("Fora do quadro", fora, "Pôr no quadro", colocar);
    grupo("Em outro quadro", outro, "Trazer", colocar);
    if (!D.gaveta.length) {
      lista.appendChild(el("p", { "class": "small text-muted p-2 mb-0" },
        "Nenhuma nota ainda. Um cartão vira nota quando você escreve o texto longo dele."));
    }
  }

  function colocar(item) {
    var m = centroDaVista();
    chamar(D.urls.colocar_nota, { nota: item.id, x: Math.round(m.x - 120), y: Math.round(m.y - 30) }).then(function (j) {
      if (j && j.id) { selecionado = j.id; aplicarFoco(); }
    });
  }

  function alternarGaveta(botao) {
    var g = palco.querySelector(".mc-gaveta");
    if (g) { g.remove(); botao.setAttribute("aria-expanded", "false"); return; }
    if (vista !== "quadro") mostrarVista("quadro");
    var fechar = el("button", { type: "button", "class": "mc-icone-botao", "aria-label": "Fechar as notas" }, icone("bi-x-lg"));
    fechar.addEventListener("click", function () { alternarGaveta(botao); });
    g = el("aside", { "class": "mc-flutua mc-gaveta", "aria-label": "Notas deste paciente" }, [
      el("header", {}, [el("h2", {}, "Notas"), fechar]),
      el("div", { "class": "mc-lista" }),
      el("footer", {}, [el("a", { href: D.urls.caderno }, "Todas as notas: busca e etiquetas")])
    ]);
    palco.appendChild(g);
    botao.setAttribute("aria-expanded", "true");
    desenharGaveta();
  }

  // ------------------------------------------------------------ rede

  // Arrumação por forças: ligados se atraem, todos se repelem, e o mais ligado é puxado para o centro.
  // Começa de uma espiral fixa (não aleatória), para a rede sair igual cada vez que se abre.
  function arrumar(nos, arestas) {
    var grau = {}, P = {}, k = 150;
    nos.forEach(function (c) { grau[c.id] = 0; });
    arestas.forEach(function (a) { grau[a.o]++; grau[a.d]++; });
    nos.slice().sort(function (a, b) { return grau[b.id] - grau[a.id] || a.id - b.id; }).forEach(function (c, i) {
      var ang = i * 2.39996, r = 70 * Math.sqrt(i);
      P[c.id] = { x: r * Math.cos(ang), y: r * Math.sin(ang) };
    });
    var ids = nos.map(function (c) { return c.id; });
    for (var it = 0; it < 260; it++) {
      var temp = 40 * (1 - it / 260) + 1, mov = {};
      ids.forEach(function (id) { mov[id] = { x: 0, y: 0 }; });
      for (var i = 0; i < ids.length; i++) {
        for (var j = i + 1; j < ids.length; j++) {
          var a = P[ids[i]], b = P[ids[j]], dx = a.x - b.x, dy = a.y - b.y, d2 = Math.max(dx * dx + dy * dy, 25);
          // Repulsão só de perto: de longe, ela jogava os cartões sem ligação para fora da tela.
          if (d2 > 9 * k * k) continue;
          var f = k * k / d2;
          mov[ids[i]].x += dx * f; mov[ids[i]].y += dy * f;
          mov[ids[j]].x -= dx * f; mov[ids[j]].y -= dy * f;
        }
      }
      arestas.forEach(function (e) {
        var a = P[e.o], b = P[e.d], dx = b.x - a.x, dy = b.y - a.y, d = Math.sqrt(dx * dx + dy * dy) || 1;
        var f = d / k;
        mov[e.o].x += dx * f; mov[e.o].y += dy * f;
        mov[e.d].x -= dx * f; mov[e.d].y -= dy * f;
      });
      ids.forEach(function (id) {
        var p = P[id], m = mov[id], g = 0.12 * (1 + grau[id]);
        m.x -= p.x * g; m.y -= p.y * g;
        var d = Math.sqrt(m.x * m.x + m.y * m.y) || 1, passo = Math.min(d, temp);
        p.x += m.x / d * passo; p.y += m.y / d * passo;
      });
    }
    return { P: P, grau: grau };
  }

  function aplicarVistaRede() {
    camadaRede.setAttribute("transform", "translate(" + vr.x + "," + vr.y + ") scale(" + vr.s + ")");
  }

  function ajustarRede() {
    var ids = Object.keys(posRede), r = rede.getBoundingClientRect();
    if (!ids.length || !r.width) return;
    var xs = ids.map(function (i) { return posRede[i].x; }), ys = ids.map(function (i) { return posRede[i].y; });
    var x0 = Math.min.apply(null, xs) - 80, x1 = Math.max.apply(null, xs) + 80;
    var y0 = Math.min.apply(null, ys) - 50, y1 = Math.max.apply(null, ys) + 70;
    var s = Math.max(0.2, Math.min(1.4, r.width / (x1 - x0), r.height / (y1 - y0)));
    vr = { s: s, x: (r.width - (x1 - x0) * s) / 2 - x0 * s, y: (r.height - (y1 - y0) * s) / 2 - y0 * s };
    aplicarVistaRede();
  }

  function desenharRede() {
    camadaRede.textContent = "";
    var info = rede.querySelector(".mc-info");
    if (info) info.remove();
    var nos = E.cartoes.filter(function (c) { return !ocultos[c.tipo]; });
    var dentro = {};
    nos.forEach(function (c) { dentro[c.id] = true; });
    var arestas = E.setas.filter(function (s) { return dentro[s.origem] && dentro[s.destino]; })
      .map(function (s) { return { o: s.origem, d: s.destino, s: s }; })
      .concat((E.ligacoes_de_nota || []).filter(function (l) { return dentro[l.origem] && dentro[l.destino]; })
      .map(function (l) { return { o: l.origem, d: l.destino, nota: true }; }));
    if (!nos.length) {
      var t = svg("text", { x: 24, y: 40, "class": "mc-rede-vazia" });
      t.textContent = E.cartoes.length ? "Nenhum cartão dos tipos escolhidos." : "Ainda não há cartões. Crie o primeiro no Quadro ou no Texto.";
      t.setAttribute("fill", "currentColor");
      camadaRede.appendChild(t);
      vr = { x: 0, y: 0, s: 1 };
      aplicarVistaRede();
      return;
    }
    var arrumacao = arrumar(nos, arestas);
    posRede = arrumacao.P;
    var v = selecionado && dentro[selecionado] ? vizinhos(selecionado) : null;
    arestas.forEach(function (a) {
      var p = posRede[a.o], q = posRede[a.d];
      var ativa = v && (a.o === selecionado || a.d === selecionado);
      camadaRede.appendChild(svg("line", {
        x1: p.x, y1: p.y, x2: q.x, y2: q.y,
        "class": "mc-aresta" + (a.nota ? " da-nota" : "") + (a.s && a.s.duvida ? " duvida" : "") +
          (ativa ? " ativa" : "") + (v && !ativa ? " esmaecida" : "")
      }));
      if (ativa && a.s && a.s.rotulo) {
        var rt = svg("text", { x: (p.x + q.x) / 2, y: (p.y + q.y) / 2 - 5, "text-anchor": "middle", "class": "mc-seta-rotulo" });
        rt.textContent = a.s.rotulo;
        camadaRede.appendChild(rt);
      }
    });
    nos.forEach(function (c) {
      var p = posRede[c.id], raio = 12 + Math.min(16, arrumacao.grau[c.id] * 3);
      var g = svg("g", { "class": "mc-no" + (c.id === selecionado ? " selecionado" : "") + (v && !v[c.id] ? " esmaecido" : ""),
                         "data-tipo": c.tipo, "data-cartao": c.id, transform: "translate(" + p.x + "," + p.y + ")" });
      g.appendChild(svg("circle", { r: raio }));
      var nome = svg("text", { y: raio + 15, "text-anchor": "middle" });
      nome.textContent = curto(c.resumo, 30);
      var tipo = svg("text", { y: raio + 29, "text-anchor": "middle", style: "fill:var(--mc-cor);font-size:11px;font-weight:600" });
      tipo.textContent = TIPOS[c.tipo].rotulo;
      g.appendChild(nome);
      g.appendChild(tipo);
      camadaRede.appendChild(g);
    });
    if (!ajustouRede) { ajustouRede = true; ajustarRede(); } else aplicarVistaRede();
    if (v) mostrarInfo(selecionado);
  }

  function mostrarInfo(id) {
    var c = cartao(id);
    if (!c) return;
    var antigo = rede.querySelector(".mc-info");
    if (antigo) antigo.remove();
    var ver = el("button", { type: "button", "class": "btn btn-sm btn-primary" }, [icone("bi-easel"), " Ver no quadro"]);
    ver.addEventListener("click", function () { mostrarCartao(id); });
    var editar = el("button", { type: "button", "class": "btn btn-sm btn-outline-secondary" }, "Editar");
    editar.addEventListener("click", function () { editarCartao(id); });
    var ligs = el("ul", { "class": "mc-ligacoes mb-2" });
    E.setas.filter(function (s) { return s.origem === id; }).forEach(function (s) { ligs.appendChild(el("li", {}, linhaDaSeta(s))); });
    var box = el("div", { "class": "mc-flutua mc-info", "data-tipo": c.tipo }, [
      el("span", { "class": "mc-selo" }, [icone(TIPOS[c.tipo].icone), " " + TIPOS[c.tipo].rotulo]),
      el("div", { "class": "mc-texto" }, c.texto || c.nota_titulo), ligs,
      el("div", { "class": "d-flex gap-2" }, [ver, editar])
    ]);
    rede.appendChild(box);
  }

  var gestoRede = null;
  rede.addEventListener("pointerdown", function (ev) {
    if (ev.target.closest(".mc-flutua")) return;
    gestoRede = { cx: ev.clientX, cy: ev.clientY, vx: vr.x, vy: vr.y, moveu: false };
  });
  function redeMover(ev) {
    if (!gestoRede || vista !== "rede") return;
    if (!gestoRede.moveu && Math.abs(ev.clientX - gestoRede.cx) + Math.abs(ev.clientY - gestoRede.cy) < 4) return;
    gestoRede.moveu = true;
    vr.x = gestoRede.vx + ev.clientX - gestoRede.cx;
    vr.y = gestoRede.vy + ev.clientY - gestoRede.cy;
    aplicarVistaRede();
  }
  function redeSoltar(ev) {
    var g = gestoRede;
    gestoRede = null;
    if (!g || g.moveu || vista !== "rede") return;
    var no = ev.target.closest && ev.target.closest(".mc-no");
    if (no) {
      var id = +no.dataset.cartao;
      if (duplo("r" + id, ev)) { mostrarCartao(id); return; }
      selecionado = selecionado === id ? null : id;
    } else {
      selecionado = null;
    }
    desenharRede();
  }
  rede.addEventListener("wheel", function (ev) {
    ev.preventDefault();
    var r = rede.getBoundingClientRect(), cx = ev.clientX - r.left, cy = ev.clientY - r.top;
    var s = Math.min(2.5, Math.max(0.2, vr.s * Math.exp(-ev.deltaY * 0.0015))), k = s / vr.s;
    vr = { s: s, x: cx - (cx - vr.x) * k, y: cy - (cy - vr.y) * k };
    aplicarVistaRede();
  }, { passive: false });
  rede.addEventListener("click", function (ev) {
    var z = ev.target.closest("[data-zoom]");
    if (!z) return;
    if (z.dataset.zoom === "ajustar") { ajustarRede(); return; }
    var r = rede.getBoundingClientRect(), f = z.dataset.zoom === "+" ? 1.25 : 0.8, s = Math.min(2.5, Math.max(0.2, vr.s * f)), k = s / vr.s;
    vr = { s: s, x: r.width / 2 - (r.width / 2 - vr.x) * k, y: r.height / 2 - (r.height / 2 - vr.y) * k };
    aplicarVistaRede();
  });

  // ------------------------------------------------------------ texto

  function crescerCampo(t) { t.style.height = "auto"; t.style.height = t.scrollHeight + 2 + "px"; }

  function seletorDeTipo(atual, aoMudar) {
    var s = el("select", { "class": "form-select form-select-sm", "aria-label": "Tipo do cartão" });
    D.tipos.forEach(function (t) {
      var o = el("option", { value: t.valor }, t.rotulo);
      if (t.valor === atual) o.selected = true;
      s.appendChild(o);
    });
    s.addEventListener("change", function () { aoMudar(s.value); });
    return s;
  }

  function paragrafo(c) {
    var p = el("div", { "class": "mc-paragrafo", "data-tipo": c.tipo, "data-cartao": c.id });
    var ic = icone(TIPOS[c.tipo].icone);
    ic.style.color = "var(--mc-cor)";
    var sel = seletorDeTipo(c.tipo, function (valor) {
      p.dataset.tipo = valor;
      ic.className = "bi " + TIPOS[valor].icone;
      chamar(url("cartao", c.id), { tipo: valor }, { semTexto: true });
    });
    var arq = el("button", { type: "button", "class": "mc-icone-botao ms-auto", "aria-label": "Arquivar este parágrafo", title: "Arquivar" }, icone("bi-archive"));
    arq.addEventListener("click", function () { arquivarCartao(c.id); });
    var ver = el("button", { type: "button", "class": "mc-icone-botao", "aria-label": "Ver no quadro", title: "Ver no quadro" }, icone("bi-easel"));
    ver.addEventListener("click", function () { mostrarCartao(c.id); });
    p.appendChild(el("div", { "class": "mc-paragrafo-topo" }, [ic, sel, arq, ver]));
    var ta = el("textarea", { "class": "mc-escrita", rows: "1", maxlength: "2000", "aria-label": "Texto do cartão" });
    ta.value = c.texto;
    ta.addEventListener("input", function () { crescerCampo(ta); });
    ta.addEventListener("blur", function () {
      var v = ta.value.trim();
      if (v === c.texto) return;
      if (!v) { ta.value = c.texto; crescerCampo(ta); aviso("O parágrafo não pode ficar vazio. Para tirá-lo, use Arquivar.", true); return; }
      c.texto = v;
      chamar(url("cartao", c.id), { texto: v }, { semTexto: true });
    });
    p.appendChild(ta);
    var saidas = E.setas.filter(function (s) { return s.origem === c.id; });
    if (saidas.length) {
      var ul = el("ul", { "class": "mc-ligacoes" });
      saidas.forEach(function (s) { ul.appendChild(el("li", {}, linhaDaSeta(s))); });
      p.appendChild(ul);
    }
    if (c.nota) p.appendChild(el("a", { "class": "small", href: url("nota", c.nota) }, [icone("bi-file-text"), " Texto longo"]));
    return p;
  }

  function paragrafoNovo(a) {
    var box = el("div", { "class": "mc-novo mt-2", "data-tipo": "livre", "data-novo-area": a ? a.id : "" });
    var ic = icone("bi-sticky");
    ic.style.color = "var(--mc-cor)";
    var sel = seletorDeTipo("livre", function (valor) { box.dataset.tipo = valor; ic.className = "bi " + TIPOS[valor].icone; });
    var ta = el("textarea", { "class": "mc-escrita", rows: "2", maxlength: "2000",
                              placeholder: "Escreva um parágrafo novo " + (a ? "em “" + a.titulo + "”" : "aqui") + "… (vira um cartão)",
                              "aria-label": "Parágrafo novo" + (a ? " em " + a.titulo : "") });
    var enviando = false;
    function enviar() {
      var v = ta.value.trim();
      if (!v || enviando) return;
      enviando = true;
      ta.value = "";  // antes de gravar: o redesenho não pode devolver ao campo o que já virou cartão
      chamar(D.urls.cartoes, { texto: v, tipo: sel.value, area: a ? a.id : "" }).then(function (j) {
        enviando = false;
        if (!j) { ta.value = v; crescerCampo(ta); return; }
        var novo = camadaTexto.querySelector('[data-novo-area="' + (a ? a.id : "") + '"] textarea');
        if (novo && (!document.activeElement || document.activeElement === document.body)) novo.focus();
      });
    }
    ta.addEventListener("input", function () { crescerCampo(ta); });
    ta.addEventListener("keydown", function (ev) { if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); enviar(); } });
    ta.addEventListener("blur", enviar);
    box.appendChild(el("div", { "class": "mc-paragrafo-topo" }, [ic, sel]));
    box.appendChild(ta);
    return box;
  }

  function desenharTexto() {
    // Quem está escrevendo não perde o lugar quando o texto é redesenhado (um parágrafo novo acabou de virar cartão).
    var ativo = document.activeElement, foco = null;
    if (ativo && camadaTexto.contains(ativo) && ativo.tagName === "TEXTAREA") {
      var dono = ativo.closest("[data-cartao], [data-novo-area]");
      foco = { seletor: dono.dataset.cartao ? '[data-cartao="' + dono.dataset.cartao + '"] textarea'
                        : '[data-novo-area="' + dono.dataset.novoArea + '"] textarea',
               valor: ativo.value, inicio: ativo.selectionStart, fim: ativo.selectionEnd };
    }
    camadaTexto.textContent = "";
    secoes().forEach(function (sec) {
      var s = el("section", { "class": "mc-secao" }, el("h2", {}, sec.titulo));
      sec.cartoes.forEach(function (c) { s.appendChild(paragrafo(c)); });
      s.appendChild(paragrafoNovo(sec.area));
      camadaTexto.appendChild(s);
    });
    camadaTexto.querySelectorAll("textarea").forEach(crescerCampo);
    // A letra serifada chega depois do primeiro desenho; medida com a letra de reserva, sobrava uma linha.
    if (document.fonts && document.fonts.ready) {
      document.fonts.ready.then(function () { camadaTexto.querySelectorAll("textarea").forEach(crescerCampo); });
    }
    var volta = foco && camadaTexto.querySelector(foco.seletor);
    if (volta) {
      if (volta.closest("[data-novo-area]")) volta.value = foco.valor;
      volta.focus({ preventScroll: true });
      volta.setSelectionRange(foco.inicio, foco.fim);
      crescerCampo(volta);
    }
  }

  function textoCorrido() {
    return secoes().map(function (sec) {
      var partes = sec.area ? ["# " + sec.titulo] : [];
      sec.cartoes.forEach(function (c) {
        var linhas = [TIPOS[c.tipo].rotulo + ": " + c.texto];
        E.setas.filter(function (s) { return s.origem === c.id; }).forEach(function (s) { linhas.push(linhaDaSeta(s)); });
        partes.push(linhas.join("\n"));
      });
      return partes.join("\n\n");
    }).filter(Boolean).join("\n\n") + "\n";
  }

  // ------------------------------------------------------------ vistas e barra

  function mostrarVista(v, semHistorico) {
    vista = v;
    palco.hidden = v !== "quadro";
    rede.hidden = v !== "rede";
    texto.hidden = v !== "texto";
    document.querySelectorAll("[data-vista]").forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.vista === v)); });
    document.querySelectorAll("[data-so-quadro]").forEach(function (b) { b.hidden = v !== "quadro"; });
    if (!semHistorico) history.replaceState(null, "", "#" + v);
    fecharPop();
    if (v === "quadro") {
      desenharQuadro();
      if (!ajustouQuadro) { ajustouQuadro = true; ajustar(); } else aplicarVista();
    } else if (v === "rede") {
      desenharRede();
    } else {
      desenharTexto();
    }
  }

  function atualizarFiltro() {
    var escondidos = D.tipos.filter(function (t) { return ocultos[t.valor]; }).length;
    var rotulo = document.querySelector("[data-filtro-rotulo]");
    if (rotulo) rotulo.textContent = escondidos ? "Tipos (" + (D.tipos.length - escondidos) + " de " + D.tipos.length + ")" : "Tipos";
    document.querySelectorAll("[data-filtro]").forEach(function (cx) { cx.checked = !ocultos[cx.dataset.filtro]; });
    if (vista === "quadro") aplicarFoco(); else if (vista === "rede") desenharRede();
  }

  document.querySelectorAll("[data-vista]").forEach(function (b) {
    b.addEventListener("click", function () { mostrarVista(b.dataset.vista); });
  });
  document.querySelectorAll("[data-filtro]").forEach(function (cx) {
    cx.addEventListener("change", function () { ocultos[cx.dataset.filtro] = !cx.checked; atualizarFiltro(); });
  });
  document.querySelectorAll("[data-acao]").forEach(function (b) {
    b.addEventListener("click", function () {
      var acao = b.dataset.acao;
      if (acao === "novo-cartao") {
        if (vista === "texto") {
          var campo = camadaTexto.querySelector(".mc-novo textarea");
          if (campo) { campo.focus(); return; }
        }
        novoCartao();
      } else if (acao === "nova-area") novaArea();
      else if (acao === "gaveta") alternarGaveta(b);
      else if (acao === "filtro-todos") { ocultos = {}; atualizarFiltro(); }
      else if (acao === "filtro-supervisao") {
        ocultos = {};
        D.tipos.forEach(function (t) { if (t.valor !== "supervisao") ocultos[t.valor] = true; });
        atualizarFiltro();
      } else if (acao === "copiar") {
        var t = textoCorrido();
        (navigator.clipboard ? navigator.clipboard.writeText(t) : Promise.reject()).then(
          function () { aviso("Texto copiado."); },
          function () { aviso("Não deu para copiar daqui. Use Baixar para a supervisão.", true); });
      }
    });
  });

  // Ouvintes da janela: este script roda de novo quando o painel lateral salva e troca o conteúdo da página;
  // por isso cada ouvinte é registrado uma vez só e chama a versão mais nova das funções.
  window.__mapaDoCaso = { mover: function (ev) { aoMover(ev); redeMover(ev); },
                          soltar: function (ev) { aoSoltar(ev); redeSoltar(ev); }, esc: function () {
    if (document.querySelector(".mc-pop")) { fecharPop(); return; }
    if (document.getElementById("painelLateral")) { fecharPainel(); return; }
    if (selecionado) { selecionado = null; if (vista === "quadro") aplicarFoco(); else if (vista === "rede") desenharRede(); }
  }, endereco: function () {
    var v = location.hash.slice(1);
    if (["quadro", "rede", "texto"].indexOf(v) >= 0 && v !== vista) mostrarVista(v, true);
  } };
  if (!window.__mapaDoCasoOuvintes) {
    window.__mapaDoCasoOuvintes = true;
    window.addEventListener("pointermove", function (ev) { window.__mapaDoCaso.mover(ev); });
    window.addEventListener("pointerup", function (ev) { window.__mapaDoCaso.soltar(ev); });
    window.addEventListener("pointercancel", function (ev) { window.__mapaDoCaso.soltar(ev); });
    document.addEventListener("keydown", function (ev) { if (ev.key === "Escape") window.__mapaDoCaso.esc(); });
    window.addEventListener("hashchange", function () { window.__mapaDoCaso.endereco(); });
  }

  // No celular, abre no Texto (ADR-152, item 11): é onde se lê e escreve com o dedo.
  var pedida = location.hash.slice(1);
  var inicial = ["quadro", "rede", "texto"].indexOf(pedida) >= 0 ? pedida
    : (window.matchMedia("(max-width: 767.98px)").matches ? "texto" : "quadro");
  mostrarVista(inicial, true);
})();
{% endverbatim %}
