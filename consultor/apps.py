from django.apps import AppConfig


class ConsultorConfig(AppConfig):
    """O Consultor (E10, ADR-149): a bibliotecária que mostra onde está escrito.

    Depende só de `core`. Não lê paciente, prontuário, ficha nem agenda — e não vai ler: a pergunta da psicóloga é
    a única coisa que sai daqui para um modelo de linguagem, e sai anonimizada.

    O **acervo** é global (igual para todas as contas, ADR-151); as conversas, quando existirem, serão do tenant.
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "consultor"
    verbose_name = "Consultor"
