"""Como escrever o registro de cada sessão: o guia que a tela mostra (ADR-153).

O pedido da usuária: o psicólogo "pode nem saber como ele deve relatar o humor do paciente" — os quatro pontos
diziam **o que** contar, mas não **como**. Este módulo é o como: para cada ponto, o que contar, exemplos de antes e
depois, e o cuidado que mais se erra. Vale para quem escreve à mão e para quem usa a IA — é o mesmo registro.

De onde vem cada coisa, porque nem tudo aqui tem o mesmo peso:

- **O que é regra** vem da Res. CFP nº 001/2009 (Art. 1º, §1º; Art. 2º, III) e do Manual Orientativo do CFP (2025),
  págs. 17–19: a evolução é síntese datada do que **de fato** foi feito; transcrição não é evolução; hipótese,
  interpretação não compartilhada e análise específica de sintoma vão para o registro de uso exclusivo; linguagem
  formal e técnica, mas que um leigo entenda, numa mesma pessoa verbal do começo ao fim. Os textos são redação
  nossa: o Manual é obra protegida, e aqui ele é fonte, não trecho (mesma regra de `orientacoes.py`).
- **O que é apoio** — a lista de procedimentos por abordagem e o vocabulário para descrever como a pessoa
  estava — **não** vem do CFP: o Manual não traz lista de técnicas nem vocabulário de estado. Vem da literatura
  corrente de cada abordagem e da semiologia clínica, foi escolhido pelo que um leigo entende, e a tela diz que é
  sugestão. Conferido abordagem por abordagem em 2026-12-18, nos manuais e periódicos de cada uma (J. Beck e Knapp
  & Beck na TCC; Nota Técnica do CFP sobre TEA, de 2025, na ABA; ACBS na ACT; Linehan na DBT; Young na terapia do
  esquema; Laplanche e Pontalis e Etchegoyen na psicanálise; IAAP na analítica; Viktor Frankl Institut na
  logoterapia; Sluzki e Selvini Palazzoli na sistêmica; Montero na social crítica) e, para o estado, na semiologia de
  Dalgalarrondo. Os nomes seguem os usados na literatura brasileira. O exemplo da tela diz “questionamento
  reflexivo”, e não “socrático”, de propósito: é o termo geral que o prompt pede quando o relato não descreve a
  técnica de uma escola (`ia.py`).
- **Os exemplos** são inventados, sem pessoa real por trás.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Exemplo:
    relato: str        # como o psicólogo costuma falar logo depois da sessão
    registro: str      # como fica no prontuário


@dataclass(frozen=True)
class Ponto:
    titulo: str
    pergunta: str
    o_que_contar: tuple[str, ...]
    exemplos: tuple[Exemplo, ...]
    cuidado: str


PONTOS: tuple[Ponto, ...] = (
    Ponto(
        "Demanda e tema central",
        "Qual foi a queixa ativa, a situação-problema ou o tema trabalhado hoje?",
        (
            "O assunto que ocupou a sessão: o que a pessoa trouxe ou o que foi retomado de sessões anteriores.",
            "A situação no nível geral: o papel da pessoa (a parceira, a chefia, um familiar) e o tipo de "
            "situação. Sem nome, lugar, empresa ou data, e sem recontar a história: dia, motivo miúdo e "
            "sequência dos acontecimentos não entram.",
            "É o tema desta sessão. O motivo geral da terapia e os objetivos ficam na ficha do prontuário.",
        ),
        (
            Exemplo("Ela brigou com a namorada porque a namorada não quis sair no fim de semana.",
                    "Paciente relata desentendimento recente com a parceira afetiva."),
            Exemplo("O chefe dela, o Marcos, humilhou ela na frente de todo mundo na reunião da empresa.",
                    "Paciente relata situação de constrangimento vivida no ambiente de trabalho, envolvendo a "
                    "chefia."),
        ),
        "Generalize sem concluir. Um episódio continua sendo um episódio: escrever “conflitos recorrentes nas "
        "relações amorosas” a partir de uma briga transforma o relato num padrão, e isso já é interpretação.",
    ),
    Ponto(
        "Intervenções e procedimentos técnicos",
        "O que você fez na sessão: que técnicas, recursos ou orientações usou?",
        (
            "O que você fez, e não só o que a pessoa falou: a técnica, o recurso, a orientação dada.",
            "Pode contar do seu jeito (“fui perguntando o que ela pensou na hora”). O registro usa o nome técnico "
            "que descreve fielmente o que foi feito (“questionamento reflexivo”).",
            "Se aplicou um instrumento ou escala, diga qual. A folha de respostas não vai no prontuário: fica no "
            "registro de uso exclusivo.",
        ),
        (
            Exemplo("Fui perguntando o que ela pensou na hora e mostrei que ela tira conclusões muito rápido.",
                    "Realizado questionamento reflexivo acerca dos pensamentos presentes no momento do conflito, "
                    "com apontamento de conclusões tiradas de forma precipitada."),
            Exemplo("Expliquei como a ansiedade funciona no corpo e a gente treinou a respiração.",
                    "Realizada psicoeducação sobre as manifestações corporais da ansiedade e treino de respiração "
                    "diafragmática."),
        ),
        "Descreva o que foi feito, sem dizer que a técnica “pertence” a uma escola, a não ser que isso importe "
        "para quem vai ler. E só o que de fato aconteceu: técnica planejada e não aplicada não entra.",
    ),
    Ponto(
        "Evolução e resposta da pessoa atendida",
        "Como a pessoa chegou, como estava e como reagiu ao que foi trabalhado?",
        (
            "Descreva o que você viu, em vez de dar nome ao que viu: “mostrou-se chorosa ao falar do "
            "trabalho” diz mais e expõe menos do que “humor deprimido”.",
            "Diga de quem veio a informação: “relata” ou “refere” para o que a pessoa contou; “observou-se” "
            "ou “apresentou-se” para o que você notou.",
            "Como participou: se trouxe o tema por conta própria, se aderiu ao que foi proposto, se preferiu "
            "não falar de algum assunto, se houve mudança em relação às sessões anteriores.",
        ),
        (
            Exemplo("Ela chorou bastante, mas no final disse que entendeu e saiu mais calma.",
                    "Paciente mostrou-se chorosa durante parte da sessão. Ao final, relatou compreensão do que foi "
                    "discutido e apresentou-se mais tranquila."),
            Exemplo("Ele tava bem agitado, falando rápido, e disse que quase não dormiu a semana toda.",
                    "Paciente apresentou-se agitado, com fala acelerada. Relata dificuldade para dormir ao longo "
                    "da semana."),
        ),
        "Nomear sintoma ou fazer hipótese diagnóstica não é para o prontuário, que a pessoa pode pedir para ler: "
        "isso é do registro de uso exclusivo (Manual do CFP, 2025). Rótulos como “surtada”, “manipuladora” ou "
        "“histérica” nunca entram.",
    ),
    Ponto(
        "Encaminhamentos e próximos passos",
        "O que ficou combinado, houve intercorrência ou encaminhamento, e qual o plano para a próxima sessão?",
        (
            "Tarefa ou combinado para a semana; o que fica para a próxima sessão.",
            "Encaminhamento ou orientação para outro profissional ou serviço (médico, psiquiatra, rede), com o "
            "motivo.",
            "Intercorrência: atraso longo, interrupção, contato fora da sessão, situação de risco e o que você fez.",
        ),
        (
            Exemplo("Combinei dela anotar as brigas da semana. Falei pra ela voltar no psiquiatra porque ela parou "
                    "o remédio por conta própria.",
                    "Combinado o registro, ao longo da semana, das situações de conflito. Paciente relata "
                    "interrupção da medicação por conta própria; orientada a retomar o acompanhamento "
                    "psiquiátrico."),
        ),
        "Risco nunca se suaviza: pensamento de morte, autolesão ou violência entram com precisão, junto com a "
        "conduta adotada. Só escreva “sem intercorrências” se isso foi dito. Não mencionar não é negar.",
    ),
)

# --- como descrever o estado da pessoa -----------------------------------------------------------------------------
# Palavras que um leigo entende e que descrevem, em vez de diagnosticar. Organizadas pelo que se observa.
VOCABULARIO_DO_ESTADO: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Como chegou e se apresentou",
     ("pontual / atrasou-se", "cuidado pessoal preservado", "postura retraída / à vontade",
      "evitou contato visual / manteve contato visual")),
    ("Emoção que mostrou e que relatou",
     ("mostrou-se chorosa ao falar de…", "sorriu e manteve tom leve", "mostrou-se irritado ao abordar…",
      "relata sentir-se triste / ansiosa / sem ânimo em vários dias da semana", "oscilou entre… e…")),
    ("Fala e pensamento",
     ("discurso claro e organizado", "fala acelerada / lentificada", "respostas breves",
      "dificuldade para concluir as ideias", "retomou várias vezes o mesmo assunto")),
    ("Participação na sessão",
     ("trouxe o tema espontaneamente", "engajou-se na atividade proposta", "não quis falar sobre…", "mudou de assunto ao chegar em…",
      "longos períodos de silêncio", "relata ter realizado a tarefa combinada")),
    ("Corpo e rotina, conforme o relato",
     ("relata dificuldade para dormir", "relata alteração do apetite", "relata cansaço frequente")),
)

# --- procedimentos ------------------------------------------------------------------------------------------------
PROCEDIMENTOS_GERAIS: tuple[str, ...] = (
    "acolhimento e escuta qualificada", "psicoeducação", "orientação", "contrato terapêutico (combinados)",
    "avaliação de risco", "manejo de crise", "plano de segurança", "aplicação de instrumento ou escala",
    "devolutiva", "orientação a familiares ou responsáveis", "articulação com outros profissionais ou serviços",
    "encaminhamento",
)

# Chaves = códigos de `contas.abordagens.ABORDAGENS`. Abordagem sem lista aqui mostra só os gerais.
PROCEDIMENTOS_POR_ABORDAGEM: dict[str, tuple[str, ...]] = {
    "TCC": ("identificação de pensamentos automáticos", "reestruturação cognitiva", "registro de pensamentos",
            "experimento comportamental", "ativação comportamental", "exposição gradual",
            "treino de respiração ou relaxamento", "resolução de problemas", "questionamento socrático",
            "tarefa de casa"),
    "PSICOLOGIA_COGNITIVA": ("identificação de pensamentos automáticos", "reestruturação cognitiva",
                             "conceitualização cognitiva compartilhada", "registro de pensamentos"),
    "ANALISE_DO_COMPORTAMENTO": ("análise funcional", "automonitoramento", "modelagem",
                                 "treinamento de habilidades sociais", "reforçamento diferencial"),
    "ABA": ("análise funcional", "ensino por tentativas discretas", "ensino naturalístico", "modelagem",
            "registro de dados de comportamento", "treino parental (orientação aos pais)"),
    "ACT": ("desfusão cognitiva", "exercício de aceitação", "atenção ao momento presente",
            "clarificação de valores", "ação comprometida", "uso de metáfora ou exercício experiencial"),
    "DBT": ("análise em cadeia", "treino de habilidades de regulação emocional",
            "treino de tolerância ao mal-estar", "treino de efetividade interpessoal", "mindfulness",
            "validação", "cartão diário"),
    "TERAPIA_DO_ESQUEMA": ("identificação de esquemas e modos", "reparentalização limitada",
                           "trabalho com imagens mentais", "trabalho com cadeiras (diálogo entre modos)", "confrontação empática",
                           "cartão-lembrete"),
    "PSICANALISE": ("associação livre", "atenção flutuante", "assinalamento", "interpretação", "manejo da transferência",
                    "construção"),
    "PSICOLOGIA_ANALITICA": ("análise de sonhos", "amplificação", "imaginação ativa",
                             "recursos expressivos (desenho, pintura, caixa de areia)"),
    "PSICODRAMA": ("aquecimento", "dramatização", "inversão de papéis", "duplo", "espelho", "solilóquio",
                   "compartilhamento"),
    "GESTALT": ("ampliação da awareness", "experimento", "cadeira vazia", "foco no aqui e agora",
                "trabalho com o corpo e a respiração", "trabalho com polaridades"),
    "CENTRADA_NA_PESSOA": ("compreensão empática", "reflexo de sentimentos", "clarificação", "reformulação"),
    "HUMANISTA_EXISTENCIAL": ("escuta fenomenológica", "descrição da experiência vivida",
                              "clarificação de sentidos", "diálogo sobre escolhas e responsabilidade"),
    "FENOMENOLOGIA_EXISTENCIAL": ("escuta fenomenológica", "descrição da experiência vivida",
                                  "suspensão de pressupostos", "clarificação de sentidos"),
    "DASEINSANALISE": ("escuta fenomenológica", "descrição da experiência vivida",
                       "explicitação dos modos de ser no mundo"),
    "LOGOTERAPIA": ("diálogo socrático", "derreflexão", "intenção paradoxal", "modificação de atitudes"),
    "SISTEMICA": ("genograma", "perguntas circulares", "reenquadramento", "conotação positiva",
                  "prescrição de tarefa", "mapa de rede"),
    "PSICOLOGIA_SOCIAL_CRITICA": ("problematização das condições de vida", "análise do contexto social",
                                  "articulação com a rede comunitária", "fortalecimento comunitário",
                                  "conscientização"),
}


def procedimentos_para(abordagens: list[str] | None, rotulos: dict[str, str]) -> list[tuple[str, tuple[str, ...]]]:
    """Os grupos de procedimentos que a tela mostra: os gerais e os de cada abordagem que a pessoa marcou.

    Só os da própria abordagem — mostrar as dezoito listas seria um catálogo, não uma ajuda. Quem não marcou
    abordagem, ou marcou uma sem lista, vê os gerais.
    """
    grupos = [("Em qualquer abordagem", PROCEDIMENTOS_GERAIS)]
    for codigo in abordagens or []:
        if codigo in PROCEDIMENTOS_POR_ABORDAGEM:
            grupos.append((rotulos.get(codigo, codigo), PROCEDIMENTOS_POR_ABORDAGEM[codigo]))
    return grupos
