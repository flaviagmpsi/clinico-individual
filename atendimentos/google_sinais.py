"""Liga as mudanças da agenda ao Google (ADR-160), sem `agenda` precisar saber que o Google existe.

Frequência, compromisso e férias moram em `agenda`, e `agenda` não conhece `atendimentos` (regra 5). Em vez de um
gancho em cada lugar que salva — tela de compromisso, desfecho, troca de horário, exclusão de paciente —, este app
escuta o `post_save` e o `post_delete` dos três. A exclusão em cascata de um paciente também dispara o `post_delete`,
e é assim que a série dele sai do Google.

Sem escopo de psicólogo (migração, comando sem dono) não há de quem seja o Google: nada a fazer.
"""

from django.db.models.signals import post_delete, post_save

from agenda.models import Compromisso, Pausa, Recorrencia
from core import contexto


def _com_dono(funcao):
    def receptor(sender, instance, **kwargs):
        if contexto.atual() is not None and not kwargs.get("raw"):
            funcao(instance)
    return receptor


def _regra(instance):
    from atendimentos import google_sync
    google_sync.ao_mudar_regra(instance.pk)


def _compromisso(instance):
    from atendimentos import google_sync
    google_sync.ao_mudar_compromisso(instance.pk)


def _pausa(instance):
    from atendimentos import google_sync
    google_sync.ao_mudar_pausa()


_RECEPTORES = {Recorrencia: _com_dono(_regra), Compromisso: _com_dono(_compromisso), Pausa: _com_dono(_pausa)}


def ligar() -> None:
    for modelo, receptor in _RECEPTORES.items():
        post_save.connect(receptor, sender=modelo, dispatch_uid=f"google-salvar-{modelo.__name__}")
        post_delete.connect(receptor, sender=modelo, dispatch_uid=f"google-apagar-{modelo.__name__}")
