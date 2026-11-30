"""Endpoints REST pour le parsing Excel ALIS et l'export RECAP."""
from __future__ import annotations

import logging
import os
import re
from urllib.parse import quote

from django.http import HttpResponse
from rest_framework.decorators import api_view, parser_classes
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response

from apps.excel_parser.parser import parse_alis_excel_buffers
from apps.excel_parser.recap1_engine import round_std
from apps.excel_parser.recap_generator import generate_recap_excel_buffer

logger = logging.getLogger(__name__)

ALLOWED_EXCEL_EXT = {".xlsx", ".xls"}
MAX_FILES = 20
MAX_FILE_SIZE = 30 * 1024 * 1024


def _create_separate_surestaries_drafts(
    inv_data: dict,
    file_names: str,
    user,
    Facture,
    LigneFacture,
) -> None:
    """Crée les factures séparées de surestaries (BROUILLON) lorsqu'un BL a des frais normaux ET des surestaries."""
    recap = inv_data.get("recap") or {}
    surestaries = recap.get("surestaries") or {}
    if recap.get("includeSurestaries") or (surestaries.get("montantFactureDroite") or 0) <= 0:
        return

    bl_number = inv_data.get("blNumber") or inv_data.get("dossierRef")
    if not bl_number:
        return

    s_total1 = round_std(surestaries.get("sTotal1") or 0)
    s_total2 = round_std(surestaries.get("sTotal2") or 0)
    num_fac = surestaries.get("numFac") or ""
    suf = f" / {num_fac}" if num_fac else ""

    drafts_to_create = []
    if inv_data.get("isCosco"):
        if s_total2 > 0:
            ht = round_std(s_total2 / 1.18)
            drafts_to_create.append((
                f"{bl_number}-SUR-AGL",
                "AGL",
                ht,
                s_total2 - ht,
                0,
                s_total2,
                [{
                    "line_number": 1,
                    "code": "SUR-AGL",
                    "name": f"Commission sur Surestaries (Compte AGL){suf}",
                    "tax_group": "B",
                    "unit_price_ttc": s_total2,
                    "quantity": 1,
                    "line_total_ttc": s_total2,
                }],
            ))
        if s_total1 > 0:
            ht = round_std(s_total1 / 1.18)
            drafts_to_create.append((
                f"{bl_number}-SUR-COSCO",
                "COSCO",
                ht,
                s_total1 - ht,
                0,
                s_total1,
                [{
                    "line_number": 1,
                    "code": "SUR-COS",
                    "name": f"Surestaries (P/C COSCO){suf}",
                    "tax_group": "B",
                    "unit_price_ttc": s_total1,
                    "quantity": 1,
                    "line_total_ttc": s_total1,
                }],
            ))
    else:
        ent_agl = inv_data.get("entity") or "AGL"
        if s_total2 > 0:
            ht2 = round_std(s_total2 / 1.18)
            drafts_to_create.append((
                f"{bl_number}-SUR-AGL",
                ent_agl,
                ht2,
                s_total2 - ht2,
                0,
                s_total2,
                [{
                    "line_number": 1,
                    "code": "SUR-AGL",
                    "name": f"Commission sur Surestaries (Compte AGL){suf}",
                    "tax_group": "B",
                    "unit_price_ttc": s_total2,
                    "quantity": 1,
                    "line_total_ttc": s_total2,
                }],
            ))
        if s_total1 > 0:
            tg1 = "B" if surestaries.get("typeSurestaries") == "TTC" else "F"
            ht1 = round_std(s_total1 / 1.18) if tg1 == "B" else 0
            tva1 = (s_total1 - ht1) if tg1 == "B" else 0
            deb1 = 0 if tg1 == "B" else s_total1
            drafts_to_create.append((
                f"{bl_number}-SUR-ARM",
                ent_agl,
                ht1,
                tva1,
                deb1,
                s_total1,
                [{
                    "line_number": 1,
                    "code": "SUR-ARM",
                    "name": f"Surestaries / Detention (Armateur){suf}",
                    "tax_group": tg1,
                    "unit_price_ttc": s_total1,
                    "quantity": 1,
                    "line_total_ttc": s_total1,
                }],
            ))

    inv_type = inv_data.get("invoiceType") or "FV"
    orig_ref = (inv_data.get("originalMecefRef") or "").strip() or None
    for sub_ref, sub_entity, sub_ht, sub_tva, sub_debours, sub_ttc, sub_items in drafts_to_create:
        if sub_ttc <= 0:
            continue
        if not Facture.objects.filter(reference_dossier=sub_ref, entity=sub_entity, type_facture=inv_type).exists():
            fac_sur = Facture.objects.create(
                reference_dossier=sub_ref,
                entity=sub_entity,
                type_facture=inv_type,
                code_mecef_origine=orig_ref,
                statut=Facture.STATUT_BROUILLON,
                client_nom=inv_data.get("clientName") or "CLIENT MARITIME",
                client_ifu=inv_data.get("clientIfu"),
                client_adresse=inv_data.get("clientAddress"),
                nom_navire=inv_data.get("vesselName"),
                numero_voyage=inv_data.get("voyage"),
                numero_bl=inv_data.get("blNumber"),
                date_arrivee=inv_data.get("invoiceDate"),
                montant_ht=sub_ht,
                montant_debours=sub_debours,
                montant_tva=sub_tva,
                montant_ttc=sub_ttc,
                fichier_source=file_names[:255],
                payload_recap={**recap, "includeSurestaries": True},
                cree_par=user,
            )
            for it in sub_items:
                LigneFacture.objects.create(
                    facture=fac_sur,
                    numero_ligne=it.get("line_number", 1),
                    code=it.get("code") or "SUR",
                    designation=it.get("name") or "Surestaries",
                    groupe_taxe=it.get("tax_group") or "B",
                    prix_unitaire_ttc=it.get("unit_price_ttc", 0),
                    quantite=it.get("quantity", 1),
                    total_ligne_ttc=it.get("line_total_ttc", 0),
                )


@api_view(["POST"])
@parser_classes([MultiPartParser])
def parse_alis_view(request: Request) -> Response:
    """Upload et consolidation multi-fichiers Excel ALIS."""
    try:
        files = []
        for field_name in request.FILES:
            files.extend(request.FILES.getlist(field_name))

        if not files:
            return Response({"success": False, "message": "Aucun fichier Excel fourni."}, status=400)
        if len(files) > MAX_FILES:
            return Response(
                {"success": False, "message": f"Trop de fichiers (maximum {MAX_FILES})."},
                status=400,
            )

        buffers: list[bytes] = []
        for f in files:
            ext = os.path.splitext(f.name or "")[1].lower()
            if ext not in ALLOWED_EXCEL_EXT:
                return Response(
                    {
                        "success": False,
                        "message": f"Fichier refuse ({f.name}) : seuls les fichiers .xlsx et .xls sont acceptes.",
                    },
                    status=400,
                )
            if f.size is not None and f.size > MAX_FILE_SIZE:
                return Response(
                    {"success": False, "message": f"Fichier trop volumineux ({f.name}) : limite 30 Mo."},
                    status=400,
                )
            buffers.append(f.read())

        result = parse_alis_excel_buffers(buffers)

        # Persistance des dossiers au statut BROUILLON et archivage des fichiers importés
        try:
            from django.core.files.base import ContentFile
            from django.db import transaction
            from apps.invoices.models import Facture, LigneFacture, Client, FichierImporte
            user = request.user if request.user and request.user.is_authenticated else None
            file_names = ", ".join([f.name for f in files if f.name])
            total_invoices = len(result.get("invoices", []))

            # Enregistrement de chaque fichier uploadé dans FichierImporte si l'utilisateur est authentifié
            if user:
                for idx, f in enumerate(files):
                    f_name = f.name or f"classeur_{idx}.xlsx"
                    f_buffer = buffers[idx] if idx < len(buffers) else b""
                    f_imported = FichierImporte(
                        nom_original=f_name,
                        taille_octets=len(f_buffer),
                        uploaded_by=user,
                        nombre_factures=total_invoices,
                    )
                    f_imported.fichier.save(f_name, ContentFile(f_buffer), save=True)

            with transaction.atomic():
                for inv_data in result.get("invoices", []):
                    # Si c'est un dossier COSCO scindé en 2 sous-factures
                    if inv_data.get("isCosco") and inv_data.get("factureAgl") and inv_data.get("factureCosco"):
                        sub_invoices = [
                            (
                                f"{inv_data.get('blNumber')}-AGL",
                                "AGL",
                                inv_data["factureAgl"].get("totalHt", 0),
                                inv_data["factureAgl"].get("totalTva", 0),
                                inv_data["factureAgl"].get("totalDebours", 0),
                                inv_data["factureAgl"].get("totalTtc", 0),
                                inv_data["factureAgl"].get("items", []),
                            ),
                            (
                                f"{inv_data.get('blNumber')}-COSCO",
                                "COSCO",
                                inv_data["factureCosco"].get("totalHt", 0),
                                inv_data["factureCosco"].get("totalTva", 0),
                                inv_data["factureCosco"].get("totalDebours", 0),
                                inv_data["factureCosco"].get("totalTtc", 0),
                                inv_data["factureCosco"].get("items", []),
                            ),
                        ]
                        inv_type = inv_data.get("invoiceType") or "FV"
                        orig_ref = (inv_data.get("originalMecefRef") or "").strip() or None
                        for sub_ref, sub_entity, sub_ht, sub_tva, sub_debours, sub_ttc, sub_items in sub_invoices:
                            if not sub_ref or sub_ttc <= 0:
                                continue
                            existing_sub = Facture.objects.filter(
                                reference_dossier=sub_ref,
                                entity=sub_entity,
                                type_facture=inv_type,
                            ).first()
                            if not existing_sub:
                                fac_sub = Facture.objects.create(
                                    reference_dossier=sub_ref,
                                    entity=sub_entity,
                                    type_facture=inv_type,
                                    code_mecef_origine=orig_ref,
                                    statut=Facture.STATUT_BROUILLON,
                                    client_nom=inv_data.get("clientName") or "CLIENT MARITIME",
                                    client_ifu=inv_data.get("clientIfu"),
                                    client_adresse=inv_data.get("clientAddress"),
                                    nom_navire=inv_data.get("vesselName"),
                                    numero_voyage=inv_data.get("voyage"),
                                    numero_bl=inv_data.get("blNumber"),
                                    date_arrivee=inv_data.get("invoiceDate"),
                                    montant_ht=sub_ht,
                                    montant_debours=sub_debours,
                                    montant_tva=sub_tva,
                                    montant_ttc=sub_ttc,
                                    fichier_source=file_names[:255],
                                    payload_recap=inv_data.get("recap"),
                                    cree_par=user,
                                )
                                for it in sub_items:
                                    LigneFacture.objects.create(
                                        facture=fac_sub,
                                        numero_ligne=it.get("line_number", 1),
                                        code=it.get("code") or "REC",
                                        designation=it.get("name") or "Prestation",
                                        groupe_taxe=it.get("tax_group") or "B",
                                        prix_unitaire_ttc=it.get("unit_price_ttc", 0),
                                        quantite=it.get("quantity", 1),
                                        total_ligne_ttc=it.get("line_total_ttc", 0),
                                    )
                        _create_separate_surestaries_drafts(inv_data, file_names, user, Facture, LigneFacture)
                        continue

                    # Dossier standard non scindé
                    ref = inv_data.get("dossierRef") or inv_data.get("blNumber")
                    if not ref:
                        continue
                    ent = inv_data.get("entity") or "AGL"
                    inv_type = inv_data.get("invoiceType") or "FV"
                    orig_ref = (inv_data.get("originalMecefRef") or "").strip() or None
                    existing = Facture.objects.filter(
                        reference_dossier=ref,
                        entity=ent,
                        type_facture=inv_type,
                    ).first()
                    if not existing:
                        facture = Facture.objects.create(
                            reference_dossier=ref,
                            entity=ent,
                            type_facture=inv_type,
                            code_mecef_origine=orig_ref,
                            statut=Facture.STATUT_BROUILLON,
                            client_nom=inv_data.get("clientName") or "CLIENT MARITIME",
                            client_ifu=inv_data.get("clientIfu"),
                            client_adresse=inv_data.get("clientAddress"),
                            nom_navire=inv_data.get("vesselName"),
                            numero_voyage=inv_data.get("voyage"),
                            numero_bl=inv_data.get("blNumber"),
                            date_arrivee=inv_data.get("invoiceDate"),
                            montant_ht=inv_data.get("totalHt", 0),
                            montant_debours=inv_data.get("totalDebours", 0),
                            montant_tva=inv_data.get("totalTva", 0),
                            montant_ttc=inv_data.get("totalTtc", 0),
                            fichier_source=file_names[:255],
                            payload_recap=inv_data.get("recap"),
                            cree_par=user,
                        )
                        for it in inv_data.get("items", []):
                            LigneFacture.objects.create(
                                facture=facture,
                                numero_ligne=it.get("line_number", 1),
                                code=it.get("code") or "REC",
                                designation=it.get("name") or "Prestation",
                                groupe_taxe=it.get("tax_group") or "B",
                                prix_unitaire_ttc=it.get("unit_price_ttc", 0),
                                quantite=it.get("quantity", 1),
                                total_ligne_ttc=it.get("line_total_ttc", 0),
                            )
                    _create_separate_surestaries_drafts(inv_data, file_names, user, Facture, LigneFacture)
        except Exception:
            logger.exception("Erreur lors de la persistance des brouillons ALIS en base")

        # Enregistrement dans l'historique des imports d'audit (Section 2.2.3)
        try:
            from apps.core.models import AuditLog
            file_names = ", ".join([f.name for f in files if f.name])
            total_invoices = len(result.get("invoices", []))
            user = request.user if request.user and request.user.is_authenticated else None
            AuditLog.objects.create(
                utilisateur=user,
                action="IMPORT_EXCEL",
                ip_address=request.META.get("REMOTE_ADDR"),
                dossier_ref=file_names[:128],
                statut_http=200,
                message=f"Import de {len(files)} classeur(s) Excel ({file_names}). {total_invoices} facture(s) extraite(s) avec succès.",
                payload_envoye={"fichiers": [f.name for f in files], "taille_totale": sum(len(b) for b in buffers)},
                reponse_recue={"total_invoices": total_invoices, "total_rows": result.get("totalRowsAnalyzed", 0)}
            )
        except Exception:
            pass

        return Response(result)
    except Exception as exc:
        return Response({"success": False, "message": str(exc)}, status=500)


@api_view(["POST"])
@parser_classes([JSONParser, MultiPartParser])
def recap_download_view(request: Request) -> HttpResponse:
    """Genere et telecharge le classeur Excel RECAP prerempli (supporte JSON complet ou MultiPart)."""
    try:
        invoice = request.data
        has_data = isinstance(invoice, dict) and bool(invoice.get("recap") or invoice.get("items"))
        if not has_data:
            files = []
            for field_name in request.FILES:
                files.extend(request.FILES.getlist(field_name))
            if len(files) > MAX_FILES:
                return Response({"success": False, "message": f"Trop de fichiers (max {MAX_FILES})."}, status=400)
            if files:
                buffers = []
                for f in files:
                    ext = os.path.splitext(f.name or "")[1].lower()
                    if ext not in ALLOWED_EXCEL_EXT:
                        return Response({"success": False, "message": f"Extension non autorisee : {ext}"}, status=400)
                    if f.size and f.size > MAX_FILE_SIZE:
                        return Response({"success": False, "message": "Fichier trop volumineux (max 30 Mo)."}, status=400)
                    buffers.append(f.read())
                parsed = parse_alis_excel_buffers(buffers)
                invoices = parsed.get("invoices") or parsed.get("dossiers") or []
                if invoices:
                    invoice = invoices[0]

        if not isinstance(invoice, dict) or (not invoice.get("recap") and not invoice.get("items")):
            return Response({"success": False, "message": "Donnees de facture ou recap manquantes."}, status=400)

        xlsx_bytes = generate_recap_excel_buffer(invoice)
        raw_bl = str(invoice.get("blNumber") or invoice.get("dossierRef") or "RECAP").strip()
        safe_bl = re.sub(r'[/\\?%*:|"<>]', "_", raw_bl)
        filename = f"{safe_bl}.xlsx"
        encoded = quote(filename)

        resp = HttpResponse(
            xlsx_bytes,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = f'attachment; filename="{encoded}"; filename*=UTF-8\'\'{encoded}'
        return resp
    except Exception:
        logger.exception("Erreur generation RECAP Excel")
        return Response({"success": False, "message": "Erreur interne lors de la generation du classeur RECAP."}, status=500)
