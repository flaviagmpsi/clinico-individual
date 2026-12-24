# Decisões Arquiteturais e Impeditivos — Hamilton Individual

Registro de ADRs (Architecture Decision Records), impeditivos e perguntas ainda sem resposta.
Uma decisão registrada aqui só muda por outra decisão registrada aqui.

---

## ADR-001 — Isolamento total entre psicólogos (multi-tenancy)

**Status:** ✅ Aceita — Rodada 1
**Contexto:** O Hamilton Individual é um SaaS: muitos psicólogos autônomos usam a mesma
aplicação, cada um com sua própria carteira de pacientes. O Hamilton original resolve o
problema oposto — lá todos pertencem à mesma clínica, e `supervisao.py::get_terapeuta_visualizado()`
existe justamente para permitir que um decano veja os pacientes de outro terapeuta.
Prontuário é dado pessoal **sensível** (LGPD art. 11) e está sob sigilo profissional (CFP).

**Decisão:** Isolamento total. Nenhum psicólogo acessa dado de outro, em nenhuma hipótese.
Confirmado pelo usuário: **nenhum psicólogo jamais compartilha paciente com outro.**

Implementação em três camadas, para que o vazamento seja impossível e não apenas improvável:
1. **Modelo** — toda entidade de domínio carrega o dono (`fk_psicologo`) explicitamente.
2. **Aplicação** — `TenantManager` como manager padrão, que **levanta exceção** se a query
   rodar sem escopo de dono definido. Uma query insegura quebra em teste, não vaza em produção.
3. **Banco** — **Row-Level Security** do PostgreSQL (Neon), com a policy amarrada a uma
   variável de sessão setada por request. Mesmo SQL cru (`.raw()`, shell do Django) não
   atravessa a fronteira.

**Consequências:**
- O mecanismo de "view-as"/supervisão do original **não é portado**. É funcionalidade proibida aqui.
- RLS exige setar a variável de sessão a cada request; com pooling do Neon isso precisa de
  cuidado no middleware (ver I-01).
- Fica descartado, por ora, um schema Postgres por psicólogo (`django-tenants`): mesmo
  isolamento a um custo operacional que só se justifica em escala grande. O caminho continua
  aberto porque o dono do dado é explícito desde o primeiro modelo.

---

## ADR-002 — Modalidade de cobrança por paciente

**Status:** ✅ Aceita — Rodada 1
**Contexto:** O dashboard do Hamilton original calcula o valor devido de cada paciente como
`vlr_sessao` — o preço de **uma** sessão —, independentemente de terem ocorrido 2 ou 5 sessões
no mês (achado A-01). Ou seja, assume mensalidade fixa em silêncio, e erra em todo mês que não
tenha exatamente uma sessão.

**Decisão:** A modalidade é **explícita e configurada por paciente**, com dois valores:

| Modalidade | Como o valor a receber nasce |
|---|---|
| `MENSAL` | **Uma** cobrança por mês, de valor fixo, independente do número de sessões. Vence no **início ou no fim do mês**, conforme preferência. |
| `POR_SESSAO` | **Cada consulta registrada** gera sua própria cobrança, **cobrada logo após o atendimento**. |

Em ambos os casos, o psicólogo registra manualmente se recebeu ou não.

**Refinado na Rodada 2:** confirmado que, no modo `POR_SESSAO`, o psicólogo cobra de fato sessão
a sessão — a cobrança não espera o fechamento do mês. O agrupamento por paciente existe apenas
como **apresentação** na tela de Lembretes ("Fulano — 4 sessões — R$ 800"), nunca como fusão dos
registros, que permanecem granulares para permitir recibo por atendimento. O usuário sinalizou
que este é o fluxo financeiro **mais complexo em todos os níveis** — é ele que dita o desenho.

**Assunção adotada** (corrija se estiver errada): a preferência de vencimento do modo `MENSAL` é
um **padrão no perfil do psicólogo**, sobrescrevível por paciente — configura uma vez e ainda
atende o caso pontual.

**Consequências:**
- Surge uma entidade de **conta a receber**, separada de `Pagamento`, que o original não possui:
  no original só existe o registro do dinheiro que **entrou**, então "quem me deve" não é um dado,
  é uma conta feita na tela. Isso é o que torna possível a aba de Lembretes de cobrança. Formato
  a definir (ver P-08).
- O bug A-02 (soma vs. último pagamento do mês) deixa de existir por construção, já que o saldo
  passa a ser recebido ÷ devido sobre registros, e não sobre um único valor.
- Trocar a modalidade de um paciente no meio do mês tem efeito sobre cobranças já geradas —
  regra a definir.

---

## ADR-003 — Projeto novo, sem fork do `hamilton-api`

**Status:** ✅ Aceita — Rodada 2
**Contexto:** A tentação natural era partir de uma cópia do repositório do Hamilton e ir
adaptando. Contra isso pesavam o schema legado (`db_table` em português, PKs `pk_*`), o
`views.py` de 5.639 linhas misturando HTML e API, as migrations git-ignored e a camada
financeira (Stripe + NFS-e) inaproveitável. Mas o argumento decisivo veio da ADR-001: o
Hamilton foi construído **partindo do princípio de que um supervisor pode ver os pacientes de
outro terapeuta**, e essa suposição está espalhada por telas, filtros e permissões. Forkar
significa caçá-la por todo canto, e cada resquício não é um bug de tela — é prontuário de
paciente vazando para outro psicólogo.

**Decisão:** Projeto Django novo. O `hamilton-api` permanece clonado ao lado como referência de
leitura, e cada peça vinda dele entra por decisão explícita, nunca por herança.

**Consequências:**
- Custo maior nas primeiras semanas, em troca de não fundar o produto sobre a suposição que a
  ADR-001 proíbe.
- Regras portadas deliberadamente: cálculo de dias desde o último atendimento, limiares
  REGULAR / ATENÇÃO / CRÍTICO (7 e 30 dias), `choices` de alta e desistência.
- Convenções legadas **não** portadas: `db_table` explícito, PKs `pk_*`, colunas `fk_*`/`dat_*`/
  `vlr_*`, migrations fora do versionamento.

---

## ADR-004 — Reuso da interface, não do código

**Status:** ✅ Aceita — Rodada 2
**Contexto:** O usuário reforçou que quer "copiar a estrutura do Hamilton original porque o
template é simples e intuitivo", e ao mesmo tempo aceitou projeto novo (ADR-003). Não há
contradição — são duas coisas diferentes que a palavra "estrutura" confunde.

**Decisão:** Separar explicitamente as duas camadas:

| Camada | Origem |
|---|---|
| **Interface** — layout, navegação, densidade de informação, organização das abas | **Copiada** do Hamilton original. É requisito de produto declarado. |
| **Código e modelo de dados** — apps, models, views, permissões | **Novos**, conforme ADR-003. |

**Consequências:**
- Os templates do original (`principais/templates/`) são material de trabalho direto: partimos
  do HTML/CSS deles e trocamos o que a mudança de domínio exigir.
- Telas do original que **não** existem no Individual, por serem de clínica coletiva: match
  paciente↔terapeuta, seleção e supervisão de terapeutas, plantão, controle de novos pacientes
  e encaminhamento entre profissionais.

---

## ADR-005 — O prontuário segue a Resolução CFP nº 001/2009

**Status:** ✅ Aceita — Rodada 2 (fato levantado, não decisão do usuário)
**Contexto:** "Seguir os padrões do CRP" precisava virar especificação concreta antes de a IA
poder gerar qualquer coisa. A norma aplicável é a **Resolução CFP nº 001/2009**.

**Decisão:** A estrutura do prontuário gerado é a do **Art. 2º**, e o sistema a trata como
contrato, não como sugestão:

| Inciso | Exigência | Onde vive no sistema |
|---|---|---|
| I | Identificação do usuário | Cadastro do paciente |
| II | Avaliação de demanda e definição de objetivos do trabalho | Registro de abertura do caso |
| III | Registro da **evolução** do trabalho e dos procedimentos técnico-científicos adotados | Prontuário de sessão — **o que a IA gera** |
| IV | Registro de encaminhamento ou encerramento | Aba de Altas e Desistências |
| V | Documentos de avaliação psicológica, em pasta de **acesso exclusivo do psicólogo** | Anexos com visibilidade restrita |
| VI | Cópias de documentos emitidos, com data, finalidade e destinatário | Histórico de documentos |

Outras exigências com efeito direto no produto:
- **Art. 4º, §1º** — guarda de **no mínimo 5 anos**, ampliável por lei ou determinação judicial.
- **Art. 4º, §2º** — guarda em local que garanta sigilo e privacidade, e à disposição dos
  Conselhos para fiscalização, servindo como **meio de prova** em processo disciplinar.
- **Art. 5º, II** — o **paciente tem direito de acesso integral** ao próprio prontuário.
- **Art. 1º, §2º** — deve ser mantido permanentemente atualizado e organizado.

**Consequências:**
- O prontuário é peça de defesa legal do psicólogo. Isso eleva a régua de integridade:
  precisa de trilha de auditoria (quem escreveu, quando, o que mudou), não apenas de um campo
  de texto editável.
- A guarda mínima de 5 anos colide com o cancelamento de assinatura (ver P-10).
- O direito de acesso do paciente (Art. 5º, II) é uma funcionalidade ainda não prevista no
  escopo declarado (ver P-11).
- ⚠️ **Conflito de prazos a resolver:** a Lei nº 13.787/2018 estabelece **20 anos** para
  prontuários de paciente em saúde, contra os 5 anos do CFP. Precisa de posição definida.
## ADR-006 — O prontuário nasce do relato do psicólogo, não da sessão gravada

**Status:** ✅ Aceita — Rodada 3
**Contexto:** "Áudio gravado" era ambíguo entre duas coisas muito diferentes: o psicólogo ditando
um resumo após o atendimento, ou a sessão inteira gravada com a voz do paciente.

**Decisão:** A entrada é sempre o **relato do próprio psicólogo sobre a sessão**, em duas formas
equivalentes: **áudio ditado** ou **texto escrito**. A IA transforma esse relato em prontuário
na estrutura da Res. CFP 001/2009 (ADR-005). **A sessão nunca é gravada.**

**Consequências:**
- O único falante no áudio é o psicólogo, que consente por si. **Não existe fluxo de
  consentimento do paciente para gravação** — ele deixa de ser requisito do MVP.
- O conteúdo já chega filtrado pelo julgamento clínico: não trafega fala bruta do paciente.
- Áudios são curtos (minutos, não a sessão inteira), o que reduz custo e latência de transcrição.
- O relato é **insumo**, não documento. Só o prontuário gerado tem valor legal.
- Áudio e texto são duas portas para o mesmo pipeline — o modelo de dados deve tratá-los como
  variações de "relato de origem", não como dois fluxos separados.

---

## ADR-007 — Exportação e descarte no cancelamento da assinatura

**Status:** ✅ Aceita — Rodada 3
**Contexto:** O Art. 4º, §1º da Res. CFP 001/2009 obriga o **psicólogo** a guardar os registros
por no mínimo 5 anos. Apagar no cancelamento o colocaria em infração; guardar indefinidamente
faria a plataforma depositária de dado sensível de saúde de quem não é mais cliente.

**Decisão:** No cancelamento, o sistema **gera automaticamente** o pacote completo (todos os
prontuários em PDF/DOC, mais os dados financeiros), avisa o psicólogo, mantém por um período de
carência e então **descarta definitivamente**. A obrigação legal de guarda volta a quem a lei
cobra: o profissional.

**Consequências:**
- A exportação é **empurrada, não escondida**: pacote pronto no ato do cancelamento e avisos
  repetidos durante a carência. Um cliente que perde prontuário por não ter lido um e-mail é
  falha nossa de produto, não descuido dele.
- 🔴 **Tamanho da carência ainda não definido** (ver P-20). Assunção provisória: 90 dias.
- O descarte precisa ser real e auditável (backups incluídos), sob pena de a promessa ser falsa.
- Continua valendo avaliar "conta congelada" como **argumento de venda** futuro, já que o medo
  de perder o histórico trava a decisão de compra.

---

## ADR-008 — Não emitimos recibo: geramos a escrituração para o Receita Saúde

**Status:** ✅ Aceita — Rodada 3 (imposição legal, não escolha)
**Contexto:** O escopo inicial previa "emissão de recibos (pessoa física)" pelo sistema. Isso
**não é legalmente possível**. Desde **1º de janeiro de 2025**, psicólogos que atendem como
pessoa física emitem recibo **exclusivamente** pelo Receita Saúde (app da Receita Federal /
Portal e-CAC). O CFP alimenta mensalmente a base da Receita com os profissionais ativos.

**Decisão:** O Hamilton **não emite recibo**. Ele faz o trabalho que sobra, que é justamente o
chato: mantém os dados prontos e **gera o arquivo CSV de escrituração em lote**, que o psicólogo
importa no e-CAC em uma única operação (Carnê-Leão → Escrituração → Importar Escrituração).

Formato exigido pelo arquivo (manual Receita Saúde 2.1): CSV separado por **ponto e vírgula**,
até **1000 linhas**, todos os pagamentos do **mesmo ano**.

| Campo | Valor |
|---|---|
| Data do pagamento | `DD/MM/AAAA` — data do **efetivo pagamento** |
| Código do rendimento | fixo `R01.001.001` |
| Código da ocupação | `255` (Psicólogo) |
| Valor do pagamento | > 0, sem separador de milhares |
| Valor da dedução | vazio |
| Descrição | até 255 caracteres |
| Recebido de | fixo `PF` |
| **CPF do pagador** | 11 dígitos — quem **pagou** |
| **CPF do beneficiário** | 11 dígitos — quem **foi atendido** |
| Ind. CPF não informado / CNPJ / Indicador de IRRF / Valor IRRF | vazios |
| Indicador de recibo | fixo `S` |
| CPF do profissional | 11 dígitos |
| Registro profissional | CRP, até 15 caracteres (opcional se houver só um ativo) |

**Consequências:**
- ⚠️ **Lacuna no cadastro de paciente:** o arquivo exige **CPF do pagador e CPF do beneficiário
  como campos distintos**. O escopo declarado previa um CPF só. Pai pagando pelo filho é caso
  comum em clínica (ver P-22).
- O perfil do psicólogo precisa guardar **CPF e número do CRP** — hoje não previstos.
- O recibo emitido no Receita Saúde **alimenta automaticamente** o cálculo mensal do
  Carnê-Leão. Logo, nosso valor não está em calcular o imposto sobre a receita, e sim no
  **livro caixa das despesas** e na **previsão** (ver P-21).
- Não existe API pública. A integração é por arquivo, e a importação é ato manual do psicólogo
  no e-CAC — dependência externa que não controlamos.
- O limite de 1000 linhas por arquivo exige particionar lotes grandes.

## ADR-009 — Pagador e beneficiário são entidades distintas

**Status:** ✅ Aceita — Rodada 4
**Contexto:** O CSV do Receita Saúde (ADR-008) exige `CPF do pagador` e `CPF do beneficiário`
em campos separados — a Receita separa porque quem paga é quem deduz no próprio IRPF. O escopo
inicial do cadastro previa um CPF só. Confirmado pelo usuário que o caso existe na prática:
pai pagando pelo filho, cônjuge, empresa custeando funcionário.

**Decisão:** O **pagador** é modelado separadamente do **paciente**, com o CPF do próprio
paciente como padrão.

**Consequências:**
- Na interface o caso comum não muda: preencheu o CPF do paciente, acabou. O segundo campo só
  aparece quando o psicólogo marcar "quem paga é outra pessoa".
- A cobrança e o recibo apontam para o **pagador**; o atendimento e o prontuário, para o
  **paciente**. São eixos diferentes e não devem ser fundidos.
- Paciente menor de idade sem CPF próprio é caso a tratar: o campo `CPF do beneficiário` é
  obrigatório no arquivo.
- Evita migration sobre recibo já emitido, que seria irreversível.

---

## ADR-010 — A previsão fiscal é estimativa informativa, nunca cálculo oficial

**Status:** ✅ Aceita — Rodada 4
**Contexto:** O dashboard prevê "previsão de impostos". O recibo emitido no Receita Saúde já
alimenta automaticamente o cálculo mensal oficial do Carnê-Leão (ADR-008), então refazer essa
conta seria duplicar de graça algo que a Receita faz — assumindo o risco de errar.

**Decisão:** O número exibido é **estimativa**, rotulada explicitamente na tela e não em rodapé.
O valor oficial é sempre o do Carnê-Leão Web.

**Consequências:**
- Errar para menos faria o cliente pagar imposto a menor e cair na malha fina, com o nosso nome
  no erro. O rótulo é proteção do cliente e nossa.
- Nosso valor não está em calcular: está em **avisar em 12 de setembro** que vai haver imposto a
  pagar — algo que a Receita não faz.
- A estimativa depende de dados que hoje não estão no sistema: INSS, dependentes, pensão
  alimentícia e **outras fontes de renda** do psicólogo (ver P-25 e P-26). Sem eles, a previsão
  é estruturalmente otimista, porque o Carnê-Leão é progressivo sobre a renda **total** do mês.

---

## ADR-011 — Catálogo de despesas com marca de dedutibilidade

> ⚠️ **Substituída pela ADR-083:** a despesa é texto livre, sem catálogo. O tipo volta como campo opcional se a saída fiscal entrar.

**Status:** 🟡 Proposta — aguardando validação (Rodada 4)
**Contexto:** A lista informada pelo usuário ("imposto, sala, anuidade, supervisão") mistura
dedutível com não dedutível, e ele não tem a lista real. Levantamento feito nas fontes da
Receita Federal.

**Decisão proposta:** Toda despesa tem um **tipo**, e todo tipo carrega a marca `dedutivel`.
Catálogo inicial:

| Tipo de despesa | Dedutível | Observação |
|---|---|---|
| Aluguel de sala / consultório | ✅ | Despesa de custeio indispensável à atividade. |
| Condomínio, água, luz, internet do consultório | ✅ | Vinculados ao espaço de atendimento. |
| Anuidade do CRP | ✅ | Contribuição a conselho profissional. |
| Material de consumo e de expediente | ✅ | |
| Serviços de terceiros (contador, secretária, recepcionista) | ✅ | Inclui encargos, se houver vínculo. |
| Software de gestão / prontuário eletrônico | ✅ | Inclui a própria assinatura do Hamilton. |
| Publicações técnicas necessárias à atividade | ✅ | |
| Benfeitorias em imóvel **alugado** | ✅ | Como compensação contratual de aluguel. |
| **Supervisão clínica** | ⚠️ | Enquadra como serviço de terceiro necessário à atividade, mas não há menção expressa nas fontes. **Confirmar com contador.** |
| **Cursos e formação** | ⚠️ | Fontes vedam "cursos genéricos". Formação diretamente ligada à atividade é zona cinzenta. |
| **Plano de saúde do profissional** | ⚠️ | Uma fonte secundária afirma que sim; a regra geral trata plano de saúde como despesa médica na declaração anual, **não** como custeio de livro caixa. **Não incluir sem parecer contábil.** |
| **Imposto pago (DARF)** | ❌ | **Não é despesa dedutível.** Lançá-lo reduziria a base indevidamente — o oposto do que o psicólogo quer. |
| Transporte, combustível, estacionamento, IPVA, seguro do carro | ❌ | Vedado, salvo representante comercial autônomo. |
| Depreciação de bens | ❌ | |
| Arrendamento mercantil (leasing) | ❌ | |
| Consertos e benfeitorias em imóvel **próprio** | ❌ | |
| Despesas pessoais (alimentação, roupas, cursos genéricos) | ❌ | |
| INSS do próprio psicólogo | ❌ no livro caixa | É dedução do Carnê-Leão, mas em **linha própria**, não como despesa de custeio. |

**Consequências:**
- Duas contas diferentes e ambas úteis: a **base de imposto** usa só as dedutíveis; o
  **faturamento líquido** do dashboard usa tudo que saiu do bolso.
- Despesa fora do catálogo é cadastrável, com o psicólogo marcando a dedutibilidade — e o
  sistema não deve afirmar o que não sabe.
- Todo lançamento exige comprovante para ser aceito pela Receita: o modelo precisa prever
  anexo desde o início.

## ADR-012 — Precisão fiscal é opcional e progressiva

**Status:** ✅ Aceita — Rodada 5
**Contexto:** As rodadas anteriores vinham empurrando o módulo fiscal para um cadastro pesado —
outras fontes de renda, INSS, dependentes, pensão alimentícia — como pré-requisito de uso. Isso
colide frontalmente com o requisito de produto declarado (ADR-004: a simplicidade do Hamilton
original) e é o tipo de tela que faz o usuário desistir no primeiro dia. O usuário levantou a
questão perguntando se o módulo não estaria ficando complexo demais.

**Diagnóstico:** havia três coisas embrulhadas numa só, com custos muito diferentes:

| Peça | Custo para o usuário | Valor | Veredito |
|---|---|---|---|
| **Registro de despesas** (livro caixa) | Baixo — escolher tipo, valor, data | Alto: sem despesa não existe "faturamento líquido", só faturamento bruto | Mantida no MVP |
| **Geração do CSV do Receita Saúde** | Nenhum — os dados já estão no sistema | Alto: substitui digitar recibo a recibo no e-CAC | Mantida no MVP |
| **Previsão de imposto** | **Alto** — exige 4 dados que o sistema não tem | Alto, mas concentrado na hora certa | Mantida, com precisão opcional |

A complexidade não estava no código. Estava no **número de perguntas feitas ao usuário antes de
ele conseguir usar o sistema**.

**Decisão:** A estimativa fiscal funciona com o que o sistema já sabe — receita registrada menos
despesas dedutíveis — e **declara na tela o que ela não sabe**: *"estimativa considerando apenas
a renda registrada aqui"*. Os dados que refinam o cálculo (outras fontes de renda, INSS,
dependentes, pensão alimentícia) são **campos opcionais** numa área de configuração, nunca
barreira de entrada. A estimativa fica mais precisa conforme forem preenchidos.

**Consequências:**
- P-25 e P-26 deixam de ser decisões de arquitetura e viram campos opcionais.
- O rótulo passa a ter duas formas: sem os dados extras, avisa que só enxerga a renda daqui;
  com eles, some o aviso. O usuário entende a diferença sem ler manual.
- Nenhuma pergunta fiscal no onboarding.
- Não cortamos a previsão: ser pego de surpresa pelo imposto é uma das dores mais fortes do
  autônomo e um motivo real de compra. Também não inventamos precisão que não temos (ADR-010).
- **Princípio geral do projeto, extraído daqui:** quando uma feature exigir dados que o usuário
  não tem à mão, o padrão é **degradar com honestidade**, não bloquear nem chutar.

## ADR-013 — Saídas fiscais fora do MVP; o núcleo financeiro serve os dois regimes

**Status:** ✅ Aceita — Rodada 6
**Contexto:** O usuário levantou se o carnê-leão dentro do sistema não seria complexidade
desnecessária, sugerindo que uma API de nota fiscal compensaria mais. A premissa trazida era de
que existiria um teto legal de R$ 5 mil, acima do qual o psicólogo seria obrigado a ter CNPJ.

**Fatos verificados:**
- **Não existe limite legal.** Nenhuma regra obriga psicólogo a abrir CNPJ por faturamento. O
  que existe é **ponto de equilíbrio econômico**, em torno de **R$ 81 mil/ano (~R$ 6.700/mês)**.
  Caso concreto de fonte: a R$ 7 mil mensais, ~R$ 2.071 de carga como PF contra ~R$ 635 como PJ.
- Psicólogo **não pode ser MEI** (profissão regulamentada). PJ aqui é **ME no Simples Nacional**,
  entrando no **Anexo V (15,5%)** e só caindo para o **Anexo III (6%)** com **Fator R ≥ 28%**,
  o que exige folha ou pró-labore. Nem todo PJ paga 6%.
- Logo, o mercado **não se divide** entre "pequeno é PF, grande é PJ". A escolha de regime é
  estratégica e frequentemente movida por inércia.
- A NFS-e Nacional **tem API**, mas é tributo **municipal**, com o padrão em transição (a
  conversão de lotes de RPS por arquivo é descontinuada em **28/02/2026**). Integra-se via
  agregador (Focus NFe, TecnoSpeed, WebmaniaBR), que **cobra por nota emitida** — custo unitário
  recorrente, não apenas esforço de desenvolvimento.

**Correção de raciocínio registrada:** a exportação para o carnê-leão **não acrescenta** um passo
de trabalho, ela remove vários. O psicólogo PF é obrigado a emitir recibo no Receita Saúde a cada
pagamento recebido; com cobrança por sessão (ADR-002), 20 pacientes semanais geram ~80 recibos
por mês, hoje digitados um a um. O CSV troca 80 lançamentos por 1 importação. A diferença real
frente à NFS-e é outra: o carnê-leão automatiza ~90% (o psicólogo ainda entra no e-CAC), a NFS-e
automatiza 100%.

**Decisão:** **Carnê-leão e NFS-e ficam fora do MVP**, e a escolha entre elas não é feita agora.
Ambas são pontas de saída do mesmo cano. O que as alimenta — consultas, contas a receber,
pagamentos recebidos, despesas, líquido — é **idêntico e independe do regime**. Construído esse
núcleo, qualquer uma das duas pluga depois sem retrabalho.

**Cliente-alvo:** **PF e PJ**, sem exclusão de segmento.

**Consequências:**
- Nenhum trabalho jogado fora: ADR-008 (layout do CSV do Receita Saúde) e ADR-011 (catálogo de
  despesas) permanecem válidos como especificação pronta para quando a ponta for construída.
- ⚠️ **Consequência do cliente ser PF e PJ:** "previsão de impostos" **não é uma feature, são
  duas**. PF calcula por tabela progressiva do carnê-leão; PJ calcula por alíquota do Simples
  Nacional, com Anexo V ou III conforme o Fator R. Ver P-30.
- O **regime tributário** vira campo do perfil do psicólogo. Barato agora, caro depois.
- **Correção à documentação anterior:** estava registrado que a camada financeira do
  `hamilton-api` era integralmente inaproveitável. Falso no cenário PJ — `acessorios/webmania.py`
  é uma integração de NFS-e em funcionamento e passa a ser o único pedaço financeiro do original
  com valor de reuso.
- Decidir com clientes reais, não por dedução: conversar com **psicólogos autônomos do mercado**, que
  respondem quantos são PF e quantos são PJ hoje.

## ADR-014 — Atendimento infantil: responsável legal é entidade de primeira classe

**Status:** ✅ Aceita — Rodada 7
**Contexto:** Confirmado que haverá atendimento de público infantil. A dúvida original era
apenas o CPF do beneficiário exigido pelo CSV do Receita Saúde (ADR-008), mas a investigação
mostrou que o impacto é muito maior e recai sobre **prontuário e ética**, não sobre o fiscal.

**Fatos verificados:**
- **CPF de menor deixou de ser problema geral.** Desde **1º/01/2018** (Provimento nº 63 do CNJ),
  a inclusão do CPF na certidão de nascimento é obrigatória. Todo nascido a partir daí já tem
  CPF. **Resta uma janela:** nascidos antes de 2018 — hoje com 8 anos ou mais — podem não ter, e
  nesse caso o CPF precisa ser solicitado (é gratuito).
- **Autorização é obrigação ética.** O Código de Ética exige autorização de **ao menos um
  responsável legal** para atendimento não eventual de criança, adolescente ou interdito.
- **O tipo de guarda muda a regra.** Em guarda **unilateral**, é necessária a autorização de quem
  detém a guarda. Em guarda **compartilhada**, recomenda-se a de ambos.
- **Responsáveis legais têm direito de acesso** ao prontuário e a cópia dele, limitado às
  informações **estritamente necessárias** ao benefício da criança.
- Quando um responsável **sem a guarda** solicita informações, o detentor da guarda deve ser
  informado do repasse — feito assim, não configura quebra de sigilo.

**Decisão:** O modelo de paciente ganha três eixos distintos, hoje confundidos num só:

| Eixo | Quem é | Para quê |
|---|---|---|
| **Paciente** | quem é atendido | prontuário, consultas, CPF do beneficiário |
| **Pagador** | quem paga | cobrança e recibo (ADR-009) |
| **Responsável legal** | quem autoriza e responde | autorização de atendimento, direito de acesso |

Podem ser a mesma pessoa (adulto pagando a própria terapia), duas ou três pessoas distintas.

**Consequências:**
- `ResponsavelLegal` admite **mais de um por paciente**, com o **tipo de guarda** registrado.
- A **autorização de atendimento** vira registro com data e autor — é peça de defesa do
  psicólogo, exatamente como o prontuário (ADR-005).
- O direito de acesso do responsável é mais restrito que o do paciente adulto: **apenas o
  estritamente necessário**. Uma exportação que entregue o prontuário inteiro ao responsável
  pode configurar excesso. Ver P-32.
- Repasse de informação a responsável sem guarda exige **notificar** quem detém a guarda — ou
  seja, o sistema precisa de **registro de a quem se deu acesso, quando e do quê**.
- ⚠️ Adolescente tem expectativa de sigilo perante os próprios pais. O produto não pode assumir
  que "responsável vê tudo". Ver P-33.

## ADR-015 — Contrato terapêutico: guarda de documento, não geração nem assinatura

**Status:** ✅ Aceita — Rodada 8 (**revisa** a primeira versão desta ADR, da Rodada 7)

**O que mudou:** a Rodada 7 desenhou um app de contratos com geração de documento a partir de
modelo, marcadores e assinatura eletrônica via Autentique, portando o que o `hamilton-api` tem.
A Rodada 8 corrigiu o rumo: **o psicólogo escreve o próprio contrato, fora do sistema**. O
Hamilton oferece um **lugar para guardar** — para ele conferir que fez, buscar, alterar e apagar
quando precisar.

**Decisão:** `contratos` deixa de ser fluxo e vira **repositório**. Some do MVP: geração por
modelo, marcadores, máquina de estados de assinatura e integração com provedor externo.

**Consequências:**
- ✅ **P-35 morre.** Comparar Autentique com D4Sign/Clicksign/ZapSign deixa de ser necessário.
  Nenhum custo por documento entra na conta do produto.
- ✅ O trabalho de investigação do original não foi perdido — permanece registrado abaixo como
  **especificação pronta**, caso a assinatura eletrônica vire feature depois.
- ⚠️ **Tensão a resolver:** "alterar e apagar" colide com o princípio *contrato é histórico,
  nunca substituição*. A colisão só é aceitável porque o **original assinado é o papel**, fora do
  sistema — aqui é cópia de conferência. Se algum dia o Hamilton passar a ser a única via, apagar
  destrói prova. Ver P-38.
- Para menor de idade, a autorização dos pais continua **dentro do contrato** (ADR-014), agora
  como conteúdo do arquivo guardado, não como estado do sistema.
- O contrato guardado cai no armazenamento misto (ADR-019): é pequeno e jurídico, vai para o
  banco.


**Adendo — Rodada 9 (exclusão e alteração, decisão delegada a mim):**
- **Alterar cria versão nova**, nunca sobrescreve. Preserva a resposta a "qual condição valia
  naquele período?", que é o que se pergunta em conflito sobre valor ou falta.
- **Apagar move para lixeira**, não destrói. A exclusão definitiva existe, mas só de dentro da
  lixeira, com confirmação.
- O psicólogo tem o controle que pediu, sem conseguir destruir a própria defesa com um clique
  errado. Fecha P-38.

**Especificação preservada, para se a assinatura eletrônica voltar ao escopo:**
o `hamilton-api` tem em `principais/contratos/` uma integração com a **Autentique** já em
produção, cujo `LEIA-ME.md` documenta armadilhas caras de descobrir sozinho — entre elas que
`signatures[0]` é a conta dona do token e não o paciente (erro **silencioso**), que o
`short_link` volta nulo na criação, e a necessidade de idempotência para não gastar crédito a
cada reenvio. Junto com `acessorios/webmania.py` (ADR-013), é um dos dois pedaços do original com
valor real de reuso.

---

## ADR-016 — Todo prontuário nasce de uma consulta

**Status:** ✅ Aceita — Rodada 7
⚠️ **Corrigida pela ADR-022 (Rodada 10):** o gatilho é a consulta ficar **`REALIZADA`**, não ser cadastrada.

**Decisão:** Uma consulta realizada **cria automaticamente um prontuário pendente**. Não existe
prontuário órfão, sem consulta que o justifique.

**Consequências:**
- A consulta vira o gancho natural do lembrete "você ainda não escreveu este prontuário".
- `prontuarios` depende de `atendimentos`; nunca o contrário.
- O prontuário pendente é um estado legítimo e esperado, não um erro — é o que a Res. CFP
  001/2009 Art. 1º §2º ("permanentemente atualizado") transforma em pendência visível.

---

## ADR-017 — Dois tipos de lembrete, dois donos

**Status:** ✅ Aceita — Rodada 7
**Decisão:** Lembrete de **cobrança** pertence ao `financeiro`; lembrete de **atendimento**
pertence à `agenda`. Ambos entram no escopo. A tela pode reuni-los; a propriedade do dado não.

Um terceiro apareceu de graça na ADR-016: **prontuário pendente**, que pertence a `prontuarios`.

**Consequências:**
- Nenhum app precisa depender do outro para lembrar: cada um sabe o que está pendente no seu
  próprio domínio. `indicadores` reúne para exibir.
- A entrega (canal) é decisão separada da propriedade (ver P-36).
---

## ADR-018 — Lembretes: in-app e Google Agenda, sem agendador

> ⚠️ **Revisada em parte pela ADR-144 (2026-11-02):** os lembretes do dia a dia passam a existir **também por
> WhatsApp**, agendados por um cron externo — o que esta ADR tinha deixado de fora por causa do custo de agendador (I-05).

**Status:** ✅ Aceita — Rodada 8
**Decisão:** Os três tipos de lembrete (cobrança, atendimento e prontuário pendente — ADR-017)
são entregues por dois canais no MVP:

| Canal | Como funciona |
|---|---|
| **In-app** | A tela pergunta ao banco o que está pendente **no momento em que carrega**. Não existe tabela de lembretes nem registro pré-computado. |
| **Google Agenda** | O lembrete vira **evento na agenda que o psicólogo já usa**, e o alarme do celular dele faz o trabalho de notificação. |

**Consequências:**
- **Custo de infraestrutura zero, e o impeditivo I-05 desaparece do MVP**: sem canal que empurra,
  não há agendador, cron job nem background worker para pagar.
- Sem tabela de lembretes, não há estado para dessincronizar. O que está pendente é sempre
  derivado do dado real — cobrança em aberto, consulta futura, prontuário não escrito.
- WhatsApp fica registrado como o canal mais eficaz e o mais caro. Só entra depois de haver
  cliente usando para dizer se faz falta.
- ⚠️ Escrever evento na agenda do psicólogo exige **permissão de escrita** no Google, não só
  leitura. Ver P-39.

---

## ADR-019 — Armazenamento misto: banco para o jurídico, object storage para o pesado

**Status:** ✅ Aceita — Rodada 8
**Contexto:** O disco do Render é efêmero (I-04): o `MEDIA_ROOT` é apagado a cada deploy.

**Decisão:**

| Vai para | O quê | Por quê |
|---|---|---|
| **Postgres (bytes)** | Contrato guardado, PDF de prontuário, comprovante de despesa | Pequenos, raros e com valor de prova. Backup e isolamento (ADR-001) saem de graça. |
| **Object storage** | Áudio dos relatos | Grande (~1 MB/min), temporário e descartável depois do prontuário aprovado. Barato por GB e trivial de apagar. |

**Consequências:**
- 🔴 O isolamento entre psicólogos (ADR-001) **precisa valer também no object storage**. RLS não
  alcança bucket: exige chave por tenant e URLs assinadas de vida curta, nunca link público.
- Provedor ainda não escolhido (S3, Cloudflare R2, storage do Neon). R2 é candidato por não
  cobrar egresso.
- A retenção do áudio passa a ser política explícita, não efeito colateral de onde ele caiu.

## ADR-020 — Agenda: o Hamilton é a fonte da verdade, o Google é projeção

**Status:** ✅ Aceita — Rodada 9
**Contexto:** O usuário descreveu o comportamento desejado: o psicólogo cadastra data e horário
de atendimento de cada paciente, e todo dia de manhã recebe um alerta com os atendimentos do dia.
Alterações são feitas por ele mesmo e devem se refletir no aviso.

**Fato verificado:** o Google Agenda tem uma notificação nativa de **"Resumo diário"** (*Daily
agenda*), enviada por e-mail no início do dia (padrão 5h), ligada uma vez pelo psicólogo nas
configurações dele. Ou seja, o alerta matinal **já existe e é gratuito** — não precisamos
construí-lo nem pagar agendador para isso (I-05).

**Decisão:** Sincronização **de mão única**. O `Hamilton` é dono da consulta; o Google Agenda
recebe uma cópia.

| Direção | O quê | Por quê |
|---|---|---|
| **Hamilton → Google** (escrita) | Cada consulta cadastrada vira evento num calendário dedicado, *"Hamilton — Atendimentos"*, dentro da conta do psicólogo | O alarme do celular e o resumo diário passam a funcionar de graça |
| **Google → Hamilton** (leitura) | Compromissos já existentes na agenda dele | Atende o pedido original — "saber quais já estou realizando no mês" — e evita marcar em cima de outro compromisso |

**Por que o Hamilton é a fonte da verdade, e não o Google:** a consulta é a âncora do prontuário
(ADR-016) e da cobrança (ADR-002). Uma sessão que só existe no Google não gera prontuário
pendente nem conta a receber — sumiria do sistema inteiro. O calendário pode espelhar a consulta;
a consulta não pode viver no calendário.

**Por que mão única, e não sincronização nos dois sentidos:** sincronização bidirecional exige
resolver conflito quando os dois lados mudam entre uma sincronização e outra, e é uma das fontes
clássicas de bug caro e silencioso. Mão única não tem conflito porque não tem disputa.

**Consequências:**
- ⚠️ **Exige permissão de escrita** no OAuth do Google. O psicólogo vê "gerenciar seus
  calendários" em vez de "ver seus calendários" — passo em que parte das pessoas desiste. Por
  isso a permissão é pedida **quando ele ativar o recurso**, com a explicação na tela, e não no
  primeiro minuto do cadastro.
- **Calendário dedicado, nunca o pessoal dele.** Isola nossas escritas, ele pode ocultar com um
  clique, e o descarte no cancelamento (ADR-007) vira apagar um calendário só.
- Lembrete de cada atendimento é configurável **por evento** via API. O resumo matinal é
  configuração da conta dele: o sistema deve **ensinar a ligar**, não prometer o que não controla.
- 🔴 Se ele editar o evento direto no Google, a mudança **não volta** para o Hamilton, e os dois
  lados divergem em silêncio. O produto precisa dizer isso na cara, não escondê-lo. Ver P-42.
- O pedido "que já vai estar com a data alterada porque o próprio psicólogo já reorganizou" só se
  cumpre se ele reorganizar **no Hamilton**. Isso é mudança de hábito para quem hoje vive no
  Google Agenda, e é o principal risco de adoção deste módulo.

---

## ADR-021 — App `documentos`, com contrato sendo um dos tipos

**Status:** ✅ Aceita — Rodada 9
**Contexto:** São três necessidades com a mesma forma — arquivo ligado a um paciente, com tipo e
regra de quem vê:

| Origem | O quê |
|---|---|
| Pedido do usuário | Contrato terapêutico guardado para conferência (ADR-015) |
| Res. CFP 001/2009, Art. 2º, **inciso V** | Anexos de avaliação psicológica, em pasta de **acesso exclusivo do psicólogo** |
| Res. CFP 001/2009, Art. 2º, **inciso VI** | Cópias de documentos emitidos, com **data de emissão, finalidade e destinatário** |

**Decisão:** Um app `documentos`, dono de `Documento` (arquivo, tipo, vigência, visibilidade,
versões). `contrato` é um `tipo`, não um app.

**Consequências:**
- Upload, listagem, permissão, versionamento e retenção existem **uma vez**, não três.
- A regra de **acesso exclusivo do psicólogo** (inciso V) é modelada uma vez, no lugar onde todos
  os documentos vivem — e é a mesma peça que vai servir ao sigilo do adolescente (P-33).
- O inciso VI exige campos que o contrato não tem: finalidade e destinatário. São opcionais por
  tipo, não obrigatórios em todo documento.
- Fecha P-40. O total de apps volta a **dez**.

## ADR-022 — Consulta recorrente com exceção por ocorrência

**Status:** ✅ Aceita — Rodada 10
**Contexto:** O usuário descreveu como o atendimento clínico realmente funciona: quase sempre é
**fixo** (mesmo dia e horário toda semana), mas **vez ou outra remarca**. O sistema precisa
tratar o caso comum sem atrito e o caso excepcional sem gambiarra — e lembrete, prontuário e
cobrança precisam seguir a data que **de fato** valeu.

Este é o problema clássico de *recorrência com exceções*, o mesmo que o padrão iCalendar resolve
com regra de repetição mais sobrescrita por ocorrência. Modelar errado aqui contamina agenda,
prontuário e financeiro de uma vez só.

**Decisão — duas camadas:**

| Camada | O que é | Papel |
|---|---|---|
| **Recorrência** | A combinação fixa do paciente: "toda terça, 15h" | Não é atendimento. É a **regra** que gera atendimentos. |
| **Consulta** | Uma ocorrência concreta, com data e hora próprias | É o que existe de verdade: sincroniza com o Google, recebe prontuário e gera cobrança. |

As consultas são **materializadas** a partir da regra numa janela contínua à frente (ordem de
grandeza: 8 semanas), e **cada uma é editável isoladamente**. Remarcar uma terça para quinta
altera aquela consulta e **não toca na regra** — é exatamente a flexibilidade pedida.

**Correção à ADR-016:** estava escrito que "cadastrar consulta cria o prontuário pendente".
**Errado**, e a recorrência expõe o porquê: materializando 8 semanas à frente, o psicólogo
acordaria com 8 prontuários pendentes e 8 cobranças de sessões que ainda não aconteceram.

O gatilho correto é o **acontecimento**, não o agendamento. A consulta passa a ter estado:

| Estado | Significa | Dispara |
|---|---|---|
| `AGENDADA` | marcada, ainda não aconteceu | evento no Google, lembrete de atendimento |
| `REALIZADA` | aconteceu | **prontuário pendente** e, no modo por sessão, **conta a receber** |
| `FALTA` | paciente não veio | depende de `contabilizada` — ver ADR-023 |
| `CANCELADA` | desmarcada com antecedência | nada |

Isso também dá de graça o indicador "sessões previstas × realizadas" que o dashboard do Hamilton
original já calcula.

**Consequências:**
- `prontuarios` e `financeiro` dependem do **estado** da consulta, não da sua existência.
- A materialização precisa de uma janela: gerar tudo até o infinito é inviável, gerar de menos
  esvazia a agenda. Janela contínua, empurrada para frente conforme o tempo passa — e, sem
  agendador (ADR-018), ela avança **quando o psicólogo abre a agenda**, não por processo de fundo.
- Alterar a **regra** ("agora é quinta às 16h") precisa dizer a partir de quando vale, sem
  reescrever o passado. Ver P-45.
- Pausa de férias e feriado são ausências de ocorrência, não cancelamentos individuais um a um.

---

## Adendo à ADR-020 — Edição no Google volta por confirmação

**Status:** ✅ Aceita — Rodada 10
**Decisão:** Confirmada a opção **(a)**: o Hamilton **detecta** que o evento foi movido no Google
e oferece atualizar aqui também.

Isso reconcilia a mão única (ADR-020) com o pedido de que alterar **em qualquer um dos dois
lados** mantenha lembrete, prontuário e cobrança amarrados à data certa. O Google continua sem
poder criar consulta do nada — o que evitaria o bug silencioso da sincronização bidirecional —
mas **mover** uma consulta existente volta, com um toque de confirmação.

**Consequências:**
- A detecção acontece na leitura da agenda, que já é feita para evitar marcação sobreposta
  (ADR-020). Não custa chamada nova.
- Divergência nunca é resolvida em silêncio: quem decide é o psicólogo, não uma regra nossa
  de "quem escreveu por último ganha".
- Evento apagado no Google é caso à parte de evento movido, e não deve ser tratado como
  cancelamento automático da consulta.

## ADR-023 — Comparecimento e cobrança são eixos independentes

**Status:** ✅ Aceita — Rodada 11
**Contexto:** Pergunta do usuário: "tem a possibilidade do sistema se adaptar ao estilo do
psicólogo?" — uns cobram falta, outros não. A resposta dele apontou o mecanismo certo: os dois
checks do registro de consultas do Hamilton original, **realizada** e **contabilizada**. "As
consultas contabilizadas serão cobradas."

**Fato:** o `hamilton-api` já modela exatamente isso — `Consulta.is_realizado` e
`Consulta.is_cont`. São campos **independentes**, e é essa independência que carrega a regra.

**Decisão:** Separar o que **aconteceu** do que **se cobra**:

| Eixo | Campo | Responde | Dispara |
|---|---|---|---|
| **Comparecimento** | `estado` | A sessão aconteceu? | `REALIZADA` → **prontuário pendente** |
| **Cobrança** | `contabilizada` | Esta sessão entra na conta? | verdadeiro → **conta a receber** (modo por sessão) |

A combinação cobre todos os casos sem regra escondida:

| Situação | Estado | Contabilizada | Resultado |
|---|---|---|---|
| Sessão normal | `REALIZADA` | ✅ | Prontuário pendente + cobrança |
| Falta, e o psicólogo cobra falta | `FALTA` | ✅ | Só cobrança — sem prontuário, porque não houve sessão |
| Falta, e o psicólogo não cobra | `FALTA` | ❌ | Nada |
| Desmarcada a tempo | `CANCELADA` | ❌ | Nada |
| Sessão de cortesia / devolutiva | `REALIZADA` | ❌ | Prontuário pendente, sem cobrança |

**Como o sistema se adapta ao estilo:** o valor de `contabilizada` vem de um **padrão no perfil
do psicólogo** ("cobro falta: sim/não") e é **sobrescrevível em cada consulta**. Mesmo padrão já
adotado no vencimento da mensalidade (ADR-002): configura uma vez, ajusta na exceção.

**Consequências:**
- Fecha P-44 sem inventar regra: quem cobra falta marca a falta como contabilizada e a pendência
  aparece; quem não cobra, não marca.
- A última linha da tabela — sessão realizada e não cobrada — é caso real (devolutiva, cortesia,
  sessão de acolhimento gratuita) que um único campo de estado não conseguiria representar.
- **Prontuário nunca depende de cobrança**, e vice-versa. Falta não gera prontuário mesmo quando
  gera cobrança, porque não houve atendimento a registrar.

---

## Adendo à ADR-022 — Remarcação avulsa e o que falta modelar

**Status:** ✅ Aceita — Rodada 11

**Remarcação avulsa** (paciente das terças 14h que, numa semana específica, vem na segunda):
a consulta daquela semana é uma **linha concreta** com data e hora próprias. O psicólogo abre
aquela ocorrência, muda de terça 03/11 para segunda 02/11, e pronto — a **regra permanece
intocada** e a semana seguinte volta a ser terça, sozinha.

Para isso funcionar, a ocorrência precisa **lembrar que veio da regra e que foi alterada à mão**.
Sem essa marca, uma futura mudança na regra passaria por cima da remarcação e devolveria a
consulta para a terça, desfazendo em silêncio o que o psicólogo combinou com o paciente.

**Escolha de escopo confirmada:** só existem **"só esta"** e **"esta e as próximas"**. "Todas"
não é oferecida — reescreveria consultas passadas, que são registro histórico ligado a prontuário
e cobrança, não agenda.

**Lacuna encontrada — a consulta não tem hora.** No `hamilton-api`, `Consulta.dat_consulta` é um
campo de **data**, sem horário. Para o Individual isso não serve: escrever evento no Google
Agenda (ADR-020) exige início **e** fim. A consulta passa a ter **data, hora e duração**, com
duração padrão no perfil do psicólogo (a sessão de 50 minutos é a convenção). Divergência
deliberada em relação ao original.

**Férias e feriados:** adiados a pedido do usuário. Ver P-47.

## ADR-024 — Colisão de horário bloqueia a marcação

**Status:** ✅ Aceita — Rodada 12 (decisão do usuário, **contra** a recomendação registrada)
**Decisão:** Se a nova data e hora colidirem com outra consulta ou com compromisso lido da agenda
do Google, o sistema **não deixa salvar**.

**Recomendação que havia sido feita e não acatada:** avisar e permitir salvar, sob o argumento de
que o psicólogo é o único usuário da própria agenda e sabe mais do que o sistema sobre a própria
grade. Registrado aqui para que, se o bloqueio incomodar na prática, a alternativa esteja
documentada e não precise ser redescoberta.

**Consequências:**
- Fecha P-48.
- 🔴 **Caso real que vai bater no bloqueio: atendimento de casal ou família** — duas pessoas, um
  horário. Também o encaixe curto entre sessões. Ver P-50, que é mais amplo que a colisão.
- A checagem depende da agenda do Google ter sido lida recentemente. Compromisso criado no Google
  há dois minutos pode não estar visível, e o bloqueio não vê o que não leu.

---

## ADR-025 — Princípio: configura uma vez, ajusta na exceção

**Status:** ✅ Aceita — Rodada 12
**Contexto:** O mesmo padrão emergiu sozinho em quatro decisões independentes, o que o torna
princípio e não coincidência:

| Configuração | Padrão em | Sobrescrito em |
|---|---|---|
| Vencimento da mensalidade (ADR-002) | perfil do psicólogo | paciente |
| Cobrança de falta (ADR-023) | perfil do psicólogo | consulta |
| Duração da sessão | perfil do psicólogo | paciente |
| Modalidade de cobrança (ADR-002) | — | paciente |

**Decisão:** Toda preferência de comportamento tem **padrão no perfil do psicólogo** e é
**sobrescrevível no nível mais específico** em que faça sentido. Nunca se pergunta ao usuário,
a cada cadastro, algo que ele já respondeu uma vez.

**Consequências:**
- Casa com o requisito de simplicidade (ADR-004) e com a ADR-012: menos perguntas na frente do
  usuário, sem perder capacidade.
- O cadastro de paciente fica curto por padrão, com os ajustes finos escondidos atrás de
  "personalizar".
- Toda tela de cadastro precisa deixar visível **de onde veio** o valor herdado, ou o psicólogo
  não entende por que um campo já está preenchido.

**Duração da sessão:** padrão no perfil (convenção de 50 minutos), ajustável por paciente —
terapia infantil costuma ser mais curta, casal mais longa, avaliação psicológica bem mais.
Fecha P-49.

## ADR-026 — `Caso` como unidade de atendimento (casal, família, grupo)

**Status:** ✅ Aceita — Rodada 15 (proposta na Rodada 13, esclarecida e validada na 15)
**Contexto:** Confirmado que haverá atendimento de casal. Isso quebra a premissa silenciosa de
que **uma consulta pertence a um paciente**, herdada do `hamilton-api` (`Consulta.fk_paciente`).
A Res. CFP 001/2009, Art. 5º, III exige que, em atendimento de grupo não eventual, o psicólogo
mantenha **documentação individual de cada usuário**, além dos registros do atendimento.

**O problema com as saídas óbvias:**
- *Casal como um "paciente" de nome composto* — some a documentação individual exigida pelo CFP,
  e o CPF do beneficiário (ADR-008) fica impossível.
- *Consulta ligada a vários pacientes direto* — resolve a sessão, mas deixa sem dono o que é do
  **vínculo**: o valor acordado, a modalidade de cobrança, a recorrência e o contrato. Numa
  terapia de casal, o valor é do casal, não de cada um.

**Decisão proposta:** introduzir **`Caso`** — o vínculo terapêutico, que reúne de 1 a N pacientes.

| Pertence ao `Caso` | Pertence ao `Paciente` | Pertence à `Consulta` |
|---|---|---|
| Valor acordado e modalidade de cobrança (ADR-002) | Dados pessoais, CPF, endereço | Data, hora, duração, estado |
| Recorrência (ADR-022) | Responsável legal (ADR-014) | `contabilizada` (ADR-023) |
| Contrato (ADR-015) | **Prontuário** — um por paciente, por sessão | Conta a receber |
| Pagador (ADR-009) | | |

**Por que isso é melhor do que parece:** uma mesma pessoa pode ser paciente individual **e**
integrar um casal atendido pelo mesmo psicólogo. Sem `Caso`, esses dois vínculos colidem — mesmo
paciente, dois valores, duas recorrências, dois contratos. Com `Caso`, são dois vínculos
distintos da mesma pessoa, que é exatamente a realidade clínica.

**Custo, e como pagá-lo:** é um conceito a mais. A interface **não o expõe** no caso comum:
cadastrar um paciente cria, em silêncio, um caso de um. A palavra "caso" só aparece para quem
atende casal ou família.

**Consequências:**
- `Consulta` deixa de apontar para `Paciente` e passa a apontar para `Caso`. A presença é
  registrada por participante — num casal, um pode faltar e o outro não.
- **Um prontuário por paciente por sessão** (CFP Art. 5º, III). Numa sessão de casal, o
  psicólogo escreve dois — ou um relato que a IA divide. Ver P-53.
- O bloqueio de colisão (ADR-024) deixa de disparar no caso de casal: é **uma** consulta com dois
  participantes, não duas consultas no mesmo horário. O problema que motivou esta ADR se dissolve.
- Cobrança continua sendo uma por consulta, ligada ao pagador do caso — não uma por participante.
- ⚠️ Divergência estrutural em relação ao `hamilton-api`, que é rigidamente um-paciente-por-consulta.

**Esclarecimento — Rodada 15 (pergunta do usuário: a separação só existe quando for casal?):**

**Uma forma só no banco, duas formas na tela.**

| Camada | Individual | Casal |
|---|---|---|
| **Tela** | Nenhum campo a mais. A palavra "caso" não aparece em lugar nenhum. | Aparece a seleção de participantes. |
| **Banco** | O caso **existe**, com um participante, criado em silêncio. | O mesmo caso, com dois. |

**Por que a estrutura não pode ser opcional:**
1. **Conversão em produção.** Paciente individual de oito meses que passa a fazer terapia de
   casal é caso corriqueiro. Com a estrutura sempre presente, é criar um atendimento novo. Sem
   ela, é migração de dados com o sistema no ar, arriscando histórico de sessões e pagamentos.
2. **Dois caminhos em toda parte.** Estrutura opcional obrigaria cobrança, agenda, prontuário e
   relatórios a perguntarem "isto é caso ou paciente solto?", cada um com dois ramos. É
   exatamente assim que nasce o `views.py` de 5.639 linhas do original.

A complexidade fica onde é barata — no modelo — e não onde é cara: na frente do usuário.
Mesma lógica da ADR-025.

**A pessoa é única entre atendimentos.** Maria paciente individual e Maria integrante do casal
são **o mesmo cadastro**: mesmo CPF, mesmo endereço, mesmo histórico pessoal. O que se separa por
atendimento é o **prontuário**, porque a sessão individual e a sessão de casal são sessões
distintas.

---

## ADR-027 — Painel operacional e análise são telas diferentes

**Status:** ✅ Aceita — Rodada 13
**Contexto:** "Dashboard" vinha nomeando duas coisas com ritmos e propósitos distintos.

**Decisão:**

| Tela | Pergunta que responde | Ritmo | Formato |
|---|---|---|---|
| **Painel** | "O que eu preciso fazer?" | diário | pendências e ação; curto, sem rolagem |
| **Análise** | "Como eu estou indo?" | mensal ou eventual | tendência e comparação; pode ser denso |

**Conteúdo do painel** (decisão do usuário):
- Pacientes ativos, com último atendimento e dias sem atender (herdado do original)
- Resumo por paciente: sessões do mês e pendência de pagamento
- Pendências de ação: cobranças em aberto, **prontuários não escritos** (ADR-016)
- Três indicadores de cabeçalho: **receita líquida**, **ocupação da agenda**, **entradas × saídas**

**Conteúdo da análise:** as perguntas mais profundas, para quem quiser investigar.

**Consequências:**
- Se o painel ganhar gráfico decorativo, deixa de ser ferramenta de trabalho. Densidade é
  requisito, não gosto (ADR-004).
- `indicadores` (o app) serve as duas telas, mas com consultas diferentes: o painel lê o estado
  **agora**, a análise agrega **histórico**.
- **Princípio:** a análise usa apenas dado administrativo — sessões, valores, datas, desfechos.
  **Nunca conteúdo de prontuário.** Não se faz estatística com o que o paciente falou.

## ADR-028 — Atendimento coletivo: um relato, um prontuário por paciente

**Status:** ⚠️ **Revisada pela ADR-041 (Rodada 24)** — a IA não divide mais o relato. Passa a ser um relato gravado por participante.
**Contexto:** A Res. CFP 001/2009, Art. 5º, III exige documentação individual de cada usuário em
atendimento de grupo não eventual. Cumprir isso pedindo ao psicólogo que dite um relato por
participante devolveria justamente o trabalho que o produto existe para eliminar.

**Decisão:** O psicólogo grava **um relato** sobre a sessão. A IA gera **um prontuário por
paciente participante**, com o que é pertinente a cada um. Ele revisa e confirma cada um antes de
virar registro oficial (ADR-005, rascunho obrigatório).

**Consequências:**
- Cumpre a exigência do CFP sem custo humano adicional. É um dos usos em que a IA entrega valor
  que nenhuma automação simples entregaria.
- 🔴 **Risco clínico específico:** numa sessão de casal, o que um disse sobre o outro não pode
  migrar para o prontuário do outro sem critério. O prontuário de cada um é acessível a ele
  (Art. 5º, II) — e vazar a fala de um cônjuge para o prontuário do outro é falha grave. A
  instrução da IA precisa tratar isso explicitamente, e a revisão humana deixa de ser formalidade.
- O relato original é insumo único ligado à consulta; os prontuários gerados são N, ligados a
  cada paciente.

---

## Adendo à ADR-027 — Indicadores escolhidos

**Status:** ✅ Aceita — Rodada 14

**Painel** (diário, ação):
1. Receita líquida · 2. Ocupação da agenda · 3. Entradas × saídas de pacientes
— mais pacientes ativos com dias sem atender, resumo por paciente e pendências.

**Análise** (eventual, profundidade):

| Pergunta | De onde sai |
|---|---|
| **Quanto do meu faturamento depende de um paciente só?** | Pagamentos agrupados por caso, sobre o total. Revela risco de concentração que ninguém enxerga até o paciente sair. |
| **Em que momento as pessoas desistem?** | Contagem de sessões realizadas antes do desfecho de desistência. |
| **Quantas horas trabalho por semana, e quantas tenho disponíveis?** | Soma das durações das consultas `REALIZADAS` contra a grade de horários declarada. **Definição do usuário: trabalhar = só horário de atendimento.** |
| **Quantas sessões faço por mês?** | Consultas `REALIZADAS` no período. |

**Achado que barateia tudo:** **nenhum dos quatro exige campo novo.** Todos são derivados de dado
que as ADRs anteriores já mandam guardar. Em particular, "em que momento desistem" é **calculado**
(quantas sessões houve antes da desistência), e não perguntado — o original guarda um `momento`
grosseiro por escolha, e derivar dá resposta melhor sem trabalho para o usuário.

**Excluído deliberadamente:** "de onde vêm meus pacientes". Exigiria um campo de origem no
cadastro, e o usuário não o priorizou. ⚠️ É o único da lista **impossível de preencher
retroativamente** — daqui a um ano ninguém lembra como cada paciente chegou. Reabrir custa caro.

## ADR-029 — Horários disponíveis são declarados pelo psicólogo, ocupação é derivada

**Status:** ✅ Aceita — Rodada 16
**Contexto:** O indicador "quantas horas trabalho × quantas tenho disponíveis" precisa de um
denominador. O usuário definiu como consegui-lo: na área de horários, o psicólogo registra
**quais horários da semana ele ainda tem para atender**, adicionando e apagando quando quiser.
O `hamilton-api` já tem essa peça (`HorarioDisponivel`, com dia da semana, hora de início e fim,
e a tela `gerenciar_horarios.html`) — reuso direto.

**Decisão:** O psicólogo declara sua grade. Nenhuma pergunta de configuração barra o cadastro
(ADR-012): quem não declarar perde apenas esse indicador.

**Refinamento sobre o pedido — a manutenção é automática.** Registrar manualmente "quais horários
ainda tenho livres" tem um defeito conhecido: ao marcar um paciente na terça 15h, o psicólogo
teria de lembrar de apagar aquele horário da lista de livres. Ninguém lembra, e em duas semanas a
lista mente — e o indicador de ocupação mente junto.

Por isso a grade declarada é de **disponibilidade**, não de vagas remanescentes, e o sistema
**subtrai sozinho** o que já tem paciente:

| Vem de | O quê |
|---|---|
| Declarado pelo psicólogo | A grade: "atendo terça e quinta, das 14h às 20h" |
| Derivado pelo sistema | Quais faixas dessa grade já têm consulta recorrente — marcadas como ocupadas |
| Calculado | **Ocupação** = horas com atendimento ÷ horas da grade |

Ele continua adicionando e apagando à vontade, como pediu. O que ele **não** precisa fazer é
manutenção dupla.

**Consequências:**
- A tela de horários deixa de ser uma lista morta e vira o mapa da semana — mostra o que está
  ocupado, por quem, e o que sobrou. É a mesma tela que responde "tenho vaga para paciente novo?".
- "Horas trabalhadas" usa a definição do usuário: **só horário de atendimento**, somando as
  durações das consultas `REALIZADAS`.
- A grade declarada **não** bloqueia marcação fora dela. O bloqueio existente é só o de colisão
  (ADR-024); marcar um encaixe num sábado deve continuar possível.
- Fecha P-54. **`Caso` fica como nome também na interface** — decisão do usuário. Fecha P-55.

## ADR-030 — Regime tributário no perfil, e lembrete fiscal ciente do regime

**Status:** ✅ Aceita — Rodada 17
**Decisão:** O perfil do psicólogo guarda se ele atua como **PF** ou **PJ**, ao lado de CPF, CRP e
dados fiscais opcionais (ADR-012). Era consequência já prevista na ADR-013 e agora é requisito
explícito.

**O lembrete fiscal muda conforme o regime:**

| Regime | O que o sistema lembra |
|---|---|
| **PF** | "Emita o recibo no Receita Saúde" — obrigatório desde 01/2025 (ADR-008), um por pagamento recebido |
| **PJ** | "Emita a nota fiscal" |

⚠️ **Ressalva importante ao pedido do usuário.** Foi dito que o sistema "ajuda mais quem é PJ
porque tem a API de nota fiscal". **A API de NFS-e está fora do MVP** por decisão do próprio
usuário na ADR-013, junto com o carnê-leão. O que entra aqui é apenas o **lembrete** — que é
barato, não depende de integração nenhuma e serve aos dois regimes igualmente. Quando a
integração de NFS-e for construída, o lembrete do PJ vira ação de um clique; até lá, os dois
regimes recebem aviso e emitem por fora.

Registrado para que a diferença entre *lembrar* e *emitir* não se perca.

---

## ADR-031 — Recorrência quinzenal e outras periodicidades

**Status:** ⚠️ **Revisada pela ADR-053 (Rodada 30)** — não existe sessão mensal; as frequências são semanal, quinzenal ou avulso.

**Status original:** ✅ Aceita — Rodada 17
**Contexto:** Verificação levantada pelo usuário: o sistema precisa distinguir atendimento
**semanal** de **quinzenal**.

**Decisão:** A regra de recorrência (ADR-022) carrega **periodicidade**, não apenas dia e hora:
semanal, quinzenal e mensal. A materialização das consultas respeita o intervalo.

**Consequências:**
- Quinzenal exige uma **âncora** — a data da primeira ocorrência —, porque "quinzenal" sozinho
  não diz quais semanas. Sem âncora, o sistema não sabe se é a semana par ou a ímpar.
- Afeta a **ocupação** (ADR-029): um horário quinzenal ocupa metade de uma faixa semanal, e
  tratá-lo como semanal faria a agenda parecer mais cheia do que está.
- Afeta a **previsão de receita**: paciente quinzenal a R$ 200 rende R$ 400 no mês, não R$ 800.
  O Hamilton original não tem esse conceito, então a conta dele erraria.
- Semanal permanece o padrão, por ser o caso dominante.

---

## ADR-032 — IA de documentos psicológicos, pela Resolução CFP 06/2019

**Status:** ✅ Aceita — Rodada 17
**Contexto:** Pedido do usuário: uma IA na aba de documentos que produza documentos conforme as
normas do CRP, com modelos de **todos** os documentos que um psicólogo pode emitir, para ele não
precisar caçar como se faz nem montar do zero.

**Fato levantado — a norma é a Resolução CFP nº 06/2019**, que define **seis** modalidades, cada
uma com estrutura obrigatória:

| Documento | Estrutura obrigatória | Regra que a IA **não pode** violar |
|---|---|---|
| **Declaração** | Título · nome · finalidade · local, dias, horários e duração do acompanhamento · encerramento com local, data, carimbo, CRP e assinatura | 🚫 **Vedado registrar sintomas, situações ou estados psicológicos** (Art. 9º, §1º) |
| **Atestado Psicológico** | Título · nome · solicitante · finalidade · descrição das condições psicológicas | Resulta de **avaliação psicológica**. Texto corrido **sem parágrafos**, para evitar adulteração; se houver, preencher com traços (Art. 10, §5º) |
| **Relatório Psicológico** | **5 itens**: Identificação · Descrição da demanda · Procedimento · Análise · Conclusão | — |
| **Relatório Multiprofissional** | Estrutura própria, com equipe | Fora do escopo individual — ver P-58 |
| **Laudo Psicológico** | **6 itens**: Identificação · Descrição da demanda · Procedimento · Análise · Conclusão · **Referências** | Citação de referências é **obrigatória**. É resultado de processo de avaliação psicológica |
| **Parecer Psicológico** | **5 itens**: Identificação · Descrição da demanda · Análise · Conclusão · **Referências** | Exige do autor **titulação que comprove conhecimento específico** no assunto |

**Art. 17 — prazo de validade do conteúdo** deve constar no **último parágrafo**, e se aplica a
Atestado, Laudo e Relatório.

**Decisão:** A IA de documentos é feature do app `documentos`, distinta da IA de prontuário
(ADR-006). São pipelines diferentes: prontuário **transforma um relato**; documento **preenche
uma estrutura normativa** a partir de dados do sistema mais entrada do psicólogo.

**Consequências:**
- Vale a ADR-005: **rascunho obrigatório com revisão e confirmação**. Documento que sai errado
  não é bug de tela — é o psicólogo respondendo processo no CRP com o nome dele no papel.
- As vedações são **restrições de geração**, não sugestões. Uma declaração que mencione sintoma
  viola a resolução, e a instrução da IA precisa impedir isso estruturalmente.
- Atestado, Laudo e Parecer pressupõem coisas que o sistema não tem: avaliação psicológica
  realizada, referências bibliográficas, titulação. A IA **não pode inventá-las**.
- 🔴 Os Conselhos Regionais podem exigir, em até **cinco anos**, a fundamentação técnico-científica
  de um atestado (Art. 10, §4º). O documento gerado precisa ficar amarrado ao registro que o
  fundamenta.
- Priorização sugerida: **Declaração** primeiro — é a mais simples, a mais pedida no dia a dia
  ("preciso de um documento comprovando que faço terapia") e a de menor risco.

---

## ADR-033 — Diretrizes do CRP consultáveis dentro do sistema

**Status:** ✅ Aceita — Rodada 17
**Decisão:** A aba de documentos oferece as diretrizes do CFP sobre documentos escritos, para
consulta na íntegra por quem quiser conferir.

**Consequências:**
- ⚠️ **Manter texto normativo dentro do produto cria dever de atualização.** A Res. 06/2019
  revogou a 07/2003; o CFP publicou **Manual Orientativo em novembro de 2025**. Norma exibida
  desatualizada é pior que norma ausente, porque parece autoridade.
- Direito autoral: atos oficiais não são protegidos (Lei 9.610/98, Art. 8º, IV), então reproduzir
  o texto da resolução é lícito. **Manuais e cartilhas do CFP são outra coisa** — para esses,
  o caminho seguro é link para a fonte oficial, não cópia.
- Recomendação: **exibir a resolução e linkar o manual**, com data da versão visível.

## ADR-034 — Escopo dos documentos e acesso da IA ao material clínico

**Status:** ✅ Aceita — Rodada 18 (decisão delegada a mim pelo usuário)

### 1. A IA de documentos tem acesso **por tipo**, nunca acesso geral

| Documento | O que a IA recebe |
|---|---|
| **Declaração** | Apenas nome, datas, horários e duração do acompanhamento. **Não vê o prontuário.** |
| **Relatório Psicológico** | Material clínico do caso |
| **Atestado / Laudo / Parecer** | Material clínico mais a avaliação psicológica que os fundamenta |

**Por que estrutural e não por instrução:** a Declaração é **proibida** de conter sintomas ou
estados psicológicos (Res. 06/2019, Art. 9º, §1º). Se a IA tiver o prontuário à mão e apenas for
instruída a não usá-lo, um dia ela usa — e o resultado é documento em desacordo com a resolução,
assinado pelo psicólogo. Não entregar o dado é a única garantia que não depende de comportamento.

### 2. Avaliação psicológica é módulo próprio, depois do MVP

Tem norma própria (Res. CFP 31/2022), SATEPSI, instrumentos com validade e fluxo de aplicação.
**Consequência assumida:** **Atestado e Laudo saem do MVP junto com ela**, porque ambos
"resultam de um processo de avaliação psicológica" e o CRP pode exigir a fundamentação em até
cinco anos (Art. 10, §4º). Oferecer geração de documento cuja fundamentação o sistema não sabe
registrar seria expor o psicólogo, não ajudá-lo.

### 3. Escopo final dos documentos

| Documento | Quando | Por quê |
|---|---|---|
| **Declaração** | ✅ MVP | A mais pedida no dia a dia, a mais simples e a de menor risco |
| **Relatório Psicológico** | ✅ MVP | Comum quando escola, outro profissional ou o Judiciário pede |
| **Atestado Psicológico** | ⏸️ Com o módulo de avaliação | Exige diagnóstico fundamentado |
| **Laudo Psicológico** | ⏸️ Com o módulo de avaliação | É o produto da avaliação; exige referências |
| **Parecer Psicológico** | ⏸️ Baixa prioridade | Documento de especialista; exige titulação comprovada no assunto |
| **Relatório Multiprofissional** | ❌ Fora | Pressupõe equipe. Não faz sentido em produto para quem trabalha sozinho |

Fecha P-57, P-58 e P-59. P-56 vira módulo futuro.

## ADR-035 — Registro de pagamento: herda a tela do original, ganha a baixa

**Status:** ✅ Aceita — Rodada 19 (decisão delegada a mim nas duas questões)
**Contexto:** O usuário confirmou que gosta das informações pedidas no registro de pagamentos do
Hamilton original. Levantamento do `PagamentoForm` e da listagem: o formulário pede **terapeuta,
paciente, nome de quem pagou, valor, data do pagamento e observação**; a lista mostra data,
paciente, quem pagou, terapeuta, valor e origem, com busca, filtro por mês e ordenação.

**Mapeamento para o Individual:**

| Campo do original | Destino |
|---|---|
| `fk_terapeuta` | **Removido.** Há um psicólogo só; o campo é ruído em toda tela |
| `fk_paciente` | Mantido; por baixo aponta para o **caso** (ADR-026) |
| `nome` (quem pagou) | Mantido, porém **preenchido a partir do Pagador** (ADR-009) em vez de digitado à mão a cada registro |
| `vlr_pago` | Mantido |
| `dat_pagamento` | Mantido. É o campo mais importante do fiscal — o regime é de **caixa** |
| `observacao` | Mantido |
| Origem (Stripe / manual) | Substituído por **forma de pagamento** |

Busca, filtro por mês e ordenação da listagem são portados como estão.

### 1. O pagamento dá baixa numa cobrança, com parcial permitida

No original o pagamento é **solto**: registra-se que entraram R$ 200 do Fulano e pronto. Isso
funciona lá porque não existe conta a receber. Aqui existe (ADR-002), e sem amarrar o pagamento à
cobrança o sistema nunca saberia se aqueles R$ 200 quitaram a sessão de setembro ou a de agosto
que estava atrasada — e a tela de pendências passaria a mentir.

**Baixa parcial é permitida:** paciente que deve R$ 200 e paga R$ 150 deixa saldo de R$ 50, que
continua aparecendo como devido. É o comportamento que o psicólogo espera, e o único que mantém
o lembrete de cobrança (ADR-017) correto.

### 2. Forma de pagamento, opcional

PIX, dinheiro, transferência, cartão. No original o campo "origem" existia só para separar Stripe
de manual; aqui todo pagamento do paciente é manual, então o campo é reaproveitado com outra
função: conferência de extrato e separação entre o que passou pela conta bancária e o que foi em
espécie — distinção que importa na prestação de contas ao contador.

**Opcional por decisão:** campo obrigatório que ninguém quer preencher vira lixo digitado no
automático, o que é pior do que campo vazio.

**Consequências:**
- O pagamento passa a ter dois vínculos: a **cobrança** que ele quita e o **pagador** que o fez.
- Pagamento sem cobrança correspondente (adiantamento, pacote pago à frente) é caso a tratar.
  Ver P-61.
- O bug A-02 do original (soma × último pagamento do mês) fica impossível por construção: o saldo
  é sempre devido menos baixas, sobre registros.

## ADR-036 — Assinatura: cartão e PIX Automático, sem teste gratuito

> ⚠️ **Revogada em parte pela ADR-094:** passou a existir teste grátis de 7 dias, sem dado de pagamento. Os meios
> aceitos (cartão e PIX Automático, sem boleto) continuam valendo.

**Status:** ✅ Aceita — Rodada 20

**Meios aceitos: cartão de crédito e PIX Automático.** Ambos cobram sozinhos. Boleto fica de
fora: exigiria alguém lembrar de pagar todo mês, o que transformaria inadimplência de exceção em
rotina e nos daria o custo permanente de perseguir pagamento.

**Sem teste gratuito.** O psicólogo paga antes de usar.

**Consequências:**
- ✅ **Some o problema da conta abandonada com prontuário dentro.** Sem trial, não existe base de
  gente que testou, guardou dado clínico e sumiu — e com ela some toda a regra de retenção e
  descarte que essas contas exigiriam. É a maior simplificação desta rodada.
- ⚠️ **Barreira de entrada alta.** O público é psicólogo autônomo, que costuma desconfiar de
  software e não tem hábito de assinar o que não experimentou. Sem trial, a conversão depende
  inteiramente de confiança prévia — o que empurra o peso para demonstração, indicação e prova
  social. Ver P-62.
- O acesso é liberado no primeiro pagamento. **No cartão, isso significa `PAYMENT_CONFIRMED`, não
  `PAYMENT_RECEIVED`** (I-06), sob pena de o assinante ficar um mês bloqueado depois de pagar.
- `assinaturas` continua sem tocar dado clínico: sabe se a conta está ativa, não o que há dentro.

---

## ADR-037 — Exportação no cancelamento vai por link autenticado, nunca por anexo de e-mail

**Status:** ✅ Aceita — Rodada 20
**Contexto:** O usuário propôs que, ao cancelar, o sistema **envie por e-mail todos os prontuários
de todos os pacientes**. A intenção está correta e é a mesma da ADR-007 — entregar tudo de forma
ativa, sem o psicólogo precisar pedir. O **canal**, porém, não serve.

**Por que anexo de e-mail não pode ser o meio:**

| Problema | Consequência |
|---|---|
| E-mail não é canal seguro | Trafega entre servidores sem garantia de criptografia. Estaríamos **nós** transmitindo dado sensível de saúde (LGPD art. 11) por canal inadequado |
| Fica na caixa para sempre | O prontuário de dezenas de pacientes passa a residir no Gmail ou Outlook do psicólogo, fora de qualquer controle nosso ou dele |
| Endereço errado ou comprometido | Um e-mail digitado errado entrega prontuário de dezenas de pessoas a um estranho. Não há como recolher |
| Limite de anexo | Histórico completo de uma clínica ultrapassa com folga os 25 MB do Gmail. O envio falharia justamente para os clientes mais antigos — os que têm mais a perder |
| E-mail desatualizado | Quem cancela às vezes já trocou de e-mail, e ninguém descobre até ser tarde |

**Decisão:** O e-mail vai, mas **sem conteúdo clínico**. Ele carrega apenas o aviso e um **link de
download autenticado**, de validade curta, que exige o psicólogo entrar na conta dele. O pacote é
gerado automaticamente no ato do cancelamento (ADR-007) e fica disponível durante a carência.

**Consequências:**
- Preserva inteiramente a intenção do pedido: ele não precisa lembrar de exportar, o sistema
  entrega. Só que entrega com porta trancada.
- Se o e-mail vazar, vaza um link que sem a senha não abre nada.
- O aviso é **repetido** durante a carência, não enviado uma vez só.
- O download precisa ficar registrado na trilha de auditoria: quando foi baixado, e se não foi.

## ADR-038 — Ciclo de vida da conta: um mecanismo, dois gatilhos

**Status:** ✅ Aceita — Rodada 21
**Contexto:** Duas decisões desta rodada convergiram no mesmo mecanismo. Para **inadimplência**, o
usuário escolheu modo somente-leitura. Para **cancelamento**, propôs manter a conta em leitura
por um mês, com notificação intensa explicando os riscos legais de não baixar os prontuários.
São o mesmo comportamento, acionado por motivos diferentes.

**Decisão — uma máquina de estados só:**

| Estado | Como se chega | O que o psicólogo pode fazer |
|---|---|---|
| `ATIVA` | Pagamento confirmado | Tudo |
| `TOLERANCIA` | Pagamento falhou — **~7 dias** | Tudo. Serve só para absorver cartão recusado por bobagem |
| `SOMENTE_LEITURA` | Fim da tolerância, **ou cancelamento** — **30 dias** | Lê e baixa tudo. Não cria consulta, prontuário nem cobrança |
| `ARQUIVADA` | Fim dos 30 dias — **mais 60** | Só o pacote de exportação, por link autenticado (ADR-037) |
| `DESCARTADA` | Fim dos 90 dias totais | Nada. Apagado de verdade, backups incluídos |

**Por que 30 dias de leitura e não só o pacote:** em leitura ele navega, confere e baixa **o que
quiser, na ordem que quiser** — um pacote único obriga a aceitar tudo de uma vez e não deixa
conferir se veio completo. É melhor do que o que estava na ADR-007.

**Por que a carência total continua longa:** do outro lado dela, dado clínico é apagado **para
sempre**, e o psicólogo tem obrigação legal de guardá-lo por cinco anos (ADR-005). Quem cancela às
vezes está em crise — doença, esgotamento, mudança de carreira — e pode passar um mês sem abrir
e-mail. Errar para o lado curto aqui é irreversível; errar para o longo custa armazenamento de
texto e PDF, com o áudio já descartado (ADR-019).

**Notificação intensa, e por que ela se justifica:** aviso repetido durante os 90 dias, dizendo o
que acontece e **por quê** — que o CFP obriga a guarda por cinco anos e que, sem esses arquivos,
ele fica sem a própria defesa. Insistência assim normalmente seria abusiva; aqui é o contrário,
porque o silêncio é que causaria o dano.

**Consequências:**
- Um mecanismo, duas portas de entrada. Menos código e menos chance de os dois caminhos
  divergirem com o tempo.
- Inadimplente que regulariza volta para `ATIVA` sem perder nada — o dado nunca saiu do lugar.
- 🔴 **E se o e-mail não chegar?** Endereço trocado ou caixa cheia fazem o aviso falhar em
  silêncio, e o descarte acontece com o psicólogo sem saber. Ver P-64.
- O descarte precisa ser real e auditável, sob pena de a promessa ser falsa (ADR-007).

## ADR-039 — O sistema não se comunica com pacientes. Nunca.

> ⚠️ **Revogada em parte pela ADR-081:** existe uma tela pública que **recebe** o cadastro do paciente por link de
> uso único. Nada sai do sistema para ele — o resto desta ADR continua valendo inteiro.

> ⚠️ **Revogada em parte pela ADR-144 (2026-11-02):** o sistema passa a **enviar** lembretes ao paciente por WhatsApp
> e a **receber** a resposta Sim/Não (por botão), **com consentimento registrado** e **sem conteúdo clínico**. O
> paciente continua **sem login e sem portal**; o restante desta ADR segue valendo.

**Status:** ✅ Aceita — Rodada 22
**Contexto:** Discutia-se como o sistema entregaria prontuário ou documento ao paciente ou ao
responsável legal, e como limitar isso ao "estritamente necessário". O usuário cortou a premissa:
**não é papel do sistema enviar nada a paciente ou responsável.** O psicólogo baixa o documento e
decide, por fora, se envia e como envia. A responsabilidade é inteiramente dele.

**Decisão:** O Hamilton **não tem superfície voltada ao paciente**. Sem portal do paciente, sem
login do paciente, sem envio automático, sem link compartilhável de prontuário ou documento. O
único destinatário de qualquer coisa que sai do sistema é **o próprio psicólogo**.

**Consequências — e são grandes:**
- ✅ **P-11, P-32 e P-33 desaparecem.** Direito de acesso do paciente, limite do acesso do
  responsável e sigilo do adolescente deixam de ser problema de arquitetura. Continuam sendo
  obrigações éticas **do psicólogo**, exercidas fora do sistema, onde sempre estiveram. As
  histórias R-11, R-12 e R-13 saem do escopo.
- ✅ **A superfície de ataque cai drasticamente.** Não existe rota autenticável por terceiro, nem
  link público, nem fluxo de compartilhamento — as três origens mais comuns de vazamento em
  sistema de saúde. O isolamento da ADR-001 passa a ter só uma porta para defender.
- ✅ Nenhum fluxo de consentimento de envio, nenhuma decisão automática sobre o que um pai pode
  ver. O sistema não toma decisão clínica no lugar de quem é responsável por ela.
- ⚠️ **Reforça a importância da ADR-038.** Se o sistema nunca envia, o modo somente-leitura de 30
  dias no cancelamento é a **única** via pela qual o conteúdo sai daqui. Ela não pode falhar.
- ⚠️ O psicólogo provavelmente enviará por WhatsApp ou e-mail, que não são canais seguros. Está
  fora do nosso alcance e da nossa responsabilidade — mas é oportunidade futura de ajudá-lo, por
  exemplo exportando em formato protegido por senha. Não entra no MVP.

**Princípio derivado:** *o Hamilton é ferramenta de trabalho do psicólogo, não canal de
relacionamento com o paciente.* Toda feature futura que proponha falar com o paciente — lembrete
de sessão por WhatsApp, confirmação de presença, portal de agendamento — colide com esta ADR e
precisa revogá-la explicitamente antes de existir.

## ADR-040 — Três pendências menores, resolvidas por recomendação

**Status:** ✅ Aceita — Rodada 23 (decididas por mim, sujeitas a objeção)

### P-29 — Comprovante de despesa entra no MVP

A Receita só aceita despesa dedutível **comprovada**. Sem anexo, a marca de dedutibilidade
(ADR-011) é uma promessa que o psicólogo não consegue cumprir quando for questionado — e ele
descobre isso justamente na fiscalização.

**Decisão:** anexo **opcional** por despesa, guardado em bytes no Postgres (ADR-019 — comprovante
é pequeno e tem valor de prova). Opcional porque despesa não dedutível não precisa de comprovante,
e obrigar geraria upload de qualquer coisa só para passar da tela.

### P-34 — Paciente sem CPF: avisar, nunca bloquear

Nascidos antes de 01/2018 podem não ter CPF (ADR-014). É uma janela estreita e real.

**Decisão:** o cadastro **aceita** paciente sem CPF, com aviso explicando que ele será necessário
para emitir recibo, e que é gratuito solicitar. Bloquear o cadastro puniria o psicólogo por um
dado que não é dele e que ele consegue depois. Degradar com honestidade (ADR-012).

### P-61 — Pagamento adiantado vira crédito do caso

Adiantamento, pacote pago à frente e dinheiro recebido antes da sessão são casos reais.

**Decisão:** o pagamento pode ser registrado **sem cobrança correspondente** e fica como
**crédito do caso**, que **quita automaticamente** as próximas cobranças conforme elas nascem.

**Por que crédito e não pagamento solto:** solto, o valor sumiria da conta de "quem me deve" e o
paciente apareceria devendo algo que já pagou. Como crédito, o saldo é visível dos dois lados —
quanto ele tem a favor e quanto ainda deve. Também é o que faz a modalidade `POR_SESSAO` (ADR-002)
funcionar com quem paga um pacote de dez sessões adiantado.

## ADR-041 — Um relato por prontuário (revisa a ADR-028)

**Status:** ✅ Aceita — Rodada 24. **Revisa a ADR-028.**
**Contexto:** A ADR-028 decidiu "um relato, um prontuário por participante" — a IA dividiria o
relato de casal. Isso trouxe o risco P-53: a fala de um cônjuge migrar para o prontuário do outro,
que tem direito de lê-lo. A tentativa de mitigar era instruir a IA e reforçar a revisão humana.

O usuário propôs a saída melhor: **um áudio para cada prontuário**.

**Decisão:** `Relato` passa a ser **1:1 com `Prontuario`**. Em sessão de casal, o psicólogo grava
um relato por participante.

**Por que isto é superior:**
- **Elimina o risco em vez de mitigá-lo.** A IA nunca tem material dos dois em mãos, então não
  existe o que vazar. É o princípio 5 do produto: restrição estrutural vence instrução. Confiar
  no modelo para julgar o que é sensível seria delegar juízo clínico a software.
- **Some a lógica de divisão**, a revisão lado a lado e toda a instrução de atribuição. Menos
  código, e menos código no lugar mais perigoso do sistema.
- O modelo fica simples: um relato, um prontuário, um paciente.

**Custo assumido:** o psicólogo dita duas vezes numa sessão de casal, e parte do conteúdo — o
processo do casal — se repete. É trabalho a mais, contra o objetivo do produto. Aceitável porque
casal é minoria da prática clínica típica, e porque o segundo relato tende a ser curto: ele acabou
de organizar o pensamento no primeiro.

**Consequências:**
- **P-53 morre.** Não é mais mitigado: deixa de existir.
- A história R-06 muda de "a IA divide" para "um relato por participante".
- Se um dia a repetição incomodar na prática, a alternativa registrada é ditar em blocos rotulados
  ("sobre a Maria… sobre o João…") — mas ela reintroduz o risco e não deve ser adotada sem motivo
  forte.

---

## ADR-042 — O áudio é apagado; a transcrição fica

**Status:** ✅ Aceita — Rodada 24
**Correção de redação (Rodada 25):** a versão original desta ADR descreveu só o caminho do áudio,
dando a impressão de que gravar seria a única entrada. **Não é.** Continuam valendo as duas portas
da ADR-006: **áudio ditado** e **texto escrito**. O texto **não passa por transcrição** — entra
direto na geração. A transcrição existe apenas no caminho do áudio.

**Decisão do usuário:** no caminho do áudio, o fluxo é **áudio gravado → texto transcrito → IA produz o prontuário nos
moldes do CFP**. O áudio é descartado; **a transcrição permanece**, ligada ao prontuário.

**O que isso resolve:** responde "o psicólogo escreveu isso, ou a máquina escreveu por ele?" — a
pergunta que aparece se o CRP questionar um registro. Com a transcrição guardada, existe prova de
que o conteúdo partiu dele, e não de invenção do modelo. Reforça diretamente a ADR-005, que trata
o prontuário como meio de defesa.

**O que isso custa, e precisa estar claro:** a transcrição é **conteúdo clínico bruto, não
revisado**. Pode conter erro de transcrição — nome de medicamento trocado é o caso clássico — e
pode conter o que o psicólogo deliberadamente **não** levou ao prontuário. Guardá-la é uma segunda
cópia de material sensível.

**Guardas que tornam isso aceitável:**
1. A transcrição é **insumo**, nunca documento. O registro oficial é o prontuário confirmado.
2. Vive sob a mesma proteção do prontuário: mesmo isolamento, mesma trilha de auditoria, mesma
   exportação e mesmo descarte (ADR-038).
3. O áudio é apagado **assim que a transcrição existe** — não espera a confirmação do prontuário,
   porque a transcrição já permite refazer a geração.

---

## ADR-043 — Aviso de descarte por WhatsApp, e o relógio que congela

> ➕ **Estendida pela ADR-144 (2026-11-02):** o WhatsApp passa a levar mais que o aviso de descarte (lembretes de
> sessão e de pagamento ao paciente, e avisos ao psicólogo), mantendo o princípio desta ADR — **nada clínico pela
> Meta**. Ao psicólogo, no máximo **primeiro nome** + "compromisso" (mitigação); ao paciente, só o que já é dele e
> com consentimento.

**Status:** ✅ Aceita — Rodada 24
**Decisão do usuário:** o aviso do descarte pode e deve ser feito **intensamente por WhatsApp**.

**Por que aqui faz sentido, tendo sido recusado na ADR-018:** lá o WhatsApp foi descartado para
lembretes do dia a dia, por custo por mensagem e volume alto. Aqui o volume é **mínimo** — só
contas canceladas ou inadimplentes — e o que está em jogo é dado clínico apagado para sempre. O
custo por conversa some diante disso.

**Vantagem que não é óbvia:** o WhatsApp devolve **confirmação de entrega e de leitura**. É
justamente a prova que o item seguinte exige, e que o e-mail não dá com confiabilidade.

**Decisão complementar — o relógio do descarte só corre com prova de aviso:** se não houver
entrega confirmada em nenhum canal, nem acesso do psicólogo à conta no período, o prazo
**congela** em vez de correr, e a conta fica pendente de revisão manual. Apagar em silêncio o que
alguém precisava e não sabia que ia perder é o pior desfecho possível; guardar demais custa
armazenamento.

**Consequências:**
- Reintroduz dependência de **Meta Cloud API** e de provedor, com template aprovado previamente.
  Volume baixo, mas é integração a construir.
- O perfil do psicólogo passa a precisar de **telefone**, hoje não previsto.
- Canais em camadas: **in-app** (ele ainda entra em modo leitura), **e-mail** (com link
  autenticado, ADR-037) e **WhatsApp**. Nenhum sozinho é suficiente.
- ⚠️ O WhatsApp **nunca** carrega conteúdo clínico — vale a mesma regra da ADR-037. Só aviso e
  instrução de entrar na conta.
- Fecha P-64.

## ADR-044 — Perfil do psicólogo e o CRP como porta de entrada

**Status:** ✅ Aceita — Rodada 25

### Campos do perfil

| Campo | Obrigatório | Observação |
|---|---|---|
| Nome completo | ✅ | Vai impresso em todo documento emitido (Res. CFP 06/2019) |
| CPF | ✅ | Exigido na escrituração do Receita Saúde (ADR-008) |
| **CRP** | ✅ **Obrigatório para se cadastrar** | Ver abaixo |
| Telefone | ✅ | Necessário para o aviso de descarte por WhatsApp (ADR-043) |
| E-mail | ✅ | Login e avisos |
| Regime: PF ou PJ | ✅ | Muda o lembrete fiscal (ADR-030) |
| CNPJ | ✅ **se PJ** | |

### Sem CRP, não há cadastro

**Decisão:** o CRP é condição de entrada. Quem não tem registro ativo não pode criar conta.

**Por que isso é coerente com o produto:** o CRP aparece impresso em **todo** documento que o
sistema gera — declaração, relatório, prontuário. Um cadastro sem CRP produziria documento
inválido desde o primeiro dia. E o produto inteiro é construído em torno de obrigações que só
existem para quem tem registro: guarda de cinco anos, estrutura do Art. 2º, Receita Saúde.

### Fato levantado — a validação é possível

O CFP mantém o **Cadastro Nacional de Profissionais da Psicologia** em `cadastro.cfp.org.br`,
com consulta pública em tempo real por **CRP, nome ou CPF**, devolvendo a situação do registro:
**Ativo**, **Cancelado** ou **Transferido**. A consulta atende tanto pessoa física quanto
**pessoa jurídica** — clínicas têm registro próprio no CRP.

⚠️ **O CFP não publica API oficial.** Existem intermediários comerciais (Infosimples e outros)
que oferecem consulta automatizada, com custo por chamada.

**Consequências:**
- O campo de CRP guarda **região e número** separados (o formato usual é `NN/NNNNN`, com a região
  de 01 a 24), não uma string livre — senão relatório e busca não funcionam depois.
- Validação de **formato** é obrigatória e gratuita. Validação de **existência** depende de
  terceiro pago (ver P-65).
- Risco de não validar é menor do que parece: quem se cadastrasse com CRP inventado teria acesso
  apenas à **própria** conta vazia (ADR-001). O motivo real de validar é integridade do produto,
  não contenção de vazamento.
- Psicólogo que atua como PJ tem, além do próprio registro, o **registro da empresa no CRP**.

**Adendo — Rodada 26 (validação do CRP e registro da empresa):**

| Decisão | Estado |
|---|---|
| **CRP é campo obrigatório** no cadastro, com validação de **formato** | ✅ MVP |
| **Verificação no cadastro do CFP** (se o registro existe e está ativo) | ⏸️ **Adiada, deliberadamente reversível** — o usuário pode retomar |
| **CRP da empresa (PJ)** | 🟡 Campo **opcional**, não exigido |

**Consequência de projeto — deixar o caminho aberto sem construí-lo:** como a verificação pode
voltar, o modelo já nasce com o lugar para guardar **situação do registro** (não verificado /
ativo / cancelado / transferido) e **data da última verificação**, ambos vazios por ora. Campo
vazio custa nada; adicioná-lo depois, com base em produção, custa migration. Não construir a
integração — só não fechar a porta.

**Sobre o CRP da empresa:** não está claro se o registro no CRP é exigido de um psicólogo autônomo
que abriu ME apenas por razão tributária, ou apenas de quem presta serviço como clínica. É questão
para contador ou para o próprio CRP, não para pesquisa. Campo opcional resolve os dois cenários
sem apostar em nenhum.
  Ver P-66.

## ADR-045 — A aplicação roda sob papel sem `BYPASSRLS`

**Status:** ✅ Aceita — Rodada 27 (**achado de execução**, não de planejamento)

**Contexto:** O passo 0 foi escrito e executado contra um Postgres real no Neon. Dos 11 testes
iniciais, **os 5 de RLS falharam**. A policy estava criada, `FORCE ROW LEVEL SECURITY` estava
ligado, e mesmo assim a consulta devolvia os pacientes dos dois psicólogos.

**A causa:** o papel dono do banco no Neon (`hamilton_owner`) tem o atributo **`BYPASSRLS`**.

```
PAPEL:  ('hamilton_owner', rolsuper=False, rolbypassrls=True)
TABELA: ('pacientes_paciente', rowsecurity=True, forcerowsecurity=True)
POLICY: isolamento_por_psicologo  ← existia e estava correta
```

`BYPASSRLS` é atributo **de papel** e passa por cima de tudo — inclusive do
`FORCE ROW LEVEL SECURITY`, que só resolve o bypass do **dono da tabela**, um problema
diferente. Eu havia tratado o segundo e não sabia do primeiro.

⚠️ **Por que este é o pior tipo de falha:** nada dava erro. Sem os testes, a aplicação teria ido
para produção com a terceira camada da ADR-001 puramente decorativa — policy escrita, migração
aplicada, documentação dizendo que o dado estava protegido, e o vazamento acontecendo em silêncio.

**Decisão:** as migrações continuam rodando como dono (DDL exige), mas **cada requisição desce
para `hamilton_app`**, papel `NOLOGIN NOBYPASSRLS` criado por migração, com apenas SELECT,
INSERT, UPDATE e DELETE.

A troca usa `SET LOCAL ROLE`, e não `SET ROLE`, pela mesma razão do `set_config(is_local => true)`:
o Postgres devolve o papel original ao fim da transação, sem depender de alguém lembrar de
resetar. No middleware, a ordem é **descer de papel antes de definir o escopo** — o contrário
deixaria uma janela rodando como dono do banco.

**Verificado, não presumido** (13 testes passando):
- `hamilton_app` tem `rolbypassrls = false` e `rolsuper = false`.
- Sem variável de sessão, a consulta devolve **zero** linhas — nega por omissão.
- SQL cru e `.raw()` do ORM respeitam a fronteira.
- `INSERT` para outro psicólogo é barrado pelo `WITH CHECK`.
- A variável de sessão e o papel **morrem no fim da transação** — I-01 resolvido e medido.

**Descoberta secundária, registrada para ninguém "consertar" errado:** o teste de I-01 precisa
ser `TransactionTestCase`. O `TestCase` do Django envolve cada teste numa transação externa, e ali
`transaction.atomic()` vira apenas um *savepoint* — `SET LOCAL` se prende à transação **externa**,
não ao savepoint, e o valor parece vazar. Não é o que acontece em produção, onde cada requisição
é uma transação de verdade.

**Endurecimento pendente para produção:** o ideal é a aplicação **conectar** com um papel de login
sem `BYPASSRLS`, em vez de conectar como dono e descer de papel. `SET LOCAL ROLE` protege o
caminho da requisição; não protege comando de management nem shell, que continuam rodando como
dono. A camada 2 (o `TenantManager`) cobre esses casos no ORM, mas não SQL cru. Ver P-67.

**Consequências:**
- I-01 sai da lista de impeditivos: resolvido e com teste que prova.
- Toda tabela nova precisa da migração de RLS. O `ALTER DEFAULT PRIVILEGES` da migração
  `core.0001` cuida dos privilégios automaticamente; a **policy** continua sendo por tabela.
- O ambiente de desenvolvimento passa a exigir PostgreSQL de verdade. SQLite pularia justamente
  os testes que importam.

## ADR-046 — Três papéis de banco: o RLS passa a valer fora da requisição

**Contexto:** a ADR-045 rebaixava a requisição autenticada para `hamilton_app` e considerava o
isolamento fechado. Uma bateria de testes adversariais (`core/tests/test_seguranca.py`, 21 testes
escritos para *atravessar* a fronteira) mostrou que faltavam quatro coisas, e que as quatro tinham
a mesma raiz: **a aplicação continuava conectada como dono do banco.**

1. **A requisição anônima nunca descia de papel.** O middleware devolvia cedo quando não havia
   usuário. Login, cadastro, healthcheck e — no futuro — o webhook do Asaas rodavam como dono,
   com `BYPASSRLS`. Um `SELECT` cru numa view pública devolveu a tabela de pacientes inteira.
2. **`SET LOCAL ROLE` é reversível.** A conexão seguia *autenticada* como dono; um `RESET ROLE`
   emendado numa injeção de SQL devolvia tudo. Rebaixar o papel corrente não adianta enquanto o
   papel de origem for privilegiado.
3. **`contas_psicologo` não tinha policy.** Ela não tem coluna de dono — ela *é* o dono —, então
   ficou de fora da migração de RLS. Sob o escopo de um psicólogo, um `SELECT` devolvia e-mail,
   CPF, telefone e **hash de senha** de todos os assinantes. A tabela mais sensível do sistema era
   a única sem a terceira camada.
4. **`django_session` guarda o `session_key` em claro.** Lê-la é se passar por qualquer psicólogo
   logado. Policy não resolve: a tabela não tem dono.

**Decisão:** separar **papel de conexão** de **papel de requisição**.

| Papel | Usado quando | Alcança |
|---|---|---|
| `hamilton_owner` | só migração (DDL exige) | tudo |
| `hamilton_web` | **conexão da aplicação** e requisição anônima | login e sessão. Nada de clínico |
| `hamilton_app` | `SET LOCAL ROLE` na requisição autenticada | domínio, filtrado pelo RLS |

`hamilton_web` é **`NOINHERIT`**: ele pode *virar* `hamilton_app`, mas não *é* `hamilton_app`. É
o que transforma a fuga de proibida em impossível — `RESET ROLE` agora cai num papel sem grant
nenhum nas tabelas clínicas, e o erro é `permission denied`, não uma lista de pacientes alheios.

`contas_psicologo` ganhou policy endereçada a papel: `hamilton_app` enxerga a própria linha,
`hamilton_web` enxerga a tabela toda. A exceção é o preço do login — autenticar é, por definição,
procurar um usuário que ainda não se sabe qual é —, e é o motivo de `hamilton_web` não ter
permissão em mais nada. `django_session` foi **revogada** de `hamilton_app` pelo mesmo raciocínio.

**Duas armadilhas descobertas ao implementar, registradas para não voltarem:**
- **Papéis são globais ao cluster, não ao banco.** Um `CREATE ROLE ... IF NOT EXISTS` pula a
  criação quando o papel sobrou de outro banco, e a migração reporta sucesso com os atributos
  errados. Declarar com `ALTER ROLE` é mais barato que confiar no histórico.
- **Desde o PG16 a concessão de membro carrega a própria opção de herança**, fixada quando foi
  criada. Uma concessão emitida enquanto o papel ainda era `INHERIT` continua herdando depois do
  `ALTER ROLE ... NOINHERIT`. Só refazer a concessão resolve. Foi assim que o primeiro
  `NOINHERIT` passou em falso.

**`manage.py check --deploy` vira gate obrigatório** (`core/checks.py`): ele reprova o arranque se
a `DATABASE_URL` apontar para um papel com `BYPASSRLS`. O erro que a ADR-046 previne não está no
código, está no ambiente — nenhum teste de repositório pega uma variável errada no Render. O check
**avisa** quando não consegue verificar, em vez de aprovar em silêncio: uma primeira versão
devolvia "nenhum problema" com o banco fora do ar, e foi exatamente assim que ela passou em falso.

**Consequências:**
- P-67 sai do backlog: resolvido.
- O deploy tem dois segredos de banco, não um: aplicação e migração.
- `SET LOCAL ROLE` vira redundância defensiva em vez de única linha de defesa.
- 38 testes verdes, 3 pulados de propósito (dependem de P-69).

---

## ADR-047 — A camada Python é cinto de segurança, não blindagem

**Contexto:** a ADR-001 promete três camadas. A do meio — `TenantManager` — tinha buracos que os
testes adversariais abriram: `bulk_create`, `.update()` e `QuerySet.delete()` não passam por
`Model.save()`, e a camada 1 some sem aviso nesses caminhos.

A pergunta não é como tapar cada um. É **o que a camada promete**.

**Decisão:** ela é cinto de segurança do desenvolvedor — existe para o erro aparecer no teste, com
stack trace. Quem protege de verdade é o RLS. Perseguir cada saída do ORM é uma corrida que o
Django sempre ganha, e a cada versão nova haveria um método a mais para cobrir.

O que **não** é aceitável é a camada prometer mais do que entrega. Três correções:

- **`sem_escopo()` foi removido.** Era `return self` sobre um queryset já filtrado: não escapava
  de nada. Pior, a mensagem de `EscopoNaoDefinido` mandava usá-lo — quem seguisse a instrução
  continuaria tomando exceção e concluiria que a fundação estava quebrada. O caminho deliberado é
  `objetos_todos`, que já existia, tem nome próprio e é visível na revisão de código.
- **A checagem do `save()` parou de se desligar sozinha.** O `elif` antigo terminava em
  `and contexto.atual() is not None`, o que pulava a comparação justamente **fora de requisição** —
  comando de management, tarefa agendada, shell —, que é onde não há middleware para corrigir o
  engano. Gravar registro de outro psicólogo passava em silêncio. Agora usa `contexto.exigir()`.
- **`core/db.py` recusa rodar fora de transação.** `SET LOCAL` e `set_config(is_local => true)` não
  existem em autocommit: o efeito morre no ponto e vírgula. A docstring de `limpar_escopo` prometia
  ser "o que impede o vazamento no dia em que alguém rodar código fora de transação" — era
  exatamente o cenário em que ela não fazia nada. Levantar `ForaDeTransacao` é honesto; devolver
  `None` era uma rede de segurança pintada na parede.

**Consequência:** `bulk_create` sem escopo falha com `IntegrityError`, e há teste garantindo que a
falha continue barulhenta. Se `psicologo_id` um dia virar nulável, esse caminho passa a gravar
paciente órfão em silêncio — o teste é o que avisa.

---

## ADR-048 — Exclusão de paciente: o sistema guarda, o psicólogo decide

**Status:** ✅ Aceita — Rodada 28
**Contexto:** Apagar um paciente levava junto, pelo `CASCADE`, tudo o que pende dele — e quando
existirem prontuários, eles iriam embora no mesmo clique, apesar da guarda mínima de 5 anos
(Res. CFP 001/2009, Art. 4º). A pergunta foi o que o sistema deve fazer nesse caso.

**Decisão do usuário:**
- **Cadastro feito por engano** — paciente **sem atendimento** — é apagado de verdade.
- **Paciente com atendimento** (alta, desistência, em curso) permanece no histórico, com os
  prontuários, **por tempo indeterminado**. Baixar ou excluir é ação **manual** do psicólogo;
  o sistema nunca faz isso sozinho. É o psicólogo quem responde por ter ou não o prontuário —
  mesma linha da ADR-039: o sistema não toma decisão clínica ou legal no lugar dele.

**Proteção contra o clique errado** (proposta aceita na mesma rodada): excluir um paciente com
atendimento **manda para a lixeira**; a exclusão definitiva é um segundo passo, de dentro dela, com
o aviso de que prontuário apagado não se recupera. É o mesmo mecanismo já decidido para documentos
(adendo à ADR-015). Paciente sem atendimento continua sendo apagado direto — ali não há nada a perder.

**Implementado agora** (`pacientes.servicos.excluir_paciente`):
- A exclusão leva junto o **caso individual** do paciente. Sem isso, o `PROTECT` do pagador
  impediria excluir qualquer paciente, já que todo paciente paga o próprio caso (ADR-009).
- **Recusa** excluir quem participa de atendimento de casal ou família: apagá-lo ali mudaria em
  silêncio o vínculo de outra pessoa.

**Ainda não implementado:** a lixeira. O critério dela é "tem atendimento", e atendimento não existe
no código. Pela própria regra, todo paciente de hoje é um cadastro sem atendimento — então a
exclusão direta atual está correta, e a lixeira entra junto com o app `atendimentos`.

**Consequências:**
- **Fecha P-12** (5 anos do CFP × 20 anos da Lei nº 13.787/2018): o sistema não impõe prazo
  nenhum, logo não precisa escolher entre os dois. Quem cumpre o prazo é o psicólogo.
- **Resolve em parte P-70**: a exclusão do **paciente** deixa de ser `CASCADE` silencioso. O
  `CASCADE` a partir do **psicólogo** continua, e fecha com o descarte explícito do app
  `assinaturas` (ADR-038).

---

## ADR-049 — Desfecho do atendimento no contexto individual

**Status:** ✅ Aceita — Rodada 28
**Contexto:** No `hamilton-api` os desfechos são alta, desistência, "paciente não responde" e
"solicitação de reencaminhamento" — este último pensado para trocar de terapeuta **dentro** da
clínica, o que aqui não existe. A Res. CFP 001/2009, Art. 2º, IV pede registro de "encaminhamento
ou encerramento".

**Decisão:** ao registrar o desfecho, o psicólogo **escolhe um de quatro tipos**:

| Tipo | Quando |
|---|---|
| Alta | Encerramento por conclusão do processo |
| Desistência | O paciente interrompe — inclui o antigo "não responde", com o motivo por escrito |
| Encaminhamento | Para outro profissional, **fora do sistema** (ADR-039) |
| Interrupção pelo psicólogo | O encerramento parte do profissional |

- Campo de **motivo** em texto livre, junto do tipo.
- O **momento** não é perguntado: o sistema conta quantas sessões houve (ADR-027).
- Registrar o desfecho **encerra o caso**: para de gerar consultas futuras e cobranças.
- Num casal ou família, o desfecho é **do caso inteiro**.

**Consequências:**
- Fecha P-05. Implementação no app `atendimentos`, que ainda não existe.
- Paciente com desfecho é "paciente com atendimento" para a ADR-048: fica no histórico e só vai
  para a lixeira por ação do psicólogo.

---

## ADR-050 — Trocar a forma de cobrança vale no dia 1º do mês seguinte

**Status:** ✅ Aceita — Rodada 28
**Contexto:** A ADR-002 deixou em aberto o efeito de trocar a modalidade no meio do mês (P-09). A
decisão foi tomada sobre dois exemplos concretos:

| Troca no dia 15 | Se valesse na hora |
|---|---|
| Por sessão → mensalidade | Setembro não tem mensalidade gerada: as sessões da segunda quinzena ficariam **sem cobrança**. O psicólogo atende de graça. |
| Mensalidade → por sessão | A mensalidade de setembro já foi gerada: as sessões restantes seriam cobradas **de novo**. O paciente paga em dobro. |

**Decisão:** a troca passa a valer **sempre no dia 1º do mês seguinte**, e a tela mostra as datas
concretas **antes** de gravar: *"a cobrança atual continua até 30/09, e a nova começa em 01/10"*.

**Regras que decorrem disso** (`pacientes.servicos.trocar_condicao`):
- **A condição anterior nunca é alterada.** O que já foi cobrado por ela pode ter pagamento.
- **Quem nunca teve valor combinado começa hoje** — não há condição anterior com que conflitar.
- **Trocar duas vezes no mesmo mês substitui a troca agendada**: ela ainda não valeu, então
  nenhuma cobrança depende dela.
- Ajuste fora do padrão — desconto proporcional num mês específico — é feito na **cobrança**
  individual, como exceção, e não na regra.

**Consequências:**
- Fecha P-09.
- Só foi possível sem migração porque as condições de cobrança já nasceram com **data de
  vigência** (`CondicaoCobranca.vigente_desde`), escolhida enquanto esta pergunta ainda estava aberta
  justamente para que qualquer resposta coubesse no mesmo modelo.

## ADR-051 — Agenda própria primeiro; Google Agenda depois

**Status:** ✅ Aceita — Rodada 30

**Fatos levantados antes da decisão:**
- Ler e escrever eventos do Google Agenda são **escopos sensíveis** de OAuth. Pedir só leitura não
  evita a regra: ler eventos também é sensível.
- Sem verificação, quem conecta vê a tela de "app não verificado", e o aplicativo fica limitado a
  **100 usuários — teto vitalício, que não reinicia**.
- A verificação é **revisão manual, de 4 a 6 semanas**, e exige um projeto no Google Cloud com
  credenciais criadas pelo dono do produto.

**Decisão:** construir primeiro a **agenda própria** — frequência, remarcação, colisão e estados da
consulta. A integração com o Google vem depois.

**Por que nessa ordem:** é a agenda própria que dispara prontuário pendente e cobrança (ADR-023); ela
funciona sozinha. O Google é espelho — pela ADR-020 ele só recebe cópia, e a consulta mora no
Hamilton. Construí-lo agora daria uma integração que só funcionaria para 100 pessoas até a
verificação sair.

**Consequências:**
- ADR-020 e as histórias A-12 a A-16 ficam para depois da agenda própria. Nada nelas é revogado.
- O **alarme matinal** da ADR-018 dependia do "Resumo diário" do Google. Até a integração existir,
  lembrete de atendimento é **só in-app**.
- A **colisão de horário** (ADR-024) confere só as consultas do próprio Hamilton; compromissos do
  Google entram na checagem quando a leitura da agenda existir.
- ⚠️ A verificação do Google pode ser **pedida em paralelo**, para o prazo de 4 a 6 semanas correr
  enquanto a agenda própria é construída. Decisão do usuário (ver P-72).

---

## ADR-052 — Consulta passada sem registro nunca é marcada sozinha

**Status:** ✅ Aceita — Rodada 30 (recomendação aceita pelo usuário)
**Contexto:** a consulta nasce `AGENDADA`. O que dispara prontuário pendente e cobrança é o
psicólogo marcá-la como `REALIZADA` ou `FALTA` (ADR-023). Se ele esquecer, a sessão continua
agendada para sempre: sem prontuário pendente, sem cobrança, e a receita do mês sai errada.

**Decisão:** o sistema **nunca** muda o estado de uma consulta passada por conta própria. Consulta
cuja hora já passou e segue `AGENDADA` aparece como **pendência no painel** — "3 consultas passadas
sem registro" —, com acesso direto a cada uma.

**Por que não marcar automaticamente:**
- Marcar como `REALIZADA` geraria cobrança de sessão que pode não ter acontecido.
- Marcar como `FALTA` geraria cobrança de falta que pode não ser devida.

Os dois erros vão parar no dinheiro do paciente, e só o psicólogo sabe o que aconteceu. É o mesmo
princípio da ADR-048: o sistema lembra, o psicólogo decide.

**Consequências:**
- Nenhum agendador é necessário: a pendência é uma consulta ao banco feita quando o painel abre,
  coerente com a ADR-018.
- "Sessões previstas" e "sessões realizadas" (ADR-027) só divergem de verdade quando há consulta
  sem registro — o painel deve deixar essa diferença visível, e não escondê-la no total.

---

## ADR-053 — Frequência de atendimento: semanal, quinzenal ou avulso (revisa a ADR-031)

**Status:** ✅ Aceita — Rodada 30. **Revisa a ADR-031.**
**Contexto:** a ADR-031 previa recorrência semanal, quinzenal e mensal. Ao discutir o que
"mensal" significaria, o usuário corrigiu a premissa: **não existe sessão mensal** na prática
clínica que o produto atende.

**Decisão do usuário:** cada paciente tem **um** tipo de atendimento, entre três:

| Frequência | O que significa | O que o sistema faz |
|---|---|---|
| **Semanal** | Toda semana, mesmo dia e horário | Prevê as consultas da janela à frente |
| **Quinzenal** | **Semana sim, semana não** | Prevê em semanas alternadas, a partir da primeira sessão da série |
| **Avulso** | Sem sessão prevista | **Não prevê nada.** O psicólogo registra cada consulta quando ela acontece |

- A frequência aparece **nas informações do paciente** e é **editável** se mudar.
- Por baixo, fica no **caso** (ADR-026): o atendimento de casal tem sua própria frequência, e a
  palavra "caso" continua sem aparecer no atendimento individual.

**Consequências:**
- **Mensal sai; avulso entra.** A âncora da ADR-031 continua valendo para a quinzenal: é a data da
  primeira sessão que define quais semanas são "sim".
- **Trocar a frequência** segue a ADR-022: vale para "esta e as próximas". Consultas futuras ainda
  `AGENDADA` são refeitas pela regra nova; passadas e já registradas não são tocadas.
- **Paciente avulso não ocupa a grade** (ADR-029) nem entra na previsão de sessões do mês — não há
  o que prever. Aparece em "sessões realizadas" quando a consulta é registrada.
- Consulta avulsa também existe para paciente semanal ou quinzenal: uma sessão extra, fora da
  regra, sem alterá-la.

---

## ADR-054 — Consulta de casal não registra presença por participante (revisa a ADR-026)

**Status:** ✅ Aceita — Rodada 32. **Revisa a ADR-026** no ponto "a presença é registrada por participante".
**Contexto:** a ADR-026 previa que, num casal, um participante pudesse faltar e o outro não, com a
presença marcada pessoa a pessoa. Ao chegar a hora de construir, a pergunta foi se isso vale o
trabalho de marcar quem veio a cada sessão.

**Decisão do usuário:** não vale. A consulta de casal ou família é registrada **uma vez**, e
`REALIZADA` significa que o atendimento aconteceu — considera-se que os participantes vieram. Se
alguém não veio, **o psicólogo relata isso no prontuário**, que já é individual por participante
(ADR-041). Se ninguém veio, é `FALTA`.

**Consequências:**
- T-03 sai do escopo. Nenhum campo novo na consulta.
- A cobrança já era uma por consulta, do caso (ADR-026) — nada muda nela.
- O prontuário continua **um por participante** (CFP Art. 5º, III). A ausência de um deles vira
  informação clínica escrita, e não um dado estruturado que a análise conte.

---

## ADR-055 — O que o desfecho faz na agenda, e como o atendimento é retomado (complementa a ADR-049)

**Status:** ✅ Aceita — Rodada 32 (recomendação aceita pelo usuário)

**Ao registrar o desfecho:**
- A frequência **termina no dia do registro**. Consultas futuras ainda `AGENDADA` são removidas —
  inclusive as remarcadas e as avulsas: o atendimento acabou, não sobra sessão para proteger.
- **Tudo o que já passou fica**, inclusive consulta passada sem registro, que continua pendência
  (ADR-052). O desfecho não registra nada no lugar do psicólogo.
- O atendimento encerrado **não aceita** frequência nem consulta nova até ser retomado.
- O paciente **sai da lista de ativos** quando nenhum atendimento dele está em curso. Não é
  apagado (ADR-048): fica em "Encerrados". Quem terminou o individual e segue no casal continua ativo.

**O registro guarda** o tipo (os quatro da ADR-049), a data, o motivo e **quem tomou a
iniciativa** — paciente ou psicólogo. Na desistência a iniciativa é sempre do paciente, e na
interrupção sempre do psicólogo; só alta e encaminhamento perguntam. O **momento** continua
calculado: sessões realizadas no período (ADR-027).

**Retomar:** o paciente que volta retoma **o mesmo atendimento**. O desfecho anterior fica no
histórico com a data da retomada, e o psicólogo define a frequência nova em seguida. As sessões
contadas no próximo desfecho são as posteriores à retomada.

**Consequências:**
- Um atendimento pode ter vários desfechos ao longo dos anos, mas **só um em aberto** —
  garantido por restrição no banco.
- Desfecho é atendimento para a ADR-048: paciente com desfecho não é apagado direto. A lixeira
  continua pendente.
- Quando o financeiro existir, atendimento encerrado não gera cobrança nova (ADR-049).

---

## ADR-056 — Grade de horários: avisa, nunca bloqueia (complementa a ADR-029)

**Status:** ✅ Aceita — Rodada 32 (recomendação aceita pelo usuário)

**Decisão:** marcar consulta ou definir frequência **fora da grade declarada** grava normalmente e
mostra um **aviso**. O único bloqueio da agenda continua sendo a colisão (ADR-024).

**Regras que decorrem disso:**
- **Sem grade declarada, não há aviso.** Quem não quis declarar não pode ser lembrado a cada
  consulta de algo que escolheu não usar (ADR-012).
- Blocos **encostados** ("8h–12h" e "12h–14h") valem como um só; blocos **sobrepostos** no mesmo
  dia são recusados, porque contariam a mesma hora duas vezes na ocupação.
- **Ocupação** conta a frequência em vigor de cada atendimento: semanal ocupa a faixa inteira;
  quinzenal, **metade** — a outra semana está livre. Avulso não ocupa (ADR-053).
- O mapa mostra também as sessões fixas **fora da grade**, para o encaixe não sumir da vista.

---

## ADR-057 — Trilha de auditoria: o que registra, e o que nunca guarda (F-05)

**Status:** ✅ Aceita — Rodada 33. Escopo e ordem por decisão do usuário; conteúdo da trilha é decisão de arquitetura.
**Contexto:** a ADR-005 exige trilha de "quem escreveu, quando, o que mudou", porque o prontuário é
meio de prova em processo disciplinar. Ela precisa existir **antes** do primeiro prontuário.

**Decisão do usuário:**
- **O que é auditado:** prontuário e dados do paciente (cadastro e responsável legal). Agenda,
  cobrança e perfil **não** — registrar tudo polui o histórico e dilui o que serve de prova.
- **Ações:** visualizar, criar, alterar, excluir e exportar.
- A **lixeira** de paciente (ADR-048) vem junto com o prontuário, que é o que ela protege.
- A verificação do Google (P-72) fica **adiada**.

**Decisões de arquitetura:**
- **A trilha guarda quais campos mudaram, nunca os valores.** Uma trilha que ninguém apaga,
  guardando CPF, medicamento ou observação, faria o paciente excluído por engano sobreviver nela —
  e a ADR-048 manda apagar de verdade. Pelo mesmo motivo não guarda nome: só tipo e número do
  registro. A prova do **conteúdo** do prontuário é a versão congelada na confirmação (R-05).
- **Só acrescenta.** O papel da requisição (`hamilton_app`) não tem `UPDATE` nem `DELETE` na tabela;
  o model recusa regravar ou apagar. Nem uma injeção de SQL apaga o rastro.
- **Cada registro sabe de quem é o dado** (o *titular*: o paciente). É o que permite ver o histórico
  de um paciente inteiro, inclusive de um responsável legal já removido.
- **Uma visualização é uma linha**, a cada abertura da ficha ou do formulário de edição. Sem agrupar:
  "abriu três vezes em dez minutos" também é informação.
- O psicólogo é o único usuário da conta, então "quem" é o dono do registro. Se um dia houver
  secretária ou supervisão, a trilha ganha o autor — hoje seria um campo sempre igual ao dono.

**Consequências:**
- Apagar a **conta** do psicólogo leva a trilha junto, pelo papel dono, no descarte da ADR-038 —
  nunca pela requisição.
- Todo model clínico novo herda `core.auditoria.Auditado` e diz quem é o titular.
- Exportar entra na trilha quando a exportação existir (R-08).

---

## ADR-058 — Construir do mais simples ao mais complexo; IA por último

**Status:** ✅ Aceita — Rodada 34 (decisão do usuário)
**Contexto:** o passo 3 previa o prontuário já com IA. Ao avaliar o protótipo `prontuario-exyo`
(P-18), ficou claro que a IA traz decisões grandes — provedor, LGPD, formato de entrada, conjunto
de teste — que não precisam travar o resto do produto.

**Decisão do usuário:** o Hamilton Individual é construído **do mais simples para o mais
complexo**. A IA de prontuário — e, pelo mesmo raciocínio, a IA de documentos — entra **no fim**,
depois de todo o sistema feito e testado. Ela é um facilitador para o psicólogo, não a base.

**Consequências:**
- O **prontuário escrito à mão** continua no escopo: registrar a evolução é obrigação do CFP
  (Res. 001/2009), com IA ou sem ela. Rascunho, confirmação, versão congelada e trilha valem para os dois.
- R-01, R-03, R-09, R-10, R-14 (IA e transcrição) e D-06, D-07 (documentos gerados) ficam para a
  etapa final. P-18 e P-19 ficam **adiadas**, com a avaliação do Exyo registrada em P-18.
- O modelo do prontuário é desenhado para receber a IA depois sem migração: ela passa a
  **preencher o rascunho** que hoje o psicólogo preenche.
- Esta ADR **não revisa** as ADRs 006, 041 e 042: elas continuam valendo como plano da etapa de IA
  e serão revisitadas quando ela chegar.

---

## ADR-059 — Vencimento da mensalidade é um dia do mês (revisa a ADR-002 no vencimento)

**Status:** ✅ Aceita — Rodada 35 (feedback de teste do usuário)
**Contexto:** o vencimento era "início do mês" ou "fim do mês". Isso não dá ao lembrete de cobrança
(ADR-017) uma data para avisar.

**Decisão do usuário:** o vencimento é **o dia em que vence** — de 1 a 31.
- Vale para a **mensalidade**, com um dia padrão no perfil do psicólogo e ajuste por paciente.
- Em mês mais curto, dia 31 (ou 30, 29) vira o **último dia do mês**.
- ~~Cobrança **por sessão** vence **no dia da sessão**~~ — revisado pela ADR-062 e **restabelecido pela ADR-063**:
  cada sessão cobrada gera o seu pagamento pendente, que vence no dia da sessão.

**Consequências:** dados existentes migram "início" → dia 1 e "fim" → dia 31. O lembrete de cobrança
e o status "precisa de atenção" (ADR-061) passam a ter uma data concreta de vencido.

---

## ADR-060 — A consulta só existe quando o psicólogo a cadastra (revisa ADR-022, 023 e 025)

**Status:** ✅ Aceita — Rodada 35 (feedback de teste do usuário)
**Contexto:** a agenda gerava consultas `AGENDADA` oito semanas à frente, com remarcação e com
comparecimento e cobrança como eixos independentes. Testando, o usuário apontou que isso não é o
trabalho do psicólogo: **ele cadastra a consulta**, e é o cadastro que diz se foi realizada ou cobrada.

**Decisão do usuário:**
- **O sistema não cria consulta.** A frequência continua mostrando no calendário as sessões
  **previstas** da semana, mas previsão não é registro.
- **Cadastrar** é o que transforma a sessão em registro. Três situações, à escolha do psicólogo:

  | Situação | Cobrada |
  |---|---|
  | **Realizada** | Sempre — "se foi realizada, obviamente foi cobrada" |
  | **Falta cobrada** | Sim |
  | **Falta remarcada** | Não. A sessão nova é cadastrada **quando acontecer** |

- Sessão prevista cuja data passou **sem cadastro** fica **pendente** (mantém a ADR-052: o sistema
  nunca cadastra sozinho).
- A consulta registra se é **da frequência** ou **avulsa**.

**Decisões de arquitetura:**
- Previsão é **calculada** da regra de frequência a cada tela, não gravada. Cadastrar a partir de uma
  previsão liga a consulta à ocorrência (regra + data prevista) — é o que tira a pendência. Cadastrar fora
  da frequência é avulsa.
- **Só se cadastra o que já aconteceu:** data e hora não podem estar no futuro.
- A colisão (ADR-024) passa a valer entre consultas cadastradas que ocupam horário (realizada e falta
  cobrada) e entre regras de frequência.

**O que sai:**
- A janela de 8 semanas, a tela de remarcar e a marca "remarcada à mão" (ADR-022).
- `contabilizada` como eixo independente (ADR-023): **cobrança deriva da situação**. Sessão de cortesia
  deixa de existir.
- "Cobro falta" do perfil (ADR-025): a escolha é feita em cada falta, então o padrão perde função.

**Consequências:** desfecho (ADR-055) só encerra a frequência — não há mais consulta futura para apagar.
Consultas `AGENDADA` e `CANCELADA` existentes são descartadas na migração (eram previsão); `FALTA`
vira falta cobrada ou falta remarcada conforme já entrava ou não na cobrança.

---

## ADR-061 — Painel: sessões, receita e situação de cada paciente no mês (detalha a ADR-027)

**Status:** ✅ Aceita — Rodada 35 (feedback de teste do usuário). Critérios por recomendação aceita.
**Contexto:** o painel provisório mostrava contagens de cadastro — sem utilidade no dia a dia.

**Decisão do usuário — o painel mostra:**
1. **Resumo do mês:** sessões feitas × sessões que faltam; receita recebida × a receber.
2. **Pacientes ativos:** situação (**regular** ou **precisa de atenção**), dias sem atividade e
   sessões no mês.
3. **Financeiro por paciente no mês:** "R$ pago / R$ devido", **pendente** embaixo quando não pagou, e
   a **forma de pagamento** (Pix, cartão, dinheiro).

**Definições:**
- **Precisa de atenção** quando houver qualquer um: pagamento vencido e não pago; sessão pendente de
  cadastro; mais de **14 dias sem sessão** (semanal) ou **21 dias** (quinzenal). Avulso não entra no
  critério de dias. Fora isso, regular.
- **Sessões que faltam:** as previstas pela frequência de hoje até o fim do mês.
- **A receber:** mensalidades do mês ainda não pagas + sessões cobradas por sessão no mês ainda não
  pagas, incluindo as previstas pela frequência. É previsão, e a tela diz isso.
- **Todo pagamento é registrado pelo psicólogo** (mantém a ADR-035).

**Consequências:** o painel depende de **registro de pagamento**, que não existe. A ordem passa a ser:
ajustes de consulta e vencimento → financeiro básico (cobrança e pagamento com forma) → painel novo →
prontuário escrito à mão.

**Definições fechadas na Rodada 39 (recomendações aceitas):**
- **Recebido no mês** são os pagamentos **referentes ao mês** — a mensalidade do mês e as sessões do mês —, ainda
  que pagos em outro mês. É o mesmo critério do "R$ pago / R$ devido" de cada paciente, e os dois números batem.
- **Dias sem atividade** contam desde a **última sessão realizada**. Falta não é atividade. Sem nenhuma sessão
  realizada, a tela diz "sem sessão ainda"; para o critério de atenção, conta-se desde o início da frequência.
- **Quem paga por sessão** aparece numa linha só, com as sessões do mês somadas; o detalhe por sessão fica no
  financeiro.
- **Sessões que faltam** e o **previsto** de quem paga por sessão contam só sessões **futuras**. A pendente de
  cadastro já tem o seu próprio aviso e não entra na previsão.

**Decisão de arquitetura:** o painel sai de `core` e vai para o app **`indicadores`** — o único que pode depender
de todos (regra 2 de dependência). `core` volta a não importar domínio (regra 1). A tela mostra uma linha por
**atendimento em curso**: o casal tem a sua, porque a cobrança é do caso (ADR-026).

---

## ADR-062 — Financeiro básico: pagamento por paciente e mês, e dia combinado para cada um (revisa ADR-059 e N-12)

**Status:** ⚠️ **Revisada em parte pela ADR-063 (Rodada 37)** — quem paga por sessão paga sessão a sessão, e o dia combinado é da mensalidade.

**Decisões do usuário:**
- **Pagamento é registrado pelo psicólogo por paciente e mês de referência** — "Marcos pagou R$ 400,
  referente a setembro, no Pix, dia 12". ~~Vale para mensalidade e para quem paga por sessão~~ — **revisado
  pela ADR-063**: por sessão, cada sessão gera o seu pagamento pendente.
- **Pagou a mais:** é só **mais um registro de pagamento**. Não há crédito automático abatendo o mês
  seguinte — **revisa N-12 / ADR-040**.
- **Pagou menos:** o restante fica **pendente** no mês.
- **Mensalidade é sempre cheia:** começar no meio do mês ou faltar não muda o valor. Desconto num mês
  específico é ajuste à mão.
- **Cada paciente tem o seu dia combinado de pagamento**, personalizado — inclusive quem paga por sessão. É
  a data em que a aba de lembretes alerta o psicólogo sobre pagamento pendente. **Revisa a ADR-059**, que
  supunha que a cobrança por sessão vencesse no dia da sessão.

**Consequências:**
- O campo "dia do vencimento" passa a valer para as duas modalidades, com o padrão do perfil.
- **Devido do mês:** mensalidade vigente no mês, ou soma das consultas cobradas no mês pelo valor por sessão
  vigente na data de cada uma. **Pago do mês:** soma dos pagamentos com aquele mês de referência.
- Pagamento **não dá baixa** em cobrança individual (ADR-035 simplificada): o saldo é comparação de totais
  do mês, que é o que o painel mostra.

---

## ADR-063 — Duas formas de cobrar: mensalidade com data no mês, ou sessão a sessão (revisa a ADR-062)

**Status:** ✅ Aceita — Rodada 37, detalhes fechados na Rodada 38 (P-74, P-75, P-76). Responde a P-73.

**Decisões do usuário:**

| Modalidade | Quando vence | O que fica pendente |
|---|---|---|
| **Mensalidade** | Numa data do mês, personalizada por paciente: **dia fixo** ("todo dia 10") **ou dia útil** ("todo 5º dia útil") | O valor do mês, até os pagamentos do mês cobrirem |
| **Por sessão** | **A cada sessão**: cada sessão gera um pagamento pendente, referente **àquela única sessão** | O valor daquela sessão, até ser pago |

- **Lembrete:** aparece na data de vencimento e continua até o pagamento cobrir o devido. **Pagamento
  registrado antes da data, o lembrete não aparece.**
- **Forma de pagamento** obrigatória: Pix, cartão, dinheiro ou transferência.
- Mantém da ADR-062: pagou menos, o restante fica pendente; pagou a mais, é só mais um registro; mensalidade
  sempre cheia.

**O que revisa:**
- ADR-062: o pagamento **por sessão** não é por mês de referência — é **por sessão**. O saldo, ali, é sessão a
  sessão, e não total do mês.
- ADR-059: volta a valer que a cobrança por sessão vence **no dia da sessão**. O dia combinado é da mensalidade.

**Consequências para o modelo:** o pagamento referencia **o mês** (mensalidade) **ou a consulta** (por sessão),
nunca os dois. O vencimento da mensalidade guarda o **tipo** (dia fixo ou dia útil) e o **número**.

**Detalhes fechados na Rodada 38 (decisões do usuário):**
- **Dia útil** é segunda a sexta, **sem feriado nacional** — incluindo a Sexta-feira Santa. Feriado estadual e
  municipal fica de fora. Carnaval e Corpus Christi não entram: são ponto facultativo, não feriado nacional.
- **Quem acerta várias sessões de uma vez é mensalidade.** No por sessão, cada pagamento é de uma sessão.
- **Falta cobrada gera pagamento pendente**, como a realizada. Falta remarcada, não.

**Decisões de arquitetura:**
- **O devido não é gravado, é calculado** — da condição de cobrança (mensalidade) e das consultas cobradas (por
  sessão). Gravado é só o pagamento. Corrigir uma consulta ou uma condição muda o devido sem deixar cobrança
  órfã.
- Consulta com pagamento **não é excluída nem vira falta remarcada** até o pagamento sair: seria dinheiro
  recebido por uma sessão que deixou de ser cobrada.
- **Feriados nacionais** calculados no código (`core.calendario`): os fixos da Lei nº 662/1949 e alterações,
  **20 de novembro a partir de 2024** (Lei nº 14.759/2023) e a Sexta-feira Santa, a partir da Páscoa.
- Mensalidade cheia é da **condição vigente no fim do mês** — assim a primeira condição, que pode começar no meio
  do mês (ADR-050), já gera a mensalidade daquele mês. Mês inteiro com o atendimento encerrado não gera.

---

## ADR-064 — Prontuário escrito à mão: texto livre, rascunho, versão confirmada e correção

**Status:** ✅ Aceita — Rodada 40. Formato por decisão do usuário; o resto, recomendações aceitas.

**Decisões do usuário:**
- **Um único campo de texto livre**, por enquanto. Os quatro campos do registro de evolução ficam para depois.
- **Toda sessão realizada gera um prontuário pendente**, até ser escrito e confirmado. Falta cobrada e falta
  remarcada não geram. Num casal, **um prontuário por participante** (ADR-041).
- **Rascunho livre até confirmar.** Confirmado, o texto **não se altera**: uma correção **cria nova versão**, com
  data e motivo, e a anterior continua guardada e visível.

**Decisões de arquitetura:**
- O texto mora em **versões**. A versão sem data de confirmação é o rascunho — no máximo uma por prontuário,
  garantido no banco. Confirmar é carimbar a data.
- **Versão confirmada é imutável em três camadas:** o model recusa regravar e apagar; um **gatilho no Postgres**
  recusa `UPDATE` de linha já confirmada, por qualquer caminho, inclusive SQL cru; e a exclusão é protegida.
  Prova que depende só de Python não é prova.
- **Pendente é calculado**, não gravado: sessão realizada cujo participante ainda não tem versão confirmada.
- Prontuário e versões entram na **trilha de auditoria** (ADR-057): quem abriu, escreveu e confirmou — nunca o texto.
- **Consulta com prontuário não vira falta nem é excluída** até o prontuário sair — mesmo raciocínio do pagamento
  (ADR-063).
- A **lixeira** de paciente (ADR-048) vem logo depois deste passo, e não junto, para manter o passo pequeno.

**Consequências:** a IA (ADR-058) passará a preencher o mesmo rascunho. Os quatro campos do CFP, se voltarem,
cabem como estrutura dentro do texto ou como campos da versão, sem mexer no ciclo rascunho → confirmação → correção.

---

## ADR-065 — Cinco situações da sessão, presença presumida e modalidade (revisa a ADR-060)

**Status:** ✅ Aceita — Rodada 41 (pedidos do teste do usuário).

**Decisões do usuário:**
- **A sessão prevista é dada como confirmada.** Nada a clicar antes: o psicólogo só mexe quando o paciente
  avisa. Continua valendo a ADR-060 — previsão é cálculo, e nenhuma sessão é gravada antes de acontecer.
- **Cinco situações** no cadastro, no lugar das três da ADR-060, e a cobrança decorre de cada uma:

  | Situação | Cobra? |
  |---|---|
  | **Presente** | Sim |
  | **Faltou sem avisar** | Sim |
  | **Cliente cancelou** | Sim, por padrão — **desmarcável na hora** |
  | **Profissional cancelou** | Não |
  | **Remarcada** | Não. A sessão nova é cadastrada quando acontecer |

- **Modalidade da sessão:** online ou presencial. O padrão fica **nas informações do paciente** e é editável
  em cada sessão, como a duração.
- **Agenda:** filtro por **período** (de uma data a outra) e por **situação**, e o **percentual de online ×
  presencial** das sessões do período.

**Decisões de arquitetura:**
- "Cliente cancelou" é a única situação com escolha de cobrança, então a consulta volta a ter um campo
  `cobrada` — preenchido pelo padrão da situação e alterável só nesse caso. Não é o eixo independente que a
  ADR-060 tirou: nas outras quatro situações o valor é consequência, não pergunta.
- **Cancelamento libera o horário** para a colisão (ADR-024); presente e falta sem aviso continuam ocupando —
  o horário foi guardado e perdido.
- Gráfico de presença e gráfico de resultado do ano vão para a tela de **análise**, nunca para o painel
  (ADR-027). O do ano depende de despesas (N-05), que ainda não existem.

**Migração dos dados:** "falta cobrada" vira **faltou sem avisar**; "falta remarcada" vira **remarcada**.

## ADR-066 — Máscara é da tela; o banco guarda número puro

**Status:** ✅ Aceita — Rodada 42 (segundo teste do usuário).

**Decisão:** CPF, CNPJ, telefone e CEP aparecem formatados enquanto o psicólogo digita, e o valor da cobrança
ganha o separador de milhar e a vírgula. O CEP preenchido busca o endereço sozinho.

**Decisões de arquitetura:**
- O banco continua guardando **só dígitos**, e o valor continua `Decimal`. A máscara é apresentação: quem
  formata é o navegador, quem limpa é `core.formularios.LimpaMascara`, antes da validação.
- A limpeza acontece no `__init__` do formulário, **não** em `clean_<campo>`: o `max_length=11` do CPF roda
  no `_clean_fields`, antes de qualquer `clean_` nosso, e recusaria a máscara como "longo demais".
- A busca de CEP usa o **ViaCEP, chamado pelo navegador** do psicólogo, e leva só o CEP — nenhum dado de
  paciente sai daqui. Se a busca falhar, o endereço continua digitável à mão; nada trava.
- O valor é digitado **em centavos**, como em aplicativo de banco: 20000 vira `200,00`.

## ADR-067 — O regime (PF ou PJ) e os dados da clínica moram no perfil

**Status:** ✅ Aceita — Rodada 42.

**Decisão:** o perfil guarda a identificação completa do psicólogo, o **regime** (pessoa física ou jurídica,
com CNPJ e razão social) e os **dados da clínica**: nome, telefone e endereço.

**Decisões de arquitetura:**
- O regime não é papelada: é o eixo que decide os recursos fiscais que o sistema vai oferecer — recibo de
  pessoa física e carnê-leão de um lado (ADR-008), documentos da empresa do outro (ADR-013). A tela diz isso.
- **PJ sem CNPJ é recusado**, e PF **com** CNPJ também: um cadastro que parece completo e produz documento
  errado lá na frente é pior que um erro na hora.
- UF e validadores de CEP e telefone saíram da duplicação entre `pacientes` e `contas` para `core.enderecos`.
- Isto entrega a maior parte da **C-11 ("Minha clínica")**. O quiz de cadastro (C-10) continua esperando a
  P-77: o que se pergunta na criação da conta é decisão de produto, não de arquitetura.

## ADR-068 — Remarcada diz para quando (revisa a ADR-065)

**Status:** ✅ Aceita — Rodada 42.

**Decisão:** ao marcar uma sessão como **remarcada**, o psicólogo informa a **nova data e horário**. A sessão
remarcada guarda esse destino; a data nova aparece na agenda como **sessão a cadastrar**.

**Decisões de arquitetura:**
- A sessão nova **não é gravada** quando a remarcação é registrada: continua valendo a ADR-060 — consulta só
  existe depois de acontecer. O que existe é uma sessão prevista extra, fora da frequência, que o psicólogo
  confirma no dia.
- O destino é opcional no dado (remarcação sem data combinada existe), mas a tela pergunta sempre.
- O horário de destino **não é reservado** contra colisão enquanto não for cadastrado, pela mesma razão que a
  sessão prevista da frequência não reserva (ADR-024): previsão não é registro.

## ADR-069 — O painel é a agenda de hoje, não uma lista de pacientes (revisa a ADR-061)

**Status:** ✅ Aceita — Rodada 42.

**Decisão do usuário:** "achei péssimo o jeito que está o atendimentos em curso". O painel passa a mostrar
**as sessões de hoje**, em ordem de horário, com as **pendências de cadastro dos dias anteriores logo acima**.

**Decisões de arquitetura:**
- Cada linha traz horário, paciente, modalidade, situação da sessão e os avisos que mudam o que o psicólogo
  faz agora: pagamento em aberto e prontuário por escrever.
- **"Dias sem sessão" sai da linha** e vira alerta: com a sessão sempre cadastrada, o número já está na
  agenda. Ele só reaparece quando o paciente passa do intervalo da própria frequência (semanal, 14 dias;
  quinzenal, 21) — o caso em que ninguém cadastrou nada e o atendimento pode estar morrendo em silêncio.
- A semana continua na Agenda, a um clique. O painel responde "o que eu faço agora"; a agenda, "como está a
  minha semana".

## ADR-070 — O valor desta sessão (revisa a ADR-063)

**Status:** ✅ Aceita — Rodada 43.

**Decisão do usuário:** a sessão extra de quem paga mensalidade **não** cobra por padrão, mas a tela oferece
cobrá-la à parte, com o valor digitado na hora. Vale também para quem atende de forma **infrequente**, marcando
sessão de tempos em tempos.

**Decisões de arquitetura:**
- A consulta ganha um `valor` **opcional**. Vazio é o caso normal: vale a condição de cobrança do paciente —
  mensalidade ou valor por sessão. Preenchido, ele manda, e a sessão vira uma cobrança própria.
- Isso resolve dois buracos com um campo só: a **sessão extra do mensalista** (antes não gerava nada) e a
  sessão de quem ainda **não tem valor combinado** (ADR-012, antes idem).
- Quem paga **por sessão** e marca de forma aleatória já estava resolvido: a consulta avulsa gera a cobrança
  pelo valor vigente. O campo só entra quando esta sessão foge do combinado.
- Sessão que não entra na cobrança não tem valor: o model recusa, e corrigir a situação para uma que não cobra
  apaga o valor junto — dinheiro sem sessão correspondente é o erro que a ADR-063 já evitava do outro lado.

## ADR-071 — Quiz de cadastro: a conta nasce completa (fecha a P-77)

> ⚠️ **Refeita pela ADR-094:** a conta nasce só com login e CRP, o quiz vem depois da escolha do plano, ganhou a
> pergunta "quem é você" e a abordagem passou a ser escrita à mão. O mecanismo daqui continua o mesmo.

**Status:** ✅ Aceita — Rodada 43.

**Decisão do usuário:** quiz **completo** na criação da conta, e as mesmas informações ficam no perfil do
psicólogo: nome completo, telefone, endereço da clínica, CPF e/ou CNPJ, se atende como PF ou PJ, **abordagem**,
**se atende online e/ou presencial**, e CRP.

**Decisões de arquitetura:**
- **Quatro passos.** O primeiro cria a conta e já loga: e-mail, senha, nome, CPF, telefone e CRP — não é
  escolha de produto, é o que `Psicologo` exige desde a ADR-044, e a validação roda em toda gravação (P-69).
  Os outros três são regime, abordagem e formas de atendimento, e clínica.
- **Cada passo grava o que coletou.** Quem larga no meio volta de onde parou, em vez de recomeçar — e o
  sistema já tem o que foi respondido até ali.
- `quiz_concluido_em` marca o fim. Enquanto estiver vazio, `CadastroCompletoMiddleware` leva qualquer tela de
  volta ao quiz: sem regime e sem forma de atendimento, metade do que o sistema propõe sai errado. Passam só o
  próprio quiz, o login e a saída — senão a conta recém-criada ficaria presa sem conseguir nem sair.
- **Endereço só é obrigatório para quem atende presencialmente.** Exigir consultório de quem só atende online
  seria inventar uma exigência que a profissão não faz.
- **Abordagem é lista com "outra"** e campo livre ao lado: é o campo do psicólogo, não uma taxonomia oficial,
  e nenhuma lista fechada daria conta.
- A assinatura (ADR-038) continua no passo 7: hoje a conta se cria e entra. Quando houver cobrança, ela entra
  **entre** o passo 1 e o painel, sem mexer no quiz.

## ADR-072 — O painel diz cada coisa uma vez (revisa a ADR-069)

**Status:** ✅ Aceita — Rodada 44 (terceiro teste do usuário).

**Decisões do usuário:**
- As pendências apareciam em **três lugares** — um card-resumo, um bloco de pagamentos, um bloco de prontuários,
  mais o aviso de sessões atrasadas. Passa a ser **um bloco só**, direto, com o necessário para agir.
- **"Dias sem sessão" sai por completo**, inclusive o alerta de ritmo que a ADR-069 tinha mantido. O recurso não
  é relevante: com a sessão sempre cadastrada, esse número já é a própria agenda.
- A agenda do painel mostra **só os atendimentos do dia**.

**Decisões de arquitetura:**
- O painel tem três blocos e nada mais: **Hoje** (a agenda do dia), **Pendências** (sessão de dia anterior sem
  cadastro, pagamento vencido, prontuário por escrever — cada item com o link que o resolve) e o **resumo do mês**.
- **Cada informação aparece uma vez.** A sessão de hoje que já passou sem cadastro fica no "Hoje" como "a
  cadastrar" e não se repete nas pendências; os avisos por linha que a ADR-069 pôs na agenda do dia saem, porque
  o bloco de pendências já os carrega.
- Sai o `LIMITE_DE_DIAS_SEM_SESSAO` e tudo o que derivava dele, inclusive "precisa de atenção" no resumo.

## ADR-073 — A agenda no desenho da planilha do psicólogo (revisa a ADR-065)

**Status:** ✅ Aceita — Rodada 44.

**Decisão do usuário:** a agenda deixa de ser lista e passa a ter **estética de agenda**, como a planilha que
ele usa hoje: colunas por dia da semana, cada uma uma pilha de cartões em ordem de horário — `NOME - 14H` —,
com os **horários livres visíveis** (`LIVRE - 8H`). Semana por padrão; dia e mês a um clique. Compromissos
pessoais (academia, supervisão) **não entram**. "Livre" só existe onde há horário cadastrado na aba de
Horários — e essa aba fica como está.

**Decisões de arquitetura:**
- **Livre é derivado**, nunca gravado: cada faixa de uma sessão (a duração padrão do psicólogo, de hora em hora)
  dentro da grade que não tenha consulta ocupando nem sessão esperada. Cancelada e remarcada não ocupam
  (ADR-024), então o horário delas volta a ser livre. Dia sem grade não tem livre nenhum.
- **Segunda a sexta**; sábado e domingo entram só quando têm grade, sessão ou espera. Coluna vazia é largura
  jogada fora.
- As cores são as da planilha — amarelo sessão, verde livre — e falta, cancelamento e remarcação ganham a
  própria cor para saltarem aos olhos.
- O **mês** mostra até quatro cartões por dia e "+N"; sem livres, que ali seriam ruído. O **dia** é uma coluna
  com tudo.
- `de`/`ate` e `semana` continuam valendo como período (ADR-065), e o filtro de situação vale para a visão
  aberta. Com filtro, nem previsão nem livre aparecem: a pergunta é "onde estão as faltas?".
- O cálculo mora em `atendimentos.servicos.calendario`; a view só escolhe o período e navega.

## ADR-074 — A tela só mostra o que a escolha pede (refina as ADRs 068, 070, 072 e 073)

**Status:** ✅ Aceita — Rodada 44 (terceiro teste do usuário, continuação).

**Decisões do usuário:**
- **Valor desta sessão** só aparece na sessão **avulsa** ou para quem **paga por sessão**. Quem paga mensalidade,
  cadastrando uma sessão da frequência, não vê o campo.
- **"Remarcada para"** só aparece depois de marcar *Remarcada*. Pelo mesmo raciocínio, **"Cobrar esta sessão"**
  só aparece depois de marcar *Cliente cancelou* — era a única situação em que ele tinha efeito.
- No calendário, a sessão **cadastrada muda de cor**: amarelo é só o que ainda vai acontecer. Presente é verde;
  falta, vermelho; cancelada e remarcada, cinza riscado. **Horário livre é cinza**.
- No painel, o bloco "Hoje" tem o **tamanho do dia**, e as **pendências cabem na tela**: a lista é inteira e
  rola por dentro do bloco.
- No **financeiro**, sai o alerta amarelo que repetia a tabela do mês: o "Pendente" já está na linha da
  cobrança. Só o que a tabela não alcança — cobrança vencida de **mês anterior** — aparece à parte.

**Decisões de arquitetura:**
- O valor some **na view**, que tira o campo do formulário quando a condição vigente é mensalidade; o serviço
  continua aceitando o valor por qualquer caminho (ADR-070). A avulsa mostra sempre: é justamente onde a extra
  do mensalista entra.
- Os blocos condicionais são JavaScript de conveniência. Sem ele, ficam visíveis — e o servidor já ignorava o
  que não se aplica à situação escolhida.

## ADR-075 — No prontuário, "Editar" — e a versão anterior continua guardada (revisa a ADR-064)

**Status:** ✅ Aceita — Rodada 45.

**Decisão do usuário:** sai a função de "corrigir e explicar o motivo". O prontuário salvo tem um botão **Editar**
e nada mais.

**Decisões de arquitetura:**
- A tela não fala em versão nem pede motivo. **Por baixo, nada mudou:** cada edição grava uma versão nova, a
  anterior fica congelada pelo model e pelo gatilho do banco, e o histórico aparece recolhido no fim da página.
- O campo `motivo` continua existindo, para as versões gravadas antes desta decisão.
- Por que não editar em cima: o Manual do CFP (2025) trata o registro como prova idônea em processo ético, manda
  evitar o que permita adulteração e pede que plataforma eletrônica assegure a **autenticidade do conteúdo**.
  Histórico apagado não volta; histórico invisível não incomoda ninguém.

## ADR-076 — Aba de documentos psicológicos: modelos em branco, no formato do CFP (revisa as ADRs 032 e 034)

**Status:** ✅ Aceita — Rodada 45. O usuário enviou o Manual Orientativo do CFP (1ª ed., 2025), lido na íntegra.

**Decisão do usuário:** uma aba com **modelos prontos** de documento psicológico, o mais fiéis possível às
orientações do conselho. Os campos chegam **em branco**, cada um com a explicação do que se espera ali, e cada
sub-aba explica **como o CFP espera o documento e por quê**. O documento preenchido **fica guardado** (rascunho →
emitido), e o sistema sugere só o que é administrativo: a identificação do paciente escolhido e a assinatura.

**O que entra:** as cinco modalidades da Res. CFP nº 06/2019 — **declaração, atestado, relatório psicológico,
laudo e parecer** — e três termos de apoio: **termo de entrega**, **autorização para atender criança ou
adolescente** (Res. CFP nº 13/2022, Anexo I) e **encaminhamento**. Ficam de fora o relatório multiprofissional
(pressupõe equipe), os termos de serviço-escola e de acolhimento institucional, e a ficha SINAN, que é formulário
do Ministério da Saúde.

**Por que isto revisa a ADR-034.** Ela adiou atestado, laudo e parecer porque a **IA** os geraria sem a avaliação
que os fundamenta. Modelo em branco não gera nada: quem escreve é o psicólogo, e a sub-aba diz o pré-requisito no
topo — atestado e laudo só depois de avaliação psicológica (Res. 31/2022); parecer exige titulação. A geração
por IA continua para o fim (ADR-058), e o Manual a baliza: apoio à redação, nunca ao conteúdo clínico.

**Decisões de arquitetura:**
- **Direito autoral (ADR-033).** A estrutura dos documentos vem da resolução, que é ato oficial e pode ser
  reproduzida. O Manual é obra protegida: é **fonte e link**, nunca cópia — as orientações e as ajudas de campo
  são escritas com palavras nossas. A aba mostra em que versão da norma os modelos se apoiam.
- **O catálogo é código** (`documentos.modelos`), não tabela: muda quando a norma muda, com teste e revisão.
- **Nada clínico chega ao documento pelo sistema.** A origem de uma sugestão é o paciente (nome, CPF,
  nascimento), o perfil ou a data de hoje — e um teste garante que nenhuma outra existe. É a ADR-034 aplicada ao
  modelo em branco: a declaração é proibida de conter sintoma, e a garantia é o dado nem estar à mão.
- **Rascunho → emitido.** Emitir exige os campos obrigatórios e **congela**: a cópia guardada é a que foi
  entregue (Res. 01/2009, Art. 2º, VI — a D-05). Model e gatilho de banco recusam alterar, como no prontuário.
  Corrigir é "Novo a partir deste". Paciente com documento emitido não é excluído; rascunho sai junto.
- **A forma é do sistema; o conteúdo é de quem assina.** Texto corrido ou itens conforme a modalidade; atestado
  fechado com traços (Art. 10, §5º); validade no último parágrafo de atestado, relatório e laudo (Art. 17);
  data por extenso; laudas numeradas na impressão; segunda assinatura no termo de entrega e na autorização.
- Impressão e PDF são do navegador. Assinatura eletrônica ICP-Brasil fica para depois.

## ADR-077 — O documento se preenche dentro dele (refina a ADR-076)

**Status:** ✅ Aceita — Rodada 45 (mesmo dia).

**Decisão do usuário:** a primeira versão da sub-aba — formulário para preencher, documento só depois de emitir —
"ficou muito ruim porque não dá pra ver o modelo final". O que fica como estava: as opções de documento no topo, o
card de explicação do CFP, o preenchimento automático e o seletor de paciente. O que muda: **o design final do
documento já está na tela, e preenche-se dentro dele.**

**Decisões de arquitetura:**
- A tela à direita é **a folha** — timbre, título, texto, local e data, assinatura —, e cada espaço dela é um
  campo do formulário, com a letra do próprio documento e um sublinhado tracejado no lugar da caixa. Espaço
  exigido e ainda vazio fica amarelo. Não existe mais formulário separado.
- **Gabarito.** Cada documento em texto corrido é descrito por um texto com `{campo}` onde o valor cai e `[[…]]` em
  volta do trecho opcional. A folha de preencher e a folha impressa saem **do mesmo gabarito**: o que se vê
  enquanto escreve é o que sai no papel, e não há segunda composição para divergir. Um teste garante que todo
  campo tem lugar no texto, e que nenhum lugar fica sem campo.
- Documento em itens (relatório, laudo, parecer) traz os títulos da resolução na folha, com o campo de texto
  embaixo de cada um e a explicação logo abaixo.
- **A explicação de cada campo continua** (ADR-076): aparece numa faixa fixa acima da folha quando o campo recebe
  o foco — sem poluir o documento — e embaixo dos campos de texto longo.
- A idade, no atestado, virou campo próprio e opcional: como aposto, entra com as duas vírgulas ou não entra. É o
  que o gabarito sabe fazer sem adivinhar pontuação.
- Descartada no caminho: uma prévia ao lado do formulário, atualizada pelo servidor. Resolvia "ver antes de
  emitir", mas não "preencher dentro" — e era uma tela a mais para o mesmo trabalho.

## ADR-078 — Salvar em PDF e em DOCX, da mesma composição da folha

**Contexto.** Rodada 46. O documento só saía pela impressão do navegador. O usuário pediu "a opção de salvar em
pdf e docs": PDF para entregar, DOCX para quem precisa ajustar no Word ou mandar a quem só aceita Word.

**Decisões de arquitetura:**
- **Um módulo, `core.exportacao`**, que recebe a folha já composta — título, blocos, local e data, assinaturas,
  timbre — e devolve bytes. Ele não conhece documento nem prontuário; quem compõe é o app de origem
  (`documentos.modelos.compor`, `prontuarios.servicos.folha_para_arquivo`). A tela, a impressão e os dois arquivos
  saem da mesma composição: não há segunda redação para divergir (ADR-077).
- **Bibliotecas em Python puro**: `reportlab` (PDF) e `python-docx` (DOCX). Descartado WeasyPrint, que reaproveitaria
  o HTML da folha mas exige GTK/Pango no sistema — instalação frágil no Windows de desenvolvimento e peso no
  Render. Descartado também converter DOCX em PDF via LibreOffice, pelo mesmo motivo.
- **A forma que o CFP pede vai para o arquivo**: laudas numeradas "1/N" no rodapé (no DOCX, campos `PAGE` e
  `NUMPAGES`, que o Word atualiza sozinho); traços fechando o espaço do atestado; traço de assinatura do tamanho de
  uma assinatura. No PDF, o último parágrafo — e o título do item, se for o único parágrafo dele — vai junto com a
  assinatura: **lauda só com assinatura** é o que permite trocar o conteúdo que veio antes.
- **Rascunho pode ser baixado, mas sai marcado**: marca d'água no PDF, cabeçalho no DOCX e `rascunho-` no nome do
  arquivo. Arquivo solto não pode se passar por documento emitido.
- **Exportar entra na trilha de auditoria** (`Acao.EXPORTAR`, ADR-057): é o momento em que o conteúdo deixa o
  sistema. Nada é guardado em disco — o arquivo é gerado na hora, e o disco do Render é efêmero (I-04).
- **"PDF" e "DOCX" na folha salvam antes de baixar**: o arquivo sai com o que está escrito agora. Em documento
  ainda não salvo os botões não aparecem — cada clique criaria outro rascunho.
- **Limite conhecido:** o DOCX é editável por natureza. A cópia que vale como registro documental continua sendo
  a emitida e congelada no sistema (ADR-076), não o arquivo.

## ADR-079 — O prontuário na forma da Res. CFP nº 001/2009, preenchido dentro da folha (fecha a P-80)

> ⚠️ **Refinada pela ADR-080:** a folha mora na aba **Documentos**, e a evolução é só leitura — vem dos registros de sessão.

**Contexto.** Rodada 46. O prontuário era um texto livre por sessão — só a *evolução*. A Res. CFP nº 001/2009,
Art. 2º, pede quatro partes, e o Manual de 2025 avisa que plataforma sem essa estrutura "necessita realizar
adequações" numa fiscalização (P-80). O usuário pediu, para a aba de prontuários, "a mesma coisa" da aba de
documentos: explicação das orientações, coisas pré-preenchidas e a visualização do documento.

**Decisões de arquitetura:**
- **Uma folha por paciente** (`/prontuarios/paciente/<pk>/`), no desenho das ADR-076 e ADR-077: à esquerda, o que
  o CFP espera do prontuário e por quê (`prontuarios/orientacoes.py`); à direita, a folha "PRONTUÁRIO PSICOLÓGICO"
  com as quatro partes, e cada espaço dela é um campo, com a explicação na faixa de ajuda.
  1. **Identificação** — vem do cadastro e não se edita na folha: uma verdade só, com link para a ficha.
  2. **Avaliação da demanda e objetivos do trabalho** — texto por paciente.
  3. **Evolução** — uma entrada datada por sessão **realizada**, da mais antiga para a mais recente. É o mesmo
     registro de sessão da ADR-064: a folha é outra porta para ele, não outro dado.
  4. **Encaminhamento ou encerramento** — texto por paciente, em branco enquanto o trabalho segue.
- **Pré-preenchido só com o que é administrativo** (ADR-034): a demanda chega com modalidade, frequência, duração
  e data de início; o encerramento, com o desfecho registrado (ADR-055), se houver. Motivo da busca, objetivos e
  tudo o que é clínico o sistema não supõe. A sugestão é marcada na tela como sugestão e **não vai para o
  arquivo** enquanto não for salva.
- **`FichaDoProntuario` só se acrescenta.** Demanda e encerramento ficam num model próprio, por paciente; cada
  mudança grava uma linha nova e a anterior fica guardada — vale a mais recente. O model recusa alterar e apagar,
  e um gatilho recusa `UPDATE` até para o dono do banco, como na versão confirmada (ADR-064). RLS em migração
  própria. Descartado: `OneToOne` editável, que perderia a redação anterior de um texto que é prova.
- **A folha não tem rascunho.** "Salvar prontuário" confirma cada evolução que mudou, como versão nova da sessão
  (ADR-075). Texto igual ao que vale não gera versão; texto apagado é ignorado — registro feito não se apaga. A
  tela de uma sessão só, com rascunho e histórico, continua existindo: é para onde levam as pendências do painel.
- **PDF e DOCX** pela ADR-078, com `Acao.EXPORTAR` na trilha. O arquivo leva só o que está **confirmado**; parte
  sem texto sai como "Sem registro até esta data", e não em branco — o Manual pede que não fiquem espaços vazios.
  É a cópia a que a pessoa atendida tem direito.
- **Paciente com ficha escrita não é apagado** (ADR-048): a avaliação da demanda pode nascer na entrevista inicial,
  antes de qualquer sessão realizada, e já é prontuário.
- **Direito autoral** (ADR-033): a resolução é ato oficial e é citada; o Manual do CFP é fonte e link — os textos
  de orientação são redação nossa.
- **O que a folha diz que ainda não temos:** o *registro documental* de uso exclusivo da psicóloga (hipóteses não
  compartilhadas, protocolos de teste — Art. 2º, V). A orientação avisa que ele deve ser guardado à parte. Virou
  a P-84.
- O estilo e o script da folha preenchível saíram de `documentos/modelo.html` para `templates/_folha_preenchivel_*`,
  usados pelas duas abas.

## ADR-080 — Registro de sessão em Prontuários; prontuário geral em Documentos (refina a ADR-079)

**Contexto.** Rodada 47. A ADR-079 pôs a folha do prontuário na aba Prontuários e deixava editar a evolução por ela.
O usuário testou e corrigiu: existem **dois prontuários** na cabeça do psicólogo — o do dia a dia, sessão a sessão,
e o **geral**, "que pode ser enviado pro paciente ou pra quem solicitar". Juntos na mesma aba, e com dois lugares
para escrever a mesma evolução, confundem sobre qual deles se está fazendo.

**Decisões de arquitetura:**
- **Aba Prontuários = registros de sessão**, e só. Ganhou um filtro por paciente; perdeu o cartão e o botão da
  folha. Um parágrafo diz o que ela é e aponta para o prontuário geral.
- **Aba Documentos = prontuário geral**, como primeiro cartão ("Prontuário do paciente") e como sub-aba ao lado das
  modalidades da Res. 06/2019, em `/documentos/prontuario/<paciente>/`. Aqui o paciente é obrigatório: sem ele, a
  tela mostra a orientação do CFP e o seletor.
- **A evolução é montada, não escrita.** O prontuário geral reúne **todos** os registros de sessão confirmados do
  paciente, do mais antigo para o mais recente, com a redação que vale. Nesta tela ela é **somente leitura**:
  sessão sem registro confirmado aparece como aviso, com link para escrever o registro na aba Prontuários, e não
  entra no arquivo. Uma verdade só, um lugar só para escrevê-la. Descartado manter a edição pelos dois lados, que
  era justamente a confusão.
- No prontuário geral **se escrevem** só a avaliação da demanda e o encerramento (`FichaDoProntuario`, que não
  muda: só-acréscimo, gatilho e RLS). `salvar_folha` deixou de receber evoluções.
- **Dependência entre apps:** as telas saíram de `prontuarios` e foram para `documentos`, que passa a **ler**
  `prontuarios` (serviços, orientações e o formulário da ficha). O contrário não existe — `prontuarios` não importa
  `documentos` —, então não há ciclo (regra 5). A proibição da ADR-034 continua valendo e é outra coisa: a **IA de
  declaração** não recebe conteúdo de prontuário.
- **Continua "vivo", sem emitir.** O prontuário geral é sempre o estado atual; cada PDF ou DOCX baixado entra na
  trilha como exportação (ADR-078). Se a entrega de uma cópia deve ficar registrada com data, finalidade e
  destinatário, como pede o inciso VI para documentos entregues, é a P-85.

## ADR-081 — Duas portas para o cadastro: o psicólogo escreve, ou o paciente preenche por um link

**Contexto.** Rodada 48. O usuário quer continuar cadastrando à mão e, além disso, **gerar um link** para o paciente
preencher os próprios dados; o que faltar, o psicólogo completa. Mandou a lista do que o link pode pedir: criança ou
adolescente, nome e nome social, raça/cor, CPF ou documento estrangeiro, nascimento, estado civil, telefone, e-mail,
responsável financeiro, até dois contatos de emergência, endereço com país, gênero, profissão e medicamento.

É a **primeira tela pública do produto que recebe dado de paciente** — e boa parte dele é dado sensível (LGPD,
Art. 5º, II: saúde, raça/cor, e o próprio fato de estar em psicoterapia). A arquitetura inteira foi desenhada para
o anônimo não alcançar tabela clínica (ADR-046); esta decisão não abre mão disso.

**Relação com a ADR-039 — esta ADR abre nela uma exceção, e só uma.** A ADR-039 diz que o Hamilton não tem
superfície voltada ao paciente, "sem link compartilhável", e que toda feature que fale com o paciente precisa
revogá-la antes de existir. O usuário, que é quem decide, pediu o link: a ADR-039 fica **revogada em parte**, no
menor pedaço possível.
- O que muda: existe **uma** tela que o paciente abre — e ela só **recebe**. É formulário em branco, de uso único.
- O que continua valendo, inteiro: **nada sai do sistema para o paciente.** Sem portal, sem login de paciente, sem
  envio automático (quem manda o link é o psicólogo, pelo canal dele), sem link de prontuário ou documento. A tela
  pública não mostra dado nenhum de paciente — nem o que ele mesmo acabou de enviar.
- As consequências boas da ADR-039 se mantêm por isso: P-11, P-32 e P-33 (acesso do paciente, do responsável e sigilo
  do adolescente) continuam fora da arquitetura, porque não há o que o paciente possa **ver**. O custo real é a
  superfície de ataque, que deixa de ter "uma porta só": as decisões de segurança abaixo existem para que a porta
  nova dê para uma sala vazia.

**Decisões de arquitetura:**
- **O convite é uma sala de espera.** `ConviteDeCadastro` guarda o que o paciente respondeu, em JSON. Nada vira
  `Paciente` até o psicólogo — autenticado, no escopo dele — **revisar e salvar**. Link vazado, repassado ou
  preenchido por engano não cria paciente, não lê paciente e não revela nada além do nome e do CRP de quem convidou.
  Descartado: criar o paciente direto da tela pública, que exigiria dar a `hamilton_web` permissão de escrita em
  tabela clínica.
- **A revisão é o próprio "Novo paciente"**, aberto com as respostas já preenchidas (`?convite=<id>`). O psicólogo
  confere e completa o que só ele sabe — cobrança, modalidade, primeira sessão. Ao salvar entram junto os contatos
  de emergência, o responsável legal (cadastro de criança ou adolescente) e o responsável financeiro (pagador de
  fora, ADR-009); o convite é marcado como cadastrado e **as respostas são apagadas dele** — o dado passa a existir
  num lugar só.
- **As duas portas chegam ao mesmo cadastro.** O formulário do psicólogo ganhou os mesmos dados: nome social,
  documento estrangeiro, estado civil, gênero, raça/cor, profissão, país e até dois contatos de emergência
  (`ContatoDeEmergencia`, com RLS). Gênero é texto com sugestões, e não lista fechada; raça/cor usa as categorias do
  IBGE mais "prefiro não informar".
- **Segurança do link:**
  - Token de 256 bits (`secrets.token_urlsafe(32)`); **no banco fica só o SHA-256**. O link aparece uma vez, na hora
    de gerar, com botões de copiar e de WhatsApp; perdeu, cancela e gera outro.
  - **Uso único e validade de 7 dias.** A condição vai no próprio `UPDATE`: dois envios simultâneos não passam os dois.
  - **No banco, o visitante enxerga uma linha.** `hamilton_web` ganhou `SELECT` e `UPDATE` **por coluna**
    (`respostas`, `respondido_em`) só nesta tabela, atrás de duas policies endereçadas a ele: a linha cujo hash foi
    apresentado na transação (`core.db.aplicar_convite`, mesma mecânica do escopo), e `UPDATE` só enquanto não houver
    resposta. Sem apresentar token, um `SELECT *` não devolve nada. Ele não troca dono, prazo nem hash, não cria nem
    apaga convite, e continua sem grant em `pacientes_paciente`.
  - A resposta sai com `Referrer-Policy: no-referrer` (o token está na URL, e a página carrega CDN e ViaCEP),
    `Cache-Control: no-store` e `noindex`. Link inexistente dá 404; vencido, 410; usado, uma página que não diz nada.
- **LGPD na tela pública:** pedir o mínimo. Obrigatórios são nome, nascimento, um telefone, um contato de
  emergência e o **endereço** (decisão do usuário, Rodada 49 — é o que vai no recibo e no contrato; para quem mora
  fora do Brasil, CEP, bairro e estado ficam livres); raça/cor, gênero e medicamento são sempre opcionais, e os dois primeiros ficam atrás de "Adicionar…".
  Antes do envio há um **aviso de privacidade** — quem recebe, para quê, sigilo, como pedir correção ou exclusão —
  e um aceite obrigatório, cuja data fica registrada na resposta. Em cadastro de criança ou adolescente quem preenche
  e aceita é o responsável (LGPD, Art. 14), e nome e telefone dele passam a ser obrigatórios; o telefone da criança
  deixa de ser.
- **Campo só aparece quando a escolha pede** (ADR-074): responsável legal, responsável financeiro, segundo contato,
  passaporte. O JavaScript só esconde; a regra está no formulário, no servidor — idade conferida pela data de
  nascimento nos dois sentidos.
- **Achado no caminho:** CPF repetido derrubava o "Novo paciente" com erro de servidor — a unicidade por psicólogo
  está no banco, mas `psicologo` não é campo do formulário e o Django não a validava. Virou erro no campo, com o
  nome de quem já tem o CPF. Com o link isso deixa de ser raro: paciente antigo preenche de novo.
- **Fora desta rodada, de propósito:** link para paciente **já cadastrado** atualizar os próprios dados (P-86);
  aviso ao psicólogo quando a resposta chega — hoje é um contador no botão "Link de cadastro" da lista de pacientes;
  limite de tentativas por IP, desnecessário com token de 256 bits e sem nada a enumerar.

## ADR-082 — Endereço é obrigatório no link; fora do Brasil, tudo se escreve à mão

**Contexto.** Rodada 49, duas correções do usuário sobre a ADR-081. Primeira: "o endereço é obrigatório sim" — a
tela pública o tratava como opcional. Segunda: "se por acaso a pessoa for de outro país, todos os outros campos de
preenchimento não podem ter opção de lista automática, a pessoa vai ter que escrever tudo à mão". O atendimento
online alcança brasileiro morando fora e estrangeiro; o cadastro, até aqui, só sabia o formato brasileiro — CEP de
oito números, telefone com DDD, estado escolhido numa lista de UF. Quem mora fora **não conseguia se cadastrar**.

**Decisões de arquitetura:**
- **Endereço obrigatório na tela do paciente**: país, rua, número e cidade, sempre; CEP, bairro e estado, para quem
  mora no Brasil. No cadastro feito pelo psicólogo continua opcional (ADR-012): ele nem sempre tem o endereço à mão,
  e é para isso que o link existe.
- **O formato é do país.** `core.enderecos.no_brasil(pais)` decide — país em branco conta como Brasil, que é o que
  todo cadastro antigo tem. A validação de telefone e CEP saiu do campo e foi para `Paciente.clean()`:
  - **no Brasil**, as regras de sempre: DDD + número (10 ou 11), CEP de oito números, UF da lista;
  - **fora**, nada brasileiro: código postal é texto de até 12 letras e números (o britânico tem letra e espaço),
    telefone vai de 6 a 15 números com o código do país (o teto do E.164), e o estado ou província é **texto
    livre** num campo próprio, `estado_exterior`. O `clean()` zera a UF de quem mora fora, e o estado de fora de
    quem mora aqui — os dois nunca convivem.
  - Responsável legal e contato de emergência aceitam telefone de qualquer país **sempre**: a mãe pode morar fora
    mesmo quando o paciente mora aqui.
- **Na tela, nada automático para quem é de fora.** Uma peça só (`components/_endereco_por_pais.html`), usada nas
  duas portas do cadastro: trocou o país, somem a máscara e a busca do CEP (o `base.html` agora pergunta na hora se a
  busca está ligada), a máscara de telefone e a lista de estados; aparece o campo livre de estado ou província, e o
  rótulo vira "Código postal". É conforto de tela — a regra está no servidor, e o `LimpaMascara` aprendeu a não
  arrancar as letras do código postal de fora (`campos_numericos()` passou a poder depender do que chegou).
- **País continua texto livre**, com "Brasil" de padrão. Lista de países seria mais uma lista automática, que é o
  que o usuário pediu para não ter.

## ADR-083 — Despesas da clínica em texto livre, e o fluxo de caixa do mês (substitui o catálogo da ADR-011)

**Contexto.** Rodada 50. As três perguntas de despesas que estavam abertas foram respondidas pelo usuário de uma vez:
"você mesmo digita qual é a despesa. ela pode ou não aparecer todo mês, vai ter a opção de colocar isso e a data de
vencimento dessa despesa e o valor dela. aí quando você pagar você marca como pago". E pediu o fluxo de caixa dentro
do financeiro, com sete números: receitas recebidas, a receber e total; despesas pagas, a pagar e total; resultado.

**Decisões de arquitetura:**
- **Sem catálogo.** A despesa é descrita por quem a tem. A ADR-011 propunha tipos com marca de dedutibilidade; a
  saída fiscal está fora do MVP, e classificar o que ninguém vai usar é atrito. Se o Carnê-Leão entrar, o tipo
  volta como campo **opcional** sobre a despesa que já existe — nada do que se grava hoje precisa mudar.
- **Despesa mensal é uma linha só; a ocorrência é cálculo.** `Despesa(descricao, valor, vencimento, mensal, fim)`.
  "Aluguel, todo dia 5" não vira doze registros: `financeiro.despesas.despesas_do_mes` calcula o que vence em cada
  mês, como a sessão prevista e a cobrança. Dia 31 em mês curto cai no último dia.
- **"Paguei" é a única coisa gravada por mês**: `BaixaDeDespesa(despesa, mes, pago_em, valor)`, uma por despesa por
  mês. O **valor fica na baixa** — reajustar o aluguel muda os meses em aberto, e não o que já saiu do caixa.
- Parar de pagar é **encerrar** ("este é o último mês"); excluir só serve a cadastro por engano, e é recusado se já
  houver mês pago — baixa é histórico financeiro, `PROTECT` como o pagamento.
- **Fluxo de caixa por competência**, como o resto do financeiro (ADR-062): a receita do mês é a das cobranças
  dele, recebida ou não; a despesa, a que vence nele. Mês fechado não muda quando o atrasado paga depois — só passa
  de "a receber" para "recebida". "A receber" inclui a **previsão** das sessões que a frequência ainda prevê
  (ADR-061), e a tela diz quanto é previsão. O resultado aparece duas vezes, com nomes diferentes: o **do mês**
  (tudo se cumprindo) e o **já realizado** (recebido menos pago).
- O financeiro virou três abas sobre o mesmo mês: **Receitas** (a tela que já existia), **Despesas** e **Fluxo de
  caixa**. Trocar de aba mantém o mês.
- Fora desta rodada: despesa em atraso **não** entrou no bloco de pendências do painel (ADR-072) — é decisão do
  usuário se conta do consultório é pendência clínica (P-88); comprovante anexo (N-06) segue adiado.

> ⚠️ **A aba criada aqui foi revogada pela ADR-103:** os blocos foram para as telas de que falam. As contas, a
> definição de presença e a escolha de abrir no mês continuam valendo.

## ADR-084 — Estatísticas numa aba própria; frequência e situação financeira na ficha; aniversariantes no painel

**Contexto.** Rodada 50. O usuário pediu gráficos — resultado previsto do ano, horário mais usado, dia com mais
sessões, presença ("26 de 26 sessões realizadas"), quantos semanais, quinzenais e avulsos — e disse estar em dúvida:
"se as estatísticas vão dentro de uma aba de cada tema ou se eu crio uma aba à parte". Pediu também, na ficha do
paciente, sessões presentes, ausentes e canceladas, e o status "em dia"; e um quadro de aniversariantes no painel.

**Decisões de arquitetura:**
- **Aba à parte, "Estatísticas"** — recomendação nossa diante da dúvida, fácil de desfazer. Razões: (1) o painel
  responde "o que eu faço agora" e as abas de tema são de **trabalho**; estatística é de **leitura**, e misturar as
  duas põe gráfico onde se quer botão (ADR-027 já dizia: gráfico na tela de análise, nunca no painel); (2) o
  retrato da clínica cruza temas — presença é agenda, resultado é financeiro —, e só `indicadores` pode olhar
  todos (regra 2); (3) um lugar só para procurar. O que é de **um** paciente fica na ficha dele.
- **Resultado previsto do ano**: doze fluxos de caixa (ADR-083) num gráfico — barras empilhadas de receita
  (recebida + a receber) e de despesa (paga + a pagar), e a linha do resultado. Cor cheia é o que aconteceu; cor
  clara, o previsto. Os meses à frente saem das mensalidades, das sessões previstas e das despesas mensais.
- **A conta da presença**, a mesma na aba e na ficha: presentes ÷ (presentes + faltas sem aviso + canceladas pelo
  paciente). O que **o profissional** cancelou e o que foi **remarcado** ficam fora — não dizem nada sobre a
  frequência do paciente, e a remarcada vira outra sessão, que aí conta. A tela mostra os cinco números e explica a
  conta: percentual sem denominador à vista engana.
- **Composição por frequência** é a foto de **hoje** (quem está em atendimento agora), e a tela diz isso; o resto é
  do ano escolhido.
- **Só dado administrativo** (I-10), e **nenhum nome de paciente vai para o JavaScript**: os gráficos recebem
  números e rótulos; a tabela de presença por paciente é HTML do servidor. Chart.js vem de CDN; sem internet, os
  números continuam na tela.
- **Na ficha do paciente**: quadro de frequência (presentes, ausentes, canceladas, remarcadas e o percentual) e a
  **situação financeira** — "Em dia" quando nada vencido está em aberto, a lista do que venceu quando há pendência,
  "sem cobrança combinada" quando não há o que acompanhar. A ficha é do app `pacientes`, que não pode importar
  agenda nem financeiro (regra 5): os números chegam por **template tag de `indicadores`**.
- **Aniversariantes do mês** no painel, por último — é lembrança, não tarefa (ADR-072). Só pacientes em
  atendimento; quem faz hoje vem destacado.

## ADR-085 — Anamnese: sub-aba opcional na ficha do paciente

**Contexto.** Rodada 50. "Quero que dentro do perfil de cada paciente também tenha um formulário de anamnese a ser
preenchido pelo psicólogo, mas isso é opção [...] é um recurso do sistema pra caso o psicólogo queira fazer anamnese."

**Decisões de arquitetura:**
- **Opcional de verdade.** Sub-aba "Anamnese" na ficha; enquanto ninguém escreve, **nada é gravado** — salvar em
  branco não cria registro. Nenhum campo é obrigatório e nada no sistema cobra a anamnese: não é pendência.
- **Doze temas em texto livre**, cada um com uma linha de roteiro: queixa principal, história da queixa,
  tratamentos anteriores, saúde geral, sono/alimentação/substâncias, história familiar, desenvolvimento e infância,
  escolaridade e trabalho, relacionamentos e rede de apoio, rotina e lazer, expectativas, observações. Um formulário
  só para adulto e criança: o tema "desenvolvimento" diz o que cabe em cada caso. Descartada a lista de opções
  fechadas — anamnese é entrevista, e o sistema não decide o que importa nela.
- **Edita-se**, ao contrário do registro de sessão (ADR-064): é roteiro de trabalho que se completa ao longo das
  primeiras sessões. `Anamnese` (uma por paciente) é `Auditado` — a trilha guarda *que* temas mudaram, nunca o
  conteúdo —, tem RLS e **protege o paciente contra exclusão** (ADR-048).
- Mora no app `prontuarios`: é dado clínico, e depende de `pacientes`, nunca o contrário.
- **Não entra no prontuário geral** que se entrega ao paciente (ADR-080), e a tela avisa. É o primeiro pedaço do
  registro de uso do psicólogo de que fala a P-84.

## ADR-086 — O financeiro lê em lote: uma carga por tela, e não uma consulta por cobrança

**Contexto.** Rodada 50. O usuário pediu muito mais dado fictício, e a semente passou a gerar meses de história —
cerca de 150 sessões, 100 pagamentos, 100 registros. Com isso o painel levou **43 segundos** e a aba de estatísticas,
**98**: 222 e 552 consultas ao banco. Não era defeito da semente; era o que qualquer clínica encontraria depois de
alguns meses de uso. O devido é cálculo (ADR-062), e o cálculo era feito cobrança a cobrança — cada uma perguntava ao
banco pela condição vigente do caso e pelos pagamentos dela. A latência daqui até o Neon (~0,2 s por consulta) só
tornou visível cedo um problema que em produção apareceria com volume.

**Decisões de arquitetura:**
- **`financeiro.servicos.carregar(de, ate)`** lê de uma vez casos (com pacientes, condições, desfechos e
  frequências), consultas cobradas do período (com pagamentos) e pagamentos de mensalidade. `cobrancas_do_mes`,
  `pagamentos_pendentes`, o fluxo do mês e o do ano calculam sobre essa `Carga`; quem pede doze meses carrega uma vez.
  As despesas têm a carga delas (`carregar_despesas`).
- **Os atalhos do caso aproveitam o que já veio**: `condicao_vigente`, `regra_aberta` e `desfecho_aberto` respondem
  da memória quando a relação foi trazida com `prefetch_related`, e continuam consultando o banco quando não foi —
  nenhuma chamada existente mudou de comportamento.
- **A previsão por sessão** (ADR-061) virou uma função só, `previsto_por_mes`, usada pelo painel e pelo fluxo: uma
  chamada a `sessoes_previstas` para o período inteiro, com a condição de cobrança saindo da carga.
- **Resultado medido** na mesma base: painel de 222 para 44 consultas (43 s → 8 s); estatísticas de 552 para 26
  (98 s → 5 s); fluxo de caixa de 58 para 19. O que resta é latência de rede do ambiente de desenvolvimento.
- **Não virou cache nem tabela de totais.** Continua valendo a regra de que o devido é derivado: nada novo é
  gravado, não há o que invalidar. Se um dia o volume pedir, o próximo passo é agregar no banco — não guardar saldo.
- A semente fica como **teste de carga de bolso**: rodar `semear --limpar` e abrir o painel mostra, em segundos, se
  alguma tela voltou a consultar o banco item a item.

## ADR-087 — Estatísticas abrem no mês; o ano é uma opção no topo (refina a ADR-084)

**Contexto.** Rodada 51. O usuário: "não seria melhor aparecer de cara a estatística do mês e ter a opção de ver a
do ano em algum botão em cima?" — e, sobre o que mostrar, "quero a opção que mostra as informações reais da clínica".

**Decisões de arquitetura:**
- **O mês é o padrão.** É a pergunta do dia a dia; o ano é a pergunta de quem parou para planejar. Um seletor
  "Mês · Ano" no topo, com setas para andar no período escolhido.
- **O retrato dos atendimentos segue o período** (presença, horário, dia, presença por paciente). A composição por
  frequência não segue: é a foto de hoje, e a tela continua dizendo isso.
- **O gráfico de dinheiro é sempre do ano** — doze barras e uma linha não cabem num mês — e fica embaixo do retrato
  nos dois modos (mesma ordem sempre, correção do usuário na Rodada 52); no modo mês, o mês escolhido vem em cor
  cheia e os outros esmaecidos. Os três cartões de dinheiro (receitas,
  despesas, resultado) só aparecem no modo ano: no mês esse número é o do fluxo de caixa, e um link leva até ele.
  Nada é repetido entre as duas abas (ADR-072).
- **"Informação real", não lista limpa:** no modo mês, a presença por paciente lista **todos** os pacientes em
  atendimento, e quem não teve sessão vem por último como "sem sessão no mês". Quem está encerrado não entra. No
  modo ano entra só quem teve sessão — o ano de quem começou em dezembro não é zero.

## ADR-088 — Navegação: a barra diz o nome, o topo diz o caminho, e as sub-abas acompanham o paciente

**Contexto.** Rodada 52. "Vamos deixar o modo de usar do sistema mais agradável": o usuário pediu o nome das abas ao
passar o mouse, e que entrar, sair e voltar — a uma aba ou a uma sub-aba — fosse fácil e lógico. Levantado o que
existia: barra só de ícones com tooltip; o nome da seção no topo sem link; a ficha do paciente com sub-abas que
levavam a telas de outras seções e lá **sumiam**, então voltar de "Documentos do Marcos" para "Anamnese do Marcos"
exigia passar pela lista de pacientes; e, no celular, a barra simplesmente não existia.

**Decisões de arquitetura:**
- **A barra abre ao passar o mouse** (ou ao receber foco pelo teclado) e mostra o nome ao lado de cada ícone; fecha
  ao sair. Abre por cima do conteúdo, que não se mexe — nada pula na tela. A aba da seção corrente fica marcada, e
  clicar nela é o "sair": volta à raiz da seção. No celular a barra vira uma faixa horizontal abaixo do topo, com
  rolagem, em vez de sumir.
- **O topo mostra o caminho**: a seção, como link para a raiz dela (`core.templatetags.navegacao.raiz_da_secao`,
  resolvido pelo nome do app — coisa de navegação, sem importar domínio), e depois o nome da página, que cada
  template declara em `{% block pagina %}`. É o "voltar um nível" que sempre está no mesmo lugar.
- **As sub-abas do paciente acompanham o paciente.** A mesma barra — Cadastro · Anamnese · Registros de sessão ·
  Prontuário geral · Documentos — aparece na ficha, na anamnese, nos registros de sessão dele, no prontuário geral
  e nos documentos dele. De qualquer uma se vai a qualquer outra, sem passar pela lista. É só navegação: os
  registros continuam na seção Prontuários e o prontuário geral, em Documentos (P-90 segue aberta); as sub-abas
  levam até lá com o paciente já escolhido.
- **Nomes que dizem o que a tela contém**: na ficha, a sub-aba chama-se "Registros de sessão", e o prontuário geral,
  "Prontuário geral". O nome da seção na barra lateral ("Prontuários") não mudou — é decisão do usuário (P-90).
- Botões "Voltar" e "Cancelar" foram conferidos: cada um leva ao lugar de onde se veio (a ficha, a agenda na
  semana da sessão, a lista); o "Ficha" avulso da lista de registros saiu, porque a sub-aba Cadastro faz isso.
- Fora desta rodada: lembrar a última sub-aba aberta por paciente (exige estado por navegador) e atalhos de teclado.

## ADR-089 — O visual do sistema: direção "Prancheta", num tema único

**Contexto.** Rodada 53. "O sistema está funcional, mas o visual está básico demais." O usuário pediu duas etapas antes
de mudar qualquer coisa: um **diagnóstico** do frontend e uma **exploração de quatro direções** estéticas da tela mais
usada (o painel), isolada do app (`../design-exploration/direcoes.html`, com screenshots). O diagnóstico: aparência
inteira de fábrica do Bootstrap, três variáveis de CSS, estilo espalhado em oito blocos e 64 atributos `style`;
hierarquia achatada (tudo é cartão de mesmo peso), tipografia sem voz, espaçamento uniforme, semáforo saturado de
etiquetas, três estilos de abas. As direções — Consultório (quente, serifada, arejada), Prancheta (fria, técnica,
densa), Noite (escura, hierarquia por luz) e Cartaz (alto contraste, letra grande) — usavam o **mesmo HTML**, para a
diferença vir só de hierarquia, tipografia e espaçamento. **O usuário escolheu a Prancheta.**

**Decisões de arquitetura:**
- **Um tema, num lugar só:** `templates/components/_tema.html`, incluído pelo `base.html` e pelo login. A regra é
  **variável primeiro, componente depois, tela nunca** — cor, fonte, raio e espaçamento saem de variáveis; os
  componentes do Bootstrap são ajustados uma vez; template nenhum deve precisar de cor ou fonte própria. É peça de
  template, e não arquivo estático, pelo mesmo motivo de `_folha_estilo`: sem build e sem `collectstatic` no caminho.
- **A direção, em regras:** IBM Plex Sans no texto e **IBM Plex Mono em horas, datas e valores**; base de 13 px,
  linhas de 28–34 px; marinho `#101a2b` na moldura, fundo `#eef1f5`, superfície branca, **um acento só** (cobalto
  `#1f57c9`) para link, ação principal e foco; borda de 1 px, raio de 2 px, **nenhuma sombra** — a única é a da barra
  lateral aberta, que flutua sobre o conteúdo.
- **Hierarquia por peso e posição, não por caixa colorida.** A etiqueta de situação virou contorno em mono, sem bloco
  de cor; só "atenção" tem fundo. Em lista, o nome é tinta e só a ação é azul. No painel, **a próxima sessão do dia**
  é a única linha destacada, e a que já passou recua — coisa que a tela antiga não fazia.
- **O que tem cor por significado continua tendo:** a agenda mantém amarelo (esperada), verde (realizada), azul
  (remarcada) e cinza (livre), como o usuário definiu (ADR-073, ADR-074), agora em tons do tema e com filete à
  esquerda. A **folha** de documentos e do prontuário continua serifada, de propósito: é papel, não é tela.
- **Aplicação em duas etapas.** Esta rodada troca o tema global — moldura, cartões, botões, etiquetas, tabelas,
  listas, abas, formulários, avisos — e ajusta painel, agenda e login. Fica para a próxima: tirar os `style` soltos
  dos templates, unificar os três estilos de abas e o navegador de período numa peça só, agrupar milhar nos valores
  em reais, e rever tela a tela o que ainda depende de classe utilitária de cor.
- **Dependência nova:** Google Fonts (IBM Plex). A tela pública de cadastro já sai com `Referrer-Policy:
  no-referrer` (ADR-081), então o token do link não vaza para lá. Sem internet, cai na fonte do sistema.

## ADR-090 — A Prancheta com mais cor e com resposta ao toque (refina a ADR-089)

**Contexto.** Rodada 54. Aplicado o tema, o usuário achou o resultado pálido e parado: "quero saturar mais as cores,
tá tudo muito claro, as ações também poderiam ser mais agradáveis na hora de clicar, talvez aumentar de tamanho,
brilhar mais [...] tá muito sem graça". A direção continua; o que muda é a intensidade e o comportamento.

**Decisões de arquitetura:**
- **Mais saturação, menos branco.** Acento de `#1f57c9` para `#1558f0`; verde, âmbar e vermelho de situação mais
  vivos; fundo da página um tom mais fundo (`#e3e9f2`) e bordas mais firmes, para os cartões brancos se destacarem.
  A etiqueta de situação deixou de ser só contorno: ganhou o fundo da própria cor. As cores de situação da agenda
  subiram de tom — amarelo, verde, vermelho e azul cheios, e não pastéis.
- **Alvo maior.** Botão comum com 36 px de altura e o pequeno com 30 px (eram ~28 e ~24); abas e campos também
  cresceram. Peso 600 no rótulo do botão.
- **Toda ação responde.** Ao passar o mouse, o botão sobe 1 px e acende (brilho da cor dele); ao clicar, afunda. O
  botão principal tem brilho permanente, e é o único. Linhas de lista e de tabela, cartões da agenda, abas e itens
  da barra lateral acendem ao passar; o item ativo da barra e a marca têm um halo. O foco pelo teclado virou um anel
  luminoso. Tudo em 120 ms, e desligado para quem pede menos movimento (`prefers-reduced-motion`).
- **Revisa a ADR-089 num ponto:** lá a regra era "nenhuma sombra". Fica assim: **sombra não separa blocos** — quem
  separa é borda e espaço —, **mas brilho é resposta a gesto e marca a ação principal**.
- Continua tudo em `components/_tema.html`: foram trocadas variáveis e regras de componente, e nenhuma tela.

## ADR-091 — Três refinamentos de interação, todos globais: card de navegação, entrada de página, linha inteira

**Contexto.** Rodada 55. O usuário pediu três refinamentos "aplicados de forma global (nos componentes ou classes
compartilhadas), nunca tela por tela", com requisitos de tempo, acessibilidade e robustez, e pediu que o resultado
fosse conferido com Playwright antes de ser mostrado.

**O caminho da transição de página, e por quê.** Verificado antes de implementar: a navegação **recarrega a página
inteira** — Django renderiza no servidor, não há htmx, Turbo nem troca de conteúdo por JavaScript (o único `fetch` é o
do ViaCEP). Logo não há "saída" a animar: a página antiga simplesmente some. Escolhida **animação CSS de entrada** no
conteúdo novo. A View Transitions API entre documentos foi descartada: só existe em Chromium e Safari recentes, faria
um crossfade da página inteira — moldura incluída — e, somada à entrada, animaria duas vezes.

**Decisões de arquitetura:**
- **Entrada:** `.conteudo > *` sobe 10 px e vai de opacidade 0 a 1 em **220 ms, ease-out**, só `opacity` e
  `transform`. Três regiões, **40 ms** entre elas — cabeçalho da página, primeiro bloco, e o resto junto; nunca item a
  item. `animation-fill-mode: backwards`, e não `both`: terminado o movimento o `transform` some, e `sticky` e menus
  voltam ao normal. **Sem JavaScript**: o estado normal do conteúdo é visível, então se a animação não rodar a página
  está lá. **A moldura não anima**: topo e barra são os mesmos em toda página, e animá-los faria o sistema piscar.
- **Card de navegação** é todo card cujo link cobre o card inteiro (`.stretched-link`) — `.card:has(.stretched-link)`,
  sem classe nova para lembrar. No hover e no `:focus-visible`: borda de 2 px na cor de ação, nítida (1 px de borda +
  1 px de `box-shadow` sólido, **sem desfoque**, nada de halo); título um degrau mais pesado e texto de apoio um
  degrau mais contrastado; `scale(1.02)` por `transform`, que não empurra vizinho; **180 ms ease-out**; no `:active`
  recua a `.99`. Dentro dele o botão perde o brilho e só se enche da cor: quem responde é o card.
- **Linha que leva a algum lugar** — a de paciente entre elas — é toda linha de tabela, item de lista ou de grupo que
  tenha um link (`:has(a[href])`). A linha inteira ganha o fundo `--tinta-fundo-leve` (7% da cor principal sobre a
  superfície, por `color-mix` dos tokens existentes — cor cheia cansa numa lista longa) e a cor cheia aparece num
  detalhe só, o **filete de 3 px à esquerda**. **130 ms ease-out**, cursor `pointer`, o mesmo no foco pelo teclado
  (o anel vai para a linha). Um script de 15 linhas no `base.html` torna a área toda clicável; sem ele o link
  continua funcionando. Não intercepta link, botão, campo, menu, tecla modificadora nem seleção de texto.
- **Estado próprio não some:** a próxima sessão do painel mantém o fundo e o filete mais largo dela no hover;
  etiquetas de situação têm fundo próprio e não são tocadas.
- **Contraste medido sobre o fundo do hover** (WCAG AA pede 4,5:1): nome 16,5 · texto de apoio 6,5 · azul de ação
  5,1 · verde 6,1 · vermelho 4,5. O **âmbar reprovava** (3,5 — e 3,8 já sobre branco, defeito da ADR-090): o token
  `--atencao` foi de `#c46a00` para `#a05200`, que passa nos três fundos em que aparece.
- **Achado:** o Bootstrap pinta o hover de `.table-hover` com uma sombra interna cinza por baixo da célula, que
  brigava com o fundo do tema. Neutralizado no tema, uma vez.
- **`prefers-reduced-motion`:** sem animação de entrada, sem escala e sem transição — fica só a troca de cor,
  instantânea. Conferido por Playwright: animação `none`, escala 1,000, transição 0 s.

## ADR-092 — O financeiro do mês numa tabela só

**Contexto.** Rodada 56. O usuário: "no financeiro as informações dos pagamentos do mês repetem informações que estão
em cobranças do mês [...] faça de um jeito que continue visível e fácil de entender quais atendimentos estão pagos e
quais estão pendentes". As duas tabelas mostravam o mesmo pagamento duas vezes, de ângulos diferentes — a de cima por
cobrança, a de baixo por data de recebimento. É a regra da ADR-072 (cada coisa uma vez) aplicada ao financeiro.

**Decisões de arquitetura:**
- **Sai a tabela "Pagamentos recebidos no mês".** O que só ela tinha foi para dentro da linha da cobrança: **quando
  e como foi pago** (coluna "Pagamento": data e forma; valor de cada um quando há mais de um; observação), e o
  **desfazer** de um lançamento por engano, num menu "⋯" da própria linha, com confirmação.
- **Pago e pendente se separam por posição, peso e filete — não só pela etiqueta.** A ordem é: pendente (venceu e
  não foi quitado), a vencer, pago. A linha pendente tem filete âmbar à esquerda, que o hover não apaga (ADR-091); a
  paga recua para o tom de apoio. Pagamento parcial diz quanto falta.
- **Filtros com contagem** no cabeçalho — Todas · Pendentes · A vencer · Pagas —, para saber o tamanho de cada grupo
  antes de abrir. Os três números do topo continuam sendo do mês inteiro, qualquer que seja o filtro.
- **O que a tabela antiga mostrava e a nova não alcança**: dinheiro que entrou neste mês por cobrança de **outro**
  mês. Não volta como tabela: uma linha no rodapé diz de que meses veio e quanto, com link para cada um. Cada
  pagamento aparece na cobrança a que se refere — num lugar só.
- Excluir um pagamento volta ao mês **da cobrança**, e não ao mês em que ele foi pago: é lá que a linha está.
- A linha pendente é clicável por inteiro e leva a "registrar pagamento" (ADR-091); a paga não leva a lugar nenhum,
  e por isso não tem cursor de mão.

## ADR-093 — O valor só se pergunta na sessão avulsa (refina a ADR-070 e a ADR-074)

**Contexto.** Rodada 57. Pela ADR-074, o campo "valor desta sessão" sumia para quem paga mensalidade, mas continuava
aparecendo na sessão da frequência de quem paga **por sessão**. O usuário corrigiu: "isso só deveria acontecer com
sessões avulsas, pois sessões que já estão previamente combinadas já se sabe o valor, tanto em regime de mensalidade
quanto em regime de pagamento sessão a sessão. Cadastrar a de sessão a sessão só gera uma nova pendência de cobrança
na aba do financeiro. Quando cadastro sessão em regime de mensalidade não gera nova cobrança, pois já tem a cobrança
lá no financeiro, pago ou não."

**Decisões de arquitetura:**
- **O campo de valor existe só na sessão avulsa** — a marcada fora da frequência, que é onde o valor pode ser outro
  (a extra do mensalista, a de quem marca sem regularidade). É o que a ADR-070 quis desde o começo.
- **Sessão que já estava combinada não pergunta nada:** a da frequência e a **data nova de uma remarcação**, que é a
  mesma sessão em outro dia. O motor não muda — o devido já era cálculo (ADR-062, ADR-063): por sessão, a cobrança
  nasce da condição vigente no dia; na mensalidade, a sessão não gera cobrança porque a do mês já existe.
- **No lugar do campo, a tela diz o que vai acontecer no financeiro:** "Valor combinado: R$ 200,00 por sessão. Sendo
  cobrada, ela entra no financeiro como pagamento pendente" ou "Mensalidade de R$ 700,00: esta sessão já está na
  mensalidade do mês e não gera cobrança nova". É a pergunta que o psicólogo tem na cabeça ao cadastrar.
- **Sem valor combinado, a tela avisa** que a sessão não gera cobrança e manda combinar o valor na ficha. Descartado
  manter o campo como remendo para esse caso: o valor combinado tem um lugar só, a condição de cobrança do paciente.
- Na tela de corrigir uma sessão já cadastrada vale a mesma regra: o campo só aparece se ela for avulsa de verdade.

## ADR-094 — Cadastro do psicólogo: conta curta, assinar ou testar 7 dias, e o quiz já dentro (revoga parte da ADR-036, refaz a ADR-071)

**Status:** ✅ Aceita — Rodada 58.

**Decisão do usuário:** o psicólogo cria a conta "com informações de login e CRP logo no início"; em seguida, "se
quiser assinar de uma vez, com informações de pagamento; se não, com possibilidade de **teste grátis de 7 dias**".
Ao entrar na plataforma, "surge um quiz para ele responder e personalizar a experiência": PF ou PJ ("pra ele ter
acesso à API de nota fiscal caso seja PJ"), a abordagem — "ele vai escrever à mão", podendo ter **mais de uma** —,
outra área em que atue ("avaliação neuropsicológica, por exemplo"), nome completo, CPF, CNPJ se tiver, telefone,
se atende presencial e/ou online e, atendendo presencial, o endereço.

**O que isto revoga.** A ADR-036 dizia "sem teste gratuito", e o ganho dela era não existir conta abandonada com
prontuário dentro. Com o teste, esse problema **volta** — ver P-91. Os meios de pagamento da ADR-036 (cartão e PIX
Automático, sem boleto) continuam valendo. Da ADR-071 ficam o mecanismo (cada pergunta grava o que coletou,
`quiz_concluido_em`, o sistema trancado até o fim); mudam a ordem, as perguntas e a abordagem.

**Decisões de arquitetura:**
- **Três tempos, nesta ordem:** criar conta (e-mail, senha, CRP) → escolher entre assinar e testar → quiz. O CRP
  continua na porta porque é condição de entrada (ADR-044). Nome, CPF e telefone saíram para o quiz: pedir documento
  antes de a pessoa ver o produto era o maior atrito do cadastro.
- **Nome, CPF e telefone são vazios no banco até o quiz** — e obrigatórios nas duas telas que os gravam (quiz e
  perfil). CPF vazio é `NULL`, não `""`: a coluna é única, e duas contas a meio caminho colidiriam. Como o sistema só
  abre depois do quiz, nenhum documento sai sem eles. Ninguém conclui o quiz pulando pergunta pela barra de endereço.
- **CPF repetido é recusado pelo banco, e a tela traduz** (`contas.views.GravaSemRepetir`). O formulário não tem
  como conferir antes: dentro do sistema o RLS esconde as outras contas (ADR-046), e a consulta responderia sempre
  "não existe". Foi o teste que mostrou — a primeira versão conferia no formulário e dava erro 500.
- **Abordagem escrita à mão, quantas forem** (`abordagens`, lista em JSON), e **outras áreas de atuação**
  (`outras_areas`). A lista fechada da ADR-071 saiu; a resposta antiga foi levada para a lista nova na migração. O
  campo compartilhado é `core.formularios.ListaDeTextos` + `components/_lista_de_textos.html`: uma caixa por item,
  sem lista pronta, funciona sem JavaScript.
- **O endereço só é perguntado a quem atende presencialmente.** Quem atende só online termina uma pergunta antes.
  Nenhuma forma de atendimento vem marcada: o "presencial" que o banco tem por padrão não é resposta de ninguém.
- **PJ é a chave da nota fiscal** (`Psicologo.emite_nota_fiscal`). A integração de NFS-e ainda não existe; quando
  existir, é por essa propriedade que ela se abre. PJ sem CNPJ e PF com CNPJ continuam recusados (ADR-067).
- **Novo app `assinaturas`**, que não toca dado clínico (S-03) e depende só de `core` e `contas`. `Assinatura` é uma
  por psicólogo, com RLS. Estados no ar: `TESTE` e `ATIVA`; os demais da ADR-038 entram com a cobrança de verdade.
- **O fim do teste é calculado**, não gravado por tarefa agendada: passado o prazo, a conta já está com o teste
  encerrado, sem depender de nada ter rodado. O teste é **um por conta** — e conta é um CRP, que é único.
- **Teste encerrado tranca tudo, menos a tela da assinatura e a saída. O dado fica onde está.** O que acontece com
  ele depois é a P-91; até lá, nada é apagado.
- **`AssinaturaMiddleware`** vem depois do escopo e antes do quiz. Conta sem assinatura e com o quiz respondido
  passa: é a conta criada por código (semente, teste), que `create_user` já entrega completa pela mesma razão. A tela
  de criar conta nunca produz uma conta assim.
- **Dado de cartão nunca é digitado no Hamilton.** Fato levantado: o Asaas tem checkout hospedado para assinatura
  recorrente (`POST /v3/checkouts`, `chargeTypes: RECURRENT`, cartão e PIX, com `successUrl`/`cancelUrl`) e PIX
  Automático com cobrança recorrente. A tela de pagamento só pergunta o **meio**; com o Asaas ligado (S-01), o botão
  leva à página deles e quem ativa a assinatura é o webhook de pagamento confirmado.
- **Hoje o pagamento é simulado**, e só fora de produção: `ASSINATURA_SIMULADA` nasce de `DEBUG`, então não há `.env`
  que ligue no ar um botão que ativa a assinatura sem cobrar. Com a simulação desligada, o `POST` responde 404.
- **O preço não é inventado.** `ASSINATURA_VALOR_MENSAL` vazio: a tela diz "cobrança mensal" e mais nada (P-92).
- Durante o teste, o prazo fica à vista no alto de toda tela, com o link para assinar.
- ⚠️ Pendência técnica para a S-01b: o webhook do Asaas atualiza a assinatura **sem** psicólogo autenticado. Isso
  pede uma policy endereçada ao papel da web, como a do convite de cadastro (ADR-081) — não o afrouxamento do RLS.

## ADR-095 — O horário de atendimento se escolhe no cadastro do paciente

**Status:** ✅ Aceita — Rodada 60.

**Decisão do usuário:** "Quando eu cadastro um paciente eu não consigo escolher o horário que vou atender esse
paciente e portanto não aparece na agenda. O que deve acontecer é que eu devo cadastrar meus horários livres na aba
de horário e, quando eu cadastrar um paciente, eu ter que preencher um horário livre meu com o horário do paciente.
Aí na hora de cadastrar o paciente vai ter o quadrado pra colocar a informação do horário, mostrando meus horários
livres ou a possibilidade de um novo horário não cadastrado enquanto livre, para aquele paciente."

**O que havia.** A frequência (ADR-053) já existia, com colisão e grade — mas numa tela à parte, aonde só se chegava
pela ficha, **depois** de cadastrar. Quem cadastrava e parava ali ficava com um paciente sem sessão prevista, fora
da agenda, sem nada na tela dizendo por quê.

**Decisões de arquitetura:**
- **O bloco "Horário de atendimento" mora dentro de "Novo paciente"** e é **obrigatório responder**: toda semana, a
  cada duas semanas, ou "sem horário fixo — marco cada sessão à parte" (o avulso da ADR-053 continua existindo, mas
  passa a ser uma escolha dita, não um esquecimento). Nada vem marcado.
- **Os horários livres são os da aba Horários, menos o que já tem paciente fixo** (`agenda.grade.vagas_da_semana`),
  de hora em hora a partir do começo de cada bloco — o mesmo desenho dos horários livres do calendário (ADR-073) —
  e só onde cabe uma sessão da duração padrão do perfil. Escolher um deles o **preenche**: ele some da lista.
- **Dia da semana e horário são campos sempre à vista; os horários livres são atalhos que os preenchem** (rodada
  61). A primeira versão mostrava só a pergunta da frequência e escondia o resto até ela ser marcada — o usuário
  abriu a tela e disse "você ainda não colocou o dia e horário da semana". Só somem com "sem horário fixo".
- **Outro horário é só digitar** dia e hora que não estavam entre os livres, para o paciente que só pode num horário
  que o psicólogo não tinha declarado. A grade continua sem bloquear nada (ADR-056); quem recusa é a colisão.
- **Na agenda, o horário livre some e o atendimento aparece no lugar** (confirmado pelo usuário na rodada 62). Não é
  código novo: o cartão "livre" do calendário sempre foi calculado — a grade menos o que tem sessão (ADR-073) —, então
  basta a frequência nascer junto com o paciente. Um teste de ponta a ponta, pelo cadastro, passou a garantir isso.
- **Horário já ocupado é recusado e nem o paciente é gravado**: cadastro, cobrança, contatos e frequência são uma
  transação só. A tela volta com o que foi digitado e o nome de quem ocupa o horário.
- O horário de outro paciente, digitado ou mandado num `POST` editado à mão, cai na mesma checagem de colisão.
- **A regra vale da data da primeira sessão em diante** — ou de hoje, se ela já passou (ADR-022: o passado não
  ganha previsão).
- **Horário meio livre de quinzenal não é oferecido.** A semana alternada existe, mas oferecê-la pediria escolher
  também *qual* semana. Esse caso segue por "outro horário", onde a checagem de colisão decide.
- **A seta de dependência não se inverte.** `atendimentos` depende de `pacientes`, nunca o contrário — então
  `pacientes.cadastro` só define o **encaixe** (um registro de blocos: template, `is_valid`, `salvar`, `recusar`), e
  `atendimentos` se registra nele no `ready()`. A tela do paciente não importa nada de agenda.
- Trocar o horário depois continua na ficha, na tela de frequência — que ainda pede dia e hora digitados. Levar os
  horários livres também para lá é melhoria natural, não feita nesta rodada.

## ADR-096 — Na ficha do paciente, a aba Documentos é o arquivo dele

**Status:** ✅ Aceita — Rodada 63.

**Decisão do usuário:** "Eu quero que na aba de pacientes, no perfil de cada paciente, tenha armazenado os documentos
produzidos sobre aquele paciente. Então se eu produzir um relatório psicológico sobre um paciente, esse relatório
fica armazenado nos documentos do paciente, no perfil dele." O usuário não sabia se isso já existia.

**O que havia.** Existia pela metade. O documento já nascia ligado ao paciente (ADR-076) e a ficha já tinha a sub-aba
"Documentos" (ADR-088), mas a tela era a aba geral com um filtro: abria com o texto das normas, o cartão do prontuário
e todos os modelos, as sub-abas do paciente apareciam **no meio** da página, e os documentos guardados dele ficavam
no fim, depois de tudo. Quem abria a aba não via arquivo nenhum.

**Decisões de arquitetura:**
- **A mesma view, dois desenhos.** Com paciente, a página é a ficha dele: nome, sub-abas no alto e, logo abaixo,
  **"Documentos de <paciente>"** — rascunhos e emitidos, com abrir, continuar e baixar em PDF ou DOCX. Só depois vêm
  os modelos, sob "Produzir um documento sobre <paciente>". Sem paciente, a aba geral continua como era.
- **O cartão do prontuário geral não se repete** dentro da ficha: ele tem a própria sub-aba.
- O caminho no topo passa a ser "Pacientes › <paciente> · Documentos", e o "Voltar" do documento emitido leva ao
  arquivo do paciente, não à aba geral.
- A tabela virou um pedaço só (`documentos/_lista.html`), usado nos dois desenhos.
- Nenhum dado novo: `Documento.paciente` já guardava o vínculo. O que mudou foi a tela dizer isso.

## ADR-097 — Cantos arredondados, em escala

**Status:** ✅ Aceita — Rodada 64.

**Decisão do usuário:** "os quadrados e cards estão muito pontudos, eu gostaria deles mais arredondados".

**Decisões de arquitetura:**
- O tema tinha **um** raio, de 2 px, em tudo. Passa a ter uma escala de três: `--raio-controle` (6 px) no campo,
  botão, aba-pílula; `--raio` (10 px) no cartão, tabela, alerta e menu; `--raio-grande` (14 px) no painel que
  agrupa cartões. Quanto maior a caixa, mais macio o canto — a curva acompanha o tamanho, em vez de disputar com ele.
- **Selo e barra de progresso viram pílula** (999 px), porque a forma diz o que eles são. O quadradinho de marcar
  fica em 4 px e o botão de escolha única volta a ser redondo.
- **Nada de `overflow: hidden` no cartão.** Seria o jeito curto de o conteúdo respeitar a curva, e comeria o menu
  de três pontos do financeiro (ADR-092), que abre de dentro dele. Em vez disso, o primeiro e o último filho herdam
  o raio, e a tabela colada no pé arredonda as células das pontas.
- Continua valendo a regra do tema: **variável primeiro, componente depois, tela nunca**. Nenhum template mudou.

---

## ADR-098 — Agenda e Horários são uma seção só

**Status:** ✅ Aceita — Rodada 65.

**Decisão do usuário:** "tornar a aba de agenda e horário numa aba só, provavelmente a aba de horários é uma sub-aba
dentro da aba de agenda".

**Decisões de arquitetura:**
- A barra lateral perde a entrada "Horários". A Agenda ganha duas sub-abas: **Agenda** (o que acontece) e **Meus
  horários** (a grade que o psicólogo declara). São a mesma pergunta vista de dois lados — a grade é o que faz a
  agenda saber o que está livre (ADR-095).
- A tela de horários passa a morar em `/agenda/horarios/`, e a rota antiga `/horarios/` redireciona para lá: link
  guardado ou favoritado não quebra.
- Os **apps continuam dois** (`agenda` tem a grade e a regra de frequência; `atendimentos`, a consulta): a
  arquitetura não muda porque a navegação juntou. O que muda é `raiz_da_secao`, onde `agenda` passa a apontar para
  a agenda — quem está nos horários está na seção Agenda.

---

## ADR-099 — A despesa tem categoria, e a categoria é a do carnê-leão

**Status:** ✅ Aceita — Rodada 66.

**Decisão do usuário:** "quero que você olhe no carnê-leão do eCAC quais despesas realmente um psicólogo pode
colocar na parte de despesas, para que na hora de cadastrar as despesas já tenha as opções pré-definidas do que pode
ser cadastrado, assim as pessoas não colocam coisas que não podem ser descontadas de verdade e não escrevem errado".

**O que havia.** A despesa era só texto livre (ADR-083). O psicólogo escrevia "gasolina", o sistema aceitava, somava
no fluxo de caixa e dava a entender que aquilo abatia imposto. Não abate.

**Fatos levantados** (Receita Federal, "Carnê-leão · Deduções", e art. 68 do RIR/2018 — Decreto 9.580/2018,
consultados em 27/09/2026):
- deduz-se da receita do trabalho não assalariado a remuneração paga a terceiros **com vínculo** e os encargos, os
  emolumentos pagos a terceiros, e as **despesas de custeio** necessárias à percepção da receita e à manutenção da
  fonte produtora — aluguel de sala, água, luz, telefone, material de expediente ou de consumo, contratação de pessoal;
- **não** se deduz transporte, combustível, estacionamento, IPVA, seguro e manutenção de veículo (a exceção é o
  representante comercial autônomo), depreciação de bens, conserto e reforma de imóvel próprio, arrendamento mercantil;
- congresso, seminário e publicação da área entram quando necessários à atividade e à especialização, guardados nota
  e certificado;
- quem atende no imóvel em que mora pode levar uma fração das contas dele quando não dá para separar o que é do
  trabalho — a Receita admite a quinta parte;
- a dedução do mês é **limitada ao rendimento recebido no mês**, e o excedente passa para os meses seguintes até dezembro;
- contribuição mensal a entidade de classe **não** é despesa de custeio, segundo a Receita.

**Decisões de arquitetura:**
- Nasce `financeiro/carne_leao.py`: o catálogo com código, nome, grupo, dedutibilidade e a explicação de cada
  categoria. É **regra fiscal, não regra de produto** — quando a Receita mudar, muda-se esse arquivo e a tela toda
  acompanha. A fonte e a data da consulta ficam na tela (ADR-033).
- Quatro dedutibilidades, não duas: **entra**, **entra em parte** (a casa que também é consultório), **não entra** e
  **confirme com a contabilidade**. A terceira categoria é a honesta para supervisão, anuidade do CRP e "outra": a
  norma não as nomeia, e fingir certeza aí seria pior que não ter categoria. Fecha em parte a P-28.
- **Na dúvida, não soma.** "Confirme" não entra no total dedutível: o sistema erra para o lado de não prometer
  abatimento que a Receita pode recusar.
- A **descrição livre continua** ao lado da categoria: "aluguel" dele pode ser "sala da terça com a Bete", e nenhum
  catálogo escreve isso por ele. A categoria diz o que a Receita faz; a descrição, o que é aquilo na vida dele.
- A tela de despesas ganha o total **"entra no carnê-leão"**, separado do total que saiu do caixa, e a lista mostra
  a categoria com um aviso no que não deduz.
- O sistema **não apura**: ele organiza, mostra a regra com a fonte, e diz que quem apura é o psicólogo. O limite
  mensal (dedução até o rendimento do mês) é informado, não calculado — ver P-95.

---

## ADR-100 — Configurações: despesas opcionais e troca de regime com data

**Status:** ✅ Aceita — Rodada 67.

**Decisões do usuário:** "as despesas são personalizáveis também, no sentido de que o psicólogo, na hora do quiz de
entrada no sistema, pode colocar a opção de se ele quer que tenha despesas no sistema dele ou não. Caso ele mude de
ideia depois, ele pode ir em configurações e adicionar despesas"; "outra coisa que pode ser mudada em configurações é
se a pessoa quiser mudar sua conta de PF pra PJ"; "quando a pessoa alterar isso, o sistema vai contar até aquele
ponto os registros financeiros da maneira que o status pede, mas a partir da mudança o financeiro vai mudar".

**Decisões de arquitetura:**
- Nasce a tela **Configurações**, separada do perfil: o perfil é **identificação**, configurações é **o que o
  sistema faz**. Ela fica na barra lateral, ao lado do perfil.
- **`Psicologo.usa_despesas`.** Perguntado no passo do regime, no quiz. Desligado, somem as abas Despesas e Fluxo de
  caixa, e as telas recusam até por link guardado — mas **nada é apagado**: religar devolve tudo onde estava. O fluxo
  de caixa sem despesa seria a aba de receitas outra vez.
- **A troca de regime tem data e vira histórico** (`MudancaDeRegime`, append-only, com RLS). `regime_em(dia)`
  responde qual regime valia num dia: até a véspera, o antigo; do dia marcado em diante, o novo. É a mesma escolha
  da condição de cobrança (ADR-022) e pelo mesmo motivo — o recibo emitido em maio saiu como pessoa física, e nenhuma
  tela deve reescrever isso.
- Virar PJ pede **CNPJ e razão social** (o CRP da empresa é opcional); voltar para PF **limpa** os três, porque PF
  com CNPJ é recusado desde a ADR-067. A troca não vale para trás.
- **O que muda depois da troca: o documento do pagamento, e só ele.** Perguntado ao usuário na rodada 67, ele
  escolheu a opção mais estreita: antes da data, recibo de pessoa física; a partir dela, nota fiscal de serviço no
  nome da empresa. **Cobrança, agenda, prontuário e despesas não mudam.** É a mudança que a lei força, e nada além
  — o que evita ao Hamilton inventar regra de apuração de empresa, que é trabalho do contador do psicólogo.
- Disso decorre que a emissão de nota fiscal (P-94) é o que falta para a troca ficar completa: até lá, a conta PJ
  troca o regime e os dados que saem nos documentos, mas o documento em si continua sendo o recibo.

---

## ADR-101 — O roteiro da anamnese é do psicólogo

**Status:** ✅ Aceita — Rodada 68.

**Decisão do usuário:** "na parte de anamnese ela precisa ser editável, ou seja, terão os blocos que já estão lá mas
tem como adicionar mais blocos com tipos de temas e assuntos para que o psicólogo possa personalizar a anamnese".

**Decisões de arquitetura:**
- **Tema virou dado.** A ADR-085 tinha doze campos fixos no banco — bons temas, mas de quem escreveu o sistema.
  Agora são `TemaDeAnamnese`, do psicólogo, e o texto é `RespostaDeAnamnese`, do paciente. Os doze viram a
  **sugestão inicial** (`prontuarios/temas.py`), criada na primeira vez que ele abre uma anamnese.
- **O tema é do psicólogo, não do paciente.** É o que faz dele um roteiro: acrescentar "História espiritual" numa
  ficha o põe em todas as outras. O que é de cada paciente é a resposta.
- **Arquiva-se, não se apaga.** Tema fora do roteiro pode ter texto escrito em paciente antigo; apagá-lo levaria o
  texto junto. Arquivado, ele some da anamnese em branco e continua aparecendo onde já foi respondido — e a
  `PROTECT` na resposta garante isso no banco.
- **A migração leva o que já estava escrito**: cria os doze temas de quem já tinha anamnese e transforma cada campo
  preenchido em resposta, na ordem. Campo em branco não vira resposta — anamnese pela metade continua pela metade.
  A ordem das operações importa: tabelas novas, cópia, e só então os campos antigos saem.
- **Mexer no roteiro acontece na própria anamnese**, que é onde ele percebe o que falta, e pelo mesmo formulário: o
  que já estava digitado volta junto ao acrescentar, arquivar ou mover um tema.
- **A trilha de auditoria continua acusando a edição** e quais temas mudaram, nunca o conteúdo (ADR-085). O texto
  mora na resposta, que não é auditada; o serviço registra a alteração na anamnese.

## ADR-102 — Quatro sub-abas no paciente, e Documentos sai da barra

**Status:** ✅ Aceita — Rodada 70.

**Decisões do usuário:** "dentro de pacientes tem a aba de registro de sessão, na verdade quero que ela se chame
prontuário mesmo"; "a aba de prontuário geral não vai estar separada, ela vai estar dentro de documentos"; "como
existe uma aba de documentos dentro de cada paciente, a aba principal de documentos seria desnecessária, e ocuparia
muito espaço na barra de tarefas (e eu tenho que me preocupar se a barra vai ficar cheia de abas na versão pra
celular)".

**Decisões de arquitetura:**
- A ficha tem **quatro** sub-abas: Cadastro · Anamnese · **Prontuário** · Documentos. "Registros de sessão" era o
  nome de quem escreveu o sistema; "prontuário" é como o psicólogo chama aquilo, e é o que a ADR-080 já dizia ser —
  o prontuário do dia a dia.
- **O prontuário geral perde a aba e vira o primeiro cartão de Documentos**, com largura dobrada, antes dos modelos.
  A separação que a ADR-080 quis — "não confundir qual dos dois estou fazendo" — continua de pé, e agora pelo lugar:
  o que se escreve sessão a sessão está em Prontuário, o que se entrega está em Documentos. A tela do prontuário
  geral continua existindo e marca a aba Documentos como aberta.
- **Documentos sai da barra lateral.** Todo documento é sobre um paciente, então a porta dele é a ficha. A visão de
  todos continua existindo, a um clique de dentro da ficha ("ver os de todos os pacientes") — nenhuma tela foi
  apagada, só deixou de ocupar a barra.
- A barra fica com **sete seções** e cabe na faixa do celular sem rolagem: foi o que o usuário pediu para preservar.
- **As sub-abas sobem para o topo da ficha**, acima das duas colunas. Estavam dentro da coluna da direita, que no
  celular vai para o fim da pilha — a navegação do paciente ficava soterrada embaixo de tudo.

## ADR-103 — Cada estatística ao lado do assunto de que ela fala (revoga a aba da ADR-084)

**Status:** ✅ Aceita — Rodada 71.

**Decisão do usuário:** "a aba de estatísticas vai desaparecer, mas as estatísticas que estão nela aparecerão em
outros lugares" — o resultado financeiro no financeiro, a presença por paciente em pacientes, os gráficos de
horário, dia e frequência na agenda, e "como a clínica funcionou" no painel. "Todas essas estatísticas mostram
tanto do mês quanto o do ano."

**Por que a aba existia, e por que sai.** A ADR-084 a criou para não inchar o painel, e a ADR-087 fez com que
abrisse no mês. O problema não era o conteúdo: era a distância. Para saber se um paciente estava faltando, o
psicólogo saía de Pacientes e ia a outra aba; para saber quanto o mês ia render, saía do Financeiro. Cada número
vivia longe da tela em que ele muda alguma coisa — e a barra pagava uma seção por isso (ADR-102).

**Decisões de arquitetura:**
- **Quatro blocos, quatro telas.** Painel: presença e atendimentos em curso ("como a clínica funcionou"). Agenda:
  horário mais usado, dia mais cheio, sessões por horário, sessões por dia da semana e atendimentos em curso pela
  frequência. Pacientes: presença do período e a tabela paciente a paciente. Financeiro (fluxo de caixa): receitas,
  despesas e resultado, com o gráfico do ano.
- **`montar()` vira quatro funções.** Calcular tudo numa chamada só fazia sentido quando tudo aparecia junto; agora
  quem abre a agenda pagaria pela presença por paciente sem vê-la. Cada tela pede o seu bloco.
- **`indicadores/periodo.py`: o período é um objeto, e o seletor é um pedaço de template só.** As quatro telas lêem
  a URL do mesmo jeito (`?mes=2026-09` ou `?periodo=ano&ano=2026`, com o mês corrente por padrão — ADR-087) e
  mostram o mesmo controle. O seletor **guarda os outros parâmetros da URL**: trocar para o ano na lista de
  pacientes não pode jogar fora o filtro de encerrados que estava aplicado.
- **Um arquivo de gráficos** (`indicadores/_graficos.html`), incluído por quem tem gráfico na tela, que desenha só o
  que encontra. Sem internet, o Chart.js não carrega e nada quebra: os números ao lado continuam lá.
- `indicadores` continua sendo o app que depende de todos e de quem ninguém depende — agora **os outros apps o
  importam** nas views. Isso inverteria a regra 2 se `indicadores` fosse domínio; ele não é: é a camada de leitura,
  e quem a chama é a tela, nunca o modelo. Nenhum app passou a depender de `indicadores` em regra de negócio.
- A rota `/estatisticas/` deixa de existir, e a barra fica com **seis seções** mais perfil e saída.

## ADR-104 — O painel diz quantas pendências há; a lista abre a pedido

**Status:** ✅ Aceita — Rodada 72.

**Decisão do usuário:** "no painel tem as pendências, mas quero deixar mais visualmente agradável. O quadrado de
pendências terá apenas o nome das pendências com a quantidade de cada uma — tipo '25 sessões esperando cadastro',
'17 pagamentos pendentes', '12 prontuários para escrever' —, mas não aparece a lista longa. O que vai acontecer é
que vai ter a opção de expandir detalhes, e aí sim vai aparecer uma por uma."

**Decisões de arquitetura:**
- Cada tipo de pendência é **uma linha**: o número, o que é, e o link para a seção. A lista item a item mora dentro
  dela e abre com um clique. Com 54 pendências, a versão anterior despejava 54 linhas e enterrava o número que
  importa — e o painel, que responde "o que eu faço agora" (ADR-072), virava uma parede de texto.
- **`<details>` nativo, não JavaScript.** Abre e fecha sem script nenhum, o navegador cuida do teclado e do leitor
  de tela, e quem imprime leva o que estiver aberto. O mesmo princípio da ADR-091: o conteúdo não depende de script.
- O número usa a fonte monoespaçada e a cor de atenção — é ele que se lê primeiro, antes do rótulo.
- Nada muda no que a view calcula: as três listas continuam vindo inteiras (ADR-074), só que fechadas.

---

## ADR-105 — A conta mora no topo; a barra é só do trabalho

**Status:** ✅ Aceita — Rodada 72.

**Decisões do usuário:** "tem o nome da psicóloga no topo do painel, e quando você passa o mouse por cima aparece
'meu perfil'… assim a aba de meu perfil na barra some"; "a aba de configurações fica do lado do nome da psicóloga, e
dentro dela tem a sub-aba sair. Assim a aba de configurações e sair somem da barra".

**Decisões de arquitetura:**
- **O nome é o caminho para o perfil, e diz isso.** Ao passar o mouse, um balão "Meu perfil" aparece abaixo do nome.
  É a mesma ideia da barra lateral, que revela o nome de cada ícone (ADR-088) — e por isso não precisa de legenda.
- **O balão fica fora do fluxo** (`position: absolute`). A primeira versão trocava o nome pela dica, e a largura do
  topo mudava a cada passada de mouse: o alvo do clique fugia do cursor, e o Playwright travou tentando clicar. Foi
  a máquina que achou; uma pessoa teria sentido o mesmo e culpado a si mesma.
- **A engrenagem ao lado leva a Configurações, e é de lá que se sai.** Sair é assunto de conta, não uma seção de
  trabalho; a tela de Configurações ganha o cartão "Sair", que diz o que acontece ("nada é apagado").
- **A barra fica com cinco entradas** *(no computador, mais o ALL-OS: ADR-172)* — Painel, Pacientes, Agenda, Prontuários, Financeiro. Com a ADR-102 e a
  ADR-103, foram nove para cinco, e a faixa do celular cabe com folga.
- Enquanto não há barra nem configurações (cadastro, escolha do plano, teste encerrado), a saída continua à mão no
  topo: a conta a meio caminho não pode ficar presa.

## ADR-106 — Prevista não é a mesma coisa que a cadastrar

**Status:** ✅ Aceita — Rodada 73.

**Decisões do usuário:** "na agenda tem que ter uma diferença de cores entre prevista e a cadastrar"; "no painel
talvez devesse sumir o quadrado de pacientes ativos, e essa informação aparecer na estatística sobre atendimentos em
curso"; "na parte de pendências, quando eu expando as informações, a barra de deslizar na horizontal não precisa
existir, porque dá pra ver todas as informações sem arrastar pro lado se você diminuir um pouquinho o espaço vazio".

**Decisões de arquitetura:**
- **A cor separa o que ainda vai acontecer do que já passou.** As duas tinham o mesmo amarelo e diferiam só na
  borda — de longe, eram a mesma coisa. A prevista fica em **palha**, calma, porque não pede nada; a que passou sem
  cadastro fica em **âmbar carregado**, que é a cor de "pede ação" no resto do sistema (`--atencao`). A legenda passa
  a nomear as duas: "prevista, ainda vai acontecer" e "pendente, passou e falta cadastrar".
- **O painel perde dois dos três cards de resumo, e o espaço fica vazio.** "Pacientes ativos" era o mesmo número
  de "atendimentos em curso", logo abaixo (ADR-103); "sessões esperando cadastro", posto no lugar dele, repetia a
  primeira linha das pendências, ali ao lado — o usuário apontou na hora. Sobram "sessões no mês" e "receita do mês".
  Espaço vazio é melhor que informação dita duas vezes (ADR-072). O link "ver pacientes" foi para o bloco de
  atendimentos em curso.
- **O resumo do mês desce para a coluna da esquerda**, embaixo da agenda de hoje. Numa linha própria, os dois
  cards ocupavam dois terços da largura e deixavam um terço vazio — "desproporcional, parece desorganizado", nas
  palavras do usuário. Ali eles preenchem a linha e emparelham a altura das duas colunas.
- **O número diz o que conta.** "14" sozinho não significava nada: passa a ser "14 pacientes ativos". Quando há
  atendimento de casal ou família, os dois números divergem, e a tela explica ("em 13 atendimentos — casal e família
  contam como um") em vez de escolher um e esconder o outro.
- **A lista de pendências não rola para o lado.** Três coisas causavam isso, e as três foram corrigidas: `overflow-y`
  sozinho faz o eixo horizontal virar `auto` também; a coluna era estreita demais (as pendências passam a dividir a
  largura com a agenda de hoje, que sobrava espaço); e — a causa real do texto cortado — a **margem negativa de 6 px**
  que o tema dá a todo item de lista, para o realce do hover ir de ponta a ponta, era recortada pelo container. O
  container devolve esses 6 px em padding, e o realce continua funcionando.

## ADR-107 — A abordagem volta a ser escolhida numa lista, para poder ser contada (revoga a ADR-094 nesta parte)

**Status:** ✅ Aceita — Rodada 74.

**Decisão do usuário:** "eu quero que tenha as abordagens previamente numa lista pra selecionar porque evita da
pessoa escrever errado o nome de sua abordagem e eu nao conseguir calcular quantas pessoas de cada abordagem estao
usando o sistema quando eu quiser fazer isso"; "lembrando que dá pra cadastrar mais de uma".

**Decisões de arquitetura:**
- **Lista fechada, e o que se guarda é o código.** A ADR-094 abriu para texto livre a pedido do usuário; a ADR-107
  fecha de novo, por um motivo melhor: texto livre não conta. "Psicanálise", "psicanálise" e "Psicanalise" eram
  três respostas diferentes. Guardar o **código** e não o rótulo protege a contagem de mudanças de redação:
  renomear "Sistêmica" para "Sistêmica / familiar" muda a tela e não racha o número.
- **Múltipla escolha continua.** `abordagens` já era lista; muda só a origem do valor. Quem faz TCC e Terapia do
  Esquema marca as duas.
- **Quem não está na lista marca "Outra" e escreve.** Sem essa saída, um psicólogo de abordagem não prevista —
  esquizoanálise, EMDR, terapia narrativa, reichiana — travaria no cadastro ou marcaria algo errado, e aí a
  contagem ficaria pior do que era com texto livre. O que vem por "Outra" fica num campo separado, para ser lido
  de vez em quando e promovido quando repetir. O texto é **apagado** se a opção for desmarcada: gravado com a
  marca desligada, ele apareceria no perfil como uma abordagem que a pessoa tirou.
- **Abordagem é como a pessoa trabalha; área é o que ela faz além da clínica.** Avaliação neuropsicológica saiu da
  lista de abordagens, que o usuário tinha escrito com ela dentro, e virou a primeira opção de "outras áreas" —
  campo que já existia e cujo texto de ajuda a citava como exemplo. Nas duas listas, a mesma pessoa seria contada
  duas vezes e nenhum dos dois números fecharia. **ABA ficou nas abordagens**, porque quem é ABA se apresenta
  assim. Restam 18 abordagens e 9 áreas, cada lista com a sua "Outra".
- **Quatro rótulos da mesma família continuam separados.** "Humanista-existencial", "abordagem centrada na
  pessoa", "fenomenologia existencial" e "daseinsanálise" se sobrepõem, mas psicólogos se identificam com um e não
  com os outros — juntá-los decidiria por eles. Na hora de contar, saiba que somam um grupo só.
- **A migração converte sem perder ninguém.** As colunas de texto entram **antes** da conversão, senão o que não
  batesse com nenhum código não teria onde ser guardado e seria apagado. O catálogo reconhece o próprio rótulo sem
  acento nem caixa, os rótulos da lista fechada anterior (ADR-071, que a migração 0009 gravou como texto) e uma
  lista de apelidos correntes. O que sobra vira OUTRA com o texto preservado.

## ADR-108 — Direção terrosa: fundo pêssego, acento terracota, tipografia Bitter (revoga a ADR-089)

**Status:** ✅ Aceita — Rodada 74.

**Decisões do usuário:** "quero um visual que seja limpo, organizado e agradavel de ler [...] as pessoas vao passar
muito tempo mexendo entao tem que ser algo que nao pese a vista"; "o fundo pessego é o mais bonito, vamos ficar com
esse"; "nos numeros, o zero cortado é feio e preciso que os numeros ornem com as letras, e alias, vou escolher a
tipografia bitter".

**Decisões de arquitetura:**
- **A direção "Prancheta" (ADR-089) sai inteira.** Era fria, técnica e densa. A nova é quente e calma, porque o uso
  real é ficar horas na tela. Explorada fora do app, em `design-exploration/terroso.html`, com três fundos e cinco
  tipografias para o usuário comparar antes de qualquer mudança no sistema.
- **Fundo pêssego, escolhido entre três.** A primeira areia lia como cinza (40% de saturação); a corrigida subiu
  para 71% na mesma claridade. O pêssego é mais rosado ainda, e é o que conversa com a terracota do acento.
- **Todo par medido antes de entrar.** Texto normal 4,5:1, borda e elemento de interface 3:1. O mais apertado é a
  borda do campo, em 3,14:1. Uma paleta bonita que reprova aqui não serve.
- **Os números saem da própria letra.** O zero cortado que o usuário reprovou era da fonte monoespaçada posta para
  os valores — e era ela também que destoava do texto. Saiu do sistema inteiro. Os dígitos da Bitter já têm largura
  igual entre si (medidos: 25,2px cada a 40px, com ou sem `font-variant-numeric`), então a coluna de valores alinha
  sem mono. `--f-num` fica como ponto de troca, caso um dia voltem a ser outra letra.
- **Serifa pede mais ar.** Corpo de 13px para 13,5px e entrelinha de 1,5 para 1,6. E a **caixa alta some** dos selos
  e dos cartões da agenda: era da direção técnica, e em corpo pequeno com serifa ela cansa — nome de paciente em
  caixa alta parece formulário, não gente. Fica só em `.rotulo`, que é etiqueta curta.
- **Os ícones da barra passam a ser desenhados aqui.** Os do Bootstrap Icons são de famílias diferentes entre si —
  uns cheios, outros vazados, espessuras que não combinam — e ao lado de uma letra com serifa a diferença fica
  evidente. Os novos têm a mesma espessura de traço (1,7), as mesmas pontas arredondadas e a mesma caixa.
- **O token `--marinho` virou `--escuro`.** Continuar chamando de marinho um marrom seria mentira no código.

## ADR-109 — Os pacientes viram blocos, e a frequência vira cor

**Status:** ✅ Aceita — Rodada 74.

**Decisão do usuário:** "quero testar pra ver se nao fica mais esteticamente agradavel os pacientes estarem em
blocos ao inves de uma lista"; "diferenciar as informaçoes, dos pacientes por exemplo, por cores, seria
interessante, pois ta muito cinza, muito sobrio".

**Decisões de arquitetura:**
- **A tabela vira grade de cartões.** A tabela tratava todo paciente como uma linha igual às outras. O bloco dá ao
  nome o peso que ele tem no trabalho, e cabem num relance o horário, o que está em aberto e a presença.
- **A faixa colorida diz a frequência** — semanal, quinzenal ou avulso — em três matizes bem separados dentro da
  família terrosa. O rótulo vai **escrito ao lado** de propósito: quem não distingue cor lê "semanal" do mesmo
  jeito. As mesmas três cores passam a valer no gráfico de composição da agenda, senão o mesmo dado teria duas
  linguagens.
- **A grade substitui a lista, não convive com ela.** Duas visões seriam o dobro de tela para manter e uma decisão
  a mais para quem usa. Se com 40 pacientes o bloco cansar, aí sim vale uma lista compacta — com o problema real
  na mão, e não por precaução.
- **A carga é em lote, e mora em `indicadores`.** Cada bloco mostra dado de três apps (`pacientes`, `agenda`,
  `financeiro`), e `indicadores` é o único que pode depender de todos. Uma consulta por bloco seriam dezenas de
  idas a um banco remoto: `indicadores.fichas` faz uma consulta para as recorrências e reaproveita a carga única de
  `financeiro.servicos.pagamentos_pendentes`.
- **As ações ficam fora do link do bloco.** Link dentro de link não é HTML válido, e os dois cliques brigariam.

## ADR-110 — Quatro estados de sessão que se distinguem de relance (refina a ADR-106)

**Status:** ✅ Aceita — Rodada 74.

**Decisão do usuário:** "as sessoes previstas e a cadastrar estao com cores muito proximas, está dificil
diferenciar".

**Decisões de arquitetura:**
- **O problema foi medido, não estimado.** Em distância perceptual (Lab, ΔE), "prevista" e "a cadastrar" estavam a
  **7,7** uma da outra — abaixo do limiar de separar de relance. Pior: "prevista" e "livre" estavam a 6,5. A causa
  era todas serem lavados quentes sobre um fundo quente, o que a ADR-106 não tinha como prever porque o fundo era
  frio na época dela.
- **A correção anda em três eixos ao mesmo tempo**, porque mexer só no matiz do preenchimento não resolveria:
  **matiz** — "prevista" sai da família quente e vai para petróleo pálido, a única cor fria da tela, porque sobre
  fundo pêssego é o único jeito de uma cor clara se destacar sem gritar, e frio combina com o que ela significa;
  **peso** — "a cadastrar" é a única que pede ação, então é a única com preenchimento cheio (ΔE 31,6 contra a
  prevista); **barra** — a lateral saturada engorda para 5px e carrega o estado em cor cheia, e entre as quatro
  barras a menor distância é ΔE 34, então dá para ler o estado só por ela.
- **"Livre" perde o preenchimento** e fica só com o tracejado, que é o que ele é: vazio.
- **O verde de "feita" ficou mais cheio.** Contra o azul da prevista, o verde lavado dava ΔE 11,1 e as duas
  competiam na mesma semana; agora dá 21,1, e o texto ainda lê a 6,77:1.

## ADR-111 — A escrita assistida do registro de sessão (revoga a parte da ADR-042 que guardava a transcrição)

**Status:** ✅ Aceita — Rodada 75. Encerra a espera da ADR-058, que deixou a IA por último.

**Decisões do usuário:** "vamos começar agora a colocar a ia de prontuario na parte de escrita de prontuarios";
"os dados do paciente (Nome, cpf e etc necessários pro prontuário) devem ser sintetizados ao prontuário no final
com CÓDIGO, não com IA. A IA nunca deve ter acesso aos dados sensíveis do paciente"; "voce vai usar a API do
Whisper da OpenAI"; e o texto do lembrete com os quatro pontos e o aviso de sigilo.

**De onde veio:** do `prontuario-exyo`, de Arthur Pinho, usado com autorização dele. O repositório é um sistema
inteiro — FastAPI, React, banco e login próprios —, e por isso **não foi embutido**: embutir significaria dois
logins, dois bancos e dois cadastros do mesmo paciente. O que veio foi o conhecimento: o prompt ancorado nas
Resoluções CFP 01/2009 e 06/2019 e no Manual Orientativo, e a ideia das perguntas pós-sessão.

**Decisões de arquitetura:**
- **É o registro de sessão, não o prontuário geral.** O texto da IA entra em `VersaoProntuario.texto`, que é um
  por (sessão, paciente). A `FichaDoProntuario` — demanda, objetivos, encerramento — e a montagem do prontuário
  geral continuam sendo escritas pelo psicólogo.
- **Quatro pontos, não cinco.** O quinto do original — hipóteses e notas de supervisão — virou instrução do que
  **não** dizer. Hipótese não compartilhada e contratransferência não pertencem ao prontuário; são registro
  privativo, que o Hamilton ainda não tem (P-84). Enquanto não tiver, o certo é não coletá-las — e não coletá-las
  para guardar no lugar errado.
- **Um áudio só, e não um por pergunta.** O original pedia uma gravação por pergunta. Quem acabou de atender fala
  corrido; picotar em cinco gravações acrescenta trabalho justamente onde o produto promete tirar.
- **A identificação é montada por código, e a IA não a vê.** Nome, nascimento, CPF, CRP, data e assinatura já
  eram renderizados do banco em `documentos/prontuario.html`. O bloco de identificação que o original pedia ao
  modelo saiu do prompt: seria duplicata, e o que não é enviado não pode ser vazado nem inventado.
- **A anonimização é feita por código, não pedida à IA.** O sistema sabe o nome do paciente, o nome social, o de
  cada responsável legal e o do próprio psicólogo — então troca todos por `[nome omitido]` na transcrição,
  **antes** de ela ir para a síntese. A instrução no prompt continua, como segunda camada, para o apelido ou o
  nome de terceiro que o sistema não conhece. Determinístico primeiro; modelo depois.
- **Nome de uma palavra só exige inicial maiúscula; nome composto, não.** Descoberto testando: muito nome
  brasileiro também é substantivo comum — Vitória, Rosa, Campos, Leão, Pinto, Coelho. Ignorando a caixa, o relato
  de uma paciente chamada Vitória chegava ao modelo como "contou uma [nome omitido] no trabalho", corrompido e em
  silêncio, porque ninguém compara o antes com o depois. A inicial maiúscula separa o nome próprio do substantivo,
  que é como a escrita já os separa; o nome composto continua saindo em qualquer caixa, porque "vitória campos"
  em sequência não é frase de ninguém. Fica um buraco conhecido — o primeiro nome sozinho e em minúscula escapa —,
  coberto pelo prompt e registrado na P-104. É a troca escolhida: melhor um buraco que o prompt cobre do que
  corromper todo relato de quem se chama Rosa.
- **O modelo inventa o que falta, se deixarem.** Num teste com relato que não mencionava próximos passos, ele
  escreveu "planejada continuidade do treinamento de técnicas de manejo da ansiedade" — plausível, coerente e
  falso, num documento que vale como prova. E, ao receber a abordagem como contexto, passou a afirmar que cada
  técnica relatada pertencia a ela ("psicoeducação de acordo com os princípios da Gestalt-terapia", sendo
  psicoeducação técnica de TCC). As duas coisas viraram regra explícita no prompt — com a frase exata a escrever
  quando falta informação — e teste, com o caso real anotado no motivo.
- ⚠️ **O áudio cru vai para a OpenAI.** Escolher a API do Whisper em vez de um modelo local significa que, se o
  psicólogo escorregar e falar um nome, a OpenAI ouviu. A anonimização protege a síntese e o documento, não a
  transcrição. Foi decidido assim com o custo em vista — modelo local exige máquina que o Render barato não tem —
  e por isso precisa estar dito no aviso de privacidade, não só no código.
- **Nasce desligada, e o interruptor é do psicólogo.** Mandar conteúdo de sessão para um terceiro é decisão de
  sigilo de quem atende. Desligada, a tela é exatamente a de antes: escrever à mão nunca saiu do escopo (ADR-058).
- **A versão guarda se nasceu de IA ou da mão** (`VersaoProntuario.origem`). Quem assina é o psicólogo nos dois
  casos, mas o prontuário é peça de defesa em processo disciplinar (ADR-005), e como o texto nasceu é informação
  que vale ter. Editar um rascunho de IA **não** apaga a marca: editar não é escrever do zero.
- **Falha de IA nunca derruba a tela.** Sem crédito, sem chave ou com a OpenAI fora do ar, o recado é em português
  e diz o que fazer; o campo escrito à mão continua ali, intacto.

**O que esta ADR revoga, e o que isso custa:** a ADR-042 decidiu guardar a transcrição ligada ao prontuário, como
**prova de autoria** — a resposta a "o psicólogo escreveu isso ou a máquina escreveu por ele?", se o CRP
questionar um registro. O usuário decidiu o contrário: nada de áudio nem de transcrição guardados. O que se ganha
é não manter uma segunda cópia de material clínico bruto e não revisado; o que se perde é exatamente aquela prova.
A **R-14** sai do escopo por isso. Se a prova de autoria vier a pesar mais, voltar é barato: é um campo de texto
ligado à versão, e a decisão fica registrada aqui para ser reaberta com o argumento à mão.

## ADR-112 — Guarda de arquivo feito fora do sistema (constrói a ADR-015 e a ADR-021)

**Status:** ✅ Aceita — Rodada 76. Fecha D-01, D-02 e D-04, abertas desde a Rodada 9.

**Decisão do usuário:** "na parte de documentos onde fica guardado os documentos produzidos de cada paciente quero
que tenha como adicionar para armazenar documentos que nao foram feitos no sistema, um contrato terapeutico por
exemplo, pra que o psicologo possa ter todos os documentos em um lugar só".

**Nada aqui é decisão nova de produto** — é a construção do que três ADRs já tinham decidido e nunca foi feito: a
ADR-015 ("o psicólogo escreve o próprio contrato fora do sistema; o Hamilton oferece um lugar para guardar"), a
ADR-021 ("arquivo ligado a um paciente, com tipo e regra de quem vê; `contrato` é um tipo, não um app") e a
ADR-019 (contrato guardado vai como **bytes no Postgres**, porque é pequeno, raro e tem valor de prova, e porque
o disco do Render é efêmero — I-04).

**Decisões de arquitetura:**
- **Model separado do `Documento`, no mesmo app.** O `Documento` é o que o sistema **gera**: tem `dados` em JSON,
  congela ao ser emitido e nunca se apaga (ADR-076). O arquivo guardado não tem nada disso — pode ser substituído
  quando o contrato é renovado, e pode ser apagado. Na mesma tabela, quase todo campo ficaria opcional e quase
  toda regra, condicional. Na tela os dois aparecem juntos, que é o que a promessa "tudo num lugar só" exige.
- **Os bytes moram numa tabela à parte** (`ConteudoDeArquivo`). O Postgres guarda `bytea` fora da linha, mas a
  consulta que lista arquivos ainda carregaria a coluna se ela estivesse junto — e listar é o que mais acontece.
  Essa tabela **não tem RLS própria e não deve ter**: ela não tem coluna `psicologo` para a policy comparar, e
  quem a protege é o metadado de que ela depende, por chave primária e `CASCADE`. Uma segunda cópia do dono seria
  uma segunda fonte da verdade, e duas fontes discordam um dia.
- **O formato é decidido pelos bytes, não pelo que o navegador diz.** O `content_type` do upload vem do cliente e
  é forjável: basta renomear. Quem decide é a assinatura dos primeiros bytes (`%PDF-`, `\xff\xd8\xff`,
  `\x89PNG`), que é o que os leitores de verdade olham. Um executável renomeado para `contrato.pdf` é recusado.
- **O nome do arquivo é reescrito.** Ele vem do computador de quem envia e vai parar num cabeçalho
  `Content-Disposition`: caminho, aspas e quebra de linha saem, e a extensão passa a ser a do formato que os bytes
  provaram ser.
- **PDF, JPG e PNG, até 10 MB.** Cobre contrato escaneado e foto de celular com folga. **Não** se aceita .docx: o
  que se arquiva é o que foi assinado, e formato de edição convida a guardar a versão errada. O tamanho é conferido
  duas vezes — no cabeçalho antes de ler, para não pagar o custo do ataque, e no que foi lido, porque o cabeçalho
  pode mentir.
- **Sem lixeira e sem versionamento, por enquanto** — a D-03 previa os dois. O caso da lixeira é o arrependimento,
  que aqui é raro: o original está em papel ou no e-mail de quem guardou. A trilha de auditoria já registra quem
  apagou e quando. Se o arrependimento aparecer no uso real, a lixeira entra junto com a dos pacientes (ADR-048).
- **A marca "somente eu vejo" entra agora** (Res. CFP 01/2009, Art. 2º, inciso V). É uma caixa de marcar, não uma
  pasta: pasta obrigaria a mover arquivo entre lugares. É o mesmo campo que a P-84 vai precisar para o registro
  privativo — e deixá-lo para depois significaria migrar arquivos já guardados para dentro da regra.
- **Este é o primeiro upload de arquivo do sistema**, e por isso a validação mora em `documentos.guarda`, não no
  formulário: o comprovante de despesa (N-06) e os anexos de avaliação vão pedir a mesma peça.

## ADR-113 — O conteúdo do arquivo também é trancado pelo banco (corrige a ADR-112)

**Status:** ✅ Aceita — Rodada 77.

**Como apareceu:** auditando o isolamento antes de abrir o sistema a testadores, a conferência contra o banco
mostrou 25 tabelas com dono e RLS ligada — e uma sem: `documentos_conteudodearquivo`, criada na véspera.

**O erro, e por que ele era convincente:** a ADR-112 argumentou que a tabela dispensava RLS porque "nenhuma
consulta chega aos bytes sem passar pelo metadado", que é filtrado. Isso é verdade **do código**. E a razão de
existir desta camada, escrita em `core/rls.py`, é justamente valer contra o código: `.raw()`, `cursor.execute()`,
shell do Django, uma view nova escrita às pressas. Sem policy, um `SELECT * FROM documentos_conteudodearquivo`
dentro de uma requisição autenticada devolvia o contrato terapêutico de **todos** os psicólogos.

**Decisão:** a tabela continua sem coluna de dono — duplicá-la criaria duas fontes da verdade sobre de quem é o
arquivo, e duas fontes discordam um dia. Em vez disso, a policy **pergunta ao pai**, por chave primária, que é o
índice que já existe (`core.rls.ativar_rls_por_tabela_pai`). O teste que prova usa SQL cru de propósito: é o
caminho que as duas primeiras camadas não cobrem, e ele confere os dois lados — a Ana não vê os bytes do Bruno, e
o Bruno continua vendo os dele. Uma policy que nega tudo passaria na metade de cima do teste.

**O que isso ensina para o próximo caso:** "o código garante" não é argumento para dispensar a terceira camada.
Toda tabela nova que guarde dado de psicólogo entra com RLS — se ela não tem coluna de dono, a policy pergunta a
quem tem.

## ADR-114 — Rodada aberta de testes: cada pessoa na própria conta

**Status:** ✅ Aceita — Rodada 77.

**Decisão do usuário:** "quero que voce confira e faça o que falta para que as pessoas que vao testar o sistema
consigam criar contas separadamente de forma segura, para que cada um teste na sua conta"; e, sobre o plano,
"nao vai ter plano pago e nem teste de 7 dias, é um teste geral para essas pessoas irem usando e eu ir
atualizando o sistema de acordo com o feedback".

**Decisões de arquitetura:**
- **`ACESSO_LIBERADO`, uma chave de ambiente que destranca a porta.** Sem plano e sem prazo, o psicólogo cria a
  conta, responde o quiz e usa. Ela **nasce desligada**, e ligá-la é ação explícita no Render — o mesmo desenho do
  pagamento simulado (ADR-094), pelo mesmo motivo: nenhum `.env` esquecido deve mudar o que o produto é.
  A ADR-094 continua inteira por baixo; o que muda é que, com a chave ligada, nada daquilo roda.
- **A faixa de "rodada aberta" não fecha.** Quem está testando precisa saber que está testando — e que o que
  escreve ali é guardado de verdade e é sigiloso como qualquer prontuário. Um aviso que se fecha é um aviso que
  não existe depois do primeiro clique. *Emenda (2026-12-01, pedido da Flávia):* a faixa continua em toda tela e
  continua sem fechar, mas mora no **pé da página** — no alto ela era a primeira coisa vista e, no celular, ocupava
  meia tela antes do trabalho.
- **Recuperação de senha, que não existia.** Sem ela, quem esquecia a senha ficava trancado para sempre e só saía
  com alguém mexendo no banco à mão — numa rodada em que cada pessoa cria a própria conta, isso basta para
  desistir. As quatro telas rodam sob `hamilton_web`, sem escopo, como o login (ADR-046). **A resposta é a mesma
  exista a conta ou não**: dizer "não há conta com este e-mail" entregaria a lista de quem usa o sistema, e num
  sistema de psicólogos saber que alguém tem conta já é informação sobre essa pessoa. O link vale duas horas.
- **Freio contra tentativa de senha em massa.** Conta por e-mail **e** por IP, e o que estourar primeiro trava:
  só por IP puniria o consultório inteiro atrás de um roteador; só por e-mail deixaria passar quem varre muitos
  e-mails com uma senha só, que é como a maioria dos ataques por lista funciona. Oito erros travam por quinze
  minutos. A conta travada recebe a **mesma** recusa de quem errou a senha, mais o prazo — dizer "esta conta está
  travada" confirmaria ao atacante que o e-mail existe. Fica no cache, não no banco: o dado é efêmero, e gravar
  uma linha por tentativa daria ao atacante um jeito barato de encher o disco.
- **Teto mensal de IA por conta.** A chave da OpenAI é uma só, e quem paga é quem hospeda. Sem teto, um laço
  acidental ou um testador animado viram fatura que só aparece no fim do mês. O teto conta as **versões de
  prontuário nascidas de IA** no mês, e não um contador próprio: contador é estado a mais para manter em
  sincronia, e esta é a mesma informação. A recusa chega na síntese, não na transcrição — é a síntese que custa,
  e recusar depois de a pessoa já ter gravado seria a pior hora de avisar.
  *Emenda (2026-12-24, pedido da Flávia):* **criar, salvar e editar prontuário não tem limite, para conta nenhuma**; o
  teto é só do "Gerar o registro" da IA. Já era assim no código, mas o aviso fazia parecer que tudo tinha parado: ele
  agora diz que só a IA parou e onde escrever. `prontuarios/tests/test_sem_limite.py` passa de 40 no mês e protege isso.
  **O teto da IA sobe de 40 para 100 por conta e por mês** (decisão dela no mesmo dia, vendo o custo: cerca de US$ 5
  por conta em 100 registros com áudio de 5 minutos no `gpt-4o`). A transcrição continua fora da contagem.
- **Implantação no Render, plano grátis.** Com o Whisper por API (ADR-111), não há modelo carregado na memória, e
  a razão de pagar mais deixou de existir. O grátis hiberna após quinze minutos parado e a primeira visita
  seguinte demora meio minuto; trocar para pago é uma linha no `render.yaml`. **O banco continua no Neon**: as
  três camadas de isolamento vivem lá, e trocar significaria recriá-las.
- **Duas `DATABASE_URL`, e a diferença é o ponto.** A aplicação atende com `hamilton_web`, sem BYPASSRLS; o papel
  dono fica numa variável separada e só o `migrate` do build o usa. O `check --deploy` roda no build **com a URL
  da aplicação**: se ela tiver BYPASSRLS, o RLS é decorativo e o deploy para ali (ADR-046).
- **Produção é um projeto Neon separado, não uma ramificação.** O banco de desenvolvimento tem as contas de
  demonstração com senha conhecida, e ramificação do Neon copia os dados do pai — produção nasceria com elas
  dentro, num endereço público. O projeto novo nasce vazio, e as migrações criam tabelas, papéis e políticas.
- **A região do Render acompanha a do banco.** O Neon está em `us-east-1`; com o Render em Oregon, cada consulta
  atravessaria o país, e numa tela que faz dezenas delas isso é a diferença entre instantâneo e lento.
- **A verificação de saúde não toca o banco** e fica fora do redirecionamento para HTTPS. Tocando o banco, um Neon
  hibernando pareceria aplicação caída e o Render a reiniciaria; sem a isenção, a verificação interna chega em
  HTTP, recebe 301 e conclui o mesmo.

## ADR-115 — A administradora da plataforma enxerga e altera tudo

**Status:** ✅ Aceita — Rodada 79.

**Decisão do usuário:** "de acesso de super usuario a essa minha conta, eu quero poder fazer tudo na tela de
administrador, quero ver tudo e alterar tudo, quero poder ter todas as funçoes de adminstrador com essa conta" —
reafirmada depois de o custo ser apresentado duas vezes.

**O que muda:** até aqui, nem conta superusuária via dado de outro psicólogo. Agora a conta marcada como
`is_superuser` atravessa o isolamento em **todas** as tabelas, prontuário e documento incluídos.

**O custo, escrito de propósito:** essa conta passa a ser a chave do sistema inteiro. Comprometida, ela abre o
prontuário de todos os pacientes de todos os testadores. Antes, nem o roubo de uma sessão autenticada chegava lá.

**Decisões de arquitetura:**
- **Uma segunda variável de sessão, `hamilton.administradora`**, posta pelo middleware junto com o dono, na mesma
  transação e com o mesmo `is_local` — morre com ela e não vaza pelo pool (I-01). Quem decide é o Django; o banco
  só obedece ao que a transação declarou.
- **A primeira tentativa foi uma função `SECURITY DEFINER` que lia `is_superuser` da tabela, e ela não serve.**
  Dois problemas, e o segundo só apareceu rodando: a função é porta de escalada de privilégio que precisa de
  cuidado para não virar furo; e, por ser referenciada por `ativar_rls`, passou a ser exigida por **todas as
  migrações antigas** — que rodam antes de ela existir, e aí nenhum banco novo subia. `current_setting(..., true)`
  devolve NULL quando ninguém definiu a variável, a comparação falha, e migração velha continua produzindo SQL
  válido. É a razão de a solução ser variável, e não função.
- **A declaração é a trava, não a conta.** Sem a variável, nem a superusuária atravessa — o que garante que uma
  requisição anônima, que nunca chama `aplicar_escopo`, não ganhe nada aqui. O teste prova os dois lados: uma
  policy que negasse tudo passaria num e falharia no outro, e vice-versa; é o par que prova.

## ADR-116 — A agenda abre nos próximos sete dias, e não na semana do calendário (refina a ADR-073)

**Status:** ✅ Aceita — Rodada 80.

**O relato do usuário:** "quando eu cadastro o paciente nao aparece automaticamente todas as sessoes que ele vai
realizar no mes, a agenda ta vazia" e "quando cadastro horario de um paciente ele nao substitui o horario livre".

**O que a investigação achou — e não foi o que parecia.** Os dois itens são o **mesmo** defeito, e nenhum dos dois
estava na lógica. O caso real, lido no banco que o site usa: paciente cadastrada na **sexta, 02/10**, com sessão
semanal na **terça às 09:00**, e a regra valendo de 02/10 em diante. A agenda abria na semana de 28/09 a 04/10,
cuja única terça era **29/09** — anterior ao dia em que a regra passou a valer, porque mudança de frequência vale
de hoje em diante (ADR-022). Resultado: a paciente não aparecia em lugar nenhum. Com a janela nova, 02/10 a 08/10,
a terça 06/10 entra e ela aparece.

⚠️ A primeira versão desta ADR citava outro caso — "segunda 10h–12h, regra de 01/10" — lido de um banco Neon que
**não era o que o site usa**, e que foi apagado depois (ver ADR-119). A conclusão era a mesma; os números é que
eram de outro lugar.

**Decisões de arquitetura:**
- **A janela padrão começa hoje e vai a hoje + 6.** A semana do calendário começa na segunda, então quem abre a
  agenda numa sexta vê quatro dias de passado e um de futuro — e uma regra criada hoje não pode produzir sessão em
  dia que já passou. A pergunta que a tela responde ao abrir é "o que vem agora?".
- **A semana do calendário continua, num clique.** Ela é a grade em que o psicólogo pensa a rotina (ADR-073) e não
  perde o lugar; só deixa de ser o que aparece sem ser pedido. O cabeçalho de cada coluna já diz o dia **e** a
  data, então uma sexta seguida de uma segunda se lê sem esforço.
- **O cadastro diz a data da primeira sessão.** "Primeira sessão de Maria na agenda: 05/10 (segunda-feira),
  11:00" — fecha a dúvida no instante em que ela nasce, em vez de deixar o psicólogo procurar. É o aviso que
  faltava, e corrigir a janela sem ele resolveria o sintoma e não a dúvida.

## ADR-117 — Três situações para uma cobrança: a receber, vencida e quitada (refina a ADR-062, a ADR-063 e N-08)

**Status:** ✅ Aceita — Rodada 80.

**Decisão do usuário:** "pagamentos mensais, logo no inicio do mes ja aparece como pendente pois a pessoa precisa
realizar o pagamento daquele mes até a data de vencimento"; e, sobre o alerta, "depois que passar a data de
vencimento, tem que aparecer que o pagamento está vencido sem ser realizado e precisa aparecer algo que demonstre
que isso é um alerta".

**O que estava errado:** uma cobrança só existia para o sistema **a partir do vencimento**. O psicólogo cadastrava
um mensalista no dia 1º, abria o painel e não via nada a receber — e estava certo em estranhar. Faltava a situação
do meio. O caso real, lido no banco que o site usa: paciente mensal de **R$ 260, vencendo todo dia 10**,
cadastrada em 02/10. A cobrança de outubro existia, e não aparecia em canto nenhum — porque só venceria no dia 10,
e o sistema só mostrava o que já tinha vencido. Com a mudança, ela aparece desde o dia do cadastro como
"a receber · vence 10/10", e vira alerta se passar do dia 10 sem pagamento.

⚠️ A primeira versão desta ADR dizia que o paciente real tinha sido cadastrado **sem valor**. Era falso: esse
paciente estava noutro banco, que não é o da produção (ver ADR-119). O aviso de "paciente sem valor não gera
cobrança" continua no cadastro, porque é verdadeiro e útil — só não foi o que aconteceu aqui.

**Decisões de arquitetura:**
- **`desde` responde "a partir de quando esta cobrança existe".** Dia 1º do mês, para a mensalidade; dia da sessão,
  para a sessão (ADR-063). Antes disso ela não existe: não se cobra em setembro o mês que não começou. Como a
  sessão nasce no próprio dia do vencimento, **sessão nunca passa por "a receber"** — e isso é consequência da
  regra, não exceção escrita à mão.
- **`pendente()` continua querendo dizer "venceu".** O nome ficou porque é o que todas as telas chamam de pendente,
  e trocá-lo mudaria o sentido de uma dezena de lugares sem necessidade. O que entrou foi `a_receber()` ao lado.
- **Uma leitura do banco para as duas listas.** `cobrancas_em_aberto` percorre todos os meses de uma vez (ADR-086);
  pedir vencidas e a receber em chamadas separadas leria o banco duas vezes pela mesma resposta.
- **Vencido e a receber nunca no mesmo balaio.** São blocos distintos no painel, e badges distintos na lista e na
  ficha. Juntá-los faria o psicólogo cobrar quem está em dia — o oposto do que a tela serve para fazer.
- **O cadastro diz o que não vai acontecer.** Paciente sem valor continua permitido (ADR-012), e agora avisa que
  não gera cobrança nenhuma. Quem escolhe "por sessão" ouve que o valor entra quando a sessão for registrada.
  Permitir em silêncio é o que produziu o relato.

## ADR-118 — A página pública do convite manda `same-origin`, não `no-referrer` (corrige a ADR-081)

**Status:** ✅ Aceita — Rodada 80.

**O relato do usuário:** "o link de cadastro nao ta funcionando de verdade, o paciente nao conseguiu se cadastrar".

**A causa era nossa.** A tela do convite mandava `Referrer-Policy: no-referrer`, porque o token está na URL e não
deve viajar como referência para CDN nem para o ViaCEP. Só que, **sob HTTPS**, o Django exige um de dois cabeçalhos
para validar o CSRF: `Origin` ou, na falta dele, `Referer` — e `no-referrer` tira o segundo de cena. O navegador que
manda `Origin` em POST de formulário passava; o que não manda levava **403 "Referer checking failed"** depois de a
pessoa preencher as doze obrigatórias. E o link viaja por WhatsApp — é o próprio `wa.me` que esta tela constrói —,
cujo navegador embutido é exatamente o tipo de cliente em que isso falha. Em produção o convite ficou com
`respondido_em` nulo, e nenhum erro apareceu para o psicólogo.

**Por que não se viu antes:** em desenvolvimento a aplicação roda em HTTP, e o Django **não** faz a checagem de
Referer fora de HTTPS; e o cliente de teste do Django desliga o CSRF por padrão. O teste que fecha isto liga os
dois — `secure=True` e `enforce_csrf_checks=True` —, porque sem os dois ele passaria sem provar nada.

**Decisão:** `same-origin` entrega o que a proteção queria. Nada de token indo para fora, e o Referer continua
chegando ao nosso próprio servidor — que já tem a URL inteira na linha de log do GET, portanto não há exposição
nova. O teste de regressão afirma o cabeçalho **e** o envio por HTTPS sem `Origin`.


## ADR-119 — A produção é o que a plataforma de deploy aponta, não o que um arquivo diz

**Status:** ✅ Aceita — Rodada 80.

**O que aconteceu.** O projeto tinha um arquivo `.env.producao` e um projeto Neon chamado
`hamilton-individual-producao`. Nenhum dos dois era a produção. O serviço no Render apontava, nas suas variáveis
de ambiente, para um **terceiro** banco — `neondb`, noutro projeto Neon e noutra região. Durante uma rodada
inteira de diagnóstico, as consultas foram feitas no banco errado, e as conclusões foram apresentadas ao usuário
como fatos da produção. Uma delas era falsa. Uma migração chegou a ser aplicada no banco errado.

**Por que não foi percebido:** o banco errado tinha contas e paciente de aparência real, e os sintomas que ele
explicava batiam com os relatados — agenda vazia, cobrança que não aparece. Bater não é ser: os dois bancos
produziam o mesmo sintoma por caminhos parecidos, e a coincidência sustentou a conclusão errada.

**Decisões:**
- **A fonte da verdade sobre qual banco é a produção é a plataforma de deploy.** No Render, as variáveis de
  ambiente do serviço. Nome de arquivo e nome de projeto são rótulo, e rótulo não é evidência.
- **`.env.producao` passa a ser um espelho declarado**, com aviso no topo dizendo que o Render manda e que ele
  deve ser conferido antes de cada uso. Um arquivo que mente sobre produção é pior que arquivo nenhum.
- **Antes de afirmar qualquer coisa sobre produção, conferir a identidade do banco** — `current_database()`, as
  contas que existem nele, e se batem com quem de fato usa o sistema.
- O projeto `hamilton-individual-producao` foi **apagado** a pedido do usuário, depois de conferido que não tinha
  nenhum prontuário, sessão registrada, documento ou arquivo — só duas contas, um paciente sem registro clínico
  e uma grade de horários.


## ADR-120 — A primeira sessão pode cair fora do dia da semana do horário fixo (constrói a ADR-095)

**Status:** ✅ Aceita — Rodada 81.

**O relato do usuário:** "a paciente nicolly nao está aparecendo na agenda do mes"; e, sobre a regra,
"quando o psicologo cadastra um paciente o horario marcado de sessao dele ja passa a constar na agenda".

**O que faltava.** O cadastro pergunta duas coisas que podem discordar: a **data da primeira sessão** e o
**horário fixo semanal**. Combinar "começamos nesta sexta, depois é toda terça" é corriqueiro — e a sexta não
existia para o sistema. A data da primeira sessão só servia para dizer a partir de quando a regra valia; a agenda
desenhava a série semanal, e a sessão combinada sumia sem aviso. No caso real: paciente cadastrada numa sexta,
primeira sessão naquele dia, horário fixo na terça às 09:00 — a agenda daquela sexta ficou vazia.

**Decisões de arquitetura:**
- **`Recorrencia.primeira_sessao_em`, um campo à parte e anulável.** À parte do dia da semana porque é o que ela
  é: uma exceção, de uma vez só. Anulável porque toda regra que já existe continua idêntica — a migração não
  preenche nada, e nenhuma sessão nova aparece retroativamente em agenda nenhuma (ADR-022).
- **Só é guardada quando é exceção de verdade** — dentro da vigência e **fora** do dia da semana escolhido.
  Caindo no dia certo, a série semanal já a prevê, e gravá-la criaria duas fontes para a mesma sessão.
- **Não mexe na âncora da quinzenal.** `primeira_ocorrencia` continua sendo a primeira ocorrência do dia fixo, que
  é o que define quais semanas são de atendimento. A exceção é uma sessão, não um recomeço da contagem.
- **`ocorre_em` também a aceita**, e não só `ocorrencias`. Sem isso, a sessão apareceria na agenda e o clique nela
  devolveria 404 — o pior dos mundos, porque parece funcionar até alguém tentar usar.
- **O cadastro diz as duas coisas:** "Primeira sessão de Fulana na agenda: 02/10 (sexta-feira), 09:00. Dali em
  diante, toda terça-feira às 09:00." Quem informou uma data fora do dia escolhido precisa saber que o sistema
  guardou as duas, e não uma delas.

## ADR-121 — O vocabulário da cobrança é o do usuário: pendente até vencer, vencido depois (renomeia a ADR-117)

**Status:** ✅ Aceita — Rodada 81.

**Decisão do usuário, nas palavras dele:** "a partir do dia 1 ja aparece o pagamento pendente, e so aparece o
alerta de pagamento vencido depois da data de vencimento... enquanto estiver dentro desse intervalo, é pra estar
com pagamento pendente".

**O que aconteceu.** A ADR-117 criou a situação do meio e a chamou de **"a receber"**. O cálculo estava certo e
a tela mostrava a cobrança — mas o usuário não a reconheceu, e relatou o mesmo defeito uma segunda vez. O nome
era meu, não dele. Nomear é decisão de domínio, e nesta divisão de trabalho o domínio é dele.

**Decisões:**
- **Três palavras, e as mesmas no código e na tela:** uma cobrança nasce **pendente** no dia em que o mês abre,
  vira **vencida** quando passa do vencimento sem pagamento, e some quando é **quitada**.
- **A troca é de sentido, não de rótulo**, e por isso foi feita ponto a ponto: `Cobranca.pendente()` passou a
  significar "ainda tem prazo" e o antigo sentido virou `Cobranca.vencida()`; `pagamentos_pendentes()` devolve o
  que tem prazo correndo e `pagamentos_vencidos()` o que atrasou. Substituição em massa aqui trocaria o sentido de
  chamadas que ninguém releu — inclusive `Resumo.a_receber`, do fluxo de caixa, que é outra coisa e não foi tocado.
- **A tela do financeiro do mês acompanha:** a aba "Pendentes" passou a ser "Vencidas" e a "A vencer" passou a ser
  "Pendentes". Duas telas com a mesma palavra significando coisas diferentes é como o relato nasceu.
- **Lição, escrita porque custou duas rodadas:** quando o usuário descreve um comportamento com as palavras dele,
  as palavras fazem parte do pedido. Entregar o cálculo certo com outro nome é entregar pela metade.


## ADR-122 — O trabalho fora da clínica ocupa a agenda sem virar consulta

**Status:** ✅ Aceita — Rodada 82.

**Pedido do usuário:** "eu trabalho com os atendimentos particulares mas tambem dou supervisao e atendo pacientes
de uma ong, que nao sao meus pacientes particulares... seria algo como horarios fora da clínica e cada horario
teria como eu preencher o nome do que ele é, tipo 'supervisao do arthur'. mas seria apenas isso, nao é um horario
que mexe em pagamentos nem em sessao a cadastrar nem em prontuario, é puramente visual pra minha agenda ficar mais
fiel a quantidade de coisas que eu faço no meu trabalho mesmo".

**O que faltava.** A agenda só enxergava paciente particular. Quem dá supervisão, atende em ONG, dá aula ou vai a
reunião via uma agenda que mostrava metade do dia — e uma ocupação que dizia que havia espaço onde não havia.

**Decisões de arquitetura:**
- **Modelo próprio em `agenda`, e não uma `Consulta` de mentira.** O compromisso não tem paciente, caso, situação
  nem cobrança. Enfiá-lo em `Consulta` com um marcador "não é clínico" espalharia um `if` por todo o app de
  atendimentos, e um dia alguém esqueceria um. Em `agenda` ele é o que é — tempo ocupado — e **nenhum app clínico
  precisa saber que ele existe**.
- **Repete como o paciente repete**, porque supervisão e ONG têm horário fixo: semanal, quinzenal ou uma vez só,
  com data de término. O de uma vez só não toma lugar na semana-tipo — uma reunião não pode bloquear aquele
  horário para sempre.
- **Ocupa o horário** (decisão do usuário): some das vagas oferecidas no cadastro de paciente novo e entra na
  ocupação da semana. Sem isso o sistema proporia marcar um paciente por cima da supervisão.
- **Conta nas horas, não nas sessões** (decisão do usuário): entra numa coluna nova, "Horas de trabalho", que diz
  "28h, sendo 6h fora da clínica". Fica **fora** de sessões realizadas, presença, faturamento e prontuário —
  contá-lo ali estragaria justamente os números que decidem preço e agenda.
- **A tela mora em Agenda → Horários**, a pedido do usuário: é onde ele já declara o tempo dele.
- **Edita, não versiona.** O oposto da frequência do paciente (ADR-022), e de propósito: aquela precisa explicar o
  passado, porque uma sessão de março exige a regra que valia em março. Esta é lembrete visual do próprio
  psicólogo, e guardar o histórico de uma supervisão que mudou de horário não serviria a ninguém.
- **A prova é um par.** Um teste que só verificasse que o compromisso aparece na agenda passaria mesmo se ele
  estivesse gerando cobrança e prontuário por baixo. Por isso três testes afirmam o que ele **não** faz.

**Dúvida registrada, não resolvida:** se a supervisão e a ONG pagam, essa renda vai querer entrar no financeiro
um dia — e aí o compromisso deixa de ser só visual. Construído agora só o visual, como pedido (P-112).


## ADR-123 — A cobrança de sessão tem três dias de tolerância antes de virar alerta (refina a ADR-063 e a ADR-121)

**Status:** ✅ Aceita — Rodada 82.

**Decisão do usuário:** "o alerta aparece tres dias depois" — depois de observar que "pagamento de sessao a sessao
tambem vence no dia do atendimento" e levantar a hipótese de o vencimento passar a ser "após cadastro de sessão".

**O que a rodada anterior deixou à mostra.** A cobrança de sessão só existe depois que o psicólogo **registra**
que a sessão aconteceu, e o vencimento dela é o dia do atendimento (ADR-063). Com o alerta vermelho da ADR-121,
quem lança a semana inteira na sexta via a sessão de segunda nascer **já vencida**, com quatro dias de atraso —
um aviso de inadimplência disparado pela rotina de digitação do psicólogo, sobre um paciente que pode ter pago em
dinheiro na hora.

**Decisões:**
- **O vencimento continua sendo o dia do atendimento.** A alternativa levantada pelo usuário — vencer no dia do
  registro — resolveria o alerta falso, mas faria a mesma sessão ter vencimentos diferentes conforme a rotina de
  quem digita, e uma sessão lançada um mês depois cairia no mês errado do fechamento. A data do atendimento é o
  que foi combinado com o paciente, e é o que a tela mostra.
- **`alerta_em` é quem decide o vermelho**, e é o vencimento mais três dias **só para a sessão**. A mensalidade
  não ganha tolerância: a data dela foi combinada e é conhecida de véspera.
- **Os dias de atraso continuam contando do vencimento**, e não do alerta. O número que a tela mostra é o atraso
  de verdade; a tolerância decide só quando mostrá-lo.
- **Os campos de vencimento somem do cadastro quando a cobrança é por sessão**, com a regra escrita no lugar
  deles. Eles nunca tiveram efeito ali — e um campo visível que não faz nada foi exatamente o que levou o usuário
  a perguntar para que servia.


## ADR-124 — A grade é o declarado **mais** onde já há paciente fixo (corrige a ADR-029 e a ADR-056)

**Status:** ✅ Aceita — Rodada 83.

**Relato do usuário:** "voce colocou todos os horarios de atendimento que eu cadastrei como fora da grade, quando
na verdade está dentro da minha grade... é como se voce tivesse colocado só os horarios livres como estando na
grade e o horario de atendimentos fora da grade, quando na verdade os dois estão na grade".

**O que os dados mostravam.** Ela tinha declarado **um** bloco — terça, 17h às 18h — e tinha **nove** pacientes
fixos em terça, quarta, quinta e sexta. A tela comparava os nove com aquele bloco e escrevia "⚠ Fora da grade"
em todos. Verdade sobre o que foi declarado, falso sobre a semana de trabalho dela: **um horário em que se
atende alguém toda semana é horário de trabalho, por definição**. Isso é fato, não declaração.

A ADR-056 já previa que marcar fora da grade só gera aviso, e tinha a guarda "sem grade, nunca". A guarda não
alcançava este caso: a grade *existia*, com uma hora só, e tudo o mais caía fora. O efeito era o sistema acusar
o psicólogo de desorganização por ele não ter preenchido um cadastro que ninguém o obrigou a preencher.

**Decisões de arquitetura:**
- **A grade do dia é a união** das faixas declaradas com as faixas que já têm compromisso fixo — paciente ou
  trabalho fora da clínica (ADR-122). `faixas_da_grade` responde isso num lugar só, e o mapa, o aviso e a
  ocupação passam a ler dali.
- **O bloco declarado continua mandando numa coisa, e é a que justifica ele existir: só dentro dele o sistema
  oferece horário livre** para um paciente novo. Sem essa distinção, a tela proporia encaixar alguém às 7h da
  manhã porque existe um paciente às 8h30 — o oposto de ajudar.
- **A ocupação passa a significar algo.** Antes media nove pacientes contra uma hora declarada e dava um número
  sem sentido; agora mede quanto do tempo efetivamente trabalhado está livre.
- **O aviso de "fora da grade" não morre, muda de alvo.** Deixa de acusar quem declarou pouco e passa a disparar
  só para o que é mesmo fora do expediente — marcar às 6h da manhã continua avisando.
- **Faixa que nasce do uso não oferece botão de apagar.** `FaixaDeTrabalho` tem a mesma cara de
  `HorarioDisponivel` para a tela desenhar igual, e `declarado = False` para ninguém ser convidado a remover
  algo que não existe no banco — o que existe ali é um paciente marcado.


## ADR-126 — O duplo clique no cadastro deixa de dizer que deu errado

**Status:** ✅ Aceita — Rodada 84.

**Relato do usuário:** "quando a alice se cadastrou apareceu que o email dela ja tinha sido cadastrado e ela teve
que se cadastrar usando a conta aliceguedon4@gmail.com. tem alguma coisa errada pq ela nunca se cadastrou antes.
tava falando até que o crp ja tinha sido cadastrado, mas nao tinha."

**O que o registro de acesso do servidor mostrou**, e que nenhuma inspeção do banco revelaria:

```
23:12:15  POST /conta/criar/   302   <- conta criada, com sucesso
23:12:16  POST /conta/criar/   200   <- segundo envio: formulário de volta, com os dois erros
23:12:45  GET  /               302   <- ela nem sabia que estava cadastrada
23:12:52  POST /conta/entrar/  302   <- entrou pelo login, e funcionou
```

Um segundo entre os dois envios. **As duas mensagens eram verdadeiras e inúteis**: a conta e o CRP existiam
porque ela mesma os criara um segundo antes. O banco estava íntegro — nenhuma conta fantasma, nenhum CRP
duplicado, e o `aliceguedon4@gmail.com` nunca existiu. O defeito era inteiramente de percepção, e o custo foi uma
testadora concluir que o sistema a rejeitara duas vezes.

**Por que o atalho existente não a salvou:** `CriarConta.dispatch` manda para o painel quem já está logado, mas o
segundo envio chega **sem o cookie de sessão** do primeiro — os dois partiram da mesma página, quase juntos.

**Por que ela clicou duas vezes:** o plano gratuito do Render hiberna, e a primeira resposta pode levar meia
hora de segundos. Quem não vê nada acontecer clica de novo. A causa raiz é a espera sem sinal.

**Decisões, em três camadas porque uma só não cobre:**
- **O botão se desarma no primeiro clique** e passa a dizer que está criando, avisando que pode demorar. Resolve
  o caso comum, e ataca a causa — a espera silenciosa.
- **As mensagens deixam de ser fato de banco e viram saída.** "Psicólogo com este E-mail já existe" virou "Este
  e-mail já tem uma conta. Entre com ela — e, se não lembrar a senha, use Esqueci minha senha. **Se você acabou
  de se cadastrar, deu certo: é só entrar.**" A do CRP ganhou o mesmo tratamento.
- **O envio repetido idêntico entra, em vez de recusar.** Quem manda a senha correta da conta é o dono dela.
  Vale só para conta criada nos últimos cinco minutos: fora dessa janela isto seria um login sem o freio contra
  tentativa em massa (ADR-114), e o lugar de entrar é a tela de entrar.
- **"Idêntico" inclui o CRP**, e isso foi aprendido com um teste que já existia. A primeira versão comparava só
  e-mail e senha, e com ela quem reenviasse **corrigindo o CRP** seria logado na conta antiga — a correção que
  ele acabara de digitar sumiria sem aviso. CRP diferente não é duplo clique: é outra intenção.

**O teste reproduz o detalhe que importa** — um cliente **sem sessão** no segundo envio. Um teste que reusasse o
mesmo cliente passaria pelo atalho do `dispatch` e não provaria nada.


## ADR-127 — A escrita assistida se oferece onde serve, em vez de esperar ser procurada

**Status:** ✅ Aceita — Rodada 85.

**Pedido do usuário:** "quero que nao seja necessario em ir configuraçoes pra saber que a pessoa pode usar ia,
quero que na tela dos prontuarios tenha algo no final da tela perguntando se a pessoa quer habilitar a ia... sem
precisar ter tanta burocracia"; e, sobre o cadastro, "tem que ser perguntado se ela quer que habilite a ia de
prontuario ou nao, para que ela possa escolher logo de inicio"; e "tem que ter um aviso depois de habilitado de
que caso a pessoa queira desabilitar a ia ela tem que ir em configuraçoes, e a palavra configuraçoes é clicavel".

**O que motivou.** De **três** testadoras reais, **duas** estavam sem a escrita assistida — e nenhuma havia
decidido isso. O interruptor morava no fim de um cartão de Configurações, depois do controle de despesas, que
não é lugar onde se procura algo de prontuário. Uma delas escreveu quatro prontuários à mão sem saber que o
recurso existia. O custo não foi um defeito: foi o recurso central do produto não ser avaliado por quem foi
convidado a avaliá-lo.

**O que NÃO muda, e é o ponto:** a escrita assistida continua **nascendo desligada** (ADR-111). Ela manda
conteúdo de sessão para um serviço de fora, e ninguém entra nisso sem marcar uma caixa. A mudança é de
**descoberta**, não de consentimento — perguntar não é inscrever.

**Decisões:**
- **A pergunta entra no quiz de cadastro**, no mesmo passo das despesas, com o texto que diz para onde o relato
  vai e o que é trocado por código antes. Desmarcada por padrão.
- **Um convite no fim da tela de prontuários e da de escrever**, com um botão que liga em um clique. Aparece
  **só para quem não tem** — quem já ligou não precisa ser convidado — e **só se o servidor tiver chave**:
  oferecer o que não funcionaria no clique é pior que não oferecer.
- **Ligar é POST, nunca link.** Isto muda a conta, e um link seria disparado por um prefetch do navegador.
- **O caminho de volta vai como link, em dois lugares.** A mensagem de "ligada" traz **Configurações** clicável;
  e o mesmo lembrete fica **dentro do bloco de gravação**, porque a mensagem passa e o bloco não — quem ligou
  semanas atrás e quer desligar não deveria precisar procurar onde.


## ADR-128 — As horas de trabalho param no presente; o gráfico de horários não pula horas

**Status:** ✅ Aceita — Rodada 86.

**Relato do usuário (via testadora):** "alguns graficos estao bugados".

**Dois defeitos, medidos na conta real dela em 14/10:**
- **"Horas de trabalho" contava o futuro.** O cartão diz "como a sua agenda **funcionou**" — passado — mas somava
  o compromisso fora da clínica (ADR-122) do período inteiro, enquanto a sessão só entra quando registrada como
  realizada. Dois critérios no mesmo número: no mês, 23 dos 35 compromissos ainda não tinham acontecido (32h40
  viravam 17h); no ano, contava até dezembro, embora ela tivesse começado em outubro. Agora conta **só até hoje**.
- **O gráfico de horários pulava horas vazias.** `retrato_da_agenda` devolvia só as horas com sessão, e o gráfico
  de barras desenhava "11h" colado em "18h" como vizinhos — a forma dizia "tarde cheia" com a tarde vazia.
  `_faixa_de_horas` preenche de min a max, com zero no vão.

## ADR-129 — O horário livre na agenda ganha cor

**Status:** ✅ Aceita — Rodada 86.

**Pedido do usuário:** "mude a cor dos horarios livres na agenda, o branco ta sem graça demais, escolha uma cor
que orne com a agenda mas que seja mais vivida".

O cartão de horário livre era transparente com borda tracejada fina — sumia na folha. Virou o verde-oliva lavado
da paleta terrosa (o tom de `--ok`, rebaixado): diz "disponível" sem competir com a sessão. O tracejado fica, que
é o que distingue um vago de um cartão com paciente dentro.

## ADR-130 — Senha forte no cadastro

**Status:** ✅ Aceita — Rodada 86.

**Pedido do usuário:** "quero que precise fazer uma senha mais forte na hora do cadastro, o cadastro vai pedir uma
senha com letra maiuscula, minuscula, simbolo e numeros".

Um validador novo (`SenhaForteValidator`) entra na lista do Django, ao lado dos que já existiam. Vale em **todo**
lugar que chama `validate_password` — cadastro, troca e recuperação —, e não num formulário só. A mensagem lista o
que **falta** ("A senha precisa de uma letra maiúscula e um símbolo"), não o enunciado da regra: quem errou quer
saber o que acrescentar.

## ADR-131 — Remarcar e cancelar podem ser cadastrados antes da sessão

**Status:** ✅ Aceita — Rodada 86.

**Pedido do usuário:** "quero que seja possivel remarcar um atendimento antes dele acontecer, porque até entao só
pode remarcar depois que passa do horario do atendimento, só que na maioria das vezes a remarcação é feita antes".

A regra "só se cadastra o que já aconteceu" barrava os cinco estados no futuro. Faz sentido para **presença e
falta** — não há como saber antes se o paciente veio. Não faz para **remarcação e cancelamento**, que são
decisões da véspera: o paciente liga e desmarca. Agora `EXIGEM_TER_ACONTECIDO = {REALIZADA, FALTOU}`, e só esses
dois são barrados no futuro. A sessão remarcada antes já aparece na agenda do destino, como sempre (ADR-068).

## ADR-132 — O pagamento registra se o recibo foi emitido, e lembra quando não

**Status:** ✅ Aceita — Rodada 86.

**Pedido do usuário:** "na hora de registrar pagamentos, aparece nas informaçoes perguntando se a pessoa emitiu ou
nao o recibo referente aquele pagamento... se ela tiver marcado nao, aparece nos lembretes o lembrete de que a
pessoa tem um recibo a emitir, e aí depois de emitido ela volta nesse lembrete, clica nele e aparece o pagamento
para ser editado, e entao a pessoa marca que ela emitiu, e aí some essa pendencia".

Emitir o recibo (Receita Saúde) é obrigação legal do psicólogo, e fácil de esquecer na correria — então vale o
sistema não deixar passar.

**Decisões:**
- **Campo `recibo_emitido` no pagamento, `default=True`.** O padrão é "emitido" para os pagamentos que já existiam
  não nascerem como pendência falsa ao ligar o recurso — os 6 da produção não viram 6 lembretes.
- **A pergunta no registro é obrigatória e sem opção marcada de saída.** "Sim, já emiti" ou "ainda não — me lembre
  depois". É um clique a mais por pagamento, que é o custo do que foi pedido.
- **Marcado "não", vira lembrete no painel**, ao lado dos outros. Clicar abre o pagamento para **editar** — tela
  nova `EditarPagamento`, que faltava —, e lá a pessoa marca "sim" e a pendência some. O valor e a forma também
  ficam editáveis ali, porque "editar o pagamento" é o que foi pedido e corrigir um valor é o mesmo gesto.

## ADR-133 — Dar um mês de mensalidade como quitado à mão

**Status:** ✅ Aceita — Rodada 86.

**Pedido do usuário:** paciente que começou no meio do mês e, por combinação, paga só metade neste primeiro mês;
registrou metade do valor e o sistema mostrava o restante como pendente — dívida que não existe.

Em vez de acoplar isso ao cadastro do paciente, uma marca simples: tabela `financeiro.MensalidadeQuitada` (caso +
`mes_referencia`, uma por caso/mês, com RLS própria). Quando existe, a cobrança daquele mês tem `saldo = 0` e
`quitada = True`, mas **o que foi pago continua no faturamento** — a marca só zera a pendência, não apaga pagamento.
Dá para reabrir (`reabrir_mensalidade`). Serviços `quitar_mensalidade_a_mao`/`reabrir_mensalidade`; só vale para mês
que tem mensalidade combinada. A cobrança é derivada (ADR-062), então nada disso é um pagamento fantasma.

## ADR-134 — O aniversário saiu do painel e virou pop-up do dia

**Status:** ✅ Aceita — Rodada 87.

**Pedido do usuário:** "quero que o aniversario do paciente saia do dashboard e se torne um pop up que aparece na
tela no dia do aniversario do paciente".

O card fixo de "Aniversariantes do mês" (ADR-084) saiu do painel. No lugar, `aniversariantes_de_hoje` traz quem faz
aniversário **hoje**, e o painel abre um modal do Bootstrap com esses nomes ao carregar. Para não repetir a cada
navegação, o "visto" do dia fica no `localStorage` (`aniversario-visto-AAAA-MM-DD`) — conveniência por dispositivo,
que não precisa do servidor e segue a regra de envolver todo acesso a `localStorage` em try/catch. Sem JavaScript o
modal não abre sozinho, mas o bloco continua no HTML, então a lembrança nunca some de vez. `aniversariantes_do_mes`
fica no código (ainda tem teste), apenas deixou de alimentar o painel.

## ADR-135 — A barrinha de frequência da lista é o total histórico, não o mês

**Status:** ✅ Aceita — Rodada 87.

**Pedido do usuário:** "a barra de frequencia do paciente tem que ser do total da frequencia do paciente, não só do
mes. pra ficar mais real o quanto o paciente realmente vai".

A barrinha de cada bloco da lista de pacientes vinha de `presenca_dos_pacientes(periodo)` — só o mês selecionado, o
que num paciente que some há semanas dava um número enganoso. Agora vem de `presenca_total_por_caso`, que soma
**todo o histórico** em **uma** consulta agrupada por caso e situação (nota de desempenho: telas em lote, nunca item
a item). O gráfico/seletor de período ao lado continua respondendo "como foi este mês" — são duas perguntas
diferentes, e cada uma tem a sua escala. A barra da ficha do paciente (`frequencia_do_paciente`) já era o total.

**Atualização (2026-11-15), a pedido da usuária:** a ficha passou a mostrar **os dois recortes** — o **mês corrente por
padrão** e um alternador ("Desde o início") para o **histórico inteiro**. `frequencia_do_paciente` agora devolve
`{mes, total, rotulo_mes}` (dois `Presenca`); `presenca_do_paciente(paciente, periodo=None)` recorta por período
quando pedido. O alternador é CSS puro (`:has()`, como a ADR-142), sem JavaScript; sem suporte a `:has()`, fica no mês,
que é o padrão. Os dois recortes usam o parcial `pacientes/_frequencia.html`, para mês e total se lerem iguais.

**Adendo à ADR-131:** cadastrar remarcação/cancelamento antes do horário já funcionava; o que travava na prática era
o formulário da sessão prevista vir com "Presente" pré-marcado — escolha que a tela recusa numa sessão futura. Agora,
quando a sessão **ainda não aconteceu** (inclusive mais tarde hoje), o form não pré-seleciona estado e mostra um
aviso de que ali se registra remarcação ou cancelamento; presença e falta, só depois.

## ADR-136 — O financeiro passa a abranger ganhos fora da clínica

**Status:** ✅ Aceita — Rodada 88. Resolve a P-112.

**Pedido do usuário:** "quero ampliar o financeiro e fazer com que o psicologo possa adicionar ganhos e pagamentos
dele referente a trabalhos que nao sao da clinica... supervisao, ong, outro trabalho remunerado clt... esse
pagamento nao estaria vinculado a pacientes... vai pedir de qual trabalho recebe, forma de pagamento, data prevista
ou limite para receber, e vai contar como pendencia no mes... visao completa de quanto ele realmente ganha."

Até aqui o financeiro era todo **derivado de paciente**: a cobrança é cálculo (ADR-062), e o `Pagamento` é sempre
de um `caso`/`consulta`. Um ganho sem paciente não tinha onde entrar. A ADR-122 pôs a supervisão/ONG só na agenda,
de propósito; a P-112 avisou que um dia o faturamento real ficaria maior que o mostrado. É esse dia.

**Decisões (confirmadas pelo usuário):**
- **Modelo próprio, espelho da `Despesa`.** `ReceitaExterna` (trabalho, valor, forma, `vencimento` = data prevista/
  limite, `mensal`+`fim`, `entra_no_carne_leao`, observação) + `RecebimentoExterno` (a "baixa": mês, recebido_em,
  valor). A ocorrência de cada mês é **cálculo** (`financeiro.receitas_externas`), como despesa e cobrança; gravado
  é só a receita e o recebimento. Lançado à mão — o sistema não deriva isso de consulta nenhuma.
- **Repete todo mês.** CLT e supervisão fixa são uma linha que aparece todo mês; o bico, avulso. Sem isso, o
  psicólogo relançaria o salário todo mês.
- **`entra_no_carne_leao` por lançamento.** Supervisão autônoma é tributável e entra; salário CLT já é tributado na
  fonte e **não** entra. Não há cálculo de imposto ainda — o campo guarda a verdade para a previsão futura não
  misturar regimes. (A P-95, do teto da dedução, segue aberta.)
- **Soma na tela, com detalhamento.** No fluxo de caixa o total de receitas passa a incluir os externos, com duas
  linhas "da clínica" × "outros ganhos"; `Fluxo` ganhou `externas_recebidas`/`externas_a_receber` e deixou
  `receitas_recebidas`/`receitas_a_receber` como **só clínica**, para não mudar a semântica de quem já os lia.
- **Pendência no mês.** O que ainda não caiu (do mês corrente para trás) vira pendência no painel —
  `recebimentos_pendentes` —, e o "quanto ganhei no mês" do painel (`recebido`/`a_receber`) passa a incluir os
  externos. Mês futuro não entra: o que ainda vai vencer é previsão, não pendência (mesma regra da cobrança).
- **Tela própria, visível para todos.** Nova aba "Outros ganhos" no financeiro (espelho da de Despesas), **sem** o
  gate `usa_despesas` (ADR-100): ganho é de todo mundo. RLS própria nas duas tabelas (migração 0010).


## ADR-137 — A IA escreve a evolução em texto corrido, sem títulos (como o modelo do CFP)

**Status:** ✅ Aceita — Rodada 89.

**Pedido do usuário:** conferir, contra o Manual Orientativo do CFP (2025), se a IA de prontuário monta o texto do
jeito certo — em especial se cada tópico precisa de título.

**O que o manual pede.** A estrutura mínima (Res. CFP nº 001/2009, Art. 2º) tem quatro **seções do documento**:
identificação; avaliação da demanda e objetivos; **evolução do trabalho e procedimentos**; encaminhamento/
encerramento. A evolução é descrita como "a **data do encontro** e, logo em seguida, a **síntese** da prestação de
serviço", e o **modelo de prontuário do Anexo** (pág. 56) mostra cada sessão como um único registro corrido —
"Data/horário + (registro do atendimento realizado e dos procedimentos utilizados)", **sem subtítulos**.

**O que a IA fazia de errado.** O prompt (`prontuarios/ia.py`) obrigava **quatro títulos em negrito** dentro da
evolução de **uma** sessão — e dois deles ("Avaliação da demanda e enquadre", "Encaminhamentos... continuidade")
**repetiam seções do documento** que o manual põe à parte e que a `FichaDoProntuario` já guarda (demanda e
encerramento). Pior: o prontuário impresso mostra `data — {{ texto }}` **sem render de Markdown**, então os `**`
apareciam literais no documento final.

**Correção.** O prompt passou a pedir a evolução como **síntese em texto corrido, de um a três parágrafos, sem
títulos/subtítulos/marcadores/negrito**, descrevendo de forma integrada: tema trabalhado → procedimentos e
intervenções → evolução e resposta do paciente → intercorrências/combinados/continuidade. Mantidas intactas as
salvaguardas (não identificar, não inventar — "Sem registro sobre este ponto nesta sessão." —, não atribuir
técnica a escola teórica). Os quatro **PONTOS de entrada** (o que se pede ao psicólogo no áudio) não mudaram — são
roteiro de fala, não formato de saída. Teste novo trava o texto corrido e impede os títulos de voltarem.

## ADR-138 — Tour de boas-vindas no primeiro painel

**Status:** ✅ Aceita — Rodada 90.

**Pedido do usuário:** um pop-up de boas-vindas depois do cadastro, mostrando todas as funções do sistema, com
explicação e imagens.

**Decisões (confirmadas):**
- **Aparece uma vez, e não é reabrível.** Novo campo `Psicologo.boas_vindas_vistas_em` (data). Nulo = ainda não
  viu; o painel mostra o tour no primeiro acesso depois do cadastro. Ao fechar, o front faz um POST
  (`contas:boas_vindas_vistas`) que grava a data, e o tour não volta. Sem link para reabrir (decisão do usuário).
- **Modal em passos**, por cima do painel (não tira a pessoa do lugar): avançar/voltar/pular, progresso "n / N",
  e no último passo "Começar a usar". Tem prioridade sobre o pop-up de aniversário no primeiro acesso.
- **Ilustração por ícone agora; screenshot depois.** Cada passo mora em `contas/boas_vindas.py` (lista de `Passo`)
  e mostra um ícone do Bootstrap. O template marca, em comentário, onde trocar o bloco do ícone por um
  `<img src="{% static 'img/tour/<chave>.png' %}">` quando houver print real — um arquivo por passo. Não uso
  `{% static %}` ainda porque o `ManifestStaticFilesStorage` quebra com arquivo inexistente.
- **Passos:** bem-vindo · painel · pendências · agenda · meus horários · pacientes e convite · prontuário por IA ·
  financeiro · recibos e carnê-leão · outros ganhos · documentos · aniversário · pronto. (Os três últimos pedidos
  do usuário — aniversário, como funcionam as pendências, meus horários — incluídos.)

**Nota:** as 3 contas que já existem em produção têm o campo nulo, então verão o tour uma vez no próximo painel —
inofensivo e até informativo; não vale backfill.

## ADR-139 — Estado "Agendada": a sessão avulsa que ainda vai acontecer

**Status:** ✅ Aceita — Rodada 91. ⚠️ **Revisada pela ADR-142** (a palavra "Agendada", o azul próprio e a sugestão
de "Presente" na data passada saíram; o estado `AGENDADA` ficou) e **pela ADR-168** (encerramento, valor guardado,
contas do Painel).

**Pedido do usuário:** "o site nao deixa marcar consulta avulsa antes dela ter acontecido... é necessario marcar uma
consulta avulsa antes do horario dela pra que a agenda fique fiel ao que a pessoa marca."

**O buraco.** A consulta tinha cinco estados, todos "o que aconteceu"; a avulsa nascia como "Presente", barrada no
futuro (ADR-131, correto). Para paciente recorrente a sessão futura aparece sozinha (prevista pela frequência), mas
a avulsa nova — primeira sessão, sessão extra — não tinha como entrar na agenda antes de acontecer. A remarcação-
antes (ADR-131) e o adendo da ADR-135 não cobriam isso; o usuário tinha razão.

**Decisões (ambas as recomendações, confirmadas):**
- **Sexto estado `AGENDADA` ("Agendada").** Marcada, ainda vai acontecer. `COBRA_POR_PADRAO[AGENDADA] = False` (não
  cobra), fora de `EXIGEM_TER_ACONTECIDO` (aceita no futuro), e **dentro de `OCUPAM_O_HORARIO`**: reserva o horário
  e some das vagas livres, como uma sessão de verdade.
- **Não conta presença.** `Presenca.somar` ignora `AGENDADA` (não aconteceu) — `.get` no lugar do acesso direto.
- **Agendada que passou vira pendência.** `agendadas_vencidas()` traz as `AGENDADA` com `inicio <= agora`; entram no
  painel como "sessões agendadas para atualizar", com link para a consulta dizer o que aconteceu. Ao editar para
  presente/falta/cancelada, some da pendência. (É consulta gravada, diferente da prevista, que é cálculo.)
- **Agenda.** Cartão azul calmo "agendada" (distinto da prevista petróleo e da remarcada lilás); passado o horário
  sem atualizar, fica âmbar "agendada · atualizar". No cadastro avulso, data futura **sugere** "Agendada" e data
  passada "Presente" — só sugestão, respeita a escolha manual. Mensagem do bloqueio de presente/falta no futuro
  agora aponta "Agendada" como o caminho.

## ADR-140 — Redesign Polaris: céu índigo, cartões brancos, Figtree/Newsreader (revoga a ADR-108)

**Status:** ✅ Aceita — Rodada 92. Planejamento; implementação no ramo `redesign`, fora do ar até a usuária aprovar
o conjunto. Fonte da verdade do visual: `design/POLARIS_DESIGN.md` e `design/tokens.css`.
⚠️ **Revista pela ADR-171 (2026-12-20):** o acento índigo #544CE8 virou o Jacarandá #8252C0, com dock claro.
⚠️ **Revista em parte pela ADR-168, item 8 (2026-12-18):** o campo onde a psicóloga escreve é Figtree, não Newsreader;
a Newsreader fica nos títulos e no papel.

**Pedido da usuária:** aplicar o redesign fechado fora do sistema (guia + tokens), no computador e no celular, com o
design acompanhando as atualizações futuras pela seção 3.2b do `claude.md` e, depois, pela vitrine de componentes.

**Nova direção.** Fundo "céu" em degradê lavanda com luz índigo no topo, cartões brancos com sombra suave e grão por
cima; acento **índigo #544CE8**; **Figtree** na interface e **Newsreader** em título de página/seção e texto clínico;
**Claro, Noturno e Seguir o computador** por `data-bs-theme` no `<html>` (vindo do servidor), e densidade
**Confortável/Compacta** por `data-densidade` — as duas preferências na conta. Mantida a regra "variável primeiro,
componente depois, tela nunca". Tudo no mesmo template, com CSS por faixa de largura (≤767px celular).

**O que muda nas decisões em vigor** (seção 12 do guia):
1. **ADR-108 (direção terrosa) revogada.** Pêssego/terracota/Bitter saem.
2. **ADR-088, a parte da barra, revista.** A barra vira **dock flutuante que não expande** (nome em balão); o topo
   com o caminho e as sub-abas do paciente continuam. No celular o dock vai para baixo, com o nome sempre visível.
3. **ADR-097 (cantos) com novos valores:** controle 10px, cartão 14px, painel 18px, dock 22px.
4. **ADR-090 revista:** sombra passa a separar o cartão do céu (cartão leve; flutuante forte; botão principal); o
   brilho como resposta a gesto continua, e a única celebração é a estrela em "tudo em dia".
5. **ADR-110, em parte:** a regra de medir ΔE ≥ 10 entre estados continua e as cores novas passam (guia §2.2). Saem
   a barra lateral de 5px com a cor cheia do estado e o "só a cadastrar tem preenchimento" — os estados se separam
   por fundo, borda, ícone e palavra.
6. **Tema deixa de ser "um só":** Noturno, Seguir o computador e densidade Compacta entram como preferências da conta.
7. **Caixa alta sai da interface** (a `.rotulo` não se usa nas telas novas).
8. **Cadastrar sessão e Novo paciente viram painel lateral** e, ao salvar, a pessoa continua onde estava — hoje
   `atendimentos/views.py` redireciona para a semana (`_semana_de`); muda. Sem JS, vira página que volta à origem.
9. **No cadastro de sessão nada vem pré-marcado** (hoje `CadastrarPrevista.get_initial` deixa "Presente"): a escolha
   é sempre um gesto, pela regra de não haver atalho de presença.
10. **ADR-138 (tour) ganha visual novo** e ajustes de texto em `contas/boas_vindas.py` (guia §15); o comportamento
    (uma vez, sem reabrir, prioridade sobre o aniversário) não muda.

**Decisões da usuária nesta rodada:** borda de campo **`#8E8CA4`** (cumpre 3:1, em vez do `#D6D5E6` do tokens, que
dá 1,45:1); padrões da conta nova **tema "Seguir o computador"** e **densidade "Confortável"**. E, já decididas
antes: a barra lateral de estado da ADR-110 sai; no cadastro de sessão nada vem pré-marcado; os formulários curtos
sem prancheta (frequência, cobrança, quem paga, responsável) seguem páginas no visual novo, voltando à ficha.

**Intacto:** regra de negócio, modelo de dados, segurança, a ADR-039 (o sistema não fala com paciente) e a ADR-111
(o que a IA vê). O redesign é visual e de fluxo de tela.

**Comportamentos novos que o redesign introduz** (trabalho das etapas, não só CSS): **Desfazer** no aviso (liga aos
`excluir_*` já existentes); **painel lateral que mantém a pessoa na tela ao salvar** (muda o redirect da view, com
origem no POST e fallback sem JS); **tema e densidade como campos da conta**; a **vitrine `/vitrine/`**. O `grao.png`
não veio no pacote — é gerado como ruído 256×256 de alfa baixo e servido como estático (whitenoise), na etapa 1.

## ADR-141 — WhatsApp do Polaris: app próprio e conta de mensagens própria

**Status:** ✅ Aceita — Rodada 93. Infraestrutura na Meta; o uso (o que se envia, a quem) **não** está decidido.

**Contexto:** o Polaris ganhou número dedicado (+55 31 8779-6335) para o sistema de recados. O portfólio Associação
Allos já tinha o app **Sofia**, com webhook apontando para outro sistema, e a conta de mensagens **Sofia**, com o
número da Associação Allos.

**Decisão do usuário:** o Polaris tem **app de desenvolvedor próprio** e **conta de mensagens (WABA) própria**, no
mesmo portfólio. A Flávia é da Allos e pode ver a Sofia; o motivo é organização, não isolamento.

**Por quê (fatos da Meta):**
- O número pertence à conta de mensagens, não ao app; o app só ganha acesso. Não há o que "mover" entre apps.
- Cada app tem **uma** URL de webhook. Usar o app Sofia mandaria as respostas dos pacientes do Polaris ao servidor
  da Sofia (dá para contornar com URL alternativa por número, mas fica implícito e frágil).
- O token é dado sobre a conta de mensagens inteira: na conta Sofia, ele enviaria também como Associação Allos.
  Na conta própria, o token do Polaris só alcança o número do Polaris.
- App Secret, token, modelos, cobrança e relatórios ficam separados por produto.

**Consequências:**
- Os modelos aprovados na conta Sofia não valem na Polaris: precisam ser recriados e reaprovados.
- A moeda da conta Polaris é definida uma vez e não muda (BRL).
- Segredos (token, App Secret, verify token) ficam fora do repositório; o PIN de duas etapas fica com o Paulo.
- IDs e o que falta: `demandas.md`, seção "Lembretes por WhatsApp".
- ⚠️ **Não resolve** os conflitos com a ADR-039 (mensagem ao paciente), a ADR-043 (nada clínico no WhatsApp — o
  nome do paciente num lembrete já revela tratamento) e o I-05 (agendador). Ficam para a decisão de uso.
## ADR-142 — "Como foi a sessão?" em opções grandes; "Agendada" vira "Prevista" (refino da ADR-140, revisa a ADR-139)

**Status:** ✅ Aceita — Rodada 93. Primeiro dos refinos pós-deploy da ADR-140.

**Pedido do usuário:** o interior do "Cadastrar sessão" ainda eram bolinhas (radio), não as **"4 opções grandes"** das
pranchetas. E, sobre a ADR-139: "não é pra duplicar a informação. uma sessão prevista é uma sessão prevista, não
precisa duplicar com a palavra agendada. e quero poder cadastrar uma avulsa antes dela acontecer, e aí ela estará
como prevista."

**Decisões:**
- **Opção grande (componente novo no `_tema.html`, na vitrine):** cartão com ícone em quadradinho colorido;
  selecionado = contorno índigo e fundo `#F0F0FF` (`--tinta-fundo`). O rádio real fica dentro do cartão; `:has()`
  dá o destaque sem JS.
- **Os 6 estados em 4 conceitos:** Presente, Faltou, **Cancelou** (um cartão que abre a sub-escolha *quem desmarcou:
  o cliente / você* — e o "Cobrar" só quando o cliente, ADR-065) e Remarcou. Nada vem pré-marcado (ADR-140 §10).
- **Antes da sessão acontecer**, Presente e Faltou somem (exigem ter acontecido); sobram **Remarcar e Cancelar**. No
  avulso isso é dinâmico pela data+hora escolhida; na prevista/correção vem do servidor (`situacao_futura`), e aí o
  CSS já esconde sem depender de JS.
- **"Agendada" deixa de existir na interface — é "Prevista".** Para quem usa, a avulsa marcada antes da hora é só uma
  sessão prevista: mesma palavra e mesma cor da prevista pela frequência (cartão `esperada`; passou sem cadastrar,
  `pendente`). O nome **interno** do estado segue `AGENDADA` (sem migração de banco); muda só o rótulo e a cor.
  Removidos o cartão/tokens `agendada` e a entrada da legenda. **Revisa a ADR-139** nestes dois pontos (o estado e o
  mecanismo continuam; o azul separado e a palavra, não).
- **Só salvar uma avulsa futura deixa-a prevista:** o padrão do estado é `AGENDADA` e o JS o retira quando a data já
  passou (para a escolha ser um gesto); sem JS, a futura ainda fica prevista ao salvar.
- **Painel: as duas pendências de sessão viram uma.** A prevista pela frequência (cálculo) e a avulsa marcada antes
  (gravada) são o mesmo conceito para quem usa — agora num bloco só ("N sessões previstas esperando cadastro"), cada
  item com seu link.
- **Painel lateral passa a re-executar os scripts do conteúdo injetado** (`innerHTML` não roda `<script>`), para o
  filtro por data funcionar também dentro do painel — onde o cadastro avulso de fato abre.

## ADR-143 — Céu do Claro mais cheio e poeira de estrelas no alto (revisa o céu da ADR-140)

**Status:** ✅ Aceita — escolha da usuária no canvas de design ("Fundo 2 · lavanda com poeira de estrelas"),
já medida e especificada. Mexe só no fundo; revisa a parte do céu da ADR-140, sem tocar no resto do redesign.
⚠️ **Revista pela ADR-171 (2026-12-20):** o céu virou fim de tarde (ainda cheio até o fim) e a poeira virou carta
celeste, sem as estrelas de oito pontas. Continuam: parada, no alto, atrás de tudo, sumindo ao descer.

**Decisões:**
- **Céu do Claro mais cheio:** o degradê vai até o fim da página em lavanda (`#D9DBFA → #E7E6F7`), em vez de
  clarear para quase branco (`#FBFAFD`). `--fundo` passa a `#E2E2F9`. **O Noturno não muda de cor.**
- **Poeira de estrelas no alto de cada tela** (Claro e Noturno): `.poeira` no `base.html` logo após o `<body>`,
  estilizada no `_tema.html`. Pontinhos em `radial-gradient` + estrelas de oito pontas (SVG). **Nunca piscam nem
  se mexem** (sem animação). Fica **presa ao alto da página** (`position: absolute`, rola junto — não acompanha a
  tela), **atrás de tudo** (`z-index: 0`, abaixo do topo, dock, cartões, painéis e modais), não pega clique
  (`pointer-events: none`), e **some ao descer** (máscara que apaga de 32% a 100% da sua altura). No celular fica
  mais baixa e mostra só as duas estrelas de oito pontas (as outras são `so-largo`). As telas de entrada
  (`_entrada.html`) têm layout próprio e não a incluem.
- **Texto secundário direto sobre o céu escurece** (`--suave-fundo`): no Claro, `#4F5269` (4,6:1 no ponto mais
  escuro da luz do topo; o `--suave` de hoje cairia a 3,7:1 ali). Usado no caminho do topo, na conta do topo e no
  apoio dos títulos de página (data, subtítulo, contagem ao lado do título). Dentro de cartão, `--suave` continua.
  No Noturno `--suave-fundo` é igual ao `--suave` (o céu já é escuro).
- **Grão do Noturno removido (`.55` → `0`):** em tela de alta densidade (retina/celular, 2×) a textura de ruído
  virava estática pesada. A usuária pediu um "modo noturno de verdade, sem esse estático"; o Noturno fica com o
  degradê escuro liso e a poeira no topo, sem grão. O Claro mantém o grão (`.12`, sutil). Único ajuste no Noturno.

## ADR-144 — Lembretes por WhatsApp: para o psicólogo e para o paciente, com consentimento e sem conteúdo clínico

**Status:** ✅ Aceita — 2026-11-02 (grill-me de 3 rodadas). Revisa em parte a **ADR-018** e a **ADR-039**, estende a
**ADR-043**. Spec completa (RF/RNF/critérios) em `demandas.md` → "Lembretes por WhatsApp"; mecânica da Meta em
`WHATSAPP.md`.

**Decisão do usuário:** o Polaris passa a enviar lembretes por WhatsApp pelo número próprio (**+55 31 8779-6335**),
**para o psicólogo e para o paciente**, cada um ativável/desativável/personalizável. O lembrete é **só aviso** — quem
registra presença/falta/cancelamento/remarcação continua sendo o psicólogo (ADR-060).

**O que fica decidido:**
- **Ao paciente** (opt-in por paciente, com **consentimento registrado** — marcação + data — declarado pelo psicólogo):
  - *Confirmação de sessão* (modelo `lembrete_compromisso`, botões Sim/Não), com antecedência que o psicólogo escolhe
    (24h/12h/6h/3h ou valor livre). A mensagem **identifica o psicólogo** e diz "atendimento" — relaxação consciente
    da discrição, "por enquanto", porque o paciente consentiu e já sabe do que se trata.
  - Ao responder, o Polaris fecha a conversa em texto livre (dentro da janela de 24h aberta pelo botão): "Agradecemos
    sua confirmação!" / "Obrigado por nos informar, seu/sua psicólogo(a) irá entrar em contato…".
  - *Aviso de pagamento* no vencimento (modelo `aviso_pagamento`), também identificando o psicólogo.
- **Ao psicólogo** (opt-in no cadastro e em Configurações): recebe a **confirmação/não** dos pacientes (modelos
  `paciente_confirmou`/`paciente_nao_vem`, **só primeiro nome** + "compromisso" — mitigação da ADR-043), a **agenda da
  manhã** (padrão 07:00) e as **pendências da semana** (padrão segunda 08:00), ambas **sem nome de paciente**.
- **Interruptor-mestre** por conta; sem ele, nada sai.

**Por que revisa as ADRs:**
- **ADR-018** (lembrete do dia a dia fora do WhatsApp, por custo de agendador): agora **tem** WhatsApp, e o agendador é
  um **cron externo gratuito** batendo a cada ~15 min numa rota protegida do Polaris (resolve o I-05 sem custo).
- **ADR-039** (o sistema nunca fala com paciente): agora **fala** — mas só lembrete, o paciente continua **sem login e
  sem portal**, só **recebe** e **responde Sim/Não** por botão, com consentimento.
- **ADR-043** (nada clínico pela Meta): mantida. Ao psicólogo, só primeiro nome; ao paciente, só o que já é dele.

**Restrições que continuam valendo:** adaptador único para a Meta (como `prontuarios/ia.py`); erro da Meta nunca
derruba a tela; **modo simulado** enquanto a conta Meta não tiver **cartão** (sem ele, modelo fora da janela não sai —
`131042`); webhook com verificação de assinatura e normalização do 9º dígito; segredos só no `.env`/Environment; testes
com a Meta simulada; isolamento por psicólogo (ADR-001).

**Pendências operacionais (não são decisão de produto):** ~~cadastrar o cartão na conta Meta~~ (✅ 2026-11-04);
~~criar e aprovar os modelos~~ (✅ 6 modelos na conta Polaris, 2026-11-11); ~~configurar o cron externo~~
(✅ **2026-11-13** — cron-job.org batendo em `/lembretes/disparar/` a cada 15 min, execução automática `Successful`
em produção, modo simulado); ~~subir a rota de webhook~~ (✅ **2026-11-13** — `/whatsapp/webhook/` registrado na
Meta pela API: callback + verify token conferidos no aperto de mão, WABA inscrita no campo `messages`).

**⚠️ Impedimento descoberto no teste de ponta a ponta (2026-11-13), CAUSA confirmada em 2026-11-15:** o número da
Polaris (+55 31 8779-6335) **envia mensagem de sessão mas NÃO entrega template.** Teste real ao número da Flávia:
texto livre dentro da janela de 24h **chegou**; template `agenda_do_dia` (aprovado) **não chegou** — nem frio, nem
na mesma janela em que o texto chegou. A Meta devolve `wamid` sem erro, mas a analytics da WABA não conta o template
nem como "enviado" (aceita e descarta antes de sair).

**Causa (campo `health_status` da API, sem precisar de login):** a WABA está `can_send_message: BLOCKED` com o erro
**`141006` — "There is an error with the payment method. This will block business initiated conversations."**
Conversa iniciada pela empresa = **template** (todo lembrete). Mensagem de sessão (resposta na janela de 24h) é
grátis, por isso passa. Ou seja: **o cartão posto em 2026-11-04 falhou / não foi aceito.** Não é o 9º dígito, opt-in,
nº de variáveis, qualidade do modelo, número novo nem o código. (O número também tem *display name not approved yet*,
mas isso só limita o volume, não é o bloqueio.) **Como todo lembrete é template, ir ao ar agora não entregaria nada.**

**Para ir ao ar (nesta ordem):** (1) **corrigir o método de pagamento na conta Meta** (só logado — a API não mexe em
pagamento) e confirmar `health_status` → `can_send_message: AVAILABLE`, reenviando um template de teste; (2) pôr
`WHATSAPP_APP_SECRET` no Environment do Render (valida a assinatura dos POSTs reais); (3) virar `WHATSAPP_ATIVO=True`.

## ADR-145 — A checagem de saúde responde antes da pilha de middlewares, para o Neon poder dormir (estende a ADR-114)

**Status:** ✅ Aceita — 2026-11-04.

**Contexto:** a conta do Neon da Allos triplicou (US$ 22 → US$ 86/mês), quase tudo compute. O projeto
`clinico-individual` (Launch) não suspendeu nenhuma vez de 02/10 a 31/10 — a única suspensão foi uma manutenção do
próprio Neon — e em novembro somava ~85 h ativas em ~3,5 dias: 100% do tempo, ~US$ 19,60/mês, contra ~US$ 1,70 de um
projeto de uso parecido que dorme. No Launch o Neon suspende após **5 min sem nenhum statement** (tempo fixo);
conexão aberta e parada não segura o banco, statement segura. A causa: o Render consulta `healthCheckPath: /saude/`
de poucos em poucos segundos, e embora a view não consulte nada, o `EscopoDoPsicologoMiddleware` envolvia **toda**
requisição em `transaction.atomic()` + `SET LOCAL ROLE hamilton_web` — inclusive a de saúde e as `@dispensa_escopo`.
Cada checagem virava BEGIN / SET LOCAL ROLE / COMMIT, e o banco nunca ficava 5 min parado.

**Decisão:** um `core.saude.SaudeMiddleware`, logo **depois** do `SecurityMiddleware` e antes de todos os outros,
responde `/saude/` com `ok` e devolve na hora. Sessão, autenticação, escopo, assinatura e quiz nem rodam.

**Por que middleware próprio, e não uma exceção dentro do `EscopoDoPsicologoMiddleware`:**
- O middleware de escopo é a camada de isolamento (ADR-046). Ensinar a ele uma lista de rotas que "não descem de
  papel" é abrir a porta que a ADR-046 fechou — a versão antiga também começou com uma exceção (o anônimo) e acabou
  com a superfície pública inteira rodando como dono. Ele continua **sem exceção nenhuma**.
- Mesmo com a exceção lá dentro, o `AuthenticationMiddleware` + `SessionMiddleware` ainda leriam `django_session`
  se a checagem viesse com cookie (de um navegador, ou forjado). Respondendo antes deles, zero é zero.
- **Depois do `SecurityMiddleware`**, não antes: é ele que aplica o `SECURE_REDIRECT_EXEMPT` da rota (a checagem chega
  em HTTP pela rede interna; um 301 seria lido como serviço caído) e os cabeçalhos de segurança.

**A fronteira:** comparação **exata** com `path_info == "/saude/"`. `/saude`, `/saude/x/`, `/saudex/` seguem o caminho
normal, com transação e `hamilton_web`. A rota não lê dado nenhum, então não há papel a afrouxar: ela simplesmente
não abre conexão. A view `core.saude.saude` continua com `@dispensa_escopo` e no `urls.py`, por garantia.

**Teste:** `core/tests/test_saude.py` — `GET /saude/` sob `CaptureQueriesContext` registra **zero** statements
(inclusive `SET LOCAL ROLE` e `SAVEPOINT`), com e sem cookie de sessão; continua 200 com `SECURE_SSL_REDIRECT`; e as
rotas vizinhas ainda emitem `SET LOCAL ROLE`.

**Fora do escopo desta ADR (relatado, não alterado):** o cron dos lembretes da ADR-144 (~15 min) também acorda o
banco; configuração do compute do Neon (tratada à parte).

## ADR-146 — Quinzenal é "par fixo de semanas do mês", não mais "de 14 em 14 dias" (revisa a ADR-053)

**Status:** ✅ Aceita — 2026-11-06 (grill-me de 3 rodadas). Revisa a definição de quinzenal da **ADR-053**/ADR-022.

**Contexto:** a psicóloga tem uma paciente quinzenal cuja agenda ficou errada depois de remarcações — a alternância
"semana sim, semana não" escorregou para o par de semanas errado do mês. Investigando, a definição vigente de
quinzenal era **estritamente 14 em 14 dias** a partir de uma âncora (`serie_semanal`, passo 14), e essa contagem, em
alguns meses, cai em **três** sessões no mesmo mês civil (ex.: dias 1, 15 e 29). Ela não quer isso: quinzenal, para
ela, é **duas sessões por mês, em duas semanas fixas**, nunca três.

**Decisão do usuário:**
- **(1)** Quinzenal passa a ser um **par fixo de semanas do mês**: **1ª e 3ª** ou **2ª e 4ª** ocorrência do dia da
  semana escolhido. São os únicos dois pares que garantem "sempre duas, nunca três" com 14 dias dentro do par; um par
  como "3ª e 5ª" deixaria mês sem 5ª semana com uma só sessão. A **5ª semana**, quando existe, é ignorada.
- **(2)** Aceito o custo: dentro do par o intervalo é de 14 dias, mas **entre o fim de um mês e o começo do outro ele
  pode esticar** (~21 dias). É o preço de "sempre duas por mês".
- **(3)** O **"de 14 em 14 dias" deixa de existir** — toda quinzenal é por par de semanas. Se um dia outro psicólogo
  precisar do 14-em-14 cravado, ele volta como uma terceira opção; não foi construído agora.
- Reajustar qual é o par é **editável**: é um campo na tela "Alterar frequência" (e no cadastro do paciente), trocado
  pelo fluxo de sempre — encerra a regra vigente e cria outra "desta data em diante" (ADR-022). Era a dor de origem.

**Modelagem:** `Recorrencia` ganha `semanas_do_mes` (`1E3`/`2E4`), obrigatório na quinzenal e vazio nas demais
(espelha o `Compromisso`: `clean()` + `CheckConstraint`). A semanal segue em `serie_semanal` (passo 7); a quinzenal
usa a nova `serie_mensal` (n-ésimo dia da semana no mês). `ocorre_em` passou a ser pertença em `ocorrencias`, como no
`Compromisso`. **O `Compromisso` não muda** — "a cada duas semanas" dele é visual (supervisão, ONG) e segue 14-em-14.

**Migração (ADR-022 na prática):** a `0008` adiciona o campo, **deriva** de cada quinzenal já existente o par mais
próximo do que ela previa (a semana do mês da primeira ocorrência da âncora) e só então crava a constraint — para a
agenda não dar salto brusco entre o deploy e o momento em que a psicóloga reabre "Alterar frequência" e escolhe o par
de propósito. Decisão **(3)** do grill: ela reacerta manualmente cada quinzenal (a âncora da paciente já estava errada
mesmo, é o momento natural de corrigir).

**Sem impacto financeiro:** a paciente é **mensal** (ADR-059), então duas-vs-três sessões no mês não muda cobrança. Se
fosse por sessão, mudaria, e seria o ponto de atenção — fica registrado para quem um dia cruzar quinzenal com
`POR_SESSAO`.

**Testes:** `agenda/test_recorrencia.py` (par 1ª/3ª e 2ª/4ª; mês de cinco semanas nunca tem três; 14 dias dentro do
par e ~21 virando o mês; respeita início e fim); `agenda/test_primeira_sessao.py` (a exceção da ADR-120 não mexe no
par); `atendimentos/test_servicos.py` (previsão por par, nunca três no mês; troca de frequência; quinzenais de pares
diferentes no mesmo horário não colidem, do mesmo par colidem).

## ADR-147 — Trocar o horário do paciente descarta as sessões que o horário antigo só previa (estende a ADR-022)

**Status:** ✅ Aceita — 2026-11-11 (relato de uso real).

**Contexto (nas palavras da usuária):** *"às vezes eu troco o horário do paciente para um novo horário lá nas
configurações dele, e uma sessão que já existia na semana continua existindo, o que não é verdade, ela já não existe
mais; isso acontece principalmente com pacientes quinzenais em que eu preciso mudar quais semanas ele realiza o
atendimento."* Ao mudar a frequência (dia/horário, ou as semanas do quinzenal — ADR-146), a regra antiga encerrava em
`a_partir_de` e parava de prever o **futuro**, mas a ocorrência que ela já previa para o **ciclo atual** e que a
psicóloga nunca cadastrou continuava aparecendo como pendência "a cadastrar" — uma sessão-fantasma, que não aconteceu
naquele horário porque o horário mudou.

**Decisão:** na própria tela "Alterar frequência", ao salvar, o sistema **lista** as sessões que o horário atual só
previa e que não foram cadastradas, e oferece **descartá-las** (marcado por padrão). Descartadas, elas **somem sem
virar registro**: a sessão prevista é cálculo, não consulta (ADR-060), então basta a regra antiga terminar **logo
depois da última sessão cadastrada**, em vez de em `a_partir_de`. Nada de estado novo no banco, nenhuma consulta
"cancelada" criada.

**Por que não é remarcação nem cancelamento:** "Remarcou" (ADR-068) é para uma sessão que foi para outro dia e o
sistema passa a **esperar**; aqui a sessão simplesmente **deixou de existir** no horário antigo e o paciente segue no
novo. "Cancelou pelo cliente/profissional" criaria um registro de cancelamento que não é verdade.

**Salvaguarda (ADR-022, o passado não se reescreve):** só se descarta o **rabo não cadastrado** depois da última
sessão real — o que foi cadastrado continua válido. A tela mostra exatamente quais datas somem, e há um aviso: se
alguma aconteceu, desmarque e cadastre-a antes. O descarte é opt-out por troca, não automático em silêncio.

**Escopo:** `atendimentos` (serviço `definir_frequencia`/`_encerrar` + `pendentes_descartaveis`, formulário, view e a
tela `frequencia.html`). **Testes:** `atendimentos/test_servicos.py` — descartar tira a prevista não cadastrada e
preserva a cadastrada; sem pedir, a prevista antiga segue pendente.

## ADR-148 — Mapa do caso: notas de estudo de caso, fora do prontuário, sem IA na primeira versão

**Status:** ✅ Aceita — 2026-12-01 (E11, decisões da Flávia após a pesquisa)

**Contexto:** a Flávia quer, dentro do Polaris, algo parecido com o Obsidian: notas sobre o caso escritas à mão,
ligadas umas às outras, para estudar o caso. A pesquisa (registrada no E11 de [demandas.md](demandas.md)) mostrou
que o Obsidian é código fechado e que o formato do Canvas (JSON Canvas 1.0) é aberto, com licença MIT.

**Decisão:**
1. **Começa só com notas e ligações**, parecido com o Obsidian: `[[ligação]]` entre notas e a lista do que aponta
   para cada nota. Melhora com o uso. Ordem: notas com ligações → quadro do caso → visão de grafo.
2. **Sem IA na primeira versão.** "Cruzar e mostrar padrões" é feito por código (contagem, linha do tempo, ligações),
   sempre mostrando de onde veio. Mantém a ADR-027 e a ADR-111 de pé. Fecha a P-118.
3. **Tudo dentro de um paciente.** Nunca há ligação nem grafo cruzando pacientes diferentes.
4. **Não é prontuário, e o paciente não vê.** É registro pessoal de estudo de caso, nas palavras da Flávia. Não
   entra no prontuário geral, na exportação do prontuário nem em documento emitido.
5. **A nota liga a outras notas e às sessões do paciente** (decisão de 2026-12-01). A ligação para sessão mostra só a
   data e abre a sessão. O texto do prontuário **nunca é copiado** para dentro da nota. Documentos e prontuário ficam
   fora das ligações na primeira versão.
6. **Exportação e descarte seguem a conta** (decisão de 2026-12-01). As notas entram na exportação da conta num
   arquivo separado, "Estudos de caso", fora do prontuário, e seguem o ciclo de vida da ADR-038: ficam guardadas
   enquanto a conta existe e saem no descarte, depois do aviso.
7. **O estudo do Obsidian é por comportamento** (decisão de 2026-12-01): ajuda oficial, uso do app e código MIT já
   público. O app não é descompilado: os Termos do Obsidian proíbem, salvo consentimento escrito deles.
8. **A nota é do paciente, não do caso** (decisão de 2026-12-01). No casal ou família cada pessoa tem o próprio
   caderno, porque a pessoa é única (ADR-026) e a trilha precisa de um titular. **Exceção:** dentro de um caso
   compartilhado, a nota de um participante pode ligar à nota de outro participante **do mesmo caso**. Fora disso,
   nada cruza.
9. **Arquivar, nunca apagar** (decisão de 2026-12-01). A nota arquivada some da tela e as ligações para ela ficam
   apagadas, mas ela segue guardada, entra na exportação e pode ser restaurada. A guarda de 5 anos do registro
   documental só termina com o descarte da conta. "Apagar de vez" não existe na v1.
10. **Padrões por código na v1** (decisão de 2026-12-01): painel de etiquetas com contagem, linha do tempo de cada
    etiqueta ao longo das sessões e menções sem ligação.
11. **Quem alimenta o caderno é só a psicóloga** (decisão de 2026-12-01). O app não lê prontuário, contrato nem
    documento; de fora, usa só a existência e a data das sessões cadastradas. Nada do caderno aparece fora da própria
    aba: a tela da sessão não mostra "citada em notas". O contrato terapêutico não menciona o caderno.

**Consequências:**
- Pelo Manual Orientativo do CFP (2025, p. 18), hipóteses e interpretações não compartilhadas com o paciente são
  **registro documental**: sigiloso, com guarda mínima de 5 anos (Res. 001/2009, art. 4º) e acesso irrestrito ao
  Sistema Conselhos. Logo as notas herdam `Auditado` + `TenantOwnedModel` e seguem o ciclo de vida da conta (ADR-038).
- O Código de Ética (art. 14) pede que o usuário seja informado dos meios de registro. Por decisão da Flávia, o
  modelo de contrato **não** fala do caderno: informar o paciente fica a critério da psicóloga, fora do sistema.
- **Risco jurídico em aberto:** o direito de acesso da LGPD (art. 18, II) não tem exceção para anotação do
  profissional. "O paciente não vê" vale como comportamento do produto, que não tem superfície voltada ao paciente
  (ADR-039). Se um paciente pedir os seus dados com base na LGPD, a resposta é da psicóloga e de quem a orienta.
  A P-117 segue aberta só para essa validação.

## ADR-149 — Consultor (E10): acervo curado com fonte conferida por código, atualização vigiada, sem conhecimento solto do modelo

**Status:** ✅ Aceita — 2026-12-01 (E10, decisões da Flávia após a pesquisa; "faça todo o recomendado")

**Contexto:** o E10 é uma IA de consulta para a psicóloga (ética, CRP, documentos, contrato, teoria, imposto, rede
CAPS/RAPS, trabalho multiprofissional). A pesquisa (mapa de fontes em [consultor.md](consultor.md)) mostrou que:
o CFP manda não inserir prontuário, nome nem item identificável em IA (cartilha de dez/2025, P&R 9) e alerta para a
confiança excessiva em respostas com "aparente autoridade" (nota de jul/2025); ferramentas comerciais com RAG e
citação ainda erram em 1 de cada 6 a 1 de cada 3 respostas (Stanford, 2025); a Lei 9.610 não tem exceção de
mineração de texto para uso comercial, mas atos oficiais não têm proteção (art. 8º, IV).

**Decisão:**
1. **Só responde com o acervo.** Toda afirmação traz fonte numerada e o cartão com o **trecho literal**, a norma,
   o artigo e o selo vigente/revogada. Sem trecho que sustente, a resposta é **"não encontrei"** e aponta a quem
   perguntar (Orientação do CRP, contador, supervisor). O conhecimento geral do modelo **não** completa lacunas.
2. **A citação é conferida por código** depois da geração: referência inexistente ou citação literal que não está
   no trecho derruba a resposta, que vira "não encontrei".
3. **Caso concreto em termos gerais é permitido.** A tela avisa para não identificar o paciente; `anonimizar` roda
   por código sobre a pergunta com os nomes da conta antes de sair (mesma regra da ADR-111). O Consultor **nunca**
   lê prontuário, ficha, agenda nem mapa do caso.
4. **O que entra no acervo:** normas e atos oficiais; artigos com licença aberta (CC BY); material próprio do
   time; **livros só como fichas** escritas pelo time (título, autor, resumo, por que ler) — nunca o texto do livro.
5. **Imposto, rede CAPS/RAPS e trabalho multiprofissional estão na v1.** Imposto explica a regra com fonte e não
   calcula o imposto da pessoa; rede ensina o sistema e diz **só se o serviço existe** na cidade (CNES, com o mês da
   fonte), nunca endereço nem telefone — e, **quando não existe, diz o que a rede prevê no lugar** (ex.: sem CAPS i,
   o acompanhamento passa pelo CAPS I, pela UBS ou pela referência regional), mandando pesquisar o endereço atual.
6. **Atualização em três ritmos:** dado do CNES importado todo mês, sozinho; **vigia diário** do DOU (INLABS) e das
   páginas oficiais monitoradas — ao detectar mudança, os trechos afetados ganham **na hora** o selo "pode estar
   desatualizado — em revisão", e o texto novo **só entra com aprovação do curador**, num clique, vendo a diferença;
   calendário de revisão por documento ("revisar até"). Versão antiga não se apaga: ganha data de fim.
7. **Quem aprova:** ~~a Flávia aprova ética, rede e multiprofissional; um contador parceiro revisa a área de
   imposto uma vez por ano, em janeiro~~ — **revisto em 2026-12-01 (Flávia: "eu não consigo corrigir nada porque
   não tenho acesso às informações; quero que você tenha acesso a esse conhecimento e faça as correções você
   mesmo"):** o **Claude** confere cada fato em **fonte primária** (lei, resolução, IN, P&R e manuais oficiais,
   Solução de Consulta, acórdão) e revisa o texto, em todas as áreas. O que a fonte não resolve fica marcado ❓ com a
   **leitura mais segura** para ensinar, nunca como certeza. Revisão anual da área de imposto em janeiro, e quando o
   vigia alertar, pelo mesmo caminho. Ver ADR-150, item 2.
8. **Dados:** app novo `consultor`. O acervo é **global** — conteúdo do Hamilton, igual para todos —, **exceção
   consciente à regra de que todo model herda `TenantOwnedModel`** (ADR-001): não há dado de psicólogo nele.
   Perguntas, respostas e avaliações (👍/👎) são do tenant, com RLS. Teto mensal de perguntas por conta.

**Consequências:**
- Responder "não encontrei" com frequência é o preço aceito da confiabilidade; o acervo cresce pelo que as
  perguntas sem resposta mostrarem.
- O acervo global precisa de teste próprio de isolamento: nenhuma tabela do acervo pode ter coluna de psicólogo,
  e nenhuma tabela de conversa pode ficar sem RLS.
- A curadoria e o vigia são trabalho contínuo do time, não tarefa de implantação.

## ADR-150 — Consultor ensina do zero por trilhas revisadas; obrigações do mês só no painel

**Status:** ✅ Aceita — 2026-12-01 (E10, decisões da Flávia: "faça tudo o recomendado mas não precisa mandar
lembretes pelo WhatsApp")

**Contexto:** muitas psicólogas não sabem nada da parte tributária e burocrática da profissão. Quem não sabe nada
não sabe o que perguntar, então um Consultor só de perguntas e respostas não ensina do zero. Conteúdo pesquisado
em [consultor.md](consultor.md) §6 e §7.

**Decisão:**
1. **Trilhas guiadas** dentro do Consultor: lições curtas, em ordem, com **texto escrito e revisado antes** — não
   gerado na hora — e fonte em cada passo. Ao lado de cada lição, a pessoa pergunta ao Consultor o que não entendeu
   (as respostas seguem a ADR-149). Primeiras trilhas: "Começando como autônomo", "CPF ou CNPJ?" e "Abrindo meu
   CNPJ". Rascunhos em [trilhas/](trilhas/).
2. **Quem escreve:** ~~o Claude faz o rascunho a partir da pesquisa; a Flávia revisa a linguagem; o contador
   parceiro confere os fatos antes de publicar~~ — **revisto em 2026-12-01 (Flávia):** o **Claude escreve, revisa a
   linguagem e confere os fatos em fonte primária** antes de publicar; o que for interpretação sem resposta oficial
   fica marcado na própria trilha ("Pendente") com a leitura mais segura. Trilha não publicada não aparece para
   ninguém. Primeira conferência feita no mesmo dia: 4 das 5 questões de interpretação resolvidas na fonte e 5 fatos
   errados corrigidos (registro em [consultor.md](consultor.md) §7).
3. ~~**Obrigações do mês no painel**, conforme o regime da conta (CPF ou CNPJ, que o Polaris já sabe): "este mês:
   INSS até dia 15, DARF do carnê-leão até o último dia útil", com link para a lição de cada uma. **Sem lembrete
   por WhatsApp** — é só o que aparece na tela.~~ **Revogado pela Flávia em 2026-12-02:** "não vai ter nada de
   contabilidade como obrigações do mês no painel". O conhecimento tributário fica só no Consultor (perguntas e
   trilhas); o painel não mostra prazo de imposto, INSS nem obrigação contábil.
4. Trilha é acervo: tem fonte, vigência e "revisar até", e entra no vigia e no calendário de revisão da ADR-149.
   Quando uma regra muda, a lição afetada ganha o selo "em revisão" como qualquer trecho.

**Consequências:**
- Texto de trilha é trabalho editorial contínuo (revisão anual de imposto em janeiro, pelo Claude, em fonte primária).
- As obrigações do mês são **genéricas por regime**, não personalizadas pelo que a psicóloga já pagou: o Polaris não
  sabe se o DARF foi pago. O painel diz "vence até", nunca "atrasado".

## ADR-151 — Acervo do Consultor: global, lido por todos e escrito só pela curadoria; busca híbrida que degrada

**Status:** ✅ Aceita — 2026-12-01 (E10, primeira fatia de código; "faça o recomendado")

**Contexto:** a ADR-149 decidiu que o acervo é conteúdo do Polaris, igual para todas as contas, e por isso exceção
ao `TenantOwnedModel`. Faltava dizer como essa exceção é trancada e como a busca funciona onde não há tudo o que ela
pede: o PostgreSQL local dos testes (Windows) não tem a extensão `vector`; o Neon tem.

**Decisão:**
1. **`Documento` e `Trecho` sem dono, com RLS próprio:** policy de leitura para todos (`USING (true)`) e de escrita
   só com a marca da administradora (`hamilton.administradora = 'sim'`, a mesma da ADR-115). Na requisição, quem
   põe a marca é o middleware para a superusuária; num comando, `consultor.curadoria.como_curadoria()`. Sem a marca,
   `UPDATE` e `DELETE` não alcançam linha nenhuma e `INSERT` é recusado: uma injeção de SQL não reescreve uma norma
   que seria citada a todas as contas.
2. **Norma cortada por dispositivo** (`consultor/cortes.py`): artigo curto é um trecho; longo vira caput + um trecho
   por parágrafo; capítulo e seção viram o "onde fica" do trecho; numeração que recomeça (o Código de Ética abre com
   os 3 artigos da Res. 010/2005) marca os primeiros como "Resolução de aprovação". Citação sai "Res. CFP 06/2019,
   Art. 9º".
3. **Texto das normas no repositório** (`consultor/acervo/normas/*.txt`, cabeçalho + texto literal da fonte
   oficial), carregado por `python manage.py carregar_acervo --publicar`. As trilhas (`trilhas/*.md`) entram pelo
   mesmo comando como material do time. O diff mostra o que mudou entre versões de uma norma, e banco novo sobe com o
   mesmo acervo.
4. **Busca híbrida com fusão por posição (RRF)**: por palavra (`tsvector` gerado pelo banco, português sem acento,
   ignorando palavra presente em mais de 12% dos trechos, ponderado pelo tamanho) + por sentido (`pgvector`,
   `text-embedding-3-small`, 1536 dimensões). **A coluna de vetor só é criada onde a extensão existe**; sem ela, ou
   sem chave de IA, ou com a IA fora do ar, a busca segue só por palavra e diz isso (ADR-012).
5. **Avaliação versionada** (`consultor/avaliacao.json`, 60 perguntas com fonte esperada + 10 que devem dar "não
   encontrei"; `python manage.py avaliar_consultor`). Medido em 2026-12-01 sobre 9 documentos (6 normas + 3 trilhas):
   fonte certa entre as 5 primeiras em **43/60 só por palavra** e **52/60 na híbrida** (vetores calculados fora do
   banco, com os mesmos textos). A busca sozinha não recusa: o "não encontrei" é da etapa de resposta.

**Consequências:**
- Superusuária edita o acervo pela tela `/consultor/curadoria/` (404 para quem não é); não existe outra porta.
- O `build.sh` roda `carregar_acervo --publicar` a cada deploy, com o papel dono: só republica e só gera vetor do
  que mudou. Sem `OPENAI_API_KEY` no build, os vetores ficam para o próximo deploy com chave e a busca segue por
  palavra até lá.
- Os testes locais cobrem a busca por palavra, o RLS e a degradação; o caminho do vetor só roda de verdade no Neon.

## ADR-152 — Mapa do caso visual: quadro, rede e texto são três vistas do mesmo material (revisa a ADR-148, item 1)

**Status:** ✅ Aceita — 2026-12-02 (E11, decisões da Flávia: "faça o recomendado", mais a terceira vista em texto)

**Contexto:** a v1 construída no branch `mapa-do-caso` ficou um caderno de texto. A Flávia quer o contrário: algo
visual, com cartões, setas e áreas, como o Canvas do Obsidian, para o psicólogo **construir a formulação do caso**
(sínteses, hipóteses, prognósticos, interpretações, questões para a supervisão, possibilidades de intervenção,
reflexões sobre a própria atitude clínica e sobre a relação terapêutica). Deve ser fácil e intuitivo e não sujar a
tela. E quem prefere ler e escrever em texto corrido precisa de uma terceira forma, conversível nos dois sentidos.

**Decisão:**
1. **O quadro é a tela principal** da aba "Estudo de caso". A lista de notas da v1 vira uma gaveta lateral. Revisa a
   ordem do item 1 da ADR-148: quadro e rede vêm agora, à frente de qualquer refinamento do caderno de texto.
2. **Três vistas do mesmo material**, trocadas por um seletor no alto: **Quadro** (a psicóloga arruma à mão, em
   áreas), **Rede** (o sistema arruma; o que tem mais ligações vai para o centro) e **Texto** (corrido, por áreas).
   A fonte é uma só (cartões, setas e áreas); cada vista é um jeito de mostrar e editar. Por isso trocar de vista
   não converte nem perde nada, e o que muda numa aparece nas outras.
3. **Texto ↔ quadro, por código, sem IA** (mantém o item 2 da ADR-148):
   - **Do quadro para o texto:** cada área vira um título; cada cartão, um parágrafo, na ordem de leitura do quadro
     (de cima para baixo, da esquerda para a direita), com o tipo ao lado; cada seta vira uma linha de ligação no fim
     do parágrafo ("Sustenta → Medo de decepcionar quem tem autoridade"). O texto é o que a psicóloga escreveu,
     organizado: o sistema **não redige** prosa nova.
   - **Do texto para o quadro:** escrever na vista Texto cria e edita cartões. Para um texto corrido escrito ou colado
     de fora, "Transformar em quadro" divide por parágrafo: título vira área, parágrafo que começa com o nome de um
     tipo ("Hipótese: …") ganha esse tipo (os outros ficam "Livre") e `[[ligação]]` vira seta. Mostra a prévia e só
     grava quando a psicóloga confirma.
4. **Cartão com tipo, sempre com ícone e palavra:** Relato ou observação · Hipótese · Síntese · Prognóstico ·
   Interpretação · Referência ou teoria · Questão para a supervisão · Possibilidade de intervenção · Minha atitude
   clínica · Relação terapêutica · Livre. Lista fixa; criar tipos fica para depois, se o uso pedir. Cada cor é medida
   antes de entrar (ADR-140). O tipo permite filtrar ("só o que levo à supervisão").
5. **Seta com rótulo** livre, com sugestão dos rótulos já usados ("sustenta", "contradiz", "fundamenta", "sugere");
   com direção; **tracejada quando é dúvida**.
6. **Um quadro principal por paciente**, e outros quadros com nome quando a psicóloga quiser ("Formulação inicial",
   "Revisão após 6 meses"): ver a formulação mudar no tempo é parte do estudo.
7. **Quadro novo: "Em branco" ou "Formulação"**, com quatro áreas neutras de abordagem: *O que observo*, *O que
   penso*, *Comigo na sala*, *O que fazer*. Modelos por abordagem (conceituação cognitiva, 5Ps) ficam para depois.
8. **Fácil e sem sujar a tela:** clicar num cartão apaga o resto e deixa só as ligações dele; áreas recolhem; com o
   zoom afastado, só os títulos aparecem; duplo clique no vazio cria cartão; arrastar da borda de um cartão cria
   seta. Cor forte só no tipo; o resto é o branco e a lavanda do Polaris.
9. **Construção:** cartões em DOM e setas em SVG, como o próprio Obsidian; zoom e arraste com `panzoom` (MIT); vista
   Rede com `Cytoscape.js` (MIT); os dois servidos do próprio domínio, sem React. Exportação no formato aberto
   **JSON Canvas 1.0** (MIT), que abre no Obsidian. O `tldraw` fica de fora (licença não aberta para produção).
   Licenças conferidas na API do GitHub em 2026-12-02.
10. **O que a v1 já tem continua:** a nota do caderno vira o cartão do tipo "nota" (texto longo, com `[[ligações]]`,
    que aparecem como setas na Rede). Valem para os cartões as regras da ADR-148: por paciente, fora do prontuário,
    o paciente não vê, arquivar em vez de apagar, auditoria.
11. **Celular abre na vista Texto** (2026-12-02, "faça o recomendado"): é onde se lê e escreve com o dedo. No
    celular, Quadro e Rede servem para olhar, mover e dar zoom; montar um quadro grande fica para o computador.
12. **Levar à supervisão:** a vista Texto baixa em PDF e DOCX, só para a própria psicóloga (como toda saída, ADR-039),
    com o nome do paciente **trocado pelas iniciais por padrão**, porque o arquivo sai do Polaris e circula fora dele.
    O nome inteiro é escolha explícita na hora de baixar.
13. **Cartão e nota são a mesma coisa:** todo cartão pode **crescer** e ganhar texto longo (a nota da v1, com
    `[[ligações]]`, etiquetas e "o que aponta para cá"). Não se decide de antemão o que é cartão e o que é nota. A
    gaveta lateral lista só os cartões que cresceram e as notas da v1 que ainda não estão em nenhum quadro.

**Consequências:**
- Modelos novos no app `estudos`: `Quadro`, `Area`, `Cartao` (conteúdo clínico: `Auditado` + `TenantOwnedModel`) e
  `Seta`, com RLS e testes de isolamento, como a nota.
- O branch `mapa-do-caso` continua sendo a base. A revisão das telas da v1 (texto limpo em "O que aponta para cá",
  editar em painel, Desfazer) passa a valer para a gaveta de notas.
- Texto fluente, escrito pelo sistema a partir do quadro, só com IA, e a IA continua fora (ADR-148, item 2). Se um
  dia entrar, passa pelas regras da ADR-111.

**Na construção (2026-12-02, decisão técnica do Claude, revê o item 9):**
- **Zoom, arraste e a arrumação da Rede foram escritos à mão** (no `templates/estudos/_mapa.js`), sem `panzoom` nem
  `Cytoscape.js`. Para quadros do tamanho de um caso (dezenas de cartões), dá o mesmo resultado sem trazer biblioteca
  nova, sem arquivo estático a mais e sem atualização de terceiro para acompanhar. O `Cytoscape.js` (MIT) continua a
  saída se a Rede ficar lenta: a troca fica só na vista Rede.
- **Mover cartão ou área não entra na trilha de auditoria**; criar, mudar o texto ou o tipo, arquivar e ligar
  entram. A posição não é o que a psicóloga escreveu, e um arraste por linha afogaria o que a trilha existe para
  mostrar.
- **Quando uma área cresce, as de baixo descem junto**, como num documento. Sem isso, escrever muito numa área pela
  vista Texto cobria a área de baixo, e o cartão novo caía nela (achado nos testes).
- **No texto, só flecha vira seta** (`→`, `->`, `↔`): o travessão "—" é comum em prosa e viraria ligação por engano.

## ADR-153 — A IA de prontuário escreve na linguagem do CFP, separa o relato em quatro partes e mostra o que mudou; um guia ensina a escrever (constrói a ADR-111 e a ADR-137)

**Status:** ✅ Aceita — 2026-12-02 ("faça o recomendado").

**Pedido da Flávia:** (1) explicar melhor o que relatar em cada ponto, porque o psicólogo "pode nem saber como ele
deve relatar o humor do paciente"; (2) a IA deve transformar o relato no linguajar que o CFP espera — o exemplo dela:
"brigou com a namorada porque ela não queria sair no fim de semana" → algo impessoal e formal; (3) ocultar nomes e
informação específica demais; (4) entender um relato solto e separar sozinha demanda, intervenções, resposta e
encaminhamentos.

**O que as fontes dizem** (lidas em 2026-12-02; o Manual inteiro, 82 págs.):
- Manual Orientativo do CFP (2025), p. 17: a evolução é o "coração" do registro: data e síntese; qualidade, não
  tamanho; só o que **de fato** foi feito. P. 18: transcrição não é evolução; fala literal com parcimônia; hipótese,
  interpretação não compartilhada **e "análises específicas acerca de sintomas observados"** vão para o registro
  documental, não para o prontuário. P. 19: formal e técnica, mas acessível a leigo; nem acadêmica nem coloquial;
  pessoal ou impessoal, mas a mesma do começo ao fim. P. 51: nada de conclusão ou julgamento sobre terceiro não
  atendido. Págs. 39–40 (pergunta 16): a IA pode organizar, redigir, padronizar e dar clareza; interpretação,
  conclusão e hipótese são exclusivas da psicóloga.
- Res. CFP 01/2009, Art. 1º, §1º e Art. 2º, III: sucinto, e permitindo conhecer e acompanhar o trabalho. Código de
  Ética, Arts. 9º e 12. Res. CFP 06/2019, Art. 6º: terceira pessoa, objetividade "especialmente quando se referir a
  informações de natureza subjetiva", direitos humanos.
- ❓ **O Manual não traz** lista de procedimentos nem vocabulário para o estado do paciente. A lista por abordagem e o
  vocabulário descritivo do guia vêm da literatura corrente e estão marcados na tela como apoio, não norma. Não
  conferidos abordagem por abordagem em fonte primária (continuidade, item 5.5).

**Duas descobertas que mudaram o pedido:**
- **Generalizar demais vira interpretação.** "Conflitos em relações amorosas" a partir de **uma** briga transforma
  episódio em padrão — e concluir é ato da psicóloga. A regra é **generalizar sem concluir**: sai o que identifica,
  fica o tipo de vínculo e a natureza do episódio ("relata desentendimento recente com a parceira afetiva,
  relacionado a planos de lazer"). Decidido: o nível mínimo que protege o sigilo sem apagar o fato.
- **Humor se descreve, não se nomeia.** Como a análise de sintoma vai para o registro de uso exclusivo, o guia e a
  IA descrevem o observado ("mostrou-se chorosa ao falar do trabalho") e dizem de quem veio a informação ("relata" ×
  "observou-se"). Se o relato só der o nome do sintoma, a IA mantém a palavra sem ampliar e avisa.

**Decisões:**
1. **Guia na tela, com e sem IA** (`prontuarios/guia.py`, `_guia_registro.html`). Cada ponto: o que contar, exemplos
   de antes → depois (fictícios), e o cuidado que mais se erra. Procedimentos: os gerais e os da abordagem marcada na
   conta. Vocabulário para descrever o estado. Fechado por padrão; o bloco da IA tem um link que o abre.
2. **Saída estruturada.** A IA devolve JSON com as quatro partes (`tema`, `intervencoes`, `resposta`,
   `continuidade`), `alteracoes` e `atencao`, por esquema estrito da OpenAI (com recuo para o "modo JSON" e, depois,
   texto inteiro com aviso — nunca derruba a tela). **O código monta o texto corrido**, em três parágrafos, na
   ordem do modelo do Manual: a ADR-137 continua (o prontuário não tem títulos); a separação aparece na revisão.
3. **A parte não relatada volta vazia** e o código avisa "sem registro nesta sessão — acrescente se aconteceu". A
   frase fixa "Sem registro sobre este ponto nesta sessão." saiu do prompt: era a IA marcando a ausência no meio do
   documento; agora quem sabe o que faltou é o código.
4. **Conferência na tela, nunca gravada:** o que a IA mudou (sem repetir o dado retirado), o que faltou e o que
   merece um segundo olhar (risco, sintoma nomeado sem descrição, trecho ambíguo). Some ao salvar — mantém a ADR-111
   (nada de matéria-prima guardada).
5. **Regras novas no prompt:** generalizar sem concluir; terceiro só pelo papel e sem julgamento; **tirar o rótulo
   não é tirar o assunto** ("mãe tóxica" vira "relação difícil com a mãe", e não some — achado da avaliação, em que a
   mãe desaparecia do registro); sem juízo de valor; sem linguagem que patologize orientação sexual, gênero, raça,
   religião ou classe; impessoal do começo ao fim; nome técnico mais geral que descreva fielmente a ação; **cada
   informação uma vez só** (achado da avaliação: a IA repetia a mesma coisa no tema e na resposta); **risco nunca se
   amacia** e sempre gera atenção. Mantidas todas as da ADR-111 e da ADR-137. Um exemplo fictício completo no prompt.
6. **Anonimização ampliada** (`redacao.nomes_a_esconder`): entram o par do casal e os demais participantes de cada
   caso, os responsáveis e contatos de emergência deles e o pagador de fora. Ficaram de fora na ADR-111 — e são os
   nomes que mais aparecem num relato. E, **na volta**, as partes passam de novo pela troca e o que sobra com
   maiúscula no meio da frase vira aviso ("confira se não é nome de pessoa, lugar ou empresa"): aviso, e não troca,
   porque só a psicóloga sabe se "Esperança" é a cidade.
7. **Avaliação com a API de verdade** (`manage.py avaliar_redacao`, `prontuarios/avaliacao_redacao.json`): 7 relatos
   inventados — o exemplo da Flávia, terceiro e empresa, risco, hipótese, relato incompleto, juízo de valor,
   orientação sexual. Primeira rodada 6/7 (a mãe sumia); depois dos ajustes, **7/7** com `gpt-6-luna`. Rodar de novo
   quando o prompt ou o modelo mudar.

**O que não muda:** a IA nasce desligada; o áudio não é guardado; a identificação é montada por código; o rascunho
exige confirmação humana (ADR-005).

**Adendo (2026-12-02, mesmo dia) — hipótese disfarçada.** A Flávia perguntou se a IA tira hipótese clínica que
o psicólogo relata. A avaliação ganhou 6 casos: leitura de padrão não compartilhada ("ela repete com o namorado o
que fazia com a mãe"), rótulo dito como certeza ("é claramente borderline"), interpretação guardada para depois,
contratransferência, e dois controles que **devem ficar**: o que foi explicado ao paciente (psicoeducação sobre
ansiedade) e o diagnóstico dado por outro profissional e relatado pelo paciente. Os quatro primeiros saíram e os
dois controles ficaram. Três ajustes no prompt, cada um por um erro visto:
- **Plano particular do profissional não é continuidade.** "Preciso levar pra supervisão" entrou como
  "Profissional indica intenção de discutir o caso em supervisão". O Manual (p. 13) põe o planejamento do
  trabalho no registro documental; a continuidade agora só registra o combinado com o paciente.
- **Risco mantém frequência e intensidade.** "Às vezes pensa que seria melhor não acordar" virou "pensamentos
  recorrentes": invenção num registro de risco. O termo técnico entra, a frequência relatada não muda.
- **Rótulo de origem incerta:** o adjetivo sai, o assunto fica neutro, e a dúvida vai para a atenção. Numa
  rodada, a mãe chamada de "tóxica" sumiu do registro porque a IA não sabia de quem era o rótulo.
O verificador da avaliação passou a ignorar acento ("psiquiatr" não achava "psiquiátrico"). Resultado: **13/13
em duas rodadas seguidas**, com `gpt-6-luna`. Continua valendo: tirar hipótese é instrução ao modelo, não
garantia de código; a conferência na tela e a confirmação humana são a rede.

**Adendo 2 (2026-12-02) — síntese, não reconto.** A Flávia gerou um registro e achou detalhado demais: "descrições
longas e exatas do que o paciente relatou". O erro era desta ADR: ao reescrever o prompt, a instrução de tamanho da
ADR-137 ("de um a três parágrafos curtos") saiu sem nada no lugar, e a regra "mantenha o que aconteceu" puxava a
circunstância junto. A norma pede o contrário: a Res. CFP 01/2009 fala em contemplar o trabalho "de forma sucinta"
(Art. 1º, §1º), e o Manual (p. 17) define a evolução como texto-base com as informações principais. Decidido:
- **Sucinto, não telegráfico**: cada parte em poucas frases, sem limite fixo (a Flávia recusou o teto de 3 a 5 frases).
- **Sai a circunstância**: dia, horário, lugar, objeto, valor, o motivo miúdo do episódio, a sequência de
  acontecimentos e o que o paciente disse quase palavra por palavra. Fica o tema no nível geral, o que foi feito e a
  resposta. O tipo de situação pode ficar em termos gerais ("pedido de ajuda financeira"). **Risco é a exceção** e
  continua preciso.
- O guia e o exemplo do prompt foram enxugados no mesmo sentido.
A avaliação ganhou um teto de palavras (110 por padrão) e um relato longo de ~200 palavras com dia, valor, fala
literal e sequência, que precisa caber em 100: saiu com 94, sem nenhum desses detalhes. Resultado: 14/14 e 13/14
em duas rodadas. O que ainda escapa às vezes é circunstância curta ("planos para o fim de semana"), que a
conferência e a revisão humana pegam.

**Adendo 3 (2026-12-09) — áudio sem fala não vira relato.** Relato da Flávia: a IA "não gerava o registro e havia
um texto esquisito na caixa". Causa, reproduzida com áudio fictício: com o microfone mudo (ou o dispositivo errado),
o Whisper não devolve vazio, inventa uma legenda de vídeo — 5 s de silêncio voltaram como "Legendas pela comunidade
Amara.org". A frase ia para a caixa do relato, e a síntese, sem nada a registrar, recusava. Três camadas:
- **Na tela**, o volume é medido enquanto se grava (`AudioContext`); gravação muda nem é enviada, e o aviso diz para
  conferir o microfone. Medido também com som: silêncio dá pico 0, um tom dá 39; o corte é 2.
- **Na transcrição**, `ia.sem_alucinacao` tira as frases conhecidas (Amara.org, "obrigado por assistir", "inscreva-se
  no canal"); se só havia isso, volta vazio e a tela pede para conferir o microfone.
- **Na síntese**, o mesmo filtro roda antes de chamar o modelo, para a frase que já estava na caixa ou que foi somada
  ao texto digitado: ela nunca sai para a OpenAI, e a recusa explica o microfone.

## ADR-154 — Consultor, fatia 2: a página da psicóloga, a resposta conferida por código e as conversas com dono

**Status:** ✅ Aceita — 2026-12-02 (E10, decisões da Flávia na mesma data; construída e conferida na tela)

**Contexto:** a ADR-149 decidiu que o Consultor só responde com o acervo, com a citação conferida por código; a
ADR-151 montou o acervo e a busca. Faltava a tela da psicóloga e o caminho da pergunta até a resposta. Decisões da
Flávia em 2026-12-02: botão no topo que **leva a uma página própria** (não painel lateral); página **enxuta** (campo +
"Saiba o que o Consultor pode responder" + "Veja as trilhas de aprendizado"); "Suas conversas" com apagar; teto de
**100 perguntas por mês**; quando não encontra, **sempre** dizer a quem perguntar.

**Decisão:**
1. **`Conversa` e `Pergunta` têm dono** (`TenantOwnedModel` + RLS de dono, migração 0005). Não são dado clínico — a
   pergunta é guardada **já sem nomes** — e por isso não herdam `Auditado`; a psicóloga apaga a conversa quando quiser.
   As fontes ficam **copiadas** na pergunta: se a norma for corrigida ou revogada depois, a resposta antiga continua
   mostrando o trecho em que se baseou.
2. **O caminho da pergunta** (`consultor/respostas.py`): teto do mês → tirar os nomes que a conta conhece (pacientes,
   nomes sociais, responsáveis, contatos de emergência) → buscar 8 trechos → a IA redige em JSON → **conferência por
   código**: toda referência [n] precisa existir e toda citação entre aspas precisa estar, letra por letra, no trecho;
   senão a resposta é descartada e vira "não encontrei". As fontes são renumeradas na ordem em que aparecem.
3. **A quem perguntar sai do assunto que a IA identifica** (campo `tema`: ética → Orientação Técnica do CRP; imposto →
   contador; clínico → supervisão; sem pista → os três). Escolher pela área do primeiro trecho achado mandava uma
   dúvida de ética "procurar um contador" (visto na tela). Sem IA, a área do trecho mais próximo é a pista.
4. **Degradar com honestidade (ADR-012):** sem IA, a psicóloga recebe os 3 trechos mais próximos e o aviso de que a
   resposta escrita não saiu; nada derruba a tela.
5. **A busca não vê o marcador "[nome omitido]"**: a palavra "nome" puxava o artigo de "nome completo e CRP" (achado
   em teste). A IA recebe a pergunta inteira, com o marcador.
6. **`anonimizar` passa a morar em `core/anonimizacao.py`**, porque o Consultor não pode depender de `prontuarios`. Por
   ora é cópia do algoritmo do prontuário: `prontuarios/ia.py` estava sendo editado por outra conversa e não foi tocado.
7. **O Consultor lê de `pacientes` só os nomes**, para tirá-los da pergunta (ADR-149, item 3). Nada mais do paciente.
8. **Medido e descartado:** dar peso às palavras raras na busca por palavra (IDF) não melhorou o conjunto de avaliação
   (36–37/60 contra 43/60 da ordenação atual, k = 5). A busca da fatia 1 fica como está.

**Consequências:**
- Na busca só por palavra (sem a extensão de vetores, como no PostgreSQL local), perguntas escritas com palavras que
  o acervo não usa recebem "não encontrei" com mais frequência. Em produção a busca é híbrida (52/60).
- Pendência: `prontuarios/ia.anonimizar` deve passar a importar de `core.anonimizacao`.
- A curadoria ganha um sinal novo: as perguntas com 👎 e as que deram "não encontrei" mostram onde o acervo falta.

## ADR-155 — Consultor, fatia 5: rede de saúde mental, trabalho em equipe e fichas de leitura no acervo

**Status:** ✅ Aceita — 2026-12-02 (E10; "Sim, fatia 5")

**Contexto:** a pesquisa de 2026-12-01 ([consultor.md](consultor.md) §2 e §3) mapeou as fontes da rede CAPS/RAPS e do
trabalho multiprofissional. Faltava pôr o texto delas no acervo, do jeito que a ADR-149 exige: texto literal da fonte
oficial, citação por dispositivo, e obra protegida só como ficha.

**Decisão:**
1. **Normas novas, com o texto literal da fonte oficial:** Lei 10.216/2001 (reforma psiquiátrica), RAPS (Portaria de
   Consolidação nº 3/2017, Anexo V: Título I, IV, V e VIII), Lei 13.819/2019 (violência autoprovocada), Lei 10.778/2003
   (violência contra a mulher), ECA arts. 13 e 245, Lei 4.119/1962 art. 13, Lei 12.842/2013 art. 4º com a Mensagem de
   veto 287/2013, e Res. CFP 13/2022 (psicoterapia). Planalto lido pelo navegador (recusa download direto); a Res.
   13/2022 lida na reprodução do DOU (atos.cfp.org.br não respondeu), com as quebras de palavra do PDF corrigidas
   contra o vocabulário das próprias normas. Cada arquivo diz na `observacao` o que entrou, o que saiu e por quê.
2. **Da RAPS, o Título II fica de fora:** são regras de equipe e funcionamento dos CAPS da Portaria 336/2002, com
   faixas de população diferentes das do art. 7º, § 4º (Portaria 3.088/2011). Entrava ruído na busca e uma contradição
   que a IA poderia citar como regra atual. Dispositivos revogados e notas de redação também saem.
3. **Duas trilhas novas** (material do time, conferido nas normas): "A rede de saúde mental (RAPS) e o seu
   consultório" e "Trabalhar com outros profissionais". Elas explicam o sistema, para quem é cada serviço e como ele se
   liga ao consultório — sem endereço nem telefone.
4. **Fichas de leitura** (`consultor/acervo/fichas/`, tipo `FICHA`, licença "só a ficha"): Referências Técnicas do
   CFP/CREPOP (CAPS 2022, Atenção Básica 2019, Álcool e drogas 2019, CRAS/SUAS 2021) e guias do Ministério da Saúde
   (matriciamento 2011, Cadernos de Atenção Básica nº 34). A ficha diz só o que é, quem publicou, o que o sumário traz,
   para quem serve e o link; o texto da obra não entra (P-115 segue aberta).
5. **Parágrafo leva o caput junto:** quando a busca traz um "§" ou parte de um artigo, a IA recebe também o caput
   dele (`respostas.com_caput`). A busca trazia o § 1º da Lei 13.819 (o que é violência autoprovocada) sem o caput
   (quem notifica), e a IA recusava com razão.

**Consequências:**
- Acervo: 25 documentos. Avaliação com 77 perguntas (17 novas): na busca híbrida, a fonte certa aparece entre os 8
  trechos que a IA recebe em **67/77** e entre os 5 primeiros em 63/77 (vetores calculados fora do banco, como na
  ADR-151). Só por palavra (PostgreSQL local, sem vetores), 43/77 — o acervo maior diluiu a busca por palavra;
  testados outros cortes de palavra rara, nenhum recuperou o de antes, e o corte ficou como estava.
- Perguntas reais conferidas com a IA de verdade: notificação de tentativa de suicídio no consultório (Lei 13.819,
  art. 6º, com a ressalva de que a lei fala em "estabelecimento"), psicoterapeuta como assistente técnica (Res. CFP
  13/2022, art. 6º), diagnóstico (Lei 4.119, art. 13) e CAPS × UBS (RAPS, art. 7º, e a trilha).

## ADR-156 — Consultor, fatia 4: o vigia do acervo e "existe CAPS na cidade" pelo CNES

**Status:** ✅ Aceita — 2026-12-02 (E10; decisões da Flávia na mesma data: "faça o recomendado")

**Contexto:** a ADR-149 (item 6) decidiu que o acervo se mantém atualizado em três ritmos — dado do CNES mensal,
vigia das fontes, calendário de revisão — e a ADR-149 (item 5) que a rede diz **só se o serviço existe** na cidade,
nunca endereço nem telefone. Decisões de 2026-12-02: a cidade sai **do texto da pergunta**; o vigia acompanha as
**páginas oficiais** e o calendário, **sem o Diário Oficial** por enquanto (o INLABS exige conta que só a Flávia pode
criar); a curadoria fica sabendo por uma **fila "A revisar" na própria tela**, sem mensagem (não há serviço de e-mail,
e o Consultor não é lembrete).

**Decisão:**
1. **CNES pelos arquivos de habilitação** (`HB<UF><AAMM>.dbc`, FTP do DATASUS), lidos com `pyreaddbc`. São eles que
   dizem a modalidade (CAPS I, II, III, AD, AD III, AD IV, i): pelo nome não dá — em Belo Horizonte os CAPS se chamam
   "CERSAM" — e a API de dados abertos não traz a habilitação. Guarda-se só município, código CNES e tipo
   (`ServicoDaRede`); a lista de municípios vem do IBGE (`Municipio`, 5.571). Tudo global, com o RLS do acervo (todos
   leem, só a curadoria escreve).
2. **Importação aos poucos:** 4 estados por chamada; a competência nova só passa a valer com os 27 estados dentro, e só
   então a anterior sai. Estado que falha é tentado de novo na próxima chamada.
3. **"Existe CAPS na cidade?" é montado por código** (`rede_local.py`), nunca pela IA: o código acha a cidade no texto
   (o nome mais longo vence; nome repetido em estados diferentes pede o estado; "CAPS I" e "CAPS i" se distinguem pela
   caixa da letra; quem pede CAPS AD aceita AD III e AD IV) e conta os CAPS habilitados na competência vigente. O
   quadro diz o mês do dado, o que não aparece, o que a rede costuma oferecer no lugar e manda procurar o endereço
   atual na Secretaria de Saúde. A IA não vê nem escreve esse quadro.
4. **O vigia das fontes** baixa a página de cada documento (5 por chamada, a cada ~20 h), tira tags e scripts e
   compara a impressão digital do texto. Mudou → selo "em revisão" na hora e fila "A revisar"; o texto novo só entra
   quando a curadoria aprova. Página que recusa robô fica com o erro registrado, não vira mudança. Documento com
   "revisar até" vencido também ganha o selo.
5. **Uma rota só para o agendador** (`/consultor/vigiar/`, segredo `CONSULTOR_CRON_SEGREDO` ou, na falta dele, o dos
   lembretes): anônima, assume o papel da aplicação na transação (como os lembretes), roda cada ronda no seu próprio
   ponto de salvamento e pode ser chamada a cada 15 minutos — o que está em dia não é refeito.

**Consequências:**
- Medido em 2026-12-02, no banco local, com as fontes de verdade: 7 chamadas importaram o CNES de 10/2026 — **3.147
  CAPS habilitados** no país (1.592 CAPS I, 522 II, 160 III, 337 AD, 176 AD III, 3 AD IV, 357 i); 20 das 21 páginas
  oficiais conferidas; a do DOU (Res. CFP 09/2024) responde 403 a robô e fica registrada.
- "Habilitado" é o que o CNES mostra; um serviço pode funcionar habilitado com outro código (em BH não aparece CAPS i
  habilitado). O quadro diz isso com honestidade e manda confirmar na Secretaria.
- **Para ligar em produção, falta a Flávia** pôr a rota `/consultor/vigiar/` no agendador externo, com o mesmo
  cabeçalho `X-Cron-Segredo` dos lembretes. Sem isso, nada quebra: o quadro da cidade diz que os dados ainda estão
  sendo carregados.
- O Diário Oficial (INLABS) entra quando houver a conta.

## ADR-157 — Férias e folgas: a agenda em pausa, sem apagar nada; a mensalidade ajusta-se à mão, por período (resolve a P-47)

**Status:** ✅ Aceita — 2026-12-02 (grill-me de 3 rodadas). **Acrescida pela ADR-170** (2026-12-18): "sem ajuste para
todos", nas férias ou de uma vez na conta. Ideia da Alice, psicóloga: *"colocar o sistema em pausa
durante as férias, porque senão vai ficar apitando confirmação para os meus pacientes"*.

**Decisões da Flávia:**
1. **Pausa da conta inteira**, cadastrada à mão (nome, primeiro e último dia). Feriado não entra sozinho — muita gente
   atende em feriado; quem folga cadastra uma pausa de um dia. Pausa por paciente fica para depois.
2. **Nos dias da pausa nada é previsto:** a agenda fica limpa, nenhuma confirmação sai ao paciente, nada fica "a
   cadastrar", e param também a agenda da manhã e as pendências da semana da psicóloga e os compromissos fora da
   clínica. No dia seguinte ao último, tudo volta sozinho — nunca houve nada apagado (a prevista é cálculo, ADR-060).
3. **Nada vira "cancelada"** (Flávia: *"isso estraga a estatística do psicólogo"*). A prevista some do cálculo; a avulsa
   marcada com antecedência (`AGENDADA`) aparece numa lista ao salvar a pausa, com "tirar da agenda" já marcado, e sai
   **excluída como plano**, não cancelada. Desmarcada, ela fica, com lembrete. Com prontuário ou pagamento, não sai.
4. **O Polaris não mexe na cobrança sozinho** (*"tem psicólogo que recebe nas férias, tem psicólogo que não"*). Ganha a
   **alteração temporária**: a psicóloga escolhe o período e diz se **recebe ou não**. Não recebendo, a tela sugere o
   valor de cada mês atingido **pela proporção das sessões que caem no período** (férias de 20/12 a 10/01, terça,
   R$ 800: dezembro 3 de 5 → R$ 480) e ela confirma ou troca. Mês inteiro no período sugere zero; zero nasce quitado
   e não gera aviso de pagamento. Depois do período, volta sozinho ao combinado.
5. **Quem paga por sessão:** nas férias não há sessão, então nada a cobrar; a sessão atendida nas férias é cobrada
   normalmente.
6. **Pausa que já terminou não muda nem se apaga** — os dias dela voltariam como pendências de sessões que nunca
   existiram. Futura se edita e apaga à vontade; em andamento, só o último dia muda ("Voltei hoje" encerra ontem).
   A pausa não bloqueia nada: atender alguém nas férias é cadastrar a sessão normalmente.

**Modelagem:**
- `agenda.Pausa` (descrição, início, fim, inclusivos; sem sobreposição; RLS na `0012`). `agenda.pausas.dias_em_pausa`
  devolve o conjunto de dias; `sessoes_previstas`, `sessoes_remarcadas` e `compromissos.do_periodo` filtram por ele,
  e o `calendario` marca o dia (`DiaDoCalendario.pausa`) e não oferece horário livre. Como painel, lembretes e
  previsão financeira já liam `sessoes_previstas`, todos herdaram a pausa sem mudança.
- A tela mora em `atendimentos` (`/agenda/ferias/`, aba "Férias"), porque mostra consulta e paciente — `agenda` não
  os conhece (regra 5). A criação no passado é permitida: quem esqueceu de cadastrar as férias limpa assim as
  pendências que elas deixaram.
- `financeiro.AjusteDeMensalidade` (caso, mês, valor, e o período que o motivou; um por caso e mês; RLS na `0012`).
  Não mexe na `CondicaoCobranca` (ADR-002): `mensalidade()` usa o valor do mês ajustado, e a `Carga` o lê junto das
  quitações. Tela em `/financeiro/ajuste/<caso>/`, com atalho na ficha (só para quem paga por mês) e na tela de
  férias, que lista quem paga por mês nas datas com o link já preenchido.

**Fora desta ADR:** avisar os pacientes das férias pelo WhatsApp (exigiria modelo novo na Meta e reabre a ADR-039);
pausa por paciente; feriados automáticos.

**Testes:** `atendimentos/tests/test_pausa.py` (previsão, pendência, remarcada, compromisso, calendário, marcadas
tiradas sem cancelamento, trava, telas com isolamento, lembretes ao paciente e à psicóloga) e
`financeiro/tests/test_ajuste.py` (proporção 3/5 e 3/4, mês inteiro, sem horário fixo, por sessão, volta sozinho,
zero quitado, tela e isolamento).

## ADR-158 — A sessão remarcada aparece só no horário novo (revisa a ADR-068 na agenda)

**Status:** ✅ Aceita — 2026-12-04.

**Decisão da Flávia:** "quando eu remarco uma sessão, fica aparecendo na agenda tanto a sessão original quanto a sessão
com o novo horário [...] o ideal é que quando a remarcação acontecer, o horário original suma da agenda daquela semana
[...] e apareça só o novo horário remarcado". Dois cartões da mesma sessão faziam a psicóloga ver duas sessões.

**Decisões de arquitetura:**
- Nada muda no banco: a consulta remarcada continua gravada no horário original (ADR-068), porque é ela que guarda a
  data nova, a cobrança (não cobra) e a trilha. Muda só o que o `calendario` desenha: a consulta `REMARCADA` **com
  data nova** sai da agenda, e fica o cartão do destino ("remarcada de dd/mm").
- **Sem data nova combinada**, o horário original é o único rastro da remarcação e continua na agenda.
- O filtro de situação **"Remarcada"** pergunta justamente pelas originais e continua mostrando-as.
- Como o cartão velho saiu, a tela da sessão nova (`cadastrar_remarcada`) ganha o link **"Mudar a data ou desfazer a
  remarcação"**, que abre a original no painel.
- O horário original fica livre na grade, como já ficava: remarcada não ocupa horário (ADR-024).
- **Adendo (2026-12-08):** a regra valia só na aba Agenda, e a Flávia viu a sessão duplicada na agenda de hoje do
  **painel**. A regra mora agora numa função só, `atendimentos.servicos.so_no_destino`, usada pelo `calendario` e por
  `indicadores.servicos._itens_de_hoje`. Isso vale também para o **resumo da agenda do dia por WhatsApp**, que conta os
  horários do painel e contava a mesma sessão duas vezes. Agenda nova que listar consultas usa a mesma função.

**Testes:** `atendimentos/tests/test_remarcar_antes.py::AgendaMostraSoODestino` e
`indicadores/tests/test_painel.py::AgendaDeHoje` (os três casos de remarcada).

## ADR-159 — Google Agenda no ar: só o calendário do Polaris, app publicado sem verificação, conta própria do Polaris e política de privacidade pública (resolve a P-72)

**Status:** ✅ Aceita — 2026-12-08.

**Decisões da Flávia:** "queria que voce fizesse tudo por mim"; criar uma conta Google **do Polaris** para ser a dona
do projeto (e, depois, de todos os serviços); aceitar os Termos do Google Cloud e a Política de Dados do Usuário das
APIs do Google; escrever e publicar a política de privacidade e liberar o app.

**Decisões de arquitetura:**
- **Escopo `calendar.app.created`, não `calendar`.** O Polaris só cria o próprio calendário ("Polaris — Atendimentos")
  e mexe nos eventos dele (ADR-020), e esse escopo cobre exatamente isso. O Google Cloud o classifica como **não
  sensível** (conferido na tela Data Access do projeto). Com isso a verificação de 4 a 6 semanas (P-72, ADR-051)
  **deixa de existir**, e a psicóloga dá uma permissão que não alcança a agenda pessoal dela. Quem um dia quiser ler a
  agenda pessoal (v2) pede outro escopo, sob demanda, e aí sim passa pela verificação.
- **Projeto `polaris-517117`** na conta `polaris.allos@gmail.com`: API do Google Calendar ligada, tela de permissão
  "Polaris" (externa), cliente OAuth "Polaris - producao" (aplicativo da Web) com retorno em
  `https://hamilton-zdsf.onrender.com/agenda/google/callback/` e `http://localhost:8000/agenda/google/callback/`.
  O app está **em produção** no Google (sem logo, um domínio, só escopo não sensível: não exige verificação).
  `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` e `GOOGLE_AGENDA_ATIVO=True` estão no Environment do Render, colocados
  pela Flávia (o segredo nunca passou pelo Claude).
- **Política de privacidade pública em `/privacidade/`**, sem login, com link na entrada. O Google exige o link para
  publicar; a LGPD pede que a pessoa saiba antes. Ela descreve o que o código faz **hoje**: dados nos EUA (Neon na
  Virgínia, Render em Ohio), o áudio inteiro indo à OpenAI para transcrição (o aviso que `prontuarios/ia.py` pedia),
  WhatsApp, Google Agenda com a declaração de **Uso Limitado** e a guarda da ADR-038. **Regra:** quem mudar um
  caminho de dado (fornecedor novo, o que vai para a IA, prazo de guarda) muda a política na mesma entrega.

**Compromissos assumidos ao aceitar a Política de Dados do Google, e o que ainda falta para cumpri-los:**
- ✅ ~~A chave de cada psicóloga fica sem criptografia~~ — **cifrada em repouso desde 2026-12-08**:
  `IntegracaoGoogle.refresh_token` é um `core.cifra.TextoCifrado` (Fernet, chave derivada do `SECRET_KEY` com rótulo
  próprio), e a migração `agenda/0013` cifrou as linhas que já existiam, declarando-se administradora (ADR-115) para
  atravessar o `FORCE ROW LEVEL SECURITY`. Trocar o `SECRET_KEY` torna as chaves ilegíveis: o campo devolve vazio, a
  sincronia falha com aviso e a psicóloga conecta de novo. Credencial de terceiro nova usa o mesmo campo.
- 🟡 A política não nomeia o responsável (razão social e CNPJ): depende do modelo de negócio (E7).
- 🟡 O descarte em 90 dias e os avisos que a política descreve (ADR-038) ainda não estão construídos; precisam estar
  antes da primeira cobrança de verdade.
- 🟡 Revisão da política por advogado antes de abrir para clientes.

**Testes:** `core/tests/test_privacidade.py` (abre sem login, declara o Uso Limitado, a entrada leva a ela),
`core/tests/test_cifra.py` (o banco guarda ilegível, o model entrega legível, `SECRET_KEY` trocado vira vazio) e
`atendimentos/tests/test_google_sync.py`.

---

## ADR-160 — Google Agenda nos dois sentidos: o Polaris manda a agenda inteira e, se a psicóloga quiser, traz a dela (revisa a ADR-020 e a ADR-159)

**Status:** ✅ Aceita — 2026-12-12 (grill de três rodadas; "faça todo o recomendado"). **Fatias 1 e 2 construídas em
2026-12-13** (adendos no fim); a 3 (verificação do Google) não. **Revista em parte pela ADR-169** (2026-12-18): o
compromisso do Google pode ser marcado como trabalho e contar nas horas, guardando só o código do evento.

**Contexto:** a Flávia quer que a agenda do Polaris seja "o mais real possível, não apenas a agenda da clínica": a
consulta médica ou a reunião que a psicóloga põe no Google aparece no Polaris, e as sessões e compromissos fora da
clínica aparecem no Google. Se ela marcar uma sessão às 15h em cima do médico de que não se lembrava, o Polaris
avisa. Ela liga e desliga isso quando quiser, numa chave na aba Agenda, e a tela explica a permissão do Google.

**Fato encontrado no código (lacuna do que está no ar):** `atendimentos/google_sync.py` só projeta `Consulta` com
estado `AGENDADA`, que é a **avulsa marcada antes** (ADR-139). As sessões da frequência são cálculo (ADR-060) e
**não vão** ao Google, nem os compromissos fora da clínica (`agenda.Compromisso`, ADR-122). Na prática a maior parte
da agenda não chega ao celular. O teste da seção 5.7 da continuidade não pegaria isso.

**Fatos do Google (conferidos em 2026-12-12):**
- Ler o **título** de um evento exige `calendar.events.readonly` (ou uma das irmãs), classificado como **sensível**:
  o Google analisa antes de liberar (estimativa dele: até 10 dias úteis, com vídeo de demonstração, justificativa de
  cada escopo e política de privacidade). Nenhum escopo de Calendar é "restrito", então **não** há auditoria de
  segurança anual.
- Até a verificação sair, quem pede o escopo vê a tela **"O Google não verificou este app"** antes da permissão, e o
  app fica limitado a **100 pessoas novas no total, sem reposição**.
- A verificação exige **domínio próprio** confirmado no Search Console por registro de DNS. `onrender.com` está na
  Public Suffix List, e o Search Console não aceita propriedade de domínio sobre sufixo público:
  `hamilton-zdsf.onrender.com` não serve. Ver P-121.
- Ler os eventos do **próprio** calendário do Polaris cabe no escopo que já temos (`calendar.app.created`, não
  sensível). Apagar ou mudar evento da agenda pessoal exigiria escopo de escrita, também sensível.

**Decisões da Flávia:**
1. **O Polaris mostra o título** do compromisso do Google ("Médico", "Reunião"), não só "Ocupado".
2. **No conflito, o Polaris avisa e não apaga nada do Google.** O aviso mostra o compromisso e oferece "mudar a
   sessão", "abrir o Google Agenda nesse dia" (para ela tirar o outro lá) e **"salvar mesmo assim"**. Os dois ficam
   marcados como em conflito na agenda até um deles sair. Não bloqueia, porque o Polaris não sabe se o médico foi
   desmarcado por telefone (mesma lógica da ADR-056; a colisão entre dois itens do próprio Polaris continua
   bloqueando, ADR-024).
3. **Duas chaves na aba Agenda, independentes:** "Mandar minha agenda do Polaris para o Google" e "Trazer meus
   compromissos do Google para o Polaris". Cada uma pede a **própria** permissão ao Google, na hora de ligar, com a
   explicação antes.
4. **Ela escolhe quais agendas do Google entram**, com a principal já marcada. Evento de **dia inteiro** (feriado,
   viagem, aniversário) aparece no alto do dia e **não conta como conflito**.
5. **Sessão arrastada no Google:** o Polaris percebe e pergunta "Você mudou a sessão da Marina para 16h no Google.
   Trazer para o Polaris?". Em sessão da frequência, pergunta também se é **só essa semana** (vira remarcação, ADR-158)
   ou **daqui em diante** (muda a frequência, ADR-053). Nunca aceita sozinho; o Polaris segue fonte da verdade da
   sessão (ADR-020). Resolve a P-42 no lado que faltava.
6. **Compromisso do Google ocupa tempo:** sai das **vagas livres** oferecidas no cadastro de paciente novo e aparece
   no mapa da semana, mas **não entra nas horas trabalhadas**.
7. **Desligar "Mandar" apaga o calendário "Polaris — Atendimentos"** da conta Google dela, com aviso na tela antes.
   Hoje ele fica lá parado, tocando alarme de sessão cancelada e guardando nome de paciente sem motivo.
8. **O domínio próprio** fica com a Flávia (P-121). Não trava a construção: até lá a leitura funciona com a tela de
   aviso do Google, dentro do limite de 100 pessoas.

**Decisões de arquitetura (do Claude):**
- **Mandar a agenda inteira:** cada `Recorrencia` vira **um evento recorrente** no Google (RRULE semanal, quinzenal
  com âncora, ou mensal por ordinal para a quinzenal por semanas do mês da ADR-146); `Pausa` e sessão remarcada viram
  **exceções** do evento (EXDATE / instância alterada); `Compromisso` vai do mesmo jeito; a avulsa prevista segue como
  hoje. Nada disso materializa sessão no banco (ADR-060 continua). Mapa novo regra→evento em `atendimentos`
  (a `Recorrencia` mora em `agenda`, mas quem projeta é `atendimentos.google_sync`, regra 5).
- **O título do Google nunca é gravado.** É lido do Google quando a agenda abre (ou quando se salva uma sessão) e vive
  só na resposta: nenhuma tabela, nenhum log, nenhuma trilha. "Consulta médica" é dado de saúde da própria psicóloga, e
  título de reunião costuma ter nome de terceiro. O banco guarda só a configuração: quais agendas ela escolheu (ids) e
  a chave, cifrada (ADR-159). Desligar "Trazer" apaga a chave e a lista; não há mais nada a limpar.
- **Escopos, pedidos só ao ligar "Trazer"** (autorização incremental, `include_granted_scopes`):
  `calendar.events.readonly` (eventos das agendas que ela vê, inclusive as compartilhadas com ela) e
  `calendar.calendarlist.readonly` (a lista para ela escolher). Conferir a classificação na tela Data Access do projeto
  antes de construir. "Mandar" continua só com `calendar.app.created`.
- **Sem eco:** o calendário "Polaris — Atendimentos" nunca entra na leitura do "Trazer", nem se ela o marcar; senão cada sessão
  apareceria duas vezes.
- **Conflito checado ao salvar:** na avulsa, o horário dela; na frequência nova ou alterada, as **próximas 8 semanas**
  (o aviso lista as datas que batem).
- **Sessão arrastada no Google:** detectada pela leitura do próprio calendário do Polaris (`updatedMin`/`syncToken`)
  quando a agenda abre; sem worker (ADR-018).
- **Falha do Google nunca derruba a agenda** (ADR-012): sem leitura, a agenda mostra só o Polaris, com o recado
  "Não consegui ler seu Google agora" e o motivo.
- **Política de privacidade** (ADR-159, regra 3.3b): a entrega que ligar "Trazer" muda `templates/privacidade.html` no
  mesmo commit — o que é lido, que nada é guardado, como desligar — e o Uso Limitado continua declarado.

**Fatias:**
1. **Mandar tudo** (sem permissão nova, sem verificação): frequências, compromissos e exceções no Google; chave
   "Mandar" que apaga o calendário ao desligar; pergunta da sessão arrastada.
2. **Trazer** (escopo sensível): chave "Trazer" com a explicação da permissão e da tela de aviso do Google, escolha das
   agendas, compromissos do Google na agenda e no mapa, vagas, aviso de conflito, política de privacidade.
3. **Verificação do Google:** domínio (P-121), Search Console, vídeo, justificativa. Trabalho da Flávia com o passo a
   passo do Claude.

**Testes:** RRULE de cada frequência (incluindo a da ADR-146) e as exceções de pausa e remarcada; desligar "Mandar"
apaga o calendário; o calendário do Polaris nunca entra no "Trazer" (só é lido para achar a sessão arrastada); nenhuma tabela recebe título do Google; conflito
avisa e deixa salvar; dia inteiro não conta; Google fora do ar não derruba a agenda.

**Adendo — fatia 1 construída (2026-12-13).** Como ficou, e onde o código se afastou do texto acima:
- **Uma série por frequência, não uma linha por semana.** `atendimentos/google_series.py` monta o evento: semanal é
  `RRULE:FREQ=WEEKLY;BYDAY=TU`; quinzenal é o par de semanas do mês (`FREQ=MONTHLY;BYDAY=1TU,3TU`, ADR-146); a regra
  encerrada ganha `UNTIL` (o `fim` do Polaris é exclusivo, o `UNTIL` é inclusivo e em UTC). A primeira sessão fora do
  dia (ADR-120) vai como evento à parte. **Saem da série** (`EXDATE`): os dias de férias e as sessões canceladas ou
  remarcadas; a remarcada aparece como evento próprio no horário novo. Presença e falta ficam na série (já passaram).
  O compromisso único é evento único; o semanal e o quinzenal, `WEEKLY` com `INTERVAL` 1 ou 2.
- **O mapa** é `atendimentos.SerieGoogle` (com RLS), chaveado por texto (`regra:<id>`, `regra:<id>:primeira`,
  `compromisso:<id>`) e não por chave estrangeira: quando a regra some, a linha fica e diz qual evento apagar lá.
  Cada mapa guarda a **assinatura** do que foi mandado; salvar de novo sem mudança não chama o Google.
- **A regra de dependência ficou de pé:** `agenda` não conhece o Google; `atendimentos/google_sinais.py` escuta o
  salvar e o apagar de `Recorrencia`, `Compromisso` e `Pausa` e projeta depois do commit. Férias reprojetam tudo.
- **Desligar** apaga o calendário da conta Google, devolve a chave ao Google (revoke) e limpa o banco. Google fora do
  ar: desliga do lado do Polaris mesmo assim e diz que o calendário ficou lá, com como tirá-lo à mão.
- **A sessão arrastada no Google** (`atendimentos/google_mudancas.py`): **sem `syncToken` e sem tabela.** A agenda,
  depois de abrir, pede um pedaço de tela que lê o calendário do Polaris inteiro e compara com o que o Polaris
  mandaria. A diferença é o próprio estado: "trazer" muda o Polaris, "manter" devolve o Google, e nos dois casos ela
  some. Guardar pendência seria guardar uma cópia do Google sem motivo. Os casos: a ocorrência arrastada (exceção do
  Google com `originalStartTime`) pergunta **só essa semana** (vira remarcação, ADR-158) ou **daqui em diante** (vira
  frequência nova a partir daquela data, ADR-053); a série inteira e o "este e os seguintes" (o Google parte a série
  num evento `<id>_R<data>`) perguntam se traz como frequência nova; a avulsa e o horário novo da remarcada, se traz o
  horário. O resolver relê o Google antes de agir: o pedido do navegador não é confiado.
- **Não conferido contra o Google de verdade:** o formato `<id>_R<data>` do "este e os seguintes" é o que a
  documentação e os relatos descrevem, não algo visto numa conta. O primeiro teste real (continuidade 5.7) confere.

**Adendo — fatia 2 construída (2026-12-13).** Como ficou, e onde o código se afastou do texto acima:
- **Duas chaves, uma credencial.** `IntegracaoGoogle` ganhou `trazer`, `agendas_trazidas` (só ids) e `escopos` (o que
  o Google concedeu). O Google junta as permissões das duas chaves numa credencial só (autorização incremental,
  `include_granted_scopes`) e **só a devolve inteira** — não há como tirar um escopo e ficar com o outro. Por isso:
  desligar uma chave com a outra ligada para de **usar** a permissão dela e apaga o que é dela (o calendário do
  Polaris; a lista de agendas), mas a credencial fica; ela sai do banco e é revogada quando as duas estão desligadas.
  A política de privacidade diz isso.
- **A tela do Google deixa desmarcar cada caixa.** O retorno confere os escopos concedidos: sem a leitura, "Trazer" não
  liga e a tela diz que as duas caixas precisam ficar marcadas. Um retorno só para as duas chaves, com o pedido
  ("mandar" ou "trazer") guardado na sessão junto do `state`.
- **A leitura** mora em `agenda/google_leitura.py` (a `agenda` lê o Google pelo adaptador; não conhece consulta). Lê
  só título, início, fim, transparência e tipo (`fields` da API), pula o cancelado, o "local de trabalho" e o convite
  recusado; o evento marcado "disponível" no Google aparece mas não ocupa; o de dia inteiro vai no alto do dia e nunca
  é conflito. O mesmo convite em duas agendas aparece uma vez. Espera de 8 segundos: Google lento vira recado, não
  tela travada. O erro vai ao registro só pelo tipo, nunca com título.
- **Conflito ao salvar** (avulsa, prevista, remarcada, correção da situação e frequência): a view confere antes de
  gravar e, havendo conflito, volta o formulário com o aviso e o botão "Salvar mesmo assim" (botão com nome; o envio
  por JavaScript do painel passou a levar o botão clicado). A frequência confere as próximas 8 semanas, calculadas
  numa `Recorrencia` não gravada. **No "Novo paciente" o horário é gravado junto do cadastro**, então ali o conflito
  vira recado depois de salvar, **sem o título** — o recado passa pela sessão do Django, que mora no banco.
- **Na agenda**, o item do Google é `.cartao.do-google` (branco, ícone do Google, a palavra "Google"); o conflito
  marca os dois lados (`.em-conflito`: borda na cor de falta + "conflito com o Google"). Os livres somem onde o Google
  ocupa. Filtro por situação esconde o Google (situação é de sessão).
- **Vagas e mapa da semana:** entra só o que **se repete** no Google — visto em 3 das próximas 4 semanas é semanal, em
  2 é quinzenal. A consulta de uma vez só não é "semana típica" e não tira vaga para sempre; ela aparece na agenda
  daquele dia. Não entra nas horas de trabalho (ADR-161 só soma sessão e compromisso do Polaris).
- **Modo simulado** com compromissos de exemplo (consulta médica, aniversário de dia inteiro numa agenda "Família",
  pilates toda terça), para a tela ser conferida sem conta Google.
- **Testes** (`atendimentos/tests/test_google_trazer.py`, 30): agendas escolhidas e a do Polaris fora (na leitura e na
  lista); dia inteiro e "disponível" sem conflito; conflito dos dois lados; parar e "salvar mesmo assim"; frequência
  nas próximas semanas; vagas e mapa; ligar, escolher, desligar em cada combinação das chaves; permissão negada; e uma
  varredura de **todas as colunas de texto do banco** atrás do título lido depois de abrir a agenda e salvar por cima.
- **Não conferido contra o Google de verdade:** o nome dos escopos devolvidos no `token["scope"]` e a tela de aviso.
  O primeiro teste real (continuidade 5.7) confere.

## ADR-161 — Horas de trabalho de verdade, semana a semana e mês a mês; o compromisso diz se é trabalho (revisa a ADR-122 e a ADR-128)

**Status:** ✅ Aceita e construída — 2026-12-13 (grill de duas rodadas; "faça todo o recomendado"). **Revista em parte
pela ADR-169** (2026-12-18): a categoria vem marcada quando ela a escolhe no "+ Adicionar", e na tela se chama
"Trabalho fora · Pessoal".

**Pedido da Flávia:** ver quantas horas foram trabalhadas na semana e no mês, nas estatísticas da agenda e em Meus
horários, e no relatório: no mensal, o mês e **semana a semana**; no anual, **mês a mês** e o total do ano. O motivo:
quem tem paciente quinzenal, ou uma reunião e uma supervisão que aparecem numa semana e não na outra, trabalha uma
quantidade de horas diferente a cada semana. Depois, na segunda rodada: *"sempre que o psicólogo abra essas abas ele
possa ter uma visão real de quantas horas ele tem de trabalho naquela semana e naquele mês. Essa estatística tem que
ser capaz de se alterar conforme ele coloca ou tira algum compromisso."*

**O que estava errado.** Três lugares mostravam horas, cada um de um jeito: a Agenda somava sessão realizada e
compromisso até hoje (ADR-122, ADR-128), sem semana; Meus horários mostrava a **semana-tipo**, em que a quinzenal pesa
meia sessão em toda semana — uma média que esconde justamente a variação de que ela fala; e o relatório tinha uma
linha só. Os três ainda contavam todo compromisso como trabalho.

**Decisões da Flávia:**
- **(1) O compromisso diz se é trabalho.** Ao criar um compromisso, a pergunta "É trabalho?" é **obrigatória e vem sem
  nada marcado** (como o "Como foi a sessão?", ADR-142). **Sessão sempre conta.** O que não é trabalho (médico,
  academia, buscar o filho) **ocupa a agenda igual** — some das vagas oferecidas a paciente novo, entra na ocupação
  da grade — e **não entra em conta de horas nenhuma**. Os compromissos que já existiam viraram trabalho, porque
  nasceram como "trabalho fora da clínica" (ADR-122). Isso resolve a dúvida dela, "o que é trabalho fora da clínica
  para cada pessoa": quem decide é cada psicóloga, compromisso por compromisso.
- **(2) Semana no relatório mensal = segunda a domingo, cortada na virada do mês**, com o nome pelas datas ("1 a 6 de
  dez"). Cortada para que as semanas somem exatamente o mês. Na Agenda e em Meus horários a semana é **inteira**,
  mesmo atravessando o mês: ali a pergunta é "quanto trabalho nesta semana".
- **(3) O relatório atesta o feito; a tela mostra o que se tem de trabalho.** Revisa a ADR-128 ("até hoje, nunca
  além") nas telas: a hora futura entra, mas **sempre separada** da que passou. Cada hora cai numa de três partes:
  **feita** (sessão registrada como realizada; compromisso de trabalho cujo horário chegou), **por registrar**
  (sessão cujo horário passou e ninguém registrou — a prevista, a remarcada para ali, a avulsa marcada) e **pela
  frente**. O problema que a ADR-128 resolveu (um número só misturando futuro e passado) não volta, porque as partes
  ficam à vista. O relatório conta só a feita e avisa, em uma linha, quanto há por registrar.
- **(4) Supervisão desmarcada numa semana conta mesmo assim**, por agora: o compromisso não tem "aconteceu ou não",
  e as férias (ADR-157) já o descontam. O "não aconteceu nesta data" por ocorrência ficou na P-122.

**Decisões de arquitetura:**
- **`indicadores/horas.py`**, só leitura, conta **dia a dia** com as mesmas fontes do calendário: consulta realizada
  e agendada, sessão prevista pela frequência, remarcada esperada no horário novo e compromisso de trabalho. Por isso
  o número bate com o que se vê na agenda e muda a cada cadastro. Nada é gravado (ADR-060). Falta e cancelamento
  saem da conta quando registrados.
- **Meus horários fala com `indicadores` por encaixe** (`agenda.views.registrar_nos_horarios`, o mesmo padrão da
  ADR-095): `agenda` não conhece consulta, e ninguém depende de `indicadores`.
- **A semana-tipo perdeu as horas** (o `Mapa` não tem mais "horas trabalhadas", "na clínica" nem "fora"). Ficou com
  livres e ocupação, que respondem outra pergunta — "quanto da grade ainda cabe paciente" —, para a qual a média é a
  resposta certa.
- **Em Meus horários, as próximas semanas aparecem pelo calendário real** (esta e as quatro seguintes, o ciclo da
  quinzenal), e não como "semanas 1 e 3 / 2 e 4": o compromisso quinzenal ainda é de 14 em 14 dias (a ADR-146 não o
  alcançou), e só a conta por data acerta os dois.

**Onde aparece:** no alto da Agenda e de Meus horários, a semana e o mês em foco (total, feitas, por registrar, pela
frente e, no computador, sessão × outros trabalhos); em Meus horários, esta semana e as quatro seguintes; no cartão
"Sua agenda em…" da Agenda, o período escolhido com as semanas do mês ou os meses do ano; no relatório (tela, PDF e
Word), as horas feitas semana a semana ou mês a mês. Componente novo `.lista-horas` + `.barrinha.empilhada` no tema
e na vitrine: feito cheio, por registrar laranja, pela frente listrado — nunca só cor, e sempre com o número e a
legenda por extenso.

**Testes:** `indicadores/tests/test_horas.py` monta um dezembro inteiro com semanal, quinzenal 1ª/3ª, supervisão
(trabalho), médico (não trabalho) e avulsa marcada, e prova a variação semana a semana, a soma das semanas igual ao
mês, a mudança ao cadastrar e tirar, o relatório só com o feito e o isolamento entre psicólogas.

## ADR-162 — A Flávia alimenta o Consultor: PDF na curadoria, regra ditada no chat vira documento, roteamento por área (revisa a ADR-149, item 7)

**Status:** ✅ Aceita e construída — 2026-12-14 (quatro rodadas de grill, todas no recomendado; branch
`d001-consultor-curadora`, ainda não publicado).

**Pedido da Flávia:** subir PDFs grandes com regras de tributação, regras do CRP e regras de indicação de livros, e
conversar com a IA como administradora para ensinar a forma como ela trabalha ("regra nova é essa"). Ela também quer
editar o prompt inicial da IA pelo admin. A IA tem de saber de qual dos três assuntos a pergunta trata e em quais
documentos buscar.

**Decidido até aqui:**
1. **É o Consultor (E10) que evolui**, não uma IA nova. A busca híbrida, a trava de citação, a anonimização e o teto
   do mês continuam valendo.
2. **A regra ditada no chat vira documento do acervo**: tipo `MATERIAL`, licença `PROPRIO`, autoria da Flávia, em
   **rascunho**. Ela confere o texto e publica. Depois disso a regra é citável e revogável como qualquer norma. Nada
   de "memória" ou fine-tuning do modelo, que deixariam a regra sem fonte.
3. **Os PDFs são normas oficiais e material escrito por ela.** Livro de terceiro continua entrando só como ficha
   (ADR-149, item 4).
4. A ADR-149, item 7 (o Claude cura o acervo) passa a ter a Flávia como segunda curadora.
5. **O prompt se divide em dois.** As "Orientações da curadora" (tom, foco, como indicar livro) são texto livre que
   ela edita, guardado no banco com histórico de versões. As travas (só o acervo, citação [n], JSON, sem
   diagnóstico, sem nome) ficam fixas no código e têm a palavra final.
6. **Tudo na tela de curadoria** (`/consultor/curadoria/`), com três abas: Documentos (com upload de PDF), Conversar
   e Orientações. O admin do Django fica, no máximo, como atalho para as orientações.
7. **A Decisions API da OpenAI (`gpt-6-luna`) roteia, sem tool calls.** (a) Na pergunta da psicóloga, um `choice`
   (tributário / CRP-ética / livro / outro) roda antes da busca e a busca filtra pela área escolhida. Com confiança
   abaixo de ~0,6, a busca roda no acervo inteiro. (b) No chat da Flávia, um `predicate` ("está ditando regra
   nova?") abre o rascunho do documento na área do `choice`.

8. **PDF:** `pdfplumber` (MIT; o PyMuPDF é AGPL). A página fica marcada e vai para a citação ("…, Faltas, p. 12");
   cabeçalho e rodapé repetidos saem; linha curta em fonte maior vira título no material que não é norma; PDF
   escaneado é recusado (OCR fica para depois); PDF de obra com licença "só a ficha" é recusado. Sempre entra como
   rascunho.
9. **Livro só com ficha publicada:** a saída "livro" do roteamento busca só fichas, e o prompt ganhou a trava "só
   indique livro que esteja num trecho".
10. **Regra que contradiz norma:** antes do rascunho, a regra é comparada às normas publicadas (Decisions API, um
   `predicate` por trecho). O trecho contradito fica em `Documento.conflitos` e aparece junto da regra em toda
   resposta que a citar. Editar o texto recalcula.
11. **Assuntos criados pela curadora** (pedido da Flávia, 2026-12-14: "RAPS, CAPS, contrato terapêutico, manuais
   orientativos do CRP"): as 8 áreas fixas viram a tabela `Assunto` (nome, "quando usar", a quem perguntar,
   arquivado). A coluna `area` vira chave estrangeira com os mesmos códigos: nenhum valor gravado muda. O roteamento
   escolhe entre os assuntos ativos, mais "livro" e "outro". O tipo (norma / material / ficha) continua fixo no
   código, porque decide o corte e a trava de direito autoral. Assunto se arquiva, não se apaga.

**Consequências:**
- Uma chamada a mais à OpenAI por pergunta (a decisão do assunto). Sem chave ou com a API fora, nada quebra: a
  busca volta ao acervo inteiro.
- **Não validado contra a OpenAI de verdade:** a máquina de desenvolvimento não tem chave. A Decisions API e o
  `gpt-6-luna` precisam de um teste real em homologação antes de a Flávia usar.
- Deploy: migrações 0011–0016. A 0015 põe chave estrangeira na coluna `area`, sem mudar dado; ainda assim, fazer
  backup do Neon antes.

## ADR-163 — Rodada de UX/UI: o dinheiro com as palavras dela, menos texto fixo e o que não se desfaz no fim da tela (revisa as ADR-114, ADR-121, ADR-123 e ADR-140)

**Status:** ✅ Aceita e construída — 2026-12-13 e 2026-12-14, em nove blocos aprovados um a um pela Flávia (cada um
com "faça todo o recomendado" ou com a resposta dela). Construída na branch **`ux-ui-melhorias`** e **unida à `main`
em 2026-12-14**, com o OK dela.

**Pedido da Flávia:** um roteiro de melhorias de UX/UI, de aparência, textos e organização das telas, com três regras:
um bloco por vez; **não mudar regra de negócio, cálculo nem banco** além do que o roteiro pede; e não mexer na lista
"Não mudar" (a faixa de cima do cartão de paciente, que é a frequência; CPF e telefone visíveis na ficha; as colunas
da lista de prontuários; as linhas de R$ 0,00; a busca Ctrl+K). Nenhuma migração nasceu nesta rodada.

**Decisões, bloco a bloco:**
- **(1) Dinheiro com ponto de milhar em toda tela** (`core.formatos.reais`, o mesmo nos templates, nas mensagens e na
  exportação), e nenhum código interno "(ADR-…)" em texto que a psicóloga lê.
- **(2) O vocabulário do dinheiro** é **Recebido · A receber · Total do mês**, e a cobrança tem quatro selos: **Pago ·
  A receber · Vence hoje · Atrasado** ("pendente" fica sendo palavra da agenda). O cartão da receita do mês é um só, no
  Painel e em Receitas: o recebido em destaque, a barra até o total, o que falta e o atrasado; com tudo dentro, "Tudo
  recebido" com a estrela. **Revisa a ADR-121 e a ADR-123 num ponto:** a mensalidade fica "vence hoje" no próprio dia
  e só vira atrasada **no dia seguinte** (`TOLERANCIA_DA_MENSALIDADE`, 1 dia) — antes, acusava pela manhã quem ia
  pagar à tarde. A sessão segue com os 3 dias de folga.
- **(3) Dock com Material Symbols Rounded** (revisa a regra da ADR-140 de que os ícones do dock são SVG): só os quatro
  ícones usados são carregados, cheios na tela em que se está e vazados nas outras; o Painel continua com a estrela da
  marca em SVG. A ficha do paciente tem **um cabeçalho só** (nome, idade, Editar, Voltar) nas quatro abas.
- **(4) Menos texto fixo.** A explicação longa vai para o **(?)** ao lado do título (`{% ajuda %}`), que abre sozinho na
  primeira visita e depois só a pedido; o de cartão nunca abre sozinho, e o Painel não tem — lá explica o tutorial.
  O **aviso da rodada de testes** (revisa a ADR-114) fecha com "Entendi" e não volta naquele navegador. Vazio que é
  boa notícia diz "Tudo em dia", com a estrela.
- **(5) Recibos marcados em lote** no Painel: "✓ emitido" em cada linha e "Marcar todos como emitidos (N)", com
  confirmação e Desfazer. O Polaris continua sem emitir recibo (ADR-030): só registra que foi emitido (ADR-132). A
  **origem da receita** (da clínica × de fora) sai do Painel — lá, nas palavras dela, é tudo ganho — e fica só em
  Financeiro › Receitas.
- **(6) Pacientes.** O cartão ganha **escala de gravidade**: atenção (borda amarela: mensalidade que vence em até 3
  dias, hoje incluído, ou sessão na folga) e atrasado (borda e fundo vermelhos, selo cheio, "R$ 300,00 atrasado há 6
  dias"); o pior manda na cor e os selos aparecem todos. A **presença** abre no mês, com "Desde o início" ao lado, e o
  período vai escrito junto do número na lista e na ficha. Para lista e ficha mostrarem o mesmo número, a lista passou
  a contar **por pessoa** (todas as sessões dela, individuais e de casal), como a ficha já fazia — antes contava o
  histórico de um caso só, e o mesmo paciente aparecia com 88% e 50%. Os **links de cadastro** ficam em abas
  (Aguardando · Cadastrados · Vencidos, com a contagem); o respondido que espera revisão abre "Aguardando".
- **(7) O que não se desfaz fica no fim da tela.** Arquivar e excluir saem dos atalhos do dia a dia (o link da ficha e
  a lixeira do cartão) para a zona **"Encerrar cadastro"**, de borda vermelha, no fim da ficha. Arquivar abre o registro
  do desfecho (o tipo alimenta as estatísticas); Excluir pede confirmação e, quando há registro de guarda obrigatória,
  fica **desativado com o motivo escrito** (a mesma regra de `motivo_para_nao_excluir`, ADR-048). Na anamnese, subir,
  descer e arquivar aparecem ao passar o mouse ou no foco do teclado, e no celular ficam sempre.
- **(8) Agenda.** A legenda mostra só as situações que estão no período na tela. Em **Meus horários**, o mapa virou
  **grade dias × horas** no computador (paciente, fora da clínica e livre, cada um com a palavra no bloco e
  "quinzenal" escrito; no celular fica a lista por dia, com as mesmas cores). Os formulários ficam recolhidos atrás de
  "+ Horário livre" e "+ Fora da clínica" e abrem **já preenchidos** pelo clique: no livre, o "fora da clínica" com o
  trecho; na hora vazia, o "horário livre" com o dia e a hora. Em **Férias**, "Ajustar todos" abre todos os que pagam
  por mês na pausa, com o valor sugerido de cada um (a mesma conta da ADR-157) e uma caixinha para quem paga
  normalmente; grava numa transação só — ou tudo, ou nada.
  Depois de publicada, a pedido dela: na Agenda, o quadro das horas da semana e do mês (ADR-161) desce para
  **depois do calendário** — as sessões vêm primeiro; em Meus horários ele continua no alto.
- **(9) Documentos e Fluxo de caixa.** "Abrir prontuário de…" e "Guardar um arquivo" têm o mesmo peso (contorno). No
  Fluxo, o número grande é o **resultado realizado**; a previsão fica menor e escrita como previsão.

**Decisões de arquitetura:**
- **Componentes novos no `_tema.html`**, todos na vitrine e no `claude.md`: `.ajuda` (o (?)), `_tudo_em_dia.html`,
  `.paciente.atencao` / `.paciente.atrasado` / `.selo-atrasado`, `.alterna-periodo` (mês ou desde o início, CSS puro),
  `.zona-de-perigo`, `.com-controles`, `details.recolhido`, `.grade-semana` com `.bloco-grade.tipo-*`. Token novo
  `--sobre-erro` (texto no vermelho cheio: 7,0:1 no Claro, 10,6:1 no Noturno). Cores medidas: borda de atenção 4,5:1
  e de atraso 6,1:1 sobre o cartão, ΔE 22 entre as duas.
- **Sem JavaScript, nada se perde:** o (?) fica aberto, os formulários recolhidos usam `details`, a legenda e o
  alternador de período são CSS (`:has`); sem suporte, aparece tudo, como antes.
- **O que mudou de cálculo foi só o pedido:** a mensalidade que atrasa no dia seguinte (decisão dela no bloco 2), a
  presença da lista igual à da ficha (`indicadores.estatisticas.presenca_por_paciente`, em lote) e o ajuste em lote
  (`financeiro.servicos.gravar_ajustes_das_ferias`, sobre o `gravar_ajuste` de sempre).
- **Não use a classe `.paciente` fora do cartão de paciente:** ela traz o layout dele junto (a grade de Meus horários
  escondeu o nome do paciente por isso, antes do conserto).

**Testes:** cada bloco trouxe os seus (`core/tests/test_ajuda.py`, `financeiro/tests/test_recibos_em_lote.py`,
`indicadores/tests/test_fichas.py`, `pacientes/tests/test_zona_de_perigo.py`, `agenda/tests/test_grade_desenhada.py`,
`financeiro/tests/test_ajuste.py::AjustarTodos` e acréscimos em `test_estatisticas`, `test_convite`, `test_anamnese`,
`test_arquivos` e `test_despesas`). As suítes de `core`, `pacientes`, `agenda`, `atendimentos`, `prontuarios`,
`financeiro`, `indicadores`, `contas` e `consultor` passam no PostgreSQL local; `documentos` tem a falha antiga de
antes da rodada (`ArquivoDoPaciente`, "1 guardado"). Telas conferidas no computador, no celular (375px) e no Noturno;
prints do tour refeitos para cada tela que mudou.

## ADR-164 — A curadora do Consultor cura o acervo pela conta do dia a dia, sem ser superusuária (revisa a ADR-149, item 3, e a ADR-162, item 6)

**Status:** ✅ Aceita e construída — 2026-12-14 (as três perguntas da rodada, todas no recomendado).

**Pedido da Flávia:** "eu preciso ter acesso a ela, e se possível direto na minha conta do Polaris, sem precisar entrar
como administradora, e ainda assim conseguir ter a função de construtora dessa IA".

**O que havia:** a curadoria (`/consultor/curadoria/`) abria só para a superusuária, e a escrita no acervo exigia a
marca da administradora (ADR-115), a mesma que abre o prontuário de todas as contas. Nenhuma tela tinha link para ela.

**Decidido:**
1. **Permissão própria, separada da superusuária.** O campo `Psicologo.curadora_do_consultor`, marcado no admin. Um
   campo, e não uma permissão do Django, porque o middleware lê a conta antes de trocar de papel no banco, e o campo
   vem com ela, sem consulta a mais.
2. **Uma terceira marca de sessão, `hamilton.curadora`**, posta pelo middleware para essa conta, com o mesmo
   `is_local` das outras duas (não vaza pelo pool, I-01). Só a policy de **escrita** das tabelas do acervo a aceita
   (`consultor/migrations/0017_curadora.py`, sete tabelas). Nenhuma policy de dado de psicólogo a conhece: a curadora
   continua vendo só os próprios pacientes e a própria conta. A curadoria não lê dado de outra conta, então não perde
   nada com isso. Quem publicou um documento aparece só para quem pode ver aquela conta.
3. **A porta:** "Construir o Consultor", no alto da página do Consultor, visível só para quem pode curar. A
   superusuária continua entrando, como antes.
4. **A conta da Flávia:** ela acha que a conta em que atende é a mesma superusuária. A recomendação aceita é deixar a
   superusuária numa conta separada, usada só para mexer em tudo, e a do dia a dia só com a marca de curadora. A troca
   é feita em produção, com o OK dela, depois do deploy.

**Consequências:**
- Migrações `contas/0018` (o campo) e `consultor/0017` (as policies). Tabela nova do acervo usa o `trancar` da 0017,
  não o da 0003, que só conhece a administradora.
- Teste do par em `consultor/tests/test_curadora.py`: a curadora grava no acervo e não vê o paciente nem a conta de
  outra pessoa; a psicóloga comum não grava.

## ADR-165 — Segunda rodada de UX/UI: estilos em arquivo, tipografia e cor medidas, cabeçalho integrado, rascunho automático, erros próprios e um Painel mais leve (revisa as ADR-088, ADR-140 e ADR-163)

**Status:** ✅ Aceita e construída — 2026-12-14 a 2026-12-16, em nove etapas (0 a 8), cada uma com plano aprovado
antes de mexer e aprovada depois de pronta pela Flávia. Construída na branch **`ux-ui-melhorias-4-a-8`**, um commit
por etapa; **unida à `main` e publicada em 2026-12-16**, a pedido dela ("Sim, una e envie").

**Pedido da Flávia:** um roteiro único de melhorias de UX/UI com as regras da ADR-163 (uma etapa por vez, nada de
regra de negócio, cálculo ou dado) e duas a mais: **só a Etapa 6 pode mudar o banco**, com migração reversível; e
**não mudar o plano do Render nem criar serviço pago**. A lista "O que já funciona bem" (fontes, tokens e Noturno,
`aria-current` e o balão do dock, estado na URL, a folha de pagamento, o menu ⋯, a barra de progresso,
`prefers-reduced-motion`, "Salvo em…", os vazios) foi conferida ao fim de cada etapa. A lista "Não mudar" da ADR-163
continua valendo, menos a cor da quinzenal, que ela mesma pôs no roteiro.

**Decisões, etapa a etapa:**
- **(0) Levantamento.** Os arquivos (contrato, anexo, comprovante) já moram como bytes no Neon, então o disco efêmero
  do Render não os ameaça; o `render.yaml` está em `plan: free`.
- **(1) Estilos em arquivo estático.** Os ~66 KB de `<style>` de toda página foram para `static/css/polaris.css` e
  `static/css/telas/*.css`, servidos pelo WhiteNoise com nome por conteúdo e cache de um ano. Embutido fica só o que
  precisa vir antes de pintar. Conferido com 64 capturas comparadas pixel a pixel. **Regra:** estilo de tela mora em
  `static/css/telas/`, nunca em `<style>` no template.
- **(2) Tipografia em seis tamanhos e três pesos** (`--t-apoio` 14 · `--t-texto` 15 · `--t-secao` 18 · `--t-destaque` 22
  · `--t-pagina` 28 · `--t-saudacao` 34, em rem; pesos 400, 500 e 600). Título de página em Newsreader 28px; o
  complemento do título desce para `.apoio-titulo`. Texto clínico em `.leitura-clinica` (~70 caracteres por linha).
- **(3) Cor e contraste medidos.** Borda de campo do Noturno de 2,0:1 para 4,1:1; `--cancelada` do Claro para 5,4:1;
  a **quinzenal deixa o laranja e vira verde-azulado** (ΔE 16 do verde de sucesso), em borda, inicial e gráfico.
  3.176 elementos em 16 telas conferidos: nenhum texto abaixo de 4,5:1.
- **(4) Cabeçalho integrado à página** (revisa a ADR-088 e a moldura da ADR-140): a faixa fixa do topo sai; o título é a
  primeira linha da página, com os botões da tela, o Consultor e a conta à direita, e o caminho em cima nas telas de
  dentro. Ao rolar, uma **barra compacta** desce com o título. O **menu da conta** reúne perfil, tema, configurações e
  sair. As telas preenchem `titulo_pagina`, `acoes_pagina` e `caminho` em vez de escrever o próprio `<h1>`.
- **(5) Navegação e componentes.** O nome do paciente leva à ficha em toda lista; botões em dois tamanhos (36px e
  `.btn-grande` 44px), botão de ícone sempre com nome, destrutivo em contorno vermelho; **um controle segmentado só**
  (`core.formularios.Segmentado`) para filtros e perguntas de 2 ou 3 opções; "Selecione" no vazio dos menus.
- **(6) Busca, rascunho automático e confirmações** — a única etapa que muda o banco. A busca de pacientes ignora
  acento (`translate` no Postgres, sem extensão), busca enquanto se digita, guarda `?q=` na URL e aceita CPF e
  telefone com ou sem pontuação. A anamnese e o registro de sessão **guardam rascunho sozinhos no servidor**
  (`prontuarios.RascunhoAutomatico`: com dono, RLS e trilha; migrações `0010` e `0011`, reversíveis), recuperado ao
  reabrir, apagado ao salvar ou em "Cancelar edição", e esquecido em 30 dias; a política de privacidade diz isso
  (ADR-159). Os 14 `confirm()` do navegador viraram a janela do Polaris (`data-confirmar`), e 7 ações que apagavam
  sem perguntar passaram a perguntar. Todo formulário POST trava o botão no clique duplo.
- **(7) Quando algo falha.** Páginas próprias para 400, 403, 404, 500 e formulário vencido (`CSRF_FAILURE_VIEW`), num
  molde (`_erro.html`) que não toca o banco nem a conta: a 500 tem teste com o banco fora do ar. Faixa de **sem
  conexão** no alto. **"Tentar de novo"** (`window.Polaris.falhou`) no salvar da folha lateral, na busca, na pergunta
  à Consultora e na transcrição e redação da IA. A espera da IA mostra andamento, relógio e quanto costuma levar; o
  **Cancelar só para de esperar** e diz que o texto pode chegar como rascunho e contar no limite do mês — o servidor
  não tem como desistir de um pedido que já saiu para a OpenAI.
- **(8) Velocidade, sem serviço pago.** O **Painel** lia o financeiro duas vezes e a previsão quatro: agora lê cada
  coisa uma vez (desde sempre até o fim do mês) e recorta por data. **69 consultas ao banco viram 44**; simulando os
  ~10 ms de ida e volta Render–Neon, de ~1,1 s para ~0,7 s. **Os números são os mesmos:** a página saiu idêntica,
  letra por letra, em 14 datas e horários fixos. O **arranque** carrega Word e PDF só ao exportar e o leitor de PDF só
  na curadoria (~3,4 s → ~2,65 s neste computador), e o gunicorn roda com **`--preload`**: monta o Polaris uma vez em
  vez de uma por cópia. O log diz "Polaris carregado em X s". A maior parte da espera de quem acorda o servidor grátis
  é do próprio Render e só sairia com plano pago ou serviço de "ping" — os dois ficaram de fora, por regra dela.

**Decisões de arquitetura:**
- **Leitura repetida é lentidão que só aparece em produção.** Cada consulta é uma ida ao Neon. As funções de
  `financeiro` e `atendimentos` aceitam o que já foi lido (`carga=`, `sessoes=`, `esperadas=`), e quem monta uma tela
  inteira lê uma vez. `indicadores.tests.test_painel.ConsultasAoBanco` trava o Painel em 48 consultas e confere que o
  número não cresce com a quantidade de pacientes.
- **Biblioteca pesada se importa dentro da função** que a usa (`core.exportacao_pdf`, `core.exportacao_docx`,
  `pdfplumber` em `consultor.pdf`); `core.exportacao` continua sendo a porta de entrada.
- **O `--preload` só vale sozinho se o serviço do Render segue o `render.yaml`** (Blueprint). Se não, é o "Start
  Command" no painel do Render, que só a Flávia muda.
- **Página de erro não toca o banco:** sem `request`, `user`, `{% url %}` nem tag que consulte. O endereço é escrito
  por extenso.
- **Os prints do tour foram refeitos** (58), com a barra compacta escondida e sem gravar rascunho durante a captura
  (`gerar_prints_tour` intercepta o `/rascunho/` e desliga o `sendBeacon`).

**Propostas que ficaram para ela decidir**, e o que ela decidiu depois de ver os exemplos (2026-12-16):
- **Propriedades do arquivo** — ✅ sim. O PDF dizia autor "(anonymous)" e produtor "ReportLab PDF Library"; o Word,
  autor "python-docx", comentário "generated by python-docx" e aplicativo "Microsoft Macintosh Word". Agora a autora é
  quem assina (`assinatura_nome` da folha) e o programa é "Polaris" (`core.exportacao.PROGRAMA`), nos dois formatos.
  A folha impressa não muda.
- **Nome no dock do celular** — ✅ 12px, exceção aos 14px. Com 14px "Prontuários" e "Financeiro" encostam em 375px;
  com 12px sobram 5px a 360px. Abaixo de 360px (celular de 320px) volta aos 11px de antes, porque nem 12px cabe.
- **Borda de campo do Claro direto sobre o céu (2,56:1)** — ✅ fica como está. Com a borda que passaria (`#807E97`,
  3,08:1) a diferença quase não se vê: o campo é branco, e o branco já o separa do céu.
- **Favicon com a estrela ✦** — ainda com ela.

**Testes:** cada etapa trouxe os seus (`pacientes/tests/test_busca.py`, `prontuarios/tests/test_rascunho_automatico.py`,
`core/tests/test_componentes_da_tela.py`, `core/tests/test_paginas_de_erro.py`, `contas/tests/test_menu_da_conta.py`,
`indicadores/tests/test_painel.py::ConsultasAoBanco` e acréscimos nos de navegação). As suítes passam no PostgreSQL
local, menos duas falhas antigas, de antes da rodada: `documentos` (`ArquivoDoPaciente`, "1 guardado") e as 16 de
`assinaturas.tests.test_fluxo`. Telas conferidas no Claro e no Noturno, no computador e no celular (375px).

## ADR-166 — Escrita de interface: o glossário dela, o texto que concorda com quem lê e o sistema que não fala em primeira pessoa (revisa a ADR-163 e o rótulo de gênero do E6)

**Status:** ✅ Construída e publicada — 2026-12-17 (commit `acca013`, unido à `main` e publicado a pedido dela junto
com a ADR-167).

**Pedido da Flávia:** mudar **só o texto exibido** (rótulo, título, botão, ajuda, mensagem, opção de menu, título da
aba, `aria-label`, `title`, e-mail, PDF, WhatsApp), nunca nome de campo, valor guardado, rota, URL nem o que a pessoa
digitou; levantamento primeiro, com cada ocorrência e a proposta, e o ok dela antes de alterar.

**Decisões dela (Grill-Me de 2026-12-17):**
- **Glossário.** Sessão é cada encontro; atendimento é o vínculo ("Em atendimento", "Encerrar atendimento"); falta e
  faltou, nunca ausente; dinheiro é Recebido / A receber / Total do mês, e "pendente" fica com a agenda. "Cadastrar
  consulta avulsa" vira "Cadastrar sessão avulsa"; "Atendimento ONG" vira "Trabalho na ONG"; "Cliente cancelou" vira
  "Paciente cancelou" (o valor `CANCELADA_CLIENTE` fica).
- **Google Agenda.** O título do evento passa a "Sessão — Marina" (o Polaris reenvia os eventos uma vez, porque a
  assinatura de cada um muda); o nome do calendário **"Polaris — Atendimentos" fica**.
- **Gênero de quem atende.** Campo novo na conta, `Psicologo.tratamento` (Feminino / Masculino / Neutro), no perfil e
  no primeiro passo do cadastro; **as contas que já existem nascem Neutro** — o sistema não adivinha gênero pelo nome.
  Vale para as saudações, as mensagens e a linha da assinatura dos documentos ("Psicóloga responsável", "Psicólogo
  responsável", "Profissional responsável").
- **Gênero do paciente** deixa de ser texto livre: **Mulher, Homem, Não binário, Gênero fluido, Outro (com "Qual?") e
  Prefiro não informar**. Cis e trans saem da lista (mulher trans é mulher; o cadastro deixa de pedir o que não usa).
  **Só Mulher e Homem mudam o texto**; as outras opções, e o vazio, deixam o texto neutro. O link de cadastro continua
  sem perguntar gênero (E6). O estado civil guarda o mesmo valor e é mostrado na concordância do paciente ("Solteira",
  "Solteiro", "Solteira ou solteiro"); no formulário, o rótulo é neutro.
- **Conversão do que já estava guardado** (migração `pacientes.0016`, exceção à regra dela de não mudar valor
  guardado, autorizada): "Mulher cisgênero/transgênero", "Feminino", "F" → Mulher; "Homem…", "Masculino" → Homem;
  "Pessoa não binária" → Não binário; o que fala em fluido → Gênero fluido; "Prefiro não informar" continua; qualquer
  outro texto → Outro, com o texto original no "Qual?". Desfazer volta os rótulos; a marca de cis ou trans não volta.
- **Pronomes.** "Seu perfil", "Sair da conta", "Seus horários"; o sistema nunca fala em primeira pessoa ("Não
  consegui" → "Não foi possível…"). A fala da própria usuária num botão ou numa escolha fica ("Esqueci a minha senha").
- **Estilo.** Instrução sai de dentro do campo e vai para a ajuda embaixo dele, ligada ao campo para o leitor de tela;
  mês e dia da semana em minúscula no meio da frase, com maiúscula quando abrem um título ("Dezembro de 2026"); frases
  curtas no lugar dos travessões, com o mesmo sentido; botão com maiúscula; sucesso no passado, sem "!".
- **Campo de medicamento:** "Se não usa nenhum, escreva “Nenhum”" nos dois formulários: vazio quer dizer "ainda não
  sei".
- **Consultor:** o aviso de sigilo sai de dentro do campo (revê a decisão de 2026-12-02) e fica embaixo dele, sempre à
  vista.
- **Decisões menores:** "atendimento registrado" (motivo para não excluir) vira "sessão, pagamento ou encerramento
  registrado", que é o que o código confere; "sai da pendência" vira "deixa de contar como a receber"; o aviso da
  rodada de testes não estava fixo (fecha com "Entendi") e só perdeu o travessão.
- **Tela de entrada:** "Gestão para a clínica de psicologia" e "Acesso exclusivo de quem atende." (textos dela,
  do pedido do celular, aplicados aqui para as duas branches não disputarem a mesma linha).

**Decisões de arquitetura:**
- **Uma função para o gênero:** `core.generos.generizar(alguem, feminino, masculino, neutro)` e a tag
  `{% generizar %}` (`core/templatetags/generos.py`). "Alguém" é qualquer objeto com `tratamento`: a conta guarda,
  o paciente deriva do gênero (`Paciente.tratamento`), o caso de um segue o paciente e o casal é neutro
  (`Caso.tratamento`). A forma neutra é construção sem gênero, nunca "/", "(a)", "x" ou "@".
- **Mês e dia em minúscula na formatação, não em cada tela:** `locale/pt_BR/LC_MESSAGES/django.po` passa na frente do
  Django (`LOCALE_PATHS`) só para os nomes de mês e de dia; o `.mo` é gerado por `manage.py compilar_traducoes` (o
  build do Render não tem o gettext do sistema) e vai no commit. Onde o nome abre a linha, o template usa `|capfirst`.
  `Recorrencia.__str__` também passou a minúscula ("semanal · segunda-feira, 15:00").
- **Ajuda ligada ao campo:** `components/_campo.html` dá ao texto de ajuda o `id` `<campo>_helptext`, o nome que o
  Django já põe no `aria-describedby`.
- **O relatório de perfil conta o rótulo da lista** e não mostra o "Qual?" de "Outro": num consultório pequeno, uma
  descrição única identificaria a pessoa.
- **Opções do encerramento na terceira pessoa:** "Interrupção por quem atende", "Da pessoa atendida", "De quem atende".
  Elas entram também no texto sugerido para o registro de encerramento do prontuário e no relatório de perfil, onde
  "você" e "sua" ficariam na voz errada; só a ajuda do formulário fala com quem preenche.
- **Documentos:** a linha da assinatura segue a conta (o catálogo guarda a forma neutra; `Campo.rotulo_para`), e o
  termo de entrega concorda por `<<feminino|masculino|neutro>>` no gabarito (`documentos.modelos.concordar`). **Decidido em
  2026-12-18** ("faça todo o recomendado"): "Autora(or)" virou "Autora", "Autor" ou "Autoria", pela conta, no formulário
  e na folha. A **Autorização** (Res. CFP 13/2022, Anexo I) perdeu as marcas de gênero ("com documento de identidade",
  "residente em", "responsável legal por {nome}, criança ou adolescente"): conferido no DOU de 21/06/2022 que o Art.
  12, I pede a autorização por escrito e o anexo é modelo, não redação obrigatória. O **masculino genérico no plural**
  ("os pacientes", "o responsável" como nome de papel) fica: a regra de gênero é sobre quem lê, e a troca alongaria
  toda frase.
- **O nome interno do dono de todo dado** (`TenantOwnedModel.psicologo`) não mudou de rótulo: não aparece em tela e
  geraria uma migração em cada app.

**Migrações:** `contas.0019` e `pacientes.0016` (campos novos e a conversão do gênero, reversível) e uma
`textos_da_interface` em agenda, atendimentos, consultor, contas, documentos, pacientes e prontuarios, que só trocam
rótulo, ajuda e nome de opção (nenhuma muda coluna, valor ou padrão).

**Prova de que nenhum valor guardado mudou:** um despejo de todos os 53 modelos (tabela, coluna, tipo, valores de
opção e padrão) e das 392 rotas, na `main` e na `escrita`: iguais, menos os três campos aprovados
(`Psicologo.tratamento`, a lista de `Paciente.genero` e `Paciente.genero_descricao`). A conversão foi rodada e
desfeita num banco local com textos antigos de verdade ("Homem cisgênero", "Mulher transgênero", "F", "Agênero").

**Conferência:** as telas da conta de exemplo abertas com tratamento feminino, masculino e neutro, com pacientes Mulher,
Homem, Não binário e Outro: "Psicóloga/Psicólogo/Profissional responsável", "desta paciente/deste paciente/deste
cadastro" e a recusa de exclusão concordam, sem erro em nenhuma tela.


## ADR-167 — O Polaris no celular: o registro começa no botão de gravar, o cadastro sobe de baixo e todo toque tem 44px

**Status:** ✅ Construída e publicada — 2026-12-17 (commit `de4ecd2`). Revisa o §14 do `design/POLARIS_DESIGN.md`
(folha no celular, toque de 44px), atualizado na ADR-168.

**Data:** 2026-12-17 · **Decidido por:** Flávia (pedido "Polaris no celular", plano e as três respostas recomendadas)

**Contexto.** No consultório o Polaris é usado no celular, entre uma sessão e outra. Três coisas atrapalhavam: o
registro abria num cartão de IA cheio de texto, com o botão de gravar pequeno no meio; os cadastros que sobem de baixo
(folhas) eram a página de computador espremida, com o "Cancelar" solto no meio e o botão de salvar perdido embaixo do
teclado; e havia muito link e bolinha de opção pequenos demais para o dedo. No Painel, o botão "Agenda" do topo repetia
o dock e o "ver a agenda" do bloco Hoje.

**Decisões dela:**
- **Registro no celular.** A sessão ainda sem registro, com a IA ligada, abre num botão redondo grande "Gravar o relato"
  e na frase "Conte como foi a sessão. O Polaris organiza um rascunho no formato do CFP para você revisar."; embaixo,
  "Prefiro escrever", "Ver o último registro" (a sessão anterior da pessoa com registro salvo) e "Como escrever o
  registro". O cartão dos quatro pontos fica mais abaixo, fechado. Com a IA desligada, o lugar do botão é do convite
  que já existe, com "Prefiro escrever" embaixo. Registro já salvo abre no registro, como hoje. O computador não muda.
- **Folhas que sobem de baixo**, as seis (cadastrar sessão prevista, remarcada e avulsa; corrigir sessão; novo
  paciente; registrar e editar pagamento; nova despesa; nova receita): alça, título, uma linha de contexto ("Carolina
  Mendes · Sessão de 17/12/2026") e ✕; o botão que grava fica preso no pé e à vista com o teclado aberto; fecha
  puxando para baixo ou tocando fora, e pergunta antes se algo foi digitado. No pagamento, Valor e Pago em lado a lado
  e a forma de pagamento em botões grandes (uma coluna em 320px, onde "Transferência" não cabe pela metade).
- **Dinheiro com a máscara de centavos em todo lugar**, também no valor do pagamento (era o campo numérico do
  navegador): teclado só de números, `inputmode="numeric"`, não `decimal`.
- **Painel sem o botão "Agenda"** no topo, no celular e no computador. "Financeiro" e "All_os" ficam. *(No computador, o
  ALL-OS foi para a barra: ADR-172. O "Financeiro" saiu do topo nos dois em 2026-12-24, a pedido dela:
  *"só ta repetindo o que ja tem na barra de ferramentas"*.)*

**Decisões de arquitetura:**
- **A folha se arruma sozinha, sem mexer nas telas.** O script da folha (`base.html`) monta a cabeça com o título e o
  apoio da própria tela (o `h1` e o `.apoio-titulo`), esconde o cabeçalho de página que vem dentro dela e prende no pé
  o último botão de envio do formulário da tela (pulando o do menu da conta, que vem escondido junto). No computador a
  cabeça não aparece e nada muda. A folha acompanha o `visualViewport` para o pé subir com o teclado do iPhone.
- **"Fechar sem salvar?"** usa a mesma janela de confirmação do Polaris, agora também por script
  (`window.Polaris.perguntar`). Salvar e o "Cancelar" do próprio formulário fecham direto.
- **Alvo de toque de 44×44 no celular sem mudar o desenho:** o link pequeno dentro de linha (Corrigir, ver a agenda,
  registrar pagamento, o olhinho, os links de cabeçalho de cartão, os "alterar") ganha a área por um `::after`
  invisível; fora desses lugares, a classe `.alvo-de-toque`. Opção de marcar vira linha de 44px com o toque valendo a
  linha; botão tem no mínimo 44×44; campo pequeno (`-sm`) sobe para 44px. Ficam de fora só links no meio de frase.
- **Autocompletar só nos dados da própria pessoa** (`core.formularios.Autocompletar`): todo campo começa com
  `autocomplete="off"` e só a conta (entrar, criar conta, perfil, clínica) e o link de cadastro que o paciente abre
  no celular dele dizem o que cada campo é. Sem isso, o celular oferecia o nome, o telefone e o endereço de quem atende
  para preencher o cadastro de um paciente. Telefone é `type="tel"`.

**Fica igual (pedido dela):** o desenho do celular, sem rolagem lateral, o dock de 68×54, a Agenda em dias empilhados,
campo com 16px, os teclados de e-mail e de números e a tela de entrada.

## ADR-168 — Conferir o conflito antes de construir, e o que a primeira conferência achou

**Status:** ✅ Aceita — 2026-12-18. Construída na branch `coerencia`; publicação depende da aprovação dela.
**Revisa** a regra de ouro do `claude.md` (entra a seção 0) e marca como revisadas a ADR-139 e o guia visual.

**Pedido da Flávia:** "preciso que voce verifique se cada prompt que eu mandei nao dá conflito de ideias com outros
[...] pro polaris nao virar um frankenstein". Depois: "se conflitar com decisoes anteriores, eu vou decidir qual tem
prioridade [...] preciso ter clareza de quais entram em conflito", e "estou pensando mais pros casos em que estou
fazendo varias atualizaçoes ao mesmo tempo".

**O que causou.** Cada rodada virava ADR, mas os resumos que a rodada seguinte lê (`claude.md` §5, o guia visual)
paravam. A ADR-139 criou a consulta gravada no futuro; o código de antes supunha que toda consulta gravada tinha
acontecido. O bug do "Corrigir" no Painel (2026-12-17) foi o primeiro sintoma.

**Decisões:**
1. **O processo** (seção 0 do `claude.md`): antes de construir, listar as decisões que o pedido toca, publicadas e
   em andamento; conflito entre decisões vai para a Flávia com os dois lados e a data de cada um, e **ela escolhe**;
   código que diverge de decisão é falha e se conserta. Rodadas em andamento ficam registradas no `continuidade.md`;
   antes de unir uma branch, confere-se de novo contra a `main`; ao fechar, as três conferências.
2. **Alta com sessão marcada para depois** (escolhida por ela): as `AGENDADA` e o horário novo das remarcadas que caem
   depois do dia do encerramento saem da agenda, do Google e dos lembretes; a tela avisa antes quantas; o passado
   fica. A remarcação continua no histórico, sem o horário novo.
3. **Falhas consertadas** (código contra decisão, sem nova escolha): o Painel não repete a prevista de hoje nas
   pendências (ADR-072) e conta a marcada para frente no que falta e no Total do mês (ADR-142); o filtro "Previstas"
   da agenda traz a marcada e o menu não repete "Prevista" (ADR-142); o valor digitado ao marcar fica guardado até a
   sessão acontecer; o servidor recusa gravar "Prevista" depois do horário (ADR-139: prevista é o que vai acontecer);
   o descarte da troca de horário ignora cancelamento lançado para a frente (ADR-147 com ADR-131); salvar paciente
   novo, pagamento e os links de sessão voltam para a tela de origem (ADR-140, item 8).
4. **Resumos atualizados:** `claude.md` (§0, §3.2 com a exceção da ADR-144, §3.2b, §4, §5 com os seis estados, §12) e
   `design/POLARIS_DESIGN.md` (parado na ADR-140; agora até a ADR-167).

**Segundo sintoma, no mesmo dia:** salvar dentro da folha lateral dava "não foi possível carregar a página". A Etapa 4
da ADR-165 pôs o menu da conta (tema, sair) no cabeçalho de toda página, e a folha, escrita antes (ADR-140), enviava
"o primeiro formulário" que achava — o do tema. A ADR-167 já tinha visto isso para o botão preso no pé, mas não para o
envio. Consertado e publicado à parte (`7370212`), a pedido dela.

**Conflitos que ela decidiu (2026-12-18):**
5. **Horário que já tem sessão** (ADR-139 "ocupa o horário" × ADR-056 "avisa e nunca bloqueia"): "o polaris deve avisar
   pra pessoa e pedir pra que ela escolha outro horario ou exclua a sessao marcada atual". Não salva, e a tela mostra a
   saída (abrir a sessão que está lá, ou cadastrar a prevista como cancelada ou remarcada). Vale ao marcar uma sessão
   antes da hora, ao dar o horário novo de uma remarcação e ao definir uma frequência sobre uma sessão marcada. A ADR-056
   continua valendo para a **grade** (os horários de atendimento), que avisa e nunca bloqueia: é outra coisa.
6. **"Cobrar esta sessão" vem marcado** (ADR-065 × ADR-140 §10): fica marcado. O "nada pré-marcado" é da escolha de como
   foi a sessão; a caixa só aparece depois de escolhido "o paciente cancelou", que cobra por padrão.
7. **"Pendências" no Painel** (ADR-104 × ADR-163/166): fica. É o título do que falta resolver; o dinheiro dentro dele já
   diz "atrasado" e "a receber".
8. **Guia visual × o que está no ar** (2026-12-18): "faça o recomendado", isto é, fica o que está no ar e o guia passa a
   dizê-lo. Corrigidos no `design/POLARIS_DESIGN.md` e no `design/tokens.css`: "Vence hoje" é o selo de atenção
   (laranja claro, relógio), não a linha com barra à esquerda; `--g-2` laranja não é mais a cor da quinzenal e nenhum
   gráfico de hoje o usa; o título da janela de confirmação é Figtree 18px peso 600, numa janela de até 440px; o campo
   de escrita clínica é o campo comum, em Figtree, com `.leitura-clinica` (isto **revê a ADR-140** onde ela punha em
   Newsreader "o que a psicóloga escreve": a Newsreader fica nos títulos e no papel); a opção grande tem a borda de
   campo #8E8CA4; o dock do celular no Noturno é o mesmo do computador; `--barra` é a coluna de 96px e o dock tem 64px
   (`--dock-largura`). O rótulo já estava em 14px nos dois lugares. As cores da prevista (azul) e da remarcada
   (violeta) **não** entraram: medidas, ficam a menos de ΔE 10 de "outro compromisso" (6,9 e 6,2) e uma da outra (7,4),
   abaixo do que a ADR-110 exige. Isso volta para ela como conflito (ADR-110 × o pedido do commit 674061b).
9. **Ícone da aba** (proposta da ADR-165): a estrela da marca, clara, num quadrado índigo #544CE8 — SVG, PNG de 32px e
   o ícone de 180px do iPhone, em `static/img/`, ligados no `_tema.html` e na folha de imprimir.
10. **Os lembretes liam o Painel** (adendo da ADR-158 × "ninguém depende de `indicadores`", `claude.md` §4): "faça o
    recomendado". A agenda de hoje saiu do `indicadores` para `atendimentos/hoje.py` (`sessoes_de_hoje`, `ItemDoDia`),
    e o Painel e o resumo de WhatsApp leem dali; o resumo das pendências conta das mesmas funções do bloco Pendências
    (`prontuarios_pendentes`, `cobrancas_em_aberto`), sem passar pelo Painel. Nada muda na tela nem na mensagem.
    `core.tests.test_dependencias` falha se um módulo fora das telas voltar a importar `indicadores`.
11. **Cores da prevista e da remarcada** (ADR-110 × o pedido do commit 674061b): "faça o recomendado". Ficam o azul e o
    violeta, com o fundo mais forte no Claro: prevista #D2EAFE e remarcada #EFE3FD (eram #E6F1FB e #F0E9FA). Medidas: 10,2 e
    10,0 de outro compromisso, 12,6 entre as duas, texto a 5,4:1 e 6,0:1. O Noturno já passava (11,2, 17,3 e 12,8) e
    não mudou.

12. **As telas mostram blocos do `indicadores`** (ADR-103 × "ninguém depende de `indicadores`", `claude.md` §4): "faça o
    recomendado". A regra passa a ser **nenhuma conta ou regra depende de `indicadores`**; as telas de Agenda,
    Financeiro e Pacientes podem mostrar os blocos de estatística dele, porque tela só mostra e a mudança num bloco
    aparece ali mesmo. O teste do item 10 já vale assim.

**Em aberto:** a quinta aba "Estudo de
caso" da branch `mapa-do-caso` (ADR-152) contra as quatro abas (ADR-102) se decide antes de unir aquela branch.

## ADR-169 — Seus horários em lista: semana-tipo, filtro, "+ Adicionar" e o pessoal com nome (revisa a ADR-160, a ADR-161 e a rodada de UX de 2026-12-14)

**Status:** ✅ Aceita — 2026-12-18 ("Sim, o recomendado"). Construída na branch `meus-horarios`; a migração do Google
como trabalho foi aprovada em 2026-12-18 ("Sim, pode criar"). Publicada em 2026-12-18.

**Pedido da Flávia:** a tela tinha ~1.700px, e a lista de compromissos, o que ela mais usa, aparecia no meio da segunda
tela, espremida numa coluna. Ela mandou a ordem nova, os nomes e o comportamento, com uma imagem de referência.

**O que vale agora:**
1. **Ordem da tela:** abas; uma linha de explicação ("Sua semana-tipo…", com link para a Agenda); a barra com o filtro
   segmentado (Tudo · Clínica · Trabalho fora · Pessoal · Livres, com contagem), o seletor Lista | Mapa e o botão
   "+ Adicionar"; a semana-tipo em lista (padrão); "Compromissos únicos" (os próximos; os que passaram em "Anteriores (n)",
   recolhido); "Números" no fim, com "Ver semana a semana" recolhido. Visão e filtro na URL (`?visao=`, `?filtro=`).
2. **A lista:** uma coluna por dia, segunda a sexta sempre e sábado e domingo só com algo; itens em ordem de horário, sem
   cortar nome. Paciente (nome leva à ficha, "quinzenal"), trabalho fora ("Trabalho fora · toda semana/quinzenal"), pessoal
   ("Pessoal · até 13:00", e "Google" quando vem de lá) e horário livre (verde tracejado, ✕ com a janela de confirmação,
   clique para editar). Um horário livre de 8h às 18h com pacientes no meio aparece em pedaços; cada pedaço edita e apaga o
   horário **inteiro**, e a confirmação diz qual (decisão de 2026-12-18).
3. **"Grade declarada" deixa de existir como bloco; o recurso continua.** O nome é um só: **horário livre**. Mudaram os
   textos da tela, o aviso ao salvar sessão ("fora dos seus horários livres") e o tutorial.
4. **"+ Adicionar"** no lugar de "+ Horário livre" e "+ Fora da clínica": Horário livre, Trabalho fora da clínica,
   Compromisso pessoal. No celular o menu sobe de baixo.
5. **Duas categorias:** Trabalho fora (conta nas horas) e Pessoal (só ocupa). É o `Compromisso.trabalho` da ADR-161, sem
   campo novo; no formulário vira o segmentado "Trabalho fora · Pessoal".
   **Revisa a ADR-161 (2026-12-13)**, que pedia a pergunta sem nada marcado: quem vem do "+ Adicionar" já respondeu no
   menu, e a categoria vem marcada. Por outro caminho (o clique no mapa), continua sem nada marcado e obrigatória.
6. **Mapa só no computador.** Escolha da Flávia entre a rodada de UX de 2026-12-14 ("no celular sete colunas não cabem")
   e o pedido de hoje (seletor no celular): fica a de 14/12. No celular só a lista, e o filtro rola para o lado.
7. **Google em Seus horários:** o que se repete entra na semana-tipo como pessoal, com o título real e "Google"; o que é
   de uma vez entra em "Compromissos únicos". Só leitura: edita-se no Google. Nenhuma permissão nova: é a mesma chave
   "Trazer" da ADR-160, e quem já conectou não autoriza de novo. As agendas são as que ela já escolheu; o calendário do
   Polaris nunca volta, então nada aparece duas vezes.
   **Revisa a ADR-160 (2026-12-12)**, que dizia que o compromisso do Google não entra nas horas: a Flávia escolheu poder
   marcar um compromisso do Google como "Trabalho fora", para contar. Isso exige guardar **só o código do evento** (nunca
   o título); a migração foi aprovada em 2026-12-18. Como ficou: `agenda.TrabalhoNoGoogle` guarda a `chave` (a série,
   quando se repete, para valer em todas as vezes; o evento, quando é de uma vez), com RLS. O item do Google ganha
   "Contar como trabalho" / "Contar como pessoal" (`agenda:categoria_do_google`). As horas leem o Google na hora só se
   houver alguma marca; se a leitura falhar, saem sem ele. Desligar "Trazer" apaga as marcas. A política de privacidade
   e a aba Google dizem isso.
8. **Horas:** nada mudou na regra. Um cálculo só (`indicadores.horas`) para a Agenda e Seus horários: sessão presente,
   avulsa marcada, prevista e o horário novo da remarcada; trabalho fora recorrente e único. Falta, cancelamento, o
   horário antigo da remarcada e o pessoal ficam de fora. Refeito a cada vez que a tela abre.

**Conserto que veio junto (falha, não conflito):** o compromisso que se repete com data para acabar ("Até 30/06") não
entrava na semana-tipo enquanto valia; agora entra até a data (`compromissos.que_ocupam_a_grade`).

**Adendo (2026-12-18, a tela no celular):** a Flávia pediu a revisão de Seus horários no celular. Falhas consertadas, que
divergiam de regra já decidida: o "+ Adicionar" não fechava (o véu é o `::before` do próprio `<details>`, e o toque
nele contava como "dentro"); o item da lista respondia ao toque numa faixa de uns 24px, e agora tem 44px e o link vale o
item inteiro (o ✕ e a troca de categoria do Google ficam por cima); o filtro marcado podia ficar fora da tela, e agora
vem para a vista, com a borda esmaecendo do lado em que há mais; e o formulário aberto pelo menu parava com o título
por baixo da barra compacta. Decidido por ela ("Sim, o recomendado"):
- **Com filtro ligado, só os dias em que ele aparece.** Isso revê o item da lista desta ADR que mantinha todos os dias
  (`SemanaEmLista.filtrada`); em "Tudo", segunda a sexta continuam sempre. Filtro sem nada diz "Nada com o filtro …".
- **O ✕ de um pedaço do horário livre avisa que o horário inteiro sai:** "Nesta lista ele aparece em 2 pedaços, entre
  as sessões, e os dois saem." (`ItemDaSemana.pedacos`).
- **Faixa de dias no celular** (`.segmentado.dias-atalho`, abaixo do "+ Adicionar", com três dias ou mais): tocar num dia
  leva até ele, parando abaixo da barra compacta.

## ADR-170 — Férias sem ajuste: "sem ajuste para todos" nas férias e na conta, com exceção por paciente (acrescenta à ADR-157)

**Status:** ✅ Aceita — 2026-12-18. Publicada em 2026-12-18. **Item 3 revisto no mesmo dia** (adendo no fim).

**Pedido da Flávia:** *"queria que tivesse como marcar todos os pacientes como 'sem ajuste' pq tem psicologos que o
paciente continua pagando a mesma mensalidade mesmo se ele entrar de ferias"*, com a ressalva de que pode haver
exceção (*"todos os pacientes mantem a mensalidade exceto duas pessoas"*).

**Conflito conferido (ADR-168):** nenhum. A ADR-157 diz que o Polaris não mexe na cobrança sozinho, e "sem ajuste" é
deixar a cobrança como está. O "Ajustar todos" da rodada de UX de 2026-12-14 continua igual (todos marcados), porque
quem o abre quer ajustar.

**Decisões da Flávia (2026-12-18):**
1. **Nas duas pontas.** Cada férias ganha "Sem ajuste para todos"; Configurações ganha "Nas férias, meus pacientes
   continuam pagando a mesma mensalidade" (`Psicologo.ferias_sem_ajuste`), que vale em todas as férias sem perguntar
   (ADR-025: configura uma vez, ajusta na exceção). A tela diz de onde veio quando é da conta.
2. **A lista vira uma linha:** "Mensalidade sem ajuste. Os N que pagam por mês continuam pagando o combinado", e a
   lista fica em "Ver pacientes e ajustar alguém", com o ajuste de cada um e o "Ajustar todos". A marca das férias se
   desfaz em "Voltar a pedir o ajuste"; a da conta, em Configurações.
3. **Quem já foi ajustado fica.** "Sem ajuste" não apaga ajuste nenhum; a linha conta "1 com valor ajustado; 2 pagam
   o combinado", e a lista marca "valor ajustado · mudar". A exceção é o ajuste de sempre, paciente a paciente.

**Modelagem:** `agenda.Pausa.mensalidade_sem_ajuste` (a decisão nestas férias; mora na pausa porque a tela de férias,
em `atendimentos`, não pode ler o `financeiro`, que já depende dela) e `contas.Psicologo.ferias_sem_ajuste`. Nenhum
cálculo muda: sem ajuste, `mensalidade()` já devolvia o combinado. Quem já foi ajustado chega ao template pela tag
`financeiro.templatetags.ajustes_de_ferias`, sem o `atendimentos` importar o `financeiro`. Marcar grava só o campo
(`update`), sem passar pelo `save` da pausa, cujas datas vão para o Google.

**Testes:** `atendimentos/tests/test_ferias_sem_ajuste.py` (sem decisão, marcar e desfazer, exceção que fica, conta,
Configurações, isolamento, valor intocado).

**Adendo (2026-12-18, revisa o item 3):** em produção, a Flávia marcou "sem ajuste" e a linha disse "10 com valor
ajustado; 1 paga o combinado". Eram ajustes já gravados (o "Ajustar todos" abre com todos marcados e grava o de
todos), e o item 3 os mantinha sem dar como desfazer de uma vez. Conflito mostrado com o item 3 e decidido por ela
("Sim, o recomendado"):
- **"Sem ajuste para todos" pergunta na hora** quando já há ajuste nas datas: "N pacientes já têm valor ajustado
  nestas férias. O que fazer com eles?", com **Desfazer os ajustes** (todos ficam no combinado) e **Manter os
  ajustes** (ficam como exceção). Sem ajuste gravado, o botão marca de primeira, como antes.
- Na linha "Mensalidade sem ajuste", com ajuste gravado, entra **"Desfazer os ajustes destas férias"**, com
  confirmação: os meses voltam ao combinado, e o que já foi pago fica onde está.
- Os ajustes "destas férias" são os de quem paga por mês, motivados por um período que cruza as datas delas
  (`financeiro.servicos.ajustes_das_ferias`), a mesma conta da linha. Desfazer passa por `desfazer_ajuste`, um a um.
  A ação mora no `financeiro` (`SemAjusteNasFerias`), porque apaga ajuste e o `atendimentos` não pode importá-lo.

## ADR-171 — Paleta Jacarandá: roxo florido, céu de fim de tarde, barra clara e estrelas de carta celeste (revisa a ADR-140 e a ADR-143)

**Status:** ✅ Aceita — 2026-12-20. Publicada em 2026-12-22, a pedido da Flávia (*"pode subir esse design na atualização"*), com o adendo
abaixo, que **revê os itens 2 e 5** (céu e estrelas).

**Pedido da Flávia:** *"ando achando os tons de roxo do polaris muito com cara de IA"*, ainda em roxo; e mais estrelas
no fundo, que *"nao podem parecer com desenho de ia"*.

**O diagnóstico (medido):** o acento #544CE8 tem croma 92 em LCh, no matiz 302: o mesmo território do índigo e do
violeta que as bibliotecas de interface trazem de fábrica. Tudo morava nesse matiz — texto (#15123F, croma 33), cinzas,
céu e dock —, com manchas de brilho violeta no céu (no Noturno, uma "aurora" embaixo) e brilho roxo em volta do botão.
As estrelas de oito pontas com miolo dourado lembravam o ícone ✨ de "IA", e os pontinhos se repetiam em blocos de
360px, o que dava cara de desenho.

**Como se chegou aqui (2026-12-20, numa página de comparação lado a lado):** primeiro Urze, Ameixa e Crepúsculo, de
pouco croma — *"meio feias, a tela parece tao cinzenta, meio sem vida"*; depois Jacarandá, Ipê-roxo e Lavanda viva;
o céu virou fim de tarde a pedido dela; a barra passou por "Entardecer" (do violeta ao rosa), recusada —
*"o rosa nao deveria entrar como cor principal na barra de ferramentas, o roxo tem que ser a cor principal"* (outra
plataforma usa degradê rosa) —, e por Violeta e Noite; ela escolheu a barra clara com os ícones em roxo e, entre as
duas finalistas lado a lado, **Jacarandá**.

**Decisões:**
1. **Acento Jacarandá** (revisa a ADR-140): `--tinta` **#8252C0** (LCh 45 · 66 · 310: um violeta mais vermelho e menos
   elétrico), hover #7446B2, escura #63399D, link #61359F. Os neutros ganham um fundo violeta leve (texto #271D33,
   suave #696374), para a tela não ficar cinza. Noturno: acento #C7A0F1 com texto escuro #1B1620.
2. **Céu de fim de tarde** (revisa o céu da ADR-143): violeta no alto (#D6BDEB), rosado no meio (#EECEE8) e pêssego
   leve embaixo (#FDE1DA), cheio até o fim como a ADR-143 pedia, só que não mais lavanda. Uma luz só, fraca, no alto;
   as manchas de brilho saíram. O Noturno vira uma **noite violeta** (#131122 → #2C1B32), sem a aurora embaixo.
3. **Barra clara de vidro:** fundo branco translúcido com desfoque, ícones em #63399D, item ativo cheio no acento com
   o ícone branco (no Noturno, vidro violeta com o ativo no lilás e ícone escuro). Variáveis novas: `--dock-ativo-texto`,
   `--dock-hover`, `--dock-hover-texto`. A estrela ativa do Painel no dock passou a usar a cor do ícone (era azul fixo).
4. **O botão principal perde o brilho roxo** (`--sombra-botao` neutra). A ADR-090 segue: brilho é resposta a gesto.
5. **Poeira de estrelas como carta celeste** (revisa o desenho da ADR-143): saem as estrelas de oito pontas; entram
   ~320 pontos de tamanhos e brilhos variados, em grupinhos e numa faixa diagonal mais cheia, e 16 estrelas mais
   fortes com halo mínimo. Duas máscaras fixas (`static/img/poeira-miuda.svg` e `poeira-forte.svg`, semente fixa, sem
   repetição visível em 1600px); a cor vem do tema (`--poeira-miuda`, `--poeira-forte`): no Claro, pontos de tinta e as
   fortes brancas, como as primeiras do entardecer; no Noturno, brancos frios e quentes. **Continua o resto da
   ADR-143:** não pisca, não se mexe, presa ao alto, atrás de tudo, some ao descer. A estrela da marca não mudou.
6. As telas de entrada (`entrar.css`, `entrada.css`) trocam o degradê índigo pelo violeta do dock antigo da paleta
   nova (#432C5E → #24163A), com um brilho menor na estrela.

**Medido (no `polaris.css`, não na proposta):** texto 16,0:1; suave 5,8:1; suave sobre o ponto mais escuro do céu
4,8:1; link 8,3:1; branco no botão 5,4:1 (6,4:1 sob o mouse); borda de campo 3,3:1 no cartão (2,3:1 direto no céu,
como a ADR-165 já aceitava para o campo branco); ícone do dock 6,2:1, ativo 5,4:1, ativo contra a barra 4,1:1;
"Desfazer" 10,0:1. Noturno: texto 13,7:1, suave 7,8:1, link 10,2:1, botão 8,2:1, borda de campo 4,0:1. ΔE entre os
estados da agenda (ADR-110), menor distância: 11,7 no Claro (a cadastrar × faltou) e 11,0 no Noturno (presente × outro
compromisso); "outro compromisso" virou cinza de verdade (#D8D6DC) para se separar da remarcada lilás (11,9). Traços
de frequência: 45,1 no Claro e 41,7 no Noturno.

**Adendo (2026-12-22), depois de ela ver rodando:**
- *"gostei mas me mostre uma versao um pouco mais estrelado no fundo, mas sem exagero"*: a poeira passou de ~320 para
  ~500 pontos miúdos e de 16 para 26 estrelas fortes. Ela recusou:
  *"parece sujeira na tela [...] estrelas roxas talvez nao sejam uma boa [...] voce so colocou pontos, talvez deve ser
  estrelas de oito pontas tambem, mas tem que ser bem pequenininha"*.
- **Estrelas, versão que vale** (revê o item 5): nenhum ponto escuro; tudo branco no Claro. Voltam as de **oito pontas**,
  agora 172, bem pequenas (7 a 23px de ponta a ponta, 110 delas com até 10px), espalhadas sem grade, as maiores com halo
  leve, sobre os ~500 pontinhos. Continuam paradas, no alto, sumindo ao descer.
- **Noturno mais limpo:** *"a versao noturna ficou com estrela até demais, ta meio bagunçado"*. Máscara própria
  (`poeira-noturna.svg`): 58 estrelinhas em vez de 172, de 5 a 14px, quase sem halo, e os pontinhos a 50%.
- **Céu mais fundo no alto** (revê o item 2): #C9A8E6 no lugar de #D6BDEB, para o branco das estrelas aparecer; o rosado
  e o pêssego embaixo não mudam. *"ok, ficou melhor mesmo"*.
- **Falha corrigida:** a medição acima tinha olhado o acento e o `--suave` só sobre cartão. Direto sobre o céu, a aba
  ativa dava 2,7:1, as outras abas, o "Consultor" e o resumo da agenda 2,9:1 e a marca do Painel 4,1:1 (no índigo já
  era 3,2:1 na aba). Nasce `--tinta-ceu` (#431F76; Noturno #E2C7FF), o roxo de texto sobre o céu, 5,2:1 já no
  céu mais fundo; o texto secundário sobre o céu usa `--suave-fundo`, que passou de #4A4454 para #393343 (5,1:1). Medido na tela, contra o ponto mais forte do céu, em Painel, Agenda, Seus
  horários, Pacientes, Prontuários, Financeiro, Documentos e Consultor, nos dois temas: nada abaixo de 4,5:1.

**Depois de publicar (2026-12-22):** os 58 prints do tutorial foram refeitos com a paleta nova. Refazendo, apareceu uma
falha: o campo em foco e a opção não escolhida pegavam a cor da página (`--bs-body-bg` do Bootstrap; antes lilás, agora
rosa). Passam a usar `--superficie`, como o campo parado. **Barra curta:** *"a barra de ferramentas ta muito longa, queria
que voltasse a ser curta"*: ela termina logo depois do último ícone, em vez de esticar até o pé da tela.

## ADR-172 — ALL-OS na barra do computador, com pop-up de apresentação (revisa a ADR-105 e a ADR-167)

**Status:** ✅ Aceita e publicada em 2026-12-24. **O texto do pop-up é provisório** (*"esse é só o texto inicial"*): ela troca
depois de conversar com o pessoal da Allos. Mora só em `templates/components/_all_os.html`.

**Pedido da Flávia:** dar destaque ao ALL-OS, *"um atrativo dentro do Polaris"*: *"na versão para computador, ela aparece
na barra de ferramentas"*; *"no celular ele vai aparecer no topo do painel"*; e *"quando você clica no ícone aparece um
pop-up. Esse pop-up ele explica para a pessoa o que é o OS, para que ele serve, por que ele é benéfico [...] E aí,
dentro desse pop-up, vai ter o link"*.

**Decisões:**
1. **Sexto item da barra, só no computador** (revisa a ADR-105, "cinco entradas, só do trabalho"): depois de um
   separador, porque leva a outro site e não a uma tela do Polaris. No celular a barra segue com cinco.
2. **O botão do topo do Painel fica só no celular** (revisa a ADR-167, que o mantinha nos dois).
3. **O clique sempre abre o pop-up** (`components/_all_os.html`), e só o botão de dentro leva ao site, em outra aba. Sem
   JavaScript, o link vai direto.
4. **O ALL-OS é um site à parte**, da Associação Allos, com conta própria. Nada passa do Polaris para lá.
5. **O texto não promete** melhora de paciente (a evidência sobre prática deliberada ainda é preliminar) nem conta incluída.

**Em aberto:** quem assina o Polaris ganhar conta no ALL-OS. É vontade dela e depende dos criadores do ALL-OS (criar a
conta a pedido, custo por conta, o que acontece no cancelamento). Se dados da psicóloga passarem para lá, a política de
privacidade muda na mesma entrega (ADR-159).

## Impeditivos

| # | Impeditivo | Situação |
|---|---|---|
| I-01 | RLS + connection pooling do Neon: a variável de sessão do tenant precisa ser setada por request e **limpa** ao devolver a conexão ao pool, sob risco de uma request herdar o tenant da anterior. Exige prova de conceito antes de virar fundação. | ✅ **Resolvido e testado** (ADR-045): `set_config(is_local)` morre com a transação. |
| I-04 | **O disco do Render é efêmero.** O `MEDIA_ROOT` é apagado a cada deploy — fato documentado no `hamilton-api`, que por isso guarda o PDF assinado em bytes no Postgres. Afeta **tudo** que planejamos armazenar: áudio dos relatos, PDFs de prontuário, comprovantes de despesa, contratos. Exige decisão de armazenamento (bytes no Postgres vs. object storage) **antes** da primeira linha de código. | ✅ Resolvido por ADR-019 (armazenamento misto). |
| I-05 | **Lembrete por canal externo exige agendador, e agendador custa.** O Render não tem instância gratuita para cron job (mín. ~US$ 1/mês) nem para background worker (~US$ 7/mês). Lembrete só in-app dispensa agendador por completo. | ✅ Eliminado do MVP por ADR-018 (só in-app e Google Agenda). |
| I-07 | **`BYPASSRLS` no papel dono do Neon** torna a policy decorativa, sem erro nenhum. Resolvido pela ADR-045; fica registrado porque é armadilha silenciosa que pode voltar se alguém trocar o papel de conexão. | ✅ Resolvido, com teste que falha se voltar |
| I-06 | **Cartão de crédito no Asaas só emite `PAYMENT_RECEIVED` 32 dias após `PAYMENT_CONFIRMED`.** Liberar acesso apenas em `RECEIVED` deixaria todo assinante de cartão bloqueado por um mês depois de pagar. O acesso tem de ser liberado em `CONFIRMED`. | 🔴 Armadilha conhecida |
| I-03 | **Receita Saúde não tem API pública.** A escrituração entra por importação manual de CSV no e-CAC, feita pelo psicólogo. Dependência externa fora do nosso controle: se a Receita mudar o layout, a feature quebra sem aviso. | 🟡 Mitigável (validar layout a cada ano-calendário) |
| I-02 | `gh` CLI não autenticado na máquina. | 🟡 **Voltou, em parte — rodada 80.** O repositório mudou de dono: o `origin` agora é `github.com/flaviagmpsi/clinico-individual`, que é também o endereço de onde o Render faz o deploy automático. O GitHub avisou do movimento num push (`remote: This repository moved`) e estava redirecionando por cortesia — o que funciona, mas pode deixar de valer. **`git push` funciona** (credencial no gerenciador do Windows); **`gh` não está autenticado** (`gh auth status`: "not logged into any GitHub hosts"), então nada de PR, issue ou chamada de API por ele até alguém rodar `gh auth login`. |
