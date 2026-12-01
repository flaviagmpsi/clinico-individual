from django.apps import AppConfig


class EstudosConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "estudos"
    verbose_name = "Estudos de caso"

    def ready(self):
        # A tela da sessão mostra "citada em N notas de estudo" (ADR-148). `atendimentos` só oferece o encaixe e
        # não importa este app: a seta de dependência continua apontando daqui para lá (ADR-095).
        from atendimentos.encaixes import registrar_citacoes
        from estudos.servicos import citacoes_da_consulta

        registrar_citacoes(citacoes_da_consulta)
