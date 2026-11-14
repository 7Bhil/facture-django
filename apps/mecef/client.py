"""Client HTTP pour la passerelle fiscale DGI e-MECeF v1.0."""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from apps.core.entities import EntityConfig


@dataclass(frozen=True)
class DgiHttpResponse:
    """Reponse HTTP brute de la passerelle DGI."""

    ok: bool
    status_code: int
    text: str
    data: dict[str, Any] | None


def _dgi_headers(cfg: EntityConfig, with_json: bool = False) -> dict[str, str]:
    headers = {
        "Authorization": f"Bearer {cfg.token}",
        "Accept": "application/json",
    }
    if with_json:
        headers["Content-Type"] = "application/json"
    return headers


def dgi_request(
    cfg: EntityConfig,
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    timeout: float = 30.0,
) -> DgiHttpResponse:
    """Execute un appel HTTP REST JSON vers la passerelle DGI."""
    url = f"{cfg.base_url.rstrip('/')}{path}"
    body_bytes = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=body_bytes,
        headers=_dgi_headers(cfg, with_json=payload is not None),
        method=method.upper(),
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status_code = int(getattr(resp, "status", 200))
            raw_text = resp.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw_text) if raw_text else {}
            except json.JSONDecodeError:
                parsed = None
            return DgiHttpResponse(
                ok=200 <= status_code < 300,
                status_code=status_code,
                text=raw_text,
                data=parsed if isinstance(parsed, dict) else None,
            )
    except urllib.error.HTTPError as err:
        raw_text = err.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw_text) if raw_text else None
        except json.JSONDecodeError:
            parsed = None
        return DgiHttpResponse(
            ok=False,
            status_code=int(err.code),
            text=raw_text,
            data=parsed if isinstance(parsed, dict) else None,
        )


def dgi_cancel_pending(cfg: EntityConfig, uid: str) -> bool:
    """Annule une requete en attente cote DGI. Renvoie True si confirmee."""
    try:
        encoded_uid = urllib.parse.quote(str(uid), safe="")
        res = dgi_request(cfg, "PUT", f"/api/invoice/{encoded_uid}/cancel")
        return res.ok
    except Exception:
        return False


def dgi_get_info_status(cfg: EntityConfig) -> DgiHttpResponse:
    """Consulte le statut e-MCF sur /api/info/status."""
    return dgi_request(cfg, "GET", "/api/info/status")


def dgi_get_pending_invoices(cfg: EntityConfig) -> DgiHttpResponse:
    """Consulte les requetes en attente sur /api/invoice."""
    return dgi_request(cfg, "GET", "/api/invoice")


def dgi_post_invoice(cfg: EntityConfig, payload: dict[str, Any]) -> DgiHttpResponse:
    """Soumet une facture (etape 1) sur POST /api/invoice."""
    return dgi_request(cfg, "POST", "/api/invoice", payload=payload)


def dgi_confirm_invoice(cfg: EntityConfig, uid: str) -> DgiHttpResponse:
    """Confirme une facture (etape 2) sur PUT /api/invoice/{uid}/confirm."""
    encoded_uid = urllib.parse.quote(str(uid), safe="")
    return dgi_request(cfg, "PUT", f"/api/invoice/{encoded_uid}/confirm")
