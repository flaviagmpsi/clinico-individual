"""Cria UMA conta fictícia **enxuta e saudável** para os screenshots do tour de boas-vindas (E4/ADR-138).

Diferente de `semear` (clínica de teste que exercita todos os estados de propósito — e por isso mostra 131 sessões
esperando cadastro, pagamentos vencidos e R$ 0 recebido), esta conta é o retrato de uma clínica **em dia**: poucos
pacientes, histórico curto mas quase todo cadastrado e pago, e **um exemplo de cada** pendência e situação de
cobrança que o tutorial explica (`montar_vitrine`). É dela que saem os prints reais do Polaris com dados fictícios.

A diferença está só nos **dados** (o `modelo` abaixo), não no construtor: reaproveita `_criar_conta_rica` do
`semear_demo`, que já liga a IA de prontuário e cujo único "devedor" é `"Fernanda Lopes"` — ausente aqui, então
`_pagar_o_passado` quita tudo. O segredo da clínica limpa é `semanas_atras == len(cadastradas)` em cada frequência:
nenhuma sessão recente fica prevista-sem-cadastro. O `historia` dá corpo ao financeiro e às estatísticas, e é todo
cadastrado (não vira pendência).

⚠️ Recusa rodar com DEBUG=False, a menos que `--em-producao` seja passado de propósito (conta com senha conhecida).
É puramente aditivo (ADR-001): cria um novo dono e os dados dele, nunca toca em conta de outro psicólogo.
"""

from datetime import date, time
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.db.utils import OperationalError

from django.utils import timezone

from contas.models import Psicologo
from core import contexto
from financeiro import servicos as financeiro
from core.management.commands.semear import _MENSAL, _POR_SESSAO, _QUINZENAL, _SEMANAL
from core.management.commands.semear_demo import _apagar_conta_de_demonstracao, _criar_conta_rica


def lancar_outros_ganhos(psicologo) -> int:
    """Lança uns ganhos de fora da clínica (ADR-136) para a tela "Outros ganhos" não aparecer vazia no tour.

    Um fixo mensal já recebido (supervisão de estágio) e um avulso ainda a receber (palestra) — dá o retrato de
    quem tem renda além dos pacientes, com um "recebido" e um "a receber" para o passo mostrar.
    """
    from financeiro.models import ReceitaExterna
    from financeiro import receitas_externas
    with contexto.como(psicologo.pk):
        hoje = timezone.localdate()
        fixo = ReceitaExterna.objects.create(
            descricao="Supervisão de estágio (faculdade)", valor=Decimal("1200.00"),
            forma="PIX", vencimento=date(hoje.year, hoje.month, min(10, hoje.day)), mensal=True,
            entra_no_carne_leao=True)
        receitas_externas.receber(fixo, date(hoje.year, hoje.month, 1),
                                   recebido_em=date(hoje.year, hoje.month, min(10, hoje.day)))
        ReceitaExterna.objects.create(
            descricao="Palestra sobre ansiedade (empresa)", valor=Decimal("600.00"),
            forma="PIX", vencimento=date(hoje.year, hoje.month, min(25, 28)), mensal=False,
            entra_no_carne_leao=True)
    return 2


def quitar_vencidos(psicologo) -> int:
    """Deixa a clínica do tour **em dia**: quita toda cobrança vencida antes de hoje (sessões e mensalidades).

    O `_pagar_o_passado` do `semear` deixa de propósito as cobranças recentes e a mensalidade do mês em aberto —
    numa conta de teste isso é útil, mas no tour faz **todo** card de paciente mostrar "vencido" em vermelho. Aqui
    a regra é simples: paga o que venceu antes de hoje; o que vence **hoje** (as sessões do dia) fica como
    "pendente" (laranja), que é o conteúdo leve que os passos de Pendências e Financeiro querem mostrar.
    """
    from atendimentos.models import Consulta
    from pacientes.models import Caso
    pagos = 0
    with contexto.como(psicologo.pk):
        hoje = timezone.localdate()
        for consulta in Consulta.objects.filter(cobrada=True).select_related("caso"):
            dia = timezone.localtime(consulta.inicio).date()
            cobranca = financeiro.sessao(consulta)
            if cobranca is not None and not cobranca.quitada and dia < hoje:
                financeiro.registrar_pagamento_sessao(consulta, data=dia, forma="PIX")
                pagos += 1
        for caso in Caso.objects.all():
            primeira = caso.condicoes.filter(modalidade=_MENSAL).order_by("vigente_desde").first()
            if primeira is None:
                continue
            mes = primeira.vigente_desde.replace(day=1)
            while mes <= hoje.replace(day=1):
                cobranca = financeiro.mensalidade(caso, mes.year, mes.month)
                if cobranca is not None and not cobranca.quitada and cobranca.vencimento < hoje:
                    financeiro.registrar_pagamento_mensalidade(
                        caso, ano=mes.year, mes=mes.month, valor=cobranca.devido,
                        data=cobranca.vencimento, forma="PIX")
                    pagos += 1
                mes = financeiro.mes_seguinte(mes)
    return pagos


# A categoria de cada despesa do `semear`, para a aba Despesas mostrar o que entra no carnê-leão e o que fica fora.
_CATEGORIAS_DAS_DESPESAS = {
    "Aluguel da sala": "ALUGUEL", "Plataforma de videochamada": "SISTEMAS", "Internet e telefone": "INTERNET_TELEFONE",
    "Contador": "SERVICOS_DE_TERCEIROS", "Supervisão clínica": "SUPERVISAO", "Anuidade do CRP": "CRP",
    "Curso de atualização em TCC": "FORMACAO", "Material de escritório": "MATERIAL",
    "Testes psicológicos (reposição)": "MATERIAL", "Manutenção do ar-condicionado": "LIMPEZA_MANUTENCAO",
    "Estacionamento (contrato encerrado)": "TRANSPORTE",
}


def montar_vitrine(psicologo) -> None:
    """Põe na conta do tour **um exemplo de cada coisa** que o tutorial explica (Flávia, 2026-12-12).

    A clínica continua quase toda em dia, mas o tour mostra cada tipo de pendência e cada situação de cobrança, e
    eles só aparecem se existirem: a sessão a cadastrar vem do MODELO (Helena); aqui ficam um pagamento vencido, um
    pago pela metade, dois recibos a emitir, poucos prontuários por escrever, férias marcadas, um compromisso fora
    da clínica e as despesas com categoria. Tudo relativo a hoje, como o resto da semente.
    """
    from datetime import timedelta

    from agenda.models import Compromisso, Pausa
    from atendimentos.models import Consulta
    from financeiro.models import Despesa, Pagamento
    from prontuarios import servicos as prontuarios
    from prontuarios.models import Prontuario
    from core.management.commands.semear import _REGISTROS_FICTICIOS

    with contexto.como(psicologo.pk):
        hoje = timezone.localdate()
        inicio_de_hoje = timezone.make_aware(timezone.datetime.combine(hoje, time(0)))

        def ultima_realizada(nome):
            return (Consulta.objects.filter(caso__participacoes__paciente__nome=nome, estado="REALIZADA",
                                            inicio__lt=inicio_de_hoje).order_by("-inicio").first())

        # Prontuários: só os de hoje ficam por escrever. Uma pilha de pendências antigas não é retrato de ninguém.
        limite = timezone.now() - timedelta(days=2)
        for posicao, consulta in enumerate(Consulta.objects.filter(estado="REALIZADA", inicio__lt=limite)
                                           .select_related("caso").order_by("inicio")):
            paciente = consulta.caso.pacientes.first()
            if not Prontuario.objects.filter(consulta=consulta, paciente=paciente).exists():
                prontuarios.confirmar(consulta, paciente,
                                      texto=_REGISTROS_FICTICIOS[posicao % len(_REGISTROS_FICTICIOS)])

        # Vencido: a sessão da semana passada do Marcos fica sem pagamento.
        for pagamento in Pagamento.objects.filter(consulta=ultima_realizada("Marcos Vieira")):
            financeiro.excluir_pagamento(pagamento)
        # Pago pela metade: a do Gustavo recebe R$ 150 dos R$ 250.
        consulta = ultima_realizada("Gustavo Rocha")
        for pagamento in Pagamento.objects.filter(consulta=consulta):
            financeiro.excluir_pagamento(pagamento)
        dia = timezone.localtime(consulta.inicio).date()
        financeiro.registrar_pagamento_sessao(consulta, data=dia, forma="PIX", valor=Decimal("150.00"))
        # Recibo a emitir: dois pagamentos recentes, marcados como "ainda não emiti".
        for nome in ("Carolina Mendes", "Helena Castro"):
            pagamento = (Pagamento.objects.filter(caso__participacoes__paciente__nome=nome, consulta__isnull=False)
                         .order_by("-data").first())
            if pagamento:
                pagamento.recibo_emitido = False
                pagamento.save()

        Pausa.objects.create(descricao="Férias de fim de ano", inicio=hoje + timedelta(days=12),
                             fim=hoje + timedelta(days=23))
        Compromisso.objects.create(titulo="Supervisão clínica", frequencia=Compromisso.Frequencia.SEMANAL,
                                   dia_semana=2, hora=time(11), duracao=60, inicio=hoje - timedelta(weeks=8))
        for despesa in Despesa.objects.all():
            codigo = _CATEGORIAS_DAS_DESPESAS.get(despesa.descricao)
            if codigo:
                despesa.categoria = codigo
                despesa.save()

# Clínica fictícia, pequena e em dia. Marcos e Gustavo ficam porque as anamneses de demonstração são deles; Carolina
# fica porque é a aniversariante de hoje (_ANIVERSARIOS). Todos com `semanas_atras == len(cadastradas)`, menos a
# Helena, de propósito (uma sessão a cadastrar). O Diego vence no dia 20, para haver uma mensalidade "a vencer".
MODELO = {
    "email": "marina@exemplo.com", "nome_completo": "Marina Alves", "cpf": "45645645600", "tratamento": "feminino",
    "crp_numero": "424242", "abordagens": ["TCC"], "outras_areas": [], "assinatura": "ATIVA",
    "pacientes": [
        dict(nome="Marcos Vieira", cpf="52998224725", data_nascimento=date(1988, 4, 12),
             telefone="31988112233", email="marcos@exemplo.com", cep="30140071",
             logradouro="Rua da Bahia", numero="1200", bairro="Lourdes", cidade="Belo Horizonte", uf="MG",
             data_primeira_sessao=date(2026, 8, 4),
             medicamento="Sertralina 50mg, uso contínuo (relato do paciente).",
             cobranca=dict(valor=Decimal("200"), modalidade=_POR_SESSAO)),
        dict(nome="Gustavo Rocha", cpf="40506070809", data_nascimento=date(1979, 5, 21),
             telefone="31984040404", email="gustavo@exemplo.com", cidade="Belo Horizonte", uf="MG",
             data_primeira_sessao=date(2026, 8, 5),
             cobranca=dict(valor=Decimal("250"), modalidade=_POR_SESSAO)),
        dict(nome="Juliana Alves", cpf="15350946056", data_nascimento=date(1995, 11, 30),
             telefone="31977445566", email="juliana@exemplo.com", cidade="Belo Horizonte", uf="MG",
             data_primeira_sessao=date(2026, 9, 3), modalidade="ONLINE",
             observacoes="Prefere horário no fim da tarde.",
             cobranca=dict(valor=Decimal("700"), modalidade=_MENSAL, tipo_vencimento="DIA_UTIL", dia_vencimento=5)),
        dict(nome="Carolina Mendes", cpf="10203040506", data_nascimento=date(1991, 3, 14),
             telefone="31981010101", cidade="Belo Horizonte", uf="MG", data_primeira_sessao=date(2026, 8, 31),
             cobranca=dict(valor=Decimal("220"), modalidade=_POR_SESSAO)),
        dict(nome="Diego Ferreira", cpf="20304050607", data_nascimento=date(1985, 8, 2),
             telefone="31982020202", email="diego@exemplo.com", cidade="Contagem", uf="MG",
             data_primeira_sessao=date(2026, 9, 3), modalidade="ONLINE",
             cobranca=dict(valor=Decimal("600"), modalidade=_MENSAL, tipo_vencimento="DIA_FIXO", dia_vencimento=20)),
        dict(nome="Helena Castro", cpf="50607080910", data_nascimento=date(1996, 10, 30),
             telefone="31985050505", cidade="Belo Horizonte", uf="MG", data_primeira_sessao=date(2026, 9, 1),
             cobranca=dict(valor=Decimal("180"), modalidade=_POR_SESSAO)),
    ],
    "casais": [],
    # Grade enxuta de uma semana de verdade — sobra pouca coisa livre.
    "grade": [(0, 8, 12), (1, 13, 18), (2, 9, 12), (3, 14, 18), (4, 9, 12)],
    # historia dá corpo ao financeiro (tudo cadastrado e pago); semanas_atras == len(cadastradas) => zero backlog.
    "frequencias": {
        "Marcos Vieira": dict(historia=6, assiduidade=0.95, frequencia=_SEMANAL, dia_semana=1, hora=time(14),
                              semanas_atras=4, cadastradas=["REALIZADA", "REALIZADA", "REALIZADA", "REALIZADA"]),
        "Gustavo Rocha": dict(historia=6, assiduidade=0.95, frequencia=_SEMANAL, dia_semana=2, hora=time(15),
                              semanas_atras=4, cadastradas=["REALIZADA", "REALIZADA", "REALIZADA", "REALIZADA"]),
        "Juliana Alves": dict(historia=2, frequencia=_QUINZENAL, semanas_do_mes="1E3", dia_semana=3, hora=time(18),
                              semanas_atras=4, cadastradas=["REALIZADA", "REALIZADA"]),
        "Carolina Mendes": dict(historia=6, assiduidade=0.97, frequencia=_SEMANAL, dia_semana=0, hora=time(8),
                                semanas_atras=3, cadastradas=["REALIZADA", "REALIZADA", "REALIZADA"]),
        "Diego Ferreira": dict(historia=4, assiduidade=0.9, frequencia=_QUINZENAL, semanas_do_mes="2E4", dia_semana=0,
                               hora=time(9), semanas_atras=4, cadastradas=["REALIZADA", "REALIZADA"]),
        # Helena: a sessão da semana passada fica sem cadastro — a pendência "sessão a cadastrar" do tour.
        "Helena Castro": dict(historia=6, assiduidade=0.9, frequencia=_SEMANAL, dia_semana=4, hora=time(10),
                              semanas_atras=3, cadastradas=["REALIZADA", "REALIZADA"]),
    },
    "desfechos": {},
    "pagamentos": [
        dict(paciente="Juliana Alves", meses_atras=2, forma="PIX"),
        dict(paciente="Juliana Alves", meses_atras=1, forma="TRANSFERENCIA"),
    ],
    # Uma declaração emitida (cópia guardada) e um relatório pela metade: a aba de documentos nos dois estados.
    "documentos": [
        dict(paciente="Marcos Vieira", modelo="declaracao", emitir=True, dados=dict(
            finalidade="apresentação ao setor de recursos humanos da empresa em que trabalha",
            informacao="encontra-se em atendimento psicológico com frequência semanal, às terças-feiras, "
                       "das 14h às 14h50, desde agosto de 2026.")),
        dict(paciente="Juliana Alves", modelo="relatorio", emitir=False, dados=dict(
            solicitante="a própria pessoa atendida",
            finalidade="apresentação ao médico psiquiatra que a acompanha")),
    ],
    "demandas": {
        "Marcos Vieira": "Procurou atendimento por dificuldades de sono associadas a sobrecarga no trabalho. "
                         "Objetivos combinados: identificar os fatores que mantêm a insônia e construir uma rotina "
                         "de sono compatível com a jornada.",
        "Gustavo Rocha": "Procurou atendimento por dificuldade de organizar a rotina após mudança de emprego. "
                         "Objetivos combinados: mapear as situações de sobrecarga e construir estratégias de manejo.",
    },
    "prontuarios": [
        dict(paciente="Marcos Vieira", sessao=0, confirmar=True,
             texto="Registro fictício de demonstração. Sessão centrada nas dificuldades de sono relatadas na "
                   "semana; exploradas estratégias de higiene do sono. Paciente participativo. Combinado retomar "
                   "o tema na próxima sessão."),
        dict(paciente="Gustavo Rocha", sessao=0, confirmar=True,
             texto="Registro fictício de demonstração. Entrevista inicial: levantamento da queixa de sobrecarga após "
                   "mudança de emprego e da rotina semanal. Combinada a frequência semanal."),
        dict(paciente="Gustavo Rocha", sessao=1, confirmar=True,
             texto="Registro fictício de demonstração. Retomado o registro de situações de sobrecarga feito na "
                   "semana. Identificadas duas situações recorrentes ligadas a prazos."),
        dict(paciente="Gustavo Rocha", sessao=2, confirmar=False,
             texto="Rascunho fictício de demonstração — ainda não confirmado, por isso não entra no prontuário geral."),
    ],
}


class Command(BaseCommand):
    help = "Cria UMA conta fictícia enxuta e saudável para os screenshots do tour (E4). Só em desenvolvimento."

    def add_arguments(self, parser):
        parser.add_argument("--senha", default="hamilton123", help="Senha de login da conta do tour.")
        parser.add_argument("--apagar", action="store_true", help="Apaga a conta do tour antes de recriar.")
        parser.add_argument("--em-producao", action="store_true",
                            help="Autoriza rodar com DEBUG=False. Decisão deliberada de quem roda.")

    def _aquecer(self):
        """Faz o compute do Neon acordar com uma query trivial, repetindo se a conexão cair ao resumir."""
        for _ in range(8):
            try:
                with connection.cursor() as cur:
                    cur.execute("SELECT 1")
                return
            except OperationalError:
                connection.close()
        # se não aqueceu em 8 tentativas, segue mesmo assim: o laço principal ainda tenta e reporta.

    def handle(self, *args, **o):
        if not settings.DEBUG and not o["em_producao"]:
            raise CommandError("Recusado com DEBUG=False. Para rodar no site no ar, use --em-producao.")

        email = MODELO["email"]
        self._aquecer()  # acorda o compute do Neon antes da transação grande (senão a 1ª query a derruba)
        ultimo_erro = None
        for tentativa in range(1, 7):
            try:
                self._aquecer()
                with transaction.atomic():
                    existente = Psicologo.objects.filter(email=email).first()
                    if existente:
                        if o["apagar"]:
                            self.stdout.write(
                                f"Apagando conta anterior de {email} "
                                f"({_apagar_conta_de_demonstracao(existente)} registros).")
                        else:
                            raise CommandError(f"Já existe conta com {email}. Use --apagar para recriar.")
                    psicologo = _criar_conta_rica(dict(MODELO), o["senha"])
                break
            except OperationalError as erro:
                ultimo_erro = erro
                connection.close()
                self.stderr.write(self.style.WARNING(
                    f"Tentativa {tentativa}/6 caiu (conexão do Neon). Tentando de novo..."))
        else:
            raise CommandError(f"Não consegui após 6 tentativas. Rode de novo. Último erro: {ultimo_erro}")

        # Deixa a clínica em dia (transação própria, para não alongar a criação): some o "vencido" vermelho.
        self._aquecer()
        with transaction.atomic():
            quitados = quitar_vencidos(psicologo)
            lancar_outros_ganhos(psicologo)
            montar_vitrine(psicologo)

        self.stdout.write(self.style.SUCCESS(
            f"Conta do tour criada: {psicologo.email}  |  CRP 04/{MODELO['crp_numero']}  |  "
            f"{len(MODELO['pacientes'])} pacientes + dia de hoje montado  |  {quitados} cobranças vencidas quitadas."))
