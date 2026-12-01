from django.urls import path

from estudos import views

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
]
