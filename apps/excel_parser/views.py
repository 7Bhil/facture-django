"""Endpoints REST pour le parsing Excel ALIS et l'export RECAP."""
from __future__ import annotations

import os
import re
from urllib.parse import quote

from django.http import HttpResponse
from rest_framework.decorators import api_view, parser_classes
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response

from apps.excel_parser.parser import parse_alis_excel_buffers
from apps.excel_parser.recap_generator import generate_recap_excel_buffer

ALLOWED_EXCEL_EXT = {".xlsx", ".xls"}
MAX_FILES = 20
MAX_FILE_SIZE = 30 * 1024 * 1024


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
        if not isinstance(invoice, dict) or not invoice.get("recap"):
            # Si des fichiers bruts ont été envoyés en multipart (FormData)
            files = []
            for field_name in request.FILES:
                files.extend(request.FILES.getlist(field_name))
            if files:
                buffers = [f.read() for f in files]
                parsed = parse_alis_excel_buffers(buffers)
                invoices = parsed.get("invoices") or parsed.get("dossiers") or []
                if invoices:
                    invoice = invoices[0]

        if not isinstance(invoice, dict) or not invoice.get("recap"):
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
    except Exception as exc:
        return Response({"success": False, "message": str(exc)}, status=500)
