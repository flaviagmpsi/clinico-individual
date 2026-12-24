# Polaris · guia do redesign

> **Atualizado em 2026-12-20** com o que as ADR-142 a 171 mudaram depois da ADR-140 (a 171 trocou o índigo pelo Jacarandá). Precedência: a ADR mais nova
> vence a mais antiga, a ADR vence o `claude.md`, o `claude.md` vence este guia, e o que vai ao ar são os valores do
> `:root` de `static/css/polaris.css`. Quando duas decisões conflitam, quem escolhe a prioridade é a Flávia; o
> conflito é listado antes de construir.

Outubro de 2026. Desenho fechado no canvas de design, sem tocar no sistema. Este guia é o que o código precisa
seguir, e `tokens.css` tem os valores. Os nomes `telas/...` e `fontes/...` que aparecem aqui são as imagens e as
pranchetas do canvas de design: quem implementa não as recebe. A usuária compara as capturas de cada etapa com o
canvas, e o que ela apontar vale.

Quando o canvas e o guia discordarem, vale o guia. Quando o guia discordar de uma ADR em vigor, a seção 12 diz qual
ADR muda; o que não estiver lá é pergunta para a usuária, não decisão de quem implementa.

Canvas interativo (dá para clicar, abrir painéis e trocar Claro/Noturno nos Tweaks de cada prancheta):
https://claude.ai/code/artifact/5ff57f4c-12ea-4e83-a3f8-c94626b69446

---

## 1. As decisões que guiam tudo

1. **Céu de fim de tarde** (ADR-171). Toda tela logada tem o mesmo fundo: degradê do violeta ao rosado e a um
   pêssego leve, **cheio até o fim** (não clareia para branco; ADR-143), com uma luz fraca vinda de cima e uma
   **poeira de estrelas no alto** (Claro e Noturno): estrelinhas de oito pontas bem pequenas e pontinhos, sempre claros, atrás de tudo, que some ao descer e
   nunca pisca nem se mexe. O fundo rola com a página (no Noturno, fica
   fixo).
2. **Cartões brancos com sombra suave**, sobre o céu. No Claro, textura de grão por cima de tudo, quase invisível; o
   Noturno não tem grão (ADR-143).
3. **Roxo é a marca.** Cor forte só no que pede ação (botão principal, item ativo) ou no que tem significado
   (situação da sessão, do pagamento, do prontuário). O resto é tinta e cinza azulado.
4. **Cadastrar e registrar acontece num painel lateral**, por cima da tela onde a pessoa está. Ao salvar, o painel
   fecha, a tela continua a mesma e um aviso no canto confirma, com **Desfazer**. O sistema nunca muda de tela
   sozinho: cadastrar sessão pelo Painel não leva para a Agenda.
5. **Não existe atalho de presença.** Todo registro de sessão passa pelo painel "Cadastrar sessão", porque o
   paciente pode ter faltado, remarcado ou cancelado.
6. **Confortável por padrão** (letra de 15px), com a opção Compacta em Configurações.
7. **Claro, Noturno e Seguir o computador**, escolhidos em Configurações.
8. **Movimento curto e sem quique.** Uma celebração só: a estrela brilha quando as pendências chegam a zero.
9. **O CRP nunca é fixo.** Região e número saem sempre da conta de cada psicóloga. Nas imagens aparece
   "CRP 00/00000" como marcador; no código, é o CRP da conta (e, na criação de conta, a região escolhida).
10. **Nada de identidade Allos.** O Polaris tem marca própria: a estrela de oito pontas e o roxo Jacarandá (ADR-171).

---

## 2. Cor

Os valores completos, com o Noturno, estão em `tokens.css` (o que vai ao ar é o `:root` de
`static/css/polaris.css`, para onde o tema saiu do `_tema.html` na ADR-165). Os nomes seguem os de lá; o papel de cada
um não mudou (`--tinta` continua sendo o acento, e a cor do texto continua sendo `--texto`).

### 2.1 Base (Claro)

| Papel | Variável | Valor |
|---|---|---|
| Fundo de toda tela | `--ceu` | fim de tarde: #C9A8E6 → #EECEE8 → #FDE1DA, com luz fraca no alto (ADR-171) |
| Cartão | `--superficie` | #FFFFFF |
| Cabeçalho de tabela, rodapé de cartão | `--superficie-2` | #FBF9FF |
| Texto principal (nomes, títulos, valores) | `--texto` | #271D33 |
| Texto corrido e clínico | `--texto-corrido` | #3D3346 |
| Texto secundário | `--suave` | #696374 |
| Texto secundário direto sobre o céu, fora de cartão (caminho, apoio do título; ADR-143) | `--suave-fundo` | #393343 |
| Borda de cartão | `--linha` | #E6E2EE |
| Divisória | `--linha-fina` | #F1EEF6 |
| Borda de campo e botão secundário (3:1; ADR-140) | `--linha-campo` | #918C9B |
| Acento | `--tinta` | #8252C0 |
| Link | `--link` | #61359F |
| Lavado de seleção | `--tinta-fundo` | #F8F3FC |
| Dock | `--dock` | vidro claro `rgba(255,255,255,.58)`; ícone `--dock-texto` #63399D; ativo `--dock-ativo` #8252C0 com ícone branco (ADR-171) |
| Poeira de estrelas | `--poeira-miuda`, `--poeira-forte` | branco a 75% e branco (Noturno: branco frio a 50% e #FFF5E6, com menos estrelas e menores); nunca ponto escuro no Claro |

### 2.2 Situação

Cada situação aparece sempre com **ícone e palavra**, nunca só com cor.

| Situação | Fundo | Texto | Borda | Ícone | Onde |
|---|---|---|---|---|---|
| Presente, pago, ativa | #DDEFE2 | #2C5A3C | igual ao fundo | ✓ | agenda, painel, financeiro, assinatura |
| A cadastrar, pendente (só agenda e sessão; "pendente" não é palavra do dinheiro, ADR-163) | #FFE9D6 | #7A3A0C | #F0C29C | relógio/alerta #C2581A | agenda, painel |
| Faltou | #FAD9DA | #8A2D2D | #F3CACA | × | agenda, painel |
| Atrasado (era "Vencido"; ADR-163) | #FDECEA | #8A2D2D | barra de 3px #A8281E à esquerda | triângulo | painel, financeiro. No cartão de paciente, selo cheio `.selo-atrasado`: fundo #A8281E, texto `--sobre-erro` #FFFFFF (7,0:1) |
| Vence hoje | #FFE9D6 | #7A3A0C | #F0C29C (o selo de atenção, `.badge.text-bg-warning`) | relógio | financeiro |
| A receber (dinheiro; ADR-163) | como o selo neutro | | | ampulheta | financeiro |
| Cancelada | transparente | #5C5764 riscado (ADR-165) | #E6E2EE | nenhum | agenda |
| Prevista (pela frequência ou avulsa cadastrada antes da hora; ADR-142) | #D2EAFE (Noturno: azul a 18%) | #1F5F96 (Noturno #8CC8EE) | #BBD8F0 | nenhum; azul = vai acontecer | agenda |
| Próxima | #F8F3FC | #271D33 | #E4DDEB (no Painel, barra de 3px #8252C0 à esquerda) | palavra "próxima" em #61359F | agenda, painel |
| Remarcada | #F1E3FB (Noturno: violeta a 18%) | #67418C (Noturno #C9B3EC) | #DBCCE5 | círculo, "remarcada de dd/mm"; violeta = foi para outro dia | agenda |
| Prevista que passou sem cadastro (também a avulsa marcada antes) | igual a "A cadastrar" | igual a "A cadastrar" | igual a "A cadastrar" | relógio, "pendente · cadastrar" | agenda; no Painel, uma pendência só: "N sessões previstas esperando cadastro" (ADR-142) |
| Livre | transparente | #66647A | tracejado 1,5px #CFCAD7 | nenhum | agenda, novo paciente |
| Outro compromisso | #D8D6DC | #4C4755 | igual ao fundo | nenhum | agenda, seus horários |
| Não escrito (prontuário) | #FBEFC9 | #5C4209 | #EBCF86 | nenhum | prontuários |
| Selo neutro | transparente | #696374 | #DDDCEB | conforme o caso | geral |

**Medido como pede a regra do `claude.md` (seção 3.2b, que veio da ADR-110):** estados que precisam se distinguir de
relance ficam a ΔE de pelo menos 10. Entre os preenchimentos da agenda (prevista, a cadastrar, presente, faltou,
outro compromisso e a antiga agendada, que a ADR-142 tirou), a menor distância medida em outubro foi **ΔE 10,6** no
Claro (agendada e outro compromisso) e **ΔE 11,0**
no Noturno (Lab, distância euclidiana;
no Noturno, a cor já composta sobre o cartão). Presente e prevista ficam a 11,8: perto do 11,1 que a ADR-110 achou
pouco para a paleta antiga. Aqui elas também se separam pela borda (prevista tem, presente não), pelo ícone ✓ e pela
palavra; a usuária decidiu manter assim (seção 12, item 7). **Desde 2026-12-18 (ADR-168)** a prevista é azul e a
remarcada violeta, a pedido dela; medidas no Claro, a menor distância delas é 10,0 (remarcada e outro compromisso),
10,2 (prevista e outro compromisso) e 12,6 entre as duas; presente e prevista passam a 17,2. No Noturno, 11,2, 17,3 e
12,8. "Próxima" fica fora da conta de propósito: é uma prevista
destacada, e se separa pela borda roxa e pela palavra. Para chegar nisso, três fundos mudaram em relação ao que
estava no canvas antes deste pacote: presente (#EAF3EC → #DDEFE2), faltou (#FBE4E4 → #FAD9DA) e outro compromisso
(#EEEDF4 → #E0DFE8); no Noturno, faltou (16% → 20%, mais rosado) e outro compromisso (6% → 14% de branco).
**Com a paleta Jacarandá (ADR-171, 2026-12-20)**, medido no `polaris.css`: a menor distância no Claro é 11,7 (a cadastrar
e faltou), com outro compromisso e remarcada a 11,9 (outro compromisso virou cinza de verdade, #D8D6DC, para se
separar da remarcada lilás); no Noturno, 11,0 (presente e outro compromisso). Traços de frequência: 45,1 e 41,7.

### 2.3 Frequência do paciente (ADR-109)

| Frequência | Traço (faixa no bloco, gráfico) | Texto | Fundo da inicial |
|---|---|---|---|
| Semanal | #8252C0 | #63399D | #F1EAF7 |
| Quinzenal (verde-azulado desde a ADR-165; era laranja #C98A2B) | #1D9E75 | #0F6E56 | #E1F5EE |
| Avulso | #3E8FD9 | #1F5F96 | #E6F1FB |

O gráfico por frequência usa os mesmos traços desta tabela (`--f-*-traco`).

### 2.4 Gráficos

Categórico, sempre nesta ordem: #8252C0, #C98A2B, #3E8FD9 (Noturno: #A57CD6, #C0851F, #248FCC). Nenhum gráfico de hoje
usa a ordem categórica: o de frequência usa os traços da 2.3. As variáveis `--g-1` a `--g-3` ficam para o primeiro
gráfico de três séries que não sejam frequência; o laranja de `--g-2` não é mais a cor da quinzenal.
Presença: presentes #2B7A4B, canceladas pelo paciente #9A948A, faltas sem avisar #DA4A3D
(Noturno: #3D9C5E, #67635C, #E06255). Fundo de barra #F1EEF6. Barras com canto de 3px, sem grade pesada,
rótulo de valor direto na barra quando couber, dica ao passar o mouse.

### 2.5 Contraste medido

| Par | Contraste |
|---|---|
| Texto #271D33 sobre cartão | 16,0:1 |
| Texto corrido #3D3346 sobre cartão | 11,9:1 |
| Suave #696374 sobre cartão | 5,8:1 |
| Suave sobre o céu: `--suave-fundo` #393343 no ponto mais escuro do céu de fim de tarde (ADR-171) | 5,1:1 |
| Link #61359F sobre cartão | 8,3:1 |
| Roxo de texto direto sobre o céu: `--tinta-ceu` #431F76 (aba ativa, marca, link solto) | 5,2:1 |
| Branco sobre botão #8252C0 (sob o mouse, #7446B2) | 5,4:1 (6,4:1) |
| Ícone do dock #63399D sobre a barra de vidro / item ativo contra a barra | 6,2:1 / 4,1:1 |
| Placeholder #736D7C sobre campo | 5,0:1 |
| Presente / a cadastrar / faltou / atrasado | 6,7 / 7,3 / 6,4 / 7,4:1 |
| Não escrito / outro compromisso / cancelada (#5C5764 sobre o céu) | 8,2 / 6,2 / 4,9:1 |
| Semanal / quinzenal / avulso (texto sobre fundo) | 7,0 / 5,5 / 5,9:1 |
| Ícone do dock / item ativo | 9,2 / 9,7:1 |
| Aviso flutuante / "Desfazer" | 17,6 / 9,6:1 |
| Noturno: texto / suave / link sobre cartão | 15,3 / 8,5 / 9,9:1 |
| Noturno: texto escuro #1B1620 sobre botão #C7A0F1 | 8,2:1 |

A borda de campo é **#918C9B** (decisão da ADR-140: cumpre 3:1 sobre o cartão, 3,3:1; o #D6D5E6 do desenho dava
1,45:1). Direto sobre o céu mais cheio da ADR-143 ela dá 2,56:1, e fica assim (decisão da ADR-165: o campo é branco,
e o branco já o separa do céu). No Noturno, `rgba(255,255,255,.42)`, 4,1:1 (ADR-165).

---

## 3. Letra

Duas famílias, carregadas do Google Fonts (link no topo de `tokens.css`). A Bitter sai.

- **Figtree** em toda a interface: texto, botões, rótulos, números. Números com `font-variant-numeric: tabular-nums`
  (horas, datas, valores, contagens), na mesma letra, como já é a regra do `--f-num`.
- **Newsreader** só em dois lugares: títulos de página e de seção grande, e o papel (a folha dos documentos e do
  prontuário). O campo onde a psicóloga escreve é o campo comum, em Figtree (decidido em 2026-12-18, ADR-168).

**Seis tamanhos e três pesos, e só eles** (ADR-165, em rem para a densidade Compacta): `--t-apoio` 14px ·
`--t-texto` 15px · `--t-secao` 18px · `--t-destaque` 22px · `--t-pagina` 28px · `--t-saudacao` 34px; pesos 400, 500
e 600 (`strong` e `b` são 600, nada de 700). Tamanho fora da escala não entra: o que não couber corta com "…" e mostra
inteiro ao passar o mouse. Exceções de propósito: ícone, folha impressa/PDF, nome do item no dock do celular (12px) e
campo no celular (16px). **Uma linha, um estilo:** o complemento de um título desce para `.apoio-titulo`, e a unidade
de um número vira `.rotulo-numero` embaixo dele.

| Uso | Família | Tamanho | Peso | Outros |
|---|---|---|---|---|
| Saudação do Painel ("Olá, Marina"), só ela | Newsreader | 34px (`--t-saudacao`) | 500 | |
| Título de página, todo `h1` ("Financeiro") | Newsreader | 28px (`--t-pagina`) | 500 | −0,01em; o mês desce para `.apoio-titulo` |
| Título de seção ("Como a clínica funcionou em outubro") | Newsreader | 18px (`--t-secao`) | 500 | |
| Título de painel lateral e da folha do celular | Newsreader | 22px (`--t-destaque`) | 500 | |
| Título de cartão ("Hoje", "Pendências") | Figtree | 18px (`--t-secao`) | 600 | |
| Número de destaque (R$ 6.880,00, 87%) | Figtree | 22px (`--t-destaque`) | 600 | −0,02em, tabular |
| Corpo | Figtree | 15px | 400 | entrelinha 1,5 |
| Nome em lista | Figtree | 15px | 500 | |
| Botão | Figtree | 15px (14px no compacto) | 600 | |
| Secundário, meta, legenda, rótulo de campo, cabeçalho de tabela, caminho | Figtree | 14px (`--t-apoio`) | 400 a 500 | `--suave` (sobre o céu, `--suave-fundo`) |
| Texto clínico (campo de escrita) | Figtree | 15px (16px no celular) | 400 | o campo comum com `.leitura-clinica`: ~70 caracteres por linha, entrelinha 1,6 |

Sem caixa alta na interface nova. A classe `.rotulo` existe ainda, mas agora é frase normal: 14px, peso 500,
`--suave`, sem caixa alta (ADR-165). **Cuidado com o nome:** no HTML das pranchetas, o balão com o
nome do ícone do dock usa a classe `rotulo`; no código, dar outro nome (por exemplo `.dock-nome`) para não colidir
com a `.rotulo` que já existe.

---

## 4. Espaço, cantos, sombra

- Conteúdo com largura máxima de **1240px**, alinhado à esquerda do espaço que sobra depois do dock.
- Respiro: 24px entre cartões, 20 a 24px de preenchimento dentro do cartão, linhas de lista com 56 a 64px de altura.
- Cantos em escala: 8px chip · **10px campo e botão** · 12px aviso e cartão interno · **14px cartão** ·
  18 a 20px painel lateral e modal · 22px dock · pílula para selos.
- Sombra só em quatro coisas: cartão (bem leve), cartão clicável sob o mouse, o que flutua (painel lateral, modal,
  menu, aviso) e o botão principal. Borda de 1px continua em todo cartão.

---

## 5. Moldura

Vale para todas as telas logadas. Ver `telas/01-painel.jpg`.

**Dock (a barra lateral).** Coluna de 96px; dentro dela, uma barra flutuante de 64px de largura, a 16px da borda,
que acompanha a rolagem (`position: sticky; top: 16px`) e **termina logo depois do último ícone**, sem esticar até o pé
da tela (Flávia, 2026-12-22). Fundo de vidro claro (branco a 58% com desfoque; ADR-171), cantos de 22px, sombra própria.
De cima para baixo: a estrela do Polaris (leva ao Painel), separador, Painel e Pacientes, separador, Agenda,
Prontuários e Financeiro. Cinco entradas, como na ADR-105. Só no computador, depois de outro separador, o **ALL-OS**
(ADR-172): é outro site, e o clique abre a janela de apresentação (`.dialogo-confirmar.apresenta`).

- Cada item é um quadrado de 48px com canto de 14px. Os ícones são **Material Symbols Rounded** (`.simbolo`), cheios
  na tela em que se está e vazados e finos nas outras; a fonte carrega só os ícones listados em `icon_names` no
  `_tema.html`. O Painel é a estrela da marca em SVG no `_barra.html` (ADR-163, que revê os SVGs desenhados para o
  dock em `fontes/Painel.dc.html`).
- **Não expande.** Ao passar o mouse ou receber foco pelo teclado, aparece ao lado do ícone um balão com o nome
  (`.dock-nome`: fundo #271D33, texto branco, 14px peso 600, canto 9px, com uma pontinha). Entra em 120ms, deslizando 4px.
- Ícones em `--dock-texto` (#63399D, 6,2:1 sobre a barra). Item da seção atual: fundo `--dock-ativo` (#8252C0), ícone
  branco, `aria-current="page"`. No Noturno a barra é vidro violeta e o item ativo é lilás com ícone escuro.
- No celular, o dock deita e vai para baixo da tela, com o nome sempre visível (seção 14).

**Cabeçalho da página, sem faixa fixa no topo** (ADR-165, que revê a ADR-088 e a moldura da ADR-140). O cabeçalho
mora no `base.html` (`.topo-pagina`), sem fundo próprio (é o céu): o título é a primeira linha da página, e à direita
ficam os botões da tela, o Consultor e a **pílula da conta** (avatar com as iniciais e o nome curto). Nas telas de
dentro, o caminho fica em cima do título ("Pacientes › {nome} › Anamnese", níveis anteriores clicáveis, em
`--suave-fundo`). A tela preenche `titulo_pagina`, `acoes_pagina` e `caminho` e **não escreve `<h1>` próprio**. No
computador largo fica tudo numa linha; em tela média e no celular os botões descem para a linha de baixo. Ao rolar,
uma **barra compacta** desce com o título menor, o ícone do Consultor e o avatar. A pílula abre o **menu da conta**
(`components/_conta.html`): nome, CRP sempre vindo da conta, **Seu perfil** (ADR-166), Tema, Configurações e Sair da
conta. O Painel troca o cabeçalho inteiro (linha de marca e saudação).

**Faixa da rodada de testes** (ADR-114). **No pé da página** (emenda de 2026-12-01 à ADR-114), em toda tela: fundo
#F8F3FC, borda #E4DDEB, canto 12px, ícone de frasco, texto 14px; **fecha com "Entendi"** e não volta naquele
navegador (ADR-163). A faixa do prazo do teste grátis (ADR-094) não foi desenhada à parte: usar o mesmo componente,
com o link "Assinar".

---

## 6. Componentes

Folhas de referência: `telas/20-componentes-botoes-campos.png` e `telas/21-componentes-tabela-calendario-avisos.png`.

### Botões

| Tipo | Aparência | Uso |
|---|---|---|
| Principal | fundo #8252C0, texto branco, sombra de botão | uma por área: Salvar, Cadastrar sessão, Registrar pagamento |
| Secundário | fundo branco, borda #918C9B, texto #271D33 | Cancelar, Remarcar ou cancelar, Escrever |
| Discreto | só texto #61359F | Ver agenda, Corrigir, Ver pacientes |
| Perigo | fundo branco, borda #EBC3BE, texto #A8281E; confirmado: fundo #A8281E | Excluir |
| Só ícone | `.btn-icone`, quadrado de 36px (44px no celular), secundário, sempre com `title` e `aria-label` | menu de mais opções |

**Dois tamanhos** (ADR-165): `.btn` tem 36px (cabeçalho, cartão, tabela, filtro); `.btn-grande` tem 44px (o botão
final de formulário e de folha lateral, com o Cancelar ao lado; 40px no compacto). No celular todo botão tem 44px.
Um botão cheio por área; Cancelar no rodapé é contorno, no cabeçalho é só texto; o rótulo diz verbo e objeto
("Salvar paciente"). Preenchimento lateral 18 a 20px, canto 10px, peso 600.
Estados: mouse em cima #7446B2 e sobe 1px com sombra maior; pressionado #63399D e escala 0,98; foco pelo teclado
com anel duplo (2px branco + 2px roxo); desativado #EDE9F3 com texto #8E8A95; carregando #996CD0 com
indicador girando e o texto no gerúndio ("Salvando").

### Campos

44px de altura, canto 10px, borda 1px #918C9B, sombra interna leve, texto 15px (16px no celular). Rótulo acima,
14px peso 500. Instrução vai na ajuda embaixo do campo, não no placeholder (ADR-166). Menu suspenso diz "Selecione"
no vazio (ADR-165).
Foco: borda 2px #8252C0 e anel de 4px em roxo a 14%. Erro: borda #A8281E e mensagem abaixo com ícone, dizendo
o que fazer ("O CPF tem 11 números. Faltou um."). Campo que pode ficar vazio leva "(opcional)" ao lado do rótulo;
**sem asterisco**. Campo de escrita clínica: o campo comum (Figtree 15px, 16px no celular, canto 10px) com
`.leitura-clinica`, que limita a linha a ~70 caracteres e abre a entrelinha para 1,6. A Newsreader fica no papel: a
folha impressa do prontuário.

### Escolhas

- Caixa de seleção e opção única: 20px, roxo quando marcadas.
- Interruptor: 44×26, roxo ligado, #DCD8E4 desligado. Usado em Configurações.
- Segmentado (`.segmentado`, um só para tudo; ADR-165): trilho #F1EEF6, opção ativa em cartão branco com sombra leve
  (Online/Presencial, Mês/Ano, tema). Filtro que muda a URL são links com `aria-current` e a contagem em `.conta`;
  pergunta de formulário de 2 ou 3 opções usa o widget `core.formularios.Segmentado`.
- Escolha de 3 ou 4 opções tocada na folha do celular: `.escolha-em-botoes` (a forma de pagamento; ADR-167).
- Opção grande (painel lateral): cartão com a borda de campo #918C9B (3:1, porque é um controle), ícone em
  quadradinho colorido, selecionada com borda roxa de 1px mais 1px de contorno interno e fundo #F8F3FC. Usada em "Como foi a sessão?" e na pergunta do recibo.
- Chips de catálogo (abordagens, ADR-107): pílulas com borda, marcadas com ✓ e fundo #F8F3FC.

### Selos

Pílula com preenchimento de 4px 10px, 14px peso 600, com ícone de 12px quando houver. Cores da seção 2.2. A cobrança
tem quatro selos: Pago · A receber · Vence hoje · Atrasado (ADR-163).

### Cartão

Branco, borda #E6E2EE, canto 14px, sombra leve. Cabeçalho com título 18px peso 600 e, à direita, a ação discreta
("Ver agenda"). Cartão inteiro clicável ganha a sombra de hover e sobe 1px.

### Lista e tabela

Linhas de 56 a 64px separadas por #F1EEF6. Cabeçalho de tabela em #FBF9FF, 14px `--suave`, sem caixa alta.
Hora e valor em tabular. Linha sob o mouse: fundo roxo a 6%. A ação da linha fica à direita, alinhada; só a
ação que pede atenção é botão principal (por exemplo "Cadastrar sessão" na sessão que já passou).

### Painel lateral

O padrão de todo cadastro e registro. Flutua a 12px das bordas da janela, canto 18px (20px no largo), sombra
flutuante, véu #271D33 a 18% atrás. Largura 460px; 760px para o cadastro de paciente. Cabeçalho com título em
Newsreader 22px e uma linha de contexto ("Otávio Siqueira Melo · hoje, 14:00 · presencial"), botão de fechar.
Rodapé fixo com Cancelar e a ação principal; a ação fica desativada até a escolha obrigatória ser feita, e o
rodapé diz o que falta ("Escolha como foi a sessão"). Fecha com Esc, com o fechar e clicando no véu; o foco vai para
o primeiro campo ao abrir e volta para o botão que abriu ao fechar.

Painéis desenhados: Cadastrar sessão (no Painel; na Agenda do computador abre o mesmo painel, sem prancheta
própria), Novo paciente, Registrar pagamento (Financeiro e ficha), Nova despesa, Novo ganho. Em Seus horários,
adicionar horário livre e compromisso são formulários no próprio cartão, não painéis: recolhidos atrás do
"+ Adicionar" (Horário livre, Trabalho fora da clínica, Compromisso pessoal; ADR-169), abrem já preenchidos pelo clique
no mapa ou com a categoria escolhida no menu. No celular, o menu sobe de baixo e fecha tocando no véu; abaixo dele, uma
faixa de dias (`.segmentado.dias-atalho`) leva direto a cada dia da lista, e com filtro só aparecem os dias que têm algo.

### Aviso flutuante (toast) com Desfazer

Canto inferior esquerdo, ao lado do dock. Fundo #271D33, texto branco 14px, canto 12px, botão "Desfazer" em
#BAB9F9. Some sozinho em 4 a 5 segundos (mais tempo quando a frase é maior); o mouse em cima segura. `role="status"`. Texto diz o que aconteceu, com o
nome: "Sessão de Otávio cadastrada: presente", "Cadastro de Ana salvo" (com "Abrir ficha").

### Confirmação destrutiva

Janela de até 440px no centro (no celular, folha presa embaixo), título em Figtree 18px peso 600 com a pergunta ("Excluir Clara Vidal Prado?"), o que acontece em uma frase,
campo para escrever o primeiro nome, e os botões "Manter paciente" (secundário) e "Excluir" (perigo cheio).
Para ações reversíveis não há modal: faz e oferece Desfazer. **Nada de `confirm()` do navegador** (ADR-165): a
janela é o `<dialog>` do `base.html`, ligado por `data-confirmar` (a pergunta), `data-confirmar-texto` (a
consequência) e `data-confirmar-botao` (o nome da ação, nunca "OK"), com o foco no Cancelar; Esc fecha.

### Zona de perigo

O que não se desfaz (arquivar, excluir) fica numa `.zona-de-perigo` no fim da tela, de borda vermelha, nunca nos
atalhos do dia a dia; Excluir em contorno vermelho, desativado com o motivo escrito quando há guarda obrigatória
(ADR-163).

### Modal de aviso do dia

O aniversário (ADR-134): cartão central de até 420px, ícone de bolo, título "Aniversário hoje", nome em link, uma
linha de apoio e "Fechar". Aparece uma vez por dia. Ver `telas/01-painel-aniversario.jpg`.

### Telas vazias, carregando e erro

Vazio: ícone simples em quadrado lavado, título em Newsreader 22px, uma linha que diz o próximo passo e a ação.
"Tudo em dia" usa só a estrela, com brilho dourado. Carregando: blocos cinza-lavanda no formato do conteúdo, sem
girador de página inteira. Erro: ícone em quadrado vermelho claro, título que diz o que não carregou, frase que
tranquiliza ("Seus dados estão guardados") e "Tentar de novo". Desde a ADR-165: páginas próprias de erro
(`_erro.html`, que não toca o banco), a faixa `.faixa-conexao` quando cai a conexão, `.falha-de-pedido` com "Tentar de
novo" no pedido por fetch que falha, e `.espera-da-ia` (faixa que anda sem porcentagem, relógio e Cancelar).

### Peças que vieram depois do desenho

As rodadas de UX (ADR-163, 165, 167) e a agenda do Google (ADR-160) trouxeram peças que não estão nas pranchetas:
`.cabeca-secao`, `.lista-atalhos`, `.receita-do-mes`, a ajuda `(?)` do título, `_tudo_em_dia.html`, a escala de
gravidade do cartão de paciente, `.alterna-periodo`, `.com-controles`, `details.recolhido`, `.grade-semana`, `.semana-lista` e `.bloco-grade.tipo-pessoal` (ADR-169),
`.lista-horas`, o cartão do Google, a marca de conflito, o selo de dia inteiro e `.alvo-de-toque`. A descrição de cada
uma mora na seção 3.2b do `claude.md`, e o exemplo vivo, na vitrine `/vitrine/`.

### Calendário

Mês em grade de 7 colunas, título em Newsreader, dia de hoje com contorno roxo, dia escolhido cheio em
#8252C0, ponto embaixo do dia que tem sessão.

---

## 7. Movimento

| O quê | Como |
|---|---|
| Hover de botão, link, item | cor em 120ms |
| Cartão clicável | sombra e 1px para cima em 180ms |
| Balão do dock | opacidade em 120ms, desliza 4px em 160ms |
| Painel lateral | opacidade 160ms; desliza de fora da tela, pela direita, em 280ms com a curva `cubic-bezier(.2,.8,.2,1)` |
| Véu | opacidade em 220ms |
| Aviso flutuante | opacidade 200ms, sobe 16px em 260ms com a mesma curva |
| Item recém-criado | borda roxa e anel lavado de 4px por 2,6 segundos, depois volta ao normal |
| "Tudo em dia" | a estrela gira 45° e brilha em dourado em 700ms, uma vez |

Nada quica, nada pisca em laço. Com `prefers-reduced-motion`, tudo vira troca imediata e a estrela não gira.
Ver `fontes/Movimento.dc.html` no canvas para sentir os tempos.

---

## 8. Noturno

Céu de noite violeta, #131122 → #2C1B32, sem a aurora de antes (ADR-171; fixo na rolagem), cartões foscos (`rgba(36,31,45,.78)` com desfoque de 16px), **sem grão**
(a textura virava estática em tela de alta densidade; ADR-143) e com a poeira de estrelas no alto, dock translúcido
com desfoque e o item ativo lilás. O acento clareia para #C7A0F1 e o texto do botão principal fica
escuro (#1B1620). Os estados viram fundos translúcidos com texto claro. Todos os valores estão no bloco
`[data-bs-theme="dark"]` de `tokens.css`; o atributo é o do próprio Bootstrap 5.3, então os componentes dele
viram junto.

A escolha mora na conta (Configurações > Aparência: Claro, Noturno, Seguir o computador). "Seguir o computador"
aplica o atributo a partir de `prefers-color-scheme` e escuta a mudança. Para não piscar, o atributo precisa estar
no `<html>` já no HTML que o servidor manda.

**Densidade.** Confortável (padrão) e Compacta. A Compacta reduz tudo em 10% (`font-size: 90%` na raiz, com o
tema todo em rem). Também mora na conta.

---

## 9. Acessibilidade

- Contrastes da seção 2.5. Situação sempre com ícone e palavra.
- No computador, o botão padrão tem 36px e o final de formulário 44px (ADR-165). **No celular, todo toque tem 44×44**
  (ADR-167): o link pequeno dentro de linha ganha a área por um `::after` invisível; fora disso, `.alvo-de-toque`.
- Foco visível em tudo, com anel roxo; nunca `outline: none` sem substituto.
- Painel lateral e modal com `role="dialog"`, `aria-modal`, título ligado por `aria-labelledby`, foco preso dentro
  enquanto abertos.
- Ícone sozinho sempre com `aria-label`; ícone ao lado de texto com `aria-hidden`.
- Gráficos com `aria-label` que diz o número ("Presença em outubro: 20 presentes, 2 canceladas pelo paciente,
  1 falta sem avisar"), como nas pranchetas.
- Aviso flutuante com `role="status"`; erro de campo ligado ao campo por `aria-describedby`.

---

## 10. Telas, uma a uma

Ordem sugerida de implementação: moldura e tema primeiro (tudo melhora junto), depois Painel, Agenda, Pacientes e
a ficha, Prontuários, Financeiro, Documentos, Configurações e Seu perfil, e por fim as telas de fora do sistema.

| # | Tela | Imagens em `telas/` | Template(s) que substitui | O que muda | ADRs |
|---|---|---|---|---|---|
| 0 | Moldura e tema | todas | `base.html`, `components/_barra.html`, `components/_tema.html` | dock flutuante sem expansão; topo com caminho e conta; céu, grão, Figtree e Newsreader; Noturno e densidade | 088, 105, 108, 114 |
| 1 | Painel | `01-painel*` | `painel.html`, `indicadores/_retrato_da_clinica.html`, `_periodo.html`, `_graficos.html` | "Hoje" com ação por linha (Cadastrar sessão para a que passou, Remarcar ou cancelar para a futura, Corrigir para a cadastrada); Pendências agrupadas e abrindo a pedido; cartões de sessões e receita do mês; bloco "Como a clínica funcionou"; modal de aniversário. As sessões previstas que passaram sem cadastro (pela frequência ou avulsas marcadas antes) são uma pendência só, "N sessões previstas esperando cadastro" (ADR-142). | 072, 104, 131, 132, 134, 136, 139, 142 |
| 2 | Cadastrar sessão | `01-painel-cadastrar-sessao` | `atendimentos/cadastrar.html`, `atendimentos/editar.html`, `atendimentos/_dinamica.html` | vira painel lateral aberto de onde a pessoa está (Painel ou Agenda); quatro opções grandes (Presente, Faltou, Cancelada, Remarcar), e o que cada uma pede aparece só depois de escolhida (pagamento, quem cancelou, novo dia e horário), como na ADR-074, mais o lembrete opcional para o prontuário. O "Cobrar esta sessão" do cancelamento pelo paciente não foi desenhado: manter, logo abaixo de "Quem cancelou"; na sessão futura, Presente e Faltou travadas com a explicação; salvar volta para a mesma tela com aviso e Desfazer | 074, 110, 131 |
| 3 | Agenda | `02-agenda*` | `atendimentos/agenda.html`, `_cartao.html`, `_situacao.html`, `_abas.html`, `indicadores/_retrato_da_agenda.html` | semana em colunas de cartões; legenda com ícones; hoje em destaque; período em segmentado e filtro de situação em lista; "Cadastrar sessão avulsa" (ADR-166); bloco de estatísticas do mês. A avulsa cadastrada antes da hora é só uma sessão prevista, com a palavra e a cor da prevista (ADR-142, que tirou o estado "Agendada" da interface); antes da hora, o cadastro mostra só Remarcar e Cancelar. | 110, 139, 142 |
| 4 | Seus horários | `03-agenda-meus-horarios*` | `agenda/horarios.html` | mapa da semana em linha do tempo; quatro números (Disponível, Com paciente fixo, Livre = disponível − com paciente fixo, Ocupação); formulários de horário e de compromisso; grade declarada em lista. **No ar (ADR-169):** semana-tipo em lista por padrão, filtro, Lista \| Mapa, "+ Adicionar", compromissos únicos e números no fim | 124, 169 |
| 5 | Pacientes | `04-pacientes*` | `pacientes/lista.html`, `indicadores/_presenca_dos_pacientes.html` | blocos com faixa colorida da frequência e barra de presença total; abas Em atendimento e Encerrados; busca; botão "Link de cadastro" com a contagem de links abertos | 109, 135 |
| 6 | Novo paciente | `05-novo-paciente*` | `pacientes/formulario.html`, `components/_endereco_por_pais.html`, `atendimentos/_horario_no_cadastro.html` | painel lateral largo por cima da lista; só o nome é obrigatório; horários livres como chips que preenchem dia e hora; ao salvar, o bloco novo aparece marcado e o aviso oferece "Abrir ficha" | 081, 109 |
| 7 | Ficha do paciente | `06-ficha-*` | `pacientes/detalhe.html`, `pacientes/_abas.html`, `prontuarios/anamnese.html`, `documentos/aba.html`, `documentos/_lista.html` | cabeçalho com nome, idade, frequência e próxima sessão; quatro abas no topo; Cadastro em duas colunas (dados à esquerda, frequência e financeiro à direita); Anamnese com temas que se movem e arquivam; Documentos com o prontuário geral em destaque e os modelos do CFP em cartões; um cabeçalho só nas quatro abas (`pacientes/_cabecalho_ficha.html`: nome, idade, Editar e Voltar; ADR-163) | 088, 101, 102, 163 |
| 8 | Prontuários | `07-prontuarios-*` | `prontuarios/lista.html`, `prontuarios/escrever.html`, `prontuarios/_convite_ia.html` | lista do que falta escrever com selo "Não escrito" e filtro por paciente; escrita no campo comum com `.leitura-clinica`, a escrita assistida no topo (gravar, transcrever, gerar) e, ao lado, o lembrete deixado no cadastro da sessão e a sessão anterior; Salvar rascunho; "Escrever o próximo" | 111, 127 |
| 9 | Financeiro | `08-financeiro-*` | `financeiro/mes.html`, `outros_ganhos.html`, `despesas.html`, `fluxo.html`, `_abas.html`, `_cabecalho.html`, `pagamento_form.html`, `receita_externa_form.html`, `despesa_form.html`, `_categoria_da_despesa.html`, `indicadores/_resultado_previsto.html` | quatro abas (Receitas, Outros ganhos, Despesas, Fluxo de caixa); três números no topo de cada aba; cobranças do mês em tabela com filtro por situação; atrasadas de meses anteriores em bloco próprio; pagamento, despesa e ganho em painel lateral; no pagamento, a pergunta do recibo é obrigatória e sem opção marcada | 132, 133, 136 |
| 10 | Documento | `09-documento-*` | `documentos/modelo.html`, `documentos/_folha.html`, `documentos/_folha_estilo.html`, `documentos/imprimir.html`, `documentos/prontuario.html`, e na raiz de `templates/`: `_folha_preenchivel_estilo.html`, `_folha_preenchivel_js.html` | a folha A4 no centro, preenchida no próprio papel (lacunas em amarelo claro); ao lado, a lista do que falta para emitir; "Emitir" com confirmação e um tempo para desfazer; baixar só depois do primeiro rascunho salvo | 102 |
| 11 | Configurações e Seu perfil | `10-*` | `contas/configuracoes.html`, `contas/perfil.html`, `components/_catalogo.html` | Configurações: interruptores (despesas, IA), Aparência (tema e densidade), pessoa física ou jurídica com confirmação no lugar, Sair. Seu perfil: índice à esquerda, seções em cartões, regime só leitura com link para Configurações, barra de alterações não salvas | 105, 107, 111 |
| 12 | Assinatura | `11-assinatura-*` | `assinaturas/plano.html`, `assinaturas/pagamento.html` | quatro estados (teste em andamento, escolher pagamento, ativa, teste encerrado); PIX Automático ou cartão, com a nota de que o cartão é digitado no Asaas; sem preço na tela | 094 |
| 13 | Entrada | `12-entrada*` | `registration/login.html`, `registration/_entrada.html` | fundo roxo inteiro com só a estrela, brilho dourado; cartão branco; erro de senha no próprio cartão. Escolhido o tom Roxo; Violeta e Azul elétrico ficaram como alternativa | |
| 14 | Esqueci a senha | `13-senha-*` | `registration/senha_pedir.html`, `senha_enviada.html`, `senha_trocar.html`, `senha_trocada.html` | mesmo fundo da entrada; cinco estados, incluindo link vencido | |
| 15 | Criar conta | `14-criar-conta-*` | `contas/criar_conta.html`, `contas/quiz.html` | cadastro curto com CRP (região em lista + número); "Como começar"; as perguntas do quiz uma por tela; primeiro acesso já com o dock e o Painel vazio | 094 |
| 16 | Cadastro pelo link | `15-cadastro-pelo-link-*` | `pacientes/cadastro_publico.html`, `cadastro_publico_fim.html` | tela de celular; cabeçalho com nome e CRP da psicóloga; texto de abertura igual ao atual, com a frase dos asteriscos trocada pela dos campos marcados como opcional; campos que aparecem só quando servem (menor de idade, estrangeiro, nome social, quem paga, segundo contato); CEP preenche o endereço; aviso de privacidade com aceite; quatro estados de fim | 039, 081, 118 |
| 17 | Tour de boas-vindas | `16-boas-vindas-*`, `c07-boas-vindas-*` | `contas/_boas_vindas.html`, `contas/tour/*.html`, `contas/boas_vindas.py` (texto) | modal em passos no visual novo, com mini telas montadas com as peças do sistema, destaque em anel roxo em vez do círculo vermelho; no celular, tela cheia. Ver seção 15 | 138 |

### Templates sem prancheta própria

Herdam a moldura, os tokens e os componentes, sem desenho novo:
`atendimentos/frequencia.html`, `atendimentos/desfecho.html`, `pacientes/cobranca.html`, `pacientes/pagador.html`,
`pacientes/responsavel_form.html`, `pacientes/responsavel_excluir.html`, `pacientes/excluir.html` (usar a
confirmação destrutiva), `pacientes/caso_novo.html`, `pacientes/caso_detalhe.html`, `pacientes/caso_excluir.html`,
`pacientes/historico.html`, `pacientes/convites.html`, `components/_campo.html`, `components/_lista_de_textos.html`.
Os que são formulário curto e partem de outra tela (frequência, cobrança, pagador, responsável) são bons
candidatos a painel lateral; confirmar com a usuária antes.

---

## 11. Dados das imagens

Tudo nas pranchetas é fictício: a psicóloga Marina Alves, 13 pacientes em atendimento e 3 encerrados, outubro de
2026, CRP 00/00000. Nada disso entra no código. Os números batem entre as telas (presença de 87%, receita do mês,
pendências), mas só servem para conferir o desenho.

---

## 12. O que muda em relação às decisões em vigor

Para registrar em `complicacoes.md` antes de implementar:

1. **ADR-108 (direção terrosa) é revogada.** Nova direção: céu claro com luz índigo, cartões brancos, Figtree e
   Newsreader, Claro e Noturno. A regra "variável primeiro, componente depois, tela nunca" continua.
2. **ADR-088, a parte da barra, é revista.** A barra vira dock flutuante que não abre; o nome aparece por ícone,
   num balão. O topo com o caminho e as sub-abas que acompanham o paciente continuam. No celular, a faixa
   horizontal no alto vira o dock embaixo, com o nome de cada seção sempre visível.
3. **ADR-097 (escala de cantos) muda de valores:** controle 10px, cartão 14px, painel 18px.
4. **Tema "um só" deixa de ser um só.** Noturno e Seguir o computador entram, com densidade Compacta; são
   preferências novas na conta.
5. **A regra "sombra não separa blocos" (ADR-090) muda.** Cartão ganha sombra leve sobre o céu; o que flutua ganha
   sombra forte. O brilho como resposta a gesto, da mesma ADR, continua.
6. **Cadastrar sessão e Novo paciente viram painel lateral** e, ao salvar, a pessoa continua onde estava. Hoje
   `atendimentos/views.py` redireciona para a semana da sessão (`redirect(_semana_de(...))`); isso contraria a regra
   da usuária. Sem JavaScript, o formulário continua como página e volta para a origem.
7. **ADR-110, em parte.** A regra de medir a distância entre estados continua, e as cores novas passam (seção 2.2).
   Duas escolhas dela saem: a barra lateral de 5px com a cor cheia do estado (o código ainda tem, em
   `atendimentos/agenda.html`) e o "só a cadastrar tem preenchimento" (aqui presente, faltou e outro compromisso
   também têm fundo lavado). O desenho separa os estados por fundo, borda, ícone e palavra. Decidido com a
   usuária: fica sem a barra lateral.
8. **Caixa alta sai da interface** (a `.rotulo` deixa de ser usada nas telas novas).
9. **ADR-138 (tour de boas-vindas) ganha visual novo e ajustes de texto** em `contas/boas_vindas.py`, listados
   na seção 15. O comportamento (uma vez só, sem reabrir, prioridade sobre o aniversário) não muda.
10. **No cadastro de sessão, nenhuma opção vem marcada.** Hoje `CadastrarPrevista.get_initial` deixa "Presente"
   escolhido para a sessão que já passou; no desenho, a escolha é sempre um gesto ("Escolha como foi a sessão"),
   pela regra de não haver atalho de presença. Decidido com a usuária.

---

## 13. Como o design acompanha as atualizações

O sistema muda toda semana. O desenho só acompanha se a referência visual deixar de ser este pacote e passar a ser
o próprio código. Por isso:

1. **O que é para sempre e o que é de uma vez só.** As seções 1 a 9 e 14 são regras e valem para qualquer tela, inclusive
   as que ainda não existem. A seção 10 e as imagens são o mapa desta migração: servem para fazer a troca e depois
   envelhecem. Não é preciso atualizar as imagens quando o sistema mudar.
2. **As regras moram no `claude.md`.** As seções 1 a 9 e 14, resumidas, entram na seção 3.2b do `claude.md`, que é o que
   o Claude Code lê antes de qualquer mudança. Assim toda feature nova já nasce no visual novo.
3. **A vitrine de componentes.** Uma página interna (por exemplo `/vitrine/`, só para conta logada) que mostra cada
   componente real do sistema, nos dois temas e nas duas densidades, com texto fictício e o trecho de template de
   uso. Ela usa os mesmos includes das telas, então quando um componente muda, a vitrine muda junto. Depois da
   migração, é ela a referência, e não as imagens.
4. **Tela nova é montada, não desenhada.** Usa os componentes que existem e não declara cor, letra, canto nem sombra
   (a regra que já existe: variável primeiro, componente depois, tela nunca). Se faltar um componente, ele nasce no
   `static/css/polaris.css` (ADR-165), entra na vitrine e ganha uma linha no `claude.md`. Cor nova é medida antes (seção 2.5 e ADR-110).
5. **Fluxo novo segue os padrões de fluxo.** Cadastrar e registrar em painel lateral; ficar na tela depois de salvar,
   com aviso e Desfazer; situação com ícone e palavra; CRP sempre da conta.
6. **Conferência a cada rodada.** Um script do Playwright, guardado no repositório, tira captura das telas principais
   no computador (1440px) e no celular (390px), em Claro e Noturno, e mais uma vez em Compacta. Rodar antes e depois de cada mudança mostra o que mudou sem querer.
7. **Quando voltar ao canvas.** Tela nova grande ou mudança de fluxo vale desenhar antes. Ajuste, campo novo, coluna
   nova ou aba nova se resolvem direto no código, seguindo as regras.

O desenho foi conferido contra o commit `b65475b` do `origin/main` (22/10/2026, com o tour de boas-vindas da ADR-138 e o
estado Agendada da ADR-139).
O que mudou nos templates depois dele precisa ser olhado na migração.

---

## 14. Celular

Decidido com a usuária: dock embaixo, painéis como folha que sobe de baixo, agenda um dia por vez, e desenho próprio
para Painel, Agenda, Pacientes e ficha, Prontuário e Financeiro. As outras telas se ajeitam sozinhas em uma coluna,
com as mesmas peças. Imagens em `telas/c01-*` a `telas/c07-*`; fontes em `fontes/Cel*.dc.html`.

**É o mesmo sistema, não um aplicativo à parte.** Mesmos templates, mesmas URLs, mesmas regras; o que muda é o CSS
por faixa de largura. Até 767px vale o layout de celular; de 768px em diante, o do computador (dock na lateral),
que já se ajeita em uma coluna nas larguras de tablet.

### 14.1 Moldura

- **Cabeçalho** igual ao do computador (seção 5, ADR-165), no mesmo template: título com o caminho em cima nas telas
  de dentro; à direita, o Consultor só com o ícone e a pílula da conta só com o avatar (que abre o menu da conta:
  Seu perfil, Tema, Configurações, Sair da conta), cada um num alvo de 44px; os botões da tela descem para a linha de
  baixo e dividem a largura.
- **Faixa da rodada de testes** no pé da página, como no computador, e fecha com "Entendi" (seção 5).
- **Dock embaixo.** Flutua a 12px das bordas (somando a área segura do iPhone, `env(safe-area-inset-bottom)`),
  66px de altura, canto 22px, o mesmo vidro claro. Cinco itens de largura igual, ícone de 22px e o **nome sempre
  visível** em 12px peso 600 (exceção aos 14px; abaixo de 360px volta a 11px, porque nem 12px cabe; ADR-165), porque
  no toque não existe passar o mouse. Item atual com fundo #8252C0 e texto
  branco. No Noturno, o mesmo dock do computador: `rgba(35,27,113,.38)` com desfoque de 18px.
  O dock some na escrita do prontuário, nos formulários em tela cheia e no tour.
- **Conteúdo** com 16px de margem lateral, cartões com canto de 16px e 108px livres no fim da página, para o último
  item não ficar atrás do dock.
- **Título de página** em Newsreader 28px, como no computador (ADR-165).

### 14.2 Folha que sobe

Substitui o painel lateral em todo cadastro e registro. Sobe de baixo em 280ms (mesma curva), cantos de 22px no alto,
uma alça de 40×5px, até 92% da altura, véu atrás. **A folha se arruma sozinha** (ADR-167): o script do `base.html`
monta a cabeça com alça, título em Newsreader 22px, a linha de contexto ("Carolina Mendes · Sessão de 17/12/2026") e
✕, a partir do `h1` e do `.apoio-titulo` da própria tela, e **prende no pé o último botão de envio do formulário**,
44px, à vista mesmo com o teclado aberto; a tela não escreve nada disso. Acima dele, quando falta algo, a frase que
diz o quê ("Escolha como foi a sessão", "Escolha a forma e diga se o recibo já saiu"). Fecha pelo ✕, puxando para
baixo ou tocando fora, e **pergunta antes se algo foi digitado** (`window.Polaris.perguntar`, a mesma janela do
`data-confirmar`); salvar e o Cancelar do próprio formulário fecham direto. Ao salvar, fecha e a pessoa continua na
mesma tela, com o aviso e o Desfazer.

As seis folhas da ADR-167 sobem de baixo, **Novo paciente incluído** (cadastrar sessão prevista, remarcada e avulsa;
corrigir sessão; novo paciente; registrar e editar pagamento; nova despesa; nova receita). Só o tour abre em
**tela cheia**: × à esquerda, título, rodapé fixo, dock escondido.
No Novo paciente, as seções além de Identificação e Horário ficam fechadas e abrem no toque.

### 14.3 Peças no celular

- **Aviso flutuante** logo acima do dock, de ponta a ponta com 12px de margem.
- **Tabela vira lista.** Cada linha leva nome, o que é, data, valor e situação; a linha inteira é tocável, com seta.
  A ação que pede atenção aparece como botão dentro da linha (Cadastrar sessão, Registrar).
- **Abas** sublinhadas. Quando não cabem, rolam na horizontal (Financeiro); na ficha, as quatro dividem a largura e
  perdem a contagem, que aparece dentro de cada aba.
- **Toque: todo alvo tem 44×44** (ADR-167), sem mudar o desenho: o link pequeno dentro de linha ganha a área por um
  `::after` invisível; fora disso, `.alvo-de-toque`. Opção de marcar vira linha de 44px; campo pequeno sobe para 44px.
  Nada depende de passar o mouse: o que no computador é dica ao passar o mouse vira uma linha que abre no toque.
- **Campos com letra de 16px.** Abaixo disso o iPhone aproxima a tela ao tocar no campo. Dinheiro com a máscara de
  centavos e `inputmode="numeric"`; telefone `type="tel"`; autocompletar só nos dados da própria pessoa (ADR-167).
- **Números grandes** em 22px (`--t-destaque`, ADR-165); dois cartões de número lado a lado no máximo.
- **Gráficos** simplificados: uma barra empilhada ou barras simples com o valor escrito.

### 14.4 Telas

| Tela | Imagens | O que é próprio do celular |
|---|---|---|
| Painel | `c01-painel*` | Hoje com a linha inteira tocável; "Cadastrar sessão" como botão dentro da linha da sessão que passou; as outras abrem a folha certa (Corrigir, Remarcar ou cancelar). Pendências abrem a pedido e terminam com "Abrir em ...". |
| Agenda | `c02-agenda*` | Um dia por vez. Faixa da semana com dia e data, ponto embaixo do dia que tem sessão (laranja se há sessão a cadastrar), "Hoje" para voltar. Filtro compacto e "O que cada cor quer dizer" na mesma linha. As sessões do dia em cartões com os estados da seção 2.2. "+ Cadastrar sessão avulsa" no fim, e os números do mês em 2×2. |
| Pacientes | `c03-pacientes*` | Linhas com a inicial na cor da frequência, faixa fina da frequência, dia e hora, presença total em barra. Só aparece dinheiro quando pede atenção. Presença paciente a paciente em lista. |
| Novo paciente | `c03-novo-paciente*` | Folha que sobe (ADR-167; o desenho tinha tela cheia); Salvar desligado até ter um nome; horários livres como chips. |
| Ficha | `c04-ficha*` | Voltar "‹ Pacientes". O que pede ação vem primeiro (situação financeira com Registrar pagamento), depois frequência e os dados. Anamnese em sanfona; documentos em lista. Registrar pagamento abre a folha com a pergunta do recibo. |
| Prontuário | `c05-prontuarios*` | A sessão ainda sem registro, com a IA ligada, abre no botão redondo grande "Gravar o relato" e numa frase curta; embaixo, "Prefiro escrever", "Ver o último registro" e "Como escrever o registro"; com a IA desligada, o convite que já existe e "Prefiro escrever" (ADR-167). Na escrita, o dock some e uma barra fixa leva Salvar rascunho e Salvar prontuário. Botão de gravar redondo e grande no alto do bloco de escrita assistida; estados gravando (tempo, barras de nível, Pausar, Parar), transcrito (a barra troca para Gravar de novo e Gerar o registro) e gerado. O texto gerado é corrido, sem títulos (ADR-137). |
| Financeiro | `c06-financeiro*` | Abas roláveis; os três números num cartão; chips de filtro; cobranças em lista com Registrar; atrasadas de meses anteriores em bloco próprio; pagamento, despesa e ganho em folha; no pagamento, Valor e Pago em lado a lado e a forma de pagamento em botões grandes (`.escolha-em-botoes`: duas colunas, uma só em 320px; ADR-167); fluxo de caixa com o gráfico do ano reduzido, e o toque num mês mostra os números dele. O menu "…" de cada linha do computador (dar o mês como quitado à mão, ADR-133; editar; excluir) não foi desenhado no celular: vai para um botão "…" de 44px na linha, que abre uma folha com essas ações. |
| Tour de boas-vindas | `c07-boas-vindas*` | Tela cheia, progresso em segmentos no alto com Pular, rodapé fixo com Voltar e Avançar. |
| Cadastro pelo link | `15-cadastro-pelo-link*` | Já era de celular. |

Sem desenho próprio no celular, em uma coluna com as mesmas peças: Configurações, Seu perfil, Assinatura, Seus
horários, Documento (a folha A4 encolhe para a largura da tela, e a lista do que falta para emitir vem antes dela),
Entrada, Esqueci a senha e Criar conta (o cartão ocupa a largura, com 16px de margem).

---

## 15. Tour de boas-vindas (ADR-138)

O tour já existe no sistema, no visual antigo. Imagens em `telas/16-boas-vindas-*` (computador) e
`telas/c07-boas-vindas-*` (celular); fontes em `fontes/BoasVindas.dc.html` e `fontes/CelBoasVindas.dc.html`.

**Computador.** Modal de cerca de 640px no centro, canto de 20px, sobre o Painel com o véu. No alto, o progresso em
13 segmentos finos e "Pular" à direita. No meio, o palco: uma mini tela no visual novo (cartões brancos sobre um
pedaço de céu, os dados fictícios das pranchetas), depois o título em Newsreader 22px (`--t-destaque`, ADR-165) e o texto em 15px. No rodapé,
"3 de 13" à esquerda, Voltar (secundário) e Avançar (principal), que no último passo vira "Começar a usar".

**Celular.** Tela cheia, dock escondido. Progresso em segmentos no alto com "Pular", a mini tela na largura, o texto,
e o rodapé fixo com "3 de 13" acima de Voltar e Avançar, a 48px; Avançar é o mais largo.

**Destaque.** Um anel roxo (2px #8252C0, com halo lavado até 5px) em volta do que está sendo mostrado, e uma nota
lavada com seta roxa apontando para ele. **Não usar o círculo tracejado vermelho do código atual:** vermelho, aqui,
quer dizer atrasado e falta. As notas foram reescritas como frases curtas sobre o que está destacado, para não
repetir o texto do passo.

**Primeiro e último passo** usam a estrela do Polaris, dourada, com brilho suave e parada (sem animação; a única
celebração do sistema continua sendo a das pendências zeradas).

**As mini telas precisam acompanhar o sistema.** No código atual, cada uma (`contas/tour/<chave>.html`) é desenhada
à mão com cores próprias, e ficaria velha na primeira mudança de tela. No redesign, montar cada mini tela com as
mesmas peças do `polaris.css` (as mesmas classes de linha, selo, cartão), dentro de um contêiner reduzido, e sem cor
declarada. Quando uma tela mudar, a mini tela muda junto. Trocar por captura real, como a ADR-138 previa, continua
possível pelo mesmo lugar no template.

**Ajustes de texto em `contas/boas_vindas.py`:**
- Passo 1: "Bem-vindo ao Polaris" vira "Boas-vindas ao Polaris", que já é o título do modal e não tem gênero.
- Passo 13: "pelo menu à esquerda" vira "pelo menu", porque no celular o menu fica embaixo.
- Todos os passos: os travessões viram ponto ou vírgula. O passo 4 foi reescrito assim: "Em cada uma, você registra
  se foi presença, falta, cancelamento ou remarcação. E a remarcação pode ser cadastrada antes mesmo do horário."
- Passos 10 e 13 também tiveram frases reescritas ao tirar os travessões ("com supervisão, ONG, emprego CLT ou um
  bico?", "Se surgir alguma dúvida").
- O texto final de cada passo está em `fontes/BoasVindas.dc.html`.
