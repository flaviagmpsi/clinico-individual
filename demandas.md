,,,# Demandas — Hamilton Individual

Documento vivo. User Stories derivadas das decisões em [complicacoes.md](complicacoes.md).
Cada história é rastreável até a ADR que a originou — se a ADR mudar, a história muda.

**Camada:** 🎨 Front · ⚙️ Back · 🗄️ BD · 🔒 Segurança/Compliance

⚠️ **Leia a legenda antes de confiar nas tabelas.** São duas colunas de estado, e confundi-las
é o erro mais caro que se pode cometer aqui:

| Coluna | O que significa |
|---|---|
| **Estado** | Quanto a história está **decidida**. `✅` = especificada, com ADR fechada. **Não quer dizer que exista código.** · `🟡` = depende de decisão aberta · `⏸️` fora do MVP · `❌` fora de escopo |
| **Código** | O que existe **rodando**. `🟢` no ar · `🟠` parcial · `⚪` não começado |

A esmagadora maioria das linhas está `✅ / ⚪`: **decidida e não construída**. O planejamento
correu 27 rodadas antes da primeira linha de código, de propósito.

---

## 🆘 Pendências abertas para resolver (atualizado 2026-11-16)

> Consolidado para um colega dev pegar e resolver. Em ordem de prioridade. O que está **✅ resolvido** abaixo é só
> registro — não reabrir.

### 1. 🟢 WhatsApp destravado — falta só ligar no Render (ADR-144)

> ✅ **Resolvido em 2026-11-16:** o cartão foi trocado na conta Meta (conta do Alan, Business `1691816692170162`) e o
> `health_status` da WABA Polaris voltou a `AVAILABLE`, sem o erro `141006`. Teste real com `agenda_do_dia`,
> `pendencias_da_semana` e `lembrete_compromisso` **chegou** no celular. Os 7 modelos estão `APPROVED`.
> **Falta:** gravar no Environment do Render `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_WABA_ID`,
> `WHATSAPP_API_VERSION` e `WHATSAPP_ATIVO=True` (hoje só `WHATSAPP_APP_SECRET`, `WHATSAPP_WEBHOOK_VERIFY_TOKEN` e
> `WHATSAPP_CRON_SEGREDO` estão lá). O histórico abaixo fica só como registro.

A feature de lembretes por WhatsApp está **pronta no código** e rodando em **modo simulado** (`WHATSAPP_ATIVO=False`).
Teste de ponta a ponta em 2026-11-15 mostrou que **ela não vai funcionar ao vivo ainda**, por um problema **na conta
Meta, não no código**:

- **Mensagem de sessão** (texto livre, dentro da janela de 24h) **entrega** ✅.
- **Template** (todo lembrete do sistema é template) **NÃO entrega** ❌. A Meta aceita (devolve `wamid` sem erro) e
  **descarta antes de enviar**.
- **Causa confirmada** pelo campo `health_status` da Graph API (não precisa de login, só do token do `.env`):
  a WABA está `can_send_message: BLOCKED`, erro **`141006` — "There is an error with the payment method. This will
  block business initiated conversations."** O cartão posto em 2026-11-04 falhou / não foi aceito.
- O número também tem *display name not approved yet* — isso **só limita o volume**, não é o bloqueio.

**Dados da conta** (todos lidos pela API): Business ID `1691816692170162` · app **Polaris** `1161658156725329` ·
WABA **Polaris** `1068509042871904` · phone number id `1413166918549157` (+55 31 8779-6335) · API `v26.0` ·
token do `.env` pertence ao **system user "Sofia_bot"**.

**Problema 1 (o nó de verdade): acesso à conta Meta Business.** A Flávia não consegue logar
(business.facebook.com → "conta errada ou não existe", provavelmente e-mail errado). O dono/admin do business pode
ser **outro e-mail** — a pista é o `Sofia_bot`: a conta parece da mesma leva da "Sofia", então quem configurou a
Sofia (provavelmente o Paulo) deve saber o login. **→ Descobrir qual conta/e-mail administra o business `1691816692170162`
e recuperar o acesso.**

**Problema 2: corrigir o método de pagamento.** Logado na conta: **Configurações do Negócio → Pagamentos** →
adicionar/corrigir o cartão. Só dá logado — a API não mexe em pagamento.

**Como verificar que destravou** (qualquer dev, só com o token, sem login):
`GET https://graph.facebook.com/v26.0/{PHONE_NUMBER_ID}?fields=health_status&access_token=...` → esperar
`can_send_message: AVAILABLE`.

**Depois de `AVAILABLE`, para ir ao ar (nesta ordem):**
1. Confirmar entrega: reenviar um template de teste e checar `analytics` da WABA (enviadas vs entregues) — ou o
   WhatsApp Manager.
2. Pôr **`WHATSAPP_APP_SECRET`** no Environment do Render (valida a assinatura `X-Hub-Signature-256` dos POSTs reais;
   sem ele o webhook rejeita os callbacks da Meta).
3. Virar **`WHATSAPP_ATIVO=True`** e fazer um teste controlado (só o próprio número primeiro).

**Pendência menor dentro disso:** os dois modelos reescritos em 2026-11-13 (`lembrete_compromisso`, `aviso_pagamento`)
foram reenviados e ficaram `PENDING` na Meta — ✅ **conferido em 2026-11-16: os 7 estão `APPROVED`**. O código não
muda (variáveis e ordem idênticas).

### 2. 🟠 Confirmar deploy no Render exige a `RENDER_API_KEY`

A chave **não está** nos `.env` locais nem no ambiente do shell — então não dá pra confirmar por API qual commit está
publicado. Com a chave, o comando está no `DEPLOY.md`:
`curl -H "Authorization: Bearer $RENDER_API_KEY" "https://api.render.com/v1/services/srv-davgmavavr4c73bun6jg/deploys?limit=3"`.
O deploy é automático no push; o site responde em `/saude/` (200 "ok"). **→ Guardar a `RENDER_API_KEY` num lugar
acessível (ou documentar quem a tem).**

### 3. ✅ Estatísticas (resolvido 2026-11-16, commit `b7c4671` — só registro, não reabrir)

- **Bug corrigido:** "Horário mais usado" / "Dia que mais atende" contavam `Recorrencia` cruas que cruzam o período
  (um caso que trocou de frequência no mês contava 2x; um caso encerrado no mês ainda contava). Agora
  `indicadores.estatisticas._frequencia_em_curso(periodo)` conta cada caso em curso uma vez, pela regra em vigor.
- **Melhoria:** a frequência na ficha do paciente mostra o **mês por padrão** e um alternador (CSS `:has()`, sem JS)
  para o **total desde o início**. Testes de regressão para os dois; 22 testes de `indicadores` verdes.

---

## 🎨 Redesign Polaris (ADR-140) — em andamento, ramo `redesign`

Direção nova: céu índigo, cartões brancos, Figtree/Newsreader, Claro+Noturno, computador e celular no mesmo
template. Fonte da verdade: [design/POLARIS_DESIGN.md](design/POLARIS_DESIGN.md) e `design/tokens.css`. Nada vai para
o `main` (no ar) antes da usuária aprovar o conjunto; `main` fica marcado na tag `antes-do-redesign`. Cada etapa
entrega a tela no computador e no celular e passa por conferência (testes + capturas Playwright 1440/390px, Claro e
Noturno, uma vez Compacta).

**Implementado e no ar** (merge do ramo `redesign` em `main`). Rollback num passo pela tag `antes-do-redesign`.

| Etapa | Entrega | Estado | Código |
|---|---|---|---|
| 1 | Tema (tokens no `_tema.html`, Figtree/Newsreader, céu, grão), dock (`_barra.html`), topo e faixa de testes (`base.html`), painel lateral→folha, aviso com Desfazer, Noturno+densidade, **vitrine `/vitrine/`** e script de capturas | ✅ | 🟢 |
| 2 | Painel (+ pendência de agendadas da ADR-139), Cadastrar sessão em painel lateral (fim do redirect da view), tour de boas-vindas no visual novo + textos | ✅ | 🟢 |
| 3 | Agenda (celular um dia por vez, estado Agendada) e Meus horários | ✅ | 🟢 |
| 4 | Pacientes, Novo paciente (painel largo / tela cheia) e a ficha com as quatro abas | ✅ | 🟢 |
| 5 | Prontuários, com a escrita assistida no celular | ✅ | 🟢 |
| 6 | Financeiro (pagamento, despesa, ganho em painel/folha) | ✅ | 🟢 |
| 7 | Documentos (a folha) | ✅ | 🟢 |
| 8 | Configurações, Meu perfil e Assinatura | ✅ | 🟢 |
| 9 | Entrada, Esqueci a senha, Criar conta e Cadastro pelo link | ✅ | 🟢 |

Decisões da rodada: borda de campo `#8E8CA4` (3:1); padrões tema "Seguir o computador" e densidade "Confortável".
**Refinos pós-deploy:**
- 🟢 **Cadastrar sessão em opções grandes** (ADR-142): os 4 conceitos em cartões, filtro futura/passada, e "Agendada"
  unificada a "Prevista". No ar.
- 🟢 **Salvar no painel atualiza a origem no lugar** (ADR-142): ao salvar, em vez de recarregar a página inteira,
  troca só o `main.conteudo` no lugar (sem flash, mantém o scroll) e traz o aviso com Desfazer — a pessoa continua
  na mesma tela. Vale para todos os painéis (conserto no `ligarForm`). Sem JS, segue recarregando como antes. No ar.
- 🟢 Grão via SVG inline (não PNG estático): o `_tema.html` já usa `feTurbulence` em data URI desde a etapa 1;
  nenhum `grao.png` existe. `design/tokens.css` alinhado à implementação (não aponta mais para arquivo). No ar.
- 🟢 Ícones do dock/estrela trocados pelos **exatos do canvas** (lidos de `IconSet.dc.html` e `Simbolo.dc.html`):
  os 5 ícones do dock e a estrela facetada de duas cores (miolo branco). Login/entrada passaram do dourado para a
  estrela índigo do canvas (brilho azul) — reversível se o dourado for preferido. No ar.
- 🟢 Telas com layout próprio da prancheta do canvas: lidas as 5 pranchetas (`Assinatura`, `Configuracoes`,
  `Horarios`, `Prontuarios`, `Documento`). **Assinatura** era genérica → remontada (estados ativa/teste/encerrado).
  **Horários** ganhou a legenda do Mapa. **Prontuários, Documento, Perfil e Configurações** já seguiam de perto a
  prancheta (foram construídas a partir dela) — só restam melhorias opcionais: barra "alterações não salvas" no
  perfil e confirmação em linha da troca de regime. No ar.

---

## ⚡ Onde o código está hoje

**Passos 0 a 3 concluídos: fundação, cadastro, agenda, financeiro básico, painel e prontuário escrito à mão.** Rodando, com 407 testes verdes contra PostgreSQL real.

| App | Situação | O que existe |
|---|---|---|
| `core` | 🟢 no ar | Isolamento em três camadas, três papéis de banco, middleware, trilha de auditoria, calendário de vencimentos |
| `contas` | 🟠 parcial | Model do psicólogo, login, logout, tela de perfil com padrões de atendimento (C-03), herdados no cadastro (C-04) |
| `pacientes` | 🟠 parcial | Cadastro; `Caso` individual (em silêncio) e de casal; pagador; responsável legal; cobrança com vigência. Falta P-08, que depende de prontuário |
| `agenda` `atendimentos` | 🟢 no ar | Frequência semanal, quinzenal ou avulso; sessões previstas calculadas; cadastro do que aconteceu (realizada, falta cobrada, falta remarcada); pendência; colisão; desfecho e retomada; grade de horários com mapa da semana. Google Agenda depois (ADR-051) |
| `financeiro` | 🟠 parcial | Devido calculado por mês e por sessão; registro de pagamento com forma; lembrete de pendência. Faltam despesas e faturamento líquido |
| `prontuarios` | 🟠 parcial | Texto livre com rascunho, confirmação e correção em versão nova; versão confirmada imutável até no banco; pendentes no painel. IA na etapa final (ADR-058) |
| `indicadores` | 🟠 parcial | Painel com a agenda de hoje, o que ficou para trás e o resumo do mês. Falta a tela de análise |
| `documentos` | 🟠 parcial | Modelos de documento psicológico em branco, rascunho → emitido, cópia congelada |
| `assinaturas` | 🟠 parcial | Escolha entre assinar e testar 7 dias, prazo do teste calculado, sistema trancado no fim do teste, pagamento **simulado** fora de produção (ADR-094). Faltam o Asaas de verdade (S-01) e a máquina de estados da ADR-038 |

**O passo 2 está fechado. Do passo 3, a trilha de auditoria (F-05) está no ar** — cadastro e
responsável legal já entram nela. **A construção segue do mais simples ao mais complexo, com a IA
por último** (ADR-058): nada que dependa de IA, transcrição ou provedor entra antes de todo o resto
estar feito e testado. **Ordem definida pelo teste do usuário (ADR-061):** financeiro básico ✅ →
painel novo ✅ → prontuário escrito à mão ✅ → situações da sessão e modalidade ✅ → máscaras, CEP, perfil com
regime e clínica, remarcação com destino e painel como agenda do dia ✅ → **lixeira de pacientes** (o próximo, ADR-048).

### Antes de escrever a primeira linha, entenda a fundação

Não é opcional, e não dá para contornar: **toda model nova precisa herdar `TenantOwnedModel` e
ganhar sua própria migração de RLS.** Se você criar um model sem isso, ele não vai ter dono e o
Postgres vai recusar o acesso — barulhento, do lado certo do erro, mas você vai perder uma tarde
se não souber o porquê. Leia, nesta ordem:

1. [README.md](README.md) — os três papéis de banco e como subir local.
2. `core/models.py`, `core/managers.py`, `core/middleware.py` — as três camadas, ~120 linhas.
3. `core/tests/test_seguranca.py` — o que já tentaram atravessar e não conseguiram.
4. ADR-001, ADR-045, ADR-046 e ADR-047 em [complicacoes.md](complicacoes.md) — o porquê de tudo isso.

### Receita para um model novo

```python
# 1. Herde de TenantOwnedModel — nunca de models.Model
class Consulta(TenantOwnedModel):
    ...

# 2. Gere a migração normal
python manage.py makemigrations atendimentos

# 3. Crie a migração de RLS SEPARADA (o diff precisa mostrar quando ela faltar)
#    Copie pacientes/migrations/0002_rls.py e troque o nome da tabela.
```

Esqueceu o passo 3? O model funciona nos testes e **não** fica protegido por RLS. Só a camada
Python o cobre. É exatamente o buraco que a auditoria da ADR-046 achou em `contas_psicologo`.

---

## 0. Fundação — app `core`

> Como **plataforma**, preciso garantir que nenhum psicólogo alcance dado de outro,
> **em nenhuma hipótese** — porque o dado é prontuário, sob sigilo profissional e LGPD art. 11.

| # | História | Camada | Estado | Código | ADR |
|---|---|---|---|---|---|
| F-01 | Toda model de domínio herda `TenantOwnedModel`, com o dono explícito | 🗄️ | ✅ **feito** | 🟢 | ADR-001 |
| F-02 | `TenantManager` é o manager padrão e **levanta exceção** se a query rodar sem escopo de dono | ⚙️🔒 | ✅ **feito** | 🟢 | ADR-001 |
| F-03 | Middleware abre transação, desce para `hamilton_app` e define o escopo. `SET LOCAL` morre com a transação | ⚙️🔒 | ✅ **feito** | 🟢 | ADR-001, ADR-045 |
| F-04 | RLS com `FORCE ROW LEVEL SECURITY` e papel de aplicação **sem `BYPASSRLS`** | 🗄️🔒 | ✅ **feito** | 🟢 | ADR-001, ADR-045 |
| F-05 | Trilha de auditoria: quem viu, criou, alterou, excluiu ou exportou, e quando — **campos, nunca valores**; só acrescenta, garantido no banco | ⚙️🔒 | ✅ **feito** | 🟢 | ADR-005, ADR-057 |
| F-06 | Teste que **prova** o isolamento nas três camadas — **13 testes, todos passando** | ⚙️🔒 | ✅ **feito** | 🟢 | ADR-001, ADR-045 |

✅ **Passo 0 concluído**, e depois **auditado** (ADR-046, ADR-047). A prova de conceito rodou
contra Postgres real e encontrou o que o planejamento não pegaria: o papel dono do Neon tem
`BYPASSRLS` e ignorava a policy em silêncio (ADR-045).

Uma segunda bateria, escrita de propósito para *atravessar* a fronteira, achou mais quatro furos
— e todos tinham a mesma raiz, a aplicação continuar conectada como dono:

- A requisição **anônima** nunca descia de papel: login e healthcheck liam o banco inteiro.
- `RESET ROLE` desfazia o rebaixamento numa palavra.
- `contas_psicologo` não tinha policy: CPF e **hash de senha** de todos os assinantes, num SELECT.
- `django_session` idem — ler a tabela é se passar por qualquer psicólogo logado.

Resolvido pela ADR-046 (três papéis, `hamilton_web` como papel de conexão, `NOINHERIT`).
**54 testes verdes**, dos quais 21 existem só para tentar vazar e falhar.

✅ **F-05 (trilha de auditoria) construída** (ADR-057). Model clínico novo herda
`core.auditoria.Auditado`; a view registra visualização e exportação. A trilha guarda campos, nunca
valores, e o papel da requisição não consegue alterá-la nem apagá-la.

---

## 1. Conta e perfil — app `contas`
**Código: 🟠 parcial.** No ar: model do psicólogo (é o `AUTH_USER_MODEL`), login por e-mail,
logout e tela de perfil editável, com os **padrões de atendimento** (C-03: duração da sessão,
vencimento da mensalidade, cobro falta). O cadastro de paciente já herda o vencimento e diz de onde
ele veio (C-04); duração e cobro falta passam a ser herdados quando a agenda e as consultas
existirem. Falta: **cadastro de novo psicólogo** (C-01 só tem a metade do login — criar conta
depende do ciclo de assinatura, passo 7), recuperação de senha, e os dados fiscais opcionais (C-05),
que só fazem sentido quando houver saída fiscal.


> Como **psicólogo**, quero configurar meus padrões uma vez e não responder a mesma pergunta a cada cadastro.

| # | História | Camada | Estado | Código | ADR |
|---|---|---|---|---|---|
| C-01 | Cadastro e login; a conta é a raiz do isolamento | 🎨⚙️ | ✅ | 🟢 | ADR-001 |
| C-02 | Perfil: nome completo, CPF, **CRP (região + número)**, telefone, e-mail, regime PF/PJ e **CNPJ se PJ** | 🎨🗄️ | ✅ | 🟢 | ADR-044 |
| C-06 | **Sem CRP não há cadastro.** O registro é condição de entrada | 🎨⚙️ | ✅ | 🟢 | ADR-044 |
| C-07 | Validação de **formato** do CRP. **Sem** consulta ao cadastro do CFP | ⚙️ | ✅ | 🟢 | ADR-044 |
| C-08 | Campos vazios para `situacao_registro` e `verificado_em`, prontos caso a verificação volte | 🗄️ | ✅ | 🟢 | ADR-044 |
| C-09 | CRP da empresa (PJ): campo **opcional** | 🎨🗄️ | ✅ | 🟢 | ADR-044 |
| C-10 | **Cadastro em três tempos**: conta só com login e CRP → assinar ou testar → **quiz de quatro perguntas** (quem é você; PF ou PJ; abordagens e outras áreas **escolhidas de catálogo fechado**, mais as formas de atendimento; endereço do presencial). Tranca o sistema até terminar | 🎨⚙️🗄️ | ✅ | 🟢 | ADR-107, ADR-094, ADR-071 |
| C-11 | **Dados da clínica no perfil**: nome, telefone e endereço, com regime PF/PJ, CNPJ e razão social | 🎨🗄️ | ✅ | 🟢 | ADR-067 |
| C-03 | Padrões do psicólogo: duração da sessão (50 min), vencimento da mensalidade, cobro falta (sim/não) | 🎨🗄️ | ✅ | 🟢 | ADR-025 |
| C-04 | Toda tela de cadastro mostra **de onde veio** o valor herdado do perfil | 🎨 | ✅ | 🟢 | ADR-025 |
| C-05 | Dados fiscais **opcionais** (outras rendas, INSS, dependentes, pensão), fora do onboarding | 🎨 | ✅ | ⚪ | ADR-012 |

---

## 2. Pacientes e casos — app `pacientes`
**Código: 🟠 parcial.** No ar: o **cadastro da pessoa** (P-01, P-09) e o **vínculo** (P-02 a
P-07). Todo paciente cadastrado ganha um `Caso` individual em silêncio; atendimento de casal ou
família é um `Caso` com vários participantes, sem tocar nos individuais. Pagador separado
(participante ou pessoa de fora), responsável legal com guarda, e condição de cobrança com **data de
vigência** — a troca vale no dia 1º do mês seguinte (ADR-050). As quatro tabelas novas estão sob RLS,
e a validação do model recusa ligar registros de psicólogos diferentes, porque a checagem de chave
estrangeira do Postgres ignora as policies. Falta P-08, que depende de prontuário existir.

⚠️ A exclusão de paciente é **definitiva** e leva o caso individual junto — correto pela ADR-048,
porque ainda não existe atendimento, e sem atendimento todo cadastro é "feito por engano". A
**lixeira** para paciente com atendimento entra com o app `atendimentos`. Recusa excluir quem está
em atendimento de casal. Ver **P-70**, resolvida em parte.


> Como **psicólogo**, quero cadastrar quem eu atendo sem preencher campo que não uso.

| # | História | Camada | Estado | Código | ADR |
|---|---|---|---|---|---|
| P-01 | Cadastro de paciente: nome, CPF, telefone, e-mail, endereço com CEP, nascimento, medicamento em uso | 🎨🗄️ | ✅ | 🟢 | escopo |
| P-02 | `Caso` criado **em silêncio** ao cadastrar paciente individual; a palavra não aparece na tela | ⚙️🗄️ | ✅ | 🟢 | ADR-026 |
| P-03 | Atendimento de casal ou família: um `Caso` com N pacientes | 🎨⚙️🗄️ | ✅ | 🟢 | ADR-026 |
| P-04 | A **pessoa é única** entre atendimentos: mesmo cadastro em terapia individual e de casal | 🗄️ | ✅ | 🟢 | ADR-026 |
| P-05 | **Pagador** separado do paciente, com o CPF do paciente como padrão; segundo campo só ao marcar "quem paga é outra pessoa" | 🎨🗄️ | ✅ | 🟢 | ADR-009 |
| P-06 | **Responsável legal** (1..N) com tipo de guarda registrado | 🎨🗄️ | ✅ | 🟢 | ADR-014 |
| P-07 | Valor acordado e modalidade de cobrança pertencem ao **caso**, não ao paciente | 🗄️ | ✅ | 🟢 | ADR-002, ADR-026 |
| P-08 | Acesso direto, do cadastro, aos prontuários já realizados e à contagem de sessões | 🎨 | ✅ | 🟠 | escopo, ADR-064 |
| P-09 | Paciente nascido antes de 2018 pode não ter CPF: avisar, não bloquear | 🎨 | ✅ | 🟢 | ADR-040 |
| P-10 | **Link de cadastro**: o psicólogo gera um link de uso único (7 dias), o paciente preenche os próprios dados numa tela pública, e a resposta espera a revisão — só vira paciente quando o psicólogo salva | 🎨⚙️🗄️🔒 | ✅ | 🟢 | ADR-081 |
| P-11 | Revisão do cadastro enviado pelo paciente dentro do "Novo paciente", já preenchido; ao salvar entram contatos de emergência, responsável legal e responsável financeiro, e a resposta é apagada do convite | 🎨⚙️ | ✅ | 🟢 | ADR-081 |
| P-12 | Cadastro ampliado: nome social, documento estrangeiro, estado civil, gênero, raça/cor, profissão, país e até dois **contatos de emergência** — iguais nas duas portas | 🎨🗄️ | ✅ | 🟢 | ADR-081 |
| P-13 | Tela pública com aviso de privacidade e aceite (LGPD); criança ou adolescente pede o responsável; campo sensível é opcional | 🎨🔒 | ✅ | 🟢 | ADR-081 |
| P-14 | CPF repetido vira erro no campo, e não erro de servidor | ⚙️ | ✅ | 🟢 | ADR-081 |
| P-15 | Endereço **obrigatório** no link de cadastro; para quem mora **fora do Brasil**, tudo escrito à mão — código postal livre, telefone com código do país, estado ou província em texto, sem máscara nem busca de CEP | 🎨⚙️🗄️ | ✅ | 🟢 | ADR-082 |
| P-16 | Ficha com **frequência do paciente** (presentes, ausentes, canceladas, remarcadas, percentual) e **situação financeira** (em dia, pendências, sem cobrança combinada) | 🎨⚙️ | ✅ | 🟢 | ADR-084 |

---

## 3. Agenda — app `agenda`
**Código: 🟢 agenda própria no ar.** A regra de frequência com início e fim (A-01), as sessões previstas **calculadas, nunca gravadas** (A-02, ADR-060), a troca "desta data em diante" (A-05), hora e duração (A-06), a colisão que bloqueia (A-07, A-08) e a grade de horários com o mapa da semana, que avisa e não bloqueia (A-09, A-10, ADR-056). A remarcação (A-03, A-04) saiu com a ADR-060. Google Agenda depois (ADR-051).


> Como **psicólogo**, meu atendimento é fixo quase sempre, mas vez ou outra remarca.

| # | História | Camada | Estado | Código | ADR |
|---|---|---|---|---|---|
| A-01 | Frequência por caso: **semanal**, **quinzenal** (par fixo de semanas do mês — 1ª e 3ª, ou 2ª e 4ª; sempre duas por mês, nunca três; par editável) ou **avulso** (sem sessão prevista) | 🎨🗄️ | ✅ | 🟢 | ADR-022, ADR-053, ADR-146 |
| A-02 | Sessões **previstas** pela frequência aparecem na agenda, **calculadas e nunca gravadas**; a que passou sem cadastro é **pendente** | ⚙️🎨 | ✅ | 🟢 | ADR-052, ADR-060 |
| A-03 | ~~Remarcação avulsa~~ — a sessão que não aconteceu vira falta remarcada, e a nova é cadastrada quando acontecer | — | ❌ | — | ADR-060 |
| A-04 | ~~Ocorrência remarcada lembra que foi alterada à mão~~ — não há mais consulta gravada antes de acontecer | — | ❌ | — | ADR-060 |
| A-05 | Alterar a frequência vale **"desta data em diante"**; o que foi cadastrado não é tocado | 🎨 | ✅ | 🟢 | ADR-022 |
| A-25 | Ao trocar o horário/semanas, a tela mostra as sessões que o horário antigo só previa e não foram cadastradas e oferece **descartá-las** (somem sem virar registro; só o rabo não cadastrado) | 🎨⚙️ | ✅ | 🟢 | ADR-147 |
| A-06 | Consulta tem data, **hora e duração** (o original só tem data) | 🗄️ | ✅ | 🟢 | ADR-023 |
| A-07 | Colisão de horário **bloqueia** a marcação | ⚙️ | ✅ | 🟢 | ADR-024 |
| A-08 | Casal não dispara colisão: é uma consulta com dois participantes | ⚙️ | ✅ | 🟢 | ADR-026 |
| A-09 | Grade de horários declarada pelo psicólogo, com ocupação **derivada** — sem manutenção dupla. Fora da grade **avisa**, não bloqueia | 🎨⚙️ | ✅ | 🟢 | ADR-029, ADR-056 |
| A-10 | Tela de horários como mapa da semana: o que está ocupado, por quem, e o que sobrou | 🎨 | ✅ | 🟢 | ADR-029 |
| A-11 | **Férias e folgas**: período sem atendimento em que nada é previsto, lembrado nem fica pendente, e que volta sozinho; avulsas marcadas saem só com o sim da psicóloga, sem virar cancelamento | 🎨⚙️🗄️ | ✅ | 🟢 | ADR-157 |
| A-26 | **Ajuste temporário da mensalidade**: por período, a psicóloga diz se recebe; não recebendo, cada mês vem com a conta proporcional às sessões do período, editável, e volta ao combinado depois | 🎨⚙️🗄️ | ✅ | 🟢 | ADR-157 |
| A-17 | **Filtro de período** na agenda, com filtro por situação junto | 🎨⚙️ | ✅ | 🟢 | ADR-065 |
| A-18 | **Percentual de online × presencial** entre as sessões da agenda | 🎨⚙️ | ✅ | 🟢 | ADR-065 |
| A-19 | **Remarcada diz para quando**: a data nova entra na agenda esperando cadastro | 🎨⚙️🗄️ | ✅ | 🟢 | ADR-068 |
| A-20 | **Valor desta sessão**: cobrar à parte a extra do mensalista e a sessão de quem não tem valor combinado | 🎨⚙️🗄️ | ✅ | 🟢 | ADR-070 |
| A-21 | **Agenda em formato de calendário**: colunas por dia, cartões por horário, horários livres da grade, visões de dia, semana e mês | 🎨⚙️ | ✅ | 🟢 | ADR-073 |
| A-22 | **Valor só na avulsa**: a sessão já combinada (da frequência ou data nova de remarcação) não pergunta valor; a tela diz se ela vira pendência no financeiro (por sessão) ou se já está na mensalidade | 🎨⚙️ | ✅ | 🟢 | ADR-093 |
| A-23 | **Horário de atendimento dentro do cadastro do paciente**: escolher um dos horários livres da aba Horários (que passa a ficar preenchido), informar outro horário, ou dizer que o paciente não tem horário fixo. Horário ocupado não cadastra | 🎨⚙️ | ✅ | 🟢 | ADR-095 |
| A-24 | **Anamnese por blocos editáveis**: os temas sugeridos vêm prontos, e o psicólogo acrescenta, arquiva e reordena os seus | 🎨⚙️🗄️ | ✅ | 🟢 | ADR-101 |

### Integração com Google Agenda — depois da agenda própria (ADR-051)

Exige verificação do Google, de 4 a 6 semanas, e sem ela o produto trava em 100 usuários. Nada aqui foi revogado; só vem depois.

| # | História | Camada | Estado | Código | ADR |
|---|---|---|---|---|---|
| A-12 | OAuth com **leitura** na conexão; **escrita** pedida só ao ativar o recurso, com explicação na tela | 🎨⚙️ | ✅ | ⚪ | ADR-020 |
| A-13 | Consulta vira evento em calendário **dedicado** ("Hamilton — Atendimentos"), nunca no pessoal dele | ⚙️ | ✅ | ⚪ | ADR-020 |
| A-14 | Leitura da agenda para evitar marcação sobreposta | ⚙️ | ✅ | ⚪ | ADR-020 |
| A-15 | Evento movido no Google é **detectado** e o sistema oferece atualizar aqui | 🎨⚙️ | ✅ | ⚪ | ADR-020 |
| A-16 | Ensinar o psicólogo a ligar o "Resumo diário" do Google — é ele que faz o alerta matinal | 🎨 | ✅ | ⚪ | ADR-018 |

---

## 4. Atendimentos — app `atendimentos`
**Código: 🟢 no ar.** O psicólogo cadastra a consulta — realizada, falta cobrada ou falta remarcada —, e a cobrança deriva da situação (T-01, T-02, ADR-060). O sistema nunca cadastra sozinho: sessão prevista que passou sem cadastro é pendência no painel e na agenda (ADR-052). Desfecho com retomada, e paciente encerrado numa aba própria (T-05, ADR-055). T-04 está pronto do lado da consulta — os disparos passam a existir quando houver prontuário e financeiro. Presença por participante saiu do escopo (ADR-054).


| # | História | Camada | Estado | Código | ADR |
|---|---|---|---|---|---|
| T-01 | Consulta **cadastrada pelo psicólogo**, só depois de acontecer, da frequência ou avulsa | 🎨🗄️ | ✅ | 🟢 | ADR-060 |
| T-02 | Cobrança **deriva da situação**, e só o cancelamento do cliente aceita desmarcar | 🗄️ | ✅ | 🟢 | ADR-060, ADR-065 |
| T-03 | ~~Presença registrada por participante~~ — consulta de casal registrada uma vez; ausência vai no prontuário | 🗄️ | ❌ | — | ADR-054 |
| T-04 | `REALIZADA` dispara **prontuário pendente**; consulta cobrada dispara **conta a receber** | ⚙️ | ✅ | 🟠 | ADR-016, ADR-060 |
| T-05 | Desfecho (alta, desistência, encaminhamento, interrupção), com o número de sessões derivado, não perguntado; encerra a agenda do caso e pode ser retomado | ⚙️🗄️ | ✅ | 🟢 | ADR-027, ADR-049, ADR-055 |
| T-06 | **Cinco situações**: presente, faltou sem avisar, cliente cancelou, profissional cancelou, remarcada — a sessão é presumida confirmada | 🎨🗄️ | ✅ | 🟢 | ADR-065 |
| T-07 | **Modalidade da sessão**: online ou presencial, com padrão vindo do paciente | 🎨🗄️ | ✅ | 🟢 | ADR-065 |

---

## 5. Prontuários — app `prontuarios`
**Código: 🟠 prontuário escrito à mão no ar.** Texto livre, um por participante de cada sessão realizada, com
rascunho, confirmação e correção em versão nova com motivo; versão confirmada imutável até no banco; trilha de
auditoria; pendentes no painel, na ficha e na tela da consulta (ADR-064). A IA vem na etapa final.

⏸️ **IA e transcrição (R-01, R-03, R-09, R-10, R-14) ficam para a etapa final** (ADR-058). O
prontuário **escrito à mão** vem antes — com rascunho, confirmação e versão congelada (R-04, R-05) —,
e a IA depois passa a preencher o mesmo rascunho. Avaliação do protótipo Exyo em P-18.


> Como **psicólogo**, quero recuperar os ~20 minutos que gasto escrevendo prontuário depois de cada sessão.

| # | História | Camada | Estado | Código | ADR |
|---|---|---|---|---|---|
| R-01 | Relato de origem em **áudio ditado** ou **texto escrito** — duas portas para o mesmo pipeline. O texto **não** passa por transcrição | 🎨⚙️ | ✅ | 🟢 | ADR-111, ADR-006, ADR-042 |
| R-02 | A sessão **nunca** é gravada; o único falante é o psicólogo | 🔒 | ✅ | ⚪ | ADR-006 |
| R-03 | IA estrutura o relato no formato do Art. 2º da Res. CFP 001/2009 | ⚙️ | ✅ | 🟢 | ADR-111, ADR-005 |
| R-04 | **Rascunho obrigatório**: revisão e confirmação explícita antes de virar registro oficial. O texto da IA nasce rascunho, e a versão guarda que nasceu de IA | 🎨 | ✅ | 🟢 | ADR-111, ADR-005, ADR-064 |
| R-05 | Versão congelada na confirmação, com trilha de auditoria — é meio de prova em processo disciplinar. Imutável no model **e no banco** (gatilho) | ⚙️🔒 | ✅ | 🟢 | ADR-005, ADR-064 |
| R-15 | Prontuário escrito à mão, **texto livre**, um por participante de cada sessão realizada; pendente calculado | 🎨⚙️ | ✅ | 🟢 | ADR-064 |
| R-16 | **Editar** prontuário confirmado cria nova versão, em silêncio — sem motivo e sem falar em versão na tela; as anteriores ficam no histórico | 🎨⚙️ | ✅ | 🟢 | ADR-064, ADR-075 |
| R-17 | **Prontuário geral do paciente, na aba Documentos**, na forma da Res. CFP 001/2009: identificação (do cadastro), avaliação da demanda e objetivos, **evolução montada com todos os registros de sessão confirmados** (só leitura), encaminhamento ou encerramento — com a orientação do CFP ao lado e o administrativo pré-preenchido | 🎨⚙️ | ✅ | 🟢 | ADR-079, ADR-080 |
| R-18 | `FichaDoProntuario` (demanda e encerramento) **só se acrescenta**: imutável no model e no banco (gatilho), RLS própria; paciente com ficha escrita não é apagado | 🗄️🔒 | ✅ | 🟢 | ADR-079 |
| R-19 | Prontuário em **PDF e DOCX** — só o que está confirmado; exportação na trilha de auditoria | ⚙️🔒 | ✅ | 🟢 | ADR-078, ADR-079 |
| R-20 | Aba **Prontuários só com os registros de sessão**, com filtro por paciente e aviso de onde fica o prontuário geral | 🎨 | ✅ | 🟢 | ADR-080 |
| R-21 | **Anamnese**: sub-aba opcional na ficha, doze temas em texto livre, editável, auditada, com RLS; não entra no prontuário geral | 🎨⚙️🗄️🔒 | ✅ | 🟢 | ADR-085 |
| R-06 | Sessão de casal: **um relato gravado por participante**; `Relato` é 1:1 com `Prontuario` | 🎨⚙️ | ✅ | ⚪ | ADR-041 |
| R-07 | Risco de migração da fala entre prontuários: **eliminado por construção** | 🔒 | ✅ | ⚪ | ADR-041 |
| R-08 | Exportação de uma sessão ou do histórico completo, em PDF ou DOC | 🎨⚙️ | ✅ | ⚪ | escopo |
| R-09 | IA atrás de **adaptador**: o domínio não conhece provedor, modelo nem chave — `prontuarios/ia.py` fala com a OpenAI, `prontuarios/redacao.py` fala com o domínio | ⚙️ | ✅ | 🟢 | ADR-111, §3.2 |
| R-10 | **No caminho do áudio:** áudio → transcrição → prontuário. O áudio é apagado assim que transcrito — aqui ele nem chega a ser gravado em disco | ⚙️🔒 | ✅ | 🟢 | ADR-111, ADR-042 |
| R-14 | ~~A **transcrição permanece** ligada ao prontuário, como insumo e prova de autoria~~ — **revogada pela ADR-111**: nada de transcrição guardada. Perde-se a prova de autoria; ganha-se não manter segunda cópia de material clínico bruto | 🗄️🔒 | ❌ | ⚫ | ADR-111 revoga ADR-042 |
| R-11 | Direito de acesso do paciente: obrigação **do psicólogo**, exercida fora do sistema | — | ❌ Fora | ⚪ | ADR-039 |
| R-12 | Acesso do responsável legal: decidido pelo psicólogo, fora do sistema | — | ❌ Fora | ⚪ | ADR-039 |
| R-13 | Sigilo do adolescente perante os pais: decisão clínica do psicólogo, não do software | — | ❌ Fora | ⚪ | ADR-039 |

---

## 6. Documentos — app `documentos`
**Código: 🟠 aba de modelos no ar.** Cinco modalidades da Res. 06/2019 e três termos de apoio, em branco, com a orientação do CFP em cada sub-aba; rascunho → emitido, com a cópia congelada no registro documental (ADR-076). Faltam a guarda de arquivos (D-01 a D-04) e a geração por IA, que fica para o fim (ADR-058).


| # | História | Camada | Estado | Código | ADR |
|---|---|---|---|---|---|
| D-01 | `ArquivoGuardado` com arquivo, tipo e visibilidade — bytes no Postgres, numa tabela à parte; sem vigência nem versões, que a ADR-112 adiou | 🗄️ | ✅ | 🟢 | ADR-112, ADR-021 |
| D-02 | Guarda do **contrato terapêutico** escrito pelo psicólogo, para conferência — na mesma aba de Documentos do paciente | 🎨⚙️ | ✅ | 🟢 | ADR-112, ADR-015 |
| D-03 | Alterar **cria versão**; apagar move para **lixeira**; exclusão definitiva só de dentro dela — **adiado pela ADR-112**: apagar é direto, e a trilha registra quem e quando | 🎨⚙️ | ✅ | ⚪ | ADR-112, ADR-015 |
| D-04 | Anexos de avaliação psicológica em **acesso exclusivo do psicólogo** (inciso V) — marca no arquivo, não pasta separada | 🗄️🔒 | ✅ | 🟢 | ADR-112, ADR-021 |
| D-05 | Cópias de documentos emitidos, com data, finalidade e destinatário (inciso VI) | 🗄️ | ✅ | 🟢 | ADR-021, ADR-076 |
| D-06 | **IA gera Declaração** — sem acesso ao prontuário, proibida de citar sintomas | ⚙️🔒 | ✅ | ⚪ | ADR-032, ADR-034 |
| D-07 | **IA gera Relatório Psicológico** — 5 itens: identificação, demanda, procedimento, análise, conclusão | ⚙️ | ✅ | ⚪ | ADR-032 |
| D-08 | Prazo de validade do conteúdo no **último parágrafo** (Art. 17) | ⚙️ | ✅ | ⚪ | ADR-032 |
| D-09 | Rascunho obrigatório também para documentos gerados | 🎨 | ✅ | ⚪ | ADR-034 |
| D-10 | Diretrizes do CFP em cada sub-aba, com palavras nossas, link para a fonte e versão da norma visível | 🎨 | ✅ | 🟢 | ADR-033, ADR-076 |
| D-11 | Atestado e Laudo — **modelo em branco**, com o pré-requisito da avaliação no topo. Geração por IA segue adiada | 🎨 | ✅ | 🟢 | ADR-076 |
| D-12 | Parecer Psicológico — modelo em branco, com titulação e referências obrigatórias | 🎨 | ✅ | 🟢 | ADR-076 |
| D-13 | Relatório Multiprofissional | — | ❌ Fora | ⚪ | ADR-034 |
| D-14 | **Modelos em branco**, preenchidos **dentro da folha do documento**, com a explicação do campo em foco; rascunho → emitido; impressão pelo navegador | 🎨⚙️🗄️ | ✅ | 🟢 | ADR-076, ADR-077 |
| D-15 | Termos de apoio: entrega de documento, autorização para criança e adolescente (Res. 13/2022), encaminhamento | 🎨 | ✅ | 🟢 | ADR-076 |
| D-16 | **Salvar em PDF e em DOCX**, da mesma composição da folha: laudas numeradas, traços do atestado, rascunho marcado; exportação na trilha de auditoria | ⚙️🔒 | ✅ | 🟢 | ADR-078 |

---

## 7. Financeiro — app `financeiro`
**Código: 🟠 financeiro básico no ar.** O mês com o devido, o pago e o que falta de cada paciente; registro de pagamento da mensalidade (dia fixo ou dia útil) e da sessão; forma de pagamento; lembrete de pagamento pendente no financeiro e no painel (ADR-062, ADR-063). O devido é calculado, nunca gravado. Faltam despesas (N-05, N-06), faturamento líquido (N-07) e o lembrete fiscal (N-09).


| # | História | Camada | Estado | Código | ADR |
|---|---|---|---|---|---|
| N-01 | Modalidade por caso: `MENSAL` ou `POR_SESSAO` | 🎨🗄️ | ✅ | 🟢 | ADR-002 |
| N-02 | `POR_SESSAO`: **cada sessão cobrada** — realizada ou falta cobrada — **gera um pagamento pendente** daquela sessão, que vence no dia dela | ⚙️ | ✅ | 🟢 | ADR-063 |
| N-13 | `MENSAL` vence numa **data personalizada** por paciente: **dia fixo** ("todo dia 10") ou **dia útil** ("5º dia útil", seg–sex sem feriado nacional), com padrão no perfil | 🎨🗄️ | ✅ | 🟢 | ADR-063 |
| N-03 | Registros permanecem **granulares**; o agrupamento por paciente existe só na apresentação | ⚙️🎨 | ✅ | ⚪ | ADR-002 |
| N-04 | Registro de pagamento pelo psicólogo: valor, data e observação, referente **ao mês** (mensalidade) **ou à sessão** (por sessão). Sem campo de terapeuta | 🎨🗄️ | ✅ | 🟢 | ADR-035, ADR-063 |
| N-04a | Pagou menos, o restante fica **pendente**; pagou a mais, é só mais um registro | ⚙️ | ✅ | 🟢 | ADR-062 |
| N-04b | **Forma de pagamento obrigatória**: Pix, cartão, dinheiro ou transferência | 🎨🗄️ | ✅ | 🟢 | ADR-063 |
| N-04c | Listagem com busca, filtro por mês e ordenação, portadas do original | 🎨 | ✅ | ⚪ | ADR-035 |
| N-05 | **Despesas da clínica em texto livre**: descrição, valor, vencimento, "repete todo mês" e último mês; marcar como paga, desfazer, encerrar | 🎨⚙️🗄️ | ✅ | 🟢 | ADR-083 (substitui ADR-011) |
| N-06 | Anexo de comprovante na despesa, **opcional** | 🎨⚙️ | ✅ | ⚪ | ADR-040 |
| N-12 | ~~Pagamento sem cobrança vira crédito do caso~~ — pagamento a mais é só mais um registro | — | ❌ | — | ADR-062 |
| N-07 | **Fluxo de caixa do mês**: receitas recebidas, a receber e total; despesas pagas, a pagar e total; resultado do mês e já realizado | 🎨⚙️ | ✅ | 🟢 | ADR-013, ADR-083 |
| N-08 | Lembrete de pagamento pendente: aparece no vencimento e continua até o pagamento cobrir; **pago antes do vencimento, não aparece** | 🎨⚙️ | ✅ | 🟢 | ADR-017, ADR-063 |
| N-09 | Lembrete fiscal ciente do regime: PF → Receita Saúde; PJ → nota fiscal | 🎨 | ✅ | ⚪ | ADR-030 |
| N-10 | Carnê-leão (CSV do Receita Saúde) e NFS-e por API | — | ⏸️ | ⚪ | ADR-013 |
| N-11 | Previsão de imposto | — | ⏸️ | ⚪ | P-30 |

---

## 8. Assinatura — app `assinaturas`
**Código: ⚪ nada. O app não existe.** Passo 7.


| # | História | Camada | Estado | Código | ADR |
|---|---|---|---|---|---|
| S-01 | Assinatura via Asaas: **cartão de crédito e PIX Automático**. Sem boleto | ⚙️ | ✅ | ⚪ | ADR-036 |
| S-01a | Acesso liberado em `PAYMENT_CONFIRMED`, nunca em `PAYMENT_RECEIVED` — no cartão há 32 dias entre os dois | ⚙️ | ✅ | ⚪ | I-06 |
| S-01b | Webhook do Asaas como mecanismo de sincronização; sem consulta em laço | ⚙️ | ✅ | ⚪ | §3.5 |
| S-02 | No cancelamento, **exportação automática** do pacote completo, avisos repetidos e descarte após carência | ⚙️🔒 | 🟡 | ⚪ | ADR-007, P-20 |
| S-03 | `assinaturas` **não toca dado clínico**: sabe se a conta está ativa, não o que há dentro | ⚙️🔒 | ✅ | ⚪ | §3.2 |
| S-04 | **Teste grátis de 7 dias**, sem dado de pagamento, um por conta; ou assinar de uma vez. Prazo à vista em toda tela; no fim, o sistema tranca e o dado fica | 🎨⚙️🗄️ | ✅ | 🟢 | ADR-094 |
| S-04a | Tela de pagamento só pergunta o **meio**; cartão é digitado na página do Asaas, nunca no Hamilton. Hoje o retorno é **simulado**, só com `DEBUG` | 🎨⚙️ | ✅ | 🟠 | ADR-094 |
| S-04b | Destino do dado de quem testou e não assinou | ⚙️🔒 | 🔴 | ⚪ | P-91 |
| S-05 | E-mail de cancelamento leva **link autenticado**, nunca prontuário anexado | ⚙️🔒 | ✅ | ⚪ | ADR-037 |
| S-06 | Máquina de estados da conta: `ATIVA` → `TOLERANCIA` (7d) → `SOMENTE_LEITURA` (30d) → `ARQUIVADA` (60d) → `DESCARTADA` | ⚙️🔒 | ✅ | ⚪ | ADR-038 |
| S-07 | Em `SOMENTE_LEITURA` ele navega e baixa o que quiser; não cria nada | 🎨⚙️ | ✅ | ⚪ | ADR-038 |
| S-08 | Notificação repetida durante os 90 dias, em três camadas: in-app, e-mail e **WhatsApp** | 🎨⚙️ | ✅ | ⚪ | ADR-043 |
| S-11 | O relógio do descarte **congela** sem prova de aviso entregue ou acesso à conta | ⚙️🔒 | ✅ | ⚪ | ADR-043 |
| S-09 | Inadimplente que regulariza volta a `ATIVA` sem perder nada | ⚙️ | ✅ | ⚪ | ADR-038 |
| S-10 | **Demonstração com dados fictícios** para conhecer o produto antes de assinar | 🎨 | ✅ | ⚪ | P-62 |

⚠️ **Módulo ainda não submetido ao Grill-Me.** Inadimplência é delicada: cortar acesso pode deixar
o psicólogo sem a documentação que a lei o obriga a guardar por 5 anos.

---

## 9. Indicadores — app `indicadores`
**Código: 🟠 painel no ar, análise não.** O painel mora no app `indicadores` desde a Rodada 39 e mostra o que a
ADR-061 pediu: sessões feitas e que faltam, receita recebida e a receber, e cada atendimento em curso com situação,
dias sem sessão, sessões no mês e o financeiro do mês. A tela de análise (I-06 a I-09) ainda não existe.


### Painel (diário, ação)

| # | História | Camada | Estado | Código | ADR |
|---|---|---|---|---|---|
| I-01 | **A agenda de hoje** no painel: horário, paciente, modalidade e situação — só o dia | 🎨⚙️ | ✅ | 🟢 | ADR-069, ADR-072 |
| I-02 | ~~Dias sem sessão~~ — retirado por completo: não é relevante | 🎨⚙️ | ❌ | — | ADR-072 |
| I-03 | **Um bloco só de pendências**: sessões esperando cadastro, pagamentos pendentes, prontuários por escrever — cada item com o link que o resolve | 🎨 | ✅ | 🟢 | ADR-017, ADR-072 |
| I-04 | Resumo do mês: **sessões feitas × que faltam**; **receita recebida × a receber** (previsto) | 🎨 | ✅ | 🟢 | ADR-061 |
| I-05 | Curto o bastante para caber numa tela, **sem gráfico decorativo** | 🎨 | ✅ | ⚪ | ADR-027 |

### Análise (eventual, profundidade)

| # | História | Camada | Estado | Código | ADR |
|---|---|---|---|---|---|
| I-06 | Quanto do faturamento depende de um paciente só (risco de concentração) | ⚙️ | ✅ | ⚪ | ADR-027 |
| I-07 | Em que momento as pessoas desistem — **calculado**, não perguntado | ⚙️ | ✅ | ⚪ | ADR-027 |
| I-08 | Horas trabalhadas × horas disponíveis (trabalhar = só horário de atendimento) | ⚙️ | ✅ | ⚪ | ADR-027, ADR-029 |
| I-09 | Sessões realizadas por mês | ⚙️ | ✅ | ⚪ | ADR-027 |
| I-10 | A análise usa **apenas dado administrativo**. Nunca conteúdo de prontuário | 🔒 | ✅ | ⚪ | ADR-027 |
| I-11 | **Presença**: percentual, os cinco números e a conta explicada — na aba Estatísticas e na ficha de cada paciente | 🎨⚙️ | ✅ | 🟢 | ADR-027, ADR-084 |
| I-12 | **Gráfico de resultado previsto no ano**: receitas × despesas, realizado e previsto, com a linha do resultado | 🎨⚙️ | ✅ | 🟢 | ADR-083, ADR-084 |
| I-13 | **Aba Estatísticas**: horário mais usado, dia com mais sessões, atendimentos semanais × quinzenais × avulsos, presença por paciente | 🎨⚙️ | ✅ | 🟢 | ADR-084 |
| I-14 | **Aniversariantes do mês** no painel, só de quem está em atendimento | 🎨 | ✅ | 🟢 | ADR-084 |
| I-15 | **Navegação**: barra com nomes ao passar o mouse e faixa no celular; caminho clicável no topo; sub-abas do paciente presentes em todas as telas dele | 🎨 | ✅ | 🟢 | ADR-088 |
| I-18 | **Arquivo de documentos do paciente**: na ficha, a aba Documentos abre com o que já foi produzido sobre ele (rascunhos e emitidos) e só depois oferece os modelos | 🎨 | ✅ | 🟢 | ADR-096 |
| I-19 | **Cantos arredondados em escala**: controle 6 px, cartão 10 px, painel 14 px; selo e barra de progresso em pílula | 🎨 | ✅ | 🟢 | ADR-097 |
| I-20 | **Agenda e Horários numa seção só**, com sub-abas; a rota antiga redireciona | 🎨 | ✅ | 🟢 | ADR-098 |
| I-21 | **Configurações**: ligar e desligar despesas, e trocar de PF para PJ com data | 🎨⚙️🗄️ | ✅ | 🟢 | ADR-100 |
| I-22 | **Quatro sub-abas no paciente** (Cadastro · Anamnese · Prontuário · Documentos), prontuário geral dentro de Documentos, e Documentos fora da barra lateral | 🎨 | ✅ | 🟢 | ADR-102 |
| I-23 | **Estatísticas distribuídas**: a aba sai, e cada bloco vai para a tela de que fala — painel, agenda, pacientes e financeiro —, todos com seletor de mês ou ano | 🎨⚙️ | ✅ | 🟢 | ADR-103 |
| I-24 | **Pendências em resumo**: o painel mostra quantas há de cada tipo, e a lista item a item abre a pedido | 🎨 | ✅ | 🟢 | ADR-104 |
| I-25 | **Conta no topo**: o nome leva ao perfil e diz isso ao passar o mouse; a engrenagem leva a Configurações, onde fica o sair. A barra fica com cinco seções | 🎨 | ✅ | 🟢 | ADR-105 |
| I-26 | **Prevista ≠ a cadastrar** na agenda; o painel perde o card repetido de pacientes ativos; as pendências abrem sem rolagem lateral | 🎨 | ✅ | 🟢 | ADR-106 |
| I-16 | **Tema visual num arquivo só**: variáveis, componentes do Bootstrap ajustados, próxima sessão destacada no painel. Hoje na direção **terrosa** (pêssego, terracota, Bitter); antes era a "Prancheta", fria e técnica | 🎨 | ✅ | 🟢 | ADR-108, ADR-089 |
| I-17 | Segunda etapa do tema: tirar `style` solto dos templates, unificar abas e navegador de período, milhar nos valores em reais | 🎨 | ✅ | ⚪ | ADR-089 |
| I-18 | **Pacientes em blocos**: a lista vira grade de cartões, a faixa colorida diz a frequência, e a carga das fichas é em lote (`indicadores.fichas`) | 🎨⚙️ | ✅ | 🟢 | ADR-109 |
| I-19 | **Catálogo de abordagens e áreas**: lista fechada guardada por código, com saída "Outra" e migração do que estava escrito à mão | 🎨⚙️🗄️ | ✅ | 🟢 | ADR-107 |

---

## Regras de dependência entre apps

1. `core` não depende de ninguém; todos dependem dele.
2. `indicadores` depende de todos; **ninguém depende de `indicadores`**.
3. `assinaturas` não toca dado clínico.
4. Sem dependência circular entre apps de domínio.
5. A IA fica atrás de adaptador — o domínio não conhece provedor.
6. `prontuarios` depende de `atendimentos`; nunca o contrário.

## 🎯 O próximo passo, em detalhe

O passo 2 é **`agenda` + `atendimentos`**, e eles vêm juntos porque a recorrência (agenda) só faz
sentido gerando consultas concretas (atendimentos).

**Sequência sugerida**, do mais barato ao mais caro, cada item utilizável antes do seguinte:

1. **F-05 primeiro — trilha de auditoria em `core`.** Não é agenda, mas é pré-requisito do
   prontuário e fica muito mais caro de acrescentar depois que existirem models gravando.
2. **`Caso` em `pacientes`** (P-02 a P-04). A consulta pende do caso, não do paciente. Lembre do
   ponto sutil da ADR-026: cadastrar paciente individual cria um caso de um **em silêncio**, e a
   palavra "Caso" só aparece na tela para quem atende casal.
3. **`Consulta` em `atendimentos`** (T-01, T-02): estado e `contabilizada` como **eixos
   independentes** — é o que cobre falta cobrada e sessão de cortesia.
4. **`HorarioDisponivel` e a grade** (A-09, A-10): declarada pelo psicólogo, ocupação derivada.
5. **`Recorrencia`** (A-01 a A-05): a parte mais difícil do passo. A ocorrência remarcada à mão
   precisa **lembrar disso** e sobreviver a uma mudança na regra. "Todas" não existe.
6. **Google Agenda** (A-12 a A-16) por último: é integração externa, e tudo acima funciona sem ela.

**Testes obrigatórios deste passo** (claude.md §10): remarcação avulsa que sobrevive a mudança na
regra; quinzenal por par de semanas do mês (ADR-146); e as cinco combinações de estado × `contabilizada`.

**Armadilha registrada:** materializar a recorrência **não** pode criar prontuário pendente nem
cobrança de sessão futura. O gatilho é a consulta ficar `REALIZADA`, nunca o agendamento.

---

## ⏸️ Em espera — não decidido (voltar depois)

### Lembretes por WhatsApp
**Status:** ✅ **Especificada (ADR-144, 2026-11-02)** — o produto está decidido (User Story abaixo). A infraestrutura
na Meta está montada (2026-10-28, ADR-141). A parte **operacional** está pronta: ~~**cartão** na conta Meta~~
(✅ liberado em 2026-11-04 — credenciais corretas colocadas pela Flávia), ~~o **cron externo**~~ (✅ **2026-11-13** —
cron-job.org a cada 15 min, execução automática `Successful` em produção) e ~~a **rota de webhook** no ar~~ (✅ **2026-11-13** —
`/whatsapp/webhook/` registrado na Meta pela API, WABA inscrita em `messages`). Segue em **modo
simulado** (registra "enviaria", não chama a Meta) até `WHATSAPP_ATIVO=True`.

**Infraestrutura montada na Meta (2026-10-28):**

| Item | Valor |
|---|---|
| Número do Polaris | **+55 31 8779-6335** (chip Claro pré-pago, dedicado — mantenha recarregado: sem ele não há reverificação) |
| Nome de exibição | Polaris (em revisão pela Meta até aprovar) |
| Identificação do número (`WHATSAPP_PHONE_NUMBER_ID`) | **1413166918549157** (conferido na conta Polaris; o `1341567232381753` era o da conta Sofia e não vale mais) |
| Conta de mensagens / WABA (`WHATSAPP_WABA_ID`) | **Polaris — 1068509042871904** (portfólio Associação Allos) |
| App de desenvolvedor | **Polaris — `1161658156725329`**, separado do app Sofia (`2070718373490547`), que tem webhook próprio e não é tocado |
| Token permanente | do usuário do sistema `Sofia_bot` (o portfólio só permite um admin), **gerado para o app Polaris**, sem validade, `whatsapp_business_messaging` + `whatsapp_business_management`. Fica fora do repositório |
| Portfólio | Associação Allos — **empresa verificada** (teto de números sobe de 2 para 20) |
| Limite de envio inicial | 250 clientes/24h |

Passos feitos: chip ativado; vaga de número liberada no portfólio; número adicionado e verificado por SMS (status
**Conectado**); conta de mensagens **Polaris** criada (fuso São Paulo); app **Polaris** criado; MCP da Meta
(`meta_social_technologies`) ligado no Claude Code — ele só lê o app e mexe em webhook, não gera token nem registra
número.

**Conferido pela API em 2026-10-28:** token válido, sem validade; número `CONNECTED` na Cloud API, verificado, nome
"Polaris" liberado sem revisão, limite `TIER_250`; conta Polaris em **BRL**, aprovada, empresa verificada. Nunca
"Anular tokens" no `Sofia_bot` — derruba o token da Sofia.

**Guia completo (modelos criados, próximos modelos para a Flávia criar, webhook e dicas para programar com IA):
[WHATSAPP.md](WHATSAPP.md).** Cartão: ~~adiado por decisão do Paulo (2026-10-28)~~ → **liberado por decisão do Paulo (2026-11-04)**; a Flávia
já colocou as credenciais corretas. Modelo fora da janela de 24h passa a sair (antes: erro `131042`).

**PIN de duas etapas: não usar** (decisão do Paulo, 2026-10-28 — "vamos esquecer"). Risco aceito: quem tiver o chip,
ou uma 2ª via dele na Claro, recebe o SMS e registra o número em outro lugar. Mitigação: chip guardado e recarregado.

✅ App Polaris **assinado na conta** e **envio testado** (texto livre na janela de 24h chegou ao celular do Paulo).

✅ **Os 6 modelos que o código usa estão na conta Polaris e TODOS APROVADOS** (confirmado pela API em 2026-11-13):
`agenda_do_dia`, `pendencias_da_semana`, `lembrete_compromisso`, `aviso_pagamento`, `paciente_confirmou`,
`paciente_nao_vem` — mais `aviso_exclusao_conta` — todos `APPROVED`, categoria Utilidade, `pt_BR`. Os 3 textos
reescritos pela regra "sem variável nas pontas" estão abaixo.

~~Cron externo~~ ✅ **no ar (2026-11-13):** cron-job.org bate em `/lembretes/disparar/` com `X-Cron-Segredo`
(`WHATSAPP_CRON_SEGREDO` no Render) a cada 15 min; execução automática `Successful (1,6 s)`, resposta `{"ok": true, …}`,
modo simulado (I-05 resolvido sem custo).
~~Webhook~~ ✅ **no ar (2026-11-13):** `/whatsapp/webhook/` registrado na Meta **pela API** (`POST /{app}/subscriptions`
com `object=whatsapp_business_account`, `fields=messages`, callback `https://hamilton-zdsf.onrender.com/whatsapp/webhook/`
e o verify token; depois `POST /{WABA}/subscribed_apps`). A Meta fez o aperto de mão (GET) contra o Render e devolveu
`{"success":true}`; `WHATSAPP_WEBHOOK_VERIFY_TOKEN` posto no Render pela Flávia.
**Para ir ao ar:** `WHATSAPP_APP_SECRET` no Environment do Render (valida a assinatura dos POSTs reais) e `WHATSAPP_ATIVO=True`.
Há **duas** contas de mensagens chamadas "Sofia" no portfólio — arrumar depois.

`.env` (segredos **nunca** no repositório; entregar à Flávia por gerenciador de senhas):
`WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_WABA_ID`, `WHATSAPP_APP_SECRET`,
`WHATSAPP_WEBHOOK_VERIFY_TOKEN`, `WHATSAPP_API_VERSION=v26.0`. O PIN de duas etapas fica com o Paulo, fora do sistema.

### User Story (ADR-144)

- **Como** psicólogo(a) autônomo(a) do Polaris, dono(a) dos meus dados e responsável pelos meus pacientes,
- **Quero** ligar/desligar (e personalizar) lembretes por WhatsApp — pelo número do Polaris **+55 31 8779-6335** —
  para mim e para meus pacientes,
- **Para que** eu reduza faltas e esquecimentos sem mandar mensagem à mão, mantendo o sigilo e sob consentimento do
  paciente. O lembrete é **só aviso**: quem registra presença/falta/cancelamento/remarcação no Polaris sou eu (ADR-060).

**Mensagens (modelos Meta, `pt_BR`, categoria Utilidade — nomes em minúsculas):**
- `lembrete_compromisso` — ao **paciente**, com botões **[Sim] [Não]**:
  *"Olá {{1}}! Gostaria de confirmar seu atendimento com {{2}} em {{3}} às {{4}}, {{5}}. Você confirma esse
  compromisso?"* — {{1}} paciente · {{2}} psicólogo (nome e sobrenome) · {{3}} data · {{4}} hora ·
  {{5}} "presencialmente"/"online". _(Texto encurtado em 2026-11-13 a pedido da Flávia: saiu "O sistema de gestão para
  psicólogos Polaris".)_
- Resposta do Polaris ao paciente (**texto livre**, dentro da janela de 24h aberta pelo clique no botão — não é modelo):
  **Sim →** *"Agradecemos sua confirmação!"* · **Não →** *"Obrigado por nos informar, seu/sua psicólogo(a) irá entrar
  em contato com você para uma possível remarcação."*
- `aviso_pagamento` — ao **paciente**, **só no dia do vencimento e só se a cobrança estiver em aberto** (dar baixa no
  pagamento cancela o aviso — ver RF13): *"Olá {{1}}! Passando para te lembrar que seu pagamento das sessões deste mês
  com {{2}} vence hoje, {{3}}. Qualquer dúvida, consulte seu/sua psicólogo(a)."* — {{1}} paciente · {{2}} psicólogo ·
  {{3}} data do vencimento. _(Reescrito em 2026-11-13 a pedido da Flávia.)_
- `paciente_confirmou` — ao **psicólogo** (primeiro nome): *"Confirmação recebida: {{1}} confirmou o compromisso das
  {{2}} pelo WhatsApp."*
- `paciente_nao_vem` — ao **psicólogo**: *"Aviso: {{1}} informou que não poderá comparecer às {{2}}. Recomendamos
  falar sobre a remarcação."*

> ⚠️ **Textos reescritos ao criar na Meta (2026-11-11):** a Meta recusa modelo com **variável no início ou no fim**
> (erro 100). Os três acima ganharam uma abertura/fecho fixos; as **variáveis e sua ordem não mudaram**, então o
> código (`lembretes/meta.enviar_modelo`, que só passa os valores) **não muda**. `lembrete_compromisso` passou como
> estava.
- `agenda_do_dia` e `pendencias_da_semana` — ao **psicólogo**, **sem nome de paciente** (já no [WHATSAPP.md](WHATSAPP.md)).

**Requisitos Funcionais (RF):**
- **RF01.** Interruptor-**mestre** de WhatsApp por conta; desligado, nada sai.
- **RF02.** No cadastro do psicólogo pergunta-se se quer os lembretes para si; se recusar, avisa que pode ligar depois
  em Configurações.
- **RF03.** Em **Configurações › WhatsApp**, o psicólogo liga/desliga separadamente: receber **confirmações** dos
  pacientes; **agenda da manhã** (horário, padrão 07:00); **pendências da semana** (dia + horário, padrão segunda 08:00).
- **RF04.** No cadastro de paciente pergunta-se se quer lembretes por WhatsApp para ele.
- **RF05.** No **perfil do paciente**, seção WhatsApp: interruptor **lembrete de sessão**; interruptor **aviso de
  pagamento**; **antecedência** do lembrete (24h/12h/6h/3h + valor livre em horas); **registro de consentimento**
  (marcação + data), **obrigatório** para qualquer envio ao paciente.
- **RF06.** Sem consentimento registrado, os interruptores de envio ao paciente ficam **bloqueados**.
- **RF07.** Para cada sessão futura com lembrete ativo, envia **uma** `lembrete_compromisso` na antecedência
  configurada, com [Sim]/[Não].
- **RF08.** **Idempotência:** registra que enviou o lembrete daquela sessão e **não reenvia**.
- **RF09.** Sessão criada/editada **depois** da hora do lembrete → **não** envia retroativo.
  **Exceção, a sessão remarcada** (Flávia, 2026-12-04): o lembrete passa da sessão original para o horário novo, e
  sai no primeiro disparo depois de registrada a remarcação se a hora do lembrete já tiver passado, desde que a sessão
  nova ainda não tenha começado. A original não recebe mais nada; na remarcada de remarcada, só o último horário.
  **Exceção, o lembrete ligado tarde** (Flávia, 2026-12-08): ligado, ou com a antecedência mudada, depois da hora do
  aviso de uma sessão, o lembrete sai no disparo seguinte, se a sessão ainda não começou
  (`Paciente.whatsapp_lembrete_ajustado_em`).
- **RF10.** **Casal/família:** envia a cada participante com opt-in e telefone; cada resposta gera um aviso ao psicólogo.
- **RF11.** **Sim →** envia `paciente_confirmou` ao psicólogo **e** "Agradecemos sua confirmação!" ao paciente.
  **Não →** envia `paciente_nao_vem` ao psicólogo **e** a mensagem de remarcação ao paciente.
- **RF12.** A resposta do paciente **não cria nem altera** consulta/presença/cobrança (ADR-060); no máximo um **status
  leve** na agenda do dia ("confirmou"/"avisou que não vem"), sem valor clínico.
- **RF13.** Aviso de pagamento: no **dia do vencimento**, com a opção ativa, envia `aviso_pagamento` ao paciente
  (idempotente por cobrança).
- **RF14.** **Agenda da manhã** e **pendências da semana**: enviadas nos horários configurados, **sem nome de paciente**.
  O resumo de pendências sai **também com a semana em dia** (zero e zero): calado, quem o ligou não sabia se
  funcionava (2026-12-04). A agenda da manhã continua sem sair em dia sem sessão.
  A agenda da manhã leva o dia **como vai acontecer** na hora em que sai (2026-12-08): a remarcada conta só no
  horário novo, se for hoje; remarcada sem data nova e cancelada não contam. Remarcada depois do envio não gera outro.
- **RF15.** Um **cron externo** chama a cada ~15 min uma **rota protegida** (segredo compartilhado) que apura o que
  está na hora e dispara.
- **RF16.** Envio proativo sempre por **modelo aprovado**; **webhook** (`/whatsapp/webhook/`) valida `hub.verify_token`
  (GET) e `X-Hub-Signature-256` (POST), confere `phone_number_id`, normaliza o **9º dígito** e responde 200 rápido.
- **RF17.** **Modo simulado** (sem cartão/credenciais): registra "enviaria", não chama a Meta, nenhuma tela quebra.
- **RF18.** Sem telefone de WhatsApp (paciente ou psicólogo) → a opção fica **desabilitada**, com aviso.
- **RF19.** Todo envio é **registrado** (para quem por referência — não nome —, modelo, quando, resultado), para
  diagnóstico e idempotência.

**Requisitos Não Funcionais (RNF):**
- **RNF01. LGPD:** nenhum envio ao paciente sem consentimento registrado (marcação + data); o psicólogo é o controlador.
- **RNF02. Sigilo (ADR-043, revisada):** ao **psicólogo**, no máximo **primeiro nome** + "compromisso", nunca conteúdo
  clínico. Ao **paciente**, a mensagem pode identificar o **psicólogo** e citar o "atendimento" — é a conta do próprio
  psicólogo e o paciente consentiu e já sabe do que se trata; **proibido** nome completo de paciente pela Meta.
- **RNF03. ADR-039 (revisada):** o paciente continua **sem login, sem portal**; a única interação é **receber** e
  **responder Sim/Não** por botão.
- **RNF04. Adaptador único** para a Meta (como `prontuarios/ia.py`); o resto do sistema chama intenções, não sabe que é
  WhatsApp. `requests` com timeout; erro da Meta **nunca derruba a tela**.
- **RNF05.** Segredos só no `.env`/Environment (`sync: false`); nunca em código, log, chat ou Git (conferir `EAA` no diff).
- **RNF06.** Idempotência e cron sem duplicar; respeitar o limite da Meta (250/dia no tier atual). Testes com a Meta
  **simulada**. Telas de configuração responsivas; isolamento por psicólogo (ADR-001).

**Critérios de aceitação (Cenário → esperado):**
- Ativar sem consentimento → interruptor **bloqueado**, com explicação.
- Sessão amanhã 14:00, antecedência 24h, cron roda → sai **um** `lembrete_compromisso` ~24h antes.
- Cron roda várias vezes → o lembrete sai **uma vez** (idempotente).
- Sessão cadastrada 2h antes com antecedência 24h → **nenhum** lembrete retroativo.
- Paciente clica **Sim** → psicólogo recebe "{primeiro_nome} confirmou…", paciente recebe "Agradecemos…"; **nada**
  muda no Polaris.
- Paciente clica **Não** → psicólogo recebe o aviso, paciente recebe a mensagem de remarcação; **nada** muda.
- Cobrança vence hoje, aviso ativo → paciente recebe `aviso_pagamento` uma vez.
- Agenda da manhã / pendências da semana → chegam nos horários, **sem nome de paciente**.
- Mestre desligado → nada sai, mesmo com opções individuais ligadas.
- Sem telefone → opção **desabilitada**. Sem cartão → **modo simulado**, nada é chamado na Meta.
- Webhook sem assinatura válida → **recusado**; número br sem o 9º dígito → **casa** com o paciente certo.
- Erro da Meta → **registrado**, tela **não quebra**, fluxo segue.

**Pendências operacionais (não são decisão de produto):** cartão na conta Meta (sem ele nada sai — `131042`); criar os
modelos acima e aguardar aprovação; webhook no ar (URL + `WHATSAPP_APP_SECRET` + `WHATSAPP_WEBHOOK_VERIFY_TOKEN`); cron
externo apontando para a rota protegida. Ordem de implementação sugerida (WHATSAPP.md): **enviar** um modelo →
**agendar** → **webhook**.

---

## 🚧 Decisões abertas que bloqueiam trabalho

Não decida sozinho — são do Paulo. Estão em [perguntas.md](perguntas.md).

| # | Bloqueia | Pergunta |
|---|---|---|
| P-68 | Qualquer comando de management ou tarefa que toque dado | Escopo Python e escopo Postgres podem divergir fora do middleware |
| P-69 | Validação de qualquer model novo | ✅ Resolvida: `full_clean()` roda em todo `save()` — herde de `core.models.ValidaAoSalvar` ou de `TenantOwnedModel`, que já herda dele |
| P-70 | `Caso`, e depois `Prontuario` | 🟡 Paciente resolvido por serviço (ADR-048); falta o `CASCADE` a partir do psicólogo |
| P-71 | Exportação de prontuário (passo 3) | Transação por requisição × `StreamingHttpResponse` |
| P-46 | Recorrência (item 5 acima) | Tamanho da janela de materialização e quando empurrá-la |
| P-09 | Financeiro (passo 4) | ✅ Resolvida: a troca vale no dia 1º do mês seguinte (ADR-050) |

---

## Ordem sugerida de construção

1. **`core`** — a prova de conceito do isolamento (F-03, F-04). Nada mais começa antes disso.
2. **`contas` + `pacientes`** — sem dono e sem paciente, nada existe.
3. **`agenda` + `atendimentos`** — a consulta é a âncora de tudo o mais.
4. **`prontuarios`** — a razão de o produto existir.
5. **`financeiro`** — depende de consulta contabilizada.
6. **`documentos`** — independente; pode ir em paralelo a partir do passo 3.
7. **`indicadores`** — por último, porque só lê.
8. **`assinaturas`** — necessário para vender, não para validar.

---

## 🗺️ Roadmap pós-WhatsApp (épicos) — aberto 2026-11-20

> Levantado com a Flávia em 2026-11-20. **Sem prazo** (evolução com calma). Ataque **do mais simples ao mais
> complexo**. Cada épico só vira User Stories quando chegar a sua vez de ser grelhado; as decisões abertas de cada um
> vão para [perguntas.md](perguntas.md) conforme surgirem. Pré-lançamento (trava vender): **E7 assinatura** e **E5
> landing**; o resto é melhoria de um produto que já roda.

Ordem acordada (simples → complexo); a numeração E1..E10 segue essa ordem:

| # | Épico | Natureza | Observações de arquitetura / risco |
|---|---|---|---|
| E1 | Transição e carregamento de tela | UX | Hoje MPA (recarga inteira) + painel lateral que já troca `main` no lugar. Sem SPA. Candidato: View Transitions API cross-document (CSS, sem build) + indicador de carregamento. Dói no cold start do Render (~30s) e na síntese de IA (até 120s). |
| E2 | Lembretes no quiz de cadastro | Onboarding | Opt-in dos lembretes WhatsApp já no quiz. Reaproveita toggles da ADR-144. Depende do fluxo `contas/quiz.html`. |
| E3 | Versão celular | UX | ✅ **Feito (2026-11-29).** Auditoria de 17 telas a 390px/360px: zero overflow; design já cumpria o celular. 1 fix: safe-area no `padding-bottom` da `body` (iPhone com entalhe). |
| E4 | Tutorial/quiz com telas reais | Onboarding | ✅ **Feito (2026-11-30).** 11 passos de recurso com screenshot real do Polaris (conta fictícia saudável `semear_tour` — Marina Alves). Overlay índigo (balão + seta, texto editável fora da imagem); recorte focado no computador, tela inteira no celular. Comando `gerar_prints_tour` regenera os prints. **2026-12-02:** o tour travava a tela (modal preso dentro do `<main>`), consertado; o tour caiu para **6 passos**, o 1º já com a tela real do painel, e Configurações ganhou "Rever o tutorial". **2026-12-13:** refeito como passeio por cada aba — 30 passos em 5 capítulos que se pode pular, cada função mostrada na tela com dados fictícios. |
| E5 | Landing page | Lançamento | Pública, de marketing. Conteúdo depende do posicionamento/preço (vem de E7). |
| E6 | Relatórios mensal/anual | Indicadores | ✅ **Feito (2026-11-30).** Tela `/relatorio/` (mês/ano, ao vivo) + export **PDF/Word** assinados, sobre `indicadores` (só leitura). Seções: Atendimentos & presença · Agenda & horas · Movimento de pacientes (entradas/saídas com motivo/pico) · Financeiro (mês + tabela anual) · Perfil (idade/gênero/localização, degradando com honestidade). Gênero reaberto **só no cadastro do paciente** (não no link público). |
| E7 | Assinatura da plataforma | Monetização | Modelo de cobrança (Asaas já parcial no app `assinaturas`). Muitas decisões de negócio. Pré-lançamento. |
| E8 | Google Agenda | Integração | ADR-051 adiou. OAuth de escrita, sync, casos de borda. |
| E9 | Financeiro para CNPJ/PJ | Financeiro | Mudança grande: hoje tudo PF (recibo PF, Carnê-Leão — ADR-013/030). PJ traz NF-e, impostos PJ, Simples/pró-labore. Exige pesquisa + ADRs novas. |
| E10 | IA de conhecimento (psicologia/CRP/contábil/rede CAPS-RAPS-jurídico) | IA | Maior e mais arriscado: responsabilidade legal ao orientar. Escopo a decidir: apontar fontes vs. aconselhar; de onde vêm as fontes; disclaimers; custo. |

### ✅ E1 — decidido (grill 2026-11-20)
- **Transição entre telas:** View Transitions API cross-document (CSS, sem build/SPA); respeita `prefers-reduced-motion` (vira troca imediata).
- **Indicador de carregamento:** barra fina de progresso no topo ao navegar + estado "trabalhando…" explícito nas ações longas (prioridade: **síntese de IA do prontuário, até 120s**).
- **Tela de abertura (loader da marca):** a **estrela do Polaris** aparece **ao entrar/logar**, com **brilho pulsante lento** (sem piscar, sem girar); estática + "Carregando…" sob movimento reduzido. **Não** aparece em navegação rápida.
- **Cold start:** **keep-warm** com ping a cada ~14 min em `/saude/` (cabe nas 750h/mês do workspace free); migrar pro Render **Starter (~US$7/mês) quando a assinatura (E7) der receita**. Vira ADR na implementação.

### ✅ E2 — decidido (grill 2026-11-20)
- **Opt-in no passo 2** do quiz (junto de despesas/IA, mesmo padrão ADR-127), **nasce desmarcado** ("perguntar não é inscrever", ADR-111).
- Marcar liga `whatsapp_ligado` **+ os lembretes do próprio psicólogo** com os padrões do modelo: **resumo da agenda** (7h) e **pendências da semana** (segunda, 8h). Ajustável em Configurações.
- **Lembrete ao paciente permanece desligado** — ligado depois, por paciente, com consentimento (ADR-144). No quiz ele ainda não tem pacientes.
- A microcópia do quiz **explica como o lembrete funciona** (os dois níveis: seus resumos agora; paciente com consentimento depois), no mesmo nível de detalhe da explicação da IA.

### ✅ E3 — decidido (grill 2026-11-20)
- **Polir, não redesenhar:** o design system já pede o celular (ADR-140); E3 é fechar os buracos onde as telas não cumprem.
- **Escopo: todas as telas** (prioridade de execução: painel, agenda do dia, registrar sessão, ficha; depois o resto). Auditar a **~390px** (iPhone) e **~360px** (Android estreito).
- **Método:** rodar o app + Playwright (channel chrome) com a semente, fotografar cada tela no celular, trazer **lista priorizada com prints**; corrijo os **óbvios** na hora e trago os **ambíguos** (gosto/escolha) pra decisão.
- **✅ Auditoria feita (2026-11-29):** 17 telas fotografadas a 390px e re-medidas a 360px. **Zero overflow horizontal** em qualquer tela nas duas larguras — a disciplina "um template, duas faixas" (ADR-140) está sólida: tabelas viram cartões (`.tabela-cartoes`), grade de horários vira lista por dia, formulários em coluna com campo 16px e alvos ≥44px. **Um defeito real encontrado e corrigido:** no celular a `body` reservava `padding-bottom: 96px` fixo, mas o dock cresce com `env(safe-area-inset-bottom)` (indicador de home do iPhone ≈34px → dock ~112px) — os últimos ~16px de toda página ficavam atrás do dock em iPhones com entalhe. Fix: `padding-bottom: calc(96px + env(safe-area-inset-bottom))` no bloco ≤767px do `_tema.html`, alinhado a como `.dock` e `.aviso-flutuante` já tratam o inset. Nenhum ambíguo de gosto sobrou. **E3 concluído.**

### ✅ E4 — decidido (grill 2026-11-20)
- Manter os 13 passos do tour (ADR-138); trocar os mocks desenhados por **screenshots reais** nos ~11 passos de recurso; "bem_vindo" e "comecar" seguem texto.
- **Dados fictícios curados** (personas fake realistas) + **script Playwright versionado** que regenera todos os prints num comando (screenshot é estático; regenerar quando a UI mudar).
- Captura no **tema Claro**; **legenda/seta como overlay HTML** (texto editável, não gravado na imagem); **dois conjuntos — desktop e celular** — servidos conforme a largura.
- Reaproveita a infra de screenshot do E3. Imagens em `img/tour/<chave>.png` (o modelo já reserva o caminho). Os mocks atuais ainda estão na paleta antiga (marrom) — mais um motivo pra aposentar.
- **✅ Entregue (2026-11-30):** semente enxuta e saudável `manage.py semear_tour` (Marina Alves, 6 pacientes, clínica em dia — cobranças vencidas quitadas, outros ganhos lançados, 2 aniversários); comando `manage.py gerar_prints_tour` (Playwright, só em dev) loga na conta e recorta o herói de cada passo em `static/img/tour/<chave>-<computador|celular>.png` (22 PNGs). Template `contas/_boas_vindas.html` reescrito: `{% static %}` + overlay índigo nos tokens do tema (balão com seta e `legenda`; `destaque_*` tracejado disponível mas **não usado** — o recorte + o balão já guiam o olhar, ficou mais limpo). `boas_vindas.py` ganhou `legenda`/`destaque_*`/`tem_imagem` por passo. `STATICFILES_DIRS` adicionado. Mocks de `templates/contas/tour/` aposentados. Legenda e ordem seguem editáveis sem recapturar.

### 🟡 E5 — parcial (grill 2026-11-20)
- **Decidido:** landing como **site estático separado** (ex.: Render static site, grátis, sem cold start), reaproveitando os tokens de design do Polaris; CTA → cadastro do app.
- **Decidido:** estrutura v1 — hero + CTA · o problema (tempo em admin/prontuário) · features core (prontuário IA, financeiro/fiscal, agenda, lembretes WhatsApp) · pra quem é · FAQ · rodapé; ilustrada com **screenshots reais** (infra do E4).
- **Adiado:** posicionamento/mensagem central (Q3) e a **seção de preço** — preço depende do E7; posicionamento a decidir depois.

### ✅ E6 — decidido (grill 2026-11-28) · entregue (2026-11-30)
- **Formato:** página viva (escolhe mês/ano, vê na hora, exporta PDF) + nudge mensal/anual; sem job que arquiva PDF. Cresce sobre `indicadores` (só leitura).
- **Conteúdo v1:** Atendimento & tempo (horas atendidas, nº de sessões por tipo, médias por dia/semana); Movimento de pacientes (entradas, saídas/desfechos com motivo, meses de pico); Financeiro (bruto/líquido).
- **Demográfico:** idade (data de nascimento) e localização (cidade/UF), com **"% não informado"**. **Gênero entra, mas é o PSICÓLOGO quem preenche** na ficha — **não** volta ao link de cadastro do paciente. **Raça/cor fica fora** (segue não coletado; Rodada 87 removeu).
- **Consequência de implementação:** re-expor `genero` no formulário do paciente do psicólogo (removido na Rodada 87 do cadastro e do link); definir se vira lista de opções (melhor pra agregar no relatório) ou texto livre. ADR-027 permite (dado administrativo, não prontuário).
- **✅ Entregue (2026-11-30):**
  - **Domínio:** `indicadores/relatorios.py` monta um `Relatorio` reaproveitando os blocos da ADR-103 (`retrato_da_clinica`, `retrato_da_agenda`, `resultado_previsto`) + `movimento_no_periodo` (entradas por `data_primeira_sessao`, saídas por `Desfecho` com tipo+motivo, meses de pico no anual) + `perfil_dos_pacientes` (idade/gênero/localização, com "não informado"). Tudo só-leitura e só dado administrativo.
  - **Telas/export:** view `Relatorios` + `exportar_relatorio` (PDF/DOCX via `core.exportacao`, folha assinada pelo psicólogo); template `indicadores/relatorios.html` (um template, duas larguras); ponto de entrada no bloco "Como a clínica funcionou" do painel. Filtro `reais` em `core/templatetags/formatos.py`.
  - **Gênero:** reaberto **só** no `PacienteForm` (cadastro do paciente, não a conta do psi) como **texto com sugestões** (`datalist` de `GENEROS_SUGERIDOS`) — respeita a identidade digitada e ainda ajuda a agregar; **não** foi para o `forms_convite` (link público). Sem migração (a coluna sempre existiu). Raça/cor segue fora.
  - **Adiado (não bloqueia):** "nº de sessões por tipo" e "médias por dia/semana" no bloco de atendimento — baratos, entram numa próxima rodada se fizerem falta.
  - Testes: `indicadores/tests/test_relatorios.py` (13, lógica pura). Verificado contra a semente (computador e celular) e export conferido.

### ✅ Horas de trabalho semana a semana — decidido e entregue (grill 2026-12-13) → **ADR-161**
Pedido da Flávia: ver as horas trabalhadas na semana e no mês, de verdade, porque quinzenal, reunião e supervisão
fazem cada semana ter um número diferente; e, no relatório, o mês semana a semana e o ano mês a mês.
- **HT-01 · Front/Back/BD** — Como psicóloga, ao criar um compromisso, quero dizer se ele é trabalho, para que só o
  que é trabalho conte nas minhas horas. *Aceite:* "É trabalho?" obrigatória e sem nada marcado no compromisso novo;
  na edição, vem o que ela escolheu; o que não é trabalho ocupa a agenda e não conta; os antigos viram trabalho
  (`Compromisso.trabalho`, migração `agenda/0014`). ✅
- **HT-02 · Front/Back** — Como psicóloga, ao abrir a Agenda ou Meus horários, quero ver quantas horas de trabalho
  tenho **nesta semana e neste mês**, para planejar o tempo. *Aceite:* total com as partes "feitas · por registrar ·
  pela frente" e, no computador, "em sessão e em outros trabalhos"; muda assim que uma sessão ou compromisso é
  cadastrado ou tirado; na Agenda segue a semana e o mês navegados. ✅
- **HT-03 · Front/Back** — Como psicóloga com pacientes quinzenais, quero ver **as próximas semanas lado a lado** em
  Meus horários, para enxergar a semana cheia e a vazia. *Aceite:* esta semana e as quatro seguintes, pelo calendário
  real (sem a média da semana-tipo); livres e ocupação continuam pela semana-tipo. ✅
- **HT-04 · Front/Back** — Como psicóloga, no cartão de estatísticas da Agenda, quero as horas do período **semana a
  semana** (mês) ou **mês a mês** (ano). *Aceite:* semanas de segunda a domingo cortadas na virada do mês, somando o
  mês; a semana de hoje em destaque. ✅
- **HT-05 · Back/Front** — Como psicóloga, no relatório mensal quero as horas trabalhadas do mês e semana a semana; no
  anual, mês a mês e o total do ano. *Aceite:* só o feito (sessão realizada + compromisso de trabalho que já
  aconteceu), com as duas partes ditas; uma linha avisa quanto há por registrar; vale na tela, no PDF e no Word. ✅
- **Em aberto:** marcar "não aconteceu nesta data" num compromisso (P-122).
- Testes: `indicadores/tests/test_horas.py` (novo), `agenda/tests/test_compromisso.py`, `indicadores/tests/test_graficos.py`,
  `test_relatorios.py` e `test_estatisticas.py` ajustados. Conferido na tela (computador e celular, banco local `horas_dev`).

### ✅ E8 — decidido (grill 2026-11-28; detalhes técnicos 2026-11-30)
- **Escopo v1: só ESCRITA** — as consultas do Polaris viram eventos num calendário dedicado "Polaris — Atendimentos" na conta Google do psicólogo (ganha alarme no celular + resumo diário de graça; ADR-018/020). A **leitura** da agenda pessoal (detecção de conflito) fica pra v2.
- **Verificação Google:** começar em modo "usuários de teste" (base pequena) e **iniciar a verificação do app em paralelo** (escopo de calendário é sensível; revisão leva semanas) — pré-requisito pra abrir a todos.
- **Ativação/falha:** OAuth de escrita pedido **só na ativação** (não no cadastro); falha/revogação **degrada com honestidade** (segue sem o Google, avisa que parou de sincronizar; ADR-012).
- **Decisões técnicas (grill 2026-11-30):**
  - **Conteúdo do evento (LGPD):** configurável, padrão **discreto** — "Atendimento — [primeiro nome]"; opções de **nome completo** ou **neutro** ("Atendimento"). Nome de paciente em terapia é dado sensível indo a um terceiro (Google); o padrão não escancara.
  - **Disparo do sync (sem worker, ADR-018):** **best-effort depois de salvar** — a consulta sempre salva; a chamada ao Google é `try/except` com timeout curto; falha marca "fora de sincronia" e a tela avisa. Recuperação: "sincronizar agora" + re-tentativa na próxima edição (cron de lembretes pode varrer no futuro).
  - **Escopo das consultas:** só **futuras** (AGENDADA/previstas cadastradas) viram evento; cancelar/remarcar **apaga/move**; passado (REALIZADA) não gera evento novo.
  - **Credenciais do Google Cloud (client id/secret, tela de consentimento, calendar scope):** **config que a Flávia coloca depois**, no `.env`/Render, igual ao WhatsApp — `GOOGLE_AGENDA_ATIVO` + modo simulado sem credenciais. Não trava o código.
  - **Arquitetura (ADR-3.4, adaptador):** `agenda/google_api.py` (cliente Google real + fake) atrás de interface; `agenda/sincronizacao.py` (domínio: projeta consulta→evento, sem saber de HTTP). Token OAuth por psicólogo em `agenda.IntegracaoGoogle`; mapa consulta→evento em `agenda.EventoGoogle`. ⚠️ encriptação do refresh_token: follow-up (v1 guarda no banco).
- **✅ Entregue (2026-12-01):**
  - **Motor:** `agenda.IntegracaoGoogle` (config: token, calendário, privacidade) + adaptador `agenda/google_api.py` (cliente real lazy + fake + helpers OAuth); `atendimentos.EventoGoogle` (mapa, regra 5) + `atendimentos/google_sync.py` (projetar/remover/ressincronizar best-effort via `on_commit`, só consultas futuras). Hooks em `_cadastrar`/`alterar_situacao`/`excluir_consulta`.
  - **OAuth + UI:** `atendimentos/views_google.py` + `templates/atendimentos/google.html` (`/agenda/google/`): conectar (consentimento + cria calendário dedicado + backfill), callback, desconectar, sincronizar agora, escolher privacidade do nome. Atalho na tela de Configurações. Avisa "fora de sincronia" (ADR-012) e a mão única (P-42). **Modo simulado** deixa ver o fluxo todo sem credenciais.
  - **Isolamento:** migrações RLS para `agenda_integracaogoogle` e `atendimentos_eventogoogle` (ADR-001); `core` `TabelasSemRLS` passa.
  - **Testes:** 12 em `atendimentos/tests/test_google_sync.py` (lógica pura + fluxo com fake + hooks + best-effort).
  - **Config que a Flávia faz p/ ligar de verdade:** projeto no Google Cloud + OAuth client (app web) com redirect `…/agenda/google/callback/` + escopo `calendar`; tela de consentimento em verificação (escopo sensível); `GOOGLE_AGENDA_ATIVO=True` + `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` no Render. ⚠️ Pendente: encriptar `refresh_token`; timeout curto na chamada real.

### ✅ E8 v2 — Google Agenda nos dois sentidos, decidido (grill 2026-12-12) → **ADR-160**
A agenda do Polaris passa a ser a vida inteira da psicóloga, não só a clínica. **Fatias 1 e 2 entregues em 2026-12-13**
(adendos da ADR-160); a 3, não.

**Fatia 1 — Mandar tudo** (sem permissão nova, sem verificação do Google) — ✅ entregue 2026-12-13
- **US-E8-01** Como psicóloga, quero que minhas sessões da frequência apareçam no Google como evento que se repete,
  para ter o alarme do celular também na sessão fixa, não só na avulsa.
  - **Back:** projetar cada `Recorrencia` aberta como evento recorrente (RRULE semanal, quinzenal com âncora, mensal
    por ordinal da ADR-146); `Pausa` e sessão remarcada viram exceção; mudar a frequência encerra o evento antigo
    numa data e cria outro; desfecho encerra o evento. Best-effort depois do commit, como hoje.
  - **BD:** mapa regra→evento em `atendimentos` (com RLS); nada de sessão materializada.
- **US-E8-02** Como psicóloga, quero que meus compromissos fora da clínica (supervisão, ONG, reunião) também vão
  para o Google. — **Back:** projetar `agenda.Compromisso` (único ou recorrente) pelo mesmo caminho.
- **US-E8-03** Como psicóloga, quero uma chave "Mandar minha agenda do Polaris para o Google" na aba Agenda e, ao
  desligar, que o calendário "Polaris — Atendimentos" saia da minha conta Google. — **Front:** a chave com aviso
  antes de desligar. **Back:** desligar apaga o calendário e a chave cifrada.
- **US-E8-04** Como psicóloga, se eu arrastar uma sessão no Google, quero que o Polaris me pergunte se traz a mudança
  (só essa semana = remarcação; daqui em diante = mudar a frequência), sem mudar nada sozinho.
  - **Back:** ler o próprio calendário do Polaris quando a agenda abre e comparar com o que o Polaris mandaria
    (sem `syncToken` e sem tabela: a diferença é o estado — adendo da ADR-160).
  - **Front:** aviso no topo da agenda com "Trazer para o Polaris" / "Manter como está no Polaris".

**Fatia 2 — Trazer** (escopo sensível: tela de aviso do Google até a verificação) — ✅ **construída em 2026-12-13** (adendo da ADR-160)
- **US-E8-05** Como psicóloga, quero uma chave "Trazer meus compromissos do Google para o Polaris" que me explique,
  antes, a permissão que o Google vai pedir e a tela "O Google não verificou este app" enquanto ela existir.
  - **Back:** autorização incremental com `calendar.events.readonly` + `calendar.calendarlist.readonly`; desligar
    apaga a chave e a lista de agendas escolhidas.
- **US-E8-06** Como psicóloga, quero escolher quais agendas do Google entram (a principal vem marcada), para não
  trazer aniversários e feriados de todo mundo. — **BD:** só os ids das agendas escolhidas. O calendário do Polaris
  nunca aparece na lista.
- **US-E8-07** Como psicóloga, quero ver na agenda do Polaris os compromissos do Google com o título, e os de dia
  inteiro no alto do dia. — **Back:** leitura na hora, **sem gravar título em lugar nenhum**; falha do Google mostra
  só o Polaris, com recado. **Front:** item com cara própria (de onde veio: Google), sem cor de situação de sessão.
- **US-E8-08** Como psicóloga, quero que o Polaris me avise quando eu marcar sessão ou frequência em cima de um
  compromisso do Google, com "mudar a sessão", "abrir o Google Agenda nesse dia" e "salvar mesmo assim", e que os dois
  fiquem marcados como em conflito até um sair. — **Back:** avulsa checa o horário; frequência checa as próximas
  8 semanas. Dia inteiro não conta.
- **US-E8-09** Como psicóloga, quero que meus compromissos do Google tirem o horário das vagas oferecidas ao
  cadastrar paciente novo e apareçam no mapa da semana, sem contar como hora trabalhada.
- **US-E8-10** Política de privacidade (`templates/privacidade.html`) diz o que é lido, que nada é guardado e como
  desligar — no mesmo commit da fatia 2.

**Fatia 3 — Verificação do Google** (Flávia, com o passo a passo do Claude): domínio próprio (P-121), Search Console,
vídeo de demonstração, justificativa dos escopos.

### ✅ E9 — decidido (grill 2026-11-28)
- **Fronteira com o contador:** Polaris = ferramenta de **receita + inteligência** (faturamento, pró-labore/Fator R, lembrete de nota); **não** vira sistema contábil nem substitui o contador.
- **Coração do financeiro PJ: calculadora de Fator R / pró-labore** — usa o faturamento que o Polaris já tem pra dizer, por mês, o pró-labore mínimo pra ficar no **Anexo III (6%)** e não no **V (15,5%)**.
- **NFS-e:** ⏸️ **Adiado e fora do meu escopo (Flávia, 2026-12-01) — quem faz é o Paulo.** Demandas e perguntas em [nfse.md](nfse.md): lembrar + registrar (fatia 1), emissão automática via Emissor Nacional + certificado e-CNPJ (fatia 2). Revê a ADR-013 quando for construído.
- Hoje o financeiro é 100% PF (carnê-leão); PJ é tudo novo. O regime PF/PJ já é captado no quiz (passo 2).

**✅ Calculadora de Fator R — decidido e em construção (2026-12-01):** RBT12 = receita **recebida** registrada no Polaris nos últimos 12 meses, com aviso ("considera o que você lançou aqui; confirme com o contador se fatura por fora") e marca de **parcial** p/ <12 meses. Mostra **Fator R atual, anexo (III 6% / V 15,5%) e o pró-labore mensal mínimo p/ atingir 28%**. **Sem** calcular DAS/imposto exato (tabela progressiva = contador). Disclaimer "orientação, não cálculo oficial". Só para `regime == PJ`.

### ✅ E10 — decidido (grill 2026-11-28)
- **Responsabilidade:** assistente que **informa e aponta a fonte** (CRP/contador/manual), com disclaimers "confirme na fonte"; **nunca** veredito/aconselhamento oficial.
- **Fundamentação: RAG sobre acervo curado** (resoluções CFP/CRP, manuais, listas de leitura, dados de rede) **com citação da fonte** em cada resposta — não é "só o ChatGPT".
- **Escopo v1:** CRP/ética + contrato terapêutico + indicações de leitura + teoria. ~~Fase 2: contábil/fiscal e rede de saúde (CAPS/RAPS) + jurídico~~ — **revisto em 2026-12-01:** imposto, rede CAPS/RAPS e trabalho multiprofissional sobem para a v1 (ver o plano abaixo e [consultor.md](consultor.md)).
- **A Flávia alimenta o acervo:** o RAG **não** é só docs oficiais pré-carregados — ela (e o time) **vão curando e acrescentando material ao longo do tempo**. Logo, o E10 precisa de um **meio de ingestão/curadoria** (adicionar documentos/fontes ao acervo) desde a v1.
- **Não toca paciente nem prontuário** (IA separada da do prontuário; mantém ADR-111). Fica atrás de adaptador, como `ia.py`.

### ✅ E10 — plano aceito (2026-12-01, "faça todo o recomendado") → **ADR-149**
Decidido: só responde com o acervo ("não encontrei" + a quem perguntar); caso em termos gerais com anonimização
por código; livros como fichas; imposto/rede/multiprofissional na v1; norma nova com selo automático e entrada
aprovada pelo curador; Flávia aprova ética/rede/multiprofissional e um contador parceiro revisa imposto todo
janeiro; cidade sem o serviço recebe a alternativa que a rede prevê. O texto abaixo é a proposta que virou a ADR.
- **Ensinar do zero a parte tributária e burocrática (pedido da Flávia, 2026-12-01):** o Consultor precisa explicar,
  para quem não sabe nada, o que fazer como **CPF** e como **CNPJ** — passo a passo, onde, prazo, custo e multa —,
  além de quando abrir CNPJ e o que muda. Conteúdo pesquisado em [consultor.md](consultor.md) §6 e §7. **Decidido (ADR-150):**
  trilhas guiadas com texto revisado (rascunho do Claude → linguagem da Flávia → fatos do contador) + Consultor ao
  lado para dúvidas; ~~obrigações do mês no painel~~ (**revogado em 2026-12-02**: o painel não mostra nada de contabilidade). Rascunhos em
  [trilhas/](trilhas/).

#### Plano proposto após pesquisa (2026-12-01)
**O que a pesquisa mostrou (fatos que moldam o plano):**
- **CFP, cartilha "IA na Psicologia" (dez/2025), P&R 9:** pôr dado de paciente em IA → "Evite"; se inevitável, anonimizar com rigor; **não inserir prontuário, nomes e itens identificáveis**. P&R 3 lista "ajuda em pesquisa" e "psicoeducação" como usos possíveis, **sempre com revisão humana**; P&R 8 pede "registro crítico do uso". Princípios: sigilo, supervisão humana, transparência.
- **CFP, nota de posicionamento (jul/2025):** responsabilidade ética e técnica **intransferível**, mesmo com ferramenta de terceiros; alerta para a **superconfiança** em resposta dita "com alta assertividade e aparente autoridade". Não há resolução do CFP sobre IA — só nota e cartilha (não normativas).
- **Stanford RegLab/HAI (J. Empirical Legal Studies, 2025):** ferramentas jurídicas comerciais com RAG e citação (Lexis+ AI, Westlaw) ainda erram em **1 de cada 6** a **1 de cada 3** respostas, incluindo citar fonte que não sustenta a frase. RAG reduz, não elimina. ⇒ citação precisa ser **conferida por código** e o trecho **mostrado**.
- **OpenEvidence / UpToDate Expert AI:** o padrão do setor clínico é acervo fechado + citação em linha; em avaliação independente (arXiv 2512.01191) ainda erram ⇒ o produto se apresenta como **bibliotecária que mostra onde está**, não como oráculo.
- **APA (health advisory, nov/2025):** IA como apoio, nunca substituta do profissional; cuidado especial com crise.
- **PL 2338/2023** (aprovado no Senado, na Câmara em 2026): o texto do Senado classifica IA em saúde como **alto risco**. Uma consulta técnica ao profissional, sem decisão clínica automatizada, fica longe do núcleo — mas registrar uso e fontes deixa o produto pronto se a lei passar.
- **Direito autoral (Lei 9.610/98):** não há exceção de mineração de texto para uso comercial; **atos oficiais (leis, resoluções) não têm proteção** (art. 8º, IV). Revistas da PePSIC em geral são **CC BY** (ex.: *Psicologia: Ciência e Profissão*, CC BY 4.0), licença por periódico. ⇒ **PDF de livro não entra no acervo**.
- **Neon:** pgvector + busca textual do Postgres (`portuguese`) na mesma base ⇒ busca híbrida (vetor + palavra) com fusão por posição (RRF), **sem infraestrutura nova**.

**Plano (proposta, a confirmar):**
1. **O produto:** "Consultor" — a psicóloga pergunta sobre ética, CRP, contrato, documentos e teoria; a resposta é curta, **cada afirmação com fonte numerada**, e embaixo os **cartões de fonte** com o **trecho literal**, o documento, o artigo/§, a data e o selo **vigente / revogada**. Quando o acervo não sustenta, diz que **não encontrou** e indica a quem perguntar (Orientação/COF do CRP, contador, supervisor).
2. **O acervo (v1):** só o que pode ser usado de direito — (a) **normas** (Código de Ética, Res. CFP 001/2009, 06/2019, 09/2024, avaliação psicológica/SATEPSI, trechos de ECA e LGPD); (b) **artigos CC BY** escolhidos pela Flávia; (c) **material próprio** do time (modelos de contrato, orientações); (d) **indicações de leitura como fichas** (título, autor, resumo e por-que-ler escritos pelo time), não o texto do livro.
3. **Curadoria:** tela só da equipe (não do psicólogo) para subir PDF/URL com metadados — tipo, autoridade, licença, vigência, revogada por — ver os trechos cortados e **publicar**. Normas cortadas **por artigo/parágrafo** para a citação sair "Res. CFP 06/2019, Art. 9º, §1º". Documento revogado continua no acervo, com selo, e nunca é citado como regra atual.
4. **Sigilo da pergunta (CFP P&R 9):** a tela avisa "não escreva nome nem detalhe que identifique o paciente"; `anonimizar` roda **por código** sobre a pergunta com os nomes de pacientes da conta, antes de sair (mesma regra da ADR-111); o Consultor **nunca** lê prontuário, ficha ou agenda.
5. **Geração com trava:** a mesma camada `ia.py` (adaptador); o prompt só aceita os trechos recuperados; **verificação por código** depois da resposta — toda referência [n] precisa existir, e citação literal precisa estar no trecho; se falhar, a resposta não sai e vira "não encontrei".
6. ~~Fora do escopo v1 (fiscal, rede CAPS/RAPS, jurídico)~~ → **revisto em 2026-12-01 (Flávia):** **imposto, rede CAPS/RAPS e trabalho multiprofissional entram na v1**, com pesquisa e mapa de fontes em [consultor.md](consultor.md). Fronteiras: imposto **explica a regra com fonte**, não calcula o imposto da pessoa; rede **ensina o sistema** (o que é cada serviço, para quem, por que existe, como se liga ao trabalho do psicólogo) e diz **só se existe** o serviço na cidade (CNES, com o mês da fonte), **nunca endereço nem telefone** — manda pesquisar o endereço atual; jurídico fica no que a norma diz, sem orientar caso concreto. **Atualização contínua** em três ritmos (dado do CNES mensal e automático; vigia diário de DOU e páginas oficiais com aprovação do curador; calendário de revisão), desenho em [consultor.md](consultor.md) §4. **Crise/risco:** a pergunta sobre risco recebe as fontes do acervo sobre manejo e, sempre, os contatos de urgência (SAMU 192, CVV 188) — como a própria cartilha do CFP faz.
7. **Avaliação:** conjunto de ~50 perguntas escritas pela Flávia, com a fonte esperada (e ~10 que **devem** dar "não encontrei"); roda antes de cada mudança de acervo ou de prompt. Mede: fonte certa encontrada, resposta fiel ao trecho, recusa correta.
8. **Dados e custo:** app novo `consultor`. O **acervo é global** (conteúdo do Hamilton, igual para todos — exceção consciente ao `TenantOwnedModel`, vira ADR); **conversas e 👍/👎 são do tenant**, com RLS. Teto mensal de perguntas por conta, como `IA_SINTESES_POR_MES`.

#### 🛠️ E10 — fatia 1 construída (2026-12-01) → **ADR-151**
- **Back** ✅ app `consultor`: `Documento` e `Trecho` globais com RLS (lê todo mundo, escreve só a curadoria); corte
  por artigo/parágrafo (`cortes.py`); busca híbrida palavra + vetor com fusão por posição, degradando para só
  palavra (`busca.py`); adaptador de vetor (`ia.py`); `carregar_acervo --publicar` (roda no `build.sh`);
  `avaliar_consultor`. 38 testes.
- **BD** ✅ `tsvector` gerado em português sem acento + índice GIN; coluna `vetor` (pgvector, HNSW) só onde a
  extensão existe.
- **Front** ✅ curadoria em `/consultor/curadoria/` (só superusuária; 404 para os outros): lista, novo, editar,
  publicar, revogar, cortar de novo, testar a busca.
- **Acervo carregado:** Código de Ética, Res. CFP 001/2009 (com a 005/2010 incorporada), 06/2019, 09/2024, 31/2022,
  LGPD (arts. 5º, 7º, 11, 14, 18) e as 3 trilhas. **Avaliação:** 60 perguntas + 10 de recusa; fonte certa entre as 5
  primeiras em 43/60 só por palavra e 52/60 na híbrida.
- **Próximas fatias:** (2) tela de perguntas da psicóloga — resposta curta com fonte numerada, cartões de fonte,
  anonimização por código, verificação das citações por código, "não encontrei" + a quem perguntar, teto mensal;
  conversas e 👍/👎 do tenant. **Decidido (Flávia, 2026-12-02, "faça o recomendado"):** teto de **100 perguntas
  por mês por conta**; quando não encontra, **sempre** indica a quem perguntar (Orientação do CRP para ética,
  contador para imposto, supervisão para o caso clínico), nunca completa com conhecimento do modelo. **Lugar na tela (Flávia, 2026-12-02):**
  **botão no topo**, ao lado da conta, em toda tela, que **leva a uma página só do Consultor** (`/consultor/`) — não
  painel lateral (recomendação não seguida). O dock segue com 5 entradas (ADR-105). **A página, enxuta (Flávia, 2026-12-02: "a tela
  tá muito poluída"; revê a versão anterior com abas, exemplos e quadro à mostra):** na tela só o **título**, o
  **campo** (texto de exemplo: "Escreva sua dúvida, sem nome de paciente…"), o botão **Perguntar** e dois links:
  **"Saiba o que o Consultor pode responder"** (abre por cima o quadro abaixo, com **6 perguntas de exemplo**
  clicáveis no fim) e **"Veja as trilhas de aprendizado"** (leva às trilhas; sem abas). **"Suas conversas"** é um
  link discreto no canto, que abre o histórico da conta, com **apagar**. Se o código reconhecer na pergunta o nome
  de um paciente da conta, tira o nome antes de enviar e avisa abaixo do campo: **"Tirei o nome de 1 paciente antes
  de enviar."** Texto do quadro:
  > **O Consultor responde dúvidas da profissão com base em normas e materiais conferidos**, e mostra de onde tirou
  > cada resposta. **Sabe responder sobre:** ética e sigilo (Código de Ética) · documentos psicológicos (Res. CFP
  > 06/2019) · prontuário e registro (Res. CFP 001/2009) · atendimento on-line (Res. CFP 09/2024) · avaliação e testes
  > (Res. CFP 31/2022) · dados pessoais (LGPD) · imposto e burocracia como autônoma ou empresa. **Não faz:** não lê
  > seus pacientes nem seus prontuários; não dá diagnóstico nem diz o que fazer num caso; não calcula o seu imposto.
  > Quando não encontra a resposta nas fontes, diz isso e indica a quem perguntar. **Não escreva nome nem detalhe que
  > identifique o paciente.**
  A lista "sabe responder sobre" sai **do acervo publicado** (um tema por documento), para crescer sozinha quando a
  curadoria publicar algo novo; o resto do texto é fixo; (3) trilhas na tela (ADR-150; as obrigações do mês no painel foram **revogadas** em 2026-12-02); (4) vigia de normas e
  CNES (consultor.md §4); (5) rede RAPS, multiprofissional e fichas de leitura no acervo.

#### 🛠️ E10 — fatia 2 construída (2026-12-02) → **ADR-154**
- **Front** ✅ botão **Consultor** no topo de toda tela (lâmpada; nome escondido no celular) → página `/consultor/`
  enxuta: campo ("Escreva sua dúvida, sem nome de paciente…"), "Saiba o que o Consultor pode responder" (modal; sem
  JS, `?sobre=1` na própria página; temas do acervo publicado, trilhas resumidas como "N trilhas de aprendizado";
  "Não faz"; 6 exemplos clicáveis) e "Veja as trilhas de aprendizado". Conversa: resposta com [n] que levam ao
  cartão da fonte (trecho literal, documento, selo revogada/em revisão, link da fonte oficial), "Tirei N nomes antes
  de enviar", "Não encontrei… procure …", 👍/👎 (clicar de novo desfaz), nova pergunta na mesma conversa. "Suas
  conversas" com apagar. Trilhas só para leitura em `/consultor/trilhas/` (fatia 3 as completa).
- **Back** ✅ `consultor/respostas.py` (teto → tirar nomes → buscar 8 → redigir em JSON → conferir citações e
  aspas → renumerar), `ia.redigir` no adaptador, `core/anonimizacao.py`, filtros `com_referencias` e
  `texto_do_acervo` (escapam antes de marcar). `CONSULTOR_PERGUNTAS_POR_MES=100`.
- **BD** ✅ `Conversa` e `Pergunta` com dono + RLS (migrações 0004 e 0005); fontes copiadas na pergunta.
- **Testes** ✅ 60 no app (conferência, nomes, isolamento entre contas, teto, sem IA, apagar, avaliar, trilhas).
  Conferido na tela, no banco local, com a IA de verdade: pergunta com nome de paciente fictícia → nome tirado,
  resposta citando a Res. CFP 06/2019, Art. 9º.

#### 🛠️ E10 — fatia 3 construída (2026-12-02): as trilhas como lições (ADR-150)
- **Front** ✅ `/consultor/trilhas/`: as trilhas na ordem dos arquivos (Começando como autônoma → CPF ou CNPJ? →
  Abrindo meu CNPJ), com "N lições · M lidas". Sumário de cada trilha com ✓ nas lidas, "Começar" / "Continuar: lição
  N" (a primeira não lida) e "Recomeçar do zero". **Uma lição por vez**, com "Lição N de M", "Anterior" e "Próxima"
  (POST que marca como lida; na última, "Concluir a trilha"), selo "Em revisão" e **"Pergunte ao Consultor sobre esta
  lição"**, que abre o Consultor com a pergunta começada (`?pergunta=`).
- **Back** ✅ `consultor/trilhas.py`: a lição é montada do **texto original** da trilha, cortada nos títulos `## `
  — os trechos da busca perdem as linhas em branco e os parágrafos grudavam (visto na tela).
- **BD** ✅ `LeituraDeTrilha` com dono + RLS (migrações 0006 e 0007): guarda os **títulos** das lições lidas, para uma
  lição nova no meio não bagunçar a leitura. Só serve para continuar: não gera aviso nem lembrete (o Consultor é
  banco de conhecimento, decisão de 2026-12-02).
- **Testes** ✅ 69 no app (9 novos: lições por título, parágrafos separados, próxima/concluir/recomeçar, 404,
  isolamento entre contas, pergunta começada). Conferido na tela, no banco local.

#### 🛠️ E10 — fatia 5 construída (2026-12-02): rede, trabalho em equipe e fichas no acervo → **ADR-155**
- **Acervo** ✅ 9 normas novas (Lei 10.216, RAPS/PRC 3 Anexo V, Lei 13.819, Lei 10.778, ECA arts. 13 e 245, Lei 4.119
  art. 13, Ato Médico art. 4º + Mensagem de veto 287, Res. CFP 13/2022); trilhas **04 — A rede de saúde mental (RAPS)
  e o seu consultório** e **05 — Trabalhar com outros profissionais**; 6 **fichas de leitura** (CREPOP CAPS, Atenção
  Básica, Álcool e drogas, CRAS; MS matriciamento e Cadernos AB 34).
- **Back** ✅ carregador lê `consultor/acervo/fichas/` e dá a área certa a cada trilha; `respostas.com_caput` (o
  parágrafo achado leva o caput do artigo junto); o quadro "sabe responder sobre" resume fichas como "N fichas de
  leitura".
- **Avaliação** ✅ 77 perguntas (17 novas de rede e trabalho em equipe): híbrida 67/77 entre os 8 trechos da IA.
- **Testes** ✅ 71 no app.

#### 🔧 E10 — conversa de verdade (2026-12-02, reclamação da Flávia: "fica recarregando a página" e "não sabe responder")
- **Sem recarregar:** a pergunta vai por fetch (`_chat.html`), aparece na hora com "Pensando…" e a resposta entra no
  lugar; Enter envia, Shift+Enter quebra a linha; exemplos do "Saiba…" e 👍/👎 também. Sem JavaScript, segue como
  formulário.
- **Memória da conversa:** as 3 últimas perguntas e respostas vão para a IA (só para entender a de agora) e a busca
  junta a pergunta sozinha com a pergunta + a anterior — "E se eu abrir CNPJ?" passou a ser entendida, e a troca de
  assunto não puxa o tema velho.
- **Resposta parcial:** quando as fontes cobrem só uma parte, a IA responde essa parte e diz o que fica de fora, em
  vez de "não encontrei".
- **Erro vira recado:** qualquer falha ao responder aparece na conversa ("Não consegui responder agora…") e fica no
  registro com `CONSULTOR_PERGUNTA_FALHOU`; nunca página quebrada. O erro que a Flávia viu na pergunta do INSS não se
  reproduziu no banco local (a pergunta responde certo); o registro do Render vai mostrar a causa se voltar.
- Conferido com a IA de verdade numa conversa de 7 perguntas (INSS, valor, CNPJ, Instagram, depoimento, recibo,
  adolescente): todas responderam com fonte. Lacuna: depoimento de paciente — a Nota Técnica CFP 1/2022 não está no
  acervo. 94 testes.

#### 🛠️ E10 — fatia 4 construída (2026-12-02): o vigia e a rede na cidade → **ADR-156**
- **Back** ✅ `consultor/cnes.py` (FTP do DATASUS + `pyreaddbc`, municípios do IBGE, importação de 4 estados por
  chamada), `consultor/vigia.py` (fontes oficiais por impressão digital, calendário, fila "A revisar"),
  `consultor/rede_local.py` (cidade e tipo de CAPS na pergunta, quadro montado por código), rota `/consultor/vigiar/`
  e comando `vigiar_consultor`.
- **BD** ✅ `Municipio`, `ServicoDaRede`, `ImportacaoDoCnes` globais com RLS do acervo; campos do vigia no
  `Documento`; `Pergunta.rede_local` (migrações 0008 a 0010).
- **Front** ✅ quadro "<cidade> no CNES de <mês>" na resposta; fila "A revisar" com "Conferido: nada mudou" e o estado do
  vigia e do CNES na curadoria.
- **Testes** ✅ 89 no app. Conferido de verdade no banco local: 3.147 CAPS de 10/2026, 20 de 21 fontes, quadro de BH na
  tela.
- **Falta (Flávia):** cadastrar `/consultor/vigiar/` no agendador externo com o cabeçalho `X-Cron-Segredo`.

#### 🛠️ E10 — a Flávia alimenta o Consultor (2026-12-14, construído, falta publicar) → **ADR-162**
- Branch `d001-consultor-curadora`. Curadoria com abas Documentos · Assuntos · Conversar · Orientações.
- **Fatias** ✅ (1) PDF na curadoria, com a página na citação; (2) Orientações da curadora + travas fixas; (3)
  roteamento por assunto com a Decisions API, livro só com ficha; (4) chat da curadora: regra ditada vira rascunho,
  com o conflito contra a norma; (5) assuntos criados pela curadora.
- **Testes** ✅ 154 no app. Telas conferidas no navegador (desktop e celular), num banco descartável, sem IA.
- **Próximo passo:** backup do Neon → publicar → testar a Decisions API com a chave real em homologação.
- **2026-12-14, ADR-164** ✅ a curadora cura pela conta do dia a dia: campo `curadora_do_consultor` (admin), marca de
  sessão `hamilton.curadora` que só a escrita do acervo aceita, botão "Construir o Consultor" na página do Consultor.
  **Falta (Flávia):** marcar a conta dela no admin e decidir se tira dela a superusuária.

### ✅ E11 — "Mapa do caso" (Obsidian dentro do Polaris) · v1 decidida (2026-12-01, ADR-148) · pronta para construir
**Pedido:** ferramenta de registro em que a psicóloga alimenta à mão notas sobre cada caso, liga uma nota à outra (como o Obsidian), vê um **quadro espacial** (como o Obsidian Canvas), e o sistema cruza informações, mostra padrões e traz referências. Respeitando LGPD.

**O que a pesquisa mostrou (fatos):**
- **O Obsidian é código fechado** ("Obsidian is not open source software" — README de `obsidianmd/obsidian-releases`). Os **Termos de Uso (20/02/2025)** proíbem "reverse engineer or decompile" o app (exceção só para plugin não comercial) e acessar o serviço para construir produto concorrente. A licença gratuita de 2025 libera **usar** o app no trabalho, não copiar. ⇒ **engenharia reversa do app está descartada** (risco jurídico e desnecessária).
- **O formato do Canvas é aberto: JSON Canvas 1.0, licença MIT** (jsoncanvas.org, 03/2024). Nós `text` / `file` / `link` / `group` com `x, y, width, height, color`; arestas com `fromSide/toSide`, `fromEnd/toEnd`, `label`, `color`; cores preset "1"–"6"; ordem do array = ordem de desenho. ⇒ adotando o formato, o quadro do Polaris **exporta e abre no Obsidian**.
- **Como o Canvas funciona por dentro já é público** (tipos da comunidade `obsidian-typings`, MIT, e plugin Advanced Canvas): nós são **DOM** (`div`), arestas são **SVG** (curva Bézier cúbica, um caminho visível e outro invisível para o clique), zoom/pan por transform no contêiner, só desenha o que está na tela, abaixo de certo zoom esconde o conteúdo do nó, encaixe na grade, desfazer/refazer, e o editor dentro do nó é **CodeMirror 6**. O visualizador oficial do jsoncanvas.org tem ~460 linhas, MIT, em JS puro. ⚠️ Advanced Canvas é **GPL-3.0**: ler para aprender sim, copiar código não.
- **Bibliotecas abertas que servem a SaaS fechado** (licença conferida no LICENSE): editor **CodeMirror 6** (MIT; o mesmo do Obsidian); grafo **sigma.js + graphology** (MIT, WebGL) ou **force-graph** (MIT, usado por Trilium e Foam) ou **Cytoscape.js** (MIT); quadro **React Flow/xyflow** (MIT, exige React) ou **JointJS core** (MPL-2.0) / **AntV X6** (MIT), ou **implementação própria** a partir do visualizador oficial. ❌ **tldraw** (não roda em produção sem chave paga; licença prevê coleta de dados de uso), ❌ código de Logseq/SiYuan/Trilium/AppFlowy/Joplin (AGPL), Anytype (source-available, proíbe uso comercial), Outline (BSL). O Polaris hoje é Bootstrap + Chart.js por CDN, **sem React** — pesa na escolha.
- **Natureza das notas (CFP):** não existe "anotação pessoal" fora das regras. O **Manual Orientativo do CFP (2025), p. 18**: hipóteses e interpretações "não compartilhadas" vão para "Registro Documental", não para o prontuário. Registro documental é **sigiloso**, tem **guarda mínima de 5 anos** (Res. 001/2009, art. 4º) e acesso **irrestrito do Sistema Conselhos**; o acesso integral do paciente (art. 5º, II) é garantido ao **prontuário**. Código de Ética, art. 14: o usuário deve ser informado dos meios de registro. CRP-SP (2024): em psicoterapia o registro é "obrigatoriamente" prontuário — **tensão** com o Manual.
- **LGPD:** nota sobre paciente é **dado sensível** (art. 5º, II; base art. 11, II, "f"); o **direito de acesso (art. 18, II) não tem exceção** para nota do profissional (nos EUA a HIPAA exclui as "psychotherapy notes"; aqui não). Perfil montado por cruzamento segue sendo dado pessoal mesmo anonimizado (art. 12, §2º).
- **IA "mostrando padrões":** Manual CFP 2025, FAQ 16 — "O conteúdo clínico (interpretações, conclusões, hipóteses diagnósticas) deve ser sempre elaborado **exclusivamente pela psicóloga**". Nota CFP (jul/2025): plataforma que sugere hipótese a partir de registros anteriores é o uso de **maior risco**. Literatura: LLM reidentificou **9%** de notas clínicas mascaradas (Morris et al., 2024); viés racial em recomendação psiquiátrica (npj Digit Med 2025). Colide também com a **regra interna**: análise usa só dado administrativo (ADR-027 / princípio 6) e IA não vê identificação (ADR-111).
- **Modelos clínicos que já são diagramas** (base para "modelos de quadro"): Diagrama de Conceituação Cognitiva (J. Beck), 5Ps, análise funcional (Haynes 1997), redes de processos da PBT (Hayes/Hofmann), CCRT (Luborsky), genograma (McGoldrick). Evidência de efeito no desfecho é fraca em quase todos — valem como **organização do raciocínio**, não como prova.
- **Mercado:** não achamos produto para psicólogo que junte grafo de notas + quadro de formulação. SimplePractice/TherapyNotes têm a "psychotherapy note" separada; Upheal/Mentalyc mostram "temas" por IA (EUA); PsicoManager, Ninsaúde, Quenza não têm mapa.

**Plano (proposta, a confirmar):**
1. **Três peças, nesta ordem:** (a) **notas do caso** em Markdown com `[[ligações]]` a outras notas, sessões, documentos e fontes, e **backlinks** ("o que aponta para cá"); (b) **quadro do caso** no formato JSON Canvas, com cartões que são notas, sessões ou referências; (c) **visão de grafo** do caso. Tudo por caso/paciente — **nunca** um grafo que cruze pacientes diferentes.
2. **Construção:** quadro **próprio em JS puro** (nós em DOM, arestas em SVG, a partir do visualizador oficial MIT) + **CodeMirror 6** para escrever + **sigma.js** ou **force-graph** para o grafo. Pacotes servidos do próprio domínio (não CDN), só na tela que usa. Dados no Postgres com RLS (`TenantOwnedModel` + `Auditado`), o JSON Canvas é o formato de **exportação**.
3. **"Cruzar e mostrar padrões" por código, não por IA:** contagem de temas/etiquetas ao longo das sessões, linha do tempo, "notas que citam X", ligações sugeridas por palavras em comum — tudo determinístico, mostrando **de onde** veio. Interpretação continua da psicóloga.
4. **"Trazer referências" pelo Consultor (E10):** a nota pode ligar a uma fonte do acervo curado; a pergunta ao Consultor nunca leva o texto da nota (só o que a psicóloga digitar, anonimizado por código).
5. **Modelos de quadro prontos:** conceituação cognitiva, 5Ps, ABC, genograma — escolhidos pela Flávia.

**✅ Decidido (2026-12-01, ADR-148):** começa **só com notas e ligações** parecidas com o Obsidian, melhorando com o uso; **sem IA** por enquanto; ordem notas → quadro → grafo, sempre dentro de um paciente; **não é prontuário e o paciente não vê** (registro pessoal de estudo de caso — registro documental pelo CFP: sigilo, guarda de 5 anos, auditoria).
**Engenharia reversa com o REA (`morluto/rea`), pedida pela Flávia:** não feita no app do Obsidian — os Termos do Obsidian proíbem descompilar fora de plugin não comercial, e o próprio aviso do REA restringe o uso a software "you own or are authorized to examine". Alternativa proposta: especificação do **comportamento** a partir da ajuda oficial (help.obsidian.md) e do uso do app, mais o código MIT já público (visualizador do JSON Canvas, `obsidian-typings`). Aguardando a Flávia.
**✅ Decidido (2026-12-01, rodada 2):** a nota liga a outras notas **e às sessões** do paciente (só a data, nunca o texto do prontuário); notas entram na **exportação da conta** como "Estudos de caso" e seguem o ciclo da ADR-038; o estudo do Obsidian é **por comportamento** — escrito em [mapa-do-caso.md](mapa-do-caso.md), recurso por recurso, marcado v1 / depois / nunca. A Flávia voltou a pedir o REA no app; segue não feito (Termos do Obsidian), com o caminho legítimo oferecido: pedir ao Obsidian consentimento por escrito.
**✅ Decidido (2026-12-01, rodada 3 — fronteira):** o caderno é **alimentado só pela psicóloga**: não lê prontuário, contrato nem documento. Fica a ligação para sessão (só data; clicar abre a sessão). Sai o "Citada em N notas" da tela da sessão (EC-11). O contrato terapêutico **não menciona** o caderno.

**User Stories — E11 v1 (app `estudos`; detalhe em [mapa-do-caso.md](mapa-do-caso.md))**

| # | História | Camada | Estado | Código | ADR |
|---|---|---|---|---|---|
| EC-01 | Como psicóloga, quero uma aba **"Estudo de caso"** na ficha do paciente, com o selo "Só você vê · não entra no prontuário", para separar estudo de registro oficial | 🎨 | ✅ | ⚪ | ADR-148 |
| EC-02 | `NotaDeEstudo(Auditado, TenantOwnedModel)` com título **único por paciente** (sem diferenciar maiúsculas, contando as arquivadas) e texto em Markdown; criar, editar e arquivar entram na trilha | ⚙️🗄️ | ✅ | ⚪ | ADR-148, ADR-057 |
| EC-03 | Como psicóloga, quero escrever `[[Título]]` e `[[Título\|texto]]` para ligar uma nota a outra, com lista que filtra ao digitar `[[` | 🎨⚙️ | ✅ | ⚪ | ADR-148 |
| EC-04 | Como psicóloga, quero ligar a nota a uma **sessão cadastrada** pelo mesmo `[[`, e clicar para abrir a sessão no painel lateral, sem copiar o prontuário | 🎨⚙️🗄️ | ✅ | ⚪ | ADR-148, ADR-060 |
| EC-05 | Ligação para nota inexistente aparece **apagada** e, ao clicar, abre nota nova com o título preenchido | 🎨⚙️ | ✅ | ⚪ | ADR-148 |
| EC-06 | **Renomear** uma nota atualiza as ligações nas outras, cada uma pelo `save()` (trilha) | ⚙️ | ✅ | ⚪ | ADR-148, ADR-057 |
| EC-07 | Tabela derivada `Ligacao` (e etiquetas) refeita a cada salvamento por um **analisador próprio** que ignora bloco de código; os testes dele seguem a especificação | ⚙️🗄️ | ✅ | ⚪ | ADR-148 |
| EC-08 | Como psicóloga, quero ver **o que aponta para esta nota** (com o trecho em volta) e as **menções sem ligação**, com botão para virar ligação | 🎨⚙️ | ✅ | ⚪ | ADR-148 |
| EC-09 | Como psicóloga, quero ver as **ligações de saída**, separando as resolvidas das por criar | 🎨 | ✅ | ⚪ | ADR-148 |
| EC-10 | Como psicóloga, quero usar `#etiqueta` e ver o painel de etiquetas do paciente com contagem e a **linha do tempo** de cada uma | 🎨⚙️ | ✅ | ⚪ | ADR-148 |
| ~~EC-11~~ | ~~Na tela da sessão, "Citada em N notas de estudo"~~ — **retirada (2026-12-01):** o caderno não aparece fora da própria aba | — | ❌ | — | ADR-148 |
| EC-12 | Markdown renderizado **no servidor e sanitizado**; editor CodeMirror 6 servido do próprio domínio; sem JS, campo de texto comum | 🎨⚙️ | ✅ | ⚪ | ADR-148, ADR-140 |
| EC-13 | Busca simples por palavra dentro das notas do paciente | 🎨⚙️ | ✅ | ⚪ | ADR-148 |
| EC-14 | Exportação da conta inclui "Estudos de caso" em arquivo separado do prontuário; descarte da conta leva as notas junto | ⚙️ | ✅ | ⚪ | ADR-148, ADR-038 |
| EC-15 | **Testes de isolamento:** ligação, busca, etiqueta e backlink nunca alcançam nota de outro paciente nem de outro psicólogo — salvo a ligação entre participantes do **mesmo caso** (EC-16) | ⚙️ | ✅ | ⚪ | ADR-001, ADR-148 |
| EC-16 | Como psicóloga de casal/família, quero ligar a nota de um participante à nota de outro **do mesmo caso**, vendo o nome da pessoa na lista do `[[`; busca, etiquetas e grafo seguem por pessoa | 🎨⚙️ | ✅ | ⚪ | ADR-148, ADR-026 |
| EC-17 | Como psicóloga, quero **arquivar** uma nota (some da tela, ligações apagadas com rótulo "arquivada") e **restaurar** pela lista "Arquivadas"; não existe apagar de vez | 🎨⚙️🗄️ | ✅ | ⚪ | ADR-148 |

~~**Fase 2:** quadro do caso (JSON Canvas, exporta `.canvas`) + modelos de quadro e de nota. **Fase 3:** grafo local do paciente.~~ **Revisto em 2026-12-02 (ADR-152):** quadro e rede passam à frente, com uma terceira vista em texto.

**User Stories — E11 v2: mapa visual (ADR-152; detalhe em [mapa-do-caso.md](mapa-do-caso.md), seções 7 a 9)**

| # | História | Camada | Estado | Código | ADR |
|---|---|---|---|---|---|
| EC-20 | Como psicóloga, quero que a aba "Estudo de caso" **abra no quadro**, com a lista de notas numa gaveta lateral, para pensar o caso visualmente | 🎨 | ✅ | ⚪ | ADR-152 |
| EC-21 | `Quadro`, `Area`, `Cartao` (`Auditado` + `TenantOwnedModel`) e `Seta`, com RLS e testes de isolamento; um quadro principal por paciente e outros com nome | ⚙️🗄️ | ✅ | ⚪ | ADR-152, ADR-001 |
| EC-22 | Como psicóloga, quero criar cartão com **duplo clique**, escolher o **tipo** (11 tipos + Livre, ícone e palavra) e arrastar o cartão pelo quadro | 🎨⚙️ | ✅ | ⚪ | ADR-152, ADR-140 |
| EC-23 | Como psicóloga, quero ligar cartões **arrastando da borda**, com rótulo na seta (sugere os já usados), direção e traço de dúvida | 🎨⚙️ | ✅ | ⚪ | ADR-152 |
| EC-24 | Como psicóloga, quero começar um quadro **em branco** ou com as áreas de **Formulação** (O que observo · O que penso · Comigo na sala · O que fazer) | 🎨⚙️ | ✅ | ⚪ | ADR-152 |
| EC-25 | Como psicóloga, quero **clicar num cartão e ver só as ligações dele**, recolher áreas e ver só títulos com o zoom afastado, para a tela não ficar poluída | 🎨 | ✅ | ⚪ | ADR-152 |
| EC-26 | Como psicóloga, quero a vista **Rede**, arrumada pelo sistema, com o mais ligado no centro e filtro por tipo | 🎨⚙️ | ✅ | ⚪ | ADR-152 |
| EC-27 | Como psicóloga, quero a vista **Texto**, com o mesmo material em texto corrido por áreas, e escrever nela para criar e editar cartões | 🎨⚙️ | ✅ | ⚪ | ADR-152 |
| EC-28 | Como psicóloga, quero colar um texto corrido e **transformá-lo em quadro** (parágrafo vira cartão, título vira área, `[[ ]]` vira seta), vendo a prévia antes de gravar | 🎨⚙️ | ✅ | ⚪ | ADR-152 |
| EC-29 | Como psicóloga, quero exportar o quadro em **JSON Canvas** (`.canvas`), que abre no Obsidian | ⚙️ | ✅ | ⚪ | ADR-152 |
| EC-30 | A nota da v1 aparece como cartão do tipo "nota", e as `[[ligações]]` dela, como setas na Rede | ⚙️ | ✅ | ⚪ | ADR-152, ADR-148 |
| EC-31 | Como psicóloga, quero que no **celular** a aba abra na vista **Texto**, e que Quadro e Rede ali sirvam para olhar, mover e dar zoom | 🎨 | ✅ | ⚪ | ADR-152, item 11 |
| EC-32 | Como psicóloga, quero **baixar a vista Texto em PDF ou DOCX** para levar à supervisão, com as **iniciais** do paciente por padrão | 🎨⚙️ | ✅ | ⚪ | ADR-152, item 12 |
| EC-33 | Como psicóloga, quero que um cartão **cresça** e ganhe texto longo (vira nota, no mesmo lugar do quadro), e que a gaveta mostre só os que cresceram | 🎨⚙️ | ✅ | ⚪ | ADR-152, item 13 |

**Código da v2:** EC-20 a EC-33 construídas no branch `mapa-do-caso` (`9014ddf`, 2026-12-02), com testes verdes; seguem ⚪ até a união com a `main` (a coluna conta o que está no ar).

### ✅ IA de prontuário na linguagem do CFP — entregue (2026-12-02) → **ADR-153**
- **US:** como psicóloga, quero saber **como** escrever cada ponto do registro (não só o quê), com exemplos, para não
  depender de já saber o linguajar do CFP. → guia em `prontuarios/guia.py`, na tela com e sem IA.
- **US:** como psicóloga, quero gravar um relato solto e receber o registro separado e escrito como o CFP espera,
  sem nomes e sem detalhe que identifique, e ver o que a IA mudou antes de salvar. → saída estruturada + conferência.
- **Back:** `ia.Redacao`/`ler_resposta`, esquema estrito com recuo; `redacao.nomes_a_esconder` ampliado; segunda
  passada na saída e `possiveis_nomes`; `manage.py avaliar_redacao`. **Front:** `_guia_registro.html`, painel
  "Confira antes de salvar". **BD:** nada.
- Pendente: conferir em fonte primária a lista de procedimentos por abordagem (hoje marcada como apoio).

### ⏸️ E7 — adiado (2026-11-28)
Flávia vai **discutir o modelo de negócio com os sócios/parceiros** antes de decidir. Parado até lá. O que já está levantado, pra retomar sem perder:
- **App hoje:** teste grátis 7 dias sem cartão ou assinar; meios cartão/PIX Automático (sem boleto, ADR-036); `ASSINATURA_VALOR_MENSAL` **vazio** (tela "não inventa preço"); **Asaas NÃO integrado** (S-01 pendente: checkout hospedado + webhook de confirmação); pagamento simulado fora de produção.
- **Referência de mercado (BR, nov/2026):** GestorPsi ~R$ 34,50/mês · PsiNota AI ~R$ 49/mês · iClinic R$ 99–299 **por profissional**. Faixa p/ autônomo ~R$ 35–100.
- **Pré-requisitos da integração Asaas (S-01):** quem é o **emissor legal** da cobrança ao psicólogo; se sai **nota fiscal** da mensalidade.
- **Piso de custo:** o prontuário por IA (OpenAI) gasta por conta (teto `IA_SINTESES_POR_MES=100`) — o preço tem que cobrir com folga.
- **Dependência:** trava a **seção de preço do E5** (landing).

### 🔧 Melhorias pontuais (do uso real — 2026-11-25)
- **Clareza dos toggles de WhatsApp do paciente** (pedido da Flávia): na tela de WhatsApp da ficha do paciente, deixar **explícito que são chaves independentes** — consentimento ≠ lembrete de sessão ≠ aviso de pagamento. No uso real a Flávia ligou consentimento + aviso de pagamento e achou que o lembrete de sessão também estava ligado; ele tem toggle próprio (`whatsapp_lembrete_sessao`) e ficou desligado, então nenhum lembrete de confirmação saiu. Perto do E2/E3.
- **(Candidato, não confirmado)** Avisar o psicólogo quando um convite de cadastro é **respondido** (painel já tem a contagem `esperando_revisao()`; falta deixar visível e/ou um toque por WhatsApp). Surgiu do episódio em que a tela de "Links de cadastro" não atualiza sozinha e parece presa em "Aguardando o paciente".
