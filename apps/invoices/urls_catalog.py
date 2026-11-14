"""URLs catalogue et clients sous /api/."""
from django.urls import path
from apps.invoices.views import catalog_list, clients_lookup

urlpatterns = [
    path("clients/lookup", clients_lookup, name="clients-lookup"),
    path("catalog", catalog_list, name="catalog-list"),
]
