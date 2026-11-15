"""
Routage des vues Web UI monolithiques Django.
"""
from django.urls import path
from apps.web_ui.views import import_lot_view, index, journal_view, speed_entry_view

app_name = "web_ui"

urlpatterns = [
    path("", index, name="index"),
    path("import-lot", import_lot_view, name="import_lot"),
    path("saisie-rapide", speed_entry_view, name="speed_entry"),
    path("journal", journal_view, name="journal"),
]
