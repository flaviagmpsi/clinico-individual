from django.urls import path

from atendimentos import views, views_google

app_name = "atendimentos"

urlpatterns = [
    path("", views.Agenda.as_view(), name="agenda"),
    # E8: integração com o Google Agenda (ADR-020). A tela e o OAuth moram aqui porque conectar faz o backfill.
    path("google/", views_google.IntegracaoGoogleView.as_view(), name="google"),
    path("google/conectar/", views_google.conectar, name="google_conectar"),
    path("google/callback/", views_google.callback, name="google_callback"),
    path("google/desconectar/", views_google.desconectar, name="google_desconectar"),
    path("google/sincronizar/", views_google.sincronizar, name="google_sincronizar"),
    path("google/privacidade/", views_google.privacidade, name="google_privacidade"),
    path("consultas/nova/", views.CadastrarAvulsa.as_view(), name="nova"),
    path("previstas/<int:regra_pk>/<str:data>/", views.CadastrarPrevista.as_view(), name="cadastrar_prevista"),
    path("remarcadas/<int:pk>/", views.CadastrarRemarcada.as_view(), name="cadastrar_remarcada"),
    path("consultas/<int:pk>/", views.EditarConsulta.as_view(), name="editar"),
    path("consultas/<int:pk>/excluir/", views.ExcluirConsulta.as_view(), name="excluir"),
    path("frequencia/<int:caso_pk>/", views.FrequenciaDoCaso.as_view(), name="frequencia"),
    path("desfecho/<int:caso_pk>/", views.RegistrarDesfecho.as_view(), name="desfecho"),
    path("desfecho/<int:caso_pk>/retomar/", views.RetomarAtendimento.as_view(), name="retomar"),
]
