"""
Vues de l'application apps.web_ui : Rendu HTML DTL monolithique avec Tailwind CSS.
"""
from typing import Any
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from apps.invoices.models import Facture, ensure_default_seed


def index(request: HttpRequest) -> HttpResponse:
    """Page d'accueil redirigeant vers le tableau de bord d'importation par lot."""
    return redirect("web_ui:import_lot")


def import_lot_view(request: HttpRequest) -> HttpResponse:
    """Ecran d'importation et de traitement par lot de fichiers Excel ALIS."""
    return render(
        request,
        "web_ui/import_lot.html",
        {
            "active_page": "import_lot",
        },
    )


def speed_entry_view(request: HttpRequest) -> HttpResponse:
    """Ecran de saisie manuelle rapide avec autocompletion et certification e-MECeF."""
    ensure_default_seed()
    return render(
        request,
        "web_ui/speed_entry.html",
        {
            "active_page": "speed_entry",
        },
    )


def journal_view(request: HttpRequest) -> HttpResponse:
    """Ecran de consultation du journal des factures et telechargement PDF certifie."""
    factures = Facture.objects.all().order_by("-id")[:100]
    return render(
        request,
        "web_ui/journal.html",
        {
            "active_page": "journal",
            "factures": factures,
        },
    )
