from django.urls import path

from financeiro import views, views_ajuste, views_despesas, views_fator_r, views_receitas

app_name = "financeiro"

urlpatterns = [
    path("", views.MesFinanceiro.as_view(), name="mes"),
    # E9: calculadora de Fator R / pró-labore (só PJ).
    path("fator-r/", views_fator_r.FatorRView.as_view(), name="fator_r"),
    path("mensalidade/<int:caso_pk>/<int:ano>/<int:mes>/", views.PagarMensalidade.as_view(), name="pagar_mensalidade"),
    path("sessao/<int:consulta_pk>/", views.PagarSessao.as_view(), name="pagar_sessao"),
    path("mensalidade/<int:caso_pk>/<int:ano>/<int:mes>/quitar/", views.QuitarMensalidade.as_view(), name="quitar_mensalidade"),
    path("mensalidade/<int:caso_pk>/<int:ano>/<int:mes>/reabrir/", views.ReabrirMensalidade.as_view(), name="reabrir_mensalidade"),
    # ADR-157: o valor da mensalidade trocado por um período (férias). Volta sozinho depois.
    path("ajuste/<int:caso_pk>/", views_ajuste.AjusteTemporario.as_view(), name="ajuste"),
    path("ajuste/desfazer/<int:pk>/", views_ajuste.DesfazerAjuste.as_view(), name="ajuste_desfazer"),
    path("ajuste/ferias/", views_ajuste.AjusteDasFerias.as_view(), name="ajuste_ferias"),
    path("ajuste/ferias/<int:pausa_pk>/sem-ajuste/", views_ajuste.SemAjusteNasFerias.as_view(),
         name="ajuste_ferias_sem_ajuste"),
    path("pagamentos/<int:pk>/editar/", views.EditarPagamento.as_view(), name="editar_pagamento"),
    path("pagamentos/<int:pk>/excluir/", views.ExcluirPagamento.as_view(), name="excluir"),
    path("recibos/emitidos/", views.MarcarRecibosEmitidos.as_view(), name="recibos_emitidos"),
    path("recibos/desfazer/", views.DesfazerRecibosEmitidos.as_view(), name="recibos_desfazer"),
    path("despesas/", views_despesas.Despesas.as_view(), name="despesas"),
    path("despesas/nova/", views_despesas.NovaDespesa.as_view(), name="despesa_nova"),
    path("despesas/<int:pk>/editar/", views_despesas.EditarDespesa.as_view(), name="despesa_editar"),
    path("despesas/<int:pk>/pagar/", views_despesas.PagarDespesa.as_view(), name="despesa_pagar"),
    path("despesas/<int:pk>/desfazer/", views_despesas.DesfazerPagamentoDeDespesa.as_view(), name="despesa_desfazer"),
    path("despesas/<int:pk>/encerrar/", views_despesas.EncerrarDespesa.as_view(), name="despesa_encerrar"),
    path("despesas/<int:pk>/excluir/", views_despesas.ExcluirDespesa.as_view(), name="despesa_excluir"),
    path("fluxo/", views_despesas.FluxoDeCaixa.as_view(), name="fluxo"),
    path("outros-ganhos/", views_receitas.OutrosGanhos.as_view(), name="outros_ganhos"),
    path("outros-ganhos/novo/", views_receitas.NovaReceita.as_view(), name="receita_nova"),
    path("outros-ganhos/<int:pk>/editar/", views_receitas.EditarReceita.as_view(), name="receita_editar"),
    path("outros-ganhos/<int:pk>/receber/", views_receitas.ReceberReceita.as_view(), name="receita_receber"),
    path("outros-ganhos/<int:pk>/desfazer/", views_receitas.DesfazerRecebimento.as_view(), name="receita_desfazer"),
    path("outros-ganhos/<int:pk>/encerrar/", views_receitas.EncerrarReceita.as_view(), name="receita_encerrar"),
    path("outros-ganhos/<int:pk>/excluir/", views_receitas.ExcluirReceita.as_view(), name="receita_excluir"),
]
