"""Garde-fous serveur : verification X-Unlock-Code, anti-bruteforce et ALLOW_DB_RESET."""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import os
from datetime import timedelta
from functools import wraps
from typing import Any, Callable

from django.conf import settings
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from rest_framework.request import Request

from apps.core.entities import is_prod_env
from apps.core.models import UnlockAttempt

MAX_FAILURES = 5
WINDOW_MINUTES = 15
DEV_DEFAULT_UNLOCK_CODE = "0000"


def _is_effective_prod() -> bool:
    return bool(getattr(settings, "IS_PROD", False) or is_prod_env())


def get_unlock_code() -> str:
    """Lit dynamiquement le code secret serveur (sans jamais l'exposer au client)."""
    env_code = (os.environ.get("DGI_UNLOCK_CODE") or "").strip()
    if env_code:
        return env_code
    return "" if _is_effective_prod() else DEV_DEFAULT_UNLOCK_CODE


def is_db_reset_allowed() -> bool:
    """Autorise la remise a zero DB uniquement hors prod ou si explicitement active."""
    raw = os.environ.get("ALLOW_DB_RESET")
    if _is_effective_prod():
        return str(raw or "").lower() == "true"
    return str(raw if raw is not None else "true").lower() == "true"


def safe_equal(a: str, b: str) -> bool:
    """Comparaison cryptographique a temps constant via SHA-256."""
    digest_a = hashlib.sha256(str(a).encode("utf-8")).digest()
    digest_b = hashlib.sha256(str(b).encode("utf-8")).digest()
    return hmac.compare_digest(digest_a, digest_b)


def _extract_client_ip(request: Request | Any) -> str:
    """Extrait l'IP cliente de facon fiable (ignore X-Forwarded-For non approuve, valide le format IP)."""
    trust_proxy = os.environ.get("TRUST_X_FORWARDED_FOR", "false").lower() == "true"
    candidate = ""
    if trust_proxy:
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
        if forwarded:
            candidate = str(forwarded).split(",")[0].strip()
    if not candidate:
        candidate = str(request.META.get("REMOTE_ADDR") or "").strip()
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return "127.0.0.1"


def reset_unlock_failures() -> None:
    """Reinitialise tous les compteurs d'echecs (usage tests)."""
    UnlockAttempt.objects.all().delete()


def require_unlock(view_func: Callable[..., Any]) -> Callable[..., Any]:
    """Exige le header X-Unlock-Code et protege contre le bruteforce."""

    @wraps(view_func)
    def _wrapped(request: Request, *args: Any, **kwargs: Any) -> Any:
        unlock_code = get_unlock_code()
        is_auth_user = bool(request.user and request.user.is_authenticated)
        if not unlock_code and not is_auth_user:
            return JsonResponse(
                {
                    "success": False,
                    "code": "UNLOCK_NOT_CONFIGURED",
                    "message": "Code de deblocage non configure sur le serveur (DGI_UNLOCK_CODE). Action refusee.",
                },
                status=503,
            )

        ip = _extract_client_ip(request)
        now = timezone.now()
        window = timedelta(minutes=WINDOW_MINUTES)

        with transaction.atomic():
            attempt = UnlockAttempt.objects.select_for_update().filter(ip_address=ip).first()
            if attempt and attempt.first_attempt_at and (now - attempt.first_attempt_at) > window:
                attempt.delete()
                attempt = None

            if attempt and attempt.count >= MAX_FAILURES:
                return JsonResponse(
                    {
                        "success": False,
                        "code": "UNLOCK_LOCKED",
                        "message": "Trop de codes errones. Reessayez dans 15 minutes.",
                    },
                    status=429,
                )

            provided = request.headers.get("X-Unlock-Code", "")
            # Validation : accepté s'il correspond soit au mot de passe de l'utilisateur connecté, soit au code de déblocage serveur
            user_auth_ok = False
            if request.user and request.user.is_authenticated and provided:
                user_auth_ok = request.user.check_password(provided)

            server_code_ok = bool(unlock_code and provided and safe_equal(provided, unlock_code))

            if not (user_auth_ok or server_code_ok):
                if attempt:
                    attempt.count += 1
                    attempt.save(update_fields=["count"])
                else:
                    UnlockAttempt.objects.create(ip_address=ip, count=1, first_attempt_at=now)
                return JsonResponse(
                    {
                        "success": False,
                        "code": "UNLOCK_INVALID",
                        "message": "Mot de passe / Code d'autorisation incorrect. Action refusée.",
                    },
                    status=401,
                )

            if attempt:
                attempt.delete()

        return view_func(request, *args, **kwargs)

    return _wrapped


def require_db_reset_allowed(view_func: Callable[..., Any]) -> Callable[..., Any]:
    """Refuse toute purge de base si ALLOW_DB_RESET est desactive."""

    @wraps(view_func)
    def _wrapped(request: Request, *args: Any, **kwargs: Any) -> Any:
        if not is_db_reset_allowed():
            return JsonResponse(
                {
                    "success": False,
                    "message": "Remise a zero de la base desactivee dans cet environnement (ALLOW_DB_RESET).",
                },
                status=403,
            )
        return view_func(request, *args, **kwargs)

    return _wrapped
