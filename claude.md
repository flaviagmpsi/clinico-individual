# Contexto de geração de código — Hamilton Individual

Este arquivo é a instrução definitiva para escrever o código do projeto. Ele condensa as rodadas
de planejamento e de construção registradas em [complicacoes.md](complicacoes.md) (ADRs), [demandas.md](demandas.md)
(User Stories) e [documentacao.md](documentacao.md) (arquitetura).

> **Regra de ouro:** quando este arquivo e uma ADR discordarem, **a ADR vence** — ela tem o
> contexto e o porquê. Este arquivo é resumo operacional, não fonte da verdade.

## 0. Antes de mudar qualquer regra: conferir o conflito (ADR-168)

A Flávia manda pedidos em rodadas, muitas vezes **várias ao mesmo tempo**, em conversas e branches separadas. Uma
rodada não enxerga a outra, e foi assim que o Polaris acumulou regras que se contradizem (a sessão marcada antes da
hora, de uma rodada, quebrou o Painel, de outra). Por isso, em toda mudança:

1. **Antes de construir**, liste as decisões que o pedido toca: as ADRs publicadas **e** as das rodadas em andamento
   (`continuidade.md`, seção "Rodadas em andamento"). Para cada choque, mostre à Flávia os dois lados, com a ADR e a
   data de cada um. **Quem escolhe a prioridade é ela** — ela quer poder atualizar decisões antigas, mas sabendo quais.
   Nunca resolva sozinho por "a mais nova vence".
2. Separe **falha** de **conflito**. Código que faz diferente de uma decisão é falha: conserta-se para seguir a
   decisão. Duas decisões que dizem coisas diferentes é conflito: pergunta-se antes.
3. Ao começar a rodada, registre-a em "Rodadas em andamento" no `continuidade.md`: o que muda, as ADRs que cria ou
   revisa e as áreas que toca. Ao publicar, tire-a de lá.
4. A ADR nova diz no título o que **revisa** ou **revoga**, e a antiga ganha a marca na mesma entrega. Este arquivo e
   o `design/POLARIS_DESIGN.md` são atualizados **no mesmo commit** da mudança: resumo velho faz a rodada seguinte
   construir em cima da regra errada.
5. **Antes de unir uma branch à `main`**, confira de novo contra o que entrou na `main` desde que ela nasceu. Conflito
   aparece para a Flávia antes da união.
6. **Ao fechar**, as três conferências: regras contra regras (ADRs, este arquivo, o guia visual), telas contra o
   glossário e os componentes (3.2b a 3.2d), e comportamento contra as decisões (código antigo que supõe a regra velha).

---

## 1. O que estamos construindo

ERP para o **psicólogo clínico autônomo do mercado**. Um SaaS: muitos psicólogos, **sem vínculo
entre si**, usam a mesma aplicação,
cada um com isolamento total dos seus dados. ⚠️ **Não é produto da Allos nem para a Allos** — o
`hamilton-api` é referência de domínio e de interface, e nada mais. Ele gere uma
clínica com vários terapeutas, com coordenação e supervisão; aqui **não existe supervisor, e cada
assinante é uma ilha**.

**Problema central:** devolver tempo ao psicólogo. A referência é o prontuário — hoje ~20 minutos
de escrita após cada sessão.

**Requisito de produto, não estético:** a interface é simples, limpa e densa em informação útil.
O usuário não se perde. Herdado do Hamilton original (ADR-004).

## 2. Stack

| Camada | Escolha |
|---|---|
| Backend | Django, apps modulares por domínio |
| Banco | Neon (PostgreSQL), com Row-Level Security |
| Deploy | Render — ⚠️ **disco efêmero**, `MEDIA_ROOT` some a cada deploy |
| Arquivos grandes | Object storage (áudio) |
| Arquivos jurídicos | Bytes no Postgres (contrato, PDF, comprovante) |
| Assinatura | Asaas — cartão e PIX Automático |
| Cadastro | CRP obrigatório. Registro do CFP consultável em `cadastro.cfp.org.br` |
| IA | OpenAI (Whisper + chat), atrás de adaptador: `prontuarios/ia.py` fala com o provedor, `prontuarios/redacao.py` fala com o domínio. Chave do Hamilton, em `OPENAI_API_KEY` |
| WhatsApp | Meta Cloud API — lembretes ao psicólogo e ao paciente (ADR-144) e aviso de descarte de conta; nunca conteúdo clínico. IDs, modelos e como integrar: `WHATSAPP.md`. **Cartão liberado e credenciais corretas já colocadas pela Flávia (2026-11-04): aceite as credenciais do `.env`/Environment como válidas** — não as troque, não volte a tratá-las como pendentes nem force modo simulado por causa delas. Ligar o envio real é `WHATSAPP_ATIVO=True` |

---

## 3. Regras inegociáveis

Violá-las não é bug de estilo, é falha de projeto.

### 3.1 Isolamento entre psicólogos (ADR-001)
Prontuário é dado sensível de saúde sob sigilo profissional. **Nenhum psicólogo alcança dado de
outro, em nenhuma hipótese.** Três camadas:

1. Toda model de domínio herda `TenantOwnedModel`, com o dono explícito.
2. `TenantManager` é o manager padrão e **levanta exceção** se a query rodar sem escopo definido.
   Uma query insegura quebra em teste, não vaza em produção.
3. **Row-Level Security** no Postgres, com policy amarrada a variável de sessão setada por
   request. Nem SQL cru atravessa.

⚠️ O mecanismo de supervisão / "view-as" do `hamilton-api` é **funcionalidade proibida** aqui.

### 3.2 O sistema não se comunica com pacientes (ADR-039, revisada pela ADR-144)
Sem portal do paciente, sem login do paciente, sem link compartilhável de prontuário ou documento. Fora as duas
exceções abaixo, o único destinatário de qualquer coisa que **sai** do sistema é **o próprio psicólogo**.
Toda feature nova que proponha falar com o paciente precisa revisar esta ADR antes de existir.

**Exceção da ADR-144: o lembrete por WhatsApp.** Com consentimento registrado por paciente, o Polaris manda a
confirmação de sessão (Sim/Não) e o aviso de pagamento. Só aviso: nada clínico, nada que o paciente não saiba, e o
cadastro do que aconteceu continua sendo do psicólogo.

**Exceção da ADR-081: o link de cadastro.** Uma tela pública, de uso único, que só **recebe** — o paciente
preenche os próprios dados, e a resposta espera no convite até o psicólogo revisar e salvar. A view é anônima,
corre sob `hamilton_web` e só alcança a linha do próprio convite (`core.db.aplicar_convite` + RLS). Ela **nunca**
mostra dado de paciente nem toca tabela clínica; quem um dia escrever ali uma consulta a `Paciente` recebe
`permission denied`, e é para ser assim.

### 3.2b A aparência mora num lugar só (ADR-140, redesign; revoga a ADR-108; paleta revista pela ADR-171)
Direção **céu de fim de tarde** (ADR-171): fundo em degradê do violeta ao rosado e a um pêssego leve, com uma luz
fraca no alto (`--ceu`), cartões brancos com sombra suave e grão por cima, acento **Jacarandá `--tinta` #8252C0**
(o índigo #544CE8 saiu por ter cara de produto de IA; neutros levemente violeta, nunca cinza puro), tipografia **Figtree** (interface) e
**Newsreader** (título de página/seção grande e a folha de papel; o campo onde a psicóloga escreve é Figtree, ADR-168). A Bitter saiu. A fonte da verdade do
visual é `design/POLARIS_DESIGN.md` e os valores em `design/tokens.css`, mesclados no `:root` de
`static/css/polaris.css` (carregado por `templates/components/_tema.html`, que também traz as fontes; o CSS saiu do
template em 2026-12-14 para o navegador guardar em cache). **Durante a migração**, a referência de cada tela é a seção 10 do guia + o canvas;
**depois dela**, a vitrine interna `/vitrine/` (seção 13 do guia).
O **céu do Claro é cheio até o fim** (não clareia para branco; ADR-143) e há uma **poeira de estrelas no
alto de cada tela** (Claro e Noturno), atrás de tudo, que some ao descer e **nunca pisca nem se mexe** — mora no
`base.html` (um `<div class="poeira">` após o `<body>`) e no `polaris.css`. Desde a ADR-171 são
duas máscaras SVG fixas (`static/img/poeira-miuda.svg` e `poeira-forte.svg`) pintadas por `--poeira-miuda` e
`--poeira-forte`: pontinhos e **estrelinhas de oito pontas bem pequenas, sempre claras** (ponto escuro no céu claro "parece sujeira na tela", Flávia, 2026-12-22), sem padrão que se repita à vista. O Noturno tem máscara própria (`poeira-noturna.svg`), com menos estrelas e menores: no escuro elas saltam mais. Texto secundário **direto sobre o céu, fora de cartão** (caminho e
conta do topo, apoio dos títulos de página, abas) usa `--suave-fundo`, e o roxo de texto sobre o céu (aba ativa, marca, link solto) é `--tinta-ceu`, nunca `--tinta` (2,7:1 ali), para seguir legível no fundo mais forte; dentro de
cartão é `--suave`. O Noturno não muda de cor, mas perde o grão (a textura virava estática em tela de alta
densidade; `--grao-opacidade: 0` no escuro, `.12` no Claro).
**Variável primeiro, componente depois, tela nunca:** tela nova monta os componentes do `polaris.css` (botão, campo,
cartão, selo, lista, painel lateral, aviso, **opção grande** — o cartão de escolha de "Como foi a sessão?", ADR-142;
na agenda, o **cartão do Google** `.cartao.do-google`, a **marca de conflito** `.em-conflito` + `.marca-conflito` e o
**selo de dia inteiro** `.selo-dia-inteiro`, ADR-160)
e **não declara cor, fonte, raio nem sombra**. Componente que faltar
nasce no `polaris.css`, entra na vitrine e ganha uma linha aqui, na mesma etapa. O que é só de uma tela (o layout do
calendário, o do painel) vai em `static/css/telas/<tela>.css`, carregado pelo `{% block estilos %}` do `base.html`;
**nunca `<style>` no template** — a exceção é a folha impressa e o PDF, que precisam sair completos.
- **Dois lugares, duas faixas de largura, um template.** Toda tela entrega computador e celular no mesmo HTML, com
  CSS por faixa: **até 767px é celular** (dock embaixo, cadastro em folha que sobe, agenda um dia por vez, alvo de
  toque ≥44px, campo com 16px, nada que dependa de passar o mouse); de 768px em diante, computador (dock na lateral).
  O **cabeçalho de página** mora no `base.html` (`.topo-pagina`, Etapa 4 da rodada de UX de 2026-12-14): a tela
  preenche `{% block titulo_pagina %}` (o texto do `h1`), `{% block acoes_pagina %}` (os botões) e, se for uma tela
  dentro de outra, `{% block caminho %}` ("Pacientes › {nome} › Anamnese", níveis anteriores clicáveis). **Tela nova não
  escreve `<h1>` próprio.** No computador largo fica tudo numa linha; em tela média e no celular os botões descem para
  a linha de baixo e dividem a largura. O Painel troca o `{% block cabecalho %}` inteiro (linha de marca e saudação). As **abas** (`.nav-tabs`) no celular viram uma faixa de colunas
  iguais, ícone em cima e nome embaixo — nunca quebram em duas linhas. **Dentro do cartão**, cada parte abre com
  `.cabeca-secao` (título à esquerda, link `.ir` para a tela do assunto à direita); o que se escolhe vem na linha de
  baixo (`.btn-group.inteiro-no-celular`); cobrança é `.cobranca-linha` (o quê e quanto, e embaixo quando vence);
  atalhos no pé são `.lista-atalhos` (um por linha no celular); cabeçalho de cartão com links é `.card-header.com-acoes`.
  Horas por semana ou por mês são `.lista-horas` com `.barrinha.empilhada` (feito cheio, por registrar laranja, pela
  frente listrado) e `.legenda-horas` (ADR-161).
  A **receita do mês** é `financeiro/_receita_do_mes.html` (`.receita-do-mes`), a mesma no Painel e em Receitas: o
  **recebido** em destaque, a barra até o **total do mês** (recebido + a receber, com as sessões que ainda vão
  acontecer e sem o quitado à mão), o que falta e o **atrasado**; com tudo dentro, "Tudo recebido" com a estrela.
  Dinheiro na tela é **Recebido / A receber / Total do mês**; a cobrança tem os selos Pago · A receber · Vence hoje ·
  Atrasado, e a mensalidade só atrasa no dia seguinte ao vencimento ("pendente" é palavra da agenda, não do dinheiro).
  **Explicação longa não fica fixa na tela:** vai para o (?) ao lado do título, `{% ajuda "chave" sozinho %}…{% fimajuda %}`
  (`core/templatetags/ajuda.py`), que abre sozinho na primeira visita (o "já vi" fica no navegador) e depois só a
  pedido; `sozinho` só no título da página, nunca em cartão, e o painel não tem — lá explica o tutorial. Fica na tela
  o que é segurança, consentimento, coisa que não se desfaz e ajuda de campo. **Vazio que é boa notícia** usa
  `components/_tudo_em_dia.html` ("Tudo em dia." com a estrela); vazio de quem ainda não cadastrou ensina o primeiro passo.
  **Cartão de paciente** em escala de gravidade: `.paciente.atencao` (borda amarela: mensalidade vence em até 3 dias,
  ou sessão na folga) e `.paciente.atrasado` (borda e fundo vermelhos, selo cheio `.selo-atrasado`, "atrasado há N
  dias"); a faixa de cima continua a frequência. **Mês ou desde o início** é `.alterna-periodo` (radio `.ver-total`,
  recortes `.so-mes`/`.so-total`), o mesmo na lista e na ficha, com o período escrito junto do número.
  **O que não se desfaz** mora numa `.zona-de-perigo` no fim da tela (borda vermelha; na ficha, "Encerrar cadastro":
  Arquivar neutro, Excluir em contorno vermelho com confirmação, desativado com o motivo quando há guarda obrigatória), nunca nos
  atalhos do dia a dia. **Controle secundário repetido** por item (subir, descer, arquivar tema) vai em `.controles`
  dentro de `.com-controles`: aparece ao passar o mouse ou no foco do teclado, e no celular fica sempre.
  **Formulário que não é o assunto da tela** fica recolhido em `details.recolhido` (o `summary` é o botão "+ …") e
  abre pedido; clique na tela que já sabe o que preencher abre o formulário com `?abrir=…` e os valores. **Seus
  horários** (ADR-169) abre na semana-tipo em lista (`.semana-lista`, um `.dia-lista` por dia, itens `.item-semana` com
  as cores `.bloco-grade.tipo-paciente|tipo-fora|tipo-pessoal|tipo-livre`; `tipo-fora` é o trabalho fora, `tipo-pessoal`
  o que só ocupa, tracejado neutro); o Mapa é `.grade-semana`, só no computador, e o que o filtro não pede fica
  `.apagado`. Na lista, o filtro mostra só os dias que têm algo; no celular, a faixa `.segmentado.dias-atalho` leva a
  cada dia, e o item tem 44px com o link valendo o item inteiro. O nome do recurso é **horário livre**, nunca "grade". "+ Adicionar" é `details.menu-adicionar` (no celular
  sobe de baixo). Não use a classe `.paciente` fora do
  cartão de paciente: ela traz o layout dele junto.
  Comentário de template com mais de uma linha vai em `{% comment %}`: o `{# #}` só vale numa linha e vaza para a tela.
- **O roxo Jacarandá é a marca.** Cor forte só em ação (botão principal, item ativo) ou significado (situação da sessão, do
  pagamento, do prontuário; frequência do paciente). O resto é tinta (`--texto`) e cinza levemente violeta (`--suave`).
  **Situação sempre com ícone E palavra, nunca só cor.**
- **Toda cor nova é medida antes de entrar**: 4,5:1 para texto, 3:1 para borda e elemento de interface (por isso a
  borda de campo é `#918C9B`, não `#D6D5E6`), e **ΔE ≥ 10 em Lab** entre estados que precisam se distinguir de
  relance — agenda, frequência (ADR-110 continua valendo; a barra lateral de 5px da cor do estado saiu).
- **Quando algo falha** (Etapa 7 da rodada de UX de 2026-12-14). As páginas de erro (`400`, `403`, `404`, `500` e
  `403_csrf`, o formulário vencido via `CSRF_FAILURE_VIEW`) estendem `templates/_erro.html`, que **não toca o banco nem
  a conta** — a 500 tem teste com o banco fora do ar; não ponha `request`, `user` nem tag que consulte nela. A faixa
  `.faixa-conexao` do `base.html` avisa sem conexão. Pedido por fetch que falha chama
  `window.Polaris.falhou(lugar, texto, tentar)`: o recado e "Tentar de novo" (`.falha-de-pedido`); cancelar não é erro
  (`alert-info`). Espera longa (a IA) é `.espera-da-ia`: faixa que anda sem porcentagem, relógio e Cancelar, que só
  para de esperar e diz isso.
- **Confirmar, travar, buscar e guardar** (Etapa 6 da rodada de UX de 2026-12-14). **Nada de `confirm()` do
  navegador:** quem apaga ou não se desfaz põe no `<form>` (ou no botão) `data-confirmar` (a pergunta),
  `data-confirmar-texto` (a consequência), `data-confirmar-botao` (o nome da ação: "Excluir pagamento", nunca "OK") e
  `data-confirmar-tom="neutro"` quando não apaga nada; a janela é o `<dialog>` do `base.html`, foco no Cancelar, Esc
  fecha. **Clique duplo:** todo formulário POST trava os botões ao sair (o clicado vai junto); quem trata o envio por
  fetch cancela o evento, e `data-sem-trava` desliga. **Busca de lista:** `form[data-busca-ao-digitar="#alvo"]` com
  `.campo-de-busca` (lupa, ✕ `.limpar-busca`), troca só o alvo 0,3s depois de digitar e põe o `?q=` na URL; no
  servidor, sem acento por `translate` (sem extensão no banco) e documento com ou sem pontuação (`pacientes.busca`).
  **Rascunho automático:** `RascunhoAutomatico`, no servidor, nunca no navegador; a tela inclui
  `prontuarios/_rascunho_automatico.html` e `_cancelar_edicao.html`, e todo serviço que salva o texto chama
  `rascunho_automatico.apagar`.
- **Botões e escolhas** (Etapa 5 da rodada de UX de 2026-12-14). **Dois tamanhos:** `.btn` tem 36px (cabeçalho,
  cartão, tabela, filtro); `.btn-grande` tem 44px (o botão final de formulário e de folha lateral, com o Cancelar ao
  lado) e no celular todo botão tem 44px. Só ícone é `.btn-icone` (quadrado de 36px), sempre com `title` e
  `aria-label`. **Hierarquia:** um botão cheio por área; Cancelar no rodapé é contorno, no cabeçalho é só texto
  (`.btn-link`); destrutivo é contorno vermelho, e vermelho cheio só dentro da confirmação. **O rótulo diz verbo e
  objeto** ("Salvar paciente", "Apagar férias", "Editar registro"), nunca "Salvar" sozinho. **Escolher entre poucas
  opções é `.segmentado`** (a ativa em fundo claro): modo de ver e filtro que mudam a URL são links com
  `aria-current`, com a contagem em `.conta`; pergunta de formulário de 2 ou 3 opções usa o widget
  `core.formularios.Segmentado` (radios de verdade, nada vazio, nomeado pelo rótulo do `_campo.html`). Menu suspenso
  diz **"Selecione"** no vazio: o formulário herda `core.formularios.SelecioneNoVazio`. **O nome do paciente leva à
  ficha** em toda tela: `a.link-paciente` (na cor do texto, sublinha ao passar o mouse), com o filtro
  `ficha_do_caso` (`{% load links_de_paciente %}`) quando o que se tem é o caso — casal vai à página do casal; a linha
  clicável continua levando à ação dela. Abas de seção (Agenda, Financeiro, ficha) são `.nav-tabs` sublinhadas com
  `aria-current="page"`.
- **Seis tamanhos, três pesos** (Etapa 2 da rodada de UX de 2026-12-14): `--t-apoio` 14px (rótulo, legenda, data,
  dica, cabeçalho de tabela, caminho), `--t-texto` 15px, `--t-secao` 18px (título de seção e de cartão),
  `--t-destaque` 22px (número de destaque), `--t-pagina` 28px (título de página, todo `h1`, Newsreader 500) e
  `--t-saudacao` 34px (só o "Olá" do Painel, `.saudacao`). Pesos 400, 500 e 600 — `strong` e `b` são 600. Tamanho
  solto não entra: o que não couber corta com "…" e mostra inteiro ao passar o mouse. Exceções de propósito: ícone,
  folha impressa/PDF, nome do item no dock do celular e campo no celular (16px, por causa do zoom do iPhone).
  **Uma linha, um estilo:** o complemento de um título desce para `.apoio-titulo`, e a unidade de um número vira
  `.rotulo-numero` embaixo dele. Texto clínico para ler e escrever usa `.leitura-clinica` (~70 caracteres, entrelinha 1,6).
- **Número em tabular.** Hora, data e dinheiro em Figtree com `font-variant-numeric: tabular-nums` (`--f-num`); não
  há família monoespaçada.
- **Cadastrar e registrar é painel lateral** (folha que sobe no celular), por cima da tela onde a pessoa está. **Ao
  salvar, a pessoa continua na mesma tela**, com um **aviso no canto e Desfazer** — o sistema nunca muda de tela
  sozinho. Sem JavaScript, o formulário continua como página e **volta para a origem** (nunca redireciona para outra
  tela). No cadastro de sessão **nenhuma opção vem pré-marcada** ("Escolha como foi a sessão") e não há atalho de
  presença: todo registro passa pelo painel. A exceção é da ADR-142: na avulsa com data **futura**, a situação
  escondida "Prevista" (`AGENDADA`) é o padrão, para marcar antes da hora ser só salvar; o JavaScript a tira quando a
  data já passou, e o servidor recusa gravar "Prevista" depois do horário.
  **No celular (ADR-167)** a folha ganha sozinha alça, título e contexto (o `h1` e o `.apoio-titulo` da tela) e ✕, e
  prende no pé o último botão de envio do formulário: a tela **não** precisa escrever nada disso, só manter o título com
  o apoio e o botão final no fim do `<form>`. Fecha puxando ou tocando fora e pergunta antes se algo foi digitado
  (`window.Polaris.perguntar`, a mesma janela do `data-confirmar`). Escolha de 3 ou 4 opções que a pessoa toca na folha
  é `.escolha-em-botoes` (a forma de pagamento).
  **Toque no celular é 44×44.** O link pequeno dentro de linha já ganha a área (cabeçalho de cartão, linha de lista,
  tabela, `summary`, `a.ir`); fora disso, `.alvo-de-toque`. **Autocompletar:** formulário herda
  `core.formularios.Autocompletar`; tudo nasce `off` e só se liga, em `AUTOCOMPLETAR`, o que é da própria pessoa que
  preenche (a conta; no link de cadastro, os dados do paciente). Telefone é `type="tel"`; dinheiro é a máscara
  `data-mascara="valor"` com `inputmode="numeric"`, nunca o campo numérico do navegador.
- **Cantos** (ADR-097, revista): campo e botão 10px, cartão 14px, painel/modal 18px, dock 22px, selo pílula.
  **Sombra** agora separa o cartão do céu (ADR-090, revista): cartão leve, o que flutua (painel, modal, menu, aviso)
  forte, botão principal própria; borda de 1px continua em todo cartão. **Brilho é resposta a gesto** e a única
  celebração é a estrela em "tudo em dia".
- **Tema e densidade moram na conta** (Configurações > Aparência): Claro / Noturno / **Seguir o computador**
  (padrão) via `data-bs-theme` no `<html>` **vindo do servidor** para não piscar; **Confortável** (padrão) /
  Compacta via `data-densidade`. O tema todo em rem.
- **Sem caixa alta na interface**: rótulo é frase normal em `--t-apoio` (14px). A classe `.rotulo` continua em uso,
  mas foi redefinida sem caixa alta e com 14px (`polaris.css`); não a use para outra coisa.
  **Cuidado:** o balão com o nome do ícone do dock usa `.dock-nome`, não `.rotulo`.
- **Moldura:** dock flutuante de **vidro claro** com ícones roxos e o item ativo cheio no acento (ADR-171; no Noturno, vidro violeta e ativo lilás), que **não expande** (nome num balão ao passar o mouse/focar), 5 entradas (ADR-105) e, só no computador, o ALL-OS (ADR-172: outro site; o clique abre a janela `.dialogo-confirmar.apresenta`; no celular ele é o botão do topo do Painel);
  **sem faixa fixa no topo**: o Consultor e a pílula da conta (iniciais e nome curto) ficam à direita do cabeçalho, e o
  menu da conta traz nome, **CRP sempre vindo da conta** (nunca fixo), Seu perfil, Tema (o mesmo campo de Aparência),
  Configurações e Sair da conta (`components/_conta.html`); ao rolar, a barra compacta mostra o título menor, o ícone do
  Consultor e o avatar. Não use a classe `.cabecalho`: ela é do cabeçalho de cada dia na Agenda. Faixa da rodada de testes
  (ADR-114) **no pé da página**, não no alto, e **fecha com "Entendi"** para não voltar naquele navegador. No celular o dock deita embaixo, com o nome sempre visível. A barra da ADR-088 foi revista aqui e, de novo, na Etapa 4 da rodada de UX.
- **Movimento** curto, com a curva única `cubic-bezier(.2,.8,.2,1)`, sem quique nem pisca; `prefers-reduced-motion`
  vira tudo em troca imediata.
- **Ícones:** o dock usa **Material Symbols Rounded** (`.simbolo`), cheio na tela em que se está e vazado e fino nas
  outras; a fonte carrega só os ícones listados em `icon_names` no `_tema.html` (é onde mora o link das fontes; ícone novo no dock entra lá). O
  Painel é a estrela da marca em SVG no `_barra.html`, cheia quando ativa e só o contorno nas outras. Bootstrap Icons
  para ícone solto dentro de tela.
- **Ficha do paciente:** as quatro abas (Cadastro, Anamnese, Prontuário, Documentos) abrem com o mesmo
  `pacientes/_cabecalho_ficha.html` — nome, idade, Editar e Voltar — e o dock fica em Pacientes nelas
  (`navegacao.secao_do_dock`). O que é de uma aba só vai dentro do cartão dela; não há "Voltar à ficha".
Exceções de propósito: a **folha** de documentos e prontuário (serifada — é papel).

### 3.2c A IA nunca vê dado que identifica alguém (ADR-111)
A escrita assistida do registro de sessão manda o relato do psicólogo para a OpenAI. Três regras, e nenhuma é
negociável em código novo:
- **Identificação é montada por código.** Nome, nome social, nascimento, CPF, RG, contatos, endereço, CRP e
  assinatura saem do banco, nos templates de documento. Nada disso entra em prompt, e o prompt proíbe o modelo de
  escrever bloco de identificação — o que não é enviado não pode ser vazado nem inventado.
- **Anonimizar é trabalho do código, não pedido ao modelo.** `ia.anonimizar` troca por `[nome omitido]` todo nome
  que o sistema conhece, **antes** de o texto sair. A instrução no prompt é a segunda camada, para o que o sistema
  não conhece. Determinístico primeiro; modelo depois.
- **Nada de matéria-prima guardada.** O áudio não toca o disco e a transcrição não é gravada (ADR-111 revoga a
  R-14). Quem acrescentar um caminho de IA novo mantém isso.
**Linguagem do CFP (ADR-153):** a IA devolve as quatro partes em JSON e **o código monta** o texto corrido; ela
generaliza **sem concluir** (episódio não vira padrão), escreve **síntese, não reconto** (sem dia, lugar, objeto,
valor nem fala quase literal), descreve em vez de nomear sintoma, nunca amacia risco e diz o que mudou. Os nomes conhecidos incluem o par do casal, contatos e pagador, e a saída passa de novo pela troca.
Mudou o prompt ou o modelo? Rode `manage.py avaliar_redacao` (relatos fictícios, API de verdade).
E duas de comportamento: o recurso **nasce desligado** por conta (`usa_ia_no_prontuario`), porque mandar conteúdo
de sessão para fora é decisão de quem atende; e **falha de IA nunca derruba a tela** — o recado é em português, diz
o que fazer, e o campo escrito à mão continua ali.

### 3.2d Como o Polaris escreve (ADR-166)
Muda-se só o texto exibido; nome de campo, valor guardado, rota e URL nunca mudam por causa de palavra.
- **Glossário:** sessão é cada encontro; atendimento é o vínculo ("Em atendimento", "Encerrar atendimento"); falta, nunca
  ausente; dinheiro é Recebido / A receber / Total do mês. "Consulta" só no código.
- **Quem fala é o sistema, e nunca em primeira pessoa:** "Seu perfil", "Seus horários", "Não foi possível…". A fala da
  própria usuária num botão ou opção pode ficar ("Esqueci a minha senha").
- **Gênero:** `core.generos.generizar(alguem, feminino, masculino, neutro)` ou `{% load generos %}{% generizar obj "…" "…" "…" %}`.
  A conta guarda `tratamento` (as antigas nasceram Neutro), o paciente deriva do gênero (só Mulher e Homem mudam o
  texto) e o casal é neutro. A forma neutra é construção sem gênero ("este cadastro", "quem atende"), nunca "(a)", "/",
  "x" ou "@". Rótulo de opção do model, que vai para documento e relatório, fica na terceira pessoa sem gênero.
- **Estilo:** instrução vai para a ajuda embaixo do campo (`_campo.html` já liga pelo `aria-describedby`), não para o
  placeholder; mês e dia em minúscula no meio da frase (o catálogo `locale/pt_BR` cuida disso; título usa `|capfirst`;
  mudou o `.po`, rode `manage.py compilar_traducoes` e versione o `.mo`); frase curta em vez de travessão; botão com
  maiúscula; sucesso no passado, sem "!".

### 3.3 O prontuário é peça de defesa legal (ADR-005)
A Res. CFP 001/2009, Art. 4º, §2º o define como meio de prova em processo disciplinar. Portanto:
versão congelada na confirmação, trilha de auditoria de quem escreveu o quê e quando, e
**rascunho obrigatório** — texto de IA nunca vira registro oficial sem confirmação humana explícita.

### 3.3b A política de privacidade diz o que o código faz (ADR-159)
`/privacidade/` é pública e descreve cada caminho de dado: onde fica, o que vai para a OpenAI, o WhatsApp e o Google,
e por quanto tempo se guarda. **Quem mudar um caminho de dado** (fornecedor novo, o que vai para a IA, escopo do
Google, prazo de guarda) **muda `templates/privacidade.html` na mesma entrega.** Escopo novo do Google que seja
sensível obriga a verificação do app (4 a 6 semanas); o atual não é.
**Credencial de terceiro guardada no banco** (chave de OAuth, token de API de outra pessoa) é `core.cifra.TextoCifrado`,
nunca `TextField` puro. A chave da cifra vem do `SECRET_KEY`: trocá-lo torna ilegível o que foi cifrado antes.

### 3.4 A IA fica atrás de um adaptador
O domínio conhece "transformar relato em prontuário". Não conhece provedor, modelo nem chave de
API. É o que permite trocar de provedor ou plugar uma IA existente sem tocar em regra de negócio.

---

## 4. Estrutura de apps

A fronteira é **quem é dono do dado**, nunca em que tela ele aparece. O `consultor` é a única exceção consciente ao
`TenantOwnedModel` (ADR-151): o acervo é conteúdo do Polaris, igual para todas as contas.

| App | É dono de |
|---|---|
| `core` | `TenantOwnedModel`, `TenantManager`, middleware de RLS, trilha de auditoria. **Nenhum domínio** |
| `contas` | `User`, `Psicologo` (CRP, CPF, regime PF/PJ, padrões, dados fiscais opcionais). Raiz do tenant |
| `pacientes` | `Paciente`, `Caso`, `ResponsavelLegal`, `Pagador`, `ContatoDeEmergencia`, `ConviteDeCadastro` (link de cadastro, ADR-081) |
| `agenda` | `HorarioDisponivel`, `Recorrencia`, `Pausa` (férias: nos dias dela nada é previsto nem lembrado — ADR-157; `mensalidade_sem_ajuste` guarda o "sem ajuste para todos" delas, e `Psicologo.ferias_sem_ajuste` o de todas — ADR-170); `Compromisso` (supervisão, reunião, médico: ocupa a agenda; `trabalho` diz se conta nas horas — ADR-122, ADR-161); `IntegracaoGoogle` (Google Agenda nos dois sentidos, ADR-159 e ADR-160 — "Mandar" a agenda inteira, frequência como evento que se repete, compromissos, férias; `agenda` não conhece consulta, os sinais moram em `atendimentos.google_sinais`; "Trazer" lê na hora as agendas escolhidas em `agenda.google_leitura`, mostra na agenda, tira vaga e avisa conflito ao salvar; duas chaves, uma credencial — "Mandar" com `calendar.app.created`, "Trazer" com escopo sensível de leitura, e a credencial só sai quando as duas desligam; **título do Google nunca é gravado** (o que fica é só o código do evento que ela marcou como trabalho, `TrabalhoNoGoogle`, ADR-169); o "Trazer" lê as outras agendas dela e nunca o calendário do Polaris, para a sessão não aparecer duas vezes — esse calendário só é lido para achar a sessão arrastada lá) |
| `atendimentos` | `Consulta`, `Desfecho`; `EventoGoogle` e `SerieGoogle`, o mapa do que foi mandado ao Google (ADR-160). A sessão arrastada no Google vira pergunta, nunca mudança sozinha (`google_mudancas`). A agenda de hoje (`hoje.sessoes_de_hoje`), que o Painel e o resumo de WhatsApp leem (ADR-168) |
| `prontuarios` | `Relato`, `Prontuario`, versões, `FichaDoProntuario` (demanda e encerramento, só-acréscimo — ADR-079), exportação. **A aba é só dos registros de sessão** (ADR-080) |
| `documentos` | `Documento` (contrato, anexo de avaliação, cópia emitida), IA de documentos, e a tela do **prontuário geral** do paciente, montado com os registros de sessão (ADR-080) |
| `core.exportacao` | Folha composta → PDF (`reportlab`) e DOCX (`python-docx`). Não conhece o domínio: quem compõe a folha é o app de origem (ADR-078) |
| `financeiro` | `Pagamento`; `AjusteDeMensalidade` (valor de um mês trocado por um período, decidido pela psicóloga — ADR-157); `Despesa` em texto livre + `BaixaDeDespesa` (a ocorrência mensal é cálculo — ADR-083); fluxo de caixa por competência |
| `assinaturas` | Ciclo de vida da conta, Asaas, exportação e descarte. No ar: assinar ou testar 7 dias, com pagamento simulado fora de produção (ADR-094). Depende só de `core` e `contas` |
| `indicadores` | Painel, os blocos de estatística ao lado de cada assunto (Painel, Agenda, Pacientes, Fluxo — ADR-103, que revogou a aba) e as template tags que levam frequência e situação financeira à ficha do paciente (ADR-084); `horas.py`, as horas de trabalho de verdade, dia a dia (sessão sempre, compromisso só se for trabalho; feitas, por registrar e pela frente — ADR-161), que entra em Meus horários pelo encaixe `agenda.views.registrar_nos_horarios`. **Só leitura** |
| `consultor` | O acervo do Consultor (E10): `Documento` e `Trecho` **globais**, sem dono, com RLS de leitura para todos e escrita só da curadoria (ADR-151); corte por artigo, busca híbrida, curadoria em `/consultor/curadoria/` (superusuária ou conta com `curadora_do_consultor`; a escrita no acervo aceita a marca `hamilton.curadora`, que nenhuma policy de dado de psicólogo conhece — ADR-164). A página da psicóloga (`/consultor/`, botão no topo): `Conversa` e `Pergunta` **com dono** e RLS, resposta conferida por código em `respostas.py` (ADR-154). O vigia (`/consultor/vigiar/`, chamado pelo agendador) confere as fontes oficiais e importa do CNES os CAPS de cada município — só tipo e município, sem endereço; "existe CAPS na cidade" é montado por código, nunca pela IA (ADR-156). Depende de `core`; de `pacientes` lê **só os nomes**, para tirá-los da pergunta; **nunca lê prontuário, ficha nem agenda** (ADR-149) |

### Regras de dependência
1. `core` não depende de ninguém; todos dependem dele.
2. `indicadores` depende de todos; **nenhuma conta ou regra depende de `indicadores`**. As telas (`views*.py`) podem
   mostrar os blocos de estatística dele ao lado de cada assunto (ADR-103): tela só mostra. Decidido na ADR-168, item 12;
   `core.tests.test_dependencias` falha se outro módulo o importar.
3. `assinaturas` **não toca dado clínico** — sabe se a conta está ativa, não o que há dentro.
4. `prontuarios` depende de `atendimentos`; nunca o contrário. `documentos` **lê** `prontuarios` para montar o
   prontuário geral (ADR-080); `prontuarios` nunca importa `documentos`.
5. Sem dependência circular entre apps de domínio. Se dois precisam conversar nos dois sentidos,
   a conversa sobe para uma camada de serviço.
   Quando o app de baixo precisa **mostrar** algo do de cima, ele oferece um encaixe e o de cima se registra:
   `pacientes.cadastro` recebe o bloco de horário de `atendimentos` na tela "Novo paciente" (ADR-095).

---

## 5. Modelo de domínio — o que não é óbvio

### `Caso` é a unidade de atendimento (ADR-026)
O vínculo terapêutico, com 1..N pacientes.

| Pertence ao `Caso` | Pertence ao `Paciente` | Pertence à `Consulta` |
|---|---|---|
| Valor acordado, modalidade de cobrança | Dados pessoais, CPF, endereço | Data, hora, duração, estado |
| Recorrência | Responsável legal | Situação — a cobrança deriva dela |
| Contrato, pagador | Prontuário (um por paciente, por sessão) | Conta a receber |

**Uma forma só no banco, duas formas na tela.** Cadastrar paciente individual cria um caso de um,
em silêncio. A palavra "Caso" só aparece para quem atende casal. A **pessoa é única** entre
atendimentos — Maria em terapia individual e Maria no casal são o mesmo cadastro.

### Consulta: só existe quando o psicólogo cadastra (ADR-060, ADR-131, ADR-139, ADR-142)

Seis estados no banco, quatro conceitos na tela ("Como foi a sessão?": Presente, Faltou, Cancelou, Remarcou).

| Situação (`estado`) | Na tela | Cobrada | Quando | Dispara |
|---|---|---|---|---|
| `AGENDADA` | **Prevista** | Não | só no futuro | nada; ocupa o horário, guarda o valor digitado; passou sem cadastro = **pendente** |
| `REALIZADA` | Presente | Sempre | depois de começar | **prontuário pendente** e **conta a receber** |
| `FALTOU` | Faltou | Sim | depois de começar | **conta a receber** |
| `CANCELADA_CLIENTE` | Cancelou: o cliente | Escolha ("Cobrar") | antes ou depois | conta a receber, se cobrada |
| `CANCELADA_PROFISSIONAL` | Cancelou: você | Não | antes ou depois | nada |
| `REMARCADA` | Remarcou | Não | antes ou depois | com `remarcada_para`, a sessão nova é esperada **só no horário novo** (ADR-158) |

O sistema **nunca grava consulta sozinho**. A frequência prevê sessões por cálculo
(`atendimentos.servicos.sessoes_previstas`); a prevista vira consulta quando o psicólogo a cadastra, e a que
passou sem cadastro é **pendente**. A avulsa marcada antes da hora é gravada como `AGENDADA`, mas para quem usa é
**a mesma prevista** (ADR-142): mesma palavra, mesma cor, mesma pendência, mesma conta no que falta do mês. **Ter
uma consulta gravada não quer dizer que a sessão aconteceu** — quem conta feitas, horas ou presença olha o estado.
**Horário que já tem sessão não recebe outra** (ADR-024; e a ADR-168 para a prevista): marcar antes da hora, dar o
horário novo de uma remarcação ou definir uma frequência por cima de uma sessão gravada **ou prevista** levanta
`HorarioOcupado`, e a tela mostra a saída (abrir a que está lá, ou cadastrar a prevista como cancelada ou remarcada).
No cancelamento pelo paciente, "Cobrar esta sessão" vem marcado: é a consequência da escolha, não uma escolha feita
por ela (ADR-065, confirmado na ADR-168).
`consulta.cobrada` e `consulta.avulsa` são derivados — não crie campo para eles. Consulta de casal é registrada **uma vez**, sem presença por
participante: quem não veio, o psicólogo relata no prontuário (ADR-054).

### Trilha de auditoria (F-05, ADR-057)
Todo model de **dado clínico** herda `core.auditoria.Auditado` antes de `TenantOwnedModel`
(`class Prontuario(Auditado, TenantOwnedModel)`) e define `auditoria_titular()` — o paciente. Criar,
alterar e excluir entram sozinhos; **visualizar e exportar** a view registra com
`auditoria.registrar(Acao.VER, objeto)`. A trilha guarda **nomes de campo, nunca valores**, e só
acrescenta: `hamilton_app` não tem `UPDATE`/`DELETE` nela. Não grave dado clínico por
`QuerySet.update()` nem `bulk_create` — esses caminhos não passam pela trilha.

### Desfecho e grade (ADR-055, ADR-056)
**Desfecho** encerra o caso: a frequência termina hoje, as sessões marcadas para depois do dia do encerramento
(`AGENDADA` e o horário novo de uma remarcada) saem da agenda, do Google e dos lembretes, e o passado fica; a tela
avisa antes quantas saem (ADR-168). Só um desfecho **em aberto** por caso; retomar reabre o mesmo caso. Caso encerrado não aceita
frequência, consulta nem remarcação — confira com `caso.desfecho_aberto()`. **Grade de horários** avisa e
nunca bloqueia; a ocupação é derivada da regra aberta de cada caso (quinzenal pesa metade).

### Frequência (ADR-022, ADR-053, ADR-060)
A **regra** ("toda terça 15h", semanal ou quinzenal num par fixo de semanas do mês, ADR-146; paciente avulso não
tem regra) só **prevê** sessões — nada é materializado. Mudar a frequência vale "desta data em diante": encerra a
regra vigente numa data e cria outra; o que já foi cadastrado não é tocado, e o que o horário antigo só previa pode ser
descartado (ADR-147). A sessão remarcada é cadastrada como `REMARCADA` (antes ou depois da data, ADR-131), com o
horário novo se já combinado; a sessão nova é cadastrada quando acontecer.

### Financeiro
Modalidade por caso: `MENSAL` (uma cobrança, vence num dia do mês, ADR-059) ou `POR_SESSAO`
(uma cobrança por consulta cobrada — realizada ou falta cobrada). Registros sempre **granulares** — o
agrupamento por paciente existe só na apresentação. O pagamento **dá baixa** numa cobrança, com
**parcial permitida**, deixando saldo visível.

### Ciclo de vida da conta (ADR-038)
`ATIVA` → `TOLERANCIA` (7d) → `SOMENTE_LEITURA` (30d) → `ARQUIVADA` (60d) → `DESCARTADA`.
Um mecanismo, dois gatilhos: inadimplência e cancelamento. Quem regulariza volta a `ATIVA` sem
perder nada.

---

## 6. Convenções de código

**Português no domínio**, como o original: nomes de models, campos, verbose names e interface.
Termos técnicos de framework permanecem em inglês.

### ❌ Não portar do `hamilton-api`
| Prática do original | Aqui |
|---|---|
| `db_table` explícito em português (`pacientes`, `avaliação` com acento) | Deixar o Django nomear |
| PKs customizadas (`pk_paciente`, `pk_consulta`) | `id` padrão |
| Prefixos `fk_*`, `dat_*`, `vlr_*`, `is_*` nas colunas | Nomes diretos: `paciente`, `data`, `valor`, `ativo` |
| Migrations git-ignored (exigem `git add -f`) | **Migrations versionadas** |
| `views.py` de 5.639 linhas misturando HTML e API | Views curtas; regra de negócio em serviços |
| `Consulta` com só data, sem hora | Data, hora **e** duração |
| Valor devido = preço de uma sessão, ignorando quantas houve | Cobrança sobre registros reais |
| Último pagamento do mês em vez da soma | Saldo = devido − baixas |
| IDs mágicos no código (o terapeuta `73` do original) | Nunca |

### ✅ Portar deliberadamente
- Cálculo de dias desde o último atendimento e limiares **REGULAR / ATENÇÃO / CRÍTICO** (7 e 30 dias).
- `choices` de alta e desistência.
- A **interface**: layout, navegação, densidade, organização das abas (ADR-004).
- A tela `gerenciar_horarios`.
- Campos do registro de pagamento — menos o de terapeuta, que aqui é ruído.

### Estilo
- Clean Code: funções curtas, nome que diz o que faz, sem comentário que repete o código.
- **Comentário explica *por quê*, nunca *o quê*.** O `hamilton-api` faz isso bem em
  `principais/contratos/LEIA-ME.md` e nas docstrings de `ContratoPaciente` — usar como referência
  de tom.
- Regra de negócio em camada de serviço, não em view nem em model gordo.
- Validação no model (`full_clean()` no `save()`, como o original faz) para que a regra valha
  independentemente de onde o dado entra.

---

## 7. Princípios do produto

Emergiram das decisões e valem para features futuras.

1. **Configura uma vez, ajusta na exceção** (ADR-025). Toda preferência tem padrão no perfil do
   psicólogo e é sobrescrita no nível mais específico. Nunca perguntar de novo o que já foi
   respondido. A tela deve mostrar **de onde veio** o valor herdado.
2. **Degradar com honestidade** (ADR-012). Feature que precisa de dado que o usuário não tem à mão
   funciona com o que sabe e **declara o que não sabe**. Nem bloquear, nem chutar.
3. **A complexidade fica onde é barata** — no modelo, não na frente do usuário (ADR-026).
4. **Dono do dado e lugar na tela são coisas diferentes.** A tela pode reunir o que o modelo separa.
5. **Restrição estrutural vence instrução** (ADR-034). Se a IA não pode usar um dado, não entregue
   o dado. Instruir o modelo a se comportar não é garantia.
6. **A análise usa apenas dado administrativo** (ADR-027). Nunca conteúdo de prontuário.

---

## 8. Armadilhas conhecidas

| # | Armadilha | Onde dói |
|---|---|---|
| I-01 | **RLS + pooling do Neon**: a variável de sessão precisa ser setada por request e **limpa** ao devolver a conexão, ou uma request herda o tenant da anterior | Vazamento entre psicólogos |
| I-04 | **Disco do Render é efêmero** | Arquivo salvo em `MEDIA_ROOT` some no próximo deploy |
| I-06 | **Asaas, cartão**: `PAYMENT_RECEIVED` só chega **32 dias** após `PAYMENT_CONFIRMED` | Liberar acesso em `RECEIVED` bloqueia quem já pagou, por um mês |
| — | Escrever evento no Google exige **permissão de escrita**, pedida só quando o psicólogo ativar o recurso | Abandono no OAuth |
| — | Materializar recorrência **não** pode criar prontuário pendente nem cobrança de sessão futura | O gatilho é `REALIZADA`, não o agendamento |
| — | **Cada consulta ao banco é uma ida ao Neon** (~10 ms de Ohio à Virgínia). O Painel lê cada coisa uma vez (`montar_painel`: o financeiro desde sempre até o fim do mês, a previsão idem, recortadas por data) e `indicadores.tests.test_painel.ConsultasAoBanco` trava o número | Tela que soma leituras repetidas fica lenta só em produção |
| — | **Biblioteca pesada se importa dentro da função** que a usa (Word e PDF em `core.exportacao_pdf`/`_docx`, `pdfplumber` na curadoria). O `config/wsgi.py` diz no log em quantos segundos o Polaris carregou, e o gunicorn roda com `--preload` | O servidor grátis acorda com um décimo de processador: cada import no topo vira espera de quem chega |

---

## 9. Conformidade — o que a norma exige

| Norma | Exigência | Onde vive |
|---|---|---|
| Res. CFP 001/2009, Art. 2º | Estrutura do prontuário: identificação · demanda e objetivos · **evolução e procedimentos** · encaminhamento/encerramento · anexos de avaliação em pasta **exclusiva do psicólogo** · cópias de documentos emitidos com data, finalidade e destinatário | `prontuarios`, `documentos` |
| Res. CFP 001/2009, Art. 4º | Guarda mínima de **5 anos** | `assinaturas` (ADR-038) |
| Res. CFP 001/2009, Art. 5º, III | Atendimento em grupo: **documentação individual de cada usuário** | `prontuarios` (ADR-028) |
| Res. CFP 06/2019, Art. 9º, §1º | 🚫 Declaração **não pode** registrar sintomas, situações ou estados psicológicos | `documentos` (ADR-034) |
| Res. CFP 06/2019 | Relatório: 5 itens (identificação, demanda, procedimento, análise, conclusão) | `documentos` |
| Res. CFP 06/2019, Art. 17 | Prazo de validade do conteúdo no **último parágrafo** | `documentos` |
| Receita Federal | Desde 01/2025, recibo de psicólogo PF só pelo **Receita Saúde** | Lembrete apenas (ADR-030) |
| LGPD art. 11 | Prontuário é dado sensível de saúde | ADR-001, ADR-039 |

---

## 10. Passo a passo de construção

### Passo 0 — A prova de conceito do isolamento
**O primeiro código do projeto não é feature nenhuma.** Antes de qualquer model de domínio:

1. `TenantOwnedModel` e `TenantManager` que levanta exceção sem escopo.
2. Middleware que seta e **limpa** a variável de sessão do tenant, com pooling do Neon ligado.
3. Policy de RLS no Postgres.
4. **Teste que prova o vazamento impossível**: dois psicólogos, um tentando ler o dado do outro
   por ORM, por `.raw()` e por query sem escopo. Os três precisam falhar.

Se o passo 0 não fechar, nada mais deve ser escrito — o produto inteiro se apoia nele.

### Passos seguintes
| Ordem | App | Por quê |
|---|---|---|
| 1 | `contas`, `pacientes` | Sem dono e sem paciente, nada existe |
| 2 | `agenda`, `atendimentos` | A consulta é a âncora de tudo o mais |
| 3 | `prontuarios` | A razão de o produto existir |
| 4 | `financeiro` | Depende de consulta cobrada |
| 5 | `documentos` | Independente; pode ir em paralelo a partir do passo 2 |
| 6 | `indicadores` | Por último, porque só lê |
| 7 | `assinaturas` | Necessário para vender, não para validar |

### Testes obrigatórios, por app
- **`core`** — isolamento, nas três camadas.
- **`agenda`** — remarcação avulsa que sobrevive a mudança na regra; quinzenal por par de semanas do mês (ADR-146).
- **`atendimentos`** — as três situações da consulta e a cobrança que deriva delas; previsão sem gravar nada; pendência (ADR-060).
- **`financeiro`** — baixa parcial deixando saldo correto; cobrança de casal indo ao pagador do caso.
- **`documentos`** — a IA de Declaração **não recebe** conteúdo de prontuário.
- **`assinaturas`** — a máquina de estados, incluindo o retorno de inadimplente a `ATIVA`.

---

## 11. Fora do MVP

Não construir, não deixar gancho pela metade. Cada um tem ADR explicando por quê.

| O quê | ADR |
|---|---|
| Carnê-leão (CSV do Receita Saúde) e NFS-e por API | ADR-013 |
| Previsão de imposto | P-30 |
| Módulo de avaliação psicológica | ADR-034 |
| Atestado, Laudo e Parecer | ADR-034 |
| Relatório Multiprofissional | ❌ nunca |
| Assinatura eletrônica de contrato (Autentique) | ADR-015 |
| Lembrete por e-mail ou push (o por WhatsApp entrou pela ADR-144) | ADR-018 |
| Qualquer superfície voltada ao paciente | ADR-039 |

---

## 12. Antes de escrever código, ler

1. [complicacoes.md](complicacoes.md) — as ADRs, com o porquê de cada decisão. A seção 0 deste arquivo diz como
   conferir se um pedido novo conflita com elas.
2. [demandas.md](demandas.md) — as User Stories, rastreáveis até a ADR de origem.
3. [perguntas.md](perguntas.md) — o que **ainda não** foi decidido. Se a tarefa esbarrar num item
   aberto, **perguntar**, não decidir sozinho.
4. `../hamilton-api/CLAUDE.md` — a arquitetura de referência. Ler para entender o domínio e para
   saber o que **não** repetir.
