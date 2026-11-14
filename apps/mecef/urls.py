"""Routage des endpoints e-MECeF sous /api/."""
from django.urls import path
from apps.mecef.views import emcf_pending_cancel_view, emcf_status_view, normalize_invoice_view

urlpatterns = [
    path("emcf-status/<str:entity>", emcf_status_view, name="emcf-status"),
    path("emcf-pending/<str:entity>/cancel", emcf_pending_cancel_view, name="emcf-pending-cancel"),
    path("normalize", normalize_invoice_view, name="mecef-normalize"),
]
