"""Regras do mapa do caso (E11, ADR-152): quadros, áreas, cartões e setas, e as três vistas do mesmo material.

A fonte é uma só. **Quadro**, **Rede** e **Texto** são jeitos de mostrar e editar os mesmos cartões, por isso
nenhuma vista guarda nada próprio, e a conversão entre elas é feita aqui, por código, sem IA (ADR-148, item 2): o
texto é o que a psicóloga escreveu, organizado; o sistema não redige.
"""

import json
import re
import unicodedata
from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max, QuerySet
from django.utils import timezone

from estudos import analisador, servicos
from estudos.models import Area, Cartao, NotaDeEstudo, Quadro, Seta, TipoDeCartao
from pacientes.models import Paciente

# Ícone e cor de cada tipo. A cor mora no tema (`--mc-<tipo>`, medida antes de entrar); aqui só o nome do ícone.
ICONES = {
    TipoDeCartao.RELATO: "bi-eye",
    TipoDeCartao.HIPOTESE: "bi-lightbulb",
    TipoDeCartao.SINTESE: "bi-intersect",
    TipoDeCartao.PROGNOSTICO: "bi-signpost-2",
    TipoDeCartao.INTERPRETACAO: "bi-key",
    TipoDeCartao.REFERENCIA: "bi-book",
    TipoDeCartao.SUPERVISAO: "bi-question-circle",
    TipoDeCartao.INTERVENCAO: "bi-compass",
    TipoDeCartao.ATITUDE: "bi-person",
    TipoDeCartao.RELACAO: "bi-arrow-left-right",
    TipoDeCartao.LIVRE: "bi-sticky",
}
# A cor do tipo no arquivo `.canvas`: o Obsidian não lê o tema do Polaris, então vai o valor do tema Claro.
CORES_NO_CANVAS = {
    "relato": "#2F5577", "hipotese": "#5B3FC4", "sintese": "#0F6763", "prognostico": "#1D5FA0",
    "interpretacao": "#86307A", "referencia": "#6E5212", "supervisao": "#A3420F", "intervencao": "#2C6B3F",
    "atitude": "#A12C52", "relacao": "#7A4A2A", "livre": "#5E617A",
}
ROTULOS_SUGERIDOS = ["sustenta", "contradiz", "fundamenta", "sugere", "explica", "repete"]
AREAS_DA_FORMULACAO = ["O que observo", "O que penso", "Comigo na sala", "O que fazer"]

MODELO_EM_BRANCO = "branco"
MODELO_FORMULACAO = "formulacao"

# Medidas usadas para arrumar o que o servidor cria (modelo "Formulação", "Transformar em quadro"). A altura real do
# cartão depende do texto e só o navegador sabe; aqui vai uma estimativa, que basta para não sobrepor.
_LARGURA_AREA, _ALTURA_AREA, _VAO = 600, 420, 40
_MARGEM_DA_AREA, _TOPO_DA_AREA = 24, 56
_LINHA_DE_LEITURA = 60


def tipos() -> list[dict]:
    return [{"valor": valor, "rotulo": rotulo, "icone": ICONES[valor]} for valor, rotulo in TipoDeCartao.choices]


def altura_estimada(cartao: Cartao) -> int:
    caracteres_por_linha = max(18, (cartao.largura - 28) // 8)
    linhas = sum(max(1, -(-len(parte) // caracteres_por_linha)) for parte in (cartao.texto or " ").split("\n"))
    return 64 + 21 * min(linhas, 8)


# ---------------------------------------------------------------- quadros

def quadros(paciente: Paciente) -> QuerySet:
    return Quadro.objects.filter(paciente=paciente, arquivado_em__isnull=True)


def quadro_principal(paciente: Paciente) -> Quadro | None:
    return quadros(paciente).filter(principal=True).first()


@transaction.atomic
def criar_quadro(paciente: Paciente, nome: str = "", modelo: str = MODELO_FORMULACAO) -> Quadro:
    """O primeiro quadro do paciente é o principal; os outros ganham o nome que a psicóloga der."""
    principal = not Quadro.objects.filter(paciente=paciente, principal=True).exists()
    quadro = Quadro.objects.create(paciente=paciente, nome=nome or "Quadro do caso", principal=principal)
    if modelo == MODELO_FORMULACAO:
        for posicao, titulo in enumerate(AREAS_DA_FORMULACAO):
            Area.objects.create(quadro=quadro, titulo=titulo, largura=_LARGURA_AREA, altura=_ALTURA_AREA,
                                x=(posicao % 2) * (_LARGURA_AREA + _VAO), y=(posicao // 2) * (_ALTURA_AREA + _VAO))
    return quadro


def renomear_quadro(quadro: Quadro, nome: str) -> Quadro:
    quadro.nome = nome
    quadro.save()
    return quadro


# ---------------------------------------------------------------- cartões

def cartoes_ativos(quadro: Quadro) -> QuerySet:
    return quadro.cartoes.filter(arquivado_em__isnull=True).select_related("nota")


def area_no_ponto(quadro: Quadro, x: int, y: int) -> Area | None:
    """A área que contém o ponto; com áreas sobrepostas, a de cima (a menor) ganha, como no Obsidian."""
    candidatas = [area for area in quadro.areas.all() if area.contem(x, y)]
    return min(candidatas, key=lambda a: a.largura * a.altura, default=None)


def _recalcular_area(cartao: Cartao) -> None:
    centro_x = cartao.x + cartao.largura // 2
    centro_y = cartao.y + 30
    cartao.area = area_no_ponto(cartao.quadro, centro_x, centro_y)


def criar_cartao(quadro: Quadro, texto: str, tipo: str = TipoDeCartao.LIVRE, x: int = 0, y: int = 0,
                 largura: int | None = None) -> Cartao:
    cartao = Cartao(quadro=quadro, texto=texto, tipo=tipo or TipoDeCartao.LIVRE, x=x, y=y,
                    largura=largura or Cartao.LARGURA_PADRAO)
    _recalcular_area(cartao)
    cartao.save()
    return cartao


def editar_cartao(cartao: Cartao, texto: str | None = None, tipo: str | None = None) -> Cartao:
    if texto is not None:
        cartao.texto = texto
    if tipo is not None:
        cartao.tipo = tipo
    cartao.save()
    return cartao


def mover_cartao(cartao: Cartao, x: int, y: int, largura: int | None = None) -> Cartao:
    cartao.x, cartao.y = x, y
    if largura:
        cartao.largura = max(160, min(int(largura), 640))
    _recalcular_area(cartao)
    cartao.save()
    return cartao


def arquivar_cartao(cartao: Cartao) -> None:
    """Sai do quadro e das outras vistas, e continua guardado. As setas dele ficam, e voltam com ele."""
    cartao.arquivado_em = timezone.now()
    cartao.save()


def restaurar_cartao(cartao: Cartao) -> None:
    cartao.arquivado_em = None
    cartao.save()


def _titulo_livre(paciente: Paciente, desejado: str) -> str:
    """Um título de nota válido e sem repetir, a partir do resumo do cartão (que pode ter ":" e afins)."""
    base = re.sub(rf"[{re.escape(analisador.CARACTERES_PROIBIDOS)}]+", " ", desejado)
    base = " ".join(base.replace("…", "").split())[:110] or "Cartão"
    usados = {t.casefold() for t in NotaDeEstudo.objects.filter(paciente=paciente).values_list("titulo", flat=True)}
    titulo, numero = base, 2
    while titulo.casefold() in usados:
        titulo, numero = f"{base} ({numero})", numero + 1
    return titulo


@transaction.atomic
def crescer(cartao: Cartao) -> NotaDeEstudo:
    """O cartão ganha texto longo (ADR-152, item 13): nasce a nota, com o texto do cartão como começo."""
    if cartao.nota_id:
        return cartao.nota
    paciente = cartao.quadro.paciente
    nota, _ = servicos.salvar_nota(paciente, _titulo_livre(paciente, cartao.resumo), cartao.texto)
    cartao.nota = nota
    cartao.save()
    return nota


def colocar_nota(quadro: Quadro, nota: NotaDeEstudo, x: int, y: int) -> Cartao:
    """Uma nota da gaveta vai para o quadro. Se ela já está num cartão, o cartão é o mesmo: nota e cartão são um."""
    if hasattr(nota, "cartao"):
        cartao = nota.cartao
        if cartao.arquivado_em is None and cartao.quadro_id == quadro.pk:
            return cartao
        # Arquivado, ou em outro quadro: volta ao quadro aberto, no ponto onde foi solto.
        cartao.quadro, cartao.arquivado_em, cartao.x, cartao.y = quadro, None, x, y
        # As setas do quadro antigo não fazem sentido aqui. Uma a uma, e não em lote: a exclusão em lote não passa
        # pela trilha de auditoria (ADR-057).
        for seta in [*cartao.setas_de_saida.all(), *cartao.setas_de_entrada.all()]:
            seta.delete()
        _recalcular_area(cartao)
        cartao.save()
        return cartao
    cartao = Cartao(quadro=quadro, nota=nota, texto=nota.titulo, x=x, y=y)
    _recalcular_area(cartao)
    cartao.save()
    return cartao


def gaveta(paciente: Paciente) -> list[dict]:
    """As notas do paciente: as que cresceram de um cartão e as da v1 que ainda não estão em nenhum quadro."""
    itens = []
    for nota in servicos.notas_ativas(paciente).select_related("cartao__quadro").order_by("-atualizado_em"):
        cartao = getattr(nota, "cartao", None)
        no_quadro = cartao is not None and cartao.arquivado_em is None
        itens.append({"id": nota.pk, "titulo": nota.titulo, "cartao": cartao.pk if no_quadro else None,
                      "quadro": cartao.quadro_id if no_quadro else None})
    return itens


# ---------------------------------------------------------------- setas

def criar_seta(quadro: Quadro, origem: Cartao, destino: Cartao, rotulo: str = "",
               sentido: str = Seta.Sentido.IDA, duvida: bool = False) -> Seta:
    return Seta.objects.create(quadro=quadro, origem=origem, destino=destino, rotulo=rotulo,
                               sentido=sentido or Seta.Sentido.IDA, duvida=duvida)


def editar_seta(seta: Seta, rotulo: str | None = None, sentido: str | None = None,
                duvida: bool | None = None) -> Seta:
    if rotulo is not None:
        seta.rotulo = rotulo
    if sentido:
        seta.sentido = sentido
    if duvida is not None:
        seta.duvida = duvida
    seta.save()
    return seta


def apagar_seta(seta: Seta) -> None:
    # A seta se apaga, ao contrário do cartão: é a ligação entre dois pensamentos, não um pensamento. A trilha
    # registra a exclusão (Auditado), e o que ela ligava continua no quadro.
    seta.delete()


def rotulos_usados(quadro: Quadro) -> list[str]:
    """Os rótulos já usados pela psicóloga neste paciente primeiro, depois as sugestões que faltarem."""
    usados = (Seta.objects.filter(quadro__paciente=quadro.paciente).exclude(rotulo="")
              .values_list("rotulo", flat=True).distinct())
    vistos, lista = set(), []
    for rotulo in [*usados, *ROTULOS_SUGERIDOS]:
        if rotulo.casefold() not in vistos:
            vistos.add(rotulo.casefold())
            lista.append(rotulo)
    return lista[:16]


# ---------------------------------------------------------------- áreas

def criar_area(quadro: Quadro, titulo: str, x: int, y: int, largura: int = _LARGURA_AREA,
               altura: int = _ALTURA_AREA) -> Area:
    area = Area.objects.create(quadro=quadro, titulo=titulo, x=x, y=y, largura=largura, altura=altura)
    _reagrupar(quadro)
    return area


def editar_area(area: Area, titulo: str | None = None, recolhida: bool | None = None) -> Area:
    if titulo is not None:
        area.titulo = titulo
    if recolhida is not None:
        area.recolhida = recolhida
    area.save()
    return area


@transaction.atomic
def mover_area(area: Area, x: int, y: int, largura: int | None = None, altura: int | None = None) -> Area:
    """Arrastar a área leva os cartões dela junto; mudar o tamanho pode pôr cartões para dentro ou para fora."""
    dx, dy = x - area.x, y - area.y
    area.x, area.y = x, y
    if largura:
        area.largura = max(240, int(largura))
    if altura:
        area.altura = max(120, int(altura))
    area.save()
    if dx or dy:
        for cartao in area.cartoes.all():
            cartao.x += dx
            cartao.y += dy
            cartao.save()
    _reagrupar(area.quadro)
    return area


def remover_area(area: Area) -> None:
    """A moldura sai; os cartões ficam onde estão, sem área. Nada do que a psicóloga escreveu se perde."""
    quadro = area.quadro
    area.delete()
    _reagrupar(quadro)


def _reagrupar(quadro: Quadro) -> None:
    for cartao in quadro.cartoes.all():
        antes = cartao.area_id
        _recalcular_area(cartao)
        if cartao.area_id != antes:
            cartao.save()


# ---------------------------------------------------------------- o estado, para a tela

def estado(quadro: Quadro) -> dict:
    """Tudo o que a tela do quadro precisa, num dicionário que vira JSON. As três vistas leem daqui."""
    cartoes = list(cartoes_ativos(quadro))
    ids = {c.pk for c in cartoes}
    setas = [s for s in quadro.setas.all() if s.origem_id in ids and s.destino_id in ids]
    return {
        "quadro": {"id": quadro.pk, "nome": quadro.nome, "principal": quadro.principal},
        "areas": [{"id": a.pk, "titulo": a.titulo, "x": a.x, "y": a.y, "largura": a.largura, "altura": a.altura,
                   "recolhida": a.recolhida} for a in quadro.areas.all()],
        "cartoes": [_cartao_em_dict(c) for c in cartoes],
        "setas": [_seta_em_dict(s) for s in setas],
        "ligacoes_de_nota": _ligacoes_entre_notas(cartoes),
    }


def _cartao_em_dict(c: Cartao) -> dict:
    return {"id": c.pk, "tipo": c.tipo, "texto": c.texto, "resumo": c.resumo, "x": c.x, "y": c.y,
            "largura": c.largura, "area": c.area_id, "nota": c.nota_id,
            "nota_titulo": c.nota.titulo if c.nota_id else ""}


def _seta_em_dict(s: Seta) -> dict:
    return {"id": s.pk, "origem": s.origem_id, "destino": s.destino_id, "rotulo": s.rotulo,
            "sentido": s.sentido, "duvida": s.duvida}


def _ligacoes_entre_notas(cartoes: list[Cartao]) -> list[dict]:
    """As `[[ligações]]` do texto longo entre dois cartões do quadro: aparecem na Rede, tracejadas (ADR-152, 10)."""
    por_nota = {c.nota_id: c.pk for c in cartoes if c.nota_id}
    if not por_nota:
        return []
    from estudos.models import Ligacao  # import tardio: o índice da v1 só interessa quando há nota no quadro
    pares = set()
    for origem, destino in (Ligacao.objects.filter(origem_id__in=por_nota, destino_nota_id__in=por_nota)
                            .values_list("origem_id", "destino_nota_id")):
        if origem != destino:
            pares.add((por_nota[origem], por_nota[destino]))
    return [{"origem": o, "destino": d} for o, d in sorted(pares)]


# ---------------------------------------------------------------- quadro → texto

@dataclass
class Paragrafo:
    cartao: Cartao
    ligacoes: list[str] = field(default_factory=list)

    @property
    def tipo_rotulo(self) -> str:
        return TipoDeCartao(self.cartao.tipo).label


@dataclass
class Secao:
    titulo: str
    area: Area | None
    paragrafos: list[Paragrafo]


def em_ordem_de_leitura(itens: list, x=lambda i: i.x, y=lambda i: i.y) -> list:
    """De cima para baixo e, na mesma faixa, da esquerda para a direita — a ordem em que se lê um quadro.

    "Mesma faixa" tem folga: quem arrasta à mão nunca alinha dois cartões no mesmo pixel.
    """
    restantes = sorted(itens, key=lambda i: (y(i), x(i)))
    ordem = []
    while restantes:
        topo = y(restantes[0])
        faixa = [i for i in restantes if y(i) - topo < _LINHA_DE_LEITURA]
        ordem += sorted(faixa, key=x)
        restantes = [i for i in restantes if i not in faixa]
    return ordem


def linha_de_ligacao(seta: Seta, outro: Cartao) -> str:
    rotulo = (seta.rotulo or "Liga a")
    rotulo = rotulo[:1].upper() + rotulo[1:]
    seta_txt = "↔" if seta.sentido == Seta.Sentido.AMBOS else "→"
    return (f"{rotulo} {seta_txt} {outro.resumo}" + (" (sem direção)" if seta.sentido == Seta.Sentido.NENHUM else "")
            + (" (dúvida)" if seta.duvida else ""))


def em_secoes(quadro: Quadro) -> list[Secao]:
    """O quadro como texto: cada área um título, cada cartão um parágrafo, cada seta uma linha no fim dele."""
    cartoes = list(cartoes_ativos(quadro))
    por_id = {c.pk: c for c in cartoes}
    saidas: dict[int, list[str]] = {}
    for seta in quadro.setas.all():
        if seta.origem_id in por_id and seta.destino_id in por_id:
            saidas.setdefault(seta.origem_id, []).append(linha_de_ligacao(seta, por_id[seta.destino_id]))

    secoes = []
    for area in em_ordem_de_leitura(list(quadro.areas.all())):
        dentro = [c for c in cartoes if c.area_id == area.pk]
        secoes.append(Secao(area.titulo, area, [Paragrafo(c, saidas.get(c.pk, [])) for c in em_ordem_de_leitura(dentro)]))
    soltos = [c for c in cartoes if c.area_id is None]
    if soltos:
        secoes.append(Secao("Fora das áreas", None,
                            [Paragrafo(c, saidas.get(c.pk, [])) for c in em_ordem_de_leitura(soltos)]))
    return secoes


def texto_corrido(quadro: Quadro) -> str:
    """O quadro inteiro em texto simples. Voltar com ele pelo "Transformar em quadro" refaz o mesmo desenho."""
    partes = []
    for secao in em_secoes(quadro):
        if secao.area is not None:
            partes.append(f"# {secao.titulo}")
        for paragrafo in secao.paragrafos:
            corpo = f"{paragrafo.tipo_rotulo}: {paragrafo.cartao.texto}"
            partes.append("\n".join([corpo, *paragrafo.ligacoes]))
    return "\n\n".join(partes) + "\n"


# ---------------------------------------------------------------- texto → quadro

def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn").casefold()


# O nome de cada tipo, e os atalhos que uma pessoa escreveria no começo do parágrafo.
_PREFIXOS = {_sem_acento(rotulo): valor for valor, rotulo in TipoDeCartao.choices}
_PREFIXOS.update({_sem_acento(apelido): valor for apelido, valor in [
    ("Relato", "relato"), ("Observação", "relato"), ("Referência", "referencia"), ("Teoria", "referencia"),
    ("Supervisão", "supervisao"), ("Para a supervisão", "supervisao"), ("Intervenção", "intervencao"),
    ("Atitude clínica", "atitude"), ("Minha atitude", "atitude"), ("Relação", "relacao"),
]})
_TIPO_NO_COMECO = re.compile(r"^\**\s*([^:*\n]{3,40}?)\s*\**\s*:\s*\**\s*", re.U)
# Só flecha conta como seta: o travessão "—" é comum em prosa e viraria ligação por engano.
_LINHA_DE_SETA = re.compile(r"^\s*(.{0,60}?)\s*(→|->|↔|<->)\s*(.+?)\s*$")
_TITULO_DE_AREA = re.compile(r"^\s*#{1,6}\s+(.+?)\s*#*\s*$")
_DUVIDA = re.compile(r"\s*\((?:dúvida|duvida)\)", re.I)
_SEM_DIRECAO = re.compile(r"\s*\(sem dire(?:ç|c)(?:ã|a)o\)", re.I)


@dataclass
class SetaLida:
    rotulo: str
    alvo: str
    sentido: str = Seta.Sentido.IDA
    duvida: bool = False
    destino: object = None  # índice do parágrafo novo (int) ou cartão que já existia (Cartao); None = não achado


@dataclass
class CartaoLido:
    tipo: str
    texto: str
    setas: list[SetaLida] = field(default_factory=list)

    @property
    def tipo_rotulo(self) -> str:
        return TipoDeCartao(self.tipo).label

    @property
    def resumo(self) -> str:
        return Cartao(texto=self.texto).resumo


@dataclass
class AreaLida:
    titulo: str | None
    cartoes: list[CartaoLido] = field(default_factory=list)


@dataclass
class Previa:
    areas: list[AreaLida]

    @property
    def cartoes(self) -> list[CartaoLido]:
        return [c for a in self.areas for c in a.cartoes]

    @property
    def setas(self) -> list[SetaLida]:
        return [s for c in self.cartoes for s in c.setas]

    @property
    def nao_achadas(self) -> list[SetaLida]:
        return [s for s in self.setas if s.destino is None]


def _ler_paragrafo(bloco: str) -> CartaoLido:
    linhas = bloco.split("\n")
    setas = []
    while len(linhas) > 1 and _LINHA_DE_SETA.match(linhas[-1]):
        setas.insert(0, linhas.pop())
    texto = "\n".join(linhas).strip()
    tipo = TipoDeCartao.LIVRE
    achado = _TIPO_NO_COMECO.match(texto)
    if achado and _sem_acento(achado.group(1)) in _PREFIXOS:
        tipo = _PREFIXOS[_sem_acento(achado.group(1))]
        texto = texto[achado.end():].strip()
    lidas = []
    for linha in setas:
        m = _LINHA_DE_SETA.match(linha)
        alvo, duvida = m.group(3), bool(_DUVIDA.search(m.group(3)))
        sentido = "ambos" if m.group(2) in ("↔", "<->") else ("nenhum" if _SEM_DIRECAO.search(alvo) else "ida")
        rotulo = m.group(1).strip()
        lidas.append(SetaLida("" if _sem_acento(rotulo) == "liga a" else rotulo.lower(),
                              _SEM_DIRECAO.sub("", _DUVIDA.sub("", alvo)).strip(), sentido, duvida))
    # `[[ligação]]` no meio do texto também vira seta; no cartão fica só a palavra, sem os colchetes.
    for referencia in analisador.ligacoes(texto):
        lidas.append(SetaLida("", referencia.alvo))
    texto = re.sub(r"\[\[([^\[\]\n|]+?)(?:\|([^\[\]\n]+))?\]\]", lambda m: m.group(2) or m.group(1), texto)
    return CartaoLido(tipo, texto, lidas)


def ler_texto(texto: str, quadro: Quadro | None = None) -> Previa:
    """Divide um texto corrido em áreas e cartões (ADR-152, item 3). Não grava nada: é a prévia."""
    areas = [AreaLida(None)]
    for bloco in re.split(r"\n\s*\n", (texto or "").replace("\r\n", "\n").strip()):
        linhas = [linha for linha in bloco.strip().split("\n") if linha.strip()]
        while linhas and _TITULO_DE_AREA.match(linhas[0]):
            areas.append(AreaLida(_TITULO_DE_AREA.match(linhas.pop(0)).group(1)[:80]))
        if linhas:
            cartao = _ler_paragrafo("\n".join(linhas))
            if cartao.texto:
                areas[-1].cartoes.append(cartao)
    if not areas[0].cartoes:
        areas.pop(0)
    previa = Previa(areas)
    _resolver_alvos(previa, list(cartoes_ativos(quadro)) if quadro else [])
    return previa


def _mesma_coisa(alvo: str, resumo: str) -> bool:
    a, r = _sem_acento(alvo).rstrip("…. "), _sem_acento(resumo).rstrip("…. ")
    return bool(a) and (a == r or (len(a) >= 4 and r.startswith(a)))


def _resolver_alvos(previa: Previa, existentes: list[Cartao]) -> None:
    novos = previa.cartoes
    for seta in previa.setas:
        seta.destino = next((i for i, c in enumerate(novos) if _mesma_coisa(seta.alvo, c.resumo)), None)
        if seta.destino is None:
            seta.destino = next((c for c in existentes if _mesma_coisa(seta.alvo, c.resumo)), None)


def _fundo_do_quadro(quadro: Quadro) -> int:
    fundos = [a.y + a.altura for a in quadro.areas.all()]
    fundos += [c.y + altura_estimada(c) for c in cartoes_ativos(quadro)]
    return max(fundos) + 80 if fundos else 0


@transaction.atomic
def gravar_texto(quadro: Quadro, texto: str) -> Previa:
    """Grava a prévia: as áreas lado a lado embaixo do que já existe, os cartões em duas colunas dentro delas."""
    previa = ler_texto(texto, quadro)
    topo = _fundo_do_quadro(quadro)
    criados: list[Cartao] = []
    x = 0
    for lida in previa.areas:
        coluna_alturas = [0, 0]
        posicoes = []
        for cartao in lida.cartoes:
            coluna = coluna_alturas.index(min(coluna_alturas))
            posicoes.append((coluna, coluna_alturas[coluna]))
            coluna_alturas[coluna] += altura_estimada(Cartao(texto=cartao.texto)) + 20
        altura = max(_ALTURA_AREA, _TOPO_DA_AREA + max(coluna_alturas) + _MARGEM_DA_AREA)
        if lida.titulo:
            Area.objects.create(quadro=quadro, titulo=lida.titulo, x=x, y=topo, largura=_LARGURA_AREA, altura=altura)
        for cartao, (coluna, deslocamento) in zip(lida.cartoes, posicoes):
            cx = x + _MARGEM_DA_AREA + coluna * (Cartao.LARGURA_PADRAO + 2 * _MARGEM_DA_AREA)
            criados.append(criar_cartao(quadro, cartao.texto, cartao.tipo, cx, topo + _TOPO_DA_AREA + deslocamento))
        x += _LARGURA_AREA + _VAO
    for cartao_lido, cartao in zip(previa.cartoes, criados):
        for seta in cartao_lido.setas:
            destino = criados[seta.destino] if isinstance(seta.destino, int) else seta.destino
            if destino is not None and destino.pk != cartao.pk:
                criar_seta(quadro, cartao, destino, seta.rotulo, seta.sentido, seta.duvida)
    return previa


def cartao_na_area(quadro: Quadro, area: Area | None, texto: str, tipo: str = TipoDeCartao.LIVRE) -> Cartao:
    """Escrever na vista Texto: o parágrafo novo vira cartão embaixo do último da área (que cresce, se precisar)."""
    if area is None:
        return criar_cartao(quadro, texto, tipo, 0, _fundo_do_quadro(quadro))
    dentro = list(cartoes_ativos(quadro).filter(area=area))
    y = max((c.y + altura_estimada(c) + 20 for c in dentro), default=area.y + _TOPO_DA_AREA)
    if y + 140 > area.y + area.altura:
        fundo_antigo = area.y + area.altura
        area.altura = y + 140 - area.y
        area.save()
        _abrir_espaco_embaixo(area, fundo_antigo, area.y + area.altura - fundo_antigo)
    return criar_cartao(quadro, texto, tipo, area.x + _MARGEM_DA_AREA, y)


def _abrir_espaco_embaixo(area: Area, fundo_antigo: int, quanto: int) -> None:
    """A área que cresce empurra para baixo as que estão embaixo dela, como num documento.

    Sem isso, a área crescida cobriria a de baixo e o cartão escrito em "O que observo" cairia em "Comigo na sala".
    Desce primeiro a mais baixa, para nenhuma passar por cima de outra no caminho.
    """
    embaixo = [a for a in area.quadro.areas.exclude(pk=area.pk)
               if a.y >= fundo_antigo - _VAO and a.x < area.x + area.largura and a.x + a.largura > area.x]
    for outra in sorted(embaixo, key=lambda a: a.y, reverse=True):
        mover_area(outra, outra.x, outra.y + quanto)


# ---------------------------------------------------------------- arquivos

def iniciais(nome: str) -> str:
    partes = [p for p in nome.split() if p.casefold() not in {"da", "de", "do", "das", "dos", "e"}]
    return " ".join(p[0].upper() + "." for p in partes) or "Paciente"


def trocar_nome_por_iniciais(texto: str, paciente: Paciente) -> str:
    """O nome do paciente sai como iniciais no arquivo da supervisão (ADR-152, item 12).

    Troca o nome inteiro, o nome social e cada parte com 3 letras ou mais. Outros nomes (família, colegas) o
    sistema não conhece aqui, e a tela de baixar avisa disso.
    """
    trocar = iniciais(paciente.nome)
    nomes = {paciente.nome, getattr(paciente, "nome_social", "") or ""}
    partes = {p for n in nomes for p in n.split() if len(p) >= 3 and p.casefold() not in {"das", "dos"}}
    for alvo in sorted(nomes | partes, key=len, reverse=True):
        if alvo:
            texto = re.sub(rf"(?<!\w){re.escape(alvo)}(?!\w)", trocar, texto, flags=re.I)
    return texto


def folha_do_texto(quadro: Quadro, usuario, com_nome: bool = False) -> dict:
    """A vista Texto como folha de `core.exportacao` (PDF e DOCX), para levar à supervisão."""
    paciente = quadro.paciente
    quem = paciente.nome if com_nome else iniciais(paciente.nome)
    blocos = []
    for secao in em_secoes(quadro):
        texto = "\n\n".join("\n".join([f"{p.tipo_rotulo}: {p.cartao.texto}", *p.ligacoes]) for p in secao.paragrafos)
        if not com_nome:
            texto = trocar_nome_por_iniciais(texto, paciente)
        blocos.append((secao.titulo, texto or "(sem cartões)"))
    return {
        "titulo": "ESTUDO DE CASO",
        "subtitulo": f"{quem} · {quadro.nome} · uso pessoal, não é prontuário · {timezone.localdate():%d/%m/%Y}",
        "blocos": blocos,
        "assinatura_nome": usuario.nome_completo or usuario.email,
        "assinatura_crp": f"CRP {usuario.crp}",
    }


def json_canvas(quadro: Quadro) -> str:
    """O quadro no formato aberto JSON Canvas 1.0, que o Obsidian abre (EC-29)."""
    nos = [{"id": f"area-{a.pk}", "type": "group", "label": a.titulo, "x": a.x, "y": a.y,
            "width": a.largura, "height": a.altura} for a in quadro.areas.all()]
    cartoes = list(cartoes_ativos(quadro))
    for c in cartoes:
        no = {"id": f"cartao-{c.pk}", "x": c.x, "y": c.y, "width": c.largura, "height": altura_estimada(c),
              "color": CORES_NO_CANVAS[c.tipo]}
        if c.nota_id:
            no.update(type="file", file=servicos.nome_de_arquivo(c.nota))
        else:
            no.update(type="text", text=f"**{TipoDeCartao(c.tipo).label}**\n\n{c.texto}")
        nos.append(no)
    ids = {c.pk for c in cartoes}
    arestas = []
    for s in quadro.setas.all():
        if s.origem_id in ids and s.destino_id in ids:
            aresta = {"id": f"seta-{s.pk}", "fromNode": f"cartao-{s.origem_id}", "toNode": f"cartao-{s.destino_id}",
                      "fromEnd": "arrow" if s.sentido == Seta.Sentido.AMBOS else "none",
                      "toEnd": "none" if s.sentido == Seta.Sentido.NENHUM else "arrow"}
            rotulo = s.rotulo + (" (dúvida)" if s.duvida else "")
            if rotulo.strip():
                aresta["label"] = rotulo.strip()
            arestas.append(aresta)
    return json.dumps({"nodes": nos, "edges": arestas}, ensure_ascii=False, indent=1)


def validar(funcao, *args, **kwargs):
    """Roda um serviço e devolve (resultado, erro em português) — a tela mostra o erro sem derrubar nada."""
    try:
        return funcao(*args, **kwargs), ""
    except ValidationError as erro:
        mensagens = erro.message_dict.values() if hasattr(erro, "error_dict") else [erro.messages]
        return None, " ".join(m for lista in mensagens for m in lista)
