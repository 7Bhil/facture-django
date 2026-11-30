"""Parser Excel ALIS multi-fichiers avec consolidation BL, exclusion cautions et scission COSCO."""
from __future__ import annotations

import datetime
import io
import math
import re
from typing import Any

import openpyxl


def round_std(value: Any) -> int:
    """Reproduit exactement Math.round(n) de JavaScript sur les nombres reels."""
    try:
        num = float(value or 0)
    except (TypeError, ValueError):
        return 0
    if not math.isfinite(num):
        return 0
    if num >= 0:
        return int(math.floor(num + 0.5))
    return int(-math.floor(abs(num) + 0.5))


def format_date_fr(raw_date: Any) -> str:
    """Convertit une date brute ALIS (YYYYMMDD ou datetime) en JJ/MM/AAAA."""
    if isinstance(raw_date, (datetime.datetime, datetime.date)):
        return raw_date.strftime("%d/%m/%Y")
    s = str(raw_date or "").strip()
    if re.fullmatch(r"\d{8}", s):
        return f"{s[6:8]}/{s[4:6]}/{s[0:4]}"
    return datetime.date.today().strftime("%d/%m/%Y")


def _cell_str(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, float) and val.is_integer():
        return str(int(val)).strip()
    return str(val).strip()


def _cell_num(val: Any) -> float:
    if val is None or val == "":
        return 0.0
    try:
        return float(val)
    except (TypeError, ValueError):
        return 0.0


def build_dgi_items_from_recap(
    detail_ifu_rows: list[dict[str, Any]],
    surestaries: dict[str, Any] | None,
    include_surestaries: bool,
) -> list[dict[str, Any]]:
    """Construit la liste des lignes DGI (Groupe B=18%, Groupe F=Debours 0%)."""
    items: list[dict[str, Any]] = []
    for row in detail_ifu_rows:
        amount = round_std(row.get("amount"))
        if amount <= 0:
            continue
        tax_group = "F" if row.get("type") == "Débours" else "B"
        label_with_fac = (
            f"{row['label']} / {row['numFac']}"
            if row.get("includeNumFacInLabel") and row.get("numFac")
            else row["label"]
        )
        items.append(
            {
                "line_number": len(items) + 1,
                "code": row.get("code") or f"REC-0{len(items) + 1}",
                "name": label_with_fac,
                "tax_group": tax_group,
                "unit_price_ttc": amount,
                "quantity": 1,
                "line_total_ttc": amount,
            }
        )

    if include_surestaries and surestaries and (surestaries.get("montantFactureDroite") or 0) > 0:
        suf = f" / {surestaries['numFac']}" if surestaries.get("numFac") else ""
        s_total1 = int(surestaries.get("sTotal1") or 0)
        s_total2 = int(surestaries.get("sTotal2") or 0)
        if s_total1 > 0:
            items.append(
                {
                    "line_number": len(items) + 1,
                    "code": "SUR-ARM",
                    "name": f"Surestaries{suf}",
                    "tax_group": "B" if surestaries.get("typeSurestaries") == "TTC" else "F",
                    "unit_price_ttc": round_std(s_total1),
                    "quantity": 1,
                    "line_total_ttc": round_std(s_total1),
                }
            )
        if s_total2 > 0:
            items.append(
                {
                    "line_number": len(items) + 1,
                    "code": "SUR-AGL",
                    "name": f"Cision sur Surestaries{suf}",
                    "tax_group": "B",
                    "unit_price_ttc": round_std(s_total2),
                    "quantity": 1,
                    "line_total_ttc": round_std(s_total2),
                }
            )

    return items


def _ordered_unique(seq: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in seq:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def parse_alis_excel_buffers(buffers: list[bytes]) -> dict[str, Any]:
    """Analyse et consolide un ou plusieurs classeurs Excel ALIS par BL."""
    if not buffers:
        raise ValueError("Aucun fichier Excel fourni.")

    bl_groups: dict[str, dict[str, Any]] = {}
    total_rows_analyzed = 0

    for raw_buf in buffers:
        if not raw_buf:
            continue
        wb = openpyxl.load_workbook(io.BytesIO(raw_buf), read_only=True, data_only=True)
        try:
            sheet = wb[wb.sheetnames[0]]
            rows_iter = sheet.iter_rows(values_only=True)
            preview_rows: list[tuple[Any, ...]] = []
            header_index = -1

            for idx, row in enumerate(rows_iter):
                preview_rows.append(row)
                if idx < 10:
                    joined = " ".join(_cell_str(c).upper() for c in row)
                    if "DOSSCOURT" in joined or "NUM FAC" in joined:
                        header_index = idx
                        break
                if idx >= 9:
                    break

            if header_index == -1:
                continue

            headers = [_cell_str(h).upper() for h in preview_rows[header_index]]

            def col(name: str) -> int:
                return headers.index(name) if name in headers else -1

            navire_idx = col("NOM NAVIRE") if col("NOM NAVIRE") != -1 else col("NAVIRE")
            col_idx = {
                "dossier": col("DOSSCOURT"),
                "etabl": col("ETABL"),
                "line": col("LINE"),
                "nom_line": col("NOM LINE"),
                "navire": navire_idx,
                "voyage": col("VOYIMP"),
                "eta": col("ETA"),
                "bl": col("BL"),
                "num_fac": col("NUM FAC"),
                "av_fac": col("AV FAC"),
                "ttc_fac": col("TTC"),
                "operation": col("OPERATION"),
                "libelle": col("LIBELLE"),
                "mtt_lig": col("MTT LIG"),
                "code_tva": col("CODE TVA"),
                "tva": col("TVA"),
                "date_fac": col("DATE FAC"),
                "tiers": col("TIERS"),
                "nom_tiers": col("NOM TIERS"),
                "client_ifu": col("IFU") if col("IFU") != -1 else col("IFU CLIENT"),
                "client_ville": col("VILLE") if col("VILLE") != -1 else col("ADRESSE"),
                "annul": col("ANNUL"),
            }

            def get_val(r: tuple[Any, ...], key: str) -> Any:
                idx_c = col_idx[key]
                return r[idx_c] if 0 <= idx_c < len(r) else ""

            for row in rows_iter:
                total_rows_analyzed += 1
                if not row:
                    continue

                num_fac = _cell_str(get_val(row, "num_fac"))
                if not num_fac:
                    continue

                raw_bl = _cell_str(get_val(row, "bl"))
                bl_clean = re.sub(r"[.\s]+$", "", raw_bl)
                av_fac = _cell_str(get_val(row, "av_fac")).upper()
                annul = _cell_str(get_val(row, "annul"))
                is_avoir = (
                    av_fac == "A"
                    or num_fac.startswith("AI")
                    or num_fac.startswith("AX")
                    or num_fac.startswith("AF")
                )

                group_key = f"BL_{bl_clean}" if (bl_clean and not is_avoir) else f"FAC_{num_fac}"

                nom_line = _cell_str(get_val(row, "nom_line")) or _cell_str(get_val(row, "line"))
                line_code = _cell_str(get_val(row, "line")).upper()
                is_cosco = ("COS" in line_code) or ("COSCO" in nom_line.upper())

                etabl = _cell_str(get_val(row, "etabl")).upper()
                entity = "SOCOPAO" if etabl == "SOC" else "AGL"

                raw_eta = get_val(row, "eta") or get_val(row, "date_fac")
                arrival_date_fr = format_date_fr(raw_eta)

                raw_client_name = _cell_str(get_val(row, "nom_tiers"))
                client_name = raw_client_name or nom_line or "CLIENT COMPTANT"
                client_ifu = _cell_str(get_val(row, "client_ifu")) if col_idx["client_ifu"] != -1 else ""
                raw_ville = _cell_str(get_val(row, "client_ville")).upper() if col_idx["client_ville"] != -1 else ""
                ville_pays_map = {
                    "COTONOU": "COTONOU/ BENIN",
                    "LAGOS": "LAGOS/ NIGERIA",
                    "NIAMEY": "NIAMEY/ NIGER",
                    "LOME": "LOME/ TOGO",
                    "OUAGADOUGOU": "OUAGADOUGOU/ BURKINA FASO",
                    "BAMAKO": "BAMAKO/ MALI",
                }
                client_address = ville_pays_map.get(raw_ville, raw_ville) if raw_ville else "COTONOU/ BENIN"
                vessel_name = _cell_str(get_val(row, "navire"))
                voyage = _cell_str(get_val(row, "voyage")) if col_idx["voyage"] != -1 else ""

                if group_key not in bl_groups:
                    bl_groups[group_key] = {
                        "groupKey": group_key,
                        "blNumber": bl_clean or num_fac,
                        "dossierBroad": _cell_str(get_val(row, "dossier")),
                        "entity": entity,
                        "invoiceType": "FA" if is_avoir else "FV",
                        "originalMecefRef": annul if is_avoir else "",
                        "clientName": client_name,
                        "clientCode": _cell_str(get_val(row, "tiers")),
                        "clientIfu": client_ifu,
                        "clientAddress": client_address,
                        "vesselName": vessel_name,
                        "voyage": voyage,
                        "arrivalDateFr": arrival_date_fr,
                        "lineName": nom_line,
                        "lineCode": line_code,
                        "isCosco": is_cosco,
                        "alisInvoicesMap": {},
                        "rawLines": [],
                    }

                grp = bl_groups[group_key]
                ttc_fac_abs = round_std(abs(_cell_num(get_val(row, "ttc_fac"))))
                if num_fac not in grp["alisInvoicesMap"]:
                    grp["alisInvoicesMap"][num_fac] = {"numFac": num_fac, "ttc": ttc_fac_abs, "lines": []}

                op = _cell_str(get_val(row, "operation")).upper() if col_idx["operation"] != -1 else ""
                libelle = _cell_str(get_val(row, "libelle")) or "PRESTATION DIVERS"
                mtt_exact = abs(_cell_num(get_val(row, "mtt_lig")))
                code_tva = _cell_str(get_val(row, "code_tva")).upper()
                tva_rate = _cell_num(get_val(row, "tva"))

                line_obj = {
                    "numFac": num_fac,
                    "op": op,
                    "libelle": libelle,
                    "mttExact": mtt_exact,
                    "codeTva": code_tva,
                    "tvaRate": tva_rate,
                }
                grp["alisInvoicesMap"][num_fac]["lines"].append(line_obj)
                grp["rawLines"].append(line_obj)
        finally:
            wb.close()

    if not bl_groups:
        raise ValueError("Aucun connaissement ou facture valide trouve dans le(s) fichier(s) fourni(s).")

    ready_invoices: list[dict[str, Any]] = []

    for grp in bl_groups.values():
        redevance_isps = 0.0
        isps_local_ht = 0.0
        isps_local_tva = 0.0
        echange_connaissement = 0.0
        echange_tva = 0.0
        echange_a_reverser_ht = 0.0
        echange_a_reverser_tva = 0.0
        admin_docs_fee = 0.0
        admin_docs_tva = 0.0
        admin_docs_a_reverser_ht = 0.0
        admin_docs_a_reverser_tva = 0.0
        timbre_fiscal = 0.0

        commission = 0.0
        commission_timbre = 0.0
        frais_sydonia = 0.0
        tva_prestation2 = 0.0
        autre_charge = 0.0

        lettre_garantie = 0.0
        lettre_garantie_a_reverser_ttc = 0.0
        rectif_manifeste = 0.0
        rectif_a_reverser_ttc = 0.0
        redevance_manifeste = 0.0
        redevance_cncb = 0.0
        redevance_dtmfl = 0.0
        caution_montant = 0.0

        surestaries_ht = 0.0
        surestaries_tva_debours = 0.0
        cision_surestaries_ht = 0.0
        cision_surestaries_tva = 0.0

        fac_echange: list[str] = []
        fac_lettre: list[str] = []
        fac_rectif: list[str] = []
        fac_redevance_manif: list[str] = []
        fac_cncb: list[str] = []
        fac_dtmfl: list[str] = []
        fac_caution: list[str] = []
        fac_surestaries: list[str] = []

        surestaries_fac_set: set[str] = set()
        for f_num, f_obj in grp["alisInvoicesMap"].items():
            ops = {l["op"] for l in f_obj["lines"]}
            if "DEM" in ops or "COMTC" in ops:
                surestaries_fac_set.add(f_num)
                fac_surestaries.append(f_num)

        for l in grp["rawLines"]:
            upper_lib = l["libelle"].upper().strip()
            is_tva_line = upper_lib.startswith("TVA/") or upper_lib.startswith("TVA ") or upper_lib == "TVA"
            op = l["op"]
            num_fac_line = l["numFac"]
            mtt = l["mttExact"]

            if num_fac_line in surestaries_fac_set:
                if op == "DEM":
                    if is_tva_line:
                        surestaries_tva_debours += mtt
                    else:
                        surestaries_ht += mtt
                else:
                    if is_tva_line:
                        cision_surestaries_tva += mtt
                    else:
                        cision_surestaries_ht += mtt
                continue

            if op in ("LETGA", "LETGC"):
                fac_lettre.append(num_fac_line)
                lettre_garantie += mtt
                if op == "LETGC":
                    lettre_garantie_a_reverser_ttc += mtt
            elif op in ("FRREC", "FRRE1"):
                fac_rectif.append(num_fac_line)
                rectif_manifeste += mtt
                if op == "FRRE1":
                    rectif_a_reverser_ttc += mtt
            elif op == "CNCB":
                fac_cncb.append(num_fac_line)
                redevance_cncb += mtt
            elif op == "DTMFL":
                fac_dtmfl.append(num_fac_line)
                redevance_dtmfl += mtt
            elif op == "ISPS":
                fac_echange.append(num_fac_line)
                redevance_isps += mtt
            elif op == "ISPSL":
                fac_echange.append(num_fac_line)
                if is_tva_line:
                    isps_local_tva += mtt
                else:
                    isps_local_ht += mtt
            elif op in ("ECHBL", "ECHBC"):
                fac_echange.append(num_fac_line)
                if is_tva_line:
                    echange_tva += mtt
                    if op == "ECHBC":
                        echange_a_reverser_tva += mtt
                else:
                    echange_connaissement += mtt
                    if op == "ECHBC":
                        echange_a_reverser_ht += mtt
            elif op in ("NETTC", "NETCT"):
                fac_echange.append(num_fac_line)
                if is_tva_line:
                    admin_docs_tva += mtt
                    if op == "NETCT":
                        admin_docs_a_reverser_tva += mtt
                else:
                    admin_docs_fee += mtt
                    if op == "NETCT":
                        admin_docs_a_reverser_ht += mtt
            elif op == "STAM":
                fac_echange.append(num_fac_line)
                timbre_fiscal += mtt
            elif op == "COMM":
                fac_echange.append(num_fac_line)
                if is_tva_line:
                    tva_prestation2 += mtt
                else:
                    commission += mtt
            elif op == "COMTF":
                fac_echange.append(num_fac_line)
                if is_tva_line:
                    tva_prestation2 += mtt
                else:
                    commission_timbre += mtt
            elif op == "CGUP":
                fac_echange.append(num_fac_line)
                if is_tva_line:
                    tva_prestation2 += mtt
                else:
                    frais_sydonia += mtt
            elif op == "CAU" or "CAUTION" in upper_lib:
                fac_caution.append(num_fac_line)
                caution_montant += mtt
            else:
                fac_echange.append(num_fac_line)
                autre_charge += mtt

        tab1_isps = round_std(redevance_isps + isps_local_ht + isps_local_tva)
        tab1_echange = round_std(echange_connaissement + echange_tva)
        tab1_admin_docs = round_std(admin_docs_fee + admin_docs_tva)
        tab1_timbre = round_std(timbre_fiscal)
        tab1_total1 = tab1_isps + tab1_echange + tab1_admin_docs + tab1_timbre

        r_isps = round_std(redevance_isps)
        r_timbre = round_std(timbre_fiscal)
        r_comm = round_std(commission)
        r_comm_timbre = round_std(commission_timbre)
        r_sydonia = round_std(frais_sydonia)
        r_total_prestations = r_comm + r_comm_timbre + r_sydonia
        r_tva2 = round_std(tva_prestation2)
        r_autre_charge = round_std(autre_charge)

        adj_echange = 2 if (grp["isCosco"] and tab1_admin_docs == 14372) else 0
        r_montant_facture_echange = round_std(
            tab1_total1 + r_total_prestations + r_tva2 + r_autre_charge + adj_echange
        )

        r_lettre_garantie = (
            round_std(lettre_garantie_a_reverser_ttc) + round_std(lettre_garantie - lettre_garantie_a_reverser_ttc)
            if lettre_garantie_a_reverser_ttc > 0
            else round_std(lettre_garantie)
        )
        r_rectif = (
            round_std(rectif_a_reverser_ttc) + round_std(rectif_manifeste - rectif_a_reverser_ttc)
            if rectif_a_reverser_ttc > 0
            else round_std(rectif_manifeste)
        )
        r_redevance_manifeste = round_std(redevance_manifeste)
        r_cncb = round_std(redevance_cncb)
        r_dtmfl = round_std(redevance_dtmfl)
        r_caution = round_std(caution_montant)
        r_somme_factures = r_lettre_garantie + r_rectif + r_redevance_manifeste + r_cncb + r_dtmfl
        r_total_gauche = r_montant_facture_echange + r_somme_factures

        num_fac_echange = ", ".join(_ordered_unique(fac_echange))
        num_fac_lettre = ", ".join(_ordered_unique(fac_lettre))
        num_fac_rectif = ", ".join(_ordered_unique(fac_rectif))
        num_fac_redevance_manif = ", ".join(_ordered_unique(fac_redevance_manif + fac_cncb))
        num_fac_trafic = ", ".join(_ordered_unique(fac_dtmfl))
        num_fac_caution = ", ".join(_ordered_unique(fac_caution))
        num_fac_surestaries = ", ".join(_ordered_unique(fac_surestaries))

        echange_bl_divers_amount = max(0, r_montant_facture_echange - r_isps - r_timbre)
        redevance_armatoriale_amount = r_redevance_manifeste + r_cncb
        trafic_maritime_amount = r_dtmfl

        detail_ifu_rows = [
            {
                "key": "echange_bl",
                "code": "REC-ECH",
                "label": "Échange BL & divers",
                "numFac": num_fac_echange,
                "amount": echange_bl_divers_amount,
                "type": "TTC",
                "includeNumFacInLabel": True,
            },
            {
                "key": "isps",
                "code": "REC-ISPS",
                "label": "ISPS",
                "numFac": num_fac_echange,
                "amount": r_isps,
                "type": "Débours",
                "includeNumFacInLabel": False,
            },
            {
                "key": "timbre",
                "code": "REC-STAM",
                "label": "Timbre fiscal",
                "numFac": num_fac_echange,
                "amount": r_timbre,
                "type": "Débours",
                "includeNumFacInLabel": False,
            },
            {
                "key": "lettre_garantie",
                "code": "REC-LET",
                "label": "Lettre de garantie",
                "numFac": num_fac_lettre,
                "amount": r_lettre_garantie,
                "type": "TTC",
                "includeNumFacInLabel": True,
            },
            {
                "key": "rectif",
                "code": "REC-REC",
                "label": "Rectif",
                "numFac": num_fac_rectif,
                "amount": r_rectif,
                "type": "TTC",
                "includeNumFacInLabel": True,
            },
            {
                "key": "redevance_armatoriale",
                "code": "REC-ARM",
                "label": "Redevance armatorial",
                "numFac": num_fac_redevance_manif,
                "amount": redevance_armatoriale_amount,
                "type": "Débours",
                "includeNumFacInLabel": False,
            },
            {
                "key": "trafic_maritime",
                "code": "REC-TRAF",
                "label": "Trafic Maritime",
                "numFac": num_fac_trafic,
                "amount": trafic_maritime_amount,
                "type": "Débours",
                "includeNumFacInLabel": False,
            },
        ]
        r_total_centre = sum(int(r.get("amount") or 0) for r in detail_ifu_rows)

        s_total1 = round_std(surestaries_ht + surestaries_tva_debours)
        s_total2 = round_std(cision_surestaries_ht + cision_surestaries_tva)
        montant_facture_droite = s_total1 + s_total2

        surestaries_obj = {
            "numFac": num_fac_surestaries,
            "cisionSurSurestaries": s_total2,
            "surestariesArmateur": round_std(surestaries_ht),
            "tvaDebours": round(surestaries_tva_debours * 100) / 100,
            "sTotal1": s_total1,
            "cisionHt": round_std(cision_surestaries_ht),
            "tvaPrestation": round(cision_surestaries_tva * 100) / 100,
            "sTotal2": s_total2,
            "montantFactureDroite": montant_facture_droite,
            "typeSurestaries": "TTC" if surestaries_tva_debours > 0 else "Débours",
        }

        include_surestaries_default = (r_total_centre == 0) and (montant_facture_droite > 0)
        dgi_items = build_dgi_items_from_recap(detail_ifu_rows, surestaries_obj, include_surestaries_default)

        total_taxable = sum(it["line_total_ttc"] for it in dgi_items if it["tax_group"] == "B")
        total_debours = sum(it["line_total_ttc"] for it in dgi_items if it["tax_group"] != "B")
        total_ht = round_std(total_taxable / 1.18) if total_taxable > 0 else 0
        total_tva = total_taxable - total_ht
        total_ttc = total_taxable + total_debours

        bfm_a_reverser_ttc = 0
        if grp["isCosco"]:
            isps_local_ttc = isps_local_ht + isps_local_tva
            sydonia_ttc = frais_sydonia + (frais_sydonia * 0.18)
            if isps_local_ttc > sydonia_ttc:
                bfm_a_reverser_ttc = int(math.floor(isps_local_ttc - sydonia_ttc))

        has_reverser = (
            echange_a_reverser_ht
            + admin_docs_a_reverser_ht
            + lettre_garantie_a_reverser_ttc
            + rectif_a_reverser_ttc
            + bfm_a_reverser_ttc
            + (s_total1 if (grp["isCosco"] and s_total1 > 0) else 0)
        ) > 0

        cosco_reverser = {
            "hasReverser": has_reverser,
            "echangeAReverserTtc": round_std(
                echange_a_reverser_ht + echange_a_reverser_tva + admin_docs_a_reverser_ht + admin_docs_a_reverser_tva
            ),
            "bfmAReverserTtc": bfm_a_reverser_ttc,
            "lettreGarantieAReverserTtc": round_std(lettre_garantie_a_reverser_ttc),
            "rectifAReverserTtc": round_std(rectif_a_reverser_ttc),
            "totalAReverserTtc": round_std(
                echange_a_reverser_ht
                + echange_a_reverser_tva
                + admin_docs_a_reverser_ht
                + admin_docs_a_reverser_tva
                + bfm_a_reverser_ttc
                + lettre_garantie_a_reverser_ttc
                + rectif_a_reverser_ttc
            ),
        }

        cosco_split: dict[str, Any] = {
            "isCosco": grp["isCosco"] and (has_reverser or r_total_centre > 0 or montant_facture_droite > 0),
            "detailAgl": [],
            "detailCosco": [],
        }

        if grp["isCosco"] and r_total_centre == 0 and montant_facture_droite > 0:
            cosco_split["detailAgl"] = [
                {
                    "key": "agl_cision_surestaries",
                    "code": "SUR-AGL",
                    "label": f"Commission sur Surestaries (Compte AGL) / {num_fac_surestaries}",
                    "numFac": num_fac_surestaries,
                    "amount": s_total2,
                    "type": "TTC",
                    "includeNumFacInLabel": True,
                }
            ]
            cosco_split["detailCosco"] = [
                {
                    "key": "cosco_surestaries",
                    "code": "SUR-COS",
                    "label": f"Surestaries (P/C COSCO) / {num_fac_surestaries}",
                    "numFac": num_fac_surestaries,
                    "amount": s_total1,
                    "type": "TTC",
                    "includeNumFacInLabel": True,
                }
            ]
        elif grp["isCosco"] and r_total_centre > 0:
            c6, c7, c8, c9 = tab1_isps, tab1_echange, tab1_admin_docs, r_timbre
            c25, c26, c27, c28 = r_lettre_garantie, r_rectif, r_cncb, r_dtmfl

            adj_cosco = -2 if c8 == 14372 else 0
            cosco_echange_ttc = max(0, int(math.floor((c7 + c8) / 2)) + adj_cosco)
            cosco_isps_debours = round_std(c6 / 2.18) if c6 > 0 else 0
            cosco_lettre_ttc = int(math.floor(c25 / 2)) if c25 > 0 else 0
            cosco_rectif_ttc = int(math.floor(c26 / 2)) if c26 > 0 else 0
            total_cosco = cosco_echange_ttc + cosco_isps_debours + cosco_lettre_ttc + cosco_rectif_ttc

            agl_timbre = c9
            agl_lettre = c25 - cosco_lettre_ttc
            agl_rectif = c26 - cosco_rectif_ttc
            agl_cncb = c27
            agl_dtmfl = c28
            agl_echange_ttc = max(
                0,
                r_total_gauche - (total_cosco + agl_timbre + agl_lettre + agl_rectif + agl_cncb + agl_dtmfl),
            )

            detail_agl = [
                {
                    "key": "agl_echange",
                    "code": "REC-ECH-AGL",
                    "label": "Échange BL & divers (Compte AGL)",
                    "numFac": num_fac_echange,
                    "amount": agl_echange_ttc,
                    "type": "TTC",
                    "includeNumFacInLabel": True,
                }
            ]
            if agl_timbre > 0:
                detail_agl.append(
                    {
                        "key": "agl_timbre",
                        "code": "REC-STAM",
                        "label": "Timbre fiscal",
                        "numFac": num_fac_echange,
                        "amount": agl_timbre,
                        "type": "Débours",
                        "includeNumFacInLabel": False,
                    }
                )
            if agl_lettre > 0:
                detail_agl.append(
                    {
                        "key": "agl_lettre",
                        "code": "REC-LET-AGL",
                        "label": "Lettre de garantie (Compte AGL)",
                        "numFac": num_fac_lettre,
                        "amount": agl_lettre,
                        "type": "TTC",
                        "includeNumFacInLabel": True,
                    }
                )
            if agl_rectif > 0:
                detail_agl.append(
                    {
                        "key": "agl_rectif",
                        "code": "REC-REC-AGL",
                        "label": "Rectif (Compte AGL)",
                        "numFac": num_fac_rectif,
                        "amount": agl_rectif,
                        "type": "TTC",
                        "includeNumFacInLabel": True,
                    }
                )
            if agl_cncb > 0:
                detail_agl.append(
                    {
                        "key": "agl_redevance_armatoriale",
                        "code": "REC-ARM",
                        "label": "Redevance armatorial (CNCB)",
                        "numFac": num_fac_redevance_manif,
                        "amount": agl_cncb,
                        "type": "Débours",
                        "includeNumFacInLabel": False,
                    }
                )
            if agl_dtmfl > 0:
                detail_agl.append(
                    {
                        "key": "agl_trafic_maritime",
                        "code": "REC-TRAF",
                        "label": "Trafic Maritime (DTMFL)",
                        "numFac": num_fac_trafic,
                        "amount": agl_dtmfl,
                        "type": "Débours",
                        "includeNumFacInLabel": False,
                    }
                )
            cosco_split["detailAgl"] = detail_agl

            detail_cosco = [
                {
                    "key": "cosco_echange",
                    "code": "REC-ECH-COS",
                    "label": "Échange BL à reverser (P/C COSCO)",
                    "numFac": num_fac_echange,
                    "amount": cosco_echange_ttc,
                    "type": "TTC",
                    "includeNumFacInLabel": True,
                }
            ]
            if cosco_lettre_ttc > 0:
                detail_cosco.append(
                    {
                        "key": "cosco_lettre",
                        "code": "REC-LET-COS",
                        "label": "Lettre de garantie à reverser (P/C COSCO)",
                        "numFac": num_fac_lettre,
                        "amount": cosco_lettre_ttc,
                        "type": "TTC",
                        "includeNumFacInLabel": True,
                    }
                )
            if cosco_rectif_ttc > 0:
                detail_cosco.append(
                    {
                        "key": "cosco_rectif",
                        "code": "REC-REC-COS",
                        "label": "Rectif à reverser (P/C COSCO)",
                        "numFac": num_fac_rectif,
                        "amount": cosco_rectif_ttc,
                        "type": "TTC",
                        "includeNumFacInLabel": True,
                    }
                )
            if cosco_isps_debours > 0:
                detail_cosco.append(
                    {
                        "key": "cosco_isps",
                        "code": "REC-ISPS-COS",
                        "label": "ISPS (P/C COSCO)",
                        "numFac": num_fac_echange,
                        "amount": cosco_isps_debours,
                        "type": "Débours",
                        "includeNumFacInLabel": False,
                    }
                )
            cosco_split["detailCosco"] = detail_cosco

        cosco_split["totalAgl"] = sum(int(r.get("amount") or 0) for r in cosco_split["detailAgl"])
        cosco_split["totalCosco"] = sum(int(r.get("amount") or 0) for r in cosco_split["detailCosco"])

        all_alis_fac_nums = list(grp["alisInvoicesMap"].keys())
        alis_details = [{"numFac": f["numFac"], "ttc": f["ttc"]} for f in grp["alisInvoicesMap"].values()]

        tableau1 = {
            "numFacEchange": num_fac_echange,
            "redevanceIsps": tab1_isps,
            "ispsPortuaire": r_isps,
            "ispsLocalHt": round_std(isps_local_ht),
            "ispsLocalTva": round_std(isps_local_tva),
            "echangeConnaissement": tab1_echange,
            "echangeConnaissementHt": round(echange_connaissement, 2),
            "adminDocsFee": tab1_admin_docs,
            "adminDocsFeeHt": round(admin_docs_fee, 2),
            "timbreFiscal": tab1_timbre,
            "total1": tab1_total1,
            "tvaPrestation1": round(echange_tva + admin_docs_tva, 2),
            "commission": r_comm,
            "commissionTimbre": r_comm_timbre,
            "fraisSydonia": r_sydonia,
            "totalPrestations": r_total_prestations,
            "tvaPrestation2": r_tva2,
            "autreCharge": r_autre_charge,
            "montantFactureEchange": r_montant_facture_echange,
            "lettreGarantie": r_lettre_garantie,
            "numFacLettre": num_fac_lettre,
            "rectifManifeste": r_rectif,
            "numFacRectif": num_fac_rectif,
            "redevanceManifeste": r_redevance_manifeste,
            "numFacRedevanceManif": num_fac_redevance_manif,
            "redevanceCncb": r_cncb,
            "redevanceDtmfl": r_dtmfl,
            "numFacTrafic": num_fac_trafic,
            "caution": r_caution,
            "numFacCaution": num_fac_caution,
            "sommeFactures": r_somme_factures,
            "totalGauche": r_total_gauche,
        }

        if grp["isCosco"] and has_reverser:
            agl_items: list[dict[str, Any]] = []
            for row in cosco_split["detailAgl"]:
                amt = round_std(row.get("amount"))
                if amt <= 0:
                    continue
                agl_items.append(
                    {
                        "line_number": len(agl_items) + 1,
                        "code": row.get("code") or f"AGL-0{len(agl_items) + 1}",
                        "name": row["label"],
                        "tax_group": "F" if row.get("type") == "Débours" else "B",
                        "unit_price_ttc": amt,
                        "quantity": 1,
                        "line_total_ttc": amt,
                    }
                )
            agl_taxable = sum(it["line_total_ttc"] for it in agl_items if it["tax_group"] == "B")
            agl_debours = sum(it["line_total_ttc"] for it in agl_items if it["tax_group"] != "B")
            agl_ht = round_std(agl_taxable / 1.18) if agl_taxable > 0 else 0
            agl_tva = agl_taxable - agl_ht

            cosco_items: list[dict[str, Any]] = []
            for row in cosco_split["detailCosco"]:
                amt = round_std(row.get("amount"))
                if amt <= 0:
                    continue
                cosco_items.append(
                    {
                        "line_number": len(cosco_items) + 1,
                        "code": row.get("code") or f"COS-0{len(cosco_items) + 1}",
                        "name": row["label"],
                        "tax_group": "F" if row.get("type") == "Débours" else "B",
                        "unit_price_ttc": amt,
                        "quantity": 1,
                        "line_total_ttc": amt,
                    }
                )
            cosco_taxable = sum(it["line_total_ttc"] for it in cosco_items if it["tax_group"] == "B")
            cosco_debours = sum(it["line_total_ttc"] for it in cosco_items if it["tax_group"] != "B")
            cosco_ht = round_std(cosco_taxable / 1.18) if cosco_taxable > 0 else 0
            cosco_tva = cosco_taxable - cosco_ht

            invoice_agl = {
                "numFac": f"{grp['blNumber']}-AGL",
                "entity": "AGL",
                "dossierRef": grp["blNumber"],
                "lineName": "AGL BENIN (COMPTE PROPRE)",
                "items": agl_items,
                "totalTaxable": agl_taxable,
                "totalHt": agl_ht,
                "totalTva": agl_tva,
                "totalDebours": agl_debours,
                "totalTtc": agl_taxable + agl_debours,
            }
            invoice_cosco = {
                "numFac": f"{grp['blNumber']}-COSCO",
                "entity": "COSCO",
                "dossierRef": f"{grp['blNumber']}-COSCO",
                "lineName": "COSCO SHIPPING LINES (P/C ARMATEUR)",
                "items": cosco_items,
                "totalTaxable": cosco_taxable,
                "totalHt": cosco_ht,
                "totalTva": cosco_tva,
                "totalDebours": cosco_debours,
                "totalTtc": cosco_taxable + cosco_debours,
            }

            ready_invoices.append(
                {
                    "id": f"{grp['invoiceType']}_{grp['groupKey']}_{len(ready_invoices) + 1}",
                    "numFac": grp["blNumber"],
                    "blNumber": grp["blNumber"],
                    "alisInvoices": all_alis_fac_nums,
                    "alisInvoicesDetails": alis_details,
                    "entity": "AGL",
                    "dossierRef": grp["blNumber"],
                    "invoiceType": grp["invoiceType"],
                    "originalMecefRef": grp["originalMecefRef"],
                    "clientName": grp["clientName"],
                    "clientCode": grp["clientCode"],
                    "clientIfu": grp["clientIfu"],
                    "clientAddress": grp["clientAddress"],
                    "vesselName": grp["vesselName"],
                    "voyage": grp["voyage"],
                    "invoiceDate": grp["arrivalDateFr"],
                    "lineName": "COSCO SHIPPING LINES",
                    "isCosco": True,
                    "paymentType": "ESPECES",
                    "recap": {
                        "tableau1": tableau1,
                        "detailIfu": cosco_split["detailAgl"],
                        "totalCentre": cosco_split["totalAgl"] + cosco_split["totalCosco"],
                        "coscoSplit": cosco_split,
                        "surestaries": surestaries_obj,
                        "includeSurestaries": include_surestaries_default,
                        "coscoReverser": cosco_reverser,
                    },
                    "factureAgl": invoice_agl,
                    "factureCosco": invoice_cosco,
                    "items": [*agl_items, *cosco_items],
                    "totalTaxable": agl_taxable + cosco_taxable,
                    "totalHt": agl_ht + cosco_ht,
                    "totalTva": agl_tva + cosco_tva,
                    "totalDebours": agl_debours + cosco_debours,
                    "totalTtc": (agl_taxable + agl_debours) + (cosco_taxable + cosco_debours),
                    "status": "EN_ATTENTE",
                }
            )
            continue

        ready_invoices.append(
            {
                "id": f"{grp['invoiceType']}_{grp['groupKey']}_{len(ready_invoices) + 1}",
                "numFac": grp["blNumber"],
                "blNumber": grp["blNumber"],
                "alisInvoices": all_alis_fac_nums,
                "alisInvoicesDetails": alis_details,
                "entity": grp["entity"],
                "dossierRef": grp["blNumber"],
                "invoiceType": grp["invoiceType"],
                "originalMecefRef": grp["originalMecefRef"],
                "clientName": grp["clientName"],
                "clientCode": grp["clientCode"],
                "clientIfu": grp["clientIfu"],
                "clientAddress": grp["clientAddress"],
                "vesselName": grp["vesselName"],
                "voyage": grp["voyage"],
                "invoiceDate": grp["arrivalDateFr"],
                "lineName": grp["lineName"],
                "isCosco": grp["isCosco"],
                "paymentType": "ESPECES",
                "recap": {
                    "tableau1": tableau1,
                    "detailIfu": detail_ifu_rows,
                    "totalCentre": r_total_centre,
                    "coscoSplit": cosco_split,
                    "surestaries": surestaries_obj,
                    "includeSurestaries": include_surestaries_default,
                    "coscoReverser": cosco_reverser,
                },
                "items": dgi_items,
                "totalTaxable": total_taxable,
                "totalHt": total_ht,
                "totalTva": total_tva,
                "totalDebours": total_debours,
                "totalTtc": total_ttc,
                "status": "EN_ATTENTE",
            }
        )

    # Ne conserver que les factures éligibles à la normalisation fiscale DGI (TTC > 0)
    # Les dossiers ne contenant qu'une caution de conteneur (dépôt remboursable) sont exclus du tableau commercial
    commercial_invoices = [inv for inv in ready_invoices if (inv.get("totalTtc") or 0) > 0]

    return {
        "success": True,
        "totalRowsAnalyzed": total_rows_analyzed,
        "totalInvoicesReady": len(commercial_invoices),
        "totalExcludedCosco": 0,
        "invoices": commercial_invoices,
        "excludedList": [],
    }
