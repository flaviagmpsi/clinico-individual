"""O pagamento — registrado pelo psicólogo, sempre (ADR-035, ADR-062, ADR-063).

O que é **devido** não é gravado: é calculado da condição de cobrança e das consultas cobradas
(`financeiro.servicos`). Gravado é só o que o psicólogo informa — quanto recebeu, quando e como. Assim, corrigir
uma consulta ou uma condição de cobrança muda o devido sem deixar cobrança órfã para trás.

Cada pagamento é de **uma** referência, nunca das duas:
- **mês** — a mensalidade daquele mês;
- **consulta** — a sessão, para quem paga por sessão.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from atendimentos.models import Consulta
from core.formatos import reais
from core.models import TenantOwnedModel, exigir_mesmo_dono
from financeiro import carne_leao
from pacientes.models import Caso


class Pagamento(TenantOwnedModel):
    class Forma(models.TextChoices):
        PIX = "PIX", "Pix"
        CARTAO = "CARTAO", "Cartão"
        DINHEIRO = "DINHEIRO", "Dinheiro"
        TRANSFERENCIA = "TRANSFERENCIA", "Transferência"

    # `PROTECT`: pagamento é histórico financeiro. Apagar o caso ou a consulta não pode levá-lo junto em silêncio.
    caso = models.ForeignKey(Caso, on_delete=models.PROTECT, related_name="pagamentos")
    mes_referencia = models.DateField(
        "Mês de referência", null=True, blank=True, help_text="Primeiro dia do mês da mensalidade.")
    consulta = models.ForeignKey(
        Consulta, on_delete=models.PROTECT, null=True, blank=True, related_name="pagamentos",
        verbose_name="Sessão")
    valor = models.DecimalField("Valor", max_digits=10, decimal_places=2,
                                validators=[MinValueValidator(Decimal("0.01"))])
    data = models.DateField("Pago em")
    forma = models.CharField("Forma de pagamento", max_length=13, choices=Forma.choices)
    observacao = models.TextField("Observação", blank=True)
    # ADR-132: emitir o recibo (Receita Saúde) é obrigação legal do psicólogo, e é fácil esquecer na correria. O
    # registro do pagamento pergunta se o recibo já saiu; marcado "não", vira um lembrete que some quando ele
    # voltar e disser que emitiu. `default=True` para os pagamentos que já existiam não nascerem como pendência.
    recibo_emitido = models.BooleanField("Recibo emitido", default=True)

    class Meta:
        verbose_name = "Pagamento"
        verbose_name_plural = "Pagamentos"
        ordering = ["-data", "-criado_em"]
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(mes_referencia__isnull=False, consulta__isnull=True)
                           | models.Q(mes_referencia__isnull=True, consulta__isnull=False)),
                name="pagamento_de_um_mes_ou_de_uma_sessao",
            ),
        ]

    def __str__(self) -> str:
        return f"{reais(self.valor)} em {self.data:%d/%m/%Y} · {self.caso}"

    def clean(self):
        super().clean()
        exigir_mesmo_dono(
            self,
            caso=self.caso if self.caso_id else None,
            consulta=self.consulta if self.consulta_id else None,
        )
        if self.consulta_id and self.caso_id and self.consulta.caso_id != self.caso_id:
            raise ValidationError("A sessão pertence a outro atendimento.")
        if self.consulta_id and not self.consulta.cobrada:
            raise ValidationError("Falta remarcada não é cobrada e não recebe pagamento.")
        if self.mes_referencia and self.mes_referencia.day != 1:
            raise ValidationError({"mes_referencia": "O mês de referência é guardado pelo primeiro dia do mês."})


class Despesa(TenantOwnedModel):
    """O que o psicólogo gasta com a clínica — descrita por ele, em texto livre (ADR-083).

    **Uma despesa mensal é uma linha só.** "Aluguel da sala, todo dia 5" não vira doze registros: as ocorrências de
    cada mês são **calculadas** (`financeiro.despesas`), como a sessão prevista e a cobrança. Gravado é só o que o
    psicólogo informa — a despesa, e a **baixa** de cada mês em que ele a pagou. Parar de pagar é pôr `fim`; mudar o
    valor é encerrar a antiga e cadastrar a nova, para o mês já pago não mudar de preço sozinho.
    """

    descricao = models.CharField("Despesa", max_length=120)
    # ADR-099: a categoria é o que o carnê-leão reconhece; a descrição continua sendo o nome que o psicólogo dá.
    # As opções e o que cada uma significa moram em `financeiro.carne_leao` — quando a Receita mudar, muda-se lá.
    categoria = models.CharField("Categoria", max_length=30, choices=carne_leao.ESCOLHAS,
                                 default=carne_leao.PADRAO)
    valor = models.DecimalField("Valor", max_digits=10, decimal_places=2,
                                validators=[MinValueValidator(Decimal("0.01"))])
    # Na despesa de um mês só, é a data de vencimento. Na mensal, é o **primeiro** vencimento: o dia vale para
    # todos os meses seguintes (em mês mais curto, o último dia).
    vencimento = models.DateField("Vencimento")
    mensal = models.BooleanField("Repete todo mês", default=False)
    fim = models.DateField("Último mês", null=True, blank=True,
                           help_text="Só para despesa mensal que acabou: o último mês em que ela aparece.")

    class Meta:
        verbose_name = "Despesa"
        verbose_name_plural = "Despesas"
        ordering = ["vencimento", "descricao"]

    def __str__(self) -> str:
        return f"{self.descricao} · {reais(self.valor)}"

    @property
    def categoria_do_carne_leao(self) -> carne_leao.Categoria:
        return carne_leao.categoria(self.categoria)

    @property
    def deduz(self) -> bool:
        return self.categoria_do_carne_leao.deduz

    def clean(self):
        super().clean()
        if self.fim and not self.mensal:
            raise ValidationError({"fim": "Só despesa mensal tem último mês."})
        if self.fim and self.vencimento and self.fim < self.vencimento.replace(day=1):
            raise ValidationError({"fim": "O último mês não pode ser anterior ao primeiro vencimento."})


class BaixaDeDespesa(TenantOwnedModel):
    """"Paguei": a despesa de um mês, marcada como paga. O valor fica aqui — é o que saiu do caixa naquele mês."""

    # `PROTECT`: baixa é histórico financeiro, como o pagamento. Despesa com baixa se encerra, não se apaga.
    despesa = models.ForeignKey(Despesa, on_delete=models.PROTECT, related_name="baixas")
    mes = models.DateField("Mês", help_text="Primeiro dia do mês da ocorrência.")
    pago_em = models.DateField("Pago em")
    valor = models.DecimalField("Valor pago", max_digits=10, decimal_places=2,
                                validators=[MinValueValidator(Decimal("0.01"))])

    class Meta:
        verbose_name = "Baixa de despesa"
        verbose_name_plural = "Baixas de despesa"
        constraints = [
            models.UniqueConstraint(fields=["despesa", "mes"], name="uma_baixa_por_despesa_por_mes"),
        ]

    def __str__(self) -> str:
        return f"{self.despesa.descricao} · {self.mes:%m/%Y} · pago em {self.pago_em:%d/%m/%Y}"

    def clean(self):
        super().clean()
        exigir_mesmo_dono(self, despesa=self.despesa if self.despesa_id else None)
        if self.mes and self.mes.day != 1:
            raise ValidationError({"mes": "O mês é guardado pelo primeiro dia."})


class ReceitaExterna(TenantOwnedModel):
    """Um ganho do psicólogo que **não** vem da clínica particular (ADR-136): supervisão, ONG, CLT, outro bico.

    Não é cálculo como a cobrança do paciente — é lançado à mão, porque o sistema não tem como derivá-lo de
    consulta nenhuma. Espelha a `Despesa` do outro lado do caixa: uma renda mensal (salário CLT, supervisão fixa)
    é **uma linha** que aparece todo mês; o que ela rende em cada mês é calculado (`financeiro.receitas_externas`),
    e gravado é só o `RecebimentoExterno` ("recebi") de cada mês.

    `entra_no_carne_leao` separa o que é tributável como autônomo (supervisão) do que já foi tributado na fonte
    (CLT) — para a previsão de imposto não misturar rendas de regimes diferentes. Não há cálculo de imposto ainda;
    o campo guarda a verdade para quando houver.
    """

    descricao = models.CharField("Trabalho", max_length=120,
                                 help_text="De onde vem o ganho: supervisão, a ONG, o emprego CLT, um bico.")
    valor = models.DecimalField("Valor", max_digits=10, decimal_places=2,
                                validators=[MinValueValidator(Decimal("0.01"))])
    forma = models.CharField("Forma de recebimento", max_length=13, choices=Pagamento.Forma.choices)
    # Data prevista/limite para receber. Na renda mensal, é o **primeiro** recebimento previsto: o dia vale para
    # os meses seguintes (em mês mais curto, o último dia). Mesma semântica de `Despesa.vencimento`.
    vencimento = models.DateField("Previsto para receber em")
    mensal = models.BooleanField("Repete todo mês", default=False)
    fim = models.DateField("Último mês", null=True, blank=True,
                           help_text="Só para ganho mensal que acabou: o último mês em que ele aparece.")
    entra_no_carne_leao = models.BooleanField(
        "Entra no carnê-leão", default=True,
        help_text="Marque se é renda de autônomo (supervisão, bico). Desmarque o que já é tributado na fonte, "
                  "como salário CLT.")
    observacao = models.TextField("Observação", blank=True)

    class Meta:
        verbose_name = "Receita externa"
        verbose_name_plural = "Receitas externas"
        ordering = ["vencimento", "descricao"]

    def __str__(self) -> str:
        return f"{self.descricao} · {reais(self.valor)}"

    def clean(self):
        super().clean()
        if self.fim and not self.mensal:
            raise ValidationError({"fim": "Só ganho mensal tem último mês."})
        if self.fim and self.vencimento and self.fim < self.vencimento.replace(day=1):
            raise ValidationError({"fim": "O último mês não pode ser anterior ao primeiro recebimento."})


class RecebimentoExterno(TenantOwnedModel):
    """"Recebi": a receita externa de um mês, marcada como recebida. O valor fica aqui — é o que entrou no caixa."""

    receita = models.ForeignKey(ReceitaExterna, on_delete=models.PROTECT, related_name="recebimentos")
    mes = models.DateField("Mês", help_text="Primeiro dia do mês da ocorrência.")
    recebido_em = models.DateField("Recebido em")
    valor = models.DecimalField("Valor recebido", max_digits=10, decimal_places=2,
                                validators=[MinValueValidator(Decimal("0.01"))])

    class Meta:
        verbose_name = "Recebimento externo"
        verbose_name_plural = "Recebimentos externos"
        constraints = [
            models.UniqueConstraint(fields=["receita", "mes"], name="um_recebimento_por_receita_por_mes"),
        ]

    def __str__(self) -> str:
        return f"{self.receita.descricao} · {self.mes:%m/%Y} · recebido em {self.recebido_em:%d/%m/%Y}"

    def clean(self):
        super().clean()
        exigir_mesmo_dono(self, receita=self.receita if self.receita_id else None)
        if self.mes and self.mes.day != 1:
            raise ValidationError({"mes": "O mês é guardado pelo primeiro dia."})


class MensalidadeQuitada(TenantOwnedModel):
    """Um mês de mensalidade dado como quitado à mão, mesmo sem o pagamento cobrir o valor cheio (ADR-133).

    O caso: o paciente começou no meio do mês e, por combinação, paga só metade neste primeiro mês. O psicólogo
    registra o que recebeu (R$ 150), e o sistema, que calcula a mensalidade cheia (R$ 300), mostraria R$ 150
    pendentes — uma dívida que não existe. Este registro diz "este mês está resolvido": o saldo some, e o que já
    foi pago continua no faturamento, intacto.

    É derivado nada: a mensalidade continua sendo cálculo (ADR-062). Isto é só uma marca por mês, e some ao ser
    reaberta — caso tenha sido dada como quitada por engano.
    """

    caso = models.ForeignKey(Caso, on_delete=models.CASCADE, related_name="mensalidades_quitadas")
    mes_referencia = models.DateField("Mês", help_text="Primeiro dia do mês da mensalidade.")

    class Meta:
        verbose_name = "Mensalidade quitada à mão"
        verbose_name_plural = "Mensalidades quitadas à mão"
        constraints = [
            models.UniqueConstraint(fields=["caso", "mes_referencia"], name="uma_quitacao_por_caso_por_mes"),
        ]

    def __str__(self) -> str:
        return f"{self.caso} · {self.mes_referencia:%m/%Y} quitada à mão"

    def clean(self):
        super().clean()
        exigir_mesmo_dono(self, caso=self.caso if self.caso_id else None)
        if self.mes_referencia and self.mes_referencia.day != 1:
            raise ValidationError({"mes_referencia": "O mês é guardado pelo primeiro dia."})


class AjusteDeMensalidade(TenantOwnedModel):
    """O valor de **um mês** de mensalidade trocado por um período — as férias, por exemplo (ADR-157).

    A psicóloga decide se recebe nas férias; o Polaris não decide por ela, porque cada uma combina de um jeito.
    Quando ela diz que não recebe, a tela sugere o valor de cada mês atingido pela proporção das sessões que
    caíram no período, e ela confirma ou troca. Gravado é o valor final de cada mês, junto do período que o
    motivou — para a ficha dizer de onde ele veio.

    **Volta sozinho:** é uma linha por mês. O mês seguinte não tem ajuste, e a mensalidade volta a ser a combinada
    sem ninguém lembrar. Não mexe na condição de cobrança (ADR-002), que continua dizendo o combinado.
    """

    caso = models.ForeignKey(Caso, on_delete=models.CASCADE, related_name="ajustes_de_mensalidade")
    mes_referencia = models.DateField("Mês", help_text="Primeiro dia do mês da mensalidade.")
    valor = models.DecimalField("Valor neste mês", max_digits=10, decimal_places=2,
                                validators=[MinValueValidator(Decimal("0"))])
    periodo_inicio = models.DateField("Período de")
    periodo_fim = models.DateField("Período até")

    class Meta:
        verbose_name = "Ajuste temporário de mensalidade"
        verbose_name_plural = "Ajustes temporários de mensalidade"
        ordering = ["mes_referencia"]
        constraints = [
            models.UniqueConstraint(fields=["caso", "mes_referencia"], name="um_ajuste_por_caso_por_mes"),
            models.CheckConstraint(condition=models.Q(periodo_fim__gte=models.F("periodo_inicio")),
                                   name="ajuste_periodo_fim_nao_antes_do_inicio"),
        ]

    def __str__(self) -> str:
        return f"{self.caso} · {self.mes_referencia:%m/%Y} · {reais(self.valor)}"

    def clean(self):
        super().clean()
        exigir_mesmo_dono(self, caso=self.caso if self.caso_id else None)
        if self.mes_referencia and self.mes_referencia.day != 1:
            raise ValidationError({"mes_referencia": "O mês é guardado pelo primeiro dia."})
