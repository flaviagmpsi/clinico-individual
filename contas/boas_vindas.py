"""O tour de boas-vindas (ADR-138): aparece sozinho uma vez, no primeiro painel depois do cadastro, e pode ser
revisto em Configurações › Rever o tutorial.

Os passos moram aqui, e não no template, para serem fáceis de reordenar e testar. Cada passo mostra um **screenshot
real** do Polaris (tema Claro, conta fictícia de `semear_tour`), em dois recortes — computador e celular — servidos
conforme a largura da tela. Por cima do print vai a etiqueta "Exemplo com dados fictícios"; embaixo, um balão
opcional (`legenda`), o título, o texto e, quando o passo explica várias coisas, uma lista (`itens`). O texto e a
ordem são deste arquivo; as imagens, de `static/img/tour/<chave>-<computador|celular>.png`, regeneradas pelo comando
`gerar_prints_tour` (E4), que tem uma entrada por chave. O passo de fecho (`comecar`) é só texto, com ilustração.

Os passos se agrupam em **capítulos** — um por aba do menu, na ordem em que a Flávia descreveu o tour (2026-12-12).
O tour mostra os capítulos no alto e deixa pular de um para outro: são 30 passos, e quem já conhece uma aba vai
direto para a seguinte.

Para trocar um print: rode `python manage.py gerar_prints_tour [chave ...]` (sobe o app, loga na conta do tour,
fotografa e recorta cada tela). Para mexer no texto sem recapturar: edite aqui.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Passo:
    chave: str          # identifica o passo; também o nome do arquivo de imagem (static/img/tour/<chave>-*.png)
    capitulo: str       # a aba de que o passo fala; vazio no passo de fecho, que não é capítulo
    icone: str          # Bootstrap Icons — usado no passo de fecho (sem screenshot)
    titulo: str
    texto: str
    itens: tuple[str, ...] = ()  # quando o passo explica várias coisas da mesma tela, uma por linha
    tem_imagem: bool = True   # False no passo de fecho (comecar): mostra a ilustração do ícone
    legenda: str = ""         # o balão sobre o print; vazio = sem balão


# 2026-12-12: o tour foi refeito do zero, a pedido da Flávia — de 6 passos de apresentação para um passeio por
# cada aba, com cada função mostrada na tela de verdade. O de 2026-12-02 tinha caído de 13 para 6 porque, numa
# primeira visita, a pessoa pulava tudo; os capítulos (pular para a aba seguinte) respondem a isso sem cortar conteúdo.
PASSOS: tuple[Passo, ...] = (
    # --- Painel ---------------------------------------------------------------------------------------------------
    Passo("painel", "Painel", "bi-stars", "Boas-vindas ao Polaris",
          "O painel é a primeira tela de todo dia. Ele responde “o que eu faço agora?” sem você precisar procurar: "
          "o dia de hoje, o que ficou pendente e como vai o mês, numa tela só, e cada parte leva direto para onde se "
          "resolve. Vamos ver cada parte, e depois cada aba do menu. Os pacientes, valores e datas do tutorial são "
          "todos fictícios."),
    Passo("painel-hoje", "Painel", "bi-calendar-day", "A agenda de hoje",
          "Só as pessoas que você atende hoje, na ordem do dia, para enxergar o dia de relance. Cada linha mostra a "
          "situação da sessão e o que fazer: “Cadastrar sessão” quando ela acontece, “Corrigir” se precisar mudar. "
          "Para ver a semana ou o mês, abra a aba Agenda pelo “ver a agenda”.",
          legenda="Por sigilo, os nomes chegam embaçados: o olho ao lado do título mostra."),
    Passo("painel-pendencias", "Painel", "bi-list-check", "Pendências",
          "O que ficou por fazer aparece agrupado por tipo, com quantos são. Clique numa linha para ver um por um: "
          "cada item abre direto onde se resolve, e some da lista quando é resolvido.",
          itens=(
              "Sessão a cadastrar: uma sessão prevista já passou e você ainda não disse como foi.",
              "Prontuário para escrever: a sessão aconteceu e o registro dela ainda não foi feito.",
              "Pagamento a receber: a cobrança está aberta e ainda dentro do prazo.",
              "Pagamento atrasado: passou do vencimento sem pagamento. Vem em vermelho, para não passar despercebido.",
              "Recibo a emitir: o pagamento entrou, mas o recibo do Receita Saúde ainda não foi emitido. Depois de "
              "emitir lá, marque aqui: um por um ou todos de uma vez.",
              "Ganho a receber: um trabalho fora da clínica (supervisão, aula, palestra) que ainda não foi pago.",
          )),
    Passo("painel-mes", "Painel", "bi-graph-up", "O mês num relance",
          "Embaixo da agenda de hoje: quantas sessões você já fez no mês e quantas ainda estão previstas, e a receita "
          "do mês: o que já entrou em destaque, e quanto está a receber do total do mês.",
          legenda="O valor também chega escondido: clique no olho para ver."),
    Passo("painel-estatisticas", "Painel", "bi-pie-chart", "Como a clínica funcionou",
          "No fim do painel, os números do mês ou do ano: a presença dos pacientes (quem veio, quem faltou sem "
          "avisar, quem cancelou) e quantos atendimentos estão em curso, por frequência. As setas trocam o período, "
          "e “Relatório do período” monta um relatório para guardar ou imprimir."),

    # --- Pacientes ------------------------------------------------------------------------------------------------
    Passo("pacientes", "Pacientes", "bi-people", "Seus pacientes",
          "Na aba Pacientes, cada cartão é uma pessoa em atendimento: o dia e o horário fixos, a frequência, a "
          "situação do pagamento, se é presencial ou online e a presença do mês (ou desde o início, no botão acima "
          "dos cartões). Quem tem pagamento atrasado aparece em vermelho, e quem vence nos próximos dias, em "
          "amarelo. A busca encontra por nome, CPF ou e-mail, e quem teve alta ou desistiu fica em Encerrados. "
          "Embaixo da lista, a presença de todos no período."),
    Passo("pacientes-novo", "Pacientes", "bi-person-plus", "Cadastrar um paciente",
          "“Cadastrar paciente” abre o cadastro por cima da lista, sem trocar de tela. Só o nome é obrigatório: o "
          "resto você completa quando quiser.",
          itens=(
              "Horário de atendimento: toda semana, a cada duas semanas ou sem horário fixo. É ele que põe a pessoa "
              "na agenda, e o Polaris mostra os seus horários livres para escolher com um clique.",
              "Cobrança: por sessão ou por mês, com o valor e o vencimento. Pode ser combinada depois.",
          )),
    Passo("pacientes-link", "Pacientes", "bi-link-45deg", "Link de cadastro",
          "Prefere que a pessoa preencha os próprios dados? Gere e envie o link. Quando a resposta chegar, ela "
          "espera em Aguardando até você revisar e completar a cobrança e a modalidade; os que viraram cadastro e "
          "os que venceram ficam nas outras abas. Cada link vale 7 dias e serve uma vez só, e quem preenche não vê "
          "nada além do próprio formulário."),
    Passo("ficha", "Pacientes", "bi-person-vcard", "A ficha de cada paciente",
          "Clicando no cartão, abre a ficha. Em Cadastro ficam os dados pessoais e o atendimento: a cobrança "
          "combinada, a frequência e quem paga, cada um com o link para mudar. As abas do alto levam à anamnese, ao "
          "prontuário e aos documentos dessa pessoa. No fim da ficha, “Encerrar cadastro” arquiva o cadastro "
          "(guarda tudo e tira das listas) ou o exclui de vez, quando não há registro que precise ser guardado."),
    Passo("ficha-frequencia", "Pacientes", "bi-activity", "Frequência e situação financeira",
          "Ao lado do cadastro, a frequência do mês ou desde o início (presentes, faltas, canceladas e remarcadas, "
          "com a porcentagem de presença) e a situação financeira: o que está atrasado aparece em vermelho, com os "
          "dias de atraso. Embaixo, os lembretes por WhatsApp dessa pessoa e o histórico de quem viu e alterou a "
          "ficha."),
    Passo("ficha-anamnese", "Pacientes", "bi-clipboard2-pulse", "Anamnese",
          "Opcional: use se fizer parte do seu jeito de trabalhar. Os temas já vêm prontos (queixa principal, história "
          "da queixa, tratamentos anteriores e outros); você preenche só os que fizerem sentido e volta quando quiser. "
          "Passando o mouse por um tema, aparecem as setas para mudar a ordem e o arquivar; dá também para criar os "
          "seus. É registro seu: não entra no prontuário que se entrega à pessoa atendida."),
    Passo("ficha-prontuario", "Pacientes", "bi-journal-text", "O prontuário",
          "Todas as sessões realizadas dessa pessoa, da mais recente para a mais antiga, com a situação do registro "
          "de cada uma: não escrito, rascunho ou confirmado. Clique numa sessão para escrever ou reler."),
    Passo("ficha-documentos", "Pacientes", "bi-file-earmark-text", "Documentos",
          "Aqui você produz declaração, relatório e os outros documentos, com o modelo já preenchido com a "
          "identificação da pessoa, e guarda o que foi feito fora do sistema, como o contrato assinado. O "
          "prontuário psicológico completo, no padrão da Res. CFP 001/2009, também sai daqui, montado com os registros "
          "de cada sessão."),

    # --- Agenda ---------------------------------------------------------------------------------------------------
    Passo("agenda", "Agenda", "bi-calendar-week", "A agenda",
          "A aba Agenda mostra as suas sessões em calendário. Escolha Dia, Próximos (de hoje em diante), Semana ou "
          "Mês, e filtre por situação. Cada cor é uma situação (prevista, pendente, presente, faltou, remarcada, "
          "cancelada), e os seus horários livres que ainda estão vagos aparecem como livre; a legenda mostra só as que "
          "estão na tela. "
          "Clique numa sessão para registrar como foi.",
          legenda="“Cadastrar sessão avulsa” é para a sessão fora do horário fixo."),
    Passo("agenda-mes", "Agenda", "bi-calendar3", "O mês inteiro",
          "Na visão Mês, o mês de uma vez, com as férias marcadas. O dia com muitas sessões mostra as primeiras e um "
          "“+3” para abrir o resto."),
    Passo("agenda-estatisticas", "Agenda", "bi-bar-chart", "Como a sua agenda funcionou",
          "Embaixo do calendário: as horas que você trabalhou no período (contando o que é fora da clínica), o "
          "horário e o dia em que mais atende, e as sessões por horário e por dia da semana. Bom para enxergar onde a "
          "agenda aperta e onde sobra espaço."),
    Passo("agenda-horarios", "Agenda", "bi-clock", "Seus horários",
          "A sua semana-tipo, dia por dia: os pacientes de horário fixo, o trabalho fora da clínica, os compromissos "
          "pessoais e os horários livres, cada um com a sua cor. Em “+ Adicionar” você diz quando pode receber "
          "paciente novo (horário livre) ou registra um compromisso; clique num horário livre para mudá-lo. Em Mapa, "
          "a mesma semana em blocos, hora por hora. Não é preciso apagar um horário livre ao marcar alguém, e marcar "
          "fora dele continua possível: só aparece um aviso.",
          itens=(
              "Trabalho fora da clínica: supervisão, aula, trabalho em ONG. Ocupa a agenda e conta nas suas horas, "
              "sem virar sessão nem cobrança.",
              "Pessoal: o médico, a academia. Só ocupa o horário e não conta nas horas.",
          )),
    Passo("agenda-ferias", "Agenda", "bi-sun", "Férias e folgas",
          "Cadastre os dias em que você não vai atender. Neles a agenda fica limpa, os pacientes não recebem "
          "lembrete e nenhuma sessão fica a cadastrar; no dia seguinte ao último, tudo volta sozinho. A cobrança não "
          "muda sozinha: para quem paga por mês, “ajustar nas férias” troca o valor só daquele período, e “Ajustar "
          "todos” faz isso para todos de uma vez, com o valor sugerido de cada um já preenchido."),
    Passo("agenda-google", "Agenda", "bi-google", "Google Agenda",
          "Se você usa o Google Agenda no celular, conecte em Configurações › Google Agenda. As sessões futuras viram "
          "eventos num calendário só do Polaris, com o alarme do celular. Você escolhe o que vai no título do evento "
          "(primeiro nome, nome completo ou só “Sessão”). O Polaris não vê nem mexe na sua agenda pessoal, e o "
          "que você mudar direto no Google não volta para cá."),

    # --- Prontuários ----------------------------------------------------------------------------------------------
    Passo("prontuarios", "Prontuários", "bi-journal-text", "Prontuários",
          "A aba Prontuários reúne os registros de sessão que ainda faltam escrever, de todos os pacientes: toda "
          "sessão realizada precisa de um registro confirmado. Escolha no seletor para ver todas as sessões de uma "
          "pessoa. O prontuário geral, o que se entrega à pessoa atendida, é montado com esses registros e fica na "
          "aba Documentos da ficha."),
    Passo("prontuario-ia", "Prontuários", "bi-mic", "Escrever com apoio de IA",
          "Ao abrir uma sessão, grave um áudio contando como foi ou escreva do seu jeito, passando por quatro "
          "pontos: o tema, o que você fez, como a pessoa respondeu e o que ficou combinado. O áudio é transcrito e "
          "descartado na hora, e os nomes que o sistema conhece são trocados antes de o texto sair. Escrever à mão "
          "continua valendo.",
          legenda="A escrita assistida vem desligada: ligue em Configurações."),
    Passo("prontuario-gerado", "Prontuários", "bi-stars", "O registro na linguagem do prontuário",
          "Em “Gerar o registro”, a IA transforma o seu relato numa síntese alinhada às orientações do CFP: sem nomes, "
          "datas nem lugares, sem recontar a história nem citar falas, e com o nome técnico do que você fez. Embaixo, "
          "ela mostra o que mudou do seu relato, para você conferir. O texto é rascunho: só vira prontuário quando "
          "você revisa e salva.",
          legenda="O relato e o registro deste exemplo são fictícios."),
    Passo("prontuario-guia", "Prontuários", "bi-book", "Como escrever o registro",
          "A linha “Como escrever o registro desta sessão” abre um guia: o que contar em cada um dos quatro pontos, "
          "com exemplos lado a lado de como se costuma falar e de como fica no prontuário, e os procedimentos que "
          "você pode nomear. Serve para quem escreve à mão e para quem quer conferir o texto da IA."),

    # --- Financeiro -----------------------------------------------------------------------------------------------
    Passo("financeiro", "Financeiro", "bi-cash-stack", "Receitas",
          "A aba Financeiro abre nas receitas do mês: quanto já foi recebido e quanto está a receber do total do mês. "
          "As cobranças nascem sozinhas do que foi combinado com cada paciente: por sessão (cada sessão realizada ou "
          "falta cobrada) ou por mês. O total também conta as sessões que ainda vão acontecer e os ganhos de fora da "
          "clínica, que ganham um cartão ao lado. As setas do alto trocam o mês."),
    Passo("financeiro-cobrancas", "Financeiro", "bi-receipt", "Cobranças do mês",
          "Cada cobrança numa linha, com quanto foi recebido do total dela. Os filtros do alto separam as "
          "atrasadas, as a receber e as pagas. A situação de cada uma:",
          itens=(
              "Pago: entrou tudo. A linha mostra a data e a forma de pagamento.",
              "A receber: a cobrança está aberta e o prazo ainda corre. Com “falta R$…”, uma parte já foi paga.",
              "Vence hoje: é o dia do vencimento da mensalidade e o pagamento ainda não entrou.",
              "Atrasado: passou do vencimento sem pagamento (a mensalidade no dia seguinte, a sessão três dias depois).",
              "Quitado à mão: o mês que você deu como quitado, quando o saldo não é dívida.",
          )),
    Passo("financeiro-pagamento", "Financeiro", "bi-wallet2", "Registrar um pagamento",
          "Em “registrar pagamento”, o valor já vem com o que falta. Pagando menos, o restante fica a receber. Escolha "
          "a forma e diga se já emitiu o recibo no Receita Saúde: se ainda não, ele vira lembrete no painel até você "
          "marcar."),
    Passo("financeiro-outros", "Financeiro", "bi-briefcase", "Outros ganhos",
          "O que você ganha fora dos pacientes particulares: supervisão, aula, palestra, ONG, salário. Pode ser de "
          "todo mês ou de uma vez só, e você diz se entra no carnê-leão. Marque “recebido” quando o dinheiro entrar: "
          "até lá, ele aparece nas pendências do painel."),
    Passo("financeiro-despesas", "Financeiro", "bi-arrow-up-circle", "Despesas",
          "Lance o que a clínica gasta, de todo mês (aluguel, internet, supervisão) ou de uma vez. A mensal é lançada "
          "uma vez só e se repete sozinha; marque como paga a cada mês. A categoria diz se a despesa entra no "
          "carnê-leão, e o cartão do alto soma quanto pode ser deduzido."),
    Passo("financeiro-fluxo", "Financeiro", "bi-arrow-left-right", "Fluxo de caixa",
          "Junta tudo: o recebido e o a receber (da clínica e de fora), as despesas pagas e a pagar, e o "
          "resultado do mês: em destaque o já realizado, e ao lado, menor, a previsão se tudo se cumprir. Embaixo, o "
          "resultado previsto mês a mês, "
          "para o mês ou para o ano."),

    # --- Fecho ----------------------------------------------------------------------------------------------------
    Passo("comecar", "", "bi-check2-circle", "Pronto",
          "É isso. Cada tela também tem textos de ajuda ao lado dos campos. Para rever este tutorial, ou só um "
          "capítulo dele: Configurações › Rever o tutorial. Um bom começo é fazer o primeiro cadastro de paciente.",
          tem_imagem=False),
)

