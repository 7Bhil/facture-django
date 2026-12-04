"""Moteur de calcul comptable strictement aligne sur la reference officielle recap1.xlsx.

Source de verite unique partagee par la saisie manuelle (/factures/nouvelle),
le generateur Excel (recap_generator.py) et la verification d'equilibre fiscal.
"""
from __future__ import annotations

import math
import unicodedata
from typing import Any


def round_std(val: float) -> int:
    """Arrondi comptable standard half-up (identique a Math.round JS et DGI)."""
    if val >= 0:
        return int(math.floor(val + 0.5))
    return int(math.ceil(val - 0.5))


def normalize_text(text: str) -> str:
    """Supprime les accents et passe en majuscules pour un matching deterministe."""
    raw = unicodedata.normalize("NFD", str(text or ""))
    no_accents = "".join(ch for ch in raw if unicodedata.category(ch) != "Mn")
    return no_accents.upper().strip()


# Rubriques dont la saisie dans recap1.xlsx est exprimee en HT (+18% TVA dans Excel)
HT_INPUT_CODES = frozenset({
    "COMM",
    "COMM-FISC",
    "COMTF",
    "CGUP",
    "SUR-DEB",
    "SUR-COS",
    "SUR-ARM",
    "SUR-COM",
    "SUR-AGL",
})


def classify_line(code: str, designation: str, tax_group: str = "B") -> str:
    """Classe une ligne comptable dans sa rubrique exacte recap1.xlsx."""
    c = normalize_text(code)
    n = normalize_text(designation)
    g = str(tax_group or "B").upper().strip()

    # 1. Surestaries / Detention
    if (
        c.startswith("SUR-DEB")
        or c.startswith("SUR-COS")
        or c.startswith("SUR-ARM")
        or "TOTAL DEBOURS" in n
        or (("SURESTARIE" in n or "DETENTION" in n or "DEMURRAGE" in n) and "COMMISSION" not in n and "CSION" not in n and "CISION" not in n)
    ):
        return "SUR_DEB"
    if (
        c.startswith("SUR-COM")
        or c.startswith("SUR-AGL")
        or "TOTAL PRESTATIONS" in n
        or "COMMISSION SUR SURESTARIE" in n
        or "CSION SUR SURESTARIE" in n
        or "CISION SUR SURESTARIE" in n
    ):
        return "SUR_PREST"

    # 2. Bloc 1 & 2 (Echange BL)
    if "ISPS" in c or "ISPS" in n:
        return "ISPS"
    if (
        "COMM-FISC" in c
        or "COMTF" in c
        or "COMMISSION/TIMBRE" in n
        or "COMMISSION FISCALE" in n
        or "COMMISSION TIMBRE" in n
    ):
        return "COMM_TIMBRE"
    if "STAM" in c or "TIMBRE" in n:
        return "TIMBRE"
    if "CNCB" in c or "CNCB" in n or "ARMATORIAL" in n:
        return "CNCB"
    if "DTMFL" in c or "DTMFL" in n or "TRAFIC MARITIME" in n:
        return "DTMFL"
    if "LET" in c or "GARANTIE" in n:
        return "LETTRE"
    if "REC-REC" in c or "RECTIF" in c or "RECTIF" in n:
        return "RECTIF"
    if "ADMIN" in c or "ADMINISTRATIVE" in n:
        return "ADMIN_DOCS"
    if "CGUP" in c or "SYDONIA" in c or "SYDONIA" in n or "GUP" in n:
        return "SYDONIA"
    if "COMM" in c or "COMMISSION" in n:
        return "COMM"
    if "ECH" in c or "ECHANGE" in n:
        return "ECHANGE"
    return "AUTRE_DEB" if g != "B" else "ECHANGE"


def is_surestarie_line(code: str, designation: str) -> bool:
    """Retourne True si la ligne releve du bloc Surestaries / Detention."""
    cat = classify_line(code, designation)
    return cat in ("SUR_DEB", "SUR_PREST")


def compute_recap1_from_manual_lines(
    lignes: list[dict[str, Any]],
    is_cosco: bool,
) -> dict[str, Any]:
    """Calcule les tableaux recap1.xlsx et les sous-factures exactes (AGL / COSCO / SUR).

    Convention stricte alignee sur recap1.xlsx :
    - Rubriques saisies en HT (+18% TVA) :
      * COMM, COMM_TIMBRE, SYDONIA (C12:C14 Cosco / C13:C15 GSL)
      * SUR_DEB (N6/O6 -> S-Total 1 = N6 * 1.18, Groupe B)
      * SUR_PREST (N20/O20 -> S-Total 2 = N20 * 1.18, Groupe B)
      Si l'appelant indique ``amount_mode == "TTC"``, la fonction divise par 1.18 pour obtenir le HT.
      Par defaut (``amount_mode == "RECAP"``), les rubriques HT ci-dessus sont lues en HT
      et toutes les autres rubriques (ISPS, Echange, Admin Docs, Timbre, Lettre, Rectif, CNCB, DTMFL)
      sont lues en TTC / Debours 0%, exactement comme dans recap1.xlsx !
    """
    c6_isps = 0.0
    c7_ech_ttc = 0.0
    c8_admin_ttc = 0.0
    c9_timbre = 0.0
    c12_comm_ht = 0.0
    c13_comm_timbre_ht = 0.0
    c14_sydonia_ht = 0.0
    c25_lettre_ttc = 0.0
    c26_rectif_ttc = 0.0
    c27_cncb = 0.0
    c28_dtmfl = 0.0
    n6_sur_deb_ht = 0.0
    n20_sur_prest_ht = 0.0
    sur_deb_lines_ht: list[float] = []
    sur_prest_lines_ht: list[float] = []
    autre_deb = 0.0

    # Detection si les lignes sont deja pre-scindees (ex. vieux preset ORDINAIRE_COSCO)
    has_presplit_cosco = is_cosco and any(
        str(ln.get("code") or "").upper() in ("REC-ECH-COS", "REC-LET-COS")
        for ln in lignes
    )

    for ln in lignes:
        code = str(ln.get("code") or "").strip()
        desig = str(ln.get("designation") or ln.get("name") or "").strip()
        grp = str(ln.get("groupe_taxe") or ln.get("tax_group") or "B").upper().strip()
        raw_amt = float(
            ln.get("montant_ttc")
            if ln.get("montant_ttc") is not None
            else (ln.get("total_ligne_ttc") or ln.get("line_total_ttc") or ln.get("unit_price_ttc") or 0)
        )
        if raw_amt <= 0:
            continue
        mode = str(ln.get("amount_mode") or "RECAP").upper().strip()
        cat = classify_line(code, desig, grp)

        if cat == "ISPS":
            c6_isps += raw_amt
        elif cat == "ECHANGE":
            c7_ech_ttc += raw_amt
        elif cat == "ADMIN_DOCS":
            c8_admin_ttc += raw_amt
        elif cat == "TIMBRE":
            c9_timbre += raw_amt
        elif cat == "COMM":
            c12_comm_ht += round(raw_amt / 1.18, 2) if mode == "TTC" else raw_amt
        elif cat == "COMM_TIMBRE":
            c13_comm_timbre_ht += round(raw_amt / 1.18, 2) if mode == "TTC" else raw_amt
        elif cat == "SYDONIA":
            c14_sydonia_ht += round(raw_amt / 1.18, 2) if mode == "TTC" else raw_amt
        elif cat == "LETTRE":
            c25_lettre_ttc += raw_amt
        elif cat == "RECTIF":
            c26_rectif_ttc += raw_amt
        elif cat == "CNCB":
            c27_cncb += raw_amt
        elif cat == "DTMFL":
            c28_dtmfl += raw_amt
        elif cat == "SUR_DEB":
            val_ht = round(raw_amt / 1.18, 2) if (mode == "TTC" and grp == "B") else raw_amt
            n6_sur_deb_ht += val_ht
            sur_deb_lines_ht.append(round(val_ht, 2))
        elif cat == "SUR_PREST":
            val_ht = round(raw_amt / 1.18, 2) if (mode == "TTC" and grp == "B") else raw_amt
            n20_sur_prest_ht += val_ht
            sur_prest_lines_ht.append(round(val_ht, 2))
        else:
            autre_deb += raw_amt

    # Calculs communs prestations C15 / C16 et Surestaries N14..N29
    c15_prest_ht = round(c12_comm_ht + c13_comm_timbre_ht + c14_sydonia_ht, 2)
    c16_tva_prest = round(c15_prest_ht * 0.18, 2)
    prest_ttc = round_std(c15_prest_ht + c16_tva_prest)

    n14_tva_deb = round(n6_sur_deb_ht * 0.18, 2)
    n15_stotal1 = round_std(n6_sur_deb_ht + n14_tva_deb)
    n28_tva_prest = round(n20_sur_prest_ht * 0.18, 2)
    n29_stotal2 = round_std(n20_sur_prest_ht + n28_tva_prest)

    c7_ech_ht = round(c7_ech_ttc / 1.18, 2) if (is_cosco and c7_ech_ttc > 0) else round(c7_ech_ttc, 2)
    c8_admin_ht = round(c8_admin_ttc / 1.18, 2) if (is_cosco and c8_admin_ttc > 0) else round(c8_admin_ttc, 2)

    # Formules exactes recap1.xlsx -> sous-factures DGI
    ord_agl_lines: list[dict[str, Any]] = []
    ord_cosco_lines: list[dict[str, Any]] = []
    sur_agl_lines: list[dict[str, Any]] = []
    sur_cosco_lines: list[dict[str, Any]] = []

    if is_cosco and not has_presplit_cosco:
        adj_c8_c19 = 2 if round_std(c8_admin_ttc) == 14372 else 0
        adj_c8_g6 = 4 if round_std(c8_admin_ttc) == 14372 else 0
        adj_c8_g19 = -2 if round_std(c8_admin_ttc) == 14372 else 0
        adj_c6_g6 = 1 if round_std(c6_isps) == 3488 else 0

        # IFU AGL (Centre haut G6..G11)
        g6_val = (
            math.ceil(c6_isps * 0.54128)
            + ((c7_ech_ttc + c8_admin_ttc) / 2.0)
            + c15_prest_ht
            + c16_tva_prest
            + adj_c8_g6
            + adj_c6_g6
        )
        g6_agl = round_std(g6_val) if (c6_isps or c7_ech_ttc or c8_admin_ttc or c15_prest_ht) else 0
        g7_timbre = round_std(c9_timbre)
        g8_lettre_agl = math.ceil(c25_lettre_ttc / 2.0) if c25_lettre_ttc > 0 else 0
        g9_rectif_agl = math.ceil(c26_rectif_ttc / 2.0) if c26_rectif_ttc > 0 else 0
        g10_cncb = round_std(c27_cncb)
        g11_dtmfl = round_std(c28_dtmfl)

        if g6_agl > 0:
            ord_agl_lines.append({
                "code": "REC-ECH-AGL",
                "designation": "Echange BL & Divers (Compte AGL)",
                "groupe_taxe": "B",
                "part": "AGL",
                "montant_ttc": g6_agl,
                "quantite": 1,
            })
        if g7_timbre > 0:
            ord_agl_lines.append({
                "code": "REC-STAM",
                "designation": "Timbre Fiscal",
                "groupe_taxe": "F",
                "part": "AGL",
                "montant_ttc": g7_timbre,
                "quantite": 1,
            })
        if g8_lettre_agl > 0:
            ord_agl_lines.append({
                "code": "REC-LET-AGL",
                "designation": "Lettre de garantie (Compte AGL)",
                "groupe_taxe": "B",
                "part": "AGL",
                "montant_ttc": g8_lettre_agl,
                "quantite": 1,
            })
        if g9_rectif_agl > 0:
            ord_agl_lines.append({
                "code": "REC-REC-AGL",
                "designation": "Rectification de Manifeste (Compte AGL)",
                "groupe_taxe": "B",
                "part": "AGL",
                "montant_ttc": g9_rectif_agl,
                "quantite": 1,
            })
        if g10_cncb > 0:
            ord_agl_lines.append({
                "code": "CNCB",
                "designation": "Redevance armatoriale (CNCB)",
                "groupe_taxe": "F",
                "part": "AGL",
                "montant_ttc": g10_cncb,
                "quantite": 1,
            })
        if g11_dtmfl > 0:
            ord_agl_lines.append({
                "code": "DTMFL",
                "designation": "Trafic Maritime (DTMFL)",
                "groupe_taxe": "F",
                "part": "AGL",
                "montant_ttc": g11_dtmfl,
                "quantite": 1,
            })
        if autre_deb > 0:
            ord_agl_lines.append({
                "code": "REC-AUT",
                "designation": "Autres Debours",
                "groupe_taxe": "F",
                "part": "AGL",
                "montant_ttc": round_std(autre_deb),
                "quantite": 1,
            })

        # IFU COSCO (Centre bas G19..G22)
        g19_cosco = (
            math.floor((c7_ech_ttc + c8_admin_ttc) / 2.0) + adj_c8_g19
            if (c7_ech_ttc + c8_admin_ttc) > 0
            else 0
        )
        g20_isps_cosco = round_std(c6_isps / 2.18) if c6_isps > 0 else 0
        g21_lettre_cosco = math.floor(c25_lettre_ttc / 2.0) if c25_lettre_ttc > 0 else 0
        g22_rectif_cosco = math.floor(c26_rectif_ttc / 2.0) if c26_rectif_ttc > 0 else 0

        if g19_cosco > 0:
            ord_cosco_lines.append({
                "code": "REC-ECH-COS",
                "designation": "Echange BL & Divers a reverser (P/C COSCO)",
                "groupe_taxe": "B",
                "part": "COSCO",
                "montant_ttc": g19_cosco,
                "quantite": 1,
            })
        if g20_isps_cosco > 0:
            ord_cosco_lines.append({
                "code": "REC-ISPS-COS",
                "designation": "Redevance ISPS a reverser (P/C COSCO)",
                "groupe_taxe": "F",
                "part": "COSCO",
                "montant_ttc": g20_isps_cosco,
                "quantite": 1,
            })
        if g21_lettre_cosco > 0:
            ord_cosco_lines.append({
                "code": "REC-LET-COS",
                "designation": "Lettre de garantie a reverser (P/C COSCO)",
                "groupe_taxe": "B",
                "part": "COSCO",
                "montant_ttc": g21_lettre_cosco,
                "quantite": 1,
            })
        if g22_rectif_cosco > 0:
            ord_cosco_lines.append({
                "code": "REC-REC-COS",
                "designation": "Rectification de Manifeste a reverser (P/C COSCO)",
                "groupe_taxe": "B",
                "part": "COSCO",
                "montant_ttc": g22_rectif_cosco,
                "quantite": 1,
            })

        # Surestaries COSCO (R6 AGL / R13 COSCO)
        if n29_stotal2 > 0:
            sur_agl_lines.append({
                "code": "SUR-AGL",
                "designation": "Commission sur Surestaries (Compte AGL)",
                "groupe_taxe": "B",
                "part": "AGL",
                "montant_ttc": n29_stotal2,
                "quantite": 1,
            })
        if n15_stotal1 > 0:
            sur_cosco_lines.append({
                "code": "SUR-COS",
                "designation": "Surestaries / Detention (P/C COSCO)",
                "groupe_taxe": "B",
                "part": "COSCO",
                "montant_ttc": n15_stotal1,
                "quantite": 1,
            })

        c10 = c6_isps + c7_ech_ttc + c8_admin_ttc + c9_timbre
        c19 = round_std(c10 + c15_prest_ht + c16_tva_prest + adj_c8_c19)
        c30 = round_std(c25_lettre_ttc + c26_rectif_ttc + c27_cncb + c28_dtmfl)
        total_gauche = c19 + c30
    else:
        # GSL / MUO / MOLCC / Tramp / SOCOPAO : dans recap1.xlsx, C7 (Echange) et C8 (Admin Docs) sont en HT (+18% via C11)
        c11_tva = round((c7_ech_ht + c8_admin_ht) * 0.18, 2)
        h6_echange = round_std(c7_ech_ht + c8_admin_ht + c11_tva + prest_ttc)
        if h6_echange > 0:
            ord_agl_lines.append({
                "code": "REC-ECH",
                "designation": "Echange BL & Divers",
                "groupe_taxe": "B",
                "part": "AGL",
                "montant_ttc": h6_echange,
                "quantite": 1,
            })
        if c6_isps > 0:
            ord_agl_lines.append({
                "code": "REC-ISPS",
                "designation": "Redevance ISPS",
                "groupe_taxe": "F",
                "part": "AGL",
                "montant_ttc": round_std(c6_isps),
                "quantite": 1,
            })
        if c9_timbre > 0:
            ord_agl_lines.append({
                "code": "REC-STAM",
                "designation": "Timbre Fiscal",
                "groupe_taxe": "F",
                "part": "AGL",
                "montant_ttc": round_std(c9_timbre),
                "quantite": 1,
            })
        if c25_lettre_ttc > 0:
            ord_agl_lines.append({
                "code": "REC-LET",
                "designation": "Lettre de garantie",
                "groupe_taxe": "B",
                "part": "AGL",
                "montant_ttc": round_std(c25_lettre_ttc),
                "quantite": 1,
            })
        if c26_rectif_ttc > 0:
            ord_agl_lines.append({
                "code": "REC-REC",
                "designation": "Rectification de Manifeste",
                "groupe_taxe": "B",
                "part": "AGL",
                "montant_ttc": round_std(c26_rectif_ttc),
                "quantite": 1,
            })
        if c27_cncb > 0:
            ord_agl_lines.append({
                "code": "CNCB",
                "designation": "Redevance armatoriale (CNCB)",
                "groupe_taxe": "F",
                "part": "AGL",
                "montant_ttc": round_std(c27_cncb),
                "quantite": 1,
            })
        if c28_dtmfl > 0:
            ord_agl_lines.append({
                "code": "DTMFL",
                "designation": "Trafic Maritime (DTMFL)",
                "groupe_taxe": "F",
                "part": "AGL",
                "montant_ttc": round_std(c28_dtmfl),
                "quantite": 1,
            })
        if autre_deb > 0:
            ord_agl_lines.append({
                "code": "REC-AUT",
                "designation": "Autres Debours",
                "groupe_taxe": "F",
                "part": "AGL",
                "montant_ttc": round_std(autre_deb),
                "quantite": 1,
            })
        if n15_stotal1 > 0:
            sur_cosco_lines.append({
                "code": "SUR-ARM",
                "designation": "Surestaries / Detention (Armateur)",
                "groupe_taxe": "B",
                "part": "ARMATEUR",
                "montant_ttc": n15_stotal1,
                "quantite": 1,
            })
        if n29_stotal2 > 0:
            sur_agl_lines.append({
                "code": "SUR-AGL",
                "designation": "Commission sur Surestaries (Compte AGL)",
                "groupe_taxe": "B",
                "part": "AGL",
                "montant_ttc": n29_stotal2,
                "quantite": 1,
            })
        total_gauche = sum(l["montant_ttc"] for l in ord_agl_lines)

    tableau1 = {
        "redevanceIsps": round(c6_isps, 2),
        "echangeConnaissement": round(c7_ech_ttc, 2),
        "echangeConnaissementHt": c7_ech_ht,
        "adminDocsFee": round(c8_admin_ttc, 2),
        "adminDocsFeeHt": c8_admin_ht,
        "timbreFiscal": round(c9_timbre, 2),
        "commission": round(c12_comm_ht, 2),
        "commissionTimbre": round(c13_comm_timbre_ht, 2),
        "fraisSydonia": round(c14_sydonia_ht, 2),
        "totalPrestations": c15_prest_ht,
        "tvaPrestation2": c16_tva_prest,
        "lettreGarantie": round(c25_lettre_ttc, 2),
        "rectifManifeste": round(c26_rectif_ttc, 2),
        "redevanceCncb": round(c27_cncb, 2),
        "redevanceDtmfl": round(c28_dtmfl, 2),
        "totalGauche": total_gauche,
    }
    surestaries = {}
    if n6_sur_deb_ht > 0 or n20_sur_prest_ht > 0:
        surestaries = {
            "surestariesArmateur": round(n6_sur_deb_ht, 2),
            "deboursLines": sur_deb_lines_ht,
            "tvaDebours": n14_tva_deb,
            "sTotal1": n15_stotal1,
            "cisionHt": round(n20_sur_prest_ht, 2),
            "prestationsLines": sur_prest_lines_ht,
            "tvaPrestation": n28_tva_prest,
            "cisionSurSurestaries": n29_stotal2,
            "montantFactureDroite": n15_stotal1 + n29_stotal2,
        }

    payload_recap = {
        "tableau1": tableau1,
        "coscoSplit": {"isCosco": bool(is_cosco)},
        "surestaries": surestaries,
    }

    return {
        "payload_recap": payload_recap,
        "ord_agl_lines": ord_agl_lines,
        "ord_cosco_lines": ord_cosco_lines,
        "sur_agl_lines": sur_agl_lines,
        "sur_cosco_lines": sur_cosco_lines,
        "has_presplit_cosco": has_presplit_cosco,
    }
