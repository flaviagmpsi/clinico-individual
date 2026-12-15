"""O rascunho que a tela guarda sozinha enquanto a psicóloga escreve (Etapa 6 da rodada de UX de 2026-12-14).

Ver `RascunhoAutomatico`. Três regras:

- **Um por tela**: a anamnese de um paciente, ou o registro de um paciente numa sessão.
- **Some quando a tela é salva** — por qualquer caminho (salvar, confirmar, descartar, a IA que preenche): os
  serviços chamam `apagar`, e a tela nunca oferece de volta um texto mais velho que o salvo.
- **Esquecido, some em 30 dias**, na próxima vez que qualquer rascunho dela for guardado. Assim não é preciso uma
  rotina agendada a mais.
"""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from prontuarios.models import RascunhoAutomatico

DIAS_GUARDADO = 30
_TAMANHO_MAXIMO = 200_000   # caracteres somados; mais que isso não é texto digitado


def de(paciente, consulta=None) -> RascunhoAutomatico | None:
    return RascunhoAutomatico.objects.filter(paciente=paciente, consulta=consulta).first()


@transaction.atomic
def guardar(paciente, consulta, textos: dict[str, str]) -> RascunhoAutomatico:
    textos = {str(k): str(v or "") for k, v in textos.items()}
    if sum(len(v) for v in textos.values()) > _TAMANHO_MAXIMO:
        raise ValueError("Texto grande demais para o rascunho automático.")
    # Um a um, e não `QuerySet.delete()`: assim cada exclusão entra na trilha de auditoria.
    for velho in RascunhoAutomatico.objects.filter(atualizado_em__lt=timezone.now() - timedelta(days=DIAS_GUARDADO)):
        velho.delete()
    rascunho = de(paciente, consulta)
    if rascunho is None:
        rascunho = RascunhoAutomatico(paciente=paciente, consulta=consulta)
    rascunho.textos = textos
    rascunho.save()
    return rascunho


def apagar(paciente, consulta=None) -> None:
    rascunho = de(paciente, consulta)
    if rascunho is not None:
        rascunho.delete()


def guardar_se_mudou(paciente, consulta, textos: dict[str, str], salvos: dict[str, str]) -> RascunhoAutomatico | None:
    """Guarda só o que difere do que está salvo. Igual ao salvo, apaga o rascunho — é o que impede uma gravação
    atrasada, chegada depois do "Salvar", de oferecer de volta um texto que já está salvo."""
    if all((textos.get(n) or "").strip() == (salvos.get(n) or "").strip() for n in textos):
        apagar(paciente, consulta)
        return None
    return guardar(paciente, consulta, textos)
