"""
Vue de gestion des erreurs HTTP 404 avec rendu du template maritime anime.
"""
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render


def custom_page_not_found_view(request: HttpRequest, exception: Exception | None = None) -> HttpResponse:
    """Rend la page d'erreur 404 personnalisee avec animation maritime Tailwind."""
    return render(request, "404.html", status=404)
