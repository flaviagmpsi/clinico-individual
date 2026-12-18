from django.urls import path

from atendimentos import views, views_google, views_pausas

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
    # ADR-160, fatia 2: a chave "Trazer" e as agendas que entram.
    path("google/trazer/ligar/", views_google.ligar_trazer, name="google_trazer_ligar"),
    path("google/trazer/desligar/", views_google.desligar_trazer, name="google_trazer_desligar"),
    path("google/trazer/agendas/", views_google.escolher_agendas, name="google_trazer_agendas"),
    # ADR-160: o que ela arrastou direto no Google, e a pergunta "trazer para o Polaris?".
    path("google/mudancas/", views_google.mudancas, name="google_mudancas"),
    path("google/mudancas/resolver/", views_google.resolver_mudanca, name="google_mudanca"),
    # ADR-157: férias e folgas — a agenda em pausa.
    path("ferias/", views_pausas.Ferias.as_view(), name="ferias"),
    path("ferias/<int:pk>/", views_pausas.Ferias.as_view(), name="ferias_editar"),
    path("ferias/<int:pk>/voltei/", views_pausas.VolteiAntes.as_view(), name="ferias_voltei"),
    path("ferias/<int:pk>/sem-ajuste/", views_pausas.SemAjuste.as_view(), name="ferias_sem_ajuste"),
    path("ferias/<int:pk>/apagar/", views_pausas.ApagarPausa.as_view(), name="ferias_apagar"),
    path("consultas/nova/", views.CadastrarAvulsa.as_view(), name="nova"),
    path("previstas/<int:regra_pk>/<str:data>/", views.CadastrarPrevista.as_view(), name="cadastrar_prevista"),
    path("remarcadas/<int:pk>/", views.CadastrarRemarcada.as_view(), name="cadastrar_remarcada"),
    path("consultas/<int:pk>/", views.EditarConsulta.as_view(), name="editar"),
    path("consultas/<int:pk>/excluir/", views.ExcluirConsulta.as_view(), name="excluir"),
    path("frequencia/<int:caso_pk>/", views.FrequenciaDoCaso.as_view(), name="frequencia"),
    path("desfecho/<int:caso_pk>/", views.RegistrarDesfecho.as_view(), name="desfecho"),
    path("desfecho/<int:caso_pk>/retomar/", views.RetomarAtendimento.as_view(), name="retomar"),
]
