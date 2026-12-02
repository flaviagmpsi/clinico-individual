"""O painel — a tela que responde "o que eu preciso fazer agora?" (ADR-027, ADR-061, ADR-069, ADR-072).

Mora em `indicadores`, que depende de todos os apps e de quem ninguém depende (regra 2). Até a Rodada 39 vivia em
`core`, importando domínio — exceção que a regra 1 não permite e que sai com este app.
"""

from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import Http404, HttpResponse
from django.views.generic import TemplateView

from django.utils import timezone

from contas.boas_vindas import PASSOS as PASSOS_BOAS_VINDAS
from core import exportacao
from indicadores import estatisticas, periodo, relatorios
from indicadores.servicos import montar_painel


class Vitrine(LoginRequiredMixin, TemplateView):
    """A vitrine de componentes (ADR-140, guia §13): cada peça do tema, nos dois temas e densidades, com texto
    fictício. Depois da migração, é a referência visual — e, como usa as mesmas classes do `_tema.html`, muda junto
    com elas. Só para conta logada."""

    template_name = "vitrine.html"

    def get_context_data(self, **kwargs):
        # Os tipos de cartão do mapa do caso vêm da fonte única (`estudos.quadro`), não de uma lista copiada aqui.
        from estudos.quadro import tipos
        return {**super().get_context_data(**kwargs),
                "vitrine_tipos_de_cartao": [(t["valor"], t["rotulo"], t["icone"]) for t in tipos()]}


class Painel(LoginRequiredMixin, TemplateView):
    template_name = "painel.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        # E1: a estrela de abertura aparece uma vez, logo depois de entrar. Lida aqui e consumida (pop) para não repetir.
        contexto["mostrar_abertura"] = self.request.session.pop("mostrar_abertura", False)
        painel = montar_painel()
        pendencias = painel.pendencias
        agora = timezone.now()
        # A próxima sessão do dia: a primeira ainda por acontecer. É o que a tela destaca (ADR-089).
        proxima = next((item for item in painel.hoje_itens if not item.cadastrada and item.inicio >= agora), None)
        contexto.update(
            hoje=painel.hoje, mes=painel.mes, resumo=painel.resumo,
            itens=painel.hoje_itens, proxima=proxima,
            online=sum(1 for item in painel.hoje_itens if item.online), total_hoje=len(painel.hoje_itens),
            total_pendencias=pendencias.total,
            # A lista é inteira: o bloco rola por dentro em vez de cortar (ADR-074).
            sessoes_pendentes=pendencias.sessoes, total_sessoes_pendentes=len(pendencias.sessoes),
            pagamentos_vencidos=pendencias.pagamentos, total_pagamentos_vencidos=len(pendencias.pagamentos),
            pagamentos_pendentes=pendencias.pendentes, total_pagamentos_pendentes=len(pendencias.pendentes),
            recibos_pendentes=pendencias.recibos, total_recibos_pendentes=len(pendencias.recibos),
            ganhos_externos=pendencias.ganhos_externos, total_ganhos_externos=len(pendencias.ganhos_externos),
            agendadas_vencidas=pendencias.agendadas, total_agendadas_vencidas=len(pendencias.agendadas),
            prontuarios_pendentes=pendencias.prontuarios, total_prontuarios_pendentes=len(pendencias.prontuarios),
            # ADR-134: o aniversário saiu do card do mês e virou pop-up do dia.
            aniversariantes_hoje=estatisticas.aniversariantes_de_hoje(painel.hoje),
            # ADR-138: o tour de boas-vindas aparece uma vez, no primeiro painel depois do cadastro.
            boas_vindas=PASSOS_BOAS_VINDAS if self.request.user.boas_vindas_vistas_em is None else None,
        )
        # ADR-103: "como a clínica funcionou" mora aqui, e não numa aba à parte — responde pelo mês ou pelo ano.
        contexto.update(periodo.contexto_do_seletor(self.request, painel.hoje))
        retrato = estatisticas.retrato_da_clinica(contexto["periodo"])
        contexto.update(retrato=retrato, grafico={
            "presenca": [retrato.presenca.presentes, retrato.presenca.faltas,
                         retrato.presenca.canceladas_pelo_cliente],
            "composicao": [retrato.composicao.semanais, retrato.composicao.quinzenais, retrato.composicao.avulsos],
        })
        return contexto


class Relatorios(LoginRequiredMixin, TemplateView):
    """O relatório mensal/anual da clínica (E6): o "retrato" do painel, completo e exportável.

    Ao vivo, sob demanda — o período vem da URL, igual às outras telas da ADR-103 ("fim de mês/ano" é só o período
    padrão, não um job que grava). Só-leitura; nada de conteúdo de prontuário.
    """

    template_name = "indicadores/relatorios.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto.update(periodo.contexto_do_seletor(self.request))
        contexto["relatorio"] = relatorios.montar(contexto["periodo"])
        return contexto


@login_required
def exportar_relatorio(request, formato):
    """O mesmo relatório em PDF ou DOCX, assinado pelo psicólogo (`core.exportacao`)."""
    gerador = exportacao.GERADORES.get(formato)
    if gerador is None:
        raise Http404(f"Formato desconhecido: {formato}")
    periodo_pedido = periodo.do_pedido(request)
    relatorio = relatorios.montar(periodo_pedido)
    funcao, tipo = gerador
    bytes_ = funcao(relatorios.folha_de(relatorio, request.user))
    resposta = HttpResponse(bytes_, content_type=tipo)
    resposta["Content-Disposition"] = f'attachment; filename="{relatorios.nome_do_arquivo(periodo_pedido, formato)}"'
    return resposta
