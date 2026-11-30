"""Generateur natif en memoire (BytesIO) du classeur Excel RECAP prerempli."""
from __future__ import annotations

import io
import os
from typing import Any

import openpyxl
from django.conf import settings


def generate_recap_excel_buffer(invoice: dict[str, Any], template_path: str | None = None) -> bytes:
    """Genere le fichier .xlsx RECAP en memoire a partir du modele officiel."""
    tpl = template_path or settings.RECAP_TEMPLATE_PATH
    if not os.path.exists(tpl):
        raise FileNotFoundError(f"Fichier modele recap introuvable : {tpl}")

    recap = invoice.get("recap") or invoice.get("payload_recap") or {}
    t1 = recap.get("tableau1") or {}
    cosco_split = recap.get("coscoSplit") or {}
    surestaries = recap.get("surestaries") or {}

    # Si recap est vide mais qu'on a un bl_number / reference_dossier, chercher dans la base Facture
    items = list(invoice.get("items") or [])
    if not t1:
        try:
            from apps.invoices.models import Facture
            raw_ref = str(invoice.get("dossier_ref") or invoice.get("reference_dossier") or invoice.get("bl_number") or invoice.get("blNumber") or "").strip()
            clean_bl = raw_ref
            for suffix in ("-SUR-AGL", "-SUR-COSCO", "-SUR", "-AGL", "-COSCO"):
                if clean_bl.upper().endswith(suffix):
                    clean_bl = clean_bl[: -len(suffix)]
                    break
            if clean_bl:
                db_f = (
                    Facture.objects.filter(payload_recap__isnull=False, numero_bl=clean_bl).first()
                    or Facture.objects.filter(payload_recap__isnull=False, reference_dossier__startswith=clean_bl).first()
                )
                if db_f and db_f.payload_recap:
                    recap = db_f.payload_recap
                    t1 = recap.get("tableau1") or {}
                    cosco_split = recap.get("coscoSplit") or {}
                    surestaries = recap.get("surestaries") or {}
                elif not items or invoice.get("id"):
                    # Regrouper toutes les sous-factures du meme BL (AGL, COSCO, SUR-AGL, SUR-COSCO)
                    siblings = list(
                        Facture.objects.filter(numero_bl=clean_bl).prefetch_related("lignes")
                    ) or list(
                        Facture.objects.filter(reference_dossier__startswith=clean_bl).prefetch_related("lignes")
                    )
                    if siblings:
                        items = [
                            {
                                "code": ln.code,
                                "designation": ln.designation,
                                "groupe_taxe": ln.groupe_taxe,
                                "total_ligne_ttc": ln.total_ligne_ttc,
                            }
                            for sib in siblings
                            for ln in sib.lignes.all()
                        ]
        except Exception:
            pass

    # Identification de l'armateur COSCO
    raw_entity = str(invoice.get("entity") or invoice.get("lineName") or "").upper()
    raw_ref = str(invoice.get("dossier_ref") or invoice.get("reference_dossier") or invoice.get("bl_number") or invoice.get("blNumber") or "").upper()
    is_cosco = bool(cosco_split.get("isCosco") or invoice.get("isCosco") or "COSCO" in raw_entity or raw_ref.startswith("COSU") or "COSCO" in raw_ref)

    # Si t1 est vide (facture manuelle ou telechargement depuis la base),
    # reconstituer exactement les rubriques de Table 1 et Surestaries a partir des lignes :
    if not t1 and items:
        ech_val = 0.0
        isps_val = 0.0
        timbre_val = 0.0
        lettre_val = 0.0
        rectif_val = 0.0
        admin_val = 0.0
        sydonia_val = 0.0
        comm_val = 0.0
        comm_fisc_val = 0.0
        cncb_val = 0.0
        dtmfl_val = 0.0
        sur_deb_val = 0.0
        sur_prest_ht = 0.0

        for it in items:
            code = str(it.get("code") or "").upper().strip()
            name = str(it.get("name") or it.get("designation") or "").upper().strip()
            grp = str(it.get("groupe_taxe") or it.get("tax_group") or "B").upper().strip()
            amt = float(it.get("line_total_ttc") or it.get("total_ligne_ttc") or it.get("montant_ttc") or it.get("unit_price_ttc") or 0)
            if amt <= 0:
                continue

            if (
                code.startswith("SUR-DEB")
                or code.startswith("SUR-COS")
                or "TOTAL DEBOURS" in name
                or "TOTAL DÉBOURS" in name
                or ("SURESTARIE" in name and grp != "B")
            ):
                sur_deb_val += amt
            elif (
                code.startswith("SUR-COM")
                or code.startswith("SUR-AGL")
                or "TOTAL PRESTATIONS" in name
                or "COMMISSION SUR SURESTARIE" in name
            ):
                sur_prest_ht += round(amt / 1.18, 2) if grp == "B" else amt
            elif "ISPS" in code or "ISPS" in name:
                isps_val += amt
            elif "COMM-FISC" in code or "COMTF" in code or "COMMISSION/TIMBRE" in name or "COMMISSION FISCALE" in name or "COMMISSION TIMBRE" in name:
                comm_fisc_val += amt
            elif "STAM" in code or "TIMBRE" in name:
                timbre_val += amt
            elif "CNCB" in code or "CNCB" in name:
                cncb_val += amt
            elif "DTMFL" in code or "DTMFL" in name:
                dtmfl_val += amt
            elif "LET" in code or "GARANTIE" in name:
                lettre_val += amt
            elif "REC-REC" in code or "RECTIF" in code or "RECTIF" in name:
                rectif_val += amt
            elif "ADMIN" in code or "ADMINISTRATIVE" in name:
                admin_val += amt
            elif "CGUP" in code or "SYDONIA" in code or "SYDONIA" in name or "GUP" in name:
                sydonia_val += amt
            elif "COMM" in code or "COMMISSION" in name:
                comm_val += amt
            elif "ECH" in code or "ECHANGE" in name or "ÉCHANGE" in name:
                ech_val += amt
            else:
                ech_val += amt

        if is_cosco:
            # Onglet Repartition Cosco : C7 et C8 sont en TTC (C19 = C10 + C15 + C16, G6/G19 divisent C7+C8 par 2)
            echange_val = ech_val
            admin_out = admin_val
        else:
            # Onglet GSL/Autres : C7 et C8 sont en HT (C11 = (C7+C8)*18% et C19 = C10 + C11 + C16 + C17)
            echange_val = round(ech_val / 1.18, 2) if ech_val > 0 else 0.0
            admin_out = round(admin_val / 1.18, 2) if admin_val > 0 else 0.0

        t1 = {
            "redevanceIsps": isps_val,
            "echangeConnaissement": echange_val,
            "adminDocsFee": admin_out,
            "timbreFiscal": timbre_val,
            "lettreGarantie": lettre_val,
            "rectifManifeste": rectif_val,
            "redevanceCncb": cncb_val,
            "redevanceDtmfl": dtmfl_val,
            "fraisSydonia": sydonia_val,
            "commission": comm_val,
            "commissionTimbre": comm_fisc_val,
        }
        if sur_deb_val > 0 or sur_prest_ht > 0:
            surestaries = {
                "surestariesArmateur": sur_deb_val,
                "cisionHt": sur_prest_ht,
            }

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

    if is_cosco:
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

        has_sur = bool(surestaries and (surestaries.get("surestariesArmateur") or surestaries.get("cisionHt")))
        if has_sur:
            # surestariesArmateur et cisionHt sont déjà des montants HT issus du parser ALIS
            ht_debours = surestaries.get("surestariesArmateur")
            set_num("N6", ht_debours)
            for row_idx in range(7, 13):
                sheet[f"N{row_idx}"] = None

            if surestaries.get("cisionHt") is not None:
                ht_prest = surestaries.get("cisionHt")
            else:
                base_prest = surestaries.get("cisionSurSurestaries")
                tva_p = surestaries.get("tvaPrestation", 0)
                ht_prest = (base_prest - tva_p) if (tva_p and tva_p > 0 and base_prest and base_prest > tva_p) else base_prest

            set_num("N20", ht_prest)
            for row_idx in range(21, 27):
                sheet[f"N{row_idx}"] = None
        else:
            for row_idx in [6, 7, 8, 9, 10, 11, 12, 20, 21, 22, 23, 24, 25, 26]:
                sheet[f"N{row_idx}"] = None
    else:
        set_num("C6", t1.get("redevanceIsps"))
        set_num("C7", t1.get("echangeConnaissement"))
        set_num("C8", t1.get("adminDocsFee"))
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
        if t1.get("numFacTrafic"):
            set_text("G11", t1.get("numFacTrafic"))
            set_text("G12", t1.get("numFacTrafic"))

        sheet["H33"] = "=H14"

        has_sur = bool(surestaries and (surestaries.get("surestariesArmateur") or surestaries.get("cisionHt")))
        if has_sur:
            # surestariesArmateur et cisionHt sont déjà des montants HT issus du parser ALIS
            ht_debours = surestaries.get("surestariesArmateur")
            set_num("O6", ht_debours)
            for row_idx in range(7, 13):
                sheet[f"O{row_idx}"] = None

            if surestaries.get("cisionHt") is not None:
                ht_prest = surestaries.get("cisionHt")
            else:
                base_prest = surestaries.get("cisionSurSurestaries")
                tva_p = surestaries.get("tvaPrestation", 0)
                ht_prest = (base_prest - tva_p) if (tva_p and tva_p > 0 and base_prest and base_prest > tva_p) else base_prest

            set_num("O20", ht_prest)
            for row_idx in range(21, 27):
                sheet[f"O{row_idx}"] = None
        else:
            for row_idx in [6, 7, 8, 9, 10, 11, 12, 20, 21, 22, 23, 24, 25, 26]:
                sheet[f"O{row_idx}"] = None

    # Style réglementaire : Surlignage bleu et texte en gras noir pour la ligne 11 (TVA / Prestation)
    from copy import copy
    from openpyxl.styles import Font
    if is_cosco:
        b10 = sheet["B10"]
        c10 = sheet["C10"]
        b11 = sheet["B11"]
        c11 = sheet["C11"]

        if b10.fill:
            b11.fill = copy(b10.fill)
        if c10.fill:
            c11.fill = copy(c10.fill)

        # Typographie en gras noir
        font_name = b10.font.name if (b10.font and b10.font.name) else "Aptos Narrow"
        font_size = b10.font.size if (b10.font and b10.font.size) else 11
        b11.font = Font(name=font_name, size=font_size, bold=True, color="000000")
        c11.font = Font(name=font_name, size=font_size, bold=True, color="000000")

    output = io.BytesIO()
    wb.save(output)
    wb.close()
    return output.getvalue()
