"""Calculadora de Fator R / pró-labore para o psicólogo PJ (E9).

**Orientação, não cálculo oficial** — o Polaris é receita + inteligência, não o contador (ADR-094). No Simples
Nacional, serviço de psicologia cai no **Anexo III (começa em 6%)** quando o **Fator R ≥ 28%**, e no **Anexo V
(começa em 15,5%)**, bem pior, quando fica abaixo. Fator R = folha dos últimos 12 meses ÷ receita bruta dos últimos
12 meses; para o psicólogo que trabalha sozinho, a "folha" é o **pró-labore**. Esta conta diz o pró-labore mensal
mínimo para alcançar os 28% e manter o Anexo III.

**RBT12 aqui** = a receita **recebida** registrada no Polaris nos 12 meses **fechados** anteriores (os pagamentos de
sessão e mensalidade). Não é a palavra final: se o psicólogo fatura algo por fora, só o contador fecha. Conta pensada
para quem é **PJ**; a decisão de só mostrar para `regime == PJ` é da view.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Sum
from django.utils import timezone

from financeiro.models import Pagamento

LIMIAR = Decimal("0.28")  # Fator R mínimo para o Anexo III (28%)
ANEXO_III = "III"
ANEXO_V = "V"
_CENTAVO = Decimal("0.01")
_QUATRO_CASAS = Decimal("0.0001")


@dataclass
class FatorR:
    rbt12: Decimal                                # receita bruta recebida nos 12 meses fechados (no Polaris)
    meses: int                                    # meses efetivamente somados
    parcial: bool                                 # conta com menos de 12 meses → RBT12 subestima
    pro_labore_minimo: Decimal                    # pró-labore MENSAL mínimo para Fator R = 28%
    pro_labore_informado: Decimal | None = None   # o pró-labore mensal que o psicólogo digitou, se digitou
    fator_r: Decimal | None = None                # Fator R atual, com o pró-labore informado
    anexo: str | None = None                      # "III" ou "V", com o pró-labore informado

    @property
    def tem_faturamento(self) -> bool:
        return self.rbt12 > 0

    @property
    def no_anexo_iii(self) -> bool | None:
        """`True`/`False` quando o pró-labore foi informado; `None` quando não dá para dizer ainda."""
        return None if self.anexo is None else self.anexo == ANEXO_III

    @property
    def fator_r_pct(self) -> Decimal | None:
        """O Fator R em porcentagem para a tela (0.3125 → 31.3)."""
        return None if self.fator_r is None else (self.fator_r * 100).quantize(Decimal("0.1"))


def _janela(hoje: date) -> tuple[date, date]:
    """Os 12 meses **fechados** antes do mês corrente: [1º dia de 12 meses atrás, último dia do mês passado].

    Exclui o mês corrente de propósito — ele ainda não fechou, e entraria subestimando. Ex.: em dez/2026, soma
    dez/2025 a nov/2026.
    """
    primeiro_do_mes = hoje.replace(day=1)
    fim = primeiro_do_mes - timedelta(days=1)
    inicio = date(primeiro_do_mes.year - 1, primeiro_do_mes.month, 1)
    return inicio, fim


def calcular(psicologo, pro_labore_informado: Decimal | None = None, hoje: date | None = None) -> FatorR:
    hoje = hoje or timezone.localdate()
    inicio, fim = _janela(hoje)
    # Pagamento já roda no escopo do tenant (TenantManager) — soma só o faturamento deste psicólogo.
    rbt12 = Pagamento.objects.filter(data__gte=inicio, data__lte=fim).aggregate(t=Sum("valor"))["t"] or Decimal("0")

    # Conta nova: se entrou depois do começo da janela, há menos de 12 meses de histórico — RBT12 subestima.
    entrada = timezone.localtime(psicologo.date_joined).date() if psicologo.date_joined else inicio
    inicio_efetivo = max(inicio, entrada.replace(day=1))
    meses = (fim.year - inicio_efetivo.year) * 12 + (fim.month - inicio_efetivo.month) + 1
    parcial = inicio_efetivo > inicio

    minimo = (LIMIAR * rbt12 / 12).quantize(_CENTAVO, ROUND_HALF_UP) if rbt12 else Decimal("0")

    fator_r = anexo = None
    if pro_labore_informado is not None and rbt12 > 0:
        fator_r = (pro_labore_informado * 12 / rbt12).quantize(_QUATRO_CASAS, ROUND_HALF_UP)
        anexo = ANEXO_III if fator_r >= LIMIAR else ANEXO_V

    return FatorR(rbt12=rbt12, meses=meses, parcial=parcial, pro_labore_minimo=minimo,
                  pro_labore_informado=pro_labore_informado, fator_r=fator_r, anexo=anexo)
