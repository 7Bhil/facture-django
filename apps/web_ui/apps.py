from django.apps import AppConfig


class WebUiConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.web_ui'

    def ready(self):
        # Enregistrement des signaux pour la diffusion WebSocket
        import apps.web_ui.signals

