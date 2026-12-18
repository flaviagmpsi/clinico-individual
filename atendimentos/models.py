"""A consulta — o registro do que aconteceu, feito pelo psicólogo (ADR-060).

É a âncora do produto: o prontuário pende da consulta **presente** (ADR-016) e a cobrança, da consulta
**cobrada**. São cinco situações (ADR-065) — presente, faltou sem avisar, cliente cancelou, profissional
cancelou e remarcada —, e a cobrança decorre delas; só o cancelamento pelo cliente admite escolha.

**O sistema nunca cria consulta.** A frequência prevê sessões (`atendimentos.servicos.sessoes_previstas`), mas
previsão não é registro: a consulta nasce quando o psicólogo a cadastra, e sessão prevista que passou sem
cadastro é pendência (ADR-052).

Aponta para o `Caso`, não para o paciente (ADR-026): uma sessão de casal é **uma** consulta.
"""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from agenda.models import Recorrencia
from core.models import TenantOwnedModel, exigir_mesmo_dono
from pacientes.models import Caso, Paciente

DURACAO_MAXIMA = 240


class HorarioOcupado(ValidationError):
    """O horário já tem sessão (decisão da Flávia, 2026-12-18, ADR-168): o Polaris avisa, não salva, e mostra a saída —
    escolher outro horário ou tirar da agenda a sessão que está lá. `consulta` é a sessão gravada que ocupa; `prevista`,
    a que a frequência ou uma remarcação prevê. A tela monta o link a partir delas."""

    def __init__(self, mensagem: str, *, consulta=None, prevista=None):
        super().__init__(mensagem)
        self.consulta = consulta
        self.prevista = prevista


class Consulta(TenantOwnedModel):
    class Estado(models.TextChoices):
        # ADR-139/ADR-142: a avulsa marcada antes da hora. Para quem usa, é só uma sessão **prevista** (mesma
        # palavra e cor da prevista pela frequência); o nome interno segue AGENDADA para não migrar o banco.
        AGENDADA = "AGENDADA", "Prevista"
        REALIZADA = "REALIZADA", "Presente"
        FALTOU = "FALTOU", "Faltou sem avisar"
        CANCELADA_CLIENTE = "CANCELADA_CLIENTE", "Paciente cancelou"
        CANCELADA_PROFISSIONAL = "CANCELADA_PROFISSIONAL", "Profissional cancelou"
        REMARCADA = "REMARCADA", "Remarcada"

    # A cobrança decorre da situação (ADR-065): nas quatro primeiras é consequência, não pergunta. A agendada não
    # cobra — a sessão ainda não aconteceu (ADR-139).
    COBRA_POR_PADRAO = {
        Estado.AGENDADA: False,
        Estado.REALIZADA: True,
        Estado.FALTOU: True,
        Estado.CANCELADA_CLIENTE: True,
        Estado.CANCELADA_PROFISSIONAL: False,
        Estado.REMARCADA: False,
    }
    # A única situação em que o psicólogo escolhe se cobra, na hora do cadastro.
    ESCOLHE_SE_COBRA = {Estado.CANCELADA_CLIENTE}
    # Cancelamento libera o horário; presente, falta sem aviso e **agendada** o ocupam. A agendada é compromisso
    # marcado (ADR-139): reserva o horário e some das vagas livres, como uma sessão de verdade.
    OCUPAM_O_HORARIO = {Estado.AGENDADA, Estado.REALIZADA, Estado.FALTOU}

    # ADR-131: presença e falta só se sabem **depois** da sessão — essas duas exigem que ela já tenha acontecido.
    # Remarcação, cancelamento e **agendamento** são decisões tomadas **antes**: o paciente avisa na véspera que
    # não pode, ou a sessão fica marcada para acontecer. Antes, a regra "só se cadastra o que já aconteceu" barrava
    # todos os estados, e não havia como pôr na agenda uma sessão avulsa futura (ADR-139).
    EXIGEM_TER_ACONTECIDO = {Estado.REALIZADA, Estado.FALTOU}

    # `PROTECT`, e não `CASCADE`: consulta registrada é histórico clínico e financeiro. Apagar o caso
    # não pode levá-la junto em silêncio — a exclusão de paciente trata isso explicitamente (ADR-048).
    caso = models.ForeignKey(Caso, on_delete=models.PROTECT, related_name="consultas")

    # Da frequência: os dois campos juntos, e `data_prevista` é a sessão prevista que este cadastro tirou da
    # pendência. Avulsa — paciente avulso, sessão extra, a remarcada que aconteceu —: nenhum dos dois.
    recorrencia = models.ForeignKey(
        Recorrencia, on_delete=models.PROTECT, null=True, blank=True, related_name="consultas")
    data_prevista = models.DateField("Data prevista pela frequência", null=True, blank=True)

    inicio = models.DateTimeField("Início")
    duracao = models.PositiveSmallIntegerField(
        "Duração (minutos)", validators=[MinValueValidator(10), MaxValueValidator(DURACAO_MAXIMA)])
    estado = models.CharField("Situação", max_length=24, choices=Estado.choices)
    cobrada = models.BooleanField(
        "Entra na cobrança", default=True,
        help_text="Vem da situação. Só o cancelamento feito por paciente admite escolha.")
    modalidade = models.CharField("Modalidade", max_length=10, choices=Paciente.Modalidade.choices,
                                  default=Paciente.Modalidade.PRESENCIAL)

    # ADR-070: o valor **desta** sessão, quando ela não segue o combinado do paciente — a sessão extra de quem
    # paga mensalidade, ou a de quem ainda não tem valor combinado (ADR-012). Vazio: vale a condição vigente.
    valor = models.DecimalField("Valor desta sessão", max_digits=10, decimal_places=2, null=True, blank=True,
                                validators=[MinValueValidator(0)],
                                help_text="Vazio: vale o valor combinado.")

    # ADR-068: a sessão remarcada diz **para quando** foi. O destino não é uma consulta — a sessão nova só
    # vira registro quando acontecer (ADR-060) —, é a sessão que a agenda passa a esperar naquele horário.
    remarcada_para = models.DateTimeField("Remarcada para", null=True, blank=True)

    class Meta:
        verbose_name = "Sessão"
        verbose_name_plural = "Sessões"
        ordering = ["inicio"]
        indexes = [models.Index(fields=["psicologo", "inicio"], name="consulta_dono_inicio")]
        constraints = [
            models.UniqueConstraint(
                fields=["recorrencia", "data_prevista"],
                condition=models.Q(recorrencia__isnull=False),
                name="uma_consulta_por_ocorrencia",
            ),
            models.CheckConstraint(
                condition=(models.Q(recorrencia__isnull=True, data_prevista__isnull=True)
                           | models.Q(recorrencia__isnull=False, data_prevista__isnull=False)),
                name="ocorrencia_tem_regra_e_data",
            ),
        ]

    def __str__(self) -> str:
        return f"{timezone.localtime(self.inicio):%d/%m/%Y %H:%M} · {self.caso}"

    @property
    def fim(self):
        return self.inicio + timedelta(minutes=self.duracao)

    @property
    def avulsa(self) -> bool:
        return self.recorrencia_id is None

    @property
    def ja_passou(self) -> bool:
        """O horário da sessão já ficou para trás. Usado na agenda para a agendada vencida pedir atualização."""
        return self.inicio <= timezone.now()

    @property
    def ocupa_horario(self) -> bool:
        return self.estado in self.OCUPAM_O_HORARIO

    def clean(self):
        super().clean()
        exigir_mesmo_dono(
            self,
            caso=self.caso if self.caso_id else None,
            recorrencia=self.recorrencia if self.recorrencia_id else None,
        )
        if self.recorrencia_id and self.caso_id and self.recorrencia.caso_id != self.caso_id:
            raise ValidationError("A frequência pertence a outro atendimento.")
        if self.recorrencia_id and self.data_prevista and not self.recorrencia.ocorre_em(self.data_prevista):
            raise ValidationError("Esta data não é uma sessão prevista pela frequência.")
        # A prevista (AGENDADA) ainda não cobra, mas guarda o valor combinado para quando acontecer.
        if self.valor is not None and not self.cobrada and self.estado != self.Estado.AGENDADA:
            raise ValidationError("Sessão que não entra na cobrança não tem valor.")
        if self.remarcada_para:
            if self.estado != self.Estado.REMARCADA:
                raise ValidationError("Só sessão remarcada tem data nova.")
            if self.inicio and self.remarcada_para == self.inicio:
                raise ValidationError("A data nova é a mesma da sessão. Remarcar é mudar o horário.")
        self._recusar_colisao()

    def _recusar_colisao(self):
        """ADR-024: duas consultas não ocupam o mesmo horário.

        Cancelada ou remarcada não ocupa horário: o lugar ficou livre e pode ter sido reaproveitado. A busca é
        limitada às consultas que começam até `DURACAO_MAXIMA` minutos antes desta — nenhuma que comece antes
        disso alcança — e a sobreposição é conferida em Python, sem aritmética de intervalo no banco.
        """
        if not (self.inicio and self.duracao) or not self.ocupa_horario:
            return
        vizinhas = (
            Consulta.objects.exclude(pk=self.pk)
            .filter(estado__in=self.OCUPAM_O_HORARIO)
            .filter(inicio__lt=self.fim, inicio__gt=self.inicio - timedelta(minutes=DURACAO_MAXIMA))
            .select_related("caso")
        )
        for outra in vizinhas:
            if outra.fim > self.inicio:
                local = timezone.localtime(outra.inicio)
                raise HorarioOcupado(
                    f"Horário ocupado: já existe sessão de {outra.caso} às {local:%H:%M} de {local:%d/%m}. "
                    "Escolha outro horário ou tire essa sessão da agenda antes.", consulta=outra)


class Desfecho(TenantOwnedModel):
    """Como um atendimento terminou (ADR-049) — e, se o paciente voltou, quando (ADR-055).

    Do **caso**, não do paciente: num casal, o desfecho é do atendimento inteiro. Um caso pode ter vários
    ao longo dos anos — alta, retorno, nova alta —, mas só um **em aberto**, que é o que faz o atendimento
    contar como encerrado.

    O **momento** da desistência não é perguntado: `sessoes_realizadas` conta (ADR-027).
    """

    class Tipo(models.TextChoices):
        ALTA = "ALTA", "Alta"
        DESISTENCIA = "DESISTENCIA", "Desistência"
        ENCAMINHAMENTO = "ENCAMINHAMENTO", "Encaminhamento"
        INTERRUPCAO = "INTERRUPCAO", "Interrupção por quem atende"

    # Os rótulos vão também para o registro de encerramento do prontuário e para os relatórios: por isso falam de
    # quem atende na terceira pessoa, sem gênero, e não com "você" (ADR-166).
    class Iniciativa(models.TextChoices):
        PACIENTE = "PACIENTE", "Da pessoa atendida"
        PSICOLOGO = "PSICOLOGO", "De quem atende"

    # Os dois tipos que já dizem de quem partiu. Alta e encaminhamento podem vir de qualquer lado.
    INICIATIVA_DO_TIPO = {Tipo.DESISTENCIA: Iniciativa.PACIENTE, Tipo.INTERRUPCAO: Iniciativa.PSICOLOGO}

    # `PROTECT`: o desfecho é histórico que a análise usa (ADR-027) — sai só por decisão explícita.
    caso = models.ForeignKey(Caso, on_delete=models.PROTECT, related_name="desfechos")
    tipo = models.CharField("Desfecho", max_length=15, choices=Tipo.choices)
    iniciativa = models.CharField("Iniciativa", max_length=10, choices=Iniciativa.choices)
    data = models.DateField("Data")
    motivo = models.TextField("Motivo", blank=True)
    retomado_em = models.DateField("Retomado em", null=True, blank=True)

    class Meta:
        verbose_name = "Desfecho"
        verbose_name_plural = "Desfechos"
        ordering = ["-data", "-criado_em"]
        constraints = [
            models.UniqueConstraint(
                fields=["caso"], condition=models.Q(retomado_em__isnull=True), name="um_desfecho_em_aberto_por_caso"),
            models.CheckConstraint(
                condition=models.Q(retomado_em__isnull=True) | models.Q(retomado_em__gte=models.F("data")),
                name="retomada_nao_antes_do_desfecho"),
        ]

    def __str__(self) -> str:
        return f"{self.get_tipo_display()} em {self.data:%d/%m/%Y} · {self.caso}"

    def clean(self):
        super().clean()
        exigir_mesmo_dono(self, caso=self.caso if self.caso_id else None)
        esperada = self.INICIATIVA_DO_TIPO.get(self.tipo)
        if esperada and self.iniciativa and self.iniciativa != esperada:
            raise ValidationError({"iniciativa": f"{self.get_tipo_display()} é sempre "
                                                 f"{self.Iniciativa(esperada).label.lower()}."})

    @property
    def sessoes_realizadas(self) -> int:
        """Sessões realizadas até o desfecho, contadas desde a última retomada — o "momento" (ADR-027)."""
        from datetime import datetime, time

        def meia_noite(dia):
            return timezone.make_aware(datetime.combine(dia, time.min))

        consultas = self.caso.consultas.filter(estado=Consulta.Estado.REALIZADA,
                                               inicio__lt=meia_noite(self.data + timedelta(days=1)))
        retomada = (
            self.caso.desfechos.exclude(pk=self.pk)
            .filter(retomado_em__isnull=False, retomado_em__lte=self.data)
            .order_by("-retomado_em").first()
        )
        if retomada:
            consultas = consultas.filter(inicio__gte=meia_noite(retomada.retomado_em))
        return consultas.count()


class EventoGoogle(TenantOwnedModel):
    """O mapa de uma consulta para o evento que a projeta no Google Agenda (E8, ADR-020).

    Existe só enquanto a consulta deve estar no Google; `evento_id` vazio = ainda não criado lá (criação falhou e será
    retentada). Mão única: o Google é projeção — some a linha, apaga-se o evento. Mora em `atendimentos` porque conhece
    `Consulta`; a config (token, calendário, privacidade) e o cliente do Google ficam em `agenda` (regra 5).
    """

    consulta = models.OneToOneField(Consulta, on_delete=models.CASCADE, related_name="evento_google")
    evento_id = models.CharField("Evento no Google", max_length=255, blank=True)
    # O resumo do que foi mandado da última vez: igual ao de agora, não há por que chamar o Google (ADR-160).
    assinatura = models.CharField("Assinatura do que foi mandado", max_length=64, blank=True)
    atualizado_em = models.DateTimeField("Atualizado em", auto_now=True)

    class Meta:
        verbose_name = "Evento no Google"
        verbose_name_plural = "Eventos no Google"

    def __str__(self) -> str:
        return f"{self.consulta} → {self.evento_id or '(pendente)'}"

    def clean(self):
        super().clean()
        exigir_mesmo_dono(self, consulta=self.consulta if self.consulta_id else None)


class SerieGoogle(TenantOwnedModel):
    """O mapa de uma frequência ou de um compromisso para o evento que se repete no Google Agenda (ADR-160).

    A chave é texto — `regra:<id>` ou `compromisso:<id>` — e não chave estrangeira, de propósito: quando a frequência
    ou o compromisso some do banco, a linha fica, e é por ela que a sincronia sabe qual evento apagar lá. Uma chave
    estrangeira levaria a linha junto e deixaria o evento órfão no celular da psicóloga.
    """

    chave = models.CharField("De onde vem", max_length=40)
    evento_id = models.CharField("Evento no Google", max_length=255, blank=True)
    assinatura = models.CharField("Assinatura do que foi mandado", max_length=64, blank=True)
    atualizado_em = models.DateTimeField("Atualizado em", auto_now=True)

    class Meta:
        verbose_name = "Série no Google"
        verbose_name_plural = "Séries no Google"
        constraints = [
            models.UniqueConstraint(fields=["psicologo", "chave"], name="uma_serie_google_por_chave"),
        ]

    def __str__(self) -> str:
        return f"{self.chave} → {self.evento_id or '(pendente)'}"
