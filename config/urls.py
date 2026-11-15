"""Routage principal : Interface Web UI Django DTL et Endpoints API REST."""
from django.urls import include, path

urlpatterns = [
    # Interface Web UI Full Django + Tailwind DTL
    path("", include("apps.web_ui.urls")),

    # Endpoints API REST & Fiscaux DGI e-MECeF
    path("api/", include("apps.mecef.urls")),
    path("api/invoices", include("apps.invoices.urls")),
    path("api/invoices/", include("apps.invoices.urls_nested")),
    path("api/", include("apps.invoices.urls_catalog")),
    path("api/excel/", include("apps.excel_parser.urls")),
]

# Gestionnaire d'erreur HTTP 404 personnalisé
handler404 = "apps.web_ui.views_errors.custom_page_not_found_view"
