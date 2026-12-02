"""Junta as peças da escrita assistida: quem anonimizar, o que a IA pode saber, e o que ela devolve (ADR-111).

Mora aqui, e não em `ia.py`, porque `ia.py` só sabe falar com a OpenAI — não conhece paciente, sessão nem
psicólogo. A separação é o que permite testar a anonimização e o contexto sem chamar a API, que é justamente o
que não se quer chamar num teste.
"""

import re
from dataclasses import replace

from django.conf import settings
from django.utils import timezone

from atendimentos.models import Consulta
from contas import abordagens as catalogo
from pacientes.models import Paciente
from prontuarios import ia
from prontuarios.models import VersaoProntuario


def nomes_a_esconder(paciente: Paciente, psicologo=None) -> list[str]:
    """Todo nome de pessoa que o sistema conhece em volta deste atendimento.

    Vai tudo: o do paciente, o social, o de cada responsável legal, o de cada contato de emergência, e — de cada
    caso de que ele participa — o das outras pessoas atendidas junto (o par do casal, o familiar) e o do pagador
    de fora. E o do próprio psicólogo: relato falado costuma dizer "eu, Ana, propus", e num documento que a pessoa
    assina por fora, o nome dela no meio do texto é ruído, não informação.

    O par do casal, o contato e o pagador ficaram de fora na primeira versão (ADR-111) e entraram na ADR-153: são
    justamente os nomes que mais aparecem num relato ("a Joana disse que o Pedro..."), e o sistema os conhece.
    """
    pessoas = [paciente]
    nomes: list[str] = []
    for caso in paciente.casos.all():
        pessoas += [outro for outro in caso.pacientes.all() if outro.pk != paciente.pk]
        nomes.append(caso.pagador_nome)
    for pessoa in pessoas:
        nomes += [pessoa.nome, pessoa.nome_social]
        nomes += [responsavel.nome for responsavel in pessoa.responsaveis.all()]
        nomes += [contato.nome for contato in pessoa.contatos_de_emergencia.all()]
    if psicologo is not None:
        nomes.append(getattr(psicologo, "nome_completo", "") or "")
    return list(dict.fromkeys(nome for nome in nomes if (nome or "").strip()))


def contexto_da_sessao(consulta: Consulta, paciente: Paciente, psicologo=None) -> ia.Contexto:
    """O que a IA pode saber: como se trabalha, não com quem.

    Nada aqui identifica ninguém — é abordagem, modalidade, frequência e a contagem de sessões. A contagem entra
    porque "primeira sessão" e "vigésima" pedem registros de evolução diferentes.
    """
    abordagem = ""
    if psicologo is not None:
        abordagem = catalogo.descrever(getattr(psicologo, "abordagens", []) or [],
                                       catalogo.ROTULO_DA_ABORDAGEM,
                                       getattr(psicologo, "abordagem_outra", "") or "")
    recorrencia = consulta.caso.recorrencias.order_by("-inicio").first() if consulta.caso_id else None
    return ia.Contexto(
        abordagem=abordagem,
        modalidade=consulta.get_modalidade_display() if consulta.modalidade else "",
        frequencia=recorrencia.get_frequencia_display().lower() if recorrencia else "sem frequência fixa",
        numero_da_sessao=_quantas_sessoes_ate(consulta, paciente),
    )


def _quantas_sessoes_ate(consulta: Consulta, paciente: Paciente) -> int:
    """Em que número esta sessão está, contando as realizadas deste paciente até a data dela."""
    return Consulta.objects.filter(
        caso__participacoes__paciente=paciente,
        estado=Consulta.Estado.REALIZADA,
        inicio__lte=consulta.inicio,
    ).distinct().count()


def transcrever_sessao(audio, paciente: Paciente, psicologo=None, *, nome: str = "sessao.webm") -> str:
    """Áudio → texto **já sem os nomes que o sistema conhece**.

    A ordem importa: anonimiza logo depois de transcrever, e não na hora de sintetizar. Assim o texto que volta
    para a tela — e que o psicólogo pode revisar antes de gerar o registro — já está limpo.
    """
    bruto = ia.transcrever(audio, nome=nome)
    return ia.anonimizar(bruto, nomes=nomes_a_esconder(paciente, psicologo))


def redigir(relato: str, consulta: Consulta, paciente: Paciente, psicologo=None) -> ia.Redacao:
    """Relato → registro de evolução em partes, com o que a psicóloga precisa conferir (ADR-153).

    Anonimiza **na ida** — o relato pode ter sido digitado à mão — e confere **na volta**: os nomes conhecidos
    passam de novo pela troca (o modelo não deveria devolvê-los, mas a garantia é do código, não dele), e o que
    sobrar com cara de nome próprio vira aviso. Aviso, e não troca: só a psicóloga sabe se "Esperança" é a cidade
    ou o sentimento.
    """
    nomes = nomes_a_esconder(paciente, psicologo)
    limpo = ia.anonimizar(relato, nomes=nomes)
    redacao = ia.sintetizar(limpo, contexto=contexto_da_sessao(consulta, paciente, psicologo))
    if redacao.livre:
        redacao = replace(redacao, livre=ia.anonimizar(redacao.livre, nomes=nomes))
    else:
        redacao = replace(redacao, partes={chave: ia.anonimizar(texto, nomes=nomes)
                                           for chave, texto in redacao.partes.items()})
    return replace(redacao, atencao=redacao.atencao + tuple(avisos_de_sigilo(redacao.texto)))


# Palavras que começam com maiúscula no meio da frase e não são nome de ninguém. Os rótulos de abordagem entram
# porque o registro pode citá-los quando o próprio relato faz a ligação.
_NAO_SAO_NOMES = {"Paciente", "Psicologia", "Conselho", "Federal", "Regional", "Resolução", "Manual", "Código",
                  "Ética", "Deus", "Natal", "Páscoa", "Carnaval", "Brasil"}
_NAO_SAO_NOMES |= {palavra for _, rotulo in catalogo.ABORDAGENS
                   for palavra in re.findall(r"[A-ZÀ-Ý][\wÀ-ÿ]+", rotulo)}
_PALAVRA_COM_MAIUSCULA = re.compile(r"\b[A-ZÀ-Ý][a-zà-ÿ]+")


def possiveis_nomes(texto: str) -> list[str]:
    """Palavras com inicial maiúscula **no meio da frase** — o lugar onde o português só põe nome próprio.

    Começo de frase, de parágrafo e depois de dois-pontos ou aspas fica de fora, porque ali a maiúscula é da
    pontuação. Sigla (tudo maiúsculo) também, porque é serviço ou instituição, não pessoa.
    """
    achados: list[str] = []
    for achado in _PALAVRA_COM_MAIUSCULA.finditer(texto or ""):
        antes = texto[:achado.start()].rstrip()
        if not antes or antes[-1] in ".!?:\n\"“([" or achado.group() in _NAO_SAO_NOMES:
            continue
        if achado.group() not in achados:
            achados.append(achado.group())
    return achados


def avisos_de_sigilo(texto: str) -> list[str]:
    avisos = []
    if "[nome omitido]" in texto:
        avisos.append("O texto ainda diz “[nome omitido]”. Troque pelo papel da pessoa (por exemplo, “um "
                      "familiar”, “a parceira”).")
    nomes = possiveis_nomes(texto)
    if nomes:
        avisos.append("Confira se estas palavras não são nome de pessoa, lugar ou empresa: " + ", ".join(nomes) + ".")
    return avisos


def rodape_de_origem(agora=None) -> str:
    """A linha que marca o texto como rascunho de IA, enquanto ele não foi revisado e confirmado."""
    quando = (agora or timezone.localtime()).strftime("%d/%m/%Y às %H:%M")
    return f"\n\n— Rascunho gerado com apoio de IA em {quando}, a partir do relato do profissional. Revise antes de confirmar."


def quantas_sinteses_no_mes(agora=None) -> int:
    """Quantas sínteses esta conta já pediu no mês corrente.

    Conta pelas **versões de prontuário nascidas de IA**, e não por um contador próprio: contador é estado a
    mais para manter em sincronia, e esta é a mesma informação. Versão apagada deixa de contar, o que é justo —
    ela não existe mais.
    """
    agora = agora or timezone.localtime()
    return VersaoProntuario.objects.filter(
        origem=VersaoProntuario.Origem.IA,
        criado_em__year=agora.year,
        criado_em__month=agora.month,
    ).count()


def teto_do_mes() -> int:
    return int(getattr(settings, "IA_SINTESES_POR_MES", 0) or 0)


def passou_do_teto(agora=None) -> bool:
    teto = teto_do_mes()
    return bool(teto) and quantas_sinteses_no_mes(agora) >= teto
