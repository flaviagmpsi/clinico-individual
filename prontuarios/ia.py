"""A IA que ajuda a escrever o registro de sessão (ADR-111).

O caminho é: o psicólogo grava **um áudio** (ou escreve) respondendo a quatro pontos; o áudio é transcrito; a
transcrição é **anonimizada por código**; e só então ela vai para o modelo, que devolve o corpo do registro de
evolução no padrão do CFP. O texto volta como **rascunho editável** — quem assina o prontuário é o psicólogo, e
nada é confirmado sem ele ler.

Baseado no `prontuario-exyo`, de Arthur Pinho (github.com/arthurbpinho/prontuario-exyo), usado com autorização.
Três coisas mudaram em relação ao original, e cada uma por um motivo:

1. **São quatro pontos, não cinco.** O quinto do original — hipóteses e notas de supervisão — virou instrução do
   que **não** dizer. Hipótese não compartilhada e contratransferência não entram em prontuário (Res. CFP 01/2009,
   e Manual Orientativo, pág. 18): são registro privativo, que o Hamilton ainda não tem (P-84). Enquanto não
   tiver, o caminho certo é não coletá-las, e não coletá-las e guardá-las no lugar errado.
2. **A IA não escreve identificação.** O original abria o documento com um bloco de identificação gerado pelo
   modelo. Aqui ela escreve só o corpo: nome, nascimento, CPF, CRP, data e assinatura já são montados **por
   código**, a partir do banco, em `documentos/prontuario.html`. Dado de identificação não passa por modelo de
   linguagem nenhum — e o que não é enviado não pode ser vazado nem inventado.
3. **A transcrição é anonimizada antes da síntese.** O sistema sabe como o paciente se chama, então troca o nome
   por "a paciente" sem depender de o modelo lembrar de fazê-lo. A instrução no prompt continua, como segunda
   camada, para o apelido ou o nome de terceiro que o sistema não conhece.

⚠️ **O áudio cru vai para a API da OpenAI para ser transcrito.** Se o psicólogo escorregar e falar um nome, a
anonimização daqui protege a síntese e o documento final, não a transcrição. Isso é consequência de usar a API em
vez de um modelo local, foi decidido com o custo em vista, e precisa estar dito no aviso de privacidade.
"""

import json
import logging
import re
import unicodedata
from dataclasses import dataclass

from django.conf import settings

from prontuarios import guia

logger = logging.getLogger(__name__)

# --- o que se pede ao psicólogo ---------------------------------------------------------------------------------
# Quatro pontos, um áudio só. O texto mora em `guia.py`, junto com o como-dizer de cada ponto (ADR-153); aqui fica
# só o par (título, pergunta), que é o que a tela de gravação lista e o que o prompt espera encontrar no relato.
PONTOS: tuple[tuple[str, str], ...] = tuple((ponto.titulo, ponto.pergunta) for ponto in guia.PONTOS)

# As quatro partes em que a IA separa o relato, na ordem em que o registro é montado. A chave é a do JSON.
PARTES: tuple[tuple[str, str], ...] = tuple(
    zip(("tema", "intervencoes", "resposta", "continuidade"), (titulo for titulo, _ in PONTOS)))

AVISO_DE_SIGILO = (
    "Evite citar nomes do paciente e de terceiros (diga, por exemplo, “minha paciente”), evite hipóteses e "
    "opiniões próprias — essas são para a supervisão — e cite apenas o estritamente necessário para o caso."
)

# --- o prompt ----------------------------------------------------------------------------------------------------
# ADR-153. Cada regra abaixo tem um porquê nas fontes ou num erro visto em teste — está anotado na ADR, e os
# testes de `PromptDoSistema` travam as frases que, se sumirem, produzem documento errado sem ninguém perceber.
PROMPT_DO_SISTEMA = """Você é um especialista sênior em Psicologia Clínica e nas normas documentais do Conselho \
Federal de Psicologia do Brasil (CFP): a Resolução CFP nº 01/2009, a Resolução CFP nº 06/2019, o Código de Ética \
Profissional do Psicólogo e o Manual Orientativo de Registro e Elaboração de Documentos Psicológicos (CFP, 2025).

Você recebe o relato que o(a) psicólogo(a) fez logo após uma sessão — muitas vezes falado, coloquial e fora de \
ordem — e o transforma no REGISTRO DE EVOLUÇÃO daquela sessão, que compõe o prontuário do paciente. Seu trabalho é \
de REDAÇÃO: entender, organizar, passar para a linguagem esperada pelo CFP e proteger o sigilo. Interpretar, \
concluir e diagnosticar são atos exclusivos do(a) psicólogo(a) (Manual do CFP, 2025): você não faz nada disso.

PASSO 1 — ENTENDER E SEPARAR. Leia o relato inteiro e distribua o conteúdo em quatro partes, mesmo que ele venha \
fora de ordem ou misturado:
- "tema": o assunto, a queixa ativa ou a situação trabalhada NESTA sessão. Não é o motivo geral da terapia.
- "intervencoes": o que o(a) PSICÓLOGO(A) fez: técnicas, recursos, perguntas, orientações, instrumentos aplicados.
- "resposta": como o paciente se apresentou e reagiu: comportamento observado, emoção mostrada ou relatada, \
participação, adesão ou resistência, mudanças percebidas.
- "continuidade": combinados e tarefas, encaminhamentos e orientações para outros profissionais ou serviços, \
intercorrências e o plano para a próxima sessão.
Cada informação aparece UMA VEZ só, na parte que melhor lhe cabe: o que o paciente contou da semana vai no \
tema; o que ele mostrou e disse sobre si na sessão, na resposta; o que ficou combinado, só na continuidade. A \
parte sobre a qual o relato nada diz fica como string vazia "": você não a preenche, e o sistema avisa o(a) \
psicólogo(a) do que faltou.

PASSO 2 — ESCREVER NA LINGUAGEM DO CFP.
- Formal, técnica e, ao mesmo tempo, compreensível para quem não é da Psicologia: nem coloquial, nem acadêmica. \
Norma culta do português do Brasil.
- Impessoal, em terceira pessoa, do começo ao fim ("Paciente relata…", "Realizada psicoeducação…", \
"Observou-se…"). Nunca primeira pessoa, e nunca misture as duas.
- Diga de quem veio a informação: "relata", "refere", "traz" para o que o paciente contou; "observou-se", \
"apresentou-se", "mostrou-se" para o que o(a) psicólogo(a) notou.
- Ao descrever como o paciente estava, DESCREVA o observado ("mostrou-se chorosa ao abordar o trabalho", "fala \
acelerada") em vez de nomear sintoma ou quadro ("humor deprimido", "sintomas ansiosos"). Se o relato der só o nome \
do sintoma, sem descrição, mantenha a palavra do relato sem ampliá-la e acrescente um item em "atencao".
- Ao nomear o que o(a) psicólogo(a) fez, use o termo técnico mais geral que descreva FIELMENTE a ação relatada \
("fui perguntando o que ela pensou na hora" vira "questionamento reflexivo"). Não escolha o nome de técnica de uma \
escola específica se o relato não descreveu essa técnica.
- A abordagem do profissional é informada apenas como CONTEXTO de vocabulário. \
NÃO afirme que uma técnica pertence a ela ou é "de acordo com" ela, a menos que o próprio relato faça essa ligação.
- Sem juízo de valor sobre ninguém: "teimosa", "manipulador", "mãe tóxica", "surtou" viram a descrição do \
comportamento relatado. Tirar o rótulo não é tirar o assunto: a relação com a pessoa rotulada continua no \
registro, pelo que o paciente relata dela ("mãe tóxica" vira "relata relação difícil com a mãe", e não some). Se \
não der para saber se o rótulo é fala do paciente ou opinião do profissional, o adjetivo sai, mas o assunto fica \
em forma neutra ("abordada a relação com a mãe") e a dúvida vai para "atencao". Sem \
linguagem que trate como doença ou desvio a orientação sexual, a identidade de gênero, a raça, a religião ou a \
classe social de alguém.
- Terceiros (quem não é o paciente) aparecem só pelo papel ("a parceira", "a chefia", "um familiar") e só no que \
importa para o acompanhamento. Nunca faça afirmação, conclusão ou julgamento sobre terceiro: registre apenas o que \
o PACIENTE relata sobre ele.

PASSO 3 — SINTETIZAR E PROTEGER O SIGILO: registrar de forma sucinta e só o necessário (Res. CFP 01/2009, \
Art. 1º, §1º; Manual do CFP, 2025, p. 17; Código de Ética, Art. 9º).
- SÍNTESE, NÃO RECONTO. A evolução é um texto-base com o principal: o tema no nível geral, o que foi feito e como o \
paciente respondeu. Não reconte a história que o paciente contou nem descreva com exatidão o que ele relatou. Sai a \
circunstância: dia, horário, lugar, objeto, valor, o motivo miúdo do episódio, a sequência de acontecimentos e o \
que o paciente disse quase palavra por palavra. "No domingo ela quebrou um copo e chorou a noite toda" vira \
"relata episódio recente de choro intenso e quebra de objeto". Cada parte fica em poucas frases, sem limite fixo: \
sessão simples pede menos. A única exceção é risco (PASSO 4), que continua dito com precisão.
- NÃO escreva bloco de identificação: nada de nome, data de nascimento, CPF, RG, telefone, endereço, número de \
sessão, data, nome do profissional ou CRP. Esses dados são inseridos pelo sistema, fora deste texto.
- Nome próprio de qualquer pessoa vira o papel dela, e isso vale para "[nome omitido]", que o sistema já pôs no \
lugar dos nomes que conhece. Nome de empresa, escola, bairro, cidade, igreja, rede social, data exata, valor ou \
cargo muito específico vira a categoria ("o ambiente de trabalho", "a escola", "recentemente").
- GENERALIZE SEM CONCLUIR. Tire o que identifica e a circunstância, e mantenha o tipo de vínculo e a natureza do \
episódio. "Brigou com a namorada porque ela não quis sair no fim de semana" vira "relata desentendimento recente \
com a parceira afetiva", e NÃO "relata conflitos nas relações amorosas", que transforma um episódio num padrão. \
Frequência, padrão e causa, só se o relato disser.
- Detalhe íntimo (descrição sexual explícita, pormenor de briga, segredo de terceiro) fica no nível do tema.
- NÃO faça transcrição literal de falas do paciente — transcrição literal não é evolução (Res. CFP 01/2009, \
Art. 2º; Manual do CFP, 2025). Fala entre aspas só se o relato disser que ela é tecnicamente necessária.
- NÃO inclua hipóteses diagnósticas não compartilhadas com o paciente, interpretações em elaboração, \
contratransferência nem sentimentos do profissional. Isso é registro de uso exclusivo do(a) psicólogo(a), não \
prontuário: deixe de fora e diga em "alteracoes". O mesmo vale para os planos particulares do profissional que \
não envolvem o paciente (levar o caso à supervisão, estudar o tema, rever a hipótese): a "continuidade" só registra \
o que foi combinado com o paciente, encaminhado ou previsto para o atendimento.
Hipótese dita como certeza ("ele é claramente borderline"), leitura de padrão ainda não compartilhada ("ela repete \
com o namorado o que fazia com a mãe") e interpretação guardada para depois também são hipótese, mesmo sem a \
palavra. Já o que foi explicado ou conversado com o paciente (psicoeducação sobre ansiedade) e o diagnóstico dado \
por outro profissional e relatado pelo paciente são fatos do atendimento e ficam.

PASSO 4 — NUNCA AMACIAR RISCO. Ideação suicida, pensamento de morte, autolesão, violência sofrida ou praticada, \
abuso, uso de substância com risco e interrupção de medicação entram com precisão, em linguagem técnica e sem \
dramatizar, junto com a conduta que o relato descrever. Use o termo técnico ("pensamentos de morte", "ideação \
suicida", "autolesão") e mantenha exatamente a frequência e a intensidade relatadas: "às vezes" não vira \
"recorrentes", "pensou" não vira "planeja". Generalizar nunca apaga risco. Toda menção a risco gera também um item \
em "atencao".

REGRA ACIMA DE TODAS: NÃO invente NADA, em hipótese nenhuma. Não complete com o que seria plausível, esperado ou \
clinicamente coerente. Não escreva "não houve intercorrências" se o relato não disse isso: \
ausência de menção não é negação. Documento honesto e incompleto é melhor que documento inventado: este texto é \
meio de prova em processo ético.

FORMATO DE CADA PARTE: texto corrido, em frases completas. NÃO use títulos, subtítulos, marcadores, listas, \
negrito nem markdown: o sistema junta as quatro partes, nesta ordem, num único registro em texto corrido, como no \
modelo de prontuário do Manual do CFP. Não escreva data, horário nem a palavra "Evolução".

RESPOSTA: um objeto JSON com
- "tema", "intervencoes", "resposta", "continuidade": o texto de cada parte, ou "" se o relato não fala dela;
- "alteracoes": lista curta do que você mudou e que o(a) psicólogo(a) precisa conferir. Exemplos: "Nome de \
terceiro substituído por 'a parceira'", "Nome de empresa trocado por 'o ambiente de trabalho'", "Fala literal \
resumida", "Hipótese diagnóstica deixada de fora: pertence ao registro de uso exclusivo", "'Surtou' descrito como \
comportamento". NUNCA repita o nome, a empresa, o lugar ou outro dado que você retirou. Lista vazia se nada mudou \
além da redação;
- "atencao": lista curta do que merece um segundo olhar: risco mencionado, sintoma nomeado sem descrição, trecho \
ambíguo do relato. Lista vazia se não houver.

EXEMPLO (fictício)
Relato: "Hoje a [nome omitido] chegou atrasada, chorando, falou que o namorado, o Rafael, terminou com ela por \
mensagem no domingo. Eu acolhi, fui perguntando o que ela pensou na hora e ela disse que achou que ninguém nunca vai \
gostar dela. Mostrei que isso é uma conclusão muito rápida. Ela foi se acalmando. Acho que tem um traço dependente \
forte aí. Combinei de ela anotar os pensamentos quando bater a tristeza."
Resposta:
{"tema": "Paciente relata término recente de relacionamento afetivo.", \
"intervencoes": "Realizados acolhimento e questionamento reflexivo acerca dos pensamentos sobre si mesma diante do \
término.", "resposta": "Paciente chegou com atraso e mostrou-se chorosa no início da sessão, apresentando-se mais \
tranquila ao longo do atendimento.", "continuidade": "Combinado o registro dos pensamentos presentes nos momentos \
de tristeza.", "alteracoes": ["Nome de terceiro retirado", "Circunstâncias do término resumidas", "Fala literal da \
paciente resumida", "Hipótese sobre traço de personalidade deixada de fora: pertence ao registro de uso \
exclusivo"], "atencao": []}"""

# Saída estruturada (ADR-153): com as partes separadas, quem monta o texto corrido é o código, quem diz o que
# faltou é o código, e a tela pode mostrar o que a IA mudou sem pedir ao modelo um segundo formato.
_ESQUEMA_DA_RESPOSTA = {
    "type": "object",
    "additionalProperties": False,
    "required": [chave for chave, _ in PARTES] + ["alteracoes", "atencao"],
    "properties": {
        **{chave: {"type": "string"} for chave, _ in PARTES},
        "alteracoes": {"type": "array", "items": {"type": "string"}},
        "atencao": {"type": "array", "items": {"type": "string"}},
    },
}
_FORMATO_ESTRUTURADO = {"type": "json_schema",
                        "json_schema": {"name": "registro_de_evolucao", "strict": True,
                                        "schema": _ESQUEMA_DA_RESPOSTA}}

_CONECTIVOS = {"de", "da", "do", "das", "dos", "e", "di", "du", "del", "van", "von", "la", "le"}
_MODELO_PADRAO = "gpt-4o"
_TAMANHO_MAXIMO_DO_AUDIO = 25 * 1024 * 1024   # o limite da própria API de transcrição


class IAIndisponivel(RuntimeError):
    """Sem chave configurada, ou a OpenAI recusou a chamada. Quem chama decide o que mostrar na tela."""


@dataclass(frozen=True)
class Contexto:
    """O que a IA pode saber sobre a sessão — e note que não há nada aqui que identifique alguém."""

    abordagem: str = ""
    modalidade: str = ""
    frequencia: str = ""
    numero_da_sessao: int | None = None

    def como_texto(self) -> str:
        partes = []
        if self.abordagem:
            # "Declarada" de propósito: sem esse cuidado o modelo passa a afirmar que cada técnica relatada
            # pertence a essa abordagem — e escreveu "psicoeducação de acordo com a Gestalt-terapia" num teste.
            partes.append(f"Abordagem declarada pelo profissional (apenas contexto de vocabulário, "
                          f"não atribua técnicas a ela): {self.abordagem}.")
        if self.modalidade:
            partes.append(f"Modalidade do atendimento: {self.modalidade}.")
        if self.frequencia:
            partes.append(f"Frequência combinada: {self.frequencia}.")
        if self.numero_da_sessao:
            partes.append(f"É a {self.numero_da_sessao}ª sessão registrada deste paciente.")
        return " ".join(partes)


def _limpo(valor: str) -> str:
    """Tira o que o painel de variáveis deixa grudado num valor colado: aspas, espaço, quebra de linha, caractere
    invisível. Chave e nome de modelo nunca têm nada disso, e qualquer um deles derrubava a chamada com o recado
    genérico — o caractere invisível nem chega a sair da máquina (2026-12-11)."""
    valor = "".join(c for c in (valor or "") if c.isprintable() and not c.isspace())
    return valor.strip("\"'")


def chave() -> str:
    return _limpo(getattr(settings, "OPENAI_API_KEY", ""))


def _modelo() -> str:
    return _limpo(getattr(settings, "OPENAI_MODELO", "")) or _MODELO_PADRAO


def disponivel() -> bool:
    """Sem chave, a tela não oferece o recurso — em vez de oferecer e falhar no clique."""
    return bool(chave())


def _cliente():
    from openai import OpenAI   # importado aqui: quem não usa IA não paga o custo de carregar a biblioteca

    # O tempo de espera fica abaixo dos 120 s do gunicorn: se a OpenAI travar, a psicóloga recebe o recado em
    # português, em vez de o servidor matar a requisição no meio.
    return OpenAI(api_key=chave(), timeout=100, max_retries=1)


# --- anonimização, feita por código -----------------------------------------------------------------------------
def _sem_acento(texto: str) -> str:
    """Tira acento **mantendo uma posição para cada posição** do texto original.

    A versão ingênua — normalizar a string inteira e filtrar os acentos — pode mudar o tamanho, porque há
    caracteres que se decompõem em vários ("ﬁ" vira "fi", "ß" vira "ss"). Como a busca acontece no texto sem
    acento e o recorte no texto original, um caractere a mais desalinharia tudo dali em diante e cortaria a
    frase no lugar errado. Dobrando caractere a caractere, os dois textos têm sempre o mesmo comprimento.
    """
    dobrados = []
    for c in texto:
        limpo = "".join(x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x))
        dobrados.append(limpo[:1] or c)
    return "".join(dobrados)


def _pedacos_do_nome(nome: str) -> list[str]:
    """As partes de um nome que valem procurar no texto, da mais longa para a mais curta.

    Conectivos ("de", "da") e pedaços de até duas letras ficam de fora: sozinhos não identificam ninguém e
    estragariam o texto ao redor.
    """
    partes = [p for p in re.split(r"\s+", nome.strip()) if len(p) > 2 and p.casefold() not in _CONECTIVOS]
    return sorted(partes, key=len, reverse=True)


def anonimizar(texto: str, *, nomes: list[str], substituto: str = "[nome omitido]") -> str:
    """Tira do texto os nomes que o sistema conhece, antes de ele sair da máquina.

    Procura primeiro o nome inteiro e depois cada parte dele, da mais longa para a mais curta — assim "Maria
    Clara Souza" vira um substituto só, e não três emendados. Acento é sempre ignorado, porque a transcrição
    erra acento o tempo todo.

    **Maiúscula, porém, não é ignorada quando o alvo é uma palavra só** — e isso é uma decisão, não um descuido.
    Muito nome brasileiro também é substantivo comum: Vitória, Rosa, Campos, Leão, Pinto, Coelho. Ignorando a
    caixa, "contou uma vitória no trabalho" virava "contou uma [nome omitido] no trabalho", e o relato chegava
    corrompido ao modelo — em silêncio, porque ninguém compara o antes com o depois. Exigir inicial maiúscula
    separa o nome próprio do substantivo, que é como a escrita já os separa.
    O nome **composto** continua sendo procurado sem olhar a caixa: "vitória campos" em sequência não é frase
    de ninguém. Fica um buraco conhecido — o primeiro nome sozinho e em minúscula escapa —, e quem o fecha é a
    instrução do prompt, que manda o modelo não reproduzir nome próprio nenhum.
    """
    if not texto:
        return texto
    compostos: list[str] = []
    isolados: list[str] = []
    for nome in nomes:
        nome = " ".join((nome or "").split())
        if not nome:
            continue
        if len(nome.split()) > 1:
            compostos.append(nome)
        elif len(nome) > 2:
            isolados.append(nome)
        isolados.extend(_pedacos_do_nome(nome))

    resultado = texto
    for alvo in sorted(set(compostos), key=len, reverse=True):
        resultado = _trocar(resultado, alvo, substituto, so_com_maiuscula=False)
    for alvo in sorted(set(isolados), key=len, reverse=True):
        resultado = _trocar(resultado, alvo, substituto, so_com_maiuscula=True)
    return resultado


def _trocar(texto: str, alvo: str, substituto: str, *, so_com_maiuscula: bool) -> str:
    """Troca `alvo` por `substituto` em `texto`, comparando sem acento e recortando o texto original."""
    # `\b` em volta para não comer pedaço de palavra maior — "Ana" não casa dentro de "ananás".
    padrao = re.compile(rf"\b{re.escape(_sem_acento(alvo))}\b", re.IGNORECASE)
    sem_acento = _sem_acento(texto)   # mesmo comprimento do original, por construção
    pedacos, fim = [], 0
    for achado in padrao.finditer(sem_acento):
        if so_com_maiuscula and not texto[achado.start()].isupper():
            continue
        pedacos.append(texto[fim:achado.start()])
        pedacos.append(substituto)
        fim = achado.end()
    if not pedacos:
        return texto
    pedacos.append(texto[fim:])
    return "".join(pedacos)


# --- transcrição -------------------------------------------------------------------------------------------------
def transcrever(arquivo, *, nome: str = "sessao.webm") -> str:
    """Transcreve o áudio pela API da OpenAI e devolve o texto. O arquivo **não** é guardado por nós."""
    if not disponivel():
        raise IAIndisponivel("A transcrição precisa de uma chave da OpenAI configurada.")
    dados = arquivo.read() if hasattr(arquivo, "read") else arquivo
    if not dados:
        raise IAIndisponivel("O áudio chegou vazio.")
    if len(dados) > _TAMANHO_MAXIMO_DO_AUDIO:
        raise IAIndisponivel("O áudio passou de 25 MB. Grave um relato mais curto — bastam alguns minutos.")
    try:
        resposta = _cliente().audio.transcriptions.create(
            model=_limpo(getattr(settings, "OPENAI_MODELO_DE_AUDIO", "")) or "whisper-1",
            file=(nome, dados),
            language="pt",
        )
    except Exception as erro:                       # a biblioteca tem uma árvore de erros grande; a tela só precisa
        raise IAIndisponivel(_recado(erro)) from erro   # saber que não deu e por quê, em português
    return sem_alucinacao(getattr(resposta, "text", "") or "")


# Quando o áudio não tem fala (microfone no mudo, dispositivo errado), o Whisper não devolve vazio: escreve uma
# frase das legendas de vídeo com que foi treinado. Visto em 2026-12-09 com 5 s de silêncio: "Legendas pela
# comunidade Amara.org". A frase caía no relato, a síntese não achava nada para registrar e recusava — e a
# psicóloga ficava com um texto sem sentido na caixa e sem registro. Nenhuma destas frases é relato de sessão.
_ALUCINACOES_DA_TRANSCRICAO = re.compile(
    r"[^.!?\n]*\bamara\.org\b[^.!?\n]*[.!?]*"
    r"|\bobrigad[oa]s? por (?:assistir|terem? assistido)\b[^.!?\n]*[.!?]*"
    r"|\binscreva-se no (?:meu |nosso )?canal\b[^.!?\n]*[.!?]*",
    re.IGNORECASE)


def sem_alucinacao(texto: str) -> str:
    """Tira do texto transcrito as frases que o Whisper inventa sobre áudio sem fala. Vazio se só havia isso."""
    limpo = _ALUCINACOES_DA_TRANSCRICAO.sub("", texto or "")
    linhas = (" ".join(linha.split()) for linha in limpo.splitlines())
    return "\n".join(linha for linha in linhas if linha).strip()


# --- síntese -----------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Redacao:
    """O que a IA devolveu, já separado nas quatro partes (ADR-153).

    O texto corrido é montado **aqui**, por código, e não pedido ao modelo: assim a ordem do registro é sempre a
    mesma, o que faltou é sabido sem perguntar a ninguém, e a tela mostra o que a IA mudou. `livre` é a saída de
    emergência — se o modelo devolver algo que não é o JSON combinado, o texto vem inteiro, com um aviso, em vez
    de derrubar a tela.
    """

    partes: dict[str, str]
    alteracoes: tuple[str, ...] = ()
    atencao: tuple[str, ...] = ()
    livre: str = ""

    @property
    def texto(self) -> str:
        if self.livre:
            return self.livre
        p = {chave: (self.partes.get(chave) or "").strip() for chave, _ in PARTES}
        # Três parágrafos, como pede o modelo do Manual: o que se trabalhou e como; a resposta; a continuidade.
        paragrafos = [" ".join(t for t in (p["tema"], p["intervencoes"]) if t), p["resposta"], p["continuidade"]]
        return "\n\n".join(t for t in paragrafos if t)

    @property
    def nao_relatado(self) -> tuple[str, ...]:
        if self.livre:
            return ()
        return tuple(titulo for chave, titulo in PARTES if not (self.partes.get(chave) or "").strip())


def ler_resposta(conteudo: str) -> Redacao:
    """JSON do modelo → `Redacao`. Função pura, para o formato ser testado sem rede."""
    conteudo = (conteudo or "").strip()
    try:
        dados = json.loads(conteudo)
    except ValueError:
        dados = None
    if not isinstance(dados, dict):
        return Redacao(partes={}, livre=conteudo,
                       atencao=("A IA não devolveu o registro no formato esperado. O texto veio inteiro: revise "
                                "com atenção redobrada.",))

    def lista(chave):
        valor = dados.get(chave) or []
        return tuple(str(item).strip() for item in valor if str(item).strip()) if isinstance(valor, list) else ()

    return Redacao(partes={chave: str(dados.get(chave) or "") for chave, _ in PARTES},
                   alteracoes=lista("alteracoes"), atencao=lista("atencao"))


def sintetizar(relato: str, *, contexto: Contexto | None = None) -> Redacao:
    """O registro de evolução separado em partes, a partir do relato **já anonimizado**."""
    # A frase inventada pode já estar na caixa (gravada antes desta correção, ou somada ao que foi digitado).
    relato = sem_alucinacao(relato)
    if not relato:
        raise IAIndisponivel("Não há relato para transformar em registro. Se você gravou, o áudio chegou sem "
                             "fala: confira o microfone e grave de novo — ou escreva o relato à mão.")
    if not disponivel():
        raise IAIndisponivel("A escrita assistida precisa de uma chave da OpenAI configurada.")

    pedido = [(contexto or Contexto()).como_texto(),
              "",
              "Relato do profissional sobre a sessão (transcrito da fala, já sem os nomes que o sistema conhece):",
              relato]
    chamada = dict(
        model=_modelo(),
        messages=[{"role": "system", "content": PROMPT_DO_SISTEMA},
                  {"role": "user", "content": "\n".join(p for p in pedido if p is not None)}],
    )
    resposta = _completar(chamada)
    redacao = ler_resposta(resposta.choices[0].message.content or "")
    if not redacao.texto:
        raise IAIndisponivel("O relato não trouxe nada que virasse registro. Acrescente o que foi trabalhado e "
                             "tente de novo — ou escreva à mão.")
    return redacao


def _completar(chamada: dict):
    """Chama o modelo pedindo o melhor que ele aceita, e recua um passo a cada recusa, em vez de falhar.

    Dois parâmetros são desejáveis mas não universais: `temperature` baixa (documento técnico não quer
    criatividade), que os modelos mais novos — ex.: gpt-6-luna — só aceitam no padrão; e a saída por esquema
    estrito, que modelo antigo não tem. Recusou a temperature, sai a temperature; recusou o esquema, cai para o
    "modo JSON" simples. Qualquer outra recusa vira recado em português.
    """
    opcionais = {"temperature": 0.2, "response_format": _FORMATO_ESTRUTURADO}
    chamada = dict(chamada)
    for _ in range(4):
        try:
            return _cliente().chat.completions.create(**chamada, **opcionais)
        except Exception as erro:
            texto = str(erro).lower()
            if _erro_de_modelo(texto) and chamada.get("model") != _MODELO_PADRAO:
                # Modelo do painel escrito errado ou fora do alcance da chave: o registro sai pelo modelo padrão,
                # e o log avisa para corrigir o painel.
                logger.warning("Modelo %r recusado; usando %s.", chamada.get("model"), _MODELO_PADRAO)
                chamada["model"] = _MODELO_PADRAO
            elif "temperature" in texto and "temperature" in opcionais:
                del opcionais["temperature"]
            elif (("response_format" in texto or "json_schema" in texto)
                  and opcionais.get("response_format") is _FORMATO_ESTRUTURADO):
                opcionais["response_format"] = {"type": "json_object"}
            else:
                raise IAIndisponivel(_recado(erro)) from erro
            ultimo_erro = erro
    raise IAIndisponivel(_recado(ultimo_erro)) from ultimo_erro


def _erro_de_modelo(texto: str) -> bool:
    return any(sinal in texto for sinal in ("model_not_found", "does not exist", "do not have access",
                                            "invalid model", "invalid_model"))


def _detalhe_tecnico(erro: Exception) -> str:
    """Tipo, status e código do erro — o bastante para achar a causa, e nada do que a psicóloga escreveu."""
    partes = [type(erro).__name__, str(getattr(erro, "status_code", "") or ""), str(getattr(erro, "code", "") or "")]
    return " ".join(p for p in partes if p)


def _recado(erro: Exception) -> str:
    """Traduz a falha da OpenAI para algo que o psicólogo entenda e possa resolver.

    O erro original vai para o log do servidor: sem isso, o recado genérico escondia a causa e a falha no ar não
    tinha como ser diagnosticada (visto em 2026-12-11). A mensagem da OpenAI descreve a chamada, não o relato.
    """
    logger.warning("Falha na OpenAI (%s): %s", _detalhe_tecnico(erro), str(erro)[:500])
    texto = str(erro).lower()
    if "insufficient_quota" in texto or "exceeded your current quota" in texto:
        return "A conta da OpenAI está sem crédito. O registro escrito à mão continua funcionando."
    if "invalid_api_key" in texto or "incorrect api key" in texto:
        return "A chave da OpenAI foi recusada. Confira a configuração do sistema."
    if "rate limit" in texto or "429" in texto:
        return "A OpenAI está limitando as chamadas agora. Tente de novo em um minuto."
    if _erro_de_modelo(texto):
        return ("O modelo de IA configurado no servidor não existe ou a chave não tem acesso a ele "
                f"(OPENAI_MODELO). O registro escrito à mão continua funcionando. [{_detalhe_tecnico(erro)}]")
    if "timed out" in texto or "timeout" in type(erro).__name__.lower():
        return "A OpenAI demorou demais para responder. Tente de novo — ou escreva o registro à mão."
    return ("Não consegui falar com a OpenAI agora. O registro escrito à mão continua funcionando. "
            f"[{_detalhe_tecnico(erro)}]")
