from django.urls import path

from estudos import views, views_quadro as q

app_name = "estudos"

urlpatterns = [
    path("paciente/<int:pk>/", views.Caderno.as_view(), name="caderno"),
    path("paciente/<int:pk>/nova/", views.NovaNota.as_view(), name="nova"),
    path("paciente/<int:pk>/sugestoes/", views.sugestoes, name="sugestoes"),
    path("paciente/<int:pk>/exportar/", views.exportar, name="exportar"),
    path("nota/<int:pk>/", views.VerNota.as_view(), name="nota"),
    path("nota/<int:pk>/editar/", views.EditarNota.as_view(), name="editar"),
    path("nota/<int:pk>/arquivar/", views.Arquivar.as_view(), name="arquivar"),
    path("nota/<int:pk>/restaurar/", views.Restaurar.as_view(), name="restaurar"),
    path("nota/<int:pk>/ligar/<int:origem_pk>/", views.LigarMencao.as_view(), name="ligar"),
    # O mapa do caso (ADR-152): a página das três vistas e as chamadas do quadro.
    path("paciente/<int:pk>/mapa/", q.Mapa.as_view(), name="mapa"),
    path("paciente/<int:pk>/mapa/novo/", q.novo_quadro, name="quadro_novo"),
    path("quadro/<int:pk>/renomear/", q.renomear_quadro, name="quadro_renomear"),
    path("quadro/<int:pk>/transformar/", q.Transformar.as_view(), name="transformar"),
    path("quadro/<int:pk>/baixar/", q.Baixar.as_view(), name="baixar"),
    path("quadro/<int:pk>/baixar/<str:formato>/", q.baixar_arquivo, name="baixar_arquivo"),
    path("quadro/<int:pk>/cartoes/", q.NovoCartao.as_view(), name="cartao_novo"),
    path("quadro/<int:pk>/setas/", q.NovaSeta.as_view(), name="seta_nova"),
    path("quadro/<int:pk>/areas/", q.NovaArea.as_view(), name="area_nova"),
    path("quadro/<int:pk>/colocar-nota/", q.ColocarNota.as_view(), name="colocar_nota"),
    path("cartao/<int:pk>/", q.EditarCartao.as_view(), name="cartao"),
    path("cartao/<int:pk>/arquivar/", q.ArquivarCartao.as_view(), name="cartao_arquivar"),
    path("cartao/<int:pk>/restaurar/", q.RestaurarCartao.as_view(), name="cartao_restaurar"),
    path("cartao/<int:pk>/crescer/", q.CrescerCartao.as_view(), name="cartao_crescer"),
    path("seta/<int:pk>/", q.EditarSeta.as_view(), name="seta"),
    path("seta/<int:pk>/apagar/", q.ApagarSeta.as_view(), name="seta_apagar"),
    path("area/<int:pk>/", q.EditarArea.as_view(), name="area"),
    path("area/<int:pk>/remover/", q.RemoverArea.as_view(), name="area_remover"),
]
