"""O tour de boas-vindas (ADR-138): aparece uma vez, no primeiro painel depois do cadastro.

Os passos moram aqui, e não no template, para serem fáceis de reordenar e testar. Cada passo de recurso mostra um
**screenshot real** do Polaris (tema Claro, dados fictícios da conta `semear_tour`), em dois recortes — computador e
celular — servidos conforme a largura da tela. Por cima do print vai um overlay editável: um destaque tracejado
(`destaque_*`, posição em % para escalar com a imagem) e um balão com seta e `legenda`. O texto e a ordem são deste
arquivo; as imagens, de `static/img/tour/<chave>-<computador|celular>.png`, regeneradas pelo comando
`gerar_prints_tour` (E4). Os dois passos de moldura (`bem_vindo`, `comecar`) são só texto, com ilustração.

Para trocar um print: rode `python manage.py gerar_prints_tour` (sobe o app, loga na conta do tour, fotografa e
recorta cada tela). Para mexer no destaque/legenda sem recapturar: edite `destaque_*`/`legenda` aqui.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Passo:
    chave: str          # identifica o passo; também o nome do arquivo de imagem (static/img/tour/<chave>-*.png)
    icone: str          # Bootstrap Icons — usado no cabeçalho e nos passos de texto (sem screenshot)
    titulo: str
    texto: str
    tem_imagem: bool = True   # False nos passos de moldura (bem_vindo, comecar): mostram a ilustração do ícone
    legenda: str = ""         # o balão com seta sobre o print; vazio = sem balão
    destaque_desktop: str = ""  # CSS de posição do destaque tracejado no recorte de computador (ex.: "left:2%;top:18%;width:60%;height:38%")
    destaque_celular: str = ""  # idem, no recorte de celular


PASSOS: tuple[Passo, ...] = (
    Passo("bem_vindo", "bi-stars", "Boas-vindas ao Polaris",
          "Este é um tour rápido pelo que você pode fazer aqui. São poucos passos. No fim, é só começar a usar. "
          "Ele aparece só desta vez.", tem_imagem=False),
    Passo("painel", "bi-speedometer2", "O painel responde “o que eu faço agora”",
          "Ao entrar, você vê a agenda de hoje e um bloco de pendências. É o seu ponto de partida todo dia.",
          legenda="A agenda de hoje já aparece na primeira tela — cada sessão abre para você registrar."),
    Passo("pendencias", "bi-list-check", "Pendências: nada escapa",
          "O painel junta num lugar só o que espera por você: sessão que passou sem registro, pagamento vencido ou "
          "a receber, recibo a emitir, prontuário por escrever e ganho de fora a receber. Cada linha abre e leva "
          "direto para resolver.",
          legenda="Tudo o que espera por você, reunido num lugar só."),
    Passo("agenda", "bi-calendar-week", "Agenda",
          "Suas sessões em formato de calendário. Em cada uma, você registra se foi presença, falta, cancelamento "
          "ou remarcação. E a remarcação pode ser cadastrada antes mesmo do horário.",
          legenda="Cada sessão abre para você registrar o que aconteceu."),
    Passo("horarios", "bi-clock", "Meus horários",
          "Você declara os horários em que atende, e a agenda mostra sozinha onde há vaga livre. Também é aqui que "
          "entram os compromissos fora da clínica, como supervisão e trabalho em ONG.",
          legenda="Declare quando atende; o sistema mostra sozinho onde há vaga."),
    Passo("pacientes", "bi-people", "Pacientes e convite",
          "A ficha de cada paciente reúne cadastro, frequência, presença e situação financeira. E você pode mandar "
          "um link de convite para o próprio paciente preencher o cadastro.",
          legenda="A ficha reúne tudo sobre cada paciente, num lugar só."),
    Passo("prontuario", "bi-mic", "Prontuário por IA",
          "Grave um áudio contando como foi a sessão: o sistema transcreve e monta o registro de evolução no padrão "
          "do CFP, para você revisar e assinar. Escrever à mão continua valendo. (Ligue a escrita assistida em "
          "Configurações.)",
          legenda="Fale como foi a sessão; a IA monta o registro no padrão do CFP."),
    Passo("financeiro", "bi-cash-stack", "Financeiro",
          "As mensalidades e sessões viram cobranças automáticas a partir do combinado com cada paciente. Você "
          "registra os pagamentos, e o sistema mostra o que foi pago, o que falta e o que está vencido.",
          legenda="O que foi pago, o que falta e o que venceu — de relance."),
    Passo("recibos", "bi-receipt", "Recibos e carnê-leão",
          "Ao registrar um pagamento, diga se já emitiu o recibo. Se não, vira um lembrete. E as despesas da "
          "clínica já saem separadas pelo que entra no carnê-leão.",
          legenda="As despesas já saem separadas pelo que entra no carnê-leão."),
    Passo("outros_ganhos", "bi-briefcase", "Outros ganhos",
          "Recebe por fora da clínica, com supervisão, ONG, emprego CLT ou um bico? Lance aqui. Conta como "
          "pendência até você marcar que recebeu, e entra na sua receita total do mês.",
          legenda="Ganhos de fora da clínica entram na sua receita do mês."),
    Passo("documentos", "bi-file-earmark-text", "Documentos",
          "Declarações, atestados e o prontuário geral que pode ser entregue ao paciente, com os seus dados e o "
          "timbre, prontos para imprimir.",
          legenda="Modelos no formato que o CFP pede, prontos para preencher."),
    Passo("aniversario", "bi-cake2", "Aniversário do paciente",
          "No dia do aniversário de um paciente em atendimento, ao abrir o sistema aparece um aviso para você não "
          "deixar passar. É rápido e some depois de fechado.",
          legenda="No dia, o aviso aparece sozinho — e some depois de fechado."),
    Passo("comecar", "bi-check2-circle", "Pronto!",
          "É isso. Você pode voltar a qualquer parte pelo menu. Bom trabalho. Se surgir alguma dúvida, cada tela "
          "tem textos de ajuda ao lado dos campos.", tem_imagem=False),
)
