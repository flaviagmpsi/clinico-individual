# NFS-e — Nota fiscal de serviço (handoff)

> **Status:** fatia adiada do **E9** (financeiro PJ). A **calculadora de Fator R / pró-labore** foi feita; a emissão
> e o registro de nota fiscal **não**. Esta parte fica com o **Paulo**.
> **Decisão (Flávia, 2026-12-01):** tudo que envolve a API de nota fiscal sai do escopo atual e vira trabalho próprio.
> Este documento reúne as **demandas** (o que construir) e as **perguntas** (o que decidir antes) para quando for a vez.

## Contexto e fronteira

- **O que o produto é (ADR-094, E9):** o Polaris é ferramenta de **receita + inteligência** — ele sabe o faturamento,
  orienta pró-labore/Fator R e lembra de obrigações. **Não** vira sistema contábil nem substitui o contador.
- **Só PJ:** nota de serviço é do regime **Pessoa Jurídica** (`Psicologo.regime == PJ`, `emite_nota`). Psicólogo PF
  não emite NFS-e (recibo + Carnê-Leão / Receita Saúde é outra coisa, ADR-030).
- **Emissor Nacional:** desde **01/11/2026** o Simples Nacional deve emitir NFS-e pelo **padrão nacional único**
  (Emissor Nacional / API nacional), não mais só pelo sistema de cada município. É o alvo da emissão automática.
- **Revê a ADR-013** (que deixou "NFS-e por API" fora do MVP) → ao construir, abrir **ADR nova** registrando a virada.

## Demandas (User Stories)

### Fatia 1 — MVP: lembrar + registrar (sem tocar na API)
- **US-NF-1 (Back/Front):** Como psicólogo PJ, quero **ser lembrado de emitir a NFS-e** (por competência mensal, ou por
  pagamento recebido), para não perder prazo nem esquecer. Reaproveitar o canal de lembrete (in-app e/ou WhatsApp ao
  próprio psicólogo, ADR-144) e as pendências do painel.
- **US-NF-2 (BD/Back/Front):** Como psicólogo PJ, quero **registrar no Polaris uma nota que emiti por fora** (número,
  data, valor, município, arquivo/PDF opcional), para ter o controle da emissão junto do financeiro e conciliar com o
  pagamento de origem.
- **US-NF-3 (Front):** Como psicólogo PJ, quero **ver quais pagamentos ainda não têm nota**, para fechar o mês.

### Fatia 2 — Emissão automática (API Emissor Nacional)
- **US-NF-4 (Back/BD):** Como psicólogo PJ, quero **emitir a NFS-e direto do Polaris**, via Emissor Nacional, usando
  meu **certificado digital e-CNPJ**, sem ir ao portal.
- **US-NF-5 (Back):** Como psicólogo PJ, quero que o Polaris **guarde o número/chave e o PDF** da nota emitida e os ligue
  ao pagamento, automaticamente.
- **US-NF-6 (Back/Front):** Como psicólogo PJ, quero **cancelar ou corrigir** uma nota emitida por engano, dentro do
  prazo legal, pelo Polaris.

## Perguntas a resolver antes (backlog de decisão)

### Certificado digital e segurança (o nó principal)
1. **Guarda do e-CNPJ:** a emissão automática exige o **certificado digital** (A1 em arquivo, ou A3 em token/nuvem). O
   A1 é um arquivo `.pfx` + senha — **credencial que assina em nome do psicólogo**. Onde guardar? Encriptado em repouso
   (qual mecanismo — KMS, Fernet com chave no Environment)? Quem/qual papel acessa? Isso é mais sensível que o refresh
   token do Google (ligar isso ao [[E8]] e à pendência de encriptar credenciais).
2. **A1 vs A3:** suportar só A1 (arquivo, viável no servidor) na v1? A3 (token físico) praticamente inviabiliza
   emissão server-side — provavelmente fora.
3. **Validade/renovação:** certificado expira (1 ano, A1). Como avisar e reconduzir sem quebrar a emissão?

### API e abrangência
4. **Spec da API nacional:** confirmar o endpoint/credenciais do **Emissor Nacional** (NFS-e nacional — Receita/Sebrae):
   autenticação (certificado? token derivado?), ambiente de homologação, limites, formato (JSON/XML do DPS/NFS-e).
5. **Municípios fora do padrão:** em 2026 ainda há município que não aderiu ao Emissor Nacional? Se sim, como degradar
   (cair no MVP "registrar por fora" para esses)?
6. **Código de serviço / ISS:** item da lista de serviços (psicologia), CNAE, alíquota de ISS por município, retenções.
   De onde vem (cadastro do psicólogo? município?).

### Dados, LGPD e fluxo
7. **Tomador (paciente) na nota:** a NFS-e identifica o **tomador** — nome e CPF do paciente vão a um documento fiscal
   público/governamental. Quanto é obrigatório? Consentimento? Isso contraria/estende a ADR-039 (o sistema não fala com
   o paciente, mas aqui o dado dele sai para a prefeitura/Receita). Abrir decisão específica.
8. **Gatilho e competência:** uma nota por **sessão**? Por **pagamento recebido**? Por **mês** (uma nota mensal por
   paciente)? Mapear para `financeiro.Pagamento` / mensalidade. Regime de caixa vs competência.
9. **Conciliação:** modelo `NotaFiscal` (número, chave, data, valor, município, tomador, status, arquivo, pagamento FK).
   Como lidar com valor parcial, estorno, nota cancelada?

### Produto / faseamento
10. **MVP primeiro?** Confirmar: fatia 1 (lembrar + registrar, sem API) entra antes, e a emissão automática (fatia 2)
    depois — ou pula direto pra automática? O faseamento muda o certificado entrar agora ou não.
11. **Obrigatoriedade/prazo:** com a obrigatoriedade do Emissor Nacional já valendo (01/11/2026), qual a urgência real
    para a base de usuários PJ? Isso prioriza fatia 1 vs 2.

## O que já existe no código (pontos de partida)
- `contas.Psicologo`: `regime` (PF/PJ), `cnpj`, `emite_nota`, histórico `MudancaDeRegime` / `regime_em(dia)`.
- `financeiro`: `Pagamento`, `fluxo_de_caixa`, receitas recebidas por mês (o faturamento já está medido — base do RBT12
  usado pela calculadora de Fator R feita no E9).
- Lembretes: `lembretes` (WhatsApp ao psicólogo) + pendências do painel (`indicadores`) para o "lembrar de emitir".
