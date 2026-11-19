"""
Routage des WebSockets pour le tableau de bord et les notifications temps réel.
"""
from django.urls import re_path
from . import consumers

websocket_urlpatterns = [
    re_path(r"^ws/stats/$", consumers.DashboardStatsConsumer.as_asgi()),
]
