"""O tour de boas-vindas (ADR-138): aparece sozinho uma vez, no primeiro painel depois do cadastro, e pode ser
revisto em Configurações › Rever o tutorial.

Os passos moram aqui, e não no template, para serem fáceis de reordenar e testar. Cada passo de recurso mostra um
**screenshot real** do Polaris (tema Claro, dados fictícios da conta `semear_tour`), em dois recortes — computador e
celular — servidos conforme a largura da tela. Por cima do print vai um overlay editável: um destaque tracejado
(`destaque_*`, posição em % para escalar com a imagem) e um balão com seta e `legenda`. O texto e a ordem são deste
arquivo; as imagens, de `static/img/tour/<chave>-<computador|celular>.png`, regeneradas pelo comando
`gerar_prints_tour` (E4). O passo de fecho (`comecar`) é só texto, com ilustração.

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
    tem_imagem: bool = True   # False no passo de fecho (comecar): mostra a ilustração do ícone
    legenda: str = ""         # o balão com seta sobre o print; vazio = sem balão
    destaque_desktop: str = ""  # CSS de posição do destaque tracejado no recorte de computador (ex.: "left:2%;top:18%;width:60%;height:38%")
    destaque_celular: str = ""  # idem, no recorte de celular


# 2026-12-02: o tour caiu de 13 para 6 passos. Numa primeira visita a pessoa quer começar a usar; 13 telas a
# faziam pular tudo. O que saiu (pendências, meus horários, recibos, outros ganhos, documentos, aniversário) foi
# dobrado no texto do passo vizinho. O 1º passo já abre com a tela real do painel — o ícone sozinho dava a impressão
# de que o tour não tinha telas de verdade.
PASSOS: tuple[Passo, ...] = (
    Passo("painel", "bi-stars", "Boas-vindas ao Polaris",
          "Este é o seu painel, o ponto de partida de todo dia: a agenda de hoje e, logo abaixo, as pendências — "
          "sessão sem registro, pagamento a receber, recibo a emitir. Cada linha abre e leva direto para resolver. "
          "O tour tem só 6 passos e aparece só desta vez.",
          legenda="A agenda de hoje já aparece na primeira tela — cada sessão abre para você registrar."),
    Passo("agenda", "bi-calendar-week", "Agenda",
          "Suas sessões em formato de calendário. Em cada uma, você registra como foi: presença, falta ou "
          "remarcação. Em Meus horários, você declara quando atende, e a agenda mostra sozinha onde há vaga.",
          legenda="Cada sessão abre para você registrar o que aconteceu."),
    Passo("pacientes", "bi-people", "Pacientes",
          "A ficha de cada paciente reúne cadastro, frequência, presença e situação financeira. Você pode mandar um "
          "link para o próprio paciente preencher o cadastro. Na aba Documentos da ficha ficam a declaração, o "
          "contrato e o prontuário geral, com os seus dados, prontos para imprimir.",
          legenda="A ficha reúne tudo sobre cada paciente, num lugar só."),
    Passo("prontuario", "bi-mic", "Prontuário por IA",
          "Grave um áudio contando como foi a sessão: o sistema transcreve e monta o registro de evolução no padrão "
          "do CFP, para você revisar e assinar. Escrever à mão continua valendo. (Ligue a escrita assistida em "
          "Configurações.)",
          legenda="Fale como foi a sessão; a IA monta o registro no padrão do CFP."),
    Passo("financeiro", "bi-cash-stack", "Financeiro",
          "As mensalidades e sessões viram cobranças a partir do combinado com cada paciente; você registra os "
          "pagamentos e vê o que foi pago, o que falta e o que venceu. Ao registrar um pagamento, diga se já emitiu "
          "o recibo — se não, vira lembrete. Ganhos de fora da clínica (supervisão, ONG, CLT) entram na aba Outros "
          "ganhos, e as despesas já saem separadas pelo que entra no carnê-leão.",
          legenda="O que foi pago, o que falta e o que venceu — de relance."),
    Passo("comecar", "bi-check2-circle", "Pronto!",
          "É isso. Tudo o mais está no menu, e cada tela tem textos de ajuda ao lado dos campos. No aniversário de "
          "um paciente, um aviso aparece sozinho. Para ver este tour de novo: Configurações › Rever o tutorial.",
          tem_imagem=False),
)
