"""Endpoints REST pour factures, PDF, purge DB, clients et catalogue."""
from __future__ import annotations

import logging
import re
from urllib.parse import quote

from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from apps.core.models import AuditLog
from apps.core.security import require_db_reset_allowed, require_unlock
from apps.excel_parser.recap1_engine import round_std
from apps.invoices.models import CatalogItem, Client, Facture, FactureItem, ensure_default_seed
from apps.pdf_service.generator import generate_invoice_pdf_buffer

logger = logging.getLogger(__name__)
VALID_PAYMENT_TYPES = frozenset({"ESPECES", "VIREMENT", "CHEQUES", "MOBILEMONEY", "CARTEBANCAIRE", "CREDIT", "AUTRE"})
VALID_TAX_GROUPS = frozenset({"A", "B", "C", "D", "E", "F"})


def _safe_filename(raw: str, fallback: str = "DOCUMENT") -> str:
    cleaned = re.sub(r'[\r\n;/\\?%*:|"<>]', "_", str(raw or "").strip())
    return cleaned or fallback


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
            qs = qs.filter(type_facture=invoice_type)
        if search:
            qs = qs.filter(
                Q(reference_dossier__icontains=search)
                | Q(client_nom__icontains=search)
                | Q(normalisation__code_mecef__icontains=search)
                | Q(nom_navire__icontains=search)
                | Q(numero_bl__icontains=search)
            )

        rows = list(qs[:100])
        return Response({"success": True, "invoices": [row.to_dict(include_items=True) for row in rows]})
    except Exception:
        logger.exception("Erreur list_invoices")
        return Response({"success": False, "message": "Erreur interne lors de la lecture des factures."}, status=500)


@api_view(["POST"])
@require_db_reset_allowed
@require_unlock
def clear_all_invoices(request: Request) -> Response:
    """Vide les factures hors production (strictement reserve aux administrateurs)."""
    if not (request.user and request.user.is_authenticated and getattr(request.user, "is_admin_role", False)):
        return Response(
            {"success": False, "message": "Action strictement reservee aux administrateurs."},
            status=403,
        )
    try:
        with transaction.atomic():
            count_fac = Facture.objects.count()
            FactureItem.objects.all().delete()
            Facture.objects.all().delete()
            AuditLog.objects.create(
                utilisateur=request.user,
                action="PURGE_DB",
                ip_address=request.META.get("REMOTE_ADDR"),
                statut_http=200,
                message=f"Purge complete de la base de donnees ({count_fac} facture(s) supprimee(s)).",
            )
        return Response(
            {
                "success": True,
                "message": "Base de donnees videe avec succes.",
            }
        )
    except Exception:
        logger.exception("Erreur clear_all_invoices")
        return Response({"success": False, "message": "Erreur interne lors de la purge."}, status=500)


@api_view(["GET", "PUT", "PATCH"])
def invoice_detail(request: Request, invoice_id: int) -> Response:
    """Retourne le detail d'une facture par ID ou met a jour un brouillon/rejet."""
    try:
        inv = Facture.objects.with_items().filter(pk=invoice_id).first()
        if not inv:
            return Response({"success": False, "message": "Facture introuvable."}, status=404)

        if request.method in ("PUT", "PATCH"):
            if inv.statut not in (Facture.STATUT_BROUILLON, Facture.STATUT_REJETE):
                return Response(
                    {
                        "success": False,
                        "message": "Modification interdite : cette facture est deja certifiee ou en cours de certification DGI.",
                    },
                    status=409,
                )
            data = request.data if isinstance(request.data, dict) else {}
            if "client_nom" in data:
                nom = str(data["client_nom"]).strip()
                if not nom:
                    return Response({"success": False, "message": "Le nom du client ne peut pas etre vide."}, status=400)
                inv.client_nom = nom[:255]
            if "client_ifu" in data:
                raw_ifu = str(data["client_ifu"] or "").strip()
                if raw_ifu and not re.fullmatch(r"\d{13}", raw_ifu):
                    return Response({"success": False, "message": "L'IFU client doit comporter exactement 13 chiffres."}, status=400)
                inv.client_ifu = raw_ifu or None
            if "client_adresse" in data:
                inv.client_adresse = str(data["client_adresse"] or "").strip()[:255]
            if "client_contact" in data:
                inv.client_contact = str(data["client_contact"] or "").strip()[:100]
            if "nom_navire" in data:
                inv.nom_navire = str(data["nom_navire"] or "").strip()[:150]
            if "numero_voyage" in data:
                inv.numero_voyage = str(data["numero_voyage"] or "").strip()[:64]
            if "numero_bl" in data:
                inv.numero_bl = str(data["numero_bl"] or "").strip()[:100]
            if "mode_paiement" in data:
                pm = str(data["mode_paiement"] or "").strip().upper()
                if pm not in VALID_PAYMENT_TYPES:
                    return Response({"success": False, "message": f"Mode de paiement invalide : {pm}"}, status=400)
                inv.mode_paiement = pm

            new_items_clean = None
            if "items" in data and isinstance(data["items"], list):
                new_items_clean = []
                for idx, raw_it in enumerate(data["items"], start=1):
                    if not isinstance(raw_it, dict):
                        continue
                    desig = str(raw_it.get("designation") or raw_it.get("name") or "").strip()
                    grp = str(raw_it.get("groupe_taxe") or raw_it.get("tax_group") or "B").strip().upper()
                    if grp not in VALID_TAX_GROUPS:
                        grp = "B"
                    try:
                        montant = int(round_std(float(raw_it.get("montant_ttc") or raw_it.get("total_ligne_ttc") or 0)))
                    except (TypeError, ValueError):
                        return Response({"success": False, "message": f"Montant invalide a la ligne {idx}."}, status=400)
                    if not desig or montant <= 0:
                        continue
                    code = str(raw_it.get("code") or f"L{idx}").strip()[:50]
                    new_items_clean.append({
                        "numero_ligne": len(new_items_clean) + 1,
                        "code": code,
                        "designation": desig[:255],
                        "groupe_taxe": grp,
                        "prix_unitaire_ttc": montant,
                        "quantite": 1,
                        "total_ligne_ttc": montant,
                    })
                if not new_items_clean:
                    return Response({"success": False, "message": "La facture doit contenir au moins une ligne avec un montant positif."}, status=400)

            with transaction.atomic():
                if new_items_clean is not None:
                    inv.lignes.all().delete()
                    FactureItem.objects.bulk_create([
                        FactureItem(facture=inv, **it) for it in new_items_clean
                    ])
                    total_ttc_b = sum(it["total_ligne_ttc"] for it in new_items_clean if it["groupe_taxe"] in ("B", "D"))
                    total_debours = sum(it["total_ligne_ttc"] for it in new_items_clean if it["groupe_taxe"] not in ("B", "D"))
                    ht = round_std(total_ttc_b / 1.18) if total_ttc_b > 0 else 0
                    tva = (total_ttc_b - ht) if total_ttc_b > 0 else 0
                    inv.montant_ht = ht
                    inv.montant_tva = tva
                    inv.montant_debours = total_debours
                    inv.montant_ttc = total_ttc_b + total_debours

                inv.save()

                # Synchronisation optionnelle de l'en-tete sur la facture jumelle COSCO/AGL si encore en brouillon
                sibling_id = data.get("sync_sibling_id")
                if sibling_id:
                    try:
                        sib = Facture.objects.filter(
                            pk=int(sibling_id),
                            statut__in=(Facture.STATUT_BROUILLON, Facture.STATUT_REJETE),
                        ).first()
                        if sib and sib.pk != inv.pk:
                            for field in ("client_nom", "client_ifu", "client_adresse", "client_contact", "nom_navire", "numero_voyage", "numero_bl", "mode_paiement"):
                                if field in data:
                                    setattr(sib, field, getattr(inv, field))
                            sib.save()
                    except (TypeError, ValueError):
                        pass

            AuditLog.objects.create(
                utilisateur=request.user if request.user.is_authenticated else None,
                action="INVOICE_UPDATE",
                ip_address=request.META.get("REMOTE_ADDR"),
                dossier_ref=inv.reference_dossier,
                statut_http=200,
                message=f"Mise a jour du brouillon/rejet {inv.reference_dossier}.",
            )
            inv = Facture.objects.with_items().get(pk=inv.pk)
            return Response({"success": True, "message": "Facture mise à jour.", "data": inv.to_dict(include_items=True)})

        return Response({"success": True, "data": inv.to_dict(include_items=True)})
    except Exception:
        logger.exception("Erreur invoice_detail")
        return Response({"success": False, "message": "Erreur interne lors du traitement de la facture."}, status=500)


@api_view(["GET"])
def invoice_pdf(request: Request, invoice_id: int) -> HttpResponse:
    """Genere et telecharge le PDF certifie d'une facture normalisee."""
    try:
        inv = Facture.objects.with_items().filter(pk=invoice_id).first()
        if not inv:
            return Response({"success": False, "message": "Facture introuvable."}, status=404)
        code = str(inv.code_mecef or "").strip()
        if (
            inv.statut not in (Facture.STATUT_NORMALISE, Facture.STATUT_AVOIR_ANNULE)
            or not code
            or code.startswith("PENDING-")
            or not str(inv.qr_code or "").strip()
            or not str(inv.nim or "").strip()
        ):
            return Response(
                {"success": False, "message": "Facture non certifiee par la DGI : PDF indisponible."},
                status=409,
            )

        pdf_bytes = generate_invoice_pdf_buffer(inv.to_dict(include_items=True))
        safe_bl = _safe_filename(inv.numero_bl or inv.reference_dossier or "FACTURE", "FACTURE")
        ref_up = (inv.reference_dossier or "").upper()
        is_cosco = (inv.entity or "").upper() == "COSCO" or "-COSCO" in ref_up
        is_sur = "-SUR" in ref_up
        is_avoir = inv.type_facture in (Facture.TYPE_FA, Facture.TYPE_EA)

        suffix = ""
        if is_sur:
            suffix += "Su"
        if is_cosco and not safe_bl.endswith("C"):
            suffix += "C"
        if is_avoir:
            suffix += "_AVOIR"
        filename = f"{safe_bl}{suffix}.pdf"

        encoded_fn = quote(filename)
        resp = HttpResponse(pdf_bytes, content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="{filename}"; filename*=UTF-8\'\'{encoded_fn}'
        return resp
    except Exception:
        logger.exception("Erreur invoice_pdf")
        return Response({"success": False, "message": "Erreur interne lors de la generation du PDF."}, status=500)


@api_view(["GET"])
def invoice_recap(request: Request, invoice_id: int) -> HttpResponse:
    """Genere et telecharge le classeur Excel RECAP lie a une facture."""
    try:
        from apps.excel_parser.recap_generator import generate_recap_excel_buffer

        inv = Facture.objects.with_items().filter(pk=invoice_id).first()
        if not inv:
            return Response({"success": False, "message": "Facture introuvable."}, status=404)

        xlsx_bytes = generate_recap_excel_buffer(inv.to_dict(include_items=True))
        safe_bl = _safe_filename(inv.numero_bl or inv.reference_dossier or "RECAP", "RECAP")
        filename = f"{safe_bl}.xlsx"

        encoded_fn = quote(filename)
        resp = HttpResponse(
            xlsx_bytes,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = f'attachment; filename="{filename}"; filename*=UTF-8\'\'{encoded_fn}'
        return resp
    except Exception:
        logger.exception("Erreur invoice_recap")
        return Response({"success": False, "message": "Erreur interne lors de la generation du RECAP."}, status=500)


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
            clients = Client.objects.filter(Q(nom__icontains=q) | Q(ifu__icontains=q))[:10]
            return Response({"success": True, "clients": [c.to_dict() for c in clients]})

        all_clients = Client.objects.all().order_by("-updated_at")[:20]
        return Response({"success": True, "clients": [c.to_dict() for c in all_clients]})
    except Exception:
        logger.exception("Erreur clients_lookup")
        return Response({"success": False, "message": "Erreur interne lors de la recherche client."}, status=500)


@api_view(["GET"])
def catalog_list(request: Request) -> Response:
    """Retourne la liste des rubriques maritimes par defaut."""
    try:
        ensure_default_seed()
        items = CatalogItem.objects.all().order_by("id")
        return Response({"success": True, "items": [it.to_dict() for it in items]})
    except Exception:
        logger.exception("Erreur catalog_list")
        return Response({"success": False, "message": "Erreur interne lors de la lecture du catalogue."}, status=500)
