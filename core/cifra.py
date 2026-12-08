"""Cifra em repouso para credencial de terceiro guardada no banco (ADR-159).

O caso que trouxe isto é a chave que o Google entrega quando a psicóloga conecta a agenda: com ela, quem a tiver
escreve no calendário do Polaris na conta Google dela. A Política de Dados do Google, que o Polaris aceitou, pede
que isso seja guardado com segurança. O RLS impede que uma psicóloga leia a linha da outra; a cifra cobre o que o
RLS não cobre — um backup que vaza, uma cópia do banco, um SQL rodado com o papel dono.

**Por que a chave vem do `SECRET_KEY`:** é o único segredo que já existe em todo ambiente e nunca vai para o banco.
Uma chave própria seria mais uma variável a configurar e a perder. O custo é consciente: trocar o `SECRET_KEY` torna
ilegível o que foi cifrado antes. Para a chave do Google isso é recuperável — o campo devolve vazio, a sincronia
falha com aviso e a psicóloga conecta de novo (ADR-012: degradar com honestidade). Não use este campo para dado que
não se possa pedir de novo.

Fernet (AES-128-CBC + HMAC-SHA256): cada gravação sai diferente, então **não dá para buscar pelo valor** — o campo só
serve para guardar e ler.
"""

import base64
import hashlib
import logging

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.db import models

log = logging.getLogger(__name__)

# Todo token Fernet começa com o byte de versão 0x80, que em base64 vira "gAAAAA". É o que distingue o texto já
# cifrado do texto puro que existia antes desta cifra.
_PREFIXO_FERNET = "gAAAAA"


def _fernet() -> Fernet:
    # O rótulo separa esta chave de qualquer outro uso do SECRET_KEY: a mesma origem, chaves diferentes.
    bruta = hashlib.sha256(f"polaris:cifra-em-repouso:v1:{settings.SECRET_KEY}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(bruta))


def cifrar(texto: str) -> str:
    if not texto:
        return ""
    return _fernet().encrypt(texto.encode()).decode()


def decifrar(guardado: str) -> str:
    """Devolve o texto puro. O que não foi cifrado volta como está; o que não se consegue decifrar volta vazio."""
    if not guardado:
        return ""
    if not guardado.startswith(_PREFIXO_FERNET):
        # Linha gravada antes da cifra existir. A migração cifra todas; isto só cobre a que escapar dela, que se
        # cifra sozinha na próxima gravação.
        return guardado
    try:
        return _fernet().decrypt(guardado.encode()).decode()
    except InvalidToken:
        log.warning("Valor cifrado ilegível (o SECRET_KEY mudou?). Tratado como vazio; o dono precisa refazê-lo.")
        return ""


class TextoCifrado(models.TextField):
    """`TextField` que grava cifrado e devolve decifrado. Quem usa o model não percebe a diferença."""

    def from_db_value(self, value, expression, connection):
        return decifrar(value) if value is not None else value

    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        if value is None:
            return value
        # Já cifrado não se cifra de novo: o valor passa por aqui também quando o ORM o repete numa gravação.
        return value if value.startswith(_PREFIXO_FERNET) else cifrar(value)
