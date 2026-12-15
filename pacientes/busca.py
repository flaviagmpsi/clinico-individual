"""A busca da lista de pacientes (Etapa 6 da rodada de UX de 2026-12-14).

Acento e maiúscula não importam: "joao" acha "João". A troca é feita **na consulta**, com `translate`, que é do
próprio Postgres — sem extensão nova no banco (`unaccent` seria uma mudança de banco, e esta rodada só permite a do
rascunho automático). CPF e telefone são guardados só com dígitos, então a busca tira a pontuação do que foi digitado
antes de comparar: "123.456" e "123456" acham o mesmo CPF.
"""

import unicodedata

from django.db.models import F, Func, Q, Value
from django.db.models.functions import Lower

from core.formularios import apenas_digitos

# `lower` só garante as letras sem acento em qualquer configuração do banco; as maiúsculas acentuadas vão direto
# para a minúscula sem acento.
_COM_ACENTO = "áàâãäéèêëíìîïóòôõöúùûüçñÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇÑ"
_SEM_ACENTO = "aaaaaeeeeiiiiooooouuuucnaaaaaeeeeiiiiooooouuuucn"
_MINIMO_DE_DIGITOS = 3


def sem_acento(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in decomposto if not unicodedata.combining(c)).lower()


def _sem_acento_no_banco(campo: str) -> Func:
    return Func(Lower(F(campo)), Value(_COM_ACENTO), Value(_SEM_ACENTO), function="translate")


def buscar(pacientes, termo: str):
    """Filtra por nome, nome social, e-mail, CPF e telefone."""
    termo = (termo or "").strip()
    if not termo:
        return pacientes
    texto = sem_acento(termo)
    pacientes = pacientes.annotate(
        _busca_nome=_sem_acento_no_banco("nome"), _busca_social=_sem_acento_no_banco("nome_social"),
        _busca_email=_sem_acento_no_banco("email"))
    filtro = Q(_busca_nome__contains=texto) | Q(_busca_social__contains=texto) | Q(_busca_email__contains=texto)
    digitos = apenas_digitos(termo)
    if len(digitos) >= _MINIMO_DE_DIGITOS:
        filtro |= Q(cpf__contains=digitos) | Q(telefone__contains=digitos)
    return pacientes.filter(filtro)
