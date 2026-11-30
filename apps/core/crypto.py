"""Module de chiffrement symétrique au repos pour les secrets sensibles (tokens e-MECeF)."""
from __future__ import annotations

import base64
import hashlib
import os
from cryptography.fernet import Fernet, InvalidToken

DEFAULT_PASSPHRASE = "je suis doit etre inviolable"


def _get_fernet() -> Fernet:
    """Dérive une clé Fernet 256-bit à partir de la phrase de passe configurée."""
    from django.conf import settings

    env_pass = (os.environ.get("TOKEN_ENCRYPTION_KEY") or "").strip()
    if getattr(settings, "IS_PROD", False) and (not env_pass or env_pass == DEFAULT_PASSPHRASE):
        raise RuntimeError(
            "TOKEN_ENCRYPTION_KEY doit etre defini avec une valeur securisee en production."
        )
    raw_passphrase = env_pass or DEFAULT_PASSPHRASE
    derived_key = base64.urlsafe_b64encode(hashlib.sha256(raw_passphrase.encode("utf-8")).digest())
    return Fernet(derived_key)


def encrypt_token(plain_token: str | None) -> str:
    """Chiffre un jeton en clair avant persistance en base. Retourne une chaîne chiffrée préfixée."""
    if not plain_token:
        return ""
    stripped = plain_token.strip()
    if not stripped:
        return ""
    # Si la valeur est déjà chiffrée sous notre préfixe, on ne re-chiffre pas
    if stripped.startswith("enc::"):
        return stripped
    fernet = _get_fernet()
    encrypted_bytes = fernet.encrypt(stripped.encode("utf-8"))
    return f"enc::{encrypted_bytes.decode('utf-8')}"


def decrypt_token(stored_token: str | None) -> str:
    """Déchiffre un jeton lu en base. Rétrocompatible si le jeton n'était pas chiffré."""
    if not stored_token:
        return ""
    stripped = stored_token.strip()
    if not stripped:
        return ""
    if not stripped.startswith("enc::"):
        # Valeur historique non chiffrée
        return stripped
    payload = stripped[len("enc::"):]
    try:
        fernet = _get_fernet()
        decrypted_bytes = fernet.decrypt(payload.encode("utf-8"))
        return decrypted_bytes.decode("utf-8")
    except InvalidToken:
        return ""
