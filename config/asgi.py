"""
Configuration ASGI pour le déploiement asynchrone HTTP & WebSockets (Django Channels).
"""
import os
from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

# Initialisation précoce de Django ASGI application
django_asgi_app = get_asgi_application()

from channels.routing import ProtocolTypeRouter, URLRouter
from channels.auth import AuthMiddlewareStack
import apps.web_ui.routing

application = ProtocolTypeRouter({
    "http": django_asgi_app,
    "websocket": AuthMiddlewareStack(
        URLRouter(
            apps.web_ui.routing.websocket_urlpatterns
        )
    ),
})
