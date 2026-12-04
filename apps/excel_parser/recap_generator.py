"""Generateur natif en memoire (BytesIO) du classeur Excel RECAP prerempli.

Strictement aligne sur la forme, les formules et les unites (HT/TTC) de recap1.xlsx :
- Onglet 'Répartition Cosco' : C6 (ISPS TTC), C7 (Echange TTC), C8 (Admin Docs TTC),
  C9 (Timbre 0%), C12:C14 (Commission/ComTimbre/Sydonia HT), C25 (Lettre TTC),
  C26 (Rectif TTC), C27 (CNCB 0%), C28 (DTMFL 0%), N6 (Surestaries Debours HT),
  N20 (Surestaries Prestations HT). Aucune ligne B11/C11.
- Onglet 'GSL - MUO - MOLCC - Tramp' : C6 (ISPS 0%), C7 (Echange HT), C8 (Admin Docs HT),
  C9 (Timbre 0%), C13:C15 (Comm/ComTimbre/Sydonia HT), C23 (Lettre TTC), C24 (Rectif TTC),
  C25 (CNCB 0%), C26 (DTMFL 0%), O6 (Surestaries Debours HT), O20 (Surestaries Prestations HT).
"""
from __future__ import annotations

import io
import os
from typing import Any

import openpyxl
from django.conf import settings

from apps.excel_parser.recap1_engine import (
    classify_line,
    compute_recap1_from_manual_lines,
    round_std,
)


def _strip_bl_suffix(raw_ref: str) -> str:
    clean = str(raw_ref or "").strip()
    for suffix in ("-SUR-AGL", "-SUR-COSCO", "-SUR", "-AGL", "-COSCO"):
        if clean.upper().endswith(suffix):
            return clean[: -len(suffix)]
    return clean


def _reconstruct_presplit_cosco(items: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Reconstitue les cellules d'entree recap1.xlsx depuis des lignes deja scindees AGL/COSCO."""
    ech_agl = 0.0
    ech_cos = 0.0
    isps_cos = 0.0
    timbre = 0.0
    lettre = 0.0
    rectif = 0.0
    cncb = 0.0
    dtmfl = 0.0
    sur_deb_ht = 0.0
    sur_prest_ht = 0.0

    for it in items:
        code = str(it.get("code") or "").upper().strip()
        desig = str(it.get("designation") or it.get("name") or "").strip()
        grp = str(it.get("groupe_taxe") or it.get("tax_group") or "B").upper().strip()
        amt = float(
            it.get("line_total_ttc")
            or it.get("total_ligne_ttc")
            or it.get("montant_ttc")
            or it.get("unit_price_ttc")
            or 0
        )
        if amt <= 0:
            continue
        cat = classify_line(code, desig, grp)

        if cat == "SUR_DEB":
            sur_deb_ht += round(amt / 1.18, 2) if grp == "B" else amt
        elif cat == "SUR_PREST":
            sur_prest_ht += round(amt / 1.18, 2) if grp == "B" else amt
        elif code == "REC-ISPS-COS" or (cat == "ISPS" and "COS" in code):
            isps_cos += amt
        elif code == "REC-ECH-COS":
            ech_cos += amt
        elif code == "REC-ECH-AGL":
            ech_agl += amt
        elif cat == "TIMBRE":
            timbre += amt
        elif cat == "LETTRE":
            lettre += amt
        elif cat == "RECTIF":
            rectif += amt
        elif cat == "CNCB":
            cncb += amt
        elif cat == "DTMFL":
            dtmfl += amt
        else:
            ech_agl += amt

    # Reconstitution exacte inverse de G20 = C6/2.18, G19 = (C7+C8)/2 et G6 = ISPS_AGL + (C7+C8)/2 + C15*1.18
    c6_isps = float(round_std(isps_cos * 2.18)) if isps_cos > 0 else 0.0
    isps_agl = float(int(-(- (c6_isps * 0.54128) // 1))) if c6_isps > 0 else 0.0
    c7_echange = round(ech_cos * 2.0, 2) if ech_cos > 0 else 0.0
    solde_prest_ttc = max(0.0, ech_agl - isps_agl - ech_cos) if ech_agl > 0 else 0.0
    c12_comm_ht = round(solde_prest_ttc / 1.18, 2) if solde_prest_ttc > 0 else 0.0

    t1 = {
        "redevanceIsps": c6_isps,
        "echangeConnaissement": c7_echange,
        "echangeConnaissementHt": round(c7_echange / 1.18, 2) if c7_echange > 0 else 0.0,
        "adminDocsFee": 0.0,
        "adminDocsFeeHt": 0.0,
        "timbreFiscal": timbre,
        "commission": c12_comm_ht,
        "commissionTimbre": 0.0,
        "fraisSydonia": 0.0,
        "lettreGarantie": lettre,
        "rectifManifeste": rectif,
        "redevanceCncb": cncb,
        "redevanceDtmfl": dtmfl,
    }
    sur = {}
    if sur_deb_ht > 0 or sur_prest_ht > 0:
        sur = {
            "surestariesArmateur": round(sur_deb_ht, 2),
            "cisionHt": round(sur_prest_ht, 2),
        }
    return t1, sur


def generate_recap_excel_buffer(invoice: dict[str, Any], template_path: str | None = None) -> bytes:
    """Genere le fichier .xlsx RECAP en memoire a partir du modele officiel recap1.xlsx."""
    tpl = template_path or settings.RECAP_TEMPLATE_PATH
    if not os.path.exists(tpl):
        raise FileNotFoundError(f"Fichier modele recap introuvable : {tpl}")

    recap = invoice.get("recap") or invoice.get("payload_recap") or {}
    t1 = dict(recap.get("tableau1") or {})
    cosco_split = dict(recap.get("coscoSplit") or {})
    surestaries = dict(recap.get("surestaries") or {})

    items = list(invoice.get("items") or [])
    siblings_has_cosco = False

    # N'interroger la BDD que si on telecharge depuis une facture persistee (id present)
    # ou si aucun item explicite n'a ete fourni (evite d'ecraser une saisie manuelle en cours !).
    if not t1 and (invoice.get("id") or not items):
        try:
            from apps.invoices.models import Facture

            raw_ref = str(
                invoice.get("dossier_ref")
                or invoice.get("reference_dossier")
                or invoice.get("bl_number")
                or invoice.get("blNumber")
                or ""
            ).strip()
            clean_bl = _strip_bl_suffix(raw_ref)
            inv_type = str(invoice.get("type_facture") or invoice.get("invoice_type") or "FV").upper()

            if clean_bl:
                allowed_refs = [
                    clean_bl,
                    f"{clean_bl}-AGL",
                    f"{clean_bl}-COSCO",
                    f"{clean_bl}-SUR",
                    f"{clean_bl}-SUR-AGL",
                    f"{clean_bl}-SUR-COSCO",
                ]
                base_qs = (
                    Facture.objects.filter(
                        reference_dossier__in=allowed_refs,
                        type_facture=inv_type,
                    )
                    .exclude(statut__in=[Facture.STATUT_REJETE, Facture.STATUT_AVOIR_ANNULE])
                )
                db_f = base_qs.filter(payload_recap__isnull=False).first()
                if db_f and db_f.payload_recap and (db_f.payload_recap.get("tableau1") or db_f.payload_recap.get("surestaries")):
                    recap = db_f.payload_recap
                    t1 = dict(recap.get("tableau1") or {})
                    cosco_split = dict(recap.get("coscoSplit") or {})
                    surestaries = dict(recap.get("surestaries") or {})
                    siblings_has_cosco = base_qs.filter(entity="COSCO").exists()
                else:
                    siblings = list(base_qs.prefetch_related("lignes"))
                    if siblings:
                        siblings_has_cosco = any(s.entity == "COSCO" for s in siblings)
                        items = [
                            {
                                "code": ln.code,
                                "designation": ln.designation,
                                "groupe_taxe": ln.groupe_taxe,
                                "total_ligne_ttc": ln.total_ligne_ttc,
                                "amount_mode": "TTC",
                            }
                            for sib in siblings
                            for ln in sib.lignes.all()
                        ]
        except Exception:
            pass

    # Identification exacte de l'armateur COSCO
    raw_entity = str(invoice.get("entity") or invoice.get("lineName") or "").upper()
    raw_ref = str(
        invoice.get("dossier_ref")
        or invoice.get("reference_dossier")
        or invoice.get("bl_number")
        or invoice.get("blNumber")
        or ""
    ).upper()
    is_cosco = bool(
        cosco_split.get("isCosco")
        or invoice.get("isCosco")
        or siblings_has_cosco
        or "COSCO" in raw_entity
        or raw_ref.startswith("COSU")
        or "COSCO" in raw_ref
    )

    # Reconstitution deterministe depuis `items` lorsque tableau1 est absent
    if not t1 and items:
        has_presplit = is_cosco and any(
            str(it.get("code") or "").upper() in ("REC-ECH-COS", "REC-LET-COS")
            or (
                str(it.get("code") or "").upper() == "REC-ISPS-COS"
                and any(str(x.get("code") or "").upper() == "REC-ECH-AGL" for x in items)
                and not any(str(x.get("code") or "").upper() == "ADMIN-DOCS" for x in items)
            )
            for it in items
        )
        if has_presplit:
            t1, surestaries = _reconstruct_presplit_cosco(items)
        else:
            computed = compute_recap1_from_manual_lines(items, is_cosco=is_cosco)
            t1 = computed["payload_recap"]["tableau1"]
            if not surestaries and computed["payload_recap"]["surestaries"]:
                surestaries = computed["payload_recap"]["surestaries"]

    wb = openpyxl.load_workbook(tpl)
    target_sheet_name = "Répartition Cosco" if is_cosco else "GSL - MUO - MOLCC - Tramp"

    for sheet_name in list(wb.sheetnames):
        if sheet_name != target_sheet_name:
            del wb[sheet_name]

    sheet = wb[target_sheet_name]

    def set_num(cell_ref: str, val: Any) -> None:
        if val is None or val == 0:
            sheet[cell_ref] = None
        else:
            sheet[cell_ref] = round(float(val), 2)

    def set_text(cell_ref: str, val: Any) -> None:
        if val:
            sheet[cell_ref] = str(val).strip()

    has_sur = bool(
        surestaries
        and (
            surestaries.get("surestariesArmateur")
            or surestaries.get("cisionHt")
            or surestaries.get("cisionSurSurestaries")
            or surestaries.get("montantFactureDroite")
        )
    )

    if is_cosco:
        # Onglet 'Répartition Cosco' : C6/C7/C8/C25/C26 en TTC, C9/C27/C28 en 0%, C12:C14 en HT
        set_num("C6", t1.get("redevanceIsps"))
        set_num("C7", t1.get("echangeConnaissement"))
        set_num("C8", t1.get("adminDocsFee"))
        set_num("C9", t1.get("timbreFiscal"))
        set_num("C12", t1.get("commission"))
        set_num("C13", t1.get("commissionTimbre"))
        set_num("C14", t1.get("fraisSydonia"))

        set_num("C25", t1.get("lettreGarantie"))
        set_num("C26", t1.get("rectifManifeste"))
        set_num("C27", t1.get("redevanceCncb"))
        set_num("C28", t1.get("redevanceDtmfl"))

        if has_sur:
            debours_lines = [v for v in (surestaries.get("deboursLines") or []) if v]
            if debours_lines:
                if len(debours_lines) > 7:
                    debours_lines = debours_lines[:6] + [round(sum(debours_lines[6:]), 2)]
                for idx, row_idx in enumerate(range(6, 13)):
                    if idx < len(debours_lines):
                        set_num(f"N{row_idx}", debours_lines[idx])
                    else:
                        sheet[f"N{row_idx}"] = None
            else:
                ht_debours = surestaries.get("surestariesArmateur")
                set_num("N6", ht_debours)
                for row_idx in range(7, 13):
                    sheet[f"N{row_idx}"] = None

            prest_lines = [v for v in (surestaries.get("prestationsLines") or []) if v]
            if prest_lines:
                if len(prest_lines) > 7:
                    prest_lines = prest_lines[:6] + [round(sum(prest_lines[6:]), 2)]
                for idx, row_idx in enumerate(range(20, 27)):
                    if idx < len(prest_lines):
                        set_num(f"N{row_idx}", prest_lines[idx])
                    else:
                        sheet[f"N{row_idx}"] = None
            else:
                if surestaries.get("cisionHt") is not None:
                    ht_prest = surestaries.get("cisionHt")
                else:
                    base_prest = surestaries.get("cisionSurSurestaries")
                    tva_p = surestaries.get("tvaPrestation", 0)
                    ht_prest = (
                        (base_prest - tva_p)
                        if (tva_p and tva_p > 0 and base_prest and base_prest > tva_p)
                        else base_prest
                    )

                set_num("N20", ht_prest)
                for row_idx in range(21, 27):
                    sheet[f"N{row_idx}"] = None
        else:
            for row_idx in [6, 7, 8, 9, 10, 11, 12, 20, 21, 22, 23, 24, 25, 26]:
                sheet[f"N{row_idx}"] = None
    else:
        # Onglet 'GSL - MUO - MOLCC - Tramp' :
        # C7 (Echange) et C8 (Admin Docs) DOIVENT etre en HT car C11 = (C7+C8)*18% et C19 = C10+C11+C16+C17 !
        if t1.get("echangeConnaissementHt") is not None:
            ech_ht = t1.get("echangeConnaissementHt")
        else:
            raw_ech = float(t1.get("echangeConnaissement") or 0)
            ech_ht = round(raw_ech / 1.18, 2) if raw_ech > 0 else 0.0

        if t1.get("adminDocsFeeHt") is not None:
            adm_ht = t1.get("adminDocsFeeHt")
        else:
            raw_adm = float(t1.get("adminDocsFee") or 0)
            adm_ht = round(raw_adm / 1.18, 2) if raw_adm > 0 else 0.0

        set_num("C6", t1.get("redevanceIsps"))
        set_num("C7", ech_ht)
        set_num("C8", adm_ht)
        set_num("C9", t1.get("timbreFiscal"))
        set_num("C13", t1.get("commission"))
        set_num("C14", t1.get("commissionTimbre"))
        set_num("C15", t1.get("fraisSydonia"))

        set_num("C23", t1.get("lettreGarantie"))
        set_num("C24", t1.get("rectifManifeste"))
        set_num("C25", t1.get("redevanceCncb"))
        set_num("C26", t1.get("redevanceDtmfl"))

        if t1.get("numFacEchange"):
            set_text("G6", t1.get("numFacEchange"))
            set_text("G7", t1.get("numFacEchange"))
            set_text("G8", t1.get("numFacEchange"))
        if t1.get("numFacLettre"):
            set_text("G9", t1.get("numFacLettre"))
        if t1.get("numFacRectif"):
            set_text("G10", t1.get("numFacRectif"))
        if t1.get("numFacRedevanceManif"):
            set_text("G11", t1.get("numFacRedevanceManif"))
        if t1.get("numFacTrafic"):
            set_text("G12", t1.get("numFacTrafic"))

        sheet["H33"] = "=H14"

        if has_sur:
            debours_lines = [v for v in (surestaries.get("deboursLines") or []) if v]
            if debours_lines:
                if len(debours_lines) > 7:
                    debours_lines = debours_lines[:6] + [round(sum(debours_lines[6:]), 2)]
                for idx, row_idx in enumerate(range(6, 13)):
                    if idx < len(debours_lines):
                        set_num(f"O{row_idx}", debours_lines[idx])
                    else:
                        sheet[f"O{row_idx}"] = None
            else:
                ht_debours = surestaries.get("surestariesArmateur")
                set_num("O6", ht_debours)
                for row_idx in range(7, 13):
                    sheet[f"O{row_idx}"] = None

            prest_lines = [v for v in (surestaries.get("prestationsLines") or []) if v]
            if prest_lines:
                if len(prest_lines) > 7:
                    prest_lines = prest_lines[:6] + [round(sum(prest_lines[6:]), 2)]
                for idx, row_idx in enumerate(range(20, 27)):
                    if idx < len(prest_lines):
                        set_num(f"O{row_idx}", prest_lines[idx])
                    else:
                        sheet[f"O{row_idx}"] = None
            else:
                if surestaries.get("cisionHt") is not None:
                    ht_prest = surestaries.get("cisionHt")
                else:
                    base_prest = surestaries.get("cisionSurSurestaries")
                    tva_p = surestaries.get("tvaPrestation", 0)
                    ht_prest = (
                        (base_prest - tva_p)
                        if (tva_p and tva_p > 0 and base_prest and base_prest > tva_p)
                        else base_prest
                    )

                set_num("O20", ht_prest)
                for row_idx in range(21, 27):
                    sheet[f"O{row_idx}"] = None
        else:
            for row_idx in [6, 7, 8, 9, 10, 11, 12, 20, 21, 22, 23, 24, 25, 26]:
                sheet[f"O{row_idx}"] = None

    output = io.BytesIO()
    wb.save(output)
    wb.close()
    return output.getvalue()
