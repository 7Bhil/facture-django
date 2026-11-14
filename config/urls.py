"""Routage principal des endpoints API compatibilises avec le client React."""
from django.urls import include, path

urlpatterns = [
    path("api/", include("apps.mecef.urls")),
    path("api/invoices", include("apps.invoices.urls")),
    path("api/invoices/", include("apps.invoices.urls_nested")),
    path("api/", include("apps.invoices.urls_catalog")),
    path("api/excel/", include("apps.excel_parser.urls")),
]
