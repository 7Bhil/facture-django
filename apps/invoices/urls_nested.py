"""URLs imbriquees sous /api/invoices/."""
from django.urls import path
from apps.invoices.views import clear_all_invoices, invoice_detail, invoice_pdf, invoice_recap
from apps.mecef.views import cancel_by_avoir_view

urlpatterns = [
    path("clear-all", clear_all_invoices, name="invoices-clear-all"),
    path("cancel-by-avoir", cancel_by_avoir_view, name="invoices-cancel-by-avoir"),
    path("<int:invoice_id>/pdf", invoice_pdf, name="invoice-pdf"),
    path("<int:invoice_id>/recap", invoice_recap, name="invoice-recap"),
    path("<int:invoice_id>", invoice_detail, name="invoice-detail"),
]
