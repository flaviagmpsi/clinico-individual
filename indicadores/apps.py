from django.apps import AppConfig


class IndicadoresConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "indicadores"
    verbose_name = "Indicadores"

    def ready(self):
        # ADR-161: Meus horários mostra as horas de trabalho de verdade, que precisam de consulta. `agenda` oferece o
        # encaixe e não sabe quem o preenche (ADR-095); `indicadores` continua sem ninguém dependendo dele.
        from agenda.views import registrar_nos_horarios
        from indicadores.horas import contexto_dos_horarios

        registrar_nos_horarios(contexto_dos_horarios)
