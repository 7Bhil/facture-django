"""Endpoints REST pour le statut e-MCF, l'annulation pending, /normalize et /cancel-by-avoir."""
from __future__ import annotations

import logging

from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from apps.core.models import AuditLog
from apps.core.security import require_unlock
from apps.invoices.models import Facture
from apps.mecef import client as dgi_client
from apps.mecef.normalizer import (
    MAX_PENDING_CANCEL,
    cancel_invoice_by_avoir,
    perform_normalization,
    resolve_config_or_error,
)

logger = logging.getLogger(__name__)


@api_view(["GET"])
def emcf_status_view(request: Request, entity: str) -> Response:
    """Retourne l'etat en temps reel de la passerelle DGI e-MECeF pour une entite (Admin)."""
    if not (request.user and request.user.is_authenticated and getattr(request.user, "is_admin_role", False)):
        return Response(
            {"success": False, "message": "Consultation du statut passerelle reservee aux administrateurs."},
            status=403,
        )
    try:
        cfg, err = resolve_config_or_error(entity)
        if err is not None or cfg is None:
            status_code, body = err  # type: ignore[misc]
            return Response(body, status=status_code)

        info_res = dgi_client.dgi_get_info_status(cfg)
        pending_res = dgi_client.dgi_get_pending_invoices(cfg)

        info_data = info_res.data if info_res.ok and isinstance(info_res.data, dict) else {}
        pending_data = pending_res.data if pending_res.ok and isinstance(pending_res.data, dict) else {}

        emcf_list = info_data.get("emcfList")
        emcf_info = emcf_list[0] if isinstance(emcf_list, list) and emcf_list else {}

        shop_address = ", ".join(filter(None, [emcf_info.get("address1"), emcf_info.get("address3")])) or "Port de Cotonou, Benin"
        shop_contact = " / ".join(filter(None, [emcf_info.get("contact1"), emcf_info.get("contact2")])) or ""

        return Response(
            {
                "success": True,
                "entity": cfg.entity,
                "appEnv": "PROD" if cfg.is_prod else "DEV",
                "baseUrl": cfg.base_url,
                "status": bool(info_data.get("status")),
                "ifu": info_data.get("ifu") or cfg.ifu,
                "nim": info_data.get("nim") or cfg.nim,
                "tokenValid": info_data.get("tokenValid"),
                "serverDateTime": info_data.get("serverDateTime"),
                "shopAddress": shop_address,
                "shopContact": shop_contact,
                "pendingRequestsCount": pending_data.get("pendingRequestsCount", 0),
                "pendingRequestsList": pending_data.get("pendingRequestsList", []),
            }
        )
    except Exception:
        logger.exception("Erreur emcf_status_view")
        return Response({"success": False, "message": "Erreur interne lors de la verification e-MECeF."}, status=500)


@api_view(["POST"])
@require_unlock
def emcf_pending_cancel_view(request: Request, entity: str) -> Response:
    """Annule une liste d'UIDs restes en suspens cote DGI (Admin)."""
    if not (request.user and request.user.is_authenticated and getattr(request.user, "is_admin_role", False)):
        return Response(
            {"success": False, "message": "Annulation des requetes pending reservee aux administrateurs."},
            status=403,
        )
    try:
        cfg, err = resolve_config_or_error(entity)
        if err is not None or cfg is None:
            status_code, body = err  # type: ignore[misc]
            return Response(body, status=status_code)

        raw_uids = request.data.get("uids") if isinstance(request.data, dict) else []
        if not isinstance(raw_uids, list):
            raw_uids = []

        seen: set[str] = set()
        uids: list[str] = []
        for raw_uid in raw_uids:
            cleaned = str(raw_uid or "").strip()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                uids.append(cleaned)
            if len(uids) >= MAX_PENDING_CANCEL:
                break

        cancelled: list[str] = []
        for uid in uids:
            if dgi_client.dgi_cancel_pending(cfg, uid):
                cancelled.append(uid)
                Facture.objects.filter(
                    normalisation__dgi_uid=uid,
                    statut=Facture.STATUT_EN_ATTENTE,
                ).update(statut=Facture.STATUT_REJETE, motif_rejet="Requete pending annulee par administrateur.")

        AuditLog.objects.create(
            utilisateur=request.user,
            action="DGI_PENDING_CANCEL",
            ip_address=request.META.get("REMOTE_ADDR"),
            dossier_ref=cfg.entity,
            statut_http=200,
            message=f"{len(cancelled)} requete(s) pending annulee(s) cote DGI ({cfg.entity}).",
            payload_envoye={"uids": uids},
            reponse_recue={"cancelled": cancelled},
        )
        return Response(
            {
                "success": True,
                "cancelledCount": len(cancelled),
                "cancelled": cancelled,
            }
        )
    except Exception:
        logger.exception("Erreur emcf_pending_cancel_view")
        return Response({"success": False, "message": "Erreur interne lors de l'annulation des requetes pending."}, status=500)


@api_view(["POST"])
@require_unlock
def normalize_invoice_view(request: Request) -> Response:
    """Endpoint POST /api/normalize."""
    try:
        payload = dict(request.data) if isinstance(request.data, dict) else {}
        # Anti-spoofing operateur : toujours forcer l'identite de l'utilisateur authentifie
        user = request.user if (request.user and request.user.is_authenticated) else None
        if user:
            user_fullname = user.get_full_name() or user.email
            payload["operator"] = {"id": f"OP-{user.id:02d}", "name": user_fullname}
        status_code, body = perform_normalization(
            payload,
            user=user,
            ip_address=request.META.get("REMOTE_ADDR"),
        )
        return Response(body, status=status_code)
    except Exception:
        logger.exception("Erreur normalize_invoice_view")
        return Response({"success": False, "message": "Erreur interne lors de la normalisation DGI."}, status=500)


@api_view(["POST"])
@require_unlock
def cancel_by_avoir_view(request: Request) -> Response:
    """Endpoint POST /api/invoices/cancel-by-avoir."""
    try:
        raw_id = request.data.get("invoiceId") if isinstance(request.data, dict) else None
        try:
            invoice_id = int(raw_id)
        except (TypeError, ValueError):
            invoice_id = 0
        if invoice_id <= 0 or isinstance(raw_id, bool):
            return Response({"success": False, "message": "Identifiant de facture invalide."}, status=400)

        user = request.user if (request.user and request.user.is_authenticated) else None
        status_code, body = cancel_invoice_by_avoir(
            invoice_id,
            user=user,
            ip_address=request.META.get("REMOTE_ADDR"),
        )
        return Response(body, status=status_code)
    except Exception:
        logger.exception("Erreur cancel_by_avoir_view")
        return Response({"success": False, "message": "Erreur interne lors de l'emission de l'avoir."}, status=500)
