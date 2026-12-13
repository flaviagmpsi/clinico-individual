"""O relatório da clínica — mensal ou anual, do próprio psicólogo (E6).

Não é peça nova de cálculo: junta o que os blocos da ADR-103 já derivam (presença, retrato da agenda, resultado
financeiro) num documento só, mais um **perfil demográfico** dos pacientes em atendimento. Tudo só-leitura e só de
dado administrativo (regra 2 do `indicadores`): nada de conteúdo de prontuário.

Dois destinos, um `Relatorio`:
- a tela (`indicadores/relatorios.html`), que mostra os números com a mesma linguagem dos painéis;
- o arquivo (PDF/DOCX), montado por `core.exportacao` a partir de `folha_de` — um relatório **assinado** pelo
  psicólogo, porque é ele quem atesta a própria atividade.

**Degradar com honestidade (ADR-012):** a demografia depende de campos opcionais do cadastro (`genero` é texto
livre; nascimento, cidade e UF podem faltar). O perfil conta só quem tem o dado e mostra "não informado" à parte;
se nada estiver preenchido, a seção se recolhe. O código **não** inventa, agrupa nem padroniza o cadastro — só lê.
"""

import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from django.utils import timezone

from atendimentos.models import Desfecho
from core import exportacao
from indicadores import estatisticas
from indicadores.periodo import MESES_POR_EXTENSO, Periodo
from pacientes.models import Paciente
from pacientes.servicos import pacientes_ativos

# Faixas etárias largas, do jeito que um relatório de clínica fala — não idade a idade.
FAIXAS_ETARIAS = [(0, 17, "Até 17"), (18, 24, "18 a 24"), (25, 34, "25 a 34"),
                  (35, 44, "35 a 44"), (45, 59, "45 a 59"), (60, 200, "60 ou mais")]

# `genero` é texto livre: as variantes mais comuns de f/m viram um rótulo só; o resto é respeitado como foi digitado
# (uma identidade não-binária ou trans não vira "Outro"). "Não informado" é o campo em branco, contado à parte.
_FEMININO = {"f", "fem", "feminino", "feminina", "mulher", "mulher cis", "mulher trans", "cis feminino"}
_MASCULINO = {"m", "masc", "masculino", "homem", "homem cis", "homem trans", "cis masculino"}


def _sem_acento(texto: str) -> str:
    sem = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in sem if not unicodedata.combining(c)).strip().lower()


def _genero_rotulo(bruto: str) -> str:
    normal = _sem_acento(bruto)
    if normal in _FEMININO:
        return "Feminino"
    if normal in _MASCULINO:
        return "Masculino"
    return bruto.strip().capitalize()


@dataclass
class Contagem:
    """Uma distribuição honesta: as categorias com dado, mais quantos ficaram sem ele."""

    itens: list = field(default_factory=list)  # (rótulo, n), do maior para o menor
    sem_dado: int = 0

    @property
    def tem_itens(self) -> bool:
        return bool(self.itens)


@dataclass
class Perfil:
    """Quem a clínica atende, pelos campos do cadastro (ADR-012: só o que está preenchido)."""

    total: int  # pacientes em atendimento considerados
    idade: Contagem
    genero: Contagem
    local: Contagem

    @property
    def tem_algum_dado(self) -> bool:
        return self.idade.tem_itens or self.genero.tem_itens or self.local.tem_itens


@dataclass
class Saida:
    """Um encerramento do período: de qual atendimento, como terminou e por quê (ADR-049)."""

    caso: str
    tipo: str
    iniciativa: str
    motivo: str


@dataclass
class Movimento:
    """Quem entrou e quem saiu no período — e, no ano, quando foram os picos."""

    entradas: int  # novos pacientes (primeira sessão no período)
    saidas: list  # [Saida], encerramentos no período
    saidas_por_tipo: list  # (rótulo do tipo, n), do maior para o menor
    pico_entradas: tuple | None  # (mês por extenso, n) — só no relatório anual
    pico_saidas: tuple | None

    @property
    def total_saidas(self) -> int:
        return len(self.saidas)

    @property
    def tem_movimento(self) -> bool:
        return bool(self.entradas or self.saidas)


@dataclass
class Relatorio:
    periodo: Periodo
    retrato: estatisticas.RetratoDaClinica
    agenda: estatisticas.RetratoDaAgenda
    movimento: Movimento
    financeiro: estatisticas.ResultadoPrevisto
    perfil: Perfil
    gerado_em: datetime

    @property
    def meses_financeiros(self) -> list:
        """(mês por extenso, receitas, despesas, resultado) dos doze meses — a tabela do relatório anual."""
        linhas = []
        for indice, fluxo in enumerate(self.financeiro.fluxos):
            resultado = fluxo.total_receitas - fluxo.total_despesas
            linhas.append((MESES_POR_EXTENSO[indice].capitalize(), fluxo.total_receitas,
                           fluxo.total_despesas, resultado))
        return linhas


def _contar(valores) -> Contagem:
    """De uma lista de rótulos (ou vazios), a distribuição ordenada mais o total de vazios."""
    presentes = [v for v in valores if v]
    contagem: dict = {}
    for valor in presentes:
        contagem[valor] = contagem.get(valor, 0) + 1
    itens = sorted(contagem.items(), key=lambda par: (-par[1], par[0]))
    return Contagem(itens=itens, sem_dado=len(valores) - len(presentes))


def _faixa_etaria(idade: int | None) -> str:
    if idade is None:
        return ""
    for minimo, maximo, rotulo in FAIXAS_ETARIAS:
        if minimo <= idade <= maximo:
            return rotulo
    return ""


def _local(paciente) -> str:
    cidade = (paciente.cidade or "").strip()
    if not cidade:
        return ""
    regiao = (paciente.uf or getattr(paciente, "estado_exterior", "") or "").strip()
    return f"{cidade}/{regiao}" if regiao else cidade


def perfil_dos_pacientes(hoje: date | None = None) -> Perfil:
    """O perfil de quem está em atendimento hoje. Idade calculada na data de geração (ADR-012)."""
    hoje = hoje or timezone.localdate()
    pacientes = list(pacientes_ativos())
    idades = [_faixa_etaria(_idade(p, hoje)) for p in pacientes]
    generos = [_genero_rotulo(p.genero) if (p.genero or "").strip() else "" for p in pacientes]
    locais = [_local(p) for p in pacientes]
    # A faixa etária mantém a ordem das faixas, não a do tamanho — "Até 17, 18 a 24, …" lê como uma régua.
    idade = _contar(idades)
    ordem = {rotulo: posicao for posicao, (_, _, rotulo) in enumerate(FAIXAS_ETARIAS)}
    idade.itens.sort(key=lambda par: ordem.get(par[0], 99))
    return Perfil(total=len(pacientes), idade=idade, genero=_contar(generos), local=_contar(locais))


def _idade(paciente, hoje: date) -> int | None:
    nascimento = paciente.data_nascimento
    if not nascimento:
        return None
    fez = (hoje.month, hoje.day) >= (nascimento.month, nascimento.day)
    return hoje.year - nascimento.year - (0 if fez else 1)


def _mes_de_pico(datas) -> tuple | None:
    """O mês com mais ocorrências no ano, por extenso — ou `None` se não houve nenhuma."""
    contagem = Counter(data.month for data in datas if data)
    if not contagem:
        return None
    mes, n = max(contagem.items(), key=lambda par: (par[1], -par[0]))
    return (MESES_POR_EXTENSO[mes - 1].capitalize(), n)


def movimento_no_periodo(periodo: Periodo) -> Movimento:
    """Entradas (primeira sessão no período) e saídas (desfechos no período). No ano, também os meses de pico."""
    inicio, fim = periodo.primeiro_dia, periodo.ultimo_dia
    entradas = Paciente.objects.filter(data_primeira_sessao__gte=inicio, data_primeira_sessao__lte=fim).count()
    desfechos = (Desfecho.objects.filter(data__gte=inicio, data__lte=fim)
                 .select_related("caso").prefetch_related("caso__pacientes"))
    saidas = [Saida(caso=str(d.caso), tipo=d.get_tipo_display(), iniciativa=d.get_iniciativa_display(),
                    motivo=(d.motivo or "").strip()) for d in desfechos]
    por_tipo = Counter(s.tipo for s in saidas)
    saidas_por_tipo = sorted(por_tipo.items(), key=lambda par: (-par[1], par[0]))
    pico_entradas = pico_saidas = None
    if not periodo.por_mes:
        pico_entradas = _mes_de_pico(
            Paciente.objects.filter(data_primeira_sessao__year=periodo.ano).values_list("data_primeira_sessao", flat=True))
        pico_saidas = _mes_de_pico(
            Desfecho.objects.filter(data__year=periodo.ano).values_list("data", flat=True))
    return Movimento(entradas=entradas, saidas=saidas, saidas_por_tipo=saidas_por_tipo,
                     pico_entradas=pico_entradas, pico_saidas=pico_saidas)


def montar(periodo: Periodo, agora: datetime | None = None) -> Relatorio:
    agora = agora or timezone.now()
    return Relatorio(
        periodo=periodo,
        retrato=estatisticas.retrato_da_clinica(periodo),
        agenda=estatisticas.retrato_da_agenda(periodo),
        movimento=movimento_no_periodo(periodo),
        financeiro=estatisticas.resultado_previsto(periodo, agora),
        perfil=perfil_dos_pacientes(timezone.localdate()),
        gerado_em=agora,
    )


# --- Exportação: a folha que `core.exportacao` transforma em PDF/DOCX -------------------------------------------------

def _dinheiro(valor: Decimal) -> str:
    """"R$ 4.700,00" — ponto de milhar e vírgula decimal, à mão para não depender de locale no servidor."""
    inteiro, centavos = divmod(int(round(valor * 100)), 100)
    negativo = inteiro < 0 or valor < 0
    milhar = f"{abs(inteiro):,}".replace(",", ".")
    return f"{'-' if negativo and (inteiro or centavos) else ''}R$ {milhar},{abs(centavos):02d}"


def _bloco_atendimentos(r: Relatorio) -> str:
    presenca, composicao = r.retrato.presenca, r.retrato.composicao
    percentual = f"{presenca.percentual}%" if presenca.percentual is not None else "—"
    return "\n".join([
        f"Pacientes em atendimento: {r.retrato.pacientes_ativos} "
        f"({composicao.semanais} semanais, {composicao.quinzenais} quinzenais, {composicao.avulsos} avulsos).",
        f"Sessões realizadas: {presenca.presentes} de {presenca.esperadas} esperadas ({percentual} de presença).",
        f"Faltas sem aviso: {presenca.faltas}. Canceladas pelo paciente: {presenca.canceladas_pelo_cliente}.",
        f"Fora da conta de frequência: {presenca.canceladas_pelo_profissional} cancelada(s) por você e "
        f"{presenca.remarcadas} remarcada(s).",
    ])


def _bloco_agenda(r: Relatorio) -> str:
    """ADR-161: só o que foi **feito** — o relatório atesta a atividade, e hora prevista não é hora trabalhada.

    Sessão realizada mais compromisso marcado como trabalho, com as duas partes ditas; no mês, semana a semana (é ali
    que a quinzenal aparece); no ano, mês a mês."""
    horas = r.agenda.horas
    total = horas.total
    unidade = "no mês" if horas.por_mes else "no ano"
    linha = f"Horas trabalhadas {unidade}: {total.texto_feitas}"
    if total.outro_feito:
        linha += f" ({total.texto_sessao_feita} em sessão e {total.texto_outro_feito} em outros trabalhos)"
    linhas = [linha + "."]
    linhas.append("Semana a semana:" if horas.por_mes else "Mês a mês:")
    linhas += [f"{faixa.rotulo}: {faixa.horas.texto_feitas}" for faixa in horas.partes]
    if total.por_registrar:
        linhas.append(f"Há ainda {total.texto_por_registrar} de sessões por registrar neste período; "
                      "entram aqui quando forem registradas.")
    linhas.append("")
    if r.agenda.dia_mais_cheio:
        linhas.append(f"Dia que mais atende: {r.agenda.dia_mais_cheio[0]}.")
    if r.agenda.horario_mais_usado:
        linhas.append(f"Horário mais usado: {r.agenda.horario_mais_usado[0]}.")
    return "\n".join(linhas).rstrip()


def _bloco_movimento(r: Relatorio) -> str:
    m = r.movimento
    por_tipo = ", ".join(f"{tipo}: {n}" for tipo, n in m.saidas_por_tipo)
    linhas = [f"Novos pacientes: {m.entradas}.",
              f"Encerramentos: {m.total_saidas}" + (f" ({por_tipo})." if por_tipo else ".")]
    for saida in m.saidas:
        detalhe = f"- {saida.caso} — {saida.tipo} ({saida.iniciativa})"
        linhas.append(f"{detalhe}: {saida.motivo}" if saida.motivo else detalhe)
    if m.pico_entradas:
        linhas.append(f"Mês de pico de novos pacientes: {m.pico_entradas[0]} ({m.pico_entradas[1]}).")
    if m.pico_saidas:
        linhas.append(f"Mês de pico de encerramentos: {m.pico_saidas[0]} ({m.pico_saidas[1]}).")
    return "\n".join(linhas)


def _bloco_financeiro(r: Relatorio) -> str:
    linhas = [f"Receitas: {_dinheiro(r.financeiro.receitas)}.",
              f"Despesas: {_dinheiro(r.financeiro.despesas)}.",
              f"Resultado: {_dinheiro(r.financeiro.resultado)}."]
    if not r.periodo.por_mes:
        linhas.append("")
        linhas.append("Mês a mês (receitas · despesas · resultado):")
        for mes, receitas, despesas, resultado in r.meses_financeiros:
            linhas.append(f"{mes}: {_dinheiro(receitas)} · {_dinheiro(despesas)} · {_dinheiro(resultado)}")
    return "\n".join(linhas)


def _linha_de_contagem(contagem: Contagem) -> str:
    partes = [f"{rotulo}: {n}" for rotulo, n in contagem.itens]
    if contagem.sem_dado:
        partes.append(f"não informado: {contagem.sem_dado}")
    return "; ".join(partes) if partes else "—"


def _bloco_perfil(r: Relatorio) -> str:
    perfil = r.perfil
    linhas = [f"Pacientes em atendimento: {perfil.total}."]
    if perfil.idade.tem_itens:
        linhas.append(f"Faixa etária — {_linha_de_contagem(perfil.idade)}.")
    if perfil.genero.tem_itens:
        linhas.append(f"Gênero — {_linha_de_contagem(perfil.genero)}.")
    if perfil.local.tem_itens:
        linhas.append(f"Localização — {_linha_de_contagem(perfil.local)}.")
    return "\n".join(linhas)


def folha_de(relatorio: Relatorio, usuario) -> dict:
    """A folha (ADR-078) do relatório: assinada pelo psicólogo, sem traços nem marca de rascunho."""
    blocos = [("Atendimentos e presença", _bloco_atendimentos(relatorio)),
              ("Agenda e horas trabalhadas", _bloco_agenda(relatorio)),
              ("Movimento de pacientes", _bloco_movimento(relatorio)),
              ("Financeiro", _bloco_financeiro(relatorio))]
    if relatorio.perfil.tem_algum_dado:
        blocos.append(("Perfil dos pacientes", _bloco_perfil(relatorio)))

    gerado = timezone.localtime(relatorio.gerado_em)
    data_extensa = f"{gerado.day} de {MESES_POR_EXTENSO[gerado.month - 1]} de {gerado.year}"
    cidade = (getattr(usuario, "cidade", "") or "").strip()
    return {
        "titulo": "RELATÓRIO DE ATIVIDADE",
        "subtitulo": relatorio.periodo.rotulo.capitalize(),
        "timbre": exportacao.timbre_de(usuario),
        "blocos": blocos,
        "local_e_data": f"{cidade}, {data_extensa}" if cidade else data_extensa,
        "assinatura_nome": getattr(usuario, "nome_completo", "") or "",
        "assinatura_crp": f"CRP {usuario.crp}" if getattr(usuario, "crp", "") else "",
        "tracos": False,
        "rascunho": False,
    }


def nome_do_arquivo(periodo: Periodo, formato: str) -> str:
    """"relatorio-2026-11.pdf" / "relatorio-2026.docx" — ordenável e sem acento, para baixar em qualquer sistema."""
    periodo_slug = f"{periodo.ano}-{periodo.mes:02d}" if periodo.por_mes else str(periodo.ano)
    return f"relatorio-{periodo_slug}.{formato}"
