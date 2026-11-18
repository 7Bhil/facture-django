"""Generateur de factures PDF A4 certifiees DGI (ReportLab + qrcode)."""
from __future__ import annotations

import io
import math
from typing import Any

import qrcode
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from apps.core.entities import get_entity_config

INVOICE_TYPE_LABELS = {
    "FV": "FACTURE DE VENTE",
    "FA": "FACTURE D'AVOIR",
    "EV": "FACTURE DE VENTE A L'EXPORTATION",
    "EA": "FACTURE D'AVOIR A L'EXPORTATION",
}


def _fmt(n: Any) -> str:
    try:
        val = int(math.floor(float(n or 0) + 0.5))
    except (TypeError, ValueError):
        val = 0
    return f"{val:,}".replace(",", ".")


def _draw_wrapped_text(
    c: canvas.Canvas,
    text: str,
    x: float,
    y_top: float,
    max_width: float,
    font_name: str = "Helvetica",
    font_size: float = 8.5,
    leading: float = 10.5,
) -> float:
    """Dessine un texte multi-lignes sous y_top (coordonnees top-down converties)."""
    c.setFont(font_name, font_size)
    words = str(text or "").split()
    if not words:
        return 0.0
    lines: list[str] = []
    current = words[0]
    for w in words[1:]:
        candidate = f"{current} {w}"
        if c.stringWidth(candidate, font_name, font_size) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = w
    lines.append(current)

    for idx, line in enumerate(lines):
        c.drawString(x, y_top - (idx * leading), line)
    return len(lines) * leading


def generate_invoice_pdf_buffer(invoice: dict[str, Any]) -> bytes:
    """Genere un PDF A4 certifie conforme au modele officiel DGI / AGL."""
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=1, box_size=4)
    qr.add_data(invoice.get("qr_code") or "MECEF")
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white")
    qr_buf = io.BytesIO()
    qr_img.save(qr_buf, format="PNG")
    qr_buf.seek(0)
    qr_reader = ImageReader(qr_buf)

    pdf_buf = io.BytesIO()
    width, height = A4  # 595.27 x 841.89 pt
    c = canvas.Canvas(pdf_buf, pagesize=A4)

    def y_pt(top_y: float) -> float:
        return height - top_y

    start_x = 40.0
    page_w = width - 80.0
    y = 35.0

    code_mecef = str(invoice.get("code_mecef") or "")
    is_test = code_mecef.startswith("TEST")
    inv_type = str(invoice.get("invoice_type") or "FV")
    type_label = INVOICE_TYPE_LABELS.get(inv_type, "FACTURE DE VENTE")
    counters = str(invoice.get("counters") or "1/1")
    counter_num = counters.split("/")[0]
    nim = str(invoice.get("nim") or "TS01020135")
    invoice_num = f"{nim}-{counter_num}"
    date_time = str(invoice.get("date_time") or "")
    date_only = date_time.split(" ")[0] if date_time else ""

    if is_test and False:  # Désactivé pour rester fidèle au document réel AGL certifié
        c.setStrokeColor(colors.HexColor("#111111"))
        c.setLineWidth(1.2)
        c.rect(start_x, y_pt(y + 22), page_w, 22, stroke=1, fill=0)
        c.setFillColor(colors.HexColor("#111111"))
        c.setFont("Helvetica-Bold", 9)
        c.drawCentredString(start_x + page_w / 2.0, y_pt(y + 14), "----- TEST FACTURE !!!!! -----")
        y += 30.0

    ent_cfg = get_entity_config(invoice.get("entity"))
    is_armateur = ent_cfg.entity in ("COSCO", "OOCL", "GSL", "MUO")
    company_title = ent_cfg.company_name
    default_ifu = ent_cfg.ifu
    default_rccm = ent_cfg.rccm
    default_address = ent_cfg.address
    default_contact = ent_cfg.contact

    c.setFillColor(colors.HexColor("#111111"))
    _draw_wrapped_text(
        c,
        company_title,
        start_x,
        y_pt(y + 10),
        275.0,
        font_name="Helvetica-Bold",
        font_size=9.5 if is_armateur else 13.0,
        leading=12.0,
    )
    header_spacing = 26.0 if is_armateur else 17.0
    c.setFont("Helvetica", 9.5)
    c.drawString(start_x, y_pt(y + header_spacing + 8), f"IFU : {default_ifu}")
    c.setFont("Helvetica", 8.5)
    c.drawString(start_x, y_pt(y + header_spacing + 22), f"RCCM : {default_rccm}  |  Ref : {invoice.get('dossier_ref', '')}")

    right_edge = start_x + page_w
    c.setFont("Helvetica-Bold", 12)
    c.drawRightString(right_edge, y_pt(y + 10), type_label)
    c.setFont("Helvetica", 9.5)
    c.drawRightString(right_edge, y_pt(y + 25), f"Facture # {invoice_num}")
    c.drawRightString(right_edge, y_pt(y + 38), f"Date : {date_only}")
    c.drawRightString(right_edge, y_pt(y + 51), f"Vendeur : SFE en ligne ({invoice.get('entity', '')})")

    orig_code = invoice.get("original_mecef_code")
    if inv_type in ("FA", "EA") and orig_code:
        c.setFont("Helvetica-Bold", 9)
        c.drawRightString(right_edge, y_pt(y + 64), f"Ref. de fact. orig. : {orig_code}")
        y += 76.0
    else:
        y += 68.0 if is_armateur else 60.0

    box_w = (page_w - 15.0) / 2.0
    box_h = 74.0
    c.setStrokeColor(colors.HexColor("#555555"))
    c.setLineWidth(0.6)
    c.rect(start_x, y_pt(y + box_h), box_w, box_h, stroke=1, fill=0)

    # Bloc Emetteur (Adresse, Contact, e-MCF) avec espacement dynamique
    c.setFillColor(colors.HexColor("#444444"))
    c.setFont("Helvetica-Oblique", 8.0)
    c.drawString(start_x + 8, y_pt(y + 13), "Adresse")

    c.setFillColor(colors.HexColor("#111111"))
    addr_h = _draw_wrapped_text(
        c,
        str(invoice.get("emitter_address") or default_address),
        start_x + 55,
        y_pt(y + 13),
        box_w - 60,
        font_name="Helvetica",
        font_size=7.5,
        leading=9.0,
    )

    contact_y = y + 13 + max(addr_h, 10.0) + 3.0
    c.setFillColor(colors.HexColor("#444444"))
    c.setFont("Helvetica-Oblique", 8.0)
    c.drawString(start_x + 8, y_pt(contact_y), "Contact")

    c.setFillColor(colors.HexColor("#111111"))
    contact_h = _draw_wrapped_text(
        c,
        str(invoice.get("emitter_contact") or default_contact),
        start_x + 55,
        y_pt(contact_y),
        box_w - 60,
        font_name="Helvetica",
        font_size=7.5,
        leading=9.0,
    )

    emcf_y = contact_y + max(contact_h, 10.0) + 3.0
    c.setFillColor(colors.HexColor("#444444"))
    c.setFont("Helvetica-Oblique", 8.0)
    c.drawString(start_x + 8, y_pt(emcf_y), "e-MCF")

    c.setFillColor(colors.HexColor("#111111"))
    c.setFont("Helvetica-Bold", 8.0)
    c.drawString(start_x + 55, y_pt(emcf_y), nim or ent_cfg.nim or "TS01020135")

    # Bloc Client (à droite)
    right_box_x = start_x + box_w + 15.0
    c.setStrokeColor(colors.HexColor("#555555"))
    c.rect(right_box_x, y_pt(y + box_h), box_w, box_h, stroke=1, fill=0)
    c.setFillColor(colors.HexColor("#444444"))
    c.rect(right_box_x, y_pt(y + 16), box_w, 16, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(right_box_x + 8, y_pt(y + 11), "CLIENT")

    c.setFillColor(colors.HexColor("#444444"))
    c.setFont("Helvetica-Oblique", 8.0)
    c.drawString(right_box_x + 8, y_pt(y + 27), "Nom")
    c.drawString(right_box_x + 8, y_pt(y + 39), "IFU")
    c.drawString(right_box_x + 8, y_pt(y + 51), "Adresse")
    c.drawString(right_box_x + 8, y_pt(y + 63), "Contact")

    c.setFillColor(colors.HexColor("#111111"))
    c.setFont("Helvetica-Bold", 8.0)
    c.drawString(right_box_x + 55, y_pt(y + 27), str(invoice.get("client_name") or "-")[:38])
    c.setFont("Helvetica", 8.0)
    c.drawString(right_box_x + 55, y_pt(y + 39), str(invoice.get("client_ifu") or "-"))
    c.drawString(right_box_x + 55, y_pt(y + 51), str(invoice.get("client_address") or "-")[:40])
    c.drawString(right_box_x + 55, y_pt(y + 63), str(invoice.get("client_contact") or "-")[:40])

    y += box_h + 10.0

    vessel = invoice.get("vessel_name")
    arrival = invoice.get("arrival_date")
    bl_num = invoice.get("bl_number")
    voyage = invoice.get("voyage")
    if vessel or arrival or bl_num or voyage:
        c.setFillColor(colors.HexColor("#F5F5F5"))
        c.setStrokeColor(colors.HexColor("#BBBBBB"))
        c.rect(start_x, y_pt(y + 22), page_w, 22, stroke=1, fill=1)
        c.setFillColor(colors.HexColor("#111111"))
        c.setFont("Helvetica-Bold", 8.5)
        ref_main = f"{vessel} DU {arrival}" if (vessel and arrival) else (vessel or arrival or "N/A")
        parts = [f"Reference : {ref_main}"]
        if voyage:
            parts.append(f"Voyage : {voyage}")
        parts.append(f"Ref. complementaire : {bl_num or invoice.get('dossier_ref', '')}")
        c.drawString(start_x + 8, y_pt(y + 14), "     |     ".join(parts)[:105])
        y += 30.0

    col_w = [28.0, 232.0, 85.0, 60.0, page_w - 405.0]
    col_x = [start_x, start_x + col_w[0], start_x + col_w[0] + col_w[1], start_x + col_w[0] + col_w[1] + col_w[2], start_x + col_w[0] + col_w[1] + col_w[2] + col_w[3]]

    c.setFillColor(colors.HexColor("#EEEEEE"))
    c.setStrokeColor(colors.HexColor("#333333"))
    c.rect(start_x, y_pt(y + 18), page_w, 18, stroke=1, fill=1)
    c.setFillColor(colors.HexColor("#111111"))
    c.setFont("Helvetica-Bold", 8.5)
    c.drawCentredString(col_x[0] + col_w[0] / 2.0, y_pt(y + 12), "#")
    c.drawString(col_x[1] + 6, y_pt(y + 12), "Nom")
    c.drawRightString(col_x[2] + col_w[2] - 6, y_pt(y + 12), "Prix unitaire")
    c.drawRightString(col_x[3] + col_w[3] - 6, y_pt(y + 12), "Quantite")
    c.drawRightString(col_x[4] + col_w[4] - 6, y_pt(y + 12), "Montant T.T.C.")
    y += 18.0

    items = invoice.get("items") or []
    for idx, it in enumerate(items):
        row_h = 18.0
        c.setStrokeColor(colors.HexColor("#888888"))
        c.setLineWidth(0.4)
        c.rect(start_x, y_pt(y + row_h), page_w, row_h, stroke=1, fill=0)
        c.setFillColor(colors.HexColor("#111111"))
        c.setFont("Helvetica", 8.5)
        c.drawCentredString(col_x[0] + col_w[0] / 2.0, y_pt(y + 12), str(idx + 1))
        c.drawString(col_x[1] + 6, y_pt(y + 12), str(it.get("name") or "")[:45])
        c.drawRightString(col_x[2] + col_w[2] - 6, y_pt(y + 12), _fmt(it.get("unit_price_ttc")))
        c.drawRightString(col_x[3] + col_w[3] - 6, y_pt(y + 12), str(it.get("quantity", 1)))
        c.setFont("Helvetica-Bold", 8.5)
        c.drawRightString(
            col_x[4] + col_w[4] - 6,
            y_pt(y + 12),
            f"{_fmt(it.get('line_total_ttc'))} [{it.get('tax_group', 'B')}]",
        )
        y += row_h

    y += 14.0
    c.setFillColor(colors.HexColor("#444444"))
    c.setFont("Helvetica-Oblique", 8.0)
    c.drawString(start_x, y_pt(y + 8), "--- VENTILATION DES IMPOTS ---")

    c.setStrokeColor(colors.HexColor("#111111"))
    c.setLineWidth(1.2)
    c.line(start_x + 335, y_pt(y + 10), right_edge, y_pt(y + 10))
    c.setFillColor(colors.HexColor("#111111"))
    c.setFont("Helvetica-Bold", 13)
    c.drawRightString(right_edge, y_pt(y + 26), f"Total : {_fmt(invoice.get('total_ttc'))}")
    c.line(start_x + 335, y_pt(y + 34), right_edge, y_pt(y + 34))

    y += 12.0
    tax_col_w = [125.0, 65.0, 65.0, 60.0]
    tax_x = [start_x, start_x + tax_col_w[0], start_x + tax_col_w[0] + tax_col_w[1], start_x + tax_col_w[0] + tax_col_w[1] + tax_col_w[2]]
    tax_table_w = 315.0

    c.setFillColor(colors.HexColor("#EEEEEE"))
    c.setStrokeColor(colors.HexColor("#666666"))
    c.setLineWidth(0.6)
    c.rect(start_x, y_pt(y + 15), tax_table_w, 15, stroke=1, fill=1)
    c.setFillColor(colors.HexColor("#111111"))
    c.setFont("Helvetica-Bold", 8.0)
    c.drawString(tax_x[0] + 4, y_pt(y + 11), "Groupe")
    c.drawRightString(tax_x[1] + tax_col_w[1] - 4, y_pt(y + 11), "Total")
    c.drawRightString(tax_x[2] + tax_col_w[2] - 4, y_pt(y + 11), "Imposable")
    c.drawRightString(tax_x[3] + tax_col_w[3] - 4, y_pt(y + 11), "Impot")
    y += 15.0

    tax_rows: list[tuple[str, str, str, str]] = []
    if (invoice.get("taa") or 0) > 0:
        tax_rows.append(("A - EXONERE (0%)", _fmt(invoice["taa"]), _fmt(invoice["taa"]), "0"))
    if (invoice.get("tab") or 0) > 0:
        tax_rows.append(("B - TAXABLE (18%)", _fmt(invoice["tab"]), _fmt(invoice.get("hab")), _fmt(invoice.get("vab"))))
    if (invoice.get("tac") or 0) > 0:
        tax_rows.append(("C - EXPORT (0%)", _fmt(invoice["tac"]), _fmt(invoice["tac"]), "0"))
    if (invoice.get("tad") or 0) > 0:
        tax_rows.append(("D - EXCEPTION (18%)", _fmt(invoice["tad"]), _fmt(invoice.get("had")), _fmt(invoice.get("vad"))))
    if (invoice.get("tae") or 0) > 0:
        tax_rows.append(("E - TPS (0%)", _fmt(invoice["tae"]), _fmt(invoice["tae"]), "0"))
    if (invoice.get("taf") or 0) > 0:
        tax_rows.append(("F - RESERVE", _fmt(invoice["taf"]), "-", "-"))

    c.setFont("Helvetica", 8.0)
    for tr in tax_rows:
        c.setStrokeColor(colors.HexColor("#888888"))
        c.setLineWidth(0.4)
        c.rect(start_x, y_pt(y + 15), tax_table_w, 15, stroke=1, fill=0)
        c.drawString(tax_x[0] + 4, y_pt(y + 11), tr[0])
        c.drawRightString(tax_x[1] + tax_col_w[1] - 4, y_pt(y + 11), tr[1])
        c.drawRightString(tax_x[2] + tax_col_w[2] - 4, y_pt(y + 11), tr[2])
        c.drawRightString(tax_x[3] + tax_col_w[3] - 4, y_pt(y + 11), tr[3])
        y += 15.0

    y += 18.0
    c.setFillColor(colors.HexColor("#444444"))
    c.setFont("Helvetica-Oblique", 8.0)
    c.drawString(start_x, y_pt(y + 8), "--- REPARTITION DES PAIEMENTS ---")
    y += 12.0

    c.setFillColor(colors.HexColor("#EEEEEE"))
    c.setStrokeColor(colors.HexColor("#666666"))
    c.rect(start_x, y_pt(y + 15), page_w, 15, stroke=1, fill=1)
    c.setFillColor(colors.HexColor("#111111"))
    c.setFont("Helvetica-Bold", 8.0)
    c.drawString(start_x + 6, y_pt(y + 11), "Type de paiement")
    c.drawRightString(right_edge - 6, y_pt(y + 11), "Paye")
    y += 15.0

    c.setStrokeColor(colors.HexColor("#888888"))
    c.setLineWidth(0.4)
    c.rect(start_x, y_pt(y + 16), page_w, 16, stroke=1, fill=0)
    c.setFont("Helvetica", 8.5)
    c.drawString(start_x + 6, y_pt(y + 11), str(invoice.get("payment_type") or "VIREMENT"))
    c.setFont("Helvetica-Bold", 8.5)
    c.drawRightString(right_edge - 6, y_pt(y + 11), _fmt(invoice.get("total_ttc")))
    y += 28.0

    c.setFillColor(colors.HexColor("#444444"))
    c.setFont("Helvetica-Oblique", 8.0)
    c.drawString(start_x, y_pt(y + 8), "--- ELEMENTS DE SECURITE DE LA FACTURE NORMALISEE ---")
    y += 12.0

    sec_box_h = 105.0
    c.setStrokeColor(colors.HexColor("#333333"))
    c.setLineWidth(0.8)
    c.rect(start_x, y_pt(y + sec_box_h), page_w, sec_box_h, stroke=1, fill=0)

    inner_y = y + 8.0
    if is_test and False:  # Désactivé pour rester fidèle au document réel AGL certifié
        c.setStrokeColor(colors.HexColor("#111111"))
        c.rect(start_x + 8, y_pt(inner_y + 18), page_w - 16, 18, stroke=1, fill=0)
        c.setFillColor(colors.HexColor("#111111"))
        c.setFont("Helvetica-Bold", 8.5)
        c.drawCentredString(start_x + page_w / 2.0, y_pt(inner_y + 12), "----- TEST FACTURE !!!!! -----")
        inner_y += 24.0

    c.drawImage(qr_reader, start_x + 45, y_pt(inner_y + 88), width=88, height=88)

    info_x = start_x + 210.0
    info_w = page_w - 235.0
    c.setFillColor(colors.HexColor("#333333"))
    c.setFont("Helvetica", 8.5)
    c.drawCentredString(info_x + info_w / 2.0, y_pt(inner_y + 14), "Code MECeF/DGI")
    c.setFillColor(colors.HexColor("#111111"))
    c.setFont("Helvetica-Bold", 10.0)
    c.drawCentredString(info_x + info_w / 2.0, y_pt(inner_y + 28), code_mecef)

    c.setFont("Helvetica", 8.5)
    c.drawString(info_x, y_pt(inner_y + 50), "MECeF NIM :")
    c.setFont("Helvetica-Bold", 8.5)
    c.drawRightString(info_x + info_w, y_pt(inner_y + 50), nim)

    c.setFont("Helvetica", 8.5)
    c.drawString(info_x, y_pt(inner_y + 64), "MECeF Compteurs :")
    c.setFont("Helvetica-Bold", 8.5)
    c.drawRightString(info_x + info_w, y_pt(inner_y + 64), counters)

    c.setFont("Helvetica", 8.5)
    c.drawString(info_x, y_pt(inner_y + 78), "MECeF Heure :")
    c.setFont("Helvetica-Bold", 8.5)
    c.drawRightString(info_x + info_w, y_pt(inner_y + 78), date_time)

    # Note: La facture normalisée certifiée DGI / AGL est un document légal unique de 1 page (A4).
    # La récapitulation maritime du dossier est gérée via l'export Excel dédié (/recap).
    c.showPage()
    c.save()
    return pdf_buf.getvalue()
