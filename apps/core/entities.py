"""Configuration et resolution stricte des 6 entites emettrices."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class EntityConfig:
    """Configuration fiscale et coordonnees d'une entite emettrice."""

    entity: str
    armateur_code: str
    company_name: str
    is_prod: bool
    base_url: str
    ifu: str
    nim: str
    token: str
    rccm: str
    address: str
    contact: str


def is_prod_env() -> bool:
    """Indique si l'environnement applicatif courant est en production selon les préférences en base."""
    try:
        from apps.core.models import SystemPreference
        prefs = SystemPreference.get_solo()
        return prefs.is_production
    except Exception:
        app_env = (os.environ.get("APP_ENV") or os.environ.get("DGI_ENV") or "dev").lower().strip()
        return app_env in ("prod", "production")


def get_active_base_url() -> str:
    """Retourne l'URL de la passerelle DGI selon le mode en base de données."""
    try:
        from apps.core.models import SystemPreference
        prefs = SystemPreference.get_solo()
        return prefs.api_mecef_url
    except Exception:
        dev_url = os.environ.get("DGI_DEV_URL") or "https://developper.impots.bj/sygmef-emcf"
        prod_url = os.environ.get("DGI_PROD_URL") or "https://sygmef.impots.bj/emcf"
        return prod_url if is_prod_env() else dev_url


def _default_dev_creds() -> tuple[str, str, str]:
    db_agl_token, _, _, _ = _get_db_prefs()
    token = os.environ.get("AGL_DEV_TOKEN") or os.environ.get("AGL_API_TOKEN") or db_agl_token or ""
    nim = os.environ.get("AGL_DEV_NIM") or os.environ.get("AGL_NIM") or "TS01020135"
    ifu = os.environ.get("AGL_DEV_IFU") or os.environ.get("AGL_IFU") or "0202430066359"
    return token, nim, ifu


def _get_db_prefs() -> tuple[str, str, str, str]:
    """Récupère les jetons déchiffrés et IFU stockés dynamiquement en base de données."""
    try:
        from apps.core.models import SystemPreference
        prefs = SystemPreference.get_solo()
        return (
            (prefs.get_token_agl() or "").strip(),
            (prefs.ifu_emetteur or "").strip(),
            (prefs.get_token_cosco() or "").strip(),
            (prefs.ifu_cosco or "").strip(),
        )
    except Exception:
        return "", "", "", ""


def get_entity_config(entity: str | None) -> EntityConfig:
    """Retourne la configuration d'une entite (repli AGL uniquement pour affichage)."""
    norm = (entity or "AGL").upper().strip()
    prod = is_prod_env()
    base_url = get_active_base_url()
    default_dev_token, default_dev_nim, default_dev_ifu = _default_dev_creds()
    db_agl_token, db_agl_ifu, db_cosco_token, db_cosco_ifu = _get_db_prefs()

    if norm in ("COSCO", "COS", "COSCO SHIPPING", "COSCO SHIPPING LINES"):
        cosco_dev_token = os.environ.get("COSCO_DEV_TOKEN") or ""
        has_cosco_token = bool(db_cosco_token or cosco_dev_token)
        token_env = (os.environ.get("COSCO_PROD_TOKEN") or "") if prod else (cosco_dev_token or default_dev_token)
        ifu_env = (
            (os.environ.get("COSCO_PROD_IFU") or "3202417552675")
            if prod
            else ((os.environ.get("COSCO_DEV_IFU") or "3202417552675") if has_cosco_token else default_dev_ifu)
        )
        return EntityConfig(
            entity="COSCO",
            armateur_code="COSCO",
            company_name="AFRICA GLOBAL LOGISTICS BENIN POUR LE COMPTE DE COSCO SHIPPING LINES",
            is_prod=prod,
            base_url=base_url,
            ifu=(db_cosco_ifu if (prod or has_cosco_token) else default_dev_ifu) or ifu_env,
            nim=(
                (os.environ.get("COSCO_PROD_NIM") or "")
                if prod
                else ((os.environ.get("COSCO_DEV_NIM") or "EM01547234") if has_cosco_token else default_dev_nim)
            ),
            token=(token_env if (prod and os.environ.get("COSCO_PROD_TOKEN")) else (db_cosco_token or token_env)),
            rccm="RCCM RB/COT/07 B 2141",
            address="01 BP 433 COTONOU, ZONE PORTUAIRE BOULEVARD DE FRANCE QUARTIER ZONGO EHUZU Cotonou",
            contact="57003048 / aglbenin.cosco@aglgroup.com",
        )

    if norm in ("OOCL", "ORIENT OVERSEAS", "ORIENT OVERSEAS CONTAINER LINE"):
        return EntityConfig(
            entity="OOCL",
            armateur_code="OOCL",
            company_name="AFRICA GLOBAL LOGISTICS BENIN POUR LE COMPTE DE ORIENT OVERSEAS CONTAINER LINE",
            is_prod=prod,
            base_url=base_url,
            ifu=(os.environ.get("OOCL_PROD_IFU") or "") if prod else (os.environ.get("OOCL_DEV_IFU") or default_dev_ifu),
            nim=(os.environ.get("OOCL_PROD_NIM") or "") if prod else (os.environ.get("OOCL_DEV_NIM") or default_dev_nim),
            token=(os.environ.get("OOCL_PROD_TOKEN") or "") if prod else (os.environ.get("OOCL_DEV_TOKEN") or default_dev_token),
            rccm="RCCM RB/COT/07 B 2141",
            address="Zone Portuaire, Boulevard de France, 01 BP 433 Cotonou",
            contact="aglbenin.oocl@aglgroup.com",
        )

    if norm in ("GSL", "GOLD STAR", "GOLD STAR LINE"):
        return EntityConfig(
            entity="GSL",
            armateur_code="GSL",
            company_name="AFRICA GLOBAL LOGISTICS BENIN POUR LE COMPTE DE GOLD STAR LINE",
            is_prod=prod,
            base_url=base_url,
            ifu=(os.environ.get("GSL_PROD_IFU") or "") if prod else (os.environ.get("GSL_DEV_IFU") or default_dev_ifu),
            nim=(os.environ.get("GSL_PROD_NIM") or "") if prod else (os.environ.get("GSL_DEV_NIM") or default_dev_nim),
            token=(os.environ.get("GSL_PROD_TOKEN") or "") if prod else (os.environ.get("GSL_DEV_TOKEN") or default_dev_token),
            rccm="RCCM RB/COT/07 B 2141",
            address="Zone Portuaire, Boulevard de France, 01 BP 433 Cotonou",
            contact="aglbenin.gsl@aglgroup.com",
        )

    if norm in ("MUO", "UNITED OPERATOR", "MARITIME UNITED OPERATOR"):
        return EntityConfig(
            entity="MUO",
            armateur_code="MUO",
            company_name="AFRICA GLOBAL LOGISTICS BENIN POUR LE COMPTE DE MARITIME UNITED OPERATOR",
            is_prod=prod,
            base_url=base_url,
            ifu=(os.environ.get("MUO_PROD_IFU") or "") if prod else (os.environ.get("MUO_DEV_IFU") or default_dev_ifu),
            nim=(os.environ.get("MUO_PROD_NIM") or "") if prod else (os.environ.get("MUO_DEV_NIM") or default_dev_nim),
            token=(os.environ.get("MUO_PROD_TOKEN") or "") if prod else (os.environ.get("MUO_DEV_TOKEN") or default_dev_token),
            rccm="RCCM RB/COT/07 B 2141",
            address="Zone Portuaire, Boulevard de France, 01 BP 433 Cotonou",
            contact="aglbenin.muo@aglgroup.com",
        )

    if norm in ("SOCOPAO", "SOC"):
        return EntityConfig(
            entity="SOCOPAO",
            armateur_code="SOCOPAO",
            company_name="SOCOPAO BENIN",
            is_prod=prod,
            base_url=base_url,
            ifu=(os.environ.get("SOCOPAO_PROD_IFU") or "0202430066359") if prod else (os.environ.get("SOCOPAO_DEV_IFU") or "0202430066359"),
            nim=(os.environ.get("SOCOPAO_PROD_NIM") or "") if prod else (os.environ.get("SOCOPAO_DEV_NIM") or "TS01020135"),
            token=(os.environ.get("SOCOPAO_PROD_TOKEN") or "") if prod else (os.environ.get("SOCOPAO_DEV_TOKEN") or default_dev_token),
            rccm="RCCM_RB/COT/07-B-2141",
            address="Port de Cotonou, Zone Portuaire, Benin",
            contact="0144242964",
        )

    token_agl_env = (os.environ.get("AGL_PROD_TOKEN") or "") if prod else (os.environ.get("AGL_DEV_TOKEN") or default_dev_token)
    ifu_agl_env = (os.environ.get("AGL_PROD_IFU") or "0202430066359") if prod else (os.environ.get("AGL_DEV_IFU") or default_dev_ifu)

    return EntityConfig(
        entity="AGL",
        armateur_code="AGL",
        company_name="Africa Global Logistics Benin",
        is_prod=prod,
        base_url=base_url,
        ifu=db_agl_ifu or ifu_agl_env,
        nim=(os.environ.get("AGL_PROD_NIM") or "") if prod else (os.environ.get("AGL_DEV_NIM") or default_dev_nim),
        token=db_agl_token or token_agl_env,
        rccm="RCCM_RB/COT/07-B-2141",
        address="Zone Portuaire, Boulevard de France, Quartier Zongo Ehuzu, 01 BP 433 Cotonou",
        contact="0144242964",
    )


def resolve_entity(entity: str | None) -> str | None:
    """Resolution stricte d'une entite emettrice pour interdire tout repli silencieux."""
    norm = str(entity or "").upper().strip()
    if not norm:
        return None
    cfg = get_entity_config(norm)
    if cfg.entity != "AGL":
        return cfg.entity
    if norm == "AGL" or norm.startswith("AGL ") or "AFRICA GLOBAL" in norm:
        return "AGL"
    return None
