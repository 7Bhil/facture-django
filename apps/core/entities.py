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
    """Indique si l'environnement applicatif courant est en production."""
    app_env = (os.environ.get("APP_ENV") or os.environ.get("DGI_ENV") or "dev").lower().strip()
    return app_env in ("prod", "production")


def get_active_base_url() -> str:
    """Retourne l'URL de la passerelle DGI selon APP_ENV."""
    dev_url = os.environ.get("DGI_DEV_URL") or "https://developper.impots.bj/sygmef-emcf"
    prod_url = os.environ.get("DGI_PROD_URL") or "https://sygmef.impots.bj/emcf"
    return prod_url if is_prod_env() else dev_url


def _default_dev_creds() -> tuple[str, str, str]:
    token = os.environ.get("AGL_DEV_TOKEN") or os.environ.get("AGL_API_TOKEN") or ""
    nim = os.environ.get("AGL_DEV_NIM") or os.environ.get("AGL_NIM") or "TS01020135"
    ifu = os.environ.get("AGL_DEV_IFU") or os.environ.get("AGL_IFU") or "0202430066359"
    return token, nim, ifu


def get_entity_config(entity: str | None) -> EntityConfig:
    """Retourne la configuration d'une entite (repli AGL uniquement pour affichage)."""
    norm = (entity or "AGL").upper().strip()
    prod = is_prod_env()
    base_url = get_active_base_url()
    default_dev_token, default_dev_nim, default_dev_ifu = _default_dev_creds()

    if norm == "COSCO" or "COSCO" in norm or norm == "COS":
        cosco_dev_token = os.environ.get("COSCO_DEV_TOKEN") or ""
        return EntityConfig(
            entity="COSCO",
            armateur_code="COSCO",
            company_name="AFRICA GLOBAL LOGISTICS BENIN POUR LE COMPTE DE COSCO SHIPPING LINES",
            is_prod=prod,
            base_url=base_url,
            ifu=(
                (os.environ.get("COSCO_PROD_IFU") or "3202417552675")
                if prod
                else ((os.environ.get("COSCO_DEV_IFU") or "3202417552675") if cosco_dev_token else default_dev_ifu)
            ),
            nim=(
                (os.environ.get("COSCO_PROD_NIM") or "")
                if prod
                else ((os.environ.get("COSCO_DEV_NIM") or "EM01547234") if cosco_dev_token else default_dev_nim)
            ),
            token=(os.environ.get("COSCO_PROD_TOKEN") or "") if prod else (cosco_dev_token or default_dev_token),
            rccm="RCCM RB/COT/07 B 2141",
            address="01 BP 433 COTONOU, ZONE PORTUAIRE BOULEVARD DE FRANCE QUARTIER ZONGO EHUZU Cotonou",
            contact="57003048 / aglbenin.cosco@aglgroup.com",
        )

    if norm == "OOCL" or "OOCL" in norm or "ORIENT OVERSEAS" in norm:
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

    if norm == "GSL" or "GSL" in norm or "GOLD STAR" in norm:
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

    if norm == "MUO" or "MUO" in norm or "UNITED OPERATOR" in norm:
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

    return EntityConfig(
        entity="AGL",
        armateur_code="AGL",
        company_name="Africa Global Logistics Benin",
        is_prod=prod,
        base_url=base_url,
        ifu=(os.environ.get("AGL_PROD_IFU") or "0202430066359") if prod else (os.environ.get("AGL_DEV_IFU") or default_dev_ifu),
        nim=(os.environ.get("AGL_PROD_NIM") or "") if prod else (os.environ.get("AGL_DEV_NIM") or default_dev_nim),
        token=(os.environ.get("AGL_PROD_TOKEN") or "") if prod else (os.environ.get("AGL_DEV_TOKEN") or default_dev_token),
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
