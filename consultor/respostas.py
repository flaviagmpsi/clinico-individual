"""Responder a pergunta da psicóloga só com o acervo, e conferir por código antes de mostrar (ADR-149).

O caminho, nesta ordem, e cada passo por um motivo:

1. **Teto do mês** (`CONSULTOR_PERGUNTAS_POR_MES`) — conferido antes de tudo, para não gastar nada à toa.
2. **Tirar os nomes** que o sistema conhece (pacientes, nomes sociais, responsáveis, contatos de emergência) —
   por código, antes de a pergunta sair da máquina (ADR-111, CFP: cartilha de IA, P&R 9). O que se guarda e o que
   se envia é a versão **sem** nomes; a original não fica em lugar nenhum.
3. **Buscar** os trechos (`consultor/busca.py`).
4. **Redigir** com a IA, que recebe só a pergunta limpa e os trechos numerados, e devolve JSON.
5. **Conferir** o que voltou: toda referência [n] tem de existir, e toda citação entre aspas tem de estar,
   letra por letra, no trecho. Se algo não bate, a resposta é descartada e vira "não encontrei" — ferramentas
   jurídicas com citação ainda erram 1 em cada 6 respostas (Stanford, 2025); a trava é nossa, não do modelo.
6. Quando não encontra, **sempre** diz a quem perguntar (decisão de 2026-12-02).

Falha de IA nunca derruba a tela (ADR-012): sem IA, a psicóloga recebe os trechos mais próximos e o aviso de que
a resposta escrita não saiu.
"""

import json
import re
from dataclasses import dataclass, field

from django.conf import settings
from django.utils import timezone

from consultor import busca, ia, rede_local, roteamento
from consultor.models import Conversa, OrientacoesDaCuradoria, Pergunta
from core.anonimizacao import SUBSTITUTO, anonimizar

TRECHOS_PARA_A_IA = 10
TRECHOS_SEM_IA = 3
_TAMANHO_DO_TITULO = 80

A_QUEM_PERGUNTAR_PADRAO = "a Orientação Técnica (COF) do seu CRP"
# Quem decide o assunto é a IA (campo "tema" do JSON): escolher pelo primeiro trecho achado mandava uma dúvida de
# ética "procurar um contador" quando a busca, por palavra, trazia antes uma trilha de imposto (visto em teste).
A_QUEM_POR_TEMA = {
    "etica": A_QUEM_PERGUNTAR_PADRAO,
    "imposto": "um contador",
    "clinico": "a sua supervisão",
}
A_QUEM_PERGUNTAR_SEM_PISTA = ("a Orientação Técnica (COF) do seu CRP, para ética e documentos; um contador, para "
                              "imposto; ou a sua supervisão, para o caso clínico")

INSTRUCOES = """Você é o Consultor do Polaris, que responde dúvidas profissionais de psicólogas brasileiras.

Responda SOMENTE com base nos trechos numerados que vêm junto da pergunta. Regras:
1. Use apenas o que os trechos dizem. Nunca complete com conhecimento próprio, nem para dar exemplo.
2. Toda frase que afirma algo termina com o número do trecho em que se apoia, entre colchetes: [1] ou [2][3].
3. Se reproduzir palavras exatas de um trecho, ponha-as entre aspas e copie-as sem mudar nenhuma letra.
4. Se os trechos respondem só a uma parte da pergunta, responda essa parte e diga, numa frase sem número, o que os
   trechos não cobrem. Só devolva "encontrou": false e "resposta": "" quando nenhum trecho ajudar em nada.
   Não seja tímida: quando a regra do trecho se aplica ao caso, afirme a conclusão ("Sim, é obrigatório…", "Não
   pode…", "Use a declaração…"). Se um trecho diz que algo é obrigatório para o psicólogo, isso vale para a
   psicóloga autônoma também. Só aponte o que falta quando a falta mudar a resposta; não termine toda resposta com
   "os trechos não esclarecem".
5. Não dê diagnóstico, não diga qual conduta clínica adotar com um paciente e não calcule o imposto de ninguém.
   Se a pergunta pedir isso, diga só o que os trechos estabelecem como regra.
6. Português do Brasil, direto, sem introdução nem despedida, em até 120 palavras. Trate a leitora por "você".
7. Não escreva nome próprio de pessoa. Se aparecer "[nome omitido]", mantenha assim.
8. Diga também de que assunto é a pergunta, no campo "tema": "etica" (ética, sigilo, CRP, documentos, prontuário,
   atendimento on-line, dados pessoais), "imposto" (imposto, INSS, CNPJ, burocracia), "clinico" (como conduzir um
   caso, técnica, diagnóstico) ou "outro".
9. Pode vir junto a "Conversa até aqui". Use-a só para entender a pergunta atual (por exemplo, "e se eu for CNPJ?"
   continua o assunto anterior). As afirmações da resposta continuam vindo só dos trechos.
10. Só indique livro, autor ou material de leitura que esteja num dos trechos. Nunca indique por conhecimento
   próprio, nem um livro conhecido.

Devolva só JSON, neste formato: {"encontrou": true, "tema": "etica", "resposta": "texto com as referências [1]"}"""



def instrucoes() -> str:
    """As travas, fixas no código, e por baixo delas as orientações da curadora (ADR-162, item 5).

    As travas vêm primeiro e dizem que valem acima de tudo; e a conferência por código (`conferir`) derruba a
    resposta sem fonte mesmo que uma orientação peça o contrário.
    """
    orientacoes = OrientacoesDaCuradoria.vigente()
    if not orientacoes:
        return INSTRUCOES
    return (f"{INSTRUCOES}\n\nOrientações da curadora do Polaris. Siga-as no tom, no foco e na forma de responder. "
            f"As regras numeradas acima valem sempre, mesmo que alguma orientação diga o contrário:\n{orientacoes}")


_REFERENCIA = re.compile(r"\[(\d{1,2})\]")
_CITACAO_LITERAL = re.compile(r"[\"“]([^\"“”]{15,})[\"”]")


class TetoAtingido(Exception):
    """A conta já fez as perguntas do mês."""


@dataclass
class Redacao:
    encontrou: bool
    resposta: str = ""
    fontes: list[dict] = field(default_factory=list)
    a_quem_perguntar: str = ""
    aviso: str = ""
    chamou_a_ia: bool = False


# --- teto ---------------------------------------------------------------------------------------------------------
def teto_do_mes() -> int:
    return int(getattr(settings, "CONSULTOR_PERGUNTAS_POR_MES", 0) or 0)


def perguntas_no_mes(agora=None) -> int:
    """Quantas perguntas a conta do contexto fez neste mês (o `TenantManager` já filtra pela conta)."""
    agora = timezone.localtime(agora or timezone.now())
    inicio = agora.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return Pergunta.objects.filter(criado_em__gte=inicio).count()


def restam_no_mes() -> int:
    return max(teto_do_mes() - perguntas_no_mes(), 0)


# --- nomes ----------------------------------------------------------------------------------------------------------
def nomes_da_conta() -> list[str]:
    """Todo nome de pessoa atendida que a conta tem cadastrado. Só os nomes: nada mais do paciente é lido."""
    from pacientes.models import ContatoDeEmergencia, Paciente, ResponsavelLegal

    nomes: list[str] = []
    for nome, social in Paciente.objects.values_list("nome", "nome_social"):
        nomes += [nome, social]
    nomes += ResponsavelLegal.objects.values_list("nome", flat=True)
    nomes += ContatoDeEmergencia.objects.values_list("nome", flat=True)
    return [nome for nome in nomes if (nome or "").strip()]


def tirar_nomes(texto: str, nomes: list[str]) -> tuple[str, int]:
    """O texto sem os nomes, e quantos foram tirados (para o aviso "Tirei o nome de 1 paciente")."""
    limpo = anonimizar(texto, nomes=nomes)
    return limpo, max(limpo.count(SUBSTITUTO) - texto.count(SUBSTITUTO), 0)


# --- a resposta ----------------------------------------------------------------------------------------------------
def _cartao(trecho, numero: int) -> dict:
    documento = trecho.documento
    return {
        "n": numero,
        "citacao": trecho.citacao,
        "documento": documento.titulo,
        "caminho": trecho.caminho,
        "texto": trecho.texto,
        "url": documento.fonte_url,
        "revogado": documento.revogado,
        "em_revisao": documento.em_revisao,
        "trecho_id": trecho.pk,
        # ADR-162: a regra da curadoria que contradiz uma norma leva a norma junto, sempre.
        "conflitos": documento.conflitos,
    }


def _a_quem(trechos, tema: str | None = None, do_assunto: str = "") -> str:
    """O do assunto roteado manda (ADR-162: a curadora diz a quem perguntar); depois o tema da IA; sem IA, o do
    assunto do trecho mais próximo."""
    if do_assunto:
        return do_assunto
    if tema is not None:
        return A_QUEM_POR_TEMA.get(tema, A_QUEM_PERGUNTAR_SEM_PISTA)
    if not trechos:
        return A_QUEM_PERGUNTAR_SEM_PISTA
    return trechos[0].documento.area.a_quem_perguntar or A_QUEM_PERGUNTAR_PADRAO


def tema_da_resposta(bruto: str) -> str | None:
    """O assunto que a IA atribuiu à pergunta, quando o JSON veio legível; senão, None."""
    try:
        dados = json.loads(bruto)
    except (TypeError, ValueError):
        return None
    return str(dados.get("tema") or "outro") if isinstance(dados, dict) else None


def _pedido(pergunta: str, trechos, historico=()) -> str:
    blocos = []
    if historico:
        blocos.append("Conversa até aqui (só para entender a pergunta atual):")
        for anterior, resposta in historico:
            blocos.append(f"- Pergunta: {anterior}\n  Resposta: {resposta or '(não encontrada nas fontes)'}")
        blocos.append("")
    blocos += [f"Pergunta: {pergunta}", "", "Trechos:"]
    for numero, trecho in enumerate(trechos, 1):
        onde = f" ({trecho.caminho})" if trecho.caminho else ""
        blocos.append(f"[{numero}] {trecho.citacao}{onde}\n{trecho.texto}")
    return "\n\n".join(blocos)


def _normalizar(texto: str) -> str:
    return " ".join(texto.replace("“", '"').replace("”", '"').split()).casefold()


class RespostaSemApoio(ValueError):
    """O que a IA devolveu não se apoia nos trechos — vira "não encontrei"."""


def conferir(bruto: str, trechos) -> tuple[bool, str, list[dict]]:
    """Confere a resposta da IA contra os trechos e devolve (encontrou, resposta renumerada, cartões citados).

    Renumera as fontes na ordem em que aparecem (a IA pode citar só o [4] e o [2]; a psicóloga vê [1] e [2]).
    """
    try:
        dados = json.loads(bruto)
    except (TypeError, ValueError) as erro:
        raise RespostaSemApoio("A resposta não veio no formato combinado.") from erro
    if not isinstance(dados, dict) or not dados.get("encontrou"):
        return False, "", []
    resposta = str(dados.get("resposta") or "").strip()
    citados = [int(n) for n in _REFERENCIA.findall(resposta)]
    if not resposta or not citados:
        raise RespostaSemApoio("A resposta não citou nenhuma fonte.")
    if any(n < 1 or n > len(trechos) for n in citados):
        raise RespostaSemApoio("A resposta citou uma fonte que não recebeu.")

    usados = list(dict.fromkeys(citados))
    textos_usados = [_normalizar(trechos[n - 1].texto) for n in usados]
    for literal in _CITACAO_LITERAL.findall(resposta):
        if not any(_normalizar(literal) in texto for texto in textos_usados):
            raise RespostaSemApoio("A resposta pôs entre aspas um texto que não está nas fontes.")

    novo_numero = {antigo: novo for novo, antigo in enumerate(usados, 1)}
    resposta = _REFERENCIA.sub(lambda achado: f"[{novo_numero[int(achado.group(1))]}]", resposta)
    cartoes = [_cartao(trechos[antigo - 1], novo) for antigo, novo in novo_numero.items()]
    return True, resposta, cartoes


def com_caput(trechos: list) -> list:
    """Junta, logo depois de cada parágrafo achado, o caput do artigo dele — quando a busca não o trouxe.

    Parágrafo sem caput não se entende: a busca trouxe o "§ 1º" da Lei 13.819 (o que é violência autoprovocada),
    mas não o caput (quem é obrigado a notificar), e a IA recusou com razão (visto em teste). O caput é o trecho
    do mesmo documento cujo rótulo é o artigo sozinho ("Art. 6º") ou a primeira parte dele.
    """
    from consultor.models import Trecho

    vistos = {trecho.pk for trecho in trechos}
    resultado = []
    for trecho in trechos:
        resultado.append(trecho)
        artigo = (trecho.rotulo or "").split(",")[0].strip()
        if not artigo.startswith("Art.") or artigo == trecho.rotulo:
            continue
        caput = (Trecho.objects.select_related("documento")
                 .filter(documento=trecho.documento, rotulo__in=[artigo, f"{artigo} (parte 1)"])
                 .order_by("ordem").first())
        if caput is not None and caput.pk not in vistos:
            vistos.add(caput.pk)
            resultado.append(caput)
    return resultado


def _buscar_na_conversa(pergunta_limpa: str, historico, rota: roteamento.Rota | None = None) -> list:
    """Os trechos para a pergunta de agora: várias buscas no assunto escolhido, juntas por posição (RRF).

    - **A pergunta como foi escrita.**
    - **A pergunta traduzida para a língua das normas** (`ia.consultas_de_busca`). A auditoria de 2026-12-02 mostrou
      que, em 31 de 76 perguntas de ética e documentos, a busca nem entregava o artigo certo: "um papel para provar
      que veio à sessão" não tem nenhuma palavra da "declaração" da Res. 06/2019.
    - **Na conversa, a pergunta somada à anterior.** "E se eu abrir CNPJ?" só se entende com ela; e, juntando por
      posição, o trecho da pergunta de agora nunca some quando o assunto muda.

    Todas ficam dentro do assunto que o roteamento escolheu (ADR-162); sem rota, no acervo inteiro.
    """
    rota = rota or roteamento.Rota()
    trechos: dict = {}

    def ids(consulta):
        achados = busca.buscar(consulta.replace(SUBSTITUTO, " "), limite=TRECHOS_PARA_A_IA, areas=rota.areas,
                               tipos=rota.tipos).resultados
        trechos.update({r.trecho.pk: r.trecho for r in achados})
        return [r.trecho.pk for r in achados]

    listas = [ids(pergunta_limpa)]
    for consulta in ia.consultas_de_busca(pergunta_limpa):
        listas.append(ids(consulta))
    if historico:
        listas.append(ids(f"{historico[-1][0]} {pergunta_limpa}"))
    return [trechos[i] for i, _ in busca.fundir(*listas)[:TRECHOS_PARA_A_IA]]


def redigir(pergunta_limpa: str, historico=(), rota: roteamento.Rota | None = None) -> Redacao:
    """A resposta para uma pergunta **já sem nomes**. Nunca levanta exceção por causa da IA.

    `historico` são as últimas (pergunta, resposta) da mesma conversa — já sem nomes, como foram guardadas. Sem ele,
    "e se eu for CNPJ?" chegava sozinho e não achava nada (reclamação da Flávia, 2026-12-02).
    """
    # A busca não vê o "[nome omitido]": a palavra "nome" dele puxava para cima o artigo que fala de "nome
    # completo e CRP" (achado no teste). A IA recebe a pergunta inteira, com o marcador, para entender a frase.
    # O assunto decide onde buscar (ADR-162). "E se for CNPJ?" só se entende com a pergunta anterior, que vai junto.
    if rota is None:   # o chat da curadora já decidiu o assunto junto com "é regra?" (`regras.entender`)
        rota = roteamento.rotear(" ".join([*(anterior for anterior, _ in historico[-1:]), pergunta_limpa]))
    trechos = _buscar_na_conversa(pergunta_limpa, historico, rota)
    if not trechos and (rota.areas or rota.tipos):
        trechos = _buscar_na_conversa(pergunta_limpa, historico)   # no assunto não achou: o acervo inteiro
    trechos = com_caput(trechos)
    if not trechos:
        return Redacao(encontrou=False, a_quem_perguntar=_a_quem([], do_assunto=rota.a_quem_perguntar))

    if not ia.disponivel():
        return Redacao(
            encontrou=False, a_quem_perguntar=_a_quem(trechos, do_assunto=rota.a_quem_perguntar),
            fontes=[_cartao(t, n) for n, t in enumerate(trechos[:TRECHOS_SEM_IA], 1)],
            aviso="A resposta escrita não está disponível agora. Estes são os trechos do acervo mais próximos da "
                  "sua pergunta — leia a fonte.")
    try:
        bruto = ia.redigir(instrucoes(), _pedido(pergunta_limpa, trechos, historico))
    except ia.IAIndisponivel:
        return Redacao(
            encontrou=False, a_quem_perguntar=_a_quem(trechos, do_assunto=rota.a_quem_perguntar),
            fontes=[_cartao(t, n) for n, t in enumerate(trechos[:TRECHOS_SEM_IA], 1)],
            aviso="Não consegui falar com a IA agora. Estes são os trechos do acervo mais próximos da sua "
                  "pergunta — leia a fonte, ou pergunte de novo daqui a pouco.")
    a_quem = _a_quem(trechos, tema_da_resposta(bruto), rota.a_quem_perguntar)
    try:
        encontrou, resposta, fontes = conferir(bruto, trechos)
    except RespostaSemApoio:
        return Redacao(encontrou=False, a_quem_perguntar=a_quem, chamou_a_ia=True)
    if not encontrou:
        return Redacao(encontrou=False, a_quem_perguntar=a_quem, chamou_a_ia=True)
    return Redacao(encontrou=True, resposta=resposta, fontes=fontes, chamou_a_ia=True)


TURNOS_DE_MEMORIA = 3
_TAMANHO_DA_MEMORIA = 400


def historico_da(conversa: Conversa | None) -> list[tuple[str, str]]:
    """As últimas perguntas e respostas da conversa, sem os números de fonte, para a IA entender a continuação."""
    if conversa is None:
        return []
    ultimas = list(conversa.perguntas.order_by("-criado_em", "-id")[:TURNOS_DE_MEMORIA])[::-1]
    return [(p.texto, _REFERENCIA.sub("", p.resposta)[:_TAMANHO_DA_MEMORIA].strip()) for p in ultimas]


def perguntar(texto: str, *, conversa: Conversa | None = None) -> Pergunta:
    """Registra a pergunta da conta do contexto e a responde. Levanta `TetoAtingido` se o mês acabou."""
    if teto_do_mes() and perguntas_no_mes() >= teto_do_mes():
        raise TetoAtingido
    limpo, quantos = tirar_nomes(" ".join(texto.split()), nomes_da_conta())
    redacao = redigir(limpo, historico_da(conversa))
    # Por código, e com a pergunta já sem nomes: a IA não escreve o que existe na cidade (`rede_local.py`).
    quadro_da_cidade = rede_local.montar(limpo)
    if conversa is None:
        titulo = limpo if len(limpo) <= _TAMANHO_DO_TITULO else limpo[:_TAMANHO_DO_TITULO - 1].rstrip() + "…"
        conversa = Conversa.objects.create(titulo=titulo)
    pergunta = Pergunta.objects.create(
        conversa=conversa, texto=limpo, nomes_retirados=quantos, encontrou=redacao.encontrou,
        resposta=redacao.resposta, fontes=redacao.fontes, a_quem_perguntar=redacao.a_quem_perguntar,
        aviso=redacao.aviso, chamou_a_ia=redacao.chamou_a_ia, rede_local=quadro_da_cidade)
    conversa.save(update_fields=["atualizado_em"])   # sobe na lista "Suas conversas"
    return pergunta
