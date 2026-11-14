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

    recap = invoice.get("recap") or {}
    t1 = recap.get("tableau1") or {}
    cosco_split = recap.get("coscoSplit") or {}
    surestaries = recap.get("surestaries") or {}
    is_cosco = bool(cosco_split.get("isCosco"))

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
            base_debours = surestaries.get("surestariesArmateur")
            tva_d = surestaries.get("tvaDebours", 0)
            if tva_d and tva_d > 0 and base_debours:
                ht_debours = base_debours - tva_d if base_debours > tva_d else round(base_debours / 1.18, 2)
            else:
                ht_debours = base_debours

            set_num("N6", ht_debours)
            for row_idx in range(7, 13):
                sheet[f"N{row_idx}"] = None

            base_prest = surestaries.get("cisionHt") or surestaries.get("cisionSurSurestaries")
            tva_p = surestaries.get("tvaPrestation", 0)
            if tva_p and tva_p > 0 and base_prest and base_prest > tva_p:
                ht_prest = base_prest - tva_p
            else:
                ht_prest = base_prest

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
            base_debours = surestaries.get("surestariesArmateur")
            tva_d = surestaries.get("tvaDebours", 0)
            if tva_d and tva_d > 0 and base_debours:
                ht_debours = base_debours - tva_d if base_debours > tva_d else round(base_debours / 1.18, 2)
            else:
                ht_debours = base_debours

            set_num("O6", ht_debours)
            for row_idx in range(7, 13):
                sheet[f"O{row_idx}"] = None

            base_prest = surestaries.get("cisionHt") or surestaries.get("cisionSurSurestaries")
            tva_p = surestaries.get("tvaPrestation", 0)
            if tva_p and tva_p > 0 and base_prest and base_prest > tva_p:
                ht_prest = base_prest - tva_p
            else:
                ht_prest = base_prest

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
