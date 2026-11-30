"""Generateur de factures PDF A4 certifiees DGI (ReportLab + qrcode), fidele au modele officiel SFE en ligne."""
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


def _under_100_fr(n: int) -> str:
    units = [
        "zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf",
        "dix", "onze", "douze", "treize", "quatorze", "quinze", "seize",
        "dix-sept", "dix-huit", "dix-neuf",
    ]
    tens = ["", "", "vingt", "trente", "quarante", "cinquante", "soixante"]
    if n < 20:
        return units[n]
    if n < 70:
        t, u = divmod(n, 10)
        if u == 0:
            return tens[t]
        if u == 1:
            return f"{tens[t]} et un"
        return f"{tens[t]}-{units[u]}"
    if n < 80:
        u = n - 60
        if u == 11:
            return "soixante et onze"
        return f"soixante-{units[u]}"
    u = n - 80
    if u == 0:
        return "quatre-vingts"
    return f"quatre-vingt-{units[u]}"


def _under_1000_fr(n: int) -> str:
    h, rem = divmod(n, 100)
    if h == 0:
        return _under_100_fr(rem)
    prefix = "cent" if h == 1 else f"{_under_100_fr(h)} cent"
    if rem == 0:
        return f"{prefix}s" if h > 1 else prefix
    return f"{prefix} {_under_100_fr(rem)}"


def _number_to_french_words(value: Any) -> str:
    try:
        n = int(math.floor(abs(float(value or 0)) + 0.5))
    except (TypeError, ValueError):
        return "zéro"
    if n == 0:
        return "zéro"

    parts: list[str] = []
    billions, rem = divmod(n, 1_000_000_000)
    millions, rem = divmod(rem, 1_000_000)
    thousands, rem = divmod(rem, 1_000)

    if billions:
        parts.append("un milliard" if billions == 1 else f"{_under_1000_fr(billions)} milliards")
    if millions:
        parts.append("un million" if millions == 1 else f"{_under_1000_fr(millions)} millions")
    if thousands:
        parts.append("mille" if thousands == 1 else f"{_under_1000_fr(thousands)} mille")
    if rem:
        parts.append(_under_1000_fr(rem))

    return " ".join(parts)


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


def _draw_grid_row(
    c: canvas.Canvas,
    x_positions: list[float],
    total_w: float,
    y_bottom: float,
    row_h: float,
    fill_color: colors.Color | None = None,
    stroke_color: colors.Color = colors.HexColor("#777777"),
    line_width: float = 0.5,
) -> None:
    """Dessine une ligne de tableau avec separateurs verticaux entre colonnes."""
    c.setStrokeColor(stroke_color)
    c.setLineWidth(line_width)
    if fill_color is not None:
        c.setFillColor(fill_color)
        c.rect(x_positions[0], y_bottom, total_w, row_h, stroke=1, fill=1)
    else:
        c.rect(x_positions[0], y_bottom, total_w, row_h, stroke=1, fill=0)
    for x in x_positions[1:]:
        c.line(x, y_bottom, x, y_bottom + row_h)


def generate_invoice_pdf_buffer(invoice: dict[str, Any]) -> bytes:
    """Genere un PDF A4 certifie conforme au modele officiel DGI / SFE en ligne (Facture.pdf)."""
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=1, box_size=4)
    qr_data = str(invoice.get("qr_code") or "").strip()
    if not qr_data:
        raise ValueError("QR Code DGI manquant : impossible de generer un PDF certifie.")
    qr.add_data(qr_data)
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

    start_x = 42.0
    page_w = width - 84.0
    right_edge = start_x + page_w
    y = 48.0

    code_mecef = str(invoice.get("code_mecef") or "")
    inv_type = str(invoice.get("invoice_type") or "FV").upper()
    type_label = INVOICE_TYPE_LABELS.get(inv_type, "FACTURE DE VENTE")
    counters = str(invoice.get("counters") or "1/1")
    counter_num = counters.split("/")[0]
    ent_cfg = get_entity_config(invoice.get("entity"))
    nim = str(invoice.get("nim") or ent_cfg.nim or "").strip()
    invoice_num = f"{nim}-{counter_num}" if nim else counter_num
    date_time = str(invoice.get("date_time") or "")
    date_only = date_time.split(" ")[0] if date_time else ""

    raw_op = invoice.get("operator")
    if isinstance(raw_op, dict) and raw_op.get("name"):
        seller_label = str(raw_op["name"]).strip()
    elif isinstance(raw_op, str) and raw_op.strip():
        seller_label = raw_op.strip()
    else:
        seller_label = f"SFE en ligne ({ent_cfg.entity})"

    is_armateur = ent_cfg.entity in ("COSCO", "OOCL", "GSL", "MUO")
    company_title = ent_cfg.company_name
    default_ifu = ent_cfg.ifu
    default_rccm = ent_cfg.rccm
    default_address = ent_cfg.address
    default_contact = ent_cfg.contact

    # --- EN-TETE GAUCHE (Societe, IFU, RCCM) ---
    c.setFillColor(colors.HexColor("#222222"))
    title_h = _draw_wrapped_text(
        c,
        company_title,
        start_x + 14,
        y_pt(y + 12),
        255.0,
        font_name="Helvetica",
        font_size=10.5 if is_armateur else 13.5,
        leading=15.0,
    )
    ifu_y = y + 12 + max(title_h, 15.0) + 4.0
    c.setFont("Helvetica", 9.5)
    c.drawString(start_x + 14, y_pt(ifu_y), f"IFU : {default_ifu}")
    c.drawString(start_x + 14, y_pt(ifu_y + 16), f"RCCM : {default_rccm}")

    # --- EN-TETE DROITE (Type, Numero, Date, Vendeur, Ref. orig.) ---
    c.setFillColor(colors.HexColor("#111111"))
    c.setFont("Helvetica-Bold", 12.0)
    c.drawRightString(right_edge - 14, y_pt(y + 12), type_label)
    c.setFont("Helvetica", 11.0)
    c.drawRightString(right_edge - 14, y_pt(y + 29), f"Facture # {invoice_num}")
    c.drawRightString(right_edge - 14, y_pt(y + 45), f"Date: {date_only}")
    c.drawRightString(right_edge - 14, y_pt(y + 61), f"Vendeur: {seller_label[:28]}")

    orig_code = invoice.get("original_mecef_code")
    if inv_type in ("FA", "EA") and orig_code:
        c.setFont("Helvetica", 8.5)
        c.drawRightString(right_edge - 14, y_pt(y + 75), "Réf. de fact. orig.:")
        c.drawRightString(right_edge - 14, y_pt(y + 87), str(orig_code))
        y += 126.0
    else:
        y += 108.0

    # --- BLOCS EMETTEUR (GAUCHE) & CLIENT (DROITE) ---
    box_w = (page_w - 22.0) / 2.0
    left_box_h = 92.0
    right_box_h = 72.0

    c.setStrokeColor(colors.HexColor("#555555"))
    c.setLineWidth(0.7)
    c.rect(start_x, y_pt(y + left_box_h), box_w, left_box_h, stroke=1, fill=0)

    c.setFillColor(colors.HexColor("#444444"))
    c.setFont("Helvetica-Oblique", 8.0)
    c.drawString(start_x + 16, y_pt(y + 14), "Adresse")

    c.setFillColor(colors.HexColor("#111111"))
    addr_h = _draw_wrapped_text(
        c,
        str(invoice.get("emitter_address") or default_address),
        start_x + 84,
        y_pt(y + 14),
        box_w - 92,
        font_name="Helvetica",
        font_size=8.0,
        leading=10.0,
    )

    contact_y = y + 14 + max(addr_h, 12.0) + 4.0
    c.setFillColor(colors.HexColor("#444444"))
    c.setFont("Helvetica-Oblique", 8.0)
    c.drawString(start_x + 16, y_pt(contact_y), "Contact")

    c.setFillColor(colors.HexColor("#111111"))
    contact_h = _draw_wrapped_text(
        c,
        str(invoice.get("emitter_contact") or default_contact),
        start_x + 84,
        y_pt(contact_y),
        box_w - 92,
        font_name="Helvetica",
        font_size=8.0,
        leading=10.0,
    )

    vmcf_y = max(contact_y + max(contact_h, 12.0) + 4.0, y + left_box_h - 8.0)
    c.setFillColor(colors.HexColor("#444444"))
    c.setFont("Helvetica-Oblique", 8.0)
    c.drawString(start_x + 16, y_pt(vmcf_y), "VMCF")

    c.setFillColor(colors.HexColor("#111111"))
    c.setFont("Helvetica", 8.0)
    c.drawString(start_x + 84, y_pt(vmcf_y), nim or "-")

    # Bloc CLIENT a droite
    right_box_x = start_x + box_w + 22.0
    c.setStrokeColor(colors.HexColor("#555555"))
    c.setLineWidth(0.7)
    c.rect(right_box_x, y_pt(y + right_box_h), box_w, right_box_h, stroke=1, fill=0)
    c.setFillColor(colors.HexColor("#7F7F7F"))
    c.rect(right_box_x, y_pt(y + 20), box_w, 20, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica", 9.0)
    c.drawString(right_box_x + 4, y_pt(y + 13), "CLIENT")

    c.setFillColor(colors.HexColor("#444444"))
    c.setFont("Helvetica-Oblique", 8.0)
    c.drawString(right_box_x + 16, y_pt(y + 32), "Nom")
    c.drawString(right_box_x + 16, y_pt(y + 44), "IFU")
    c.drawString(right_box_x + 16, y_pt(y + 56), "Adresse")
    c.drawString(right_box_x + 16, y_pt(y + 68), "Contact")

    c.setFillColor(colors.HexColor("#111111"))
    c.setFont("Helvetica", 8.5)
    c.drawString(right_box_x + 96, y_pt(y + 32), str(invoice.get("client_name") or "")[:34])
    c.drawString(right_box_x + 96, y_pt(y + 44), str(invoice.get("client_ifu") or ""))
    c.drawString(right_box_x + 96, y_pt(y + 56), str(invoice.get("client_address") or "")[:36])
    c.drawString(right_box_x + 96, y_pt(y + 68), str(invoice.get("client_contact") or "")[:36])

    y += left_box_h + 22.0

    # --- REFERENCES MARITIMES (Texte simple sans cadre, comme Facture.pdf) ---
    vessel = str(invoice.get("vessel_name") or "").strip()
    arrival = str(invoice.get("arrival_date") or "").strip()
    bl_num = str(invoice.get("bl_number") or "").strip()
    voyage = str(invoice.get("voyage") or "").strip()

    c.setFillColor(colors.HexColor("#111111"))
    c.setFont("Helvetica", 9.5)
    if vessel or arrival or voyage:
        line1_parts: list[str] = []
        if vessel and arrival:
            line1_parts.append(f"{vessel} DU {arrival}")
        elif vessel:
            line1_parts.append(vessel)
        elif arrival:
            line1_parts.append(f"DU {arrival}")
        if voyage:
            line1_parts.append(f"VOY: {voyage}")
        c.drawString(start_x, y_pt(y), " ".join(line1_parts))
        y += 16.0

    ref_line2 = bl_num or str(invoice.get("dossier_ref") or "").strip()
    if ref_line2:
        c.drawString(start_x, y_pt(y), ref_line2)
        y += 16.0

    if inv_type in ("FA", "EA"):
        c.drawString(start_x, y_pt(y), "ANNULATION DE FACTURE")
        y += 16.0

    y += 6.0

    # --- TABLEAU DES ARTICLES (Grille complete + en-tete bleu-gris clair) ---
    header_fill = colors.HexColor("#E8EEF5")
    col_w = [26.0, 182.0, 102.0, 72.0, page_w - 382.0]
    col_x = [
        start_x,
        start_x + col_w[0],
        start_x + col_w[0] + col_w[1],
        start_x + col_w[0] + col_w[1] + col_w[2],
        start_x + col_w[0] + col_w[1] + col_w[2] + col_w[3],
    ]

    hdr_h = 17.0
    def draw_items_header(cur_y: float) -> float:
        _draw_grid_row(c, col_x, page_w, y_pt(cur_y + hdr_h), hdr_h, fill_color=header_fill, stroke_color=colors.HexColor("#444444"), line_width=0.7)
        c.setFillColor(colors.HexColor("#111111"))
        c.setFont("Helvetica-Bold", 8.5)
        c.drawCentredString(col_x[0] + col_w[0] / 2.0, y_pt(cur_y + 12), "#")
        c.drawString(col_x[1] + 8, y_pt(cur_y + 12), "Nom")
        c.drawString(col_x[2] + 8, y_pt(cur_y + 12), "Prix unitaire")
        c.drawString(col_x[3] + 8, y_pt(cur_y + 12), "Quantité")
        c.drawString(col_x[4] + 8, y_pt(cur_y + 12), "Montant T.T.C.")
        return cur_y + hdr_h

    def ensure_space(needed_h: float, repeat_items_header: bool = False) -> None:
        nonlocal y
        if y + needed_h > height - 48.0:
            c.showPage()
            y = 48.0
            if repeat_items_header:
                y = draw_items_header(y)

    y = draw_items_header(y)

    items = invoice.get("items") or []
    for idx, it in enumerate(items):
        row_h = 16.0
        ensure_space(row_h, repeat_items_header=True)
        _draw_grid_row(c, col_x, page_w, y_pt(y + row_h), row_h, fill_color=None, stroke_color=colors.HexColor("#777777"), line_width=0.5)
        c.setFillColor(colors.HexColor("#111111"))
        c.setFont("Helvetica", 8.0)
        c.drawRightString(col_x[0] + col_w[0] - 4, y_pt(y + 11), str(idx + 1))
        c.drawString(col_x[1] + 8, y_pt(y + 11), str(it.get("name") or "")[:44])
        c.drawRightString(col_x[2] + col_w[2] - 8, y_pt(y + 11), _fmt(it.get("unit_price_ttc")))
        c.drawRightString(col_x[3] + col_w[3] - 8, y_pt(y + 11), str(it.get("quantity", 1)))
        c.drawRightString(
            col_x[4] + col_w[4] - 8,
            y_pt(y + 11),
            f"{_fmt(it.get('line_total_ttc'))} [{it.get('tax_group', 'B')}]",
        )
        y += row_h

    # --- VENTILATION DES IMPOTS + TOTAL A DROITE ---
    tax_rows: list[tuple[str, str, str, str]] = []
    taa_v = invoice.get("taa") or 0
    tab_v = invoice.get("tab") if invoice.get("tab") is not None else ((invoice.get("hab") or 0) + (invoice.get("vab") or 0))
    tac_v = invoice.get("tac") or 0
    tad_v = invoice.get("tad") or 0
    tae_v = invoice.get("tae") or 0
    taf_v = invoice.get("taf") or 0
    aib_v = invoice.get("aib") or invoice.get("montant_aib") or 0
    ts_v = invoice.get("ts") or 0

    if taa_v != 0:
        tax_rows.append(("A - EXONERE (0%)", _fmt(taa_v), _fmt(taa_v), "0"))
    if tab_v != 0:
        tax_rows.append(("B - TAXABLE (18%)", _fmt(tab_v), _fmt(invoice.get("hab")), _fmt(invoice.get("vab"))))
    if tac_v != 0:
        tax_rows.append(("C - EXPORT (0%)", _fmt(tac_v), _fmt(tac_v), "0"))
    if tad_v != 0:
        tax_rows.append(("D - EXCEPTION (18%)", _fmt(tad_v), _fmt(invoice.get("had")), _fmt(invoice.get("vad"))))
    if tae_v != 0:
        tax_rows.append(("E - TPS (0%)", _fmt(tae_v), _fmt(tae_v), "0"))
    if taf_v != 0:
        tax_rows.append(("F - RESERVE", _fmt(taf_v), "-", "-"))
    if ts_v != 0:
        tax_rows.append(("TAXE SPECIFIQUE", _fmt(ts_v), "-", _fmt(ts_v)))
    if aib_v != 0:
        taux_aib = invoice.get("taux_aib") or (1 if invoice.get("aib_type") == "A" else 5)
        tax_rows.append((f"AIB ({taux_aib}%)", _fmt(aib_v), "-", _fmt(aib_v)))

    # Verifier qu'il reste assez d'espace pour ventilation + paiements + lettres + bloc securite QR
    footer_needed = 18 + 16 + 16 + (len(tax_rows) * 16) + 18 + 16 + 32 + 32 + 32 + 16 + 92 + 45
    ensure_space(footer_needed, repeat_items_header=False)

    y += 18.0
    c.setFillColor(colors.HexColor("#444444"))
    c.setFont("Helvetica-Oblique", 8.0)
    c.drawString(start_x + 12, y_pt(y + 8), "--- VENTILATION DES IMPÔTS ---")

    # Bloc Total a droite (encadre par 2 traits noirs horizontaux)
    total_x_left = right_edge - 112.0
    c.setStrokeColor(colors.HexColor("#111111"))
    c.setLineWidth(1.0)
    c.line(total_x_left, y_pt(y + 8), right_edge, y_pt(y + 8))
    c.setFillColor(colors.HexColor("#111111"))
    c.setFont("Helvetica", 12.0)
    c.drawRightString(right_edge - 2, y_pt(y + 24), f"Total:  {_fmt(invoice.get('total_ttc'))}")
    c.line(total_x_left, y_pt(y + 32), right_edge, y_pt(y + 32))

    y += 16.0
    tax_col_w = [128.0, 62.0, 68.0, 58.0]
    tax_x = [
        start_x,
        start_x + tax_col_w[0],
        start_x + tax_col_w[0] + tax_col_w[1],
        start_x + tax_col_w[0] + tax_col_w[1] + tax_col_w[2],
    ]
    tax_table_w = sum(tax_col_w)

    _draw_grid_row(c, tax_x, tax_table_w, y_pt(y + 16), 16.0, fill_color=header_fill, stroke_color=colors.HexColor("#555555"), line_width=0.6)
    c.setFillColor(colors.HexColor("#111111"))
    c.setFont("Helvetica-Bold", 8.0)
    c.drawString(tax_x[0] + 6, y_pt(y + 11), "Groupe")
    c.drawString(tax_x[1] + 6, y_pt(y + 11), "Total")
    c.drawString(tax_x[2] + 6, y_pt(y + 11), "Imposable")
    c.drawString(tax_x[3] + 6, y_pt(y + 11), "Impôt")
    y += 16.0

    c.setFont("Helvetica", 8.0)
    for tr in tax_rows:
        _draw_grid_row(c, tax_x, tax_table_w, y_pt(y + 16), 16.0, fill_color=None, stroke_color=colors.HexColor("#777777"), line_width=0.5)
        c.setFillColor(colors.HexColor("#111111"))
        c.drawString(tax_x[0] + 6, y_pt(y + 11), tr[0])
        c.drawRightString(tax_x[1] + tax_col_w[1] - 6, y_pt(y + 11), tr[1])
        c.drawRightString(tax_x[2] + tax_col_w[2] - 6, y_pt(y + 11), tr[2])
        c.drawRightString(tax_x[3] + tax_col_w[3] - 6, y_pt(y + 11), tr[3])
        y += 16.0

    # --- REPARTITION DES PAIEMENTS ---
    y += 18.0
    c.setFillColor(colors.HexColor("#444444"))
    c.setFont("Helvetica-Oblique", 8.0)
    c.drawString(start_x + 12, y_pt(y + 8), "--- RÉPARTITION DES PAIEMENTS ---")
    y += 16.0

    pay_col_w = [page_w * 0.65, page_w * 0.35]
    pay_x = [start_x, start_x + pay_col_w[0]]
    _draw_grid_row(c, pay_x, page_w, y_pt(y + 16), 16.0, fill_color=header_fill, stroke_color=colors.HexColor("#555555"), line_width=0.6)
    c.setFillColor(colors.HexColor("#111111"))
    c.setFont("Helvetica-Bold", 8.0)
    c.drawString(pay_x[0] + 8, y_pt(y + 11), "Type de paiement")
    c.drawString(pay_x[1] + 8, y_pt(y + 11), "Payé")
    y += 16.0

    _draw_grid_row(c, pay_x, page_w, y_pt(y + 16), 16.0, fill_color=None, stroke_color=colors.HexColor("#777777"), line_width=0.5)
    c.setFillColor(colors.HexColor("#111111"))
    c.setFont("Helvetica", 8.0)
    c.drawString(pay_x[0] + 8, y_pt(y + 11), str(invoice.get("payment_type") or invoice.get("mode_paiement") or "ESPECES"))
    c.drawRightString(right_edge - 8, y_pt(y + 11), _fmt(invoice.get("total_ttc")))
    y += 32.0

    # --- MONTANT EN LETTRES ---
    total_val = int(round(float(invoice.get("total_ttc") or 0)))
    words_amount = _number_to_french_words(abs(total_val))
    doc_kind = "facture d'avoir" if inv_type in ("FA", "EA") else "facture"
    sign_prefix = "moins " if total_val < 0 else ""
    c.setFillColor(colors.HexColor("#111111"))
    _draw_wrapped_text(
        c,
        f"Arrêté la présente {doc_kind} à la somme de {sign_prefix}{words_amount} francs CFA TTC",
        start_x,
        y_pt(y),
        page_w,
        font_name="Helvetica",
        font_size=8.5,
        leading=11.0,
    )
    y += 32.0

    # --- ELEMENTS DE SECURITE DE LA FACTURE NORMALISEE ---
    c.setFillColor(colors.HexColor("#444444"))
    c.setFont("Helvetica-Oblique", 8.0)
    c.drawString(start_x + 12, y_pt(y + 8), "--- ÉLÉMENTS DE SÉCURITÉ DE LA FACTURE NORMALISÉE ---")
    y += 16.0

    sec_box_h = 92.0
    c.setStrokeColor(colors.HexColor("#B3D9EA"))
    c.setLineWidth(2.8)
    c.rect(start_x, y_pt(y + sec_box_h), page_w, sec_box_h, stroke=1, fill=0)

    inner_y = y + 8.0
    c.drawImage(qr_reader, start_x + 56, y_pt(inner_y + 76), width=76, height=76)

    info_x = start_x + 208.0
    info_w = page_w - 236.0
    c.setFillColor(colors.HexColor("#222222"))
    c.setFont("Helvetica", 8.5)
    c.drawCentredString(info_x + info_w / 2.0, y_pt(inner_y + 16), "Code MECeF/DGI")
    c.setFillColor(colors.HexColor("#111111"))
    c.setFont("Helvetica-Bold", 8.5)
    c.drawCentredString(info_x + info_w / 2.0, y_pt(inner_y + 28), code_mecef)

    c.setFont("Helvetica", 8.0)
    c.drawString(info_x, y_pt(inner_y + 42), "MECeF NIM:")
    c.setFont("Helvetica-Bold", 8.0)
    c.drawRightString(info_x + info_w, y_pt(inner_y + 42), nim)

    c.setFont("Helvetica", 8.0)
    c.drawString(info_x, y_pt(inner_y + 54), "MECeF Compteurs:")
    c.setFont("Helvetica-Bold", 8.0)
    c.drawRightString(info_x + info_w, y_pt(inner_y + 54), counters)

    c.setFont("Helvetica", 8.0)
    c.drawString(info_x, y_pt(inner_y + 66), "MECeF Heure:")
    c.setFont("Helvetica-Bold", 8.0)
    c.drawRightString(info_x + info_w, y_pt(inner_y + 66), date_time)

    # --- PIED DE PAGE "Merci!" ---
    y += sec_box_h + 34.0
    c.setFillColor(colors.HexColor("#111111"))
    c.setFont("Helvetica", 10.5)
    c.drawCentredString(width / 2.0, y_pt(y), "Merci!")

    c.showPage()
    c.save()
    return pdf_buf.getvalue()
