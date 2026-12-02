# Mapa do caso — especificação de comportamento (E11)

Dezembro de 2026. Base: ADR-148 em [complicacoes.md](complicacoes.md). Estado: **planejamento**, nada construído.

## De onde vem este documento

O Obsidian é a inspiração, não a fonte de código. Ele é código fechado e os Termos de Uso proíbem descompilar o
aplicativo. Este documento descreve **o que o Obsidian faz** para quem usa, lido na ajuda oficial (repositório
público `obsidianmd/obsidian-help`, que **não tem licença**: serve de referência, o texto não é copiado) e no formato
aberto JSON Canvas 1.0 (MIT). Cada recurso vem traduzido para o caso clínico e marcado:

- **v1**: entra na primeira versão.
- **depois**: faz sentido, mas espera o uso real pedir.
- **nunca**: contraria uma regra do Polaris.

Fontes principais: `obsidian.md/help/links`, `/embeds`, `/plugins/backlinks`, `/plugins/outgoing-links`, `/aliases`,
`/tags`, `/properties`, `/plugins/graph`, `/plugins/search`, `/plugins/canvas` e `jsoncanvas.org/spec/1.0/`.

## O que é, em uma frase

Um caderno de estudo de caso **por paciente**, só da psicóloga, em que cada nota pode apontar para outras notas e
para as sessões daquele paciente, e o sistema mostra, por código, o que aponta para onde e o que se repete.

## Regras que valem para tudo (ADR-148)

1. **Um paciente, um caderno.** Nenhuma ligação, busca, etiqueta ou grafo atravessa pacientes. **Única exceção:**
   no casal ou família, a nota de um participante pode ligar à nota de outro participante **do mesmo caso**. A lista
   do `[[` mostra essas notas com o nome da pessoa ao lado. Busca, etiquetas e grafo continuam por pessoa.
2. **Não é prontuário.** Não aparece no prontuário geral, na exportação do prontuário nem em documento emitido. O
   paciente não vê, e o Polaris não tem nenhuma tela voltada ao paciente (ADR-039).
3. **Sem IA.** Todo "padrão" é cálculo determinístico e mostra de onde veio.
4. **É registro documental** (Manual CFP 2025): sigilo, trilha de auditoria (`Auditado`), guarda de 5 anos, sai na
   exportação da conta como "Estudos de caso" e segue o ciclo de vida da conta (ADR-038).
5. **O texto do prontuário nunca é copiado para a nota.** A ligação para sessão mostra a data e abre a sessão.
6. **Arquivar, nunca apagar.** A nota arquivada some da tela e as ligações para ela ficam apagadas, como as de nota
   por criar, mas com o rótulo "arquivada" ao passar o mouse ou tocar. Ela segue na exportação e pode ser
   restaurada numa lista "Arquivadas" ao pé da aba. Restaurar religa tudo, porque as ligações são derivadas do texto.
   O título de uma nota arquivada continua reservado, para a ligação não apontar para outra nota por engano.
7. **Quem alimenta o caderno é só a psicóloga** (decisão de 2026-12-01). O Estudo de caso não lê prontuário,
   contrato nem documento, e nada dele aparece fora da própria aba. O único dado de fora que ele usa é a existência
   e a data das sessões cadastradas, para a ligação `[[Sessão]]`. O contrato terapêutico não menciona o caderno.

## Recursos

### 1. Ligação entre notas — `[[ ]]`

| Comportamento do Obsidian | No Polaris | Quando |
|---|---|---|
| `[[Nota]]` liga a outra nota | Igual. O nome é o **título** da nota, único por paciente, sem diferença entre maiúsculas e minúsculas | v1 |
| `[[Nota\|texto exibido]]` | Igual | v1 |
| Digitar `[[` abre uma lista que filtra enquanto se digita; Enter escolhe | Igual. A lista mostra **notas e sessões** do paciente, cada uma com o seu ícone | v1 |
| Selecionar um texto e digitar `[[` transforma o texto em ligação | Igual | v1 |
| Ligação para nota que não existe aparece **apagada**; clicar cria a nota | Igual. Clicar abre o painel de nota nova com o título já preenchido | v1 |
| Renomear uma nota atualiza todas as ligações para ela | Igual. Cada nota alterada passa pelo `save()`, nunca por `QuerySet.update()`, para a trilha de auditoria registrar | v1 |
| `[[Nota#Título]]` liga a uma seção | Útil em nota longa | depois |
| `[[Nota#^id]]` liga a um parágrafo | Exige id no texto, um conceito a mais | depois |
| Formato Markdown `[texto](Nota.md)` como alternativa | Uma sintaxe só, para não confundir | nunca |
| Nomes repetidos resolvidos pelo caminho da pasta | Não há pastas e o título é único por paciente, então o problema não existe | — |
| Caracteres proibidos no nome (`# \| ^ : [[ ]]`) | Igual: o título recusa esses caracteres, com o motivo dito na tela | v1 |

### 2. Ligação para sessão (do Polaris, não existe no Obsidian)

- No `[[`, a lista também traz as sessões **cadastradas** do paciente ("Sessão de 12/11/2026"). Sessão só prevista
  não aparece, porque ainda não aconteceu (ADR-060).
- O texto gravado é legível (`[[Sessão 12/11/2026]]`), e o vínculo guarda o id da `Consulta`. Assim, se houver duas
  sessões no mesmo dia, a ligação não fica ambígua.
- Clicar abre a sessão no painel lateral, como em qualquer lugar do Polaris (ADR-140). É a psicóloga indo até a
  sessão; o caderno não lê nem guarda nada dela além da data.
- ~~Na tela da sessão aparece "Citada em 3 notas de estudo"~~ — **retirado (2026-12-01):** o caderno não aparece fora
  da própria aba. A tela da sessão não sabe que o Estudo de caso existe.

### 3. "O que aponta para cá" (backlinks)

| Comportamento do Obsidian | No Polaris | Quando |
|---|---|---|
| Painel "Ligações de entrada": notas que têm ligação para esta, cada uma com o parágrafo em volta | Igual, ao pé da nota (no celular, numa seção recolhível) | v1 |
| "Menções sem ligação": notas onde o título aparece sem `[[ ]]`, com botão para virar ligação | Igual, dentro do mesmo paciente | v1 |
| Mostrar mais ou menos contexto, ordenar, filtrar | Ordena por data da nota; o resto espera o uso | depois |

### 4. Ligações de saída

- Lista do que esta nota aponta, separando as resolvidas e as **por criar** (apagadas). **v1**
- As "menções sem ligação" de saída (texto desta nota que bate com o título de outra) só depois.

### 5. Etiquetas — `#etiqueta`

| Comportamento do Obsidian | No Polaris | Quando |
|---|---|---|
| `#etiqueta` no texto; sem espaço; não pode ser só número; maiúsculas não importam | Igual, aceitando acento | v1 |
| Painel de etiquetas com a contagem de notas de cada uma, ordenado por nome ou frequência | Igual, por paciente. É o primeiro "padrão por código" | v1 |
| Clicar na etiqueta abre as notas que a têm | Igual | v1 |
| Etiqueta aninhada `#família/mãe` | Útil, mas espera o uso real | depois |
| — | **Linha do tempo da etiqueta**: em quais datas (pela sessão ligada, ou pela data da nota) ela aparece. Mostra o que se repete ao longo do tratamento | v1 |

### 6. Outros recursos de texto

| Comportamento do Obsidian | No Polaris | Quando |
|---|---|---|
| Markdown (negrito, listas, títulos, citação) | Igual. O HTML é gerado e **sanitizado no servidor**, porque nota é texto livre (risco de XSS) | v1 |
| Prévia ao passar o mouse na ligação | No computador; no celular, toque abre | depois |
| Transclusão `![[Nota]]` | Duplica conteúdo, e o caderno ainda é pequeno | depois |
| Apelidos (`aliases`) | Útil para quem chama a mãe de "D." numa nota e "mãe" noutra | depois |
| Propriedades (YAML) | Campo técnico demais para a psicóloga | nunca |
| Busca com operadores (`tag:`, `line:`, regex) | v1 é busca simples por palavra dentro do paciente | depois |
| Modelos de nota (`{{date}}`, `{{title}}`) | Vem com os modelos de quadro (conceituação cognitiva, 5Ps, ABC) | depois |
| Nota diária | O que organiza o tempo aqui é a sessão | nunca |
| Cofre em arquivos `.md` no disco | Tudo no Postgres com RLS (o disco do Render é efêmero, I-04) | nunca |

> **Revisto em 2026-12-02 (ADR-152).** Quadro e rede deixam de ser fases tardias: o quadro é a tela principal da
> aba, e há uma terceira vista, **Texto**, com o mesmo material em texto corrido. As três vistas são a mesma fonte
> (cartões, setas e áreas) mostrada de três jeitos. Os itens 7 e 8 abaixo valem com o que a seção 9 acrescenta.

### 7. Quadro do caso (Canvas) — próxima versão (era fase 2)

Do Obsidian, tal como o formato JSON Canvas descreve:
- **Cartões:** texto, nota do caderno, sessão e grupo com nome. Página web e mídia ficam para depois. No Polaris o
  cartão de texto tem **tipo** (ADR-152, item 4), e o grupo com nome é a **área**.
- **Uso:** duplo clique cria um cartão de texto. Para ligar, arrasta-se da borda de um cartão até outro; soltar no
  vazio cria um cartão novo.
- **Linhas:** direção (sem seta, uma seta ou duas), rótulo com duplo clique, cor.
- **Cores:** seis cores numeradas. No Polaris elas saem dos tokens do tema e são medidas antes de entrar (ADR-140).
- **Cartão vira nota:** um cartão de texto pode ser convertido em nota do caderno.
- **Exportação:** o quadro sai como `.canvas`, que abre no Obsidian.
- **Construção:** nós em DOM, linhas em SVG, zoom e arraste por transform no contêiner. Ponto de partida: o
  visualizador oficial do JSON Canvas (MIT). Nada vem do Advanced Canvas (GPL-3.0).

### 8. Rede (era "Grafo — fase 3") — próxima versão

- É a rede **local** do paciente: cartões e notas como pontos, setas e `[[ligações]]` como linhas. O que tem mais
  ligações vai para o centro e fica maior.
- Filtros: por tipo de cartão; esconder notas ainda não criadas e cartões soltos.
- **Rede atravessando pacientes: nunca.**
- Biblioteca: `Cytoscape.js` (MIT), servida do próprio domínio (ADR-152, item 9).

### 9. Texto — a terceira vista (ADR-152)

| Recurso | Como funciona | Quando |
|---|---|---|
| Seletor **Quadro · Rede · Texto** no alto da aba | Troca a vista sem perder nada: é o mesmo material | próxima versão |
| Quadro → Texto | Área vira título; cartão vira parágrafo, na ordem de leitura do quadro, com o tipo ao lado; seta vira "Sustenta → título do outro cartão" no fim do parágrafo | próxima versão |
| Escrever na vista Texto | Parágrafo novo é cartão novo, na área do título onde foi escrito; `[[` liga, como na nota | próxima versão |
| "Transformar em quadro" (texto corrido de fora) | Divide por parágrafo; título vira área; "Hipótese: …" ganha o tipo, o resto fica "Livre"; `[[ligação]]` vira seta. **Prévia antes de gravar** | próxima versão |
| Texto fluente redigido pelo sistema | Exige IA; a IA está fora (ADR-148, item 2) | nunca, enquanto a ADR-148 valer |
| No celular | Abre na vista Texto; Quadro e Rede para olhar, mover e dar zoom (ADR-152, item 11) | próxima versão |
| Baixar para a supervisão | Vista Texto em PDF/DOCX, só para a psicóloga, com as **iniciais** do paciente por padrão (item 12) | próxima versão |
| Cartão que cresce | "Abrir texto longo" transforma o cartão em nota, sem trocar de lugar no quadro; a gaveta lista as que cresceram (item 13) | próxima versão |

## Arquitetura proposta

- **App novo `estudos`.** Depende de `core`, `pacientes` e `atendimentos` (de `atendimentos`, só a data e o id da
  `Consulta`; nunca de `prontuarios` nem de `documentos`). Ninguém depende dele, exceto a exportação da conta
  (`assinaturas`), que recebe as notas por encaixe, sem ler o conteúdo.
- **`NotaDeEstudo(Auditado, TenantOwnedModel)`:** paciente, título (único por paciente, sem diferenciar maiúsculas,
  contando as arquivadas), texto em Markdown, `arquivada_em` (vazio = ativa), criada e alterada em.
  `auditoria_titular()` devolve o paciente. Não há caminho de exclusão na v1.
- **`Ligacao`:** tabela **derivada**, refeita a cada vez que a nota é salva. Guarda origem, destino (nota **ou**
  consulta **ou** título ainda sem nota), texto exibido e o trecho em volta. Funciona como o índice que o Obsidian
  mantém em memória: deixa backlinks, notas por criar e grafo em consulta simples.
- **`Etiqueta` por nota:** também derivada do texto.
- **Leitura do texto:** um analisador próprio e pequeno, para `[[...]]`, `[[...|...]]` e `#etiqueta`, que ignora
  blocos de código. Os testes dele são a especificação deste documento.
- **Editor:** CodeMirror 6, o mesmo editor por dentro do Obsidian (MIT), compilado uma vez num arquivo estático do
  próprio Polaris. Não vem de CDN, porque a tela tem conteúdo clínico. Sem JavaScript, a nota continua editável num
  campo de texto comum.
- **Tela:** nova aba "Estudo de caso" na ficha do paciente, com o selo "Só você vê · não entra no prontuário".
  Nota abre e salva no painel lateral, com aviso e Desfazer (ADR-140).
