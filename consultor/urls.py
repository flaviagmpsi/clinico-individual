from django.urls import path

from consultor import views

app_name = "consultor"

urlpatterns = [
    # A página da psicóloga (fatia 2).
    path("", views.Consultor.as_view(), name="inicio"),
    path("perguntar/", views.Perguntar.as_view(), name="perguntar"),
    path("conversas/", views.Conversas.as_view(), name="conversas"),
    path("conversa/<int:pk>/", views.VerConversa.as_view(), name="conversa"),
    path("conversa/<int:pk>/apagar/", views.ApagarConversa.as_view(), name="apagar"),
    path("pergunta/<int:pk>/avaliar/", views.AvaliarPergunta.as_view(), name="avaliar"),
    path("trilhas/", views.Trilhas.as_view(), name="trilhas"),
    path("trilhas/<int:pk>/", views.Trilha.as_view(), name="trilha"),
    path("trilhas/<int:pk>/licao/<int:numero>/", views.Licao.as_view(), name="licao"),
    path("trilhas/<int:pk>/licao/<int:numero>/concluir/", views.ConcluirLicao.as_view(), name="concluir"),
    path("trilhas/<int:pk>/recomecar/", views.RecomecarTrilha.as_view(), name="recomecar"),
    # O vigia (fatia 4), chamado pelo agendador externo com o segredo.
    path("vigiar/", views.vigiar, name="vigiar"),
    # A curadoria do acervo (fatia 1), só da equipe.
    path("curadoria/", views.Acervo.as_view(), name="acervo"),
    path("curadoria/novo/", views.NovoDocumento.as_view(), name="novo"),
    path("curadoria/buscar/", views.BuscarNoAcervo.as_view(), name="buscar"),
    path("curadoria/orientacoes/", views.Orientacoes.as_view(), name="orientacoes"),
    path("curadoria/conversar/", views.ConversarComOConsultor.as_view(), name="conversar"),
    path("curadoria/assuntos/", views.Assuntos.as_view(), name="assuntos"),
    path("curadoria/<int:pk>/", views.DetalheDoDocumento.as_view(), name="documento"),
    path("curadoria/<int:pk>/editar/", views.EditarDocumento.as_view(), name="editar"),
    path("curadoria/<int:pk>/acao/", views.AcaoNoDocumento.as_view(), name="acao"),
]
