# Continuidade — onde o Polaris está e como seguir em outra conversa

> **Atualizado em 2026-12-22**, com a paleta Jacarandá publicada (ADR-171, item 5.13). **Antes**, em 2026-12-18, a conferência de conflitos entre as rodadas (ADR-168, branch `coerencia`): a regra
> de conferir antes de construir, a lista de rodadas em andamento (seção 3c) e as falhas da sessão marcada antes da hora
> consertadas. **Antes**, em 2026-12-17, o Polaris no celular (ADR-167, branch `celular`) e a escrita de interface
> (ADR-166, branch `escrita`), as duas unidas à `main` e publicadas a pedido da Flávia, e com o conserto da sessão prevista
> que aparecia com "Corrigir" e travava o prontuário (item 5.0); antes, a segunda rodada de UX/UI em nove etapas (ADR-165, na branch
> `ux-ui-melhorias-4-a-8`, unida à `main` e publicada em 2026-12-16); antes, a rodada de UX/UI em nove blocos (ADR-163, unida à
> `main` em 2026-12-14); antes, as fatias 1 e 2 do Google Agenda nos dois sentidos (ADR-160: a agenda inteira vai ao Google, e os
> compromissos do Google aparecem no Polaris) e o tutorial refeito aba por aba, em 30 passos e 5 capítulos (E4); antes, o Google Agenda nos dois sentidos
> decidido (ADR-160), o Google Agenda no ar e a política de privacidade pública (ADR-159), férias
> e folgas (ADR-157), o tour de 6 passos (E4), o conserto do
> erro ao salvar sessão (E8) e a IA de prontuário na linguagem do CFP (ADR-153).
> **Regra:** quem fechar um ciclo de trabalho atualiza este arquivo (seções 4 a 6) no mesmo commit.

Este arquivo existe para que **qualquer conversa nova** (outra janela do Claude, outro computador, o GitHub) retome
o `clinico-individual` sem depender da memória de uma conversa anterior. Ele não repete o que os artefatos já dizem:
ele aponta para eles e diz **o que está em andamento e o que vem a seguir**.

---

## 1. Como começar uma conversa nova

Abra a conversa na pasta `clinico-individual` e cole:

```
Leia continuidade.md e siga de onde paramos. Comece pelo item 1 de "O que fazer a seguir",
a menos que eu diga outra coisa.
```

Para retomar um assunto específico, troque a segunda frase. Exemplos: "Quero continuar o Consultor (E10)" ou "Vamos
voltar ao mapa do caso (E11)".

## 2. Onde está cada coisa

| Arquivo | O que tem |
|---|---|
| [claude.md](claude.md) | O contexto para escrever código: stack, regras inegociáveis, apps, armadilhas. **Ler antes de programar.** |
| [complicacoes.md](complicacoes.md) | As decisões (ADR-001 a ADR-151), com o porquê. Quando discordar do `claude.md`, a ADR vence. |
| [demandas.md](demandas.md) | User Stories e o roteiro de épicos E1–E11, com o que foi decidido e entregue em cada um. |
| [perguntas.md](perguntas.md) | O que ainda não foi decidido (P-xx). Tarefa que esbarra num item aberto: perguntar, não decidir. |
| [documentacao.md](documentacao.md) | Arquitetura e o log de evolução (uma linha por rodada). |
| [consultor.md](consultor.md) · [trilhas/](trilhas/) | Pesquisa do Consultor (E10) e as trilhas de imposto e burocracia. |
| [mapa-do-caso.md](mapa-do-caso.md) | Especificação do mapa do caso (E11). |
| [nfse.md](nfse.md) | NFS-e: a cargo do Paulo, fora do escopo da Flávia. |
| [WHATSAPP.md](WHATSAPP.md) | Integração com a Meta (lembretes, ADR-144). |
| [design/](design/) | O visual (ADR-140): `POLARIS_DESIGN.md` e `tokens.css`. |
| [README.md](README.md) · [DEPLOY.md](DEPLOY.md) | Como rodar os testes e como o deploy funciona. |
| `.claude/CLAUDE.md` | O papel e o modo de trabalho (Grill-Me). Fica dentro de `.claude/` de propósito: veja o item 3. |

## 3. Como trabalhamos (combinados que valem em toda conversa)

- **A Flávia decide; o Claude investiga, escreve e executa.** Modo Grill-Me: no máximo 3 perguntas por rodada,
  cada uma com a resposta recomendada (➡️). Quando ela diz "faça o recomendado", segue a recomendação.
- **Fatos são do Claude, conferidos em fonte primária** (decisão de 2026-12-01, emendas às ADR-149 e ADR-150): lei,
  resolução, IN, manual oficial, acórdão. A Flávia não revisa nem confere texto técnico. O que a fonte não resolve
  fica marcado ❓, com a leitura mais segura, e nunca é apresentado como certeza.
- **Git:** no fim de cada ciclo, `add` + commit descritivo + `push` na `main`. O GitHub é
  `github.com/flaviagmpsi/clinico-individual`, e o Render faz o deploy sozinho a cada push. O `gh` não está
  autenticado: nada de abrir PR por ele.
- **Pode haver outra conversa editando a mesma pasta ao mesmo tempo.** Antes do commit, confira `git status` e
  `git diff`, e leve **só os seus arquivos e os seus trechos**. Nunca reverta, apague nem faça commit do trabalho de
  outra conversa.
- ⚠️ **Nunca crie `CLAUDE.md` na raiz** desta pasta: o Windows não diferencia maiúsculas e ele sobrescreveria o
  `claude.md`.
- **Testes nunca rodam contra o Neon** do `.env`. Use o PostgreSQL local (item 7).
- **Artefatos se editam cirurgicamente:** só o trecho que mudou, nunca o arquivo inteiro reescrito.
- **Nenhuma rodada passa por cima de outra** (Flávia, 2026-12-18, ADR-168): antes de construir, confira o pedido
  contra as ADRs publicadas **e** as rodadas em andamento (seção 3c). Conflito entre decisões vai para ela, com os dois
  lados e a data de cada um, e **ela escolhe** qual vale; código que diverge de decisão é falha e se conserta. Registre a
  rodada na seção 3c ao começar e tire ao publicar; antes de unir uma branch, confira de novo contra a `main`. O passo a
  passo está no `claude.md`, seção 0.
- **O Consultor (E10) é banco de conhecimento, não lembrete** (Flávia, 2026-12-02): serve para a psicóloga tirar
  dúvidas sobre o fazer psicológico quando ela quiser. Não lembra de prazo nem de obrigação, não aparece no painel e
  não manda nada por WhatsApp. Não proponha aviso nem notificação nas fatias do E10.

## 3c. Rodadas em andamento

Toda rodada entra aqui ao começar e sai ao ser publicada. Pedido novo é conferido contra cada linha desta tabela antes
de construir (ADR-168). A conferência de coerência foi publicada em 2026-12-18; o que ficou para decidir está na seção 6.

| Rodada | Branch | O que muda | ADRs que cria ou revisa | Conflitos a decidir antes de unir |
|---|---|---|---|---|
| Mapa do caso v2 (2026-12-02) — **parado, sem prioridade** (Flávia, 2026-12-18: "isso eu só vou mexer depois"; não puxar o assunto) | `mapa-do-caso` | App `estudos`: quadro, rede e texto do caso | ADR-148, ADR-152 | Nasceu antes das ADR-163 a 168: a quinta aba "Estudo de caso" contra as quatro abas da ficha (ADR-102); as telas precisam seguir o `claude.md` 3.2b a 3.2d; o app `estudos` entra na tabela de apps |

## 3b. As três conversas de 2026-12-01 e onde cada uma parou

Três conversas trabalharam ao mesmo tempo nesta pasta. Os links das conversas e da página de revisão só abrem **na
conta do Claude em que foram criados**. Em outra conta eles não abrem, e não fazem falta: o que importa de cada
conversa está escrito aqui (as perguntas da página de revisão estão no item 5.3).

| Conversa | O que fez | Onde parou |
|---|---|---|
| **IA consultiva continuação** (E10, Consultor) — [abrir](claude://claude.ai/epitaxy/local_0e02a11f-afc5-439a-a838-e35d3a02c62c) | Fatia 1 do Consultor (commit `65a1d48`); trilhas conferidas em fonte primária; a revisão passa ao Claude | Começou o conserto dos testes antigos (item 5.1) e parou sem alterar nada, para escrever este arquivo. Três perguntas da fatia 2 esperam a Flávia (item 5.2) |
| **Correções Polaris versão mobile** (E3) — [abrir](claude://claude.ai/epitaxy/local_053d5b0d-43f8-4896-9737-ddf4ae7fd74a) | Commit `b1a775d` na `main`: faixa da rodada de testes no pé da página; pendências do painel começam fechadas; na agenda do celular, os controles vão para depois do calendário; a setinha do filtro não cobre mais o texto | Fez o push antes do resultado dos testes das telas alteradas, a pedido da Flávia, e prometeu avisar se algo falhasse. **Confirmar se esses testes passaram** (item 5.4) |
| **Clínico-individual, Obsidian e IA consultiva** (E11, mapa do caso; foi também onde o E10 começou) — [abrir](claude://claude.ai/epitaxy/local_b4724d80-61b8-4092-be59-119baeb1b40d) | O caderno v1 (app `estudos`) e, em 2026-12-02, a **v2 visual** (ADR-152): Quadro, Rede e Texto do mesmo material, no branch `mapa-do-caso` (`9014ddf`) | v2 no GitHub, com `estudos`, `pacientes`, `core` e `atendimentos` verdes no PostgreSQL local e as três vistas conferidas na tela. **Não unida à `main`**: espera a Flávia ver as telas (item 5.3) |
| **Ficha do paciente no celular** (E3, 2026-12-02) | No celular, o cabeçalho das telas de pacientes (`.cabecalho-pagina`) põe os botões numa linha própria embaixo do título, e as abas Cadastro / Anamnese / Prontuário / Documentos viram uma faixa de 4 colunas iguais, com o ícone em cima do nome (`8616b14`). Depois, o cartão de frequência e situação financeira da ficha: cada parte com título e link à direita, seletor de período em linha própria, vencimento embaixo da cobrança, atalhos um por linha; o cabeçalho do cartão Atendimento não espreme mais os links; e um comentário de template que vazava para a tela saiu. Componentes na vitrine e no `claude.md` | Conferido no celular (375px) e no computador, no servidor local. Falta a Flávia ver no Render depois do deploy |
| **Remarcação na agenda** (2026-12-04) | A sessão remarcada com data nova aparecia duas vezes na agenda (no horário original e no novo). Agora só o horário novo aparece; a original continua gravada, aparece no filtro "Remarcada" e se abre pelo link "Mudar a data ou desfazer a remarcação" da sessão nova (ADR-158). Em 2026-12-08, o mesmo conserto chegou à agenda de hoje do **painel**, que ainda duplicava, e ao resumo do dia por WhatsApp (função `so_no_destino`). `atendimentos`, `agenda`, `indicadores` e `lembretes` passam no PostgreSQL local | Falta a Flávia ver no Render, no painel e na aba Agenda |
| **Lembrete de sessão remarcada** (2026-12-04) | Duas pacientes da Alice com lembrete ligado não receberam a confirmação em 03/12: as duas sessões eram **remarcadas** de outro dia, e o lembrete só olhava a frequência e as avulsas marcadas. O agendador rodou, a Meta entregou os outros e nada foi recusado. Agora o horário novo da remarcada também recebe lembrete (a linha entrou no commit `0a3c932`; o teste e o registro de falha do envio, no commit seguinte). Uma terceira paciente, remarcada para 04/12 08:00, também ficou sem. Depois, a pedido da Flávia, o lembrete **passa** da original para a nova: a original não recebe, a nova recebe mesmo que a original já tenha sido avisada, a remarcada em cima da hora recebe no disparo seguinte (exceção ao RF09) e a remarcada de remarcada avisa só o último horário (`lembretes/tests/test_remarcada.py`) | Nada a configurar. Conferir no próximo lembrete de uma sessão remarcada |
| **Lembretes da Alice, segunda queixa** (2026-12-04) | Conferido na Meta e no banco: a Meta entregou 100% do que o Polaris mandou; conta, número e os 8 modelos aprovados. O que faltou: pacientes ligadas **depois** da hora do lembrete daquela semana (RF09), as remarcadas (já corrigido) e paciente sem frequência nem sessão marcada (o sistema não sabe quando avisar). O resumo de pendências da Alice (sexta, 18h) **não saía com a semana em dia**: agora sai sempre (RF14). A tela de WhatsApp do paciente avisa quando não há horário na agenda. Simulação com os dados de produção: todos os lembretes da semana de 07/12 saem Conferido em produção em 08/12: o resumo de sexta 18h, o lembrete de segunda e os quatro de terça saíram, e as pacientes responderam. Em 08/12, a pedido da Flávia, o lembrete **ligado tarde** (ou com a antecedência mudada depois da hora do aviso) sai no disparo seguinte, se a sessão não começou (exceção ao RF09, campo novo `whatsapp_lembrete_ajustado_em`, migração `pacientes/0015`) | Nada a configurar |
| **Resumo da agenda e remarcação** (2026-12-08) | O resumo da agenda da manhã se reorganiza com a remarcação feita antes do envio: a original sai, a nova entra se for hoje (já vinha do `4d12fa8`, ADR-158); faltava tirar a remarcada sem data nova e a cancelada, que ainda contavam como sessão. Remarcada depois do envio não gera outro resumo. Testes em `lembretes/tests/test_agenda_remarcada.py` | Nada a configurar |
| **Rodada de UX/UI** (2026-12-13 e 14, ADR-163) — feita na branch `ux-ui-melhorias` | Nove blocos aprovados um a um: dinheiro com milhar e sem "(ADR-…)" na tela; Recebido · A receber · Total do mês e os selos Pago · A receber · Vence hoje · Atrasado (a mensalidade só atrasa no dia seguinte); dock com Material Symbols e cabeçalho único da ficha; o (?) no lugar do texto fixo, aviso de testes que fecha e "Tudo em dia"; recibos marcados um a um ou todos; cartões de paciente por gravidade, presença do mês igual na lista e na ficha, links de cadastro em abas; "Encerrar cadastro" no fim da ficha; legenda da agenda só com o que está na tela, Meus horários em grade com formulários recolhidos, "Ajustar todos" nas férias; botões de Documentos com o mesmo peso e o realizado em destaque no Fluxo. Testes das apps tocadas verdes no PostgreSQL local (bancos `ux_dev` e `ux_tela`); telas conferidas no computador, no celular e no Noturno; prints do tour refeitos | **Unida à `main` e enviada em 2026-12-14**, com o OK da Flávia; o Render publica sozinho. Falta ela olhar no Render (item 5.9) |
| **Horas de trabalho semana a semana** (2026-12-13, ADR-161) | O compromisso pergunta "É trabalho?" (só o trabalho conta nas horas; o resto ocupa a agenda). A Agenda e Meus horários abrem com as horas da semana e do mês (feitas · por registrar · pela frente), e Meus horários mostra esta semana e as quatro seguintes no lugar da média da semana-tipo. O cartão "Sua agenda em…" traz as semanas do mês ou os meses do ano; o relatório, só o feito, semana a semana ou mês a mês. `agenda`, `indicadores`, `atendimentos` e `lembretes` no PostgreSQL local; conferido na tela (computador e celular, banco `horas_dev`) | Falta a Flávia ver no Render. Em aberto, esperando o uso: "não aconteceu nesta data" num compromisso (P-122) |
| **Segunda rodada de UX/UI** (2026-12-14 a 16, ADR-165) — feita na branch `ux-ui-melhorias-4-a-8` | Nove etapas, cada uma com plano e aprovação: (0) levantamento; (1) estilos em `static/css`, com cache; (2) seis tamanhos de letra e três pesos; (3) contraste medido e a quinzenal em verde-azulado; (4) cabeçalho integrado à página, barra compacta ao rolar e menu da conta; (5) nome do paciente leva à ficha, botões em dois tamanhos, um controle segmentado só; (6) busca sem acento, rascunho automático da anamnese e do registro (migrações `prontuarios/0010` e `0011`), janela de confirmação do Polaris e trava de clique duplo; (7) páginas de erro próprias, faixa de sem conexão, "Tentar de novo" e espera da IA com Cancelar; (8) Painel de 69 para 44 consultas ao banco com a página idêntica, Word e PDF carregados só ao exportar e `--preload` no gunicorn. Prints do tour refeitos (58). Suítes verdes no PostgreSQL local, fora as falhas antigas | ✅ Unida à `main` e publicada em 2026-12-16, a pedido da Flávia. Falta ela ver no Render (item 5.10) |
| **Escrita de interface** (2026-12-17, ADR-166) — feita na branch `escrita` (worktree `.claude/worktrees/escrita`) | Só texto exibido: glossário (sessão, atendimento, falta, A receber), "Seu perfil", "Seus horários", "Sair da conta", o sistema sem primeira pessoa, mês e dia em minúscula no meio da frase (catálogo em `locale/`), ajuda fora do campo. Conta com tratamento Feminino/Masculino/Neutro (as existentes ficam Neutro); gênero do paciente em lista fechada, com o texto livre convertido (`pacientes.0016`); `core.generos.generizar`. Eventos do Google viram "Sessão — …" | Feita, testada, conferida nos três tratamentos e aprovada: commit `acca013` na `escrita`, **não unida à `main`**. Depois vem o pedido do celular (branch `celular`, plano primeiro) |
| **Polaris no celular** (2026-12-17, ADR-167) — feita na branch `celular` (de `escrita`) | Registro que começa no botão grande de gravar, com "Prefiro escrever", "Ver o último registro" e "Como escrever o registro"; as seis folhas com alça, título, contexto, ✕, botão preso no pé e "Fechar sem salvar?"; pagamento com Valor e Pago em lado a lado, forma em botões grandes e a máscara de dinheiro; telefone com teclado de telefone; autocompletar só nos dados da própria pessoa; todo toque com 44×44; Painel sem o botão "Agenda" | Unida à `main` e publicada com a escrita em 2026-12-17, a pedido dela ("termina aí e sobe as atualizações") |

## 4. Estado dos épicos

| Épico | Estado |
|---|---|
| E1 Transições e carregamento | ✅ entregue (fatias 1 e 2) |
| E2 Lembretes no quiz de cadastro | ✅ entregue |
| E3 Versão celular | ✅ entregue; ajustes de 2026-12-01 no commit `b1a775d`, com os testes ainda por confirmar (item 5.4). **2026-12-17: segunda passada (ADR-167)**, publicada: registro, folhas, campos e alvos de toque (item 5.12) |
| E4 Tutorial com telas reais | ✅ entregue; 2026-12-02: conserto do tour que travava a tela, tour de 6 passos que abre com a tela real, "Rever o tutorial" em Configurações. **2026-12-13: refeito a pedido da Flávia** — 30 passos em 5 capítulos (Painel, Pacientes, Agenda, Prontuários, Financeiro) que se pode pular, cada função na tela de verdade, etiqueta "Exemplo com dados fictícios"; aprovado tela por tela (item 5.8). A migração `contas/0017` reabre o tutorial uma vez em **todas** as contas no deploy (decisão da Flávia, para ela e quem testa verem o novo) |
| E5 Landing page | 🟡 estrutura decidida; posicionamento e preço esperam o E7 |
| E6 Relatórios mensal e anual | ✅ entregue |
| E7 Assinatura (Asaas, preço) | ⏸️ parado: a Flávia vai decidir o modelo de negócio com os sócios |
| E8 Google Agenda | ✅ **no ar desde 2026-12-08** (ADR-159): projeto no Google Cloud da conta do Polaris, só o escopo não sensível, app publicado sem verificação, política de privacidade em `/privacidade/`. A chave de cada psicóloga fica cifrada. Falta o primeiro teste de conexão de verdade (item 5.7). **2026-12-12: v2 nos dois sentidos decidida (ADR-160). 2026-12-13: fatias 1 e 2 construídas** — a agenda inteira vai ao Google (frequências como evento que se repete, compromissos, férias e remarcações), desligar apaga o calendário, e a sessão arrastada lá vira pergunta na agenda; e a chave "Trazer" mostra os compromissos do Google na agenda (lidos na hora, nunca guardados), avisa conflito ao salvar e tira vaga. Conferido com o Google simulado; falta o teste de verdade e declarar os escopos novos no Google Cloud (item 5.7) |
| E9 Financeiro PJ | ✅ calculadora de Fator R entregue; NFS-e é do Paulo ([nfse.md](nfse.md)) |
| E10 Consultor (IA de conhecimento) | ✅ fatias 1 a 5 entregues (ADR-151, 154, 150, 155 e 156). Para ligar o vigia em produção, falta a Flávia cadastrar `/consultor/vigiar/` no agendador externo (item 6). **2026-12-14: o Paulo construiu a ADR-162** (a Flávia alimenta o Consultor: PDF, orientações, assuntos, chat da curadora, roteamento pela Decisions API), unida à `main`; a reescrita da pergunta na língua das normas (`ia.consultas_de_busca`) foi juntada ao roteamento dele (item 5.6). **ADR-164:** a curadora cura pela conta do dia a dia, sem ser superusuária (botão "Construir o Consultor") |
| IA de prontuário (fora dos épicos) | ✅ 2026-12-02: guia de como escrever cada ponto, IA na linguagem do CFP com as quatro partes separadas e conferência na tela, anonimização do par do casal, contatos e pagador (ADR-153). Avaliação com a API: 7/7 |
| Férias e folgas (fora dos épicos, ideia da Alice) | ✅ 2026-12-04 (ADR-157, resolve a P-47): aba **Férias** na agenda; nos dias da pausa nada é previsto, nenhum lembrete sai e nada fica a cadastrar, e tudo volta sozinho depois. Avulsa marcada sai só com o sim, sem virar cancelamento. **Ajuste temporário da mensalidade** por período, com a conta proporcional às sessões. Conferido na tela (banco local `pausa_dev`, conta `ana@exemplo.com` do `semear`). Falta a Flávia ver no Render |
| Horas de trabalho (fora dos épicos, pedido da Flávia) | ✅ 2026-12-13 (ADR-161): horas de verdade na semana e no mês, em Agenda e Meus horários, e no relatório semana a semana (mensal) e mês a mês (anual); compromisso marcado como trabalho ou não. Falta a Flávia ver no Render |
| Escrita de interface (fora dos épicos, pedido da Flávia) | ✅ 2026-12-17 (ADR-166): unida à `main` e publicada com o celular (item 5.11) |
| UX/UI (fora dos épicos, pedido da Flávia) | ✅ 2026-12-14 (ADR-163), unida à `main`. Falta a Flávia ver no Render (item 5.9). **Segunda rodada (ADR-165) unida à `main` e publicada em 2026-12-16**; falta ela ver no Render (item 5.10) |
| E11 Mapa do caso | 🛠️ v1 construída no branch `mapa-do-caso` (app `estudos`; tudo no GitHub até `35a1946`, testes verdes), **não unida à `main`**. 2026-12-02: virou **mapa visual** (ADR-152: Quadro · Rede · Texto); **v2 construída** no mesmo branch (`9014ddf`, EC-20 a EC-33), esperando a revisão das telas (item 5.3) |

## 5. O que fazer a seguir (em ordem)

### 5.0 Prontuário em produção: "Corrigir" no lugar de "Cadastrar sessão" (relatado e corrigido em 2026-12-17)
Ela relatou que não conseguia fazer prontuário: no Painel a sessão aparecia com "Corrigir", como se já estivesse
cadastrada. Causa: a sessão marcada antes da hora (avulsa ou remarcada com data, estado `AGENDADA`, "prevista") fica
gravada, e o Painel contava toda sessão gravada como cadastrada. Sem dizer como foi, não nasce o prontuário. Agora o
Painel conta a prevista como não cadastrada ("prevista" ou "a cadastrar", com "Cadastrar sessão"), e a tela que abre
diz "Cadastrar sessão". Branch `sessao-prevista`. O banco Neon ao alcance do Claude é o antigo (último acesso em 01/12):
o de produção não foi consultado.

### 5.1 Consertar os testes que já falhavam: ✅ todos resolvidos (item 1 em 2026-12-02, itens 2 a 4 em 2026-12-18)
A suíte completa tem 4 grupos de falha antigos, nenhum do Consultor:
1. ✅ **Resolvido em 2026-12-02** (`atendimentos/google_sync.py`, `_depois_do_commit`). Era defeito real do E8 e
   **quebrava produção**: toda sessão cadastrada era salva, mas a tela respondia com erro, porque a projeção no
   Google rodava depois do commit, quando o middleware já tinha zerado o escopo. Os 14 erros sumiram. Por trás deles
   apareceu um teste que procurava `avisoDesfazer` (o nome está sempre no script do `base.html`), também corrigido.
   Por trás deles apareceu ainda `test_horario_no_cadastro`, que quebrava **toda quarta-feira**: usava "hoje + 20"
   para uma paciente de terça, e às quartas essa data cai na própria terça, quando a regra começa hoje por decisão
   (ADR-120, `c0deed5`). O código estava certo; o teste fixa agora o dia da semana e ganhou o caso oposto.
   `atendimentos` passa inteiro (171 testes).
2. ✅ **`documentos/tests/test_telas.py::ArquivoDoPaciente`:** o teste procurava "1 guardado", e a tela diz desde a
   ADR-112 "1 produzido aqui, 1 em rascunho". O teste foi atualizado.
3. ✅ **`assinaturas/tests/test_fluxo.py` (16 erros):** a senha do teste ganhou maiúsculas (ADR-130).
4. ✅ **`indicadores/tests/test_graficos.py::GraficoDeHorarios`:** olha o mês de ontem, não o de hoje.

### 5.2 Consultor (E10), fatia 2: ✅ construída em 2026-12-02 (ADR-154)
Página `/consultor/` com botão no topo, resposta com fonte numerada e trecho literal, nomes tirados por código,
citações conferidas por código, "não encontrei" com a quem perguntar, conversas e 👍/👎 com dono. 60 testes do app;
conferida na tela, no banco local, com a IA de verdade. Detalhes em [demandas.md](demandas.md) ("E10 — fatia 2
construída"). **Próximo do E10:** a fatia 3 (item 5.6). ✅ 2026-12-18: `prontuarios/ia` importa a anonimização de
`core/anonimizacao.py`; não há mais cópia.
**Decisões da Flávia:**
1. ✅ **Botão no topo**, ao lado da conta, em toda tela, que **leva a uma página só do Consultor** (`/consultor/`),
   não a um painel lateral (2026-12-02).
2. ✅ Teto: **100 perguntas por mês por conta** (Flávia, 2026-12-02).
3. ✅ Quando não encontra, **sempre** indica a quem perguntar: Orientação do CRP para ética, contador para imposto,
   supervisão para o caso clínico. Nunca completa com conhecimento próprio do modelo (Flávia, 2026-12-02).
4. ✅ **A página, enxuta** (2026-12-02): só título, campo, Perguntar e dois links — "Saiba o que o Consultor pode
   responder" (quadro por cima, com 6 perguntas de exemplo) e "Veja as trilhas de aprendizado". "Suas conversas" é
   link no canto (histórico com apagar). Aviso "Tirei o nome de 1 paciente antes de enviar" só quando o código tira
   um nome. Texto completo em [demandas.md](demandas.md).

### 5.3 Mapa do caso (E11): terminar o branch e revisar as telas
1. ✅ **Feito em 2026-12-02:** o trabalho local foi para o GitHub (`cf61e31`) e o branch recebeu a `main` (`35a1946`,
   com o conserto do E8 e o Consultor). `estudos` (44), `atendimentos` (171) e `pacientes` (100) passam no PostgreSQL
   local. De quebra: o título repetido agora é conferido em Python (`casefold`), porque a constraint com `Lower()` não
   dobra acento num banco com ctype "C", como o local. Num worktree novo, rode `collectstatic` antes dos testes de tela.
2. 🔄 **Mudança de rumo em 2026-12-02 (ADR-152):** a Flávia achou a v1 "texto corrido demais" e decidiu um **mapa
   visual**: o quadro é a tela principal, com três vistas do mesmo material (Quadro, Rede, Texto), conversíveis nos
   dois sentidos, sem IA. User Stories EC-20 a EC-33; [mapa-do-caso.md](mapa-do-caso.md), seções 7 a 9. A rodada
   abaixo foi respondida com "faça o recomendado" (ADR-152, itens 11 a 13). ✅ **v2 construída em 2026-12-02**
   (`9014ddf` no branch): modelos `Quadro`/`Area`/`Cartao`/`Seta` com RLS; as três vistas em `templates/estudos/_mapa.js`
   (zoom e Rede feitos à mão, sem biblioteca nova; ver o fim da ADR-152); texto ↔ quadro em `estudos/quadro.py`;
   "Texto em quadro" com prévia; baixar Texto em PDF/DOCX com iniciais e `.canvas`; cartão que cresce vira nota;
   celular abre no Texto. Testes: `estudos` 77, `pacientes` 100, `core` 100, `atendimentos` 171, verdes no local.
   Conferido na tela (banco local `mapa_dev`, conta fictícia `mapa@exemplo.local`): criar com dois cliques, arrastar,
   ligar pela bolinha, rótulo, Rede, escrever no Texto, prévia e gravação do "Texto em quadro", celular.
   2026-12-02, na revisão: o "Texto em quadro" "bugou" porque a sessão caiu. Causa: os servidores locais de
   outras conversas rodam no mesmo `localhost` e dividem o cookie de login (só acontece na máquina de testes). O
   servidor local do mapa agora usa cookies com nome próprio (`settings_mapa_local` no scratchpad). No produto
   (`69d49fc`): sessão que cai vira o aviso "Sua sessão terminou… Entrar de novo", e a chave de proteção é lida a
   cada gravação. O exemplo do campo "Texto em quadro" foi para a ajuda (parecia texto já escrito).
   **Próximo passo:** a Flávia seguir olhando as telas e dizer o que mudar; depois, unir à `main` com o OK dela.
   Não conferido na tela: o tema Noturno do quadro (as cores foram medidas, não vistas). Decisões da rodada:
   - No celular, qual vista abre? ➡️ Texto (ler e escrever); Quadro e Rede para olhar, mover e dar zoom; montar o
     quadro com folga, no computador.
   - Levar o quadro à supervisão: baixar a vista Texto em PDF/DOCX? ➡️ Sim, só para a psicóloga, com o nome do
     paciente trocado pelas iniciais por padrão.
   - Cartão e nota são a mesma coisa? ➡️ Sim: todo cartão pode crescer e virar nota (abre o texto longo); a gaveta
     lista só os cartões com texto longo.
   As perguntas da revisão da v1, abaixo, passam a valer para a gaveta de notas:
   - Tela 2: em "O que aponta para cá", mostrar o texto limpo em vez da marcação crua (`[[Hipóteses]]`, `#plano`)?
     ➡️ Texto limpo.
   - Tela 8: editar nota abre página inteira, mas o padrão do Polaris é painel lateral. Para texto longo, qual?
   - Tela 8: não há "Desfazer" depois de salvar, porque no caderno nada se apaga. Fica assim?
   - Tela 9: a nota nova deveria vir com algum modelo?
3. Com as respostas aplicadas e os testes verdes, **unir `mapa-do-caso` à `main`** com o OK da Flávia.

### 5.4 Polaris no celular (E3): ✅ superado
O celular foi refeito pela ADR-167 (item 5.12), e a suíte inteira passou em 2026-12-18.

### 5.5 Fatos que o Claude ainda precisa conferir
- ✅ 2026-12-18: a **Lei 15.352/2026** existe (25/02/2026, conversão da MP 1.317/2025) e dá a redação do art. 5º,
  VIII e XIX da LGPD; os dois incisos do acervo batem palavra por palavra com o Planalto (o DOU dá captcha: lido pelo
  índice de busca). O resto do `lgpd-trechos.txt` não foi comparado.
- ✅ 2026-12-18: a **Res. CFP 09/2024** do acervo bate palavra por palavra com o DOU de 30/07/2024 (Seção 1, p. 167),
  inclusive nas falhas do próprio original; o AtosOficiais tem outra redação, e o acervo segue o DOU.
- O curso de especialização no livro-caixa continua sem resposta oficial (trilha 01, lição 6).
- ✅ 2026-12-18, **ADR-153:** a lista de procedimentos por abordagem e o vocabulário de estado em
  `prontuarios/guia.py` foram conferidos abordagem por abordagem (fontes no cabeçalho do arquivo). Nenhum
  procedimento estava na escola errada; 13 nomes passaram ao usado na literatura brasileira, "busca de sentido" (que é
  conceito) virou "modificação de atitudes", e "evitou", "resistiu" e "na maior parte da semana" saíram do
  vocabulário por já interpretarem. Só a tela de apoio muda: o prompt da IA não lê essas listas.

### 5.5b IA de prontuário (ADR-153): o que fica
- Mudou o prompt ou o modelo (`OPENAI_MODELO`)? Rode `python manage.py avaliar_redacao --mostrar` (relatos
  fictícios, API de verdade, custa centavos) e compare com os 14/14 e 13/14 de 2026-12-02 (14 casos: 6 de hipótese disfarçada e 1 de relato longo que precisa
  virar síntese; o que escapa às vezes é circunstância curta, como "planos para o fim de semana").
- ✅ 2026-12-18: a anonimização mora só em `core/anonimizacao.py`; `prontuarios/ia.py` importa de lá.
- 2026-12-09: "texto esquisito e não gera" era áudio mudo que o Whisper transcreve como "Legendas pela comunidade
  Amara.org" (adendo 3 da ADR-153). Corrigido e no ar; falta só a Flávia gravar um relato de verdade na tela e
  confirmar. Se acontecer de novo, a tela agora diz "a gravação ficou muda": é o microfone (mudo ou o errado).
- 2026-12-11: no ar, a IA dizia "Não consegui falar com a OpenAI agora"; daqui, com a chave do `.env`, tudo
  funcionava, e o código engolia o erro real sem log. Commits `e1d7bc1` (o erro vai para o log do Render e o recado
  traz o código entre colchetes) e `e94901e` (chave e modelo chegam limpos de aspas, espaço, quebra de linha e
  caractere invisível; modelo recusado cai para o `gpt-4o`; espera de 100 s). A causa no ar **não foi vista**: falta
  a Flávia testar no ar. Se o recado voltar, o código entre colchetes, ou o log do Render, diz a causa. O
  `render.yaml` não define `OPENAI_MODELO`: no ar o modelo é o `gpt-4o`, a menos que o painel diga outro.
- Para ver a tela: o banco local `consultor_dev` tem a conta fictícia `guia.registro@exemplo.com` (senha no script
  `rodar_guia.py` da conversa de 2026-12-02; se ele sumiu, crie outra), com uma sessão realizada.

### 5.6 Fatias seguintes do E10
~~(3) trilhas na tela~~ ✅ construída em 2026-12-02 (sem obrigações do mês no painel, revogado) · ~~(4) vigia de normas e do CNES~~ ✅ construída em 2026-12-02 (ADR-156) · ~~(5) rede RAPS, trabalho multiprofissional e fichas de leitura~~ ✅ construída em 2026-12-02 (ADR-155).
- 2026-12-14: a busca da pergunta agora junta, por posição, a pergunta escrita, até 3 versões dela na língua das normas (`ia.consultas_de_busca`, `gpt-4o-mini`) e a pergunta somada à anterior, todas dentro do assunto que o roteamento da ADR-162 escolheu. Os 17 de `test_busca` passam com e sem chave da OpenAI (conferido em 2026-12-18). A Decisions API (`gpt-6-luna`) ainda não foi testada com a chave real.
- 2026-12-14, **ADR-164 construída:** campo `curadora_do_consultor` na conta (marcado no admin), marca de sessão `hamilton.curadora` que só a escrita das sete tabelas do acervo aceita, e o botão "Construir o Consultor" na página do Consultor, só para quem pode curar. No ar desde 2026-12-15, com a conta da Flávia marcada (item 6).

### 5.7 Google Agenda (E8): o que falta depois de ligado (ADR-159)
1. **Primeiro teste de verdade:** a Flávia entra no Polaris de produção, vai em Agenda › Google, clica em Conectar e
   autoriza com uma conta Google. Conferir que o calendário "Polaris — Atendimentos" aparece e que uma sessão futura
   vira evento. Se a tela ainda disser "modo simulado", as variáveis não entraram no Render.
2. ✅ **Feito em 2026-12-08:** `IntegracaoGoogle.refresh_token` cifrado em repouso (`core/cifra.py`, migração
   `agenda/0013`, ADR-159). Não troque o `SECRET_KEY` do Render sem saber que todas terão de reconectar o Google.
3. O descarte em 90 dias e os avisos da ADR-038, que a política de privacidade já descreve: construir junto com a
   cobrança de verdade (E7), antes da primeira cobrança.
4. **v2 nos dois sentidos (ADR-160, histórias US-E8-01 a 10 em `demandas.md`), a construir em três fatias:**
   (1) ✅ **Mandar tudo, construída em 2026-12-13** (adendo da ADR-160): `google_series.py`, `google_sinais.py`,
   `google_mudancas.py`, mapa `SerieGoogle`. No teste do item 1, conferir também: uma frequência aparece como evento
   que se repete; arrastar uma ocorrência no Google faz a agenda perguntar; "este e os seguintes" no Google é
   reconhecido (o formato `<id>_R<data>` não foi visto numa conta real); Desligar some com o calendário.
   (2) ✅ **Trazer, construída em 2026-12-13** (segundo adendo da ADR-160): `agenda/google_leitura.py`, chave em
   Agenda › Google, conflito em `atendimentos/views.py` (`_parar_no_conflito`), testes em `test_google_trazer.py`.
   ✅ **2026-12-13: a Flávia declarou** `calendar.events.readonly` e `calendar.calendarlist.readonly` na tela Data
   Access do projeto `polaris-517117`; as duas caíram em "escopos sensíveis" (não restritos). O pedido de verificação
   **não** foi enviado (fatia 3). No teste: ligar "Trazer" mostra a tela "O Google não verificou este app"; as duas caixas marcadas ligam,
   uma desmarcada não liga; um compromisso pessoal aparece na agenda; marcar sessão por cima pergunta; desligar
   "Mandar" com "Trazer" ligado mantém a leitura. Conferir também os nomes de escopo que o Google devolve
   (`token["scope"]`), que não foram vistos numa conta real. (3) **Verificação do Google**, que espera o domínio
   (P-121).

### 5.8 Tutorial (E4): o que ficou de 2026-12-13
- O texto mora em `contas/boas_vindas.py` (`Passo` com `capitulo` e `itens`); os prints, em `static/img/tour`, saem
  de `manage.py gerar_prints_tour [chave ...]` contra a conta de `semear_tour`, que agora cria **um exemplo de cada**
  pendência e situação de cobrança (`montar_vitrine`). Ferramenta nova no Polaris = passo novo + entrada nova no
  comando; o teste `test_todo_passo_do_tour_tem_os_dois_prints` acusa o print que faltar.
- O registro do passo "O registro na linguagem do prontuário" é exemplo escrito à mão: a captura não chama a OpenAI.
- Achados ao fotografar: ~~o cadastro de paciente mostra "(ADR-065)"~~ (corrigido na rodada de UX/UI, ADR-163); ✅ 2026-12-18: `semear_tour --apagar` voltou a recriar a conta (o recebimento externo é apagado antes;
  teste em `core/tests/test_semear_tour.py`).

### 5.9 Rodada de UX/UI (ADR-163): conferir no Render
1. ✅ Unida à `main` em 2026-12-14, com o OK da Flávia. Na união, a `main` trouxe a ADR-162 da curadora do
   Consultor — por isso a desta rodada é a 163 — e a tela do Google com as duas chaves, que ficou com o (?) da rodada.
2. A branch `ux-ui-melhorias` pode ser apagada depois que a Flávia olhar.
3. Para conferir na tela: Painel (receita do mês, recibos "✓ emitido"), Pacientes (cores dos cartões, "Desde o
   início", Link de cadastro em abas), ficha (fim da página, "Encerrar cadastro"; Anamnese com os controles no foco),
   Agenda (legenda; Meus horários em grade; Férias › "Ajustar todos"), Financeiro (selos; Fluxo de caixa) e a vitrine
   `/vitrine/`, que mostra cada componente novo nos dois temas.
4. Fica da rodada: no Meus horários em janela estreita, "quinzenal" pode cortar no bloco (o nome inteiro aparece ao
   passar o mouse); e a falha antiga de `documentos` (item 5.1, 2) continua.

### 5.10 Segunda rodada de UX/UI (ADR-165): conferir no Render
1. Está na branch `ux-ui-melhorias-4-a-8` (worktree `.claude/worktrees/ux-ui-melhorias`), um commit por etapa, de
   `f58f7ff` (Etapa 1) a `70ce0c9` (Etapa 8), mais o do fechamento e o das propostas decididas. **Unida à `main` e
   enviada em 2026-12-16**, a pedido dela.
2. Na união, a ADR-164 (curadora do Consultor) e a 165 caíram no mesmo ponto do `complicacoes.md` (ficou 164 antes
   de 165), e o link "Construir o Consultor" da ADR-164 foi para o cabeçalho novo da página do Consultor.
3. Depois do deploy: conferir no painel do Render se o "Start Command" ganhou `--preload` (só muda sozinho se o serviço
   segue o `render.yaml`) e ler no log a linha "Polaris carregado em X s". A migração `prontuarios/0011` liga o RLS da
   tabela nova; o build já roda `migrate`.
4. Para conferir na tela: o cabeçalho de qualquer página e a barra compacta ao rolar; o menu da conta; a busca de
   Pacientes (com e sem acento); o registro de sessão e a anamnese (escrever, sair e voltar: "Recuperei…"); excluir
   um pagamento (a janela do Polaris); um endereço que não existe (a página 404); o Painel (deve estar igual, mais
   rápido).
5. Para refazer os prints: `semear_tour --apagar` (consertado em 2026-12-18, item 5.8), suba o servidor com uma `OPENAI_API_KEY` falsa (a captura não chama a
   OpenAI) e rode `gerar_prints_tour --base-url …`.

### 5.11 Escrita de interface (ADR-166): publicada
1. Branch `escrita` (commit `acca013`), unida à `main` com o celular e publicada em 2026-12-17, a pedido dela.
2. No deploy rodam as migrações `contas.0019`, `pacientes.0016` (converte o gênero guardado) e as
   `textos_da_interface`. A conversão é reversível; a marca de cis ou trans não volta.
3. Depois do deploy: cada conta aparece como Neutro até escolher em Seu perfil. Os eventos do Google são reenviados
   uma vez com o título "Sessão — …".
4. ✅ Decididos em 2026-12-18 (branch `pendencias`): "Autoria" segue a conta; a Autorização ficou sem "(a)" (o anexo do
   CFP é modelo); o masculino genérico no plural fica.
5. O pedido "Polaris no celular" veio em seguida (item 5.12).

### 5.12 Polaris no celular (ADR-167): publicado
1. Branch `celular` (de `escrita`), unida à `main` e publicada em 2026-12-17.
2. Conferido em 375px e 320px, sem rolagem lateral; testes novos em `core/tests/test_campos_do_celular.py` e
   `prontuarios/tests/test_celular.py`; 58 prints do tutorial refeitos (o do registro no celular mostra o botão grande).
3. Falta ela ver num celular de verdade: puxar a folha para baixo, o teclado do iPhone com o botão do pé à vista, e o
   autocompletar no cadastro de paciente (deve oferecer nada).
4. Ficaram de fora de propósito: links no meio de frase (no balão de ajuda, nos aniversariantes) continuam pequenos.

### 5.13 Paleta Jacarandá (ADR-171): publicada
1. Branch `claude/paletas-roxo-7252f6`, publicada em 2026-12-22 a pedido dela. Só visual: nada muda no banco. Comparação
   que ela viu ao escolher: `design/paletas-roxo.html`.
2. Ela viu rodando no local e fechou as estrelas: oito pontas, bem pequenas, brancas (adendo da ADR-171).
3. Prints do tutorial refeitos em 2026-12-22, com a barra lateral curta e o conserto do fundo rosa no campo em foco e nas opções vazias (adendo da
   ADR-171); publicados no mesmo dia. Para refazer: `semear_tour` só deixa a sessão de hoje do Marcos pronta se já
   passou das 14h e, **às terças**, nem assim (ele tem sessão fixa nesse dia): cadastre-a como presente antes.
4. Publicadas junto, três falhas antigas de tela consertadas: no mês da Agenda toda coluna tem o nome do dia (e o mês que começa no
   sábado não abre com uma linha vazia), a casinha fora do mês não fica branca no Noturno e some no celular; em Links de
   cadastro, no celular, a data da situação desce de linha em vez de ser cortada.

## 6. Decisões que esperam a Flávia (fora do dia a dia)
- **ALL-OS (ADR-172, publicado em 2026-12-24):** o texto do pop-up é **provisório**; ela manda o definitivo depois de
  conversar com o pessoal da Allos, e troca-se só em `templates/components/_all_os.html`. Na mesma conversa: conta no ALL-OS
  incluída para quem assina o Polaris. Faltam também refazer os prints do tutorial (mostram o botão antigo no Painel) e
  consertar o `semear_tour`, que à tarde marca dois pacientes no mesmo horário (falha `core.tests.test_semear_tour`).
- **Teto mensal da IA de prontuário (ADR-114, 2026-12-24):** ela bateu nos 40 textos da IA no mês. Salvar prontuário não
  tem limite (aviso corrigido e teste novo). ✅ Ela decidiu subir o teto da IA para 100 por conta. Trocado
  à mão no painel do Render em 2026-12-24. ⚠️ O serviço que vale é o **Polaris** (`hamilton-zdsf.onrender.com`), e ele
  **não pega sozinho** os valores do `render.yaml`: variável nova ou mudada se troca no painel. Quem segue o arquivo é
  outro serviço, `hamilton` (`hamilton-d09x.onrender.com`), cuja publicação falha a cada envio; falta ela dizer se
  ele ainda serve para algo.
- **Seus horários reorganizada (ADR-169, branch `meus-horarios`, 2026-12-18):** ✅ publicada em 2026-12-18 (`9a38545`), com
  a migração do Google como trabalho (`0017`/`0018`, só o código do evento, com RLS). Observação, sem decisão pedida: o compromisso pessoal que se repete fora do horário
  livre (pilates às 12h) estica a semana do mapa como o de trabalho já esticava (ADR-124) e entra no total da ocupação.
- **Conflitos entre decisões achados em 2026-12-18 (ADR-168):** três ela já decidiu (horário com sessão não recebe
  outra, com a saída na tela; "Cobrar" fica marcado; "Pendências" fica). Os lembretes saíram do Painel e as cores
  da agenda passaram na ADR-110 (ADR-168, itens 10 e 11), e o guia visual diz o que está no ar (item 8). As telas
  podem mostrar os blocos de estatística do `indicadores`; conta e regra, não (item 12). Nada desta rodada fica em
  aberto.
- ~~**Segunda rodada de UX/UI (ADR-165):** o favicon com a estrela ✦.~~ ✅ Decidido e feito em 2026-12-18 (ADR-168,
  item 9). As outras três propostas ela decidiu em
  2026-12-16 (já publicadas): autora e "Polaris" nas propriedades do PDF e do
  Word; dock do celular com 12px; a borda de campo sobre o céu fica como está.
- ~~**Cobrança vencida com selo próprio?**~~ ✅ Resolvido na rodada de UX/UI (ADR-163): a cobrança tem os selos Pago ·
  A receber · Vence hoje · Atrasado.
- **E10, vigia do Consultor:** cadastrar no agendador externo (o mesmo que chama `/lembretes/disparar/`) a rota
  `/consultor/vigiar/`, a cada 15 minutos, com o mesmo cabeçalho `X-Cron-Segredo`. Sem isso o Consultor funciona, mas
  não confere as fontes nem importa o CNES. O Diário Oficial (INLABS) entra se ela criar uma conta lá.
- **ADR-164, curadora do Consultor:** ✅ 2026-12-15, no ar (migrações aplicadas no deploy) e a conta dela
  (`id 2`, a única superusuária de produção) marcada como curadora. Separar a superusuária numa conta só de
  administração foi oferecido e **a Flávia decidiu deixar como está** (2026-12-15): não insistir. Se um dia mudar,
  primeiro a conta nova de administração, depois desmarcar "Superusuário" na do dia a dia.
- **E7 / P-92:** preço e modelo de assinatura (com os sócios). Trava a seção de preço do E5.
- **P-115:** as cartilhas e notas técnicas do CFP podem entrar no acervo com o texto? Hoje entram só como link + ficha.
- **Conta Google do Polaris (`polaris.allos@gmail.com`):** decidido em 2026-12-08 que ela vira a dona de todos os
  serviços. Já é dona do Google Cloud. Falta pôr ela como administradora de Render, Neon, GitHub, Meta/WhatsApp e
  OpenAI (convite, sem refazer nada; o Claude confere o passo a passo de cada serviço na hora).
- **P-121, domínio próprio do Polaris:** a Flávia está pensando no nome (2026-12-12). Sem ele não há verificação do
  Google, e a chave "Trazer do Google" (ADR-160) fica com a tela de aviso e o limite de 100 pessoas. O Claude confere
  se o nome está livre e faz o passo a passo.
- **Política de privacidade (ADR-159):** dizer quem é o responsável (razão social e CNPJ, depende do E7) e levar a
  um advogado antes de abrir para clientes.
- A lista completa de pendências está em [perguntas.md](perguntas.md) (itens 🔴 e 🟡).

## 7. Ambiente
- **Produção:** Render, deploy automático a cada push na `main` (veja [DEPLOY.md](DEPLOY.md)). Banco: Neon, com duas
  URLs, a da aplicação (`hamilton_web`) e a do dono, só para migração e carga do acervo (ADR-046). O `build.sh` roda
  `migrate` e `carregar_acervo --publicar`.
- **Testes locais:** PostgreSQL 17 em `C:/Users/Flavia/AppData/Local/Programs/pgsql` (dados em `pgsql17-data`;
  `pg_ctl -D <dados> start`). Com
  `DATABASE_URL=postgresql://hamilton_owner:<senha local do README>@127.0.0.1:5432/<nome>` e `DEBUG=True`, rode
  `python manage.py test <app>`. Ele não tem a extensão de vetores: a busca do Consultor roda só por palavra, e o
  caminho do vetor se pula sozinho.
  ⚠️ Com algum teste falhando, `--parallel` cai com "cannot pickle traceback". A suíte ficou verde em 2026-12-18; se
  algo voltar a falhar, rode por app, em série.
- **Branches:** `main` (a que vale) · `ux-ui-melhorias` (ADR-163, já unida; pode ser apagada) · `mapa-do-caso` (E11, não unido) · `redesign` e `whatsapp-destravado` (antigos).
- **Segredos:** só no `.env` (fora do Git) e no Environment do Render. Nunca em arquivo versionado.
