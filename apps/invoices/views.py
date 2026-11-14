"""Endpoints REST pour factures, PDF, purge DB, clients et catalogue."""
from __future__ import annotations

import re

from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from apps.core.security import require_db_reset_allowed, require_unlock
from apps.invoices.models import CatalogItem, Client, Facture, FactureItem, ensure_default_seed
from apps.pdf_service.generator import generate_invoice_pdf_buffer


@api_view(["GET"])
def list_invoices(request: Request) -> Response:
    """Liste et recherche les 100 dernieres factures avec items precharges."""
    try:
        entity = str(request.query_params.get("entity", "") or "").strip().upper()
        invoice_type = str(request.query_params.get("type", "") or "").strip().upper()
        search = str(request.query_params.get("search", "") or "").strip()

        qs = Facture.objects.with_items().order_by("-id")
        if entity:
            qs = qs.filter(entity=entity)
        if invoice_type:
            qs = qs.filter(invoice_type=invoice_type)
        if search:
            qs = qs.filter(
                Q(dossier_ref__icontains=search)
                | Q(client_name__icontains=search)
                | Q(code_mecef__icontains=search)
                | Q(vessel_name__icontains=search)
            )

        rows = list(qs[:100])
        return Response({"success": True, "invoices": [row.to_dict(include_items=True) for row in rows]})
    except Exception as exc:
        return Response({"success": False, "message": str(exc)}, status=500)


@api_view(["POST"])
@require_db_reset_allowed
@require_unlock
def clear_all_invoices(request: Request) -> Response:
    """Vide factures_v2 et facture_items hors production si autorise."""
    try:
        with transaction.atomic():
            FactureItem.objects.all().delete()
            Facture.objects.all().delete()
        return Response(
            {
                "success": True,
                "message": "Base de donnees SQLite videe avec succes. Prete pour les nouveaux tests et factures reelles.",
            }
        )
    except Exception as exc:
        return Response({"success": False, "message": str(exc)}, status=500)


@api_view(["GET"])
def invoice_detail(request: Request, invoice_id: int) -> Response:
    """Retourne le detail d'une facture par ID avec ses lignes."""
    try:
        inv = Facture.objects.with_items().filter(pk=invoice_id).first()
        if not inv:
            return Response({"success": False, "message": "Facture introuvable."}, status=404)
        return Response({"success": True, "data": inv.to_dict(include_items=True)})
    except Exception as exc:
        return Response({"success": False, "message": str(exc)}, status=500)


@api_view(["GET"])
def invoice_pdf(request: Request, invoice_id: int) -> HttpResponse:
    """Genere et telecharge le PDF certifie d'une facture normalisee."""
    try:
        inv = Facture.objects.with_items().filter(pk=invoice_id).first()
        if not inv:
            return Response({"success": False, "message": "Facture introuvable."}, status=404)
        if inv.status == "EN_ATTENTE" or not inv.code_mecef:
            return Response(
                {"success": False, "message": "Facture non certifiee par la DGI : PDF indisponible."},
                status=409,
            )

        pdf_bytes = generate_invoice_pdf_buffer(inv.to_dict(include_items=True))
        safe_ref = re.sub(r"[^A-Za-z0-9_-]", "_", inv.dossier_ref or "FACTURE")
        filename = f"Facture_{inv.entity}_{safe_ref}_{inv.code_mecef or ''}.pdf"

        resp = HttpResponse(pdf_bytes, content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="{filename}"'
        return resp
    except Exception as exc:
        return Response({"success": False, "message": str(exc)}, status=500)


@api_view(["GET"])
def clients_lookup(request: Request) -> Response:
    """Recherche client par IFU exact, terme q ou 20 plus recents."""
    try:
        ensure_default_seed()
        ifu = str(request.query_params.get("ifu", "") or "").strip()
        q = str(request.query_params.get("q", "") or "").strip()

        if ifu:
            client = Client.objects.filter(ifu=ifu).first()
            return Response({"success": True, "client": client.to_dict() if client else None})

        if q:
            clients = Client.objects.filter(Q(name__icontains=q) | Q(ifu__icontains=q))[:10]
            return Response({"success": True, "clients": [c.to_dict() for c in clients]})

        all_clients = Client.objects.all().order_by("-updated_at")[:20]
        return Response({"success": True, "clients": [c.to_dict() for c in all_clients]})
    except Exception as exc:
        return Response({"success": False, "message": str(exc)}, status=500)


@api_view(["GET"])
def catalog_list(request: Request) -> Response:
    """Retourne la liste des rubriques maritimes par defaut."""
    try:
        ensure_default_seed()
        items = CatalogItem.objects.all().order_by("id")
        return Response({"success": True, "items": [it.to_dict() for it in items]})
    except Exception as exc:
        return Response({"success": False, "message": str(exc)}, status=500)
