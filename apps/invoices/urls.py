"""URLs pour /api/invoices."""
from django.urls import path
from apps.invoices.views import list_invoices

urlpatterns = [
    path("", list_invoices, name="invoices-list"),
]
