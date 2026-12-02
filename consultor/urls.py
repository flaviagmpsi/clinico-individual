from django.urls import path

from consultor import views

app_name = "consultor"

urlpatterns = [
    path("curadoria/", views.Acervo.as_view(), name="acervo"),
    path("curadoria/novo/", views.NovoDocumento.as_view(), name="novo"),
    path("curadoria/buscar/", views.BuscarNoAcervo.as_view(), name="buscar"),
    path("curadoria/<int:pk>/", views.DetalheDoDocumento.as_view(), name="documento"),
    path("curadoria/<int:pk>/editar/", views.EditarDocumento.as_view(), name="editar"),
    path("curadoria/<int:pk>/acao/", views.AcaoNoDocumento.as_view(), name="acao"),
]
