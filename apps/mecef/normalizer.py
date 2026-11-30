"""Validation fiscale, machine a etats 2-phases e-MECeF et annulation par avoir."""
from __future__ import annotations

import math
import re
from typing import Any

from django.db import transaction

from apps.core.entities import EntityConfig, get_entity_config, resolve_entity
from apps.core.models import AuditLog
from apps.invoices.models import Facture, LigneFacture, NormalisationFiscale
from apps.mecef import client as dgi_client

VALID_TYPES = ("FV", "FA", "EV", "EA")
VALID_TAX_GROUPS = ("A", "B", "C", "D", "E", "F")
VALID_PAYMENT_TYPES = ("ESPECES", "VIREMENT", "CHEQUES", "MOBILEMONEY", "CARTEBANCAIRE", "CREDIT", "AUTRE")
MAX_PENDING_CANCEL = 100


def _str(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _round_std(value: Any) -> int:
    num = float(value)
    if num >= 0:
        return int(math.floor(num + 0.5))
    return int(-math.floor(abs(num) + 0.5))


def _resolve_db_facture(
    dossier_ref: str,
    canonical_entity: str,
    invoice_type: str | None = None,
) -> Facture | None:
    """Resolution deterministe sans collision -AGL/-SUR-AGL ni fuite cross-entite."""
    qs = Facture.objects.filter(entity=canonical_entity).prefetch_related("lignes")
    if invoice_type:
        qs_typed = qs.filter(type_facture=invoice_type)
    else:
        qs_typed = qs

    # 1. Correspondance exacte sur reference_dossier + entite
    hit = qs_typed.filter(reference_dossier=dossier_ref).first()
    if hit:
        return hit

    # 2. Si le BL nu est fourni (ex. "COSU999888777" avec entity="COSCO"), chercher la sous-facture explicite
    if not dossier_ref.upper().endswith(("-AGL", "-COSCO", "-SUR", "-SUR-AGL", "-SUR-COSCO", "-AVOIR")):
        expected_suffix = "-COSCO" if canonical_entity == "COSCO" else "-AGL"
        hit = qs_typed.filter(reference_dossier=f"{dossier_ref}{expected_suffix}").first()
        if hit:
            return hit

    # 3. En dernier recours, correspondance exacte sur numero_bl + entite en excluant les surestaries
    #    sauf si la reference demandee contient explicitement -SUR
    bl_qs = qs_typed.filter(numero_bl=dossier_ref)
    if "-SUR" not in dossier_ref.upper():
        bl_qs = bl_qs.exclude(reference_dossier__icontains="-SUR")
    return bl_qs.first()


def resolve_config_or_error(entity: str | None) -> tuple[EntityConfig | None, tuple[int, dict[str, Any]] | None]:
    """Resout l'entite de facon stricte et verifie la presence du token et de l'IFU."""
    canonical = resolve_entity(entity)
    if not canonical:
        return None, (
            400,
            {"success": False, "message": f'Entite emettrice inconnue : "{_str(entity)}".'},
        )
    cfg = get_entity_config(canonical)
    if not cfg.token:
        return None, (
            500,
            {"success": False, "message": f"Jeton API DGI manquant pour {cfg.entity}."},
        )
    if not cfg.ifu:
        return None, (
            500,
            {"success": False, "message": f"IFU emetteur non configure pour {cfg.entity}."},
        )
    return cfg, None


def validate_normalization_input(body: dict[str, Any] | None) -> tuple[dict[str, Any] | None, tuple[int, dict[str, Any]] | None]:
    """Valide et normalise le payload JSON entrant."""
    payload = dict(body) if isinstance(body, dict) else {}

    def bad(message: str) -> tuple[None, tuple[int, dict[str, Any]]]:
        return None, (400, {"success": False, "message": message})

    raw_entity = payload.get("entity")
    entity_input = "AGL" if raw_entity in (None, "") else raw_entity
    canonical_entity = resolve_entity(str(entity_input))
    if not canonical_entity:
        return bad(f'Entite emettrice inconnue : "{_str(entity_input)}".')

    dossier_ref = _str(payload.get("dossier_ref"))
    explicit_type = _str(payload.get("invoice_type")).upper()
    if not dossier_ref:
        return bad("Le numero de dossier / facture interne est obligatoire.")

    client_obj = payload.get("client") if isinstance(payload.get("client"), dict) else {}
    items = payload.get("items")

    # Resoudre db_facture des que la reference existe en base (meme si client/items fournis pour eviter doublons scindes)
    db_facture = _resolve_db_facture(dossier_ref, canonical_entity, explicit_type or None)
    if db_facture and not dossier_ref.upper().endswith(("-AGL", "-COSCO", "-SUR", "-SUR-AGL", "-SUR-COSCO", "-AVOIR")):
        if db_facture.reference_dossier.upper().endswith(("-AGL", "-COSCO", "-SUR", "-SUR-AGL", "-SUR-COSCO")):
            dossier_ref = db_facture.reference_dossier

    invoice_type = explicit_type or (db_facture.type_facture if db_facture else "FV")

    if db_facture:
        if not client_obj.get("name"):
            client_obj = {
                "name": db_facture.client_nom,
                "ifu": db_facture.client_ifu or "",
                "address": db_facture.client_adresse or "",
                "contact": db_facture.client_contact or "",
            }
        if not isinstance(items, list) or len(items) == 0:
            items = [
                {
                    "code": l.code or f"ART-{l.numero_ligne}",
                    "name": l.designation,
                    "tax_group": l.groupe_taxe,
                    "unit_price_ttc": l.prix_unitaire_ttc,
                    "quantity": l.quantite,
                    "tax_specific": l.taxe_specifique or 0,
                }
                for l in db_facture.lignes.all()
            ]
        if not payload.get("vessel_name") and db_facture.nom_navire:
            payload["vessel_name"] = db_facture.nom_navire
        if not payload.get("voyage") and db_facture.numero_voyage:
            payload["voyage"] = db_facture.numero_voyage
        if not payload.get("arrival_date") and db_facture.date_arrivee:
            payload["arrival_date"] = str(db_facture.date_arrivee)
        if not payload.get("bl_number") and db_facture.numero_bl:
            payload["bl_number"] = db_facture.numero_bl
        if not payload.get("original_mecef_code") and db_facture.code_mecef_origine:
            payload["original_mecef_code"] = db_facture.code_mecef_origine
        if not payload.get("aib_type") and db_facture.aib_type:
            payload["aib_type"] = db_facture.aib_type
        if not payload.get("payment_type") and db_facture.mode_paiement:
            payload["payment_type"] = db_facture.mode_paiement

    if invoice_type not in VALID_TYPES:
        return bad(f"Type de facture invalide: {invoice_type}")
    client_name = _str(client_obj.get("name"))
    client_ifu = _str(client_obj.get("ifu"))
    client_address = _str(client_obj.get("address"))
    client_contact = _str(client_obj.get("contact"))

    if not client_name:
        return bad("La raison sociale / nom du client est obligatoire.")
    if client_ifu and not re.fullmatch(r"\d{13}", client_ifu):
        return bad("L IFU du client doit comporter exactement 13 chiffres (ou rester vide).")

    original_mecef = re.sub(r"[^A-Za-z0-9]", "", _str(payload.get("original_mecef_code"))).upper()
    if invoice_type in ("FA", "EA") and len(original_mecef) != 24:
        return bad(
            f"Pour une facture d avoir ({invoice_type}), le Code MECeF de la facture originale "
            f"est obligatoire et doit comporter exactement 24 caracteres (actuellement: {len(original_mecef)})."
        )

    raw_aib = payload.get("aib_type")
    aib_type = raw_aib if raw_aib in ("A", "B") else None

    payment_type = (_str(payload.get("payment_type")) or "ESPECES").upper()
    if payment_type not in VALID_PAYMENT_TYPES:
        return bad(f"Mode de paiement DGI invalide: {payment_type}")

    if not isinstance(items, list) or len(items) == 0:
        return bad("La facture doit contenir au moins un article.")

    validated_items: list[dict[str, Any]] = []
    computed_total_ttc = 0
    taxable_b_ttc = 0
    aib_base_ht = 0

    for idx, raw_item in enumerate(items):
        it = raw_item if isinstance(raw_item, dict) else {}
        name = _str(it.get("name"))
        try:
            raw_price = float(it.get("unit_price_ttc") or 0)
            if not math.isfinite(raw_price):
                return bad(f'Le prix unitaire TTC de la ligne "{name or idx + 1}" est invalide.')
            price = _round_std(raw_price)
        except (TypeError, ValueError, OverflowError):
            price = 0

        raw_qty = it.get("quantity")
        try:
            quantity = 1.0 if raw_qty in (None, "") else float(raw_qty)
        except (TypeError, ValueError):
            quantity = float("nan")

        tax_group = (_str(it.get("tax_group")) or "B").upper()
        try:
            raw_ts = float(it.get("tax_specific") or 0)
            if not math.isfinite(raw_ts):
                return bad(f'La taxe specifique de la ligne "{name or idx + 1}" est invalide.')
            tax_specific = _round_std(raw_ts)
        except (TypeError, ValueError, OverflowError):
            tax_specific = -1

        if not name:
            return bad(f"Le libelle de la ligne #{idx + 1} est obligatoire.")
        if price <= 0:
            return bad(f'Le prix unitaire TTC de la ligne "{name}" doit etre > 0.')
        if not math.isfinite(quantity) or quantity <= 0:
            return bad(f'La quantite de la ligne "{name}" doit etre un nombre > 0.')
        if tax_specific < 0:
            return bad(f'La taxe specifique de la ligne "{name}" est invalide.')
        if tax_group not in VALID_TAX_GROUPS:
            return bad(f'Groupe fiscal invalide ({tax_group}) sur "{name}".')

        line_total = _round_std(price * quantity) + _round_std(tax_specific * quantity)
        computed_total_ttc += line_total
        if tax_group == "B":
            taxable_b_ttc += _round_std(price * quantity)
        elif tax_group in ("A", "C", "E"):
            aib_base_ht += _round_std(price * quantity)
        elif tax_group == "D":
            aib_base_ht += _round_std((price * quantity) / 1.18)

        validated_items.append(
            {
                "line_number": idx + 1,
                "code": _str(it.get("code")) or f"ART-0{idx + 1}",
                "name": name,
                "tax_group": tax_group,
                "unit_price_ttc": price,
                "quantity": quantity,
                "tax_specific": tax_specific,
                "line_total_ttc": line_total,
            }
        )

    if taxable_b_ttc > 0:
        aib_base_ht += _round_std(taxable_b_ttc / 1.18)
    estimated_aib = 0
    if aib_type == "A":
        estimated_aib = _round_std(aib_base_ht * 0.01)
    elif aib_type == "B":
        estimated_aib = _round_std(aib_base_ht * 0.05)

    raw_operator = payload.get("operator")
    if isinstance(raw_operator, dict):
        op_id = _str(raw_operator.get("id")) or "OP-01"
        op_name = _str(raw_operator.get("name")) or f"SFE en ligne ({canonical_entity})"
        operator_dict = {"id": op_id, "name": op_name}
    elif isinstance(raw_operator, str) and raw_operator.strip():
        operator_dict = {"id": "OP-01", "name": raw_operator.strip()}
    else:
        operator_dict = {"id": "OP-01", "name": f"SFE en ligne ({canonical_entity})"}

    return (
        {
            "entity": canonical_entity,
            "dossier_ref": dossier_ref,
            "invoice_type": invoice_type,
            "original_mecef": original_mecef,
            "client_name": client_name,
            "client_ifu": client_ifu,
            "client_address": client_address,
            "client_contact": client_contact,
            "operator": operator_dict,
            "vessel_name": _str(payload.get("vessel_name")),
            "arrival_date": _str(payload.get("arrival_date")),
            "bl_number": _str(payload.get("bl_number")),
            "voyage": _str(payload.get("voyage")),
            "custom_message": _str(payload.get("custom_message")),
            "aib_type": aib_type,
            "payment_type": payment_type,
            "items": validated_items,
            "computed_total_ttc": computed_total_ttc + estimated_aib,
            "estimated_aib": estimated_aib,
        },
        None,
    )


def save_pending_invoice(validated: dict[str, Any], cfg: EntityConfig, uid: str) -> int:
    """Persiste la trace EN_ATTENTE + dgi_uid avant la confirmation DGI (Transaction 1)."""
    with transaction.atomic():
        facture, _created = Facture.objects.update_or_create(
            entity=validated["entity"],
            reference_dossier=validated["dossier_ref"],
            type_facture=validated["invoice_type"],
            defaults={
                "code_mecef_origine": validated["original_mecef"] or None,
                "client_ifu": validated["client_ifu"] or None,
                "client_nom": validated["client_name"],
                "client_adresse": validated["client_address"] or "Cotonou, Benin",
                "client_contact": validated["client_contact"] or None,
                "nom_navire": validated["vessel_name"] or None,
                "date_arrivee": validated["arrival_date"] or None,
                "numero_bl": validated["bl_number"] or None,
                "numero_voyage": validated["voyage"] or None,
                "taux_aib": 1 if validated["aib_type"] == "A" else (5 if validated["aib_type"] == "B" else 0),
                "mode_paiement": validated["payment_type"],
                "montant_ttc": validated["computed_total_ttc"],
                "statut": Facture.STATUT_EN_ATTENTE,
            },
        )
        LigneFacture.objects.filter(facture=facture).delete()
        LigneFacture.objects.bulk_create(
            [
                LigneFacture(
                    facture=facture,
                    numero_ligne=it["line_number"],
                    code=it["code"],
                    designation=it["name"],
                    groupe_taxe=it["tax_group"],
                    prix_unitaire_ttc=it["unit_price_ttc"],
                    quantite=it["quantity"],
                    taxe_specifique=it.get("tax_specific", 0),
                    total_ligne_ttc=it["line_total_ttc"],
                )
                for it in validated["items"]
            ]
        )
        NormalisationFiscale.objects.update_or_create(
            facture=facture,
            defaults={
                "dgi_uid": uid,
                "nim": "",
                "code_mecef": f"PENDING-{uid}",
                "counters": "",
                "date_time": "",
                "qr_code": "",
            },
        )
        return int(facture.pk)


def mark_invoice_normalized(
    facture_id: int,
    post_data: dict[str, Any],
    sec_data: dict[str, Any],
    fallback_total: int,
    dgi_payload: dict[str, Any] | None = None,
    user: Any = None,
    ip_address: str | None = None,
) -> None:
    """Enregistre les compteurs fiscaux complets (A/B/C/D/E/F/AIB/TS), le certificat DGI et l'AuditLog."""
    with transaction.atomic():
        facture = Facture.objects.select_for_update().get(pk=facture_id)
        hab = int(post_data.get("hab") or 0)
        had = int(post_data.get("had") or 0)
        vab = int(post_data.get("vab") or 0)
        vad = int(post_data.get("vad") or 0)
        taa = int(post_data.get("taa") or 0)
        tac = int(post_data.get("tac") or 0)
        tae = int(post_data.get("tae") or 0)
        taf = int(post_data.get("taf") or 0)
        aib = int(post_data.get("aib") or 0)

        facture.montant_ht = hab + had
        facture.montant_tva = vab + vad
        facture.montant_debours = taa + tac + tae + taf
        facture.montant_aib = aib
        facture.montant_ttc = int(post_data.get("total") or fallback_total)
        facture.statut = Facture.STATUT_NORMALISE
        facture.motif_rejet = None
        facture.save()

        stored_payload = dict(post_data)
        if dgi_payload:
            stored_payload["request"] = dgi_payload

        NormalisationFiscale.objects.update_or_create(
            facture=facture,
            defaults={
                "dgi_uid": sec_data.get("uid") or post_data.get("uid") or "N/A",
                "nim": sec_data.get("nim") or "",
                "code_mecef": sec_data.get("codeMECeFDGI") or "",
                "counters": sec_data.get("counters") or "",
                "date_time": sec_data.get("dateTime") or "",
                "qr_code": sec_data.get("qrCode") or "",
                "payload_demande": stored_payload,
                "reponse_confirmee": sec_data,
            },
        )

        AuditLog.objects.create(
            utilisateur=user if (user and getattr(user, "is_authenticated", False)) else None,
            ip_address=ip_address,
            action="DGI_SUCCESS",
            dossier_ref=facture.reference_dossier,
            statut_http=200,
            message=f"Facture normalisee avec succes. Code MECeF: {sec_data.get('codeMECeFDGI')}",
            payload_envoye=dgi_payload,
            reponse_recue=sec_data,
        )


def perform_normalization(
    body: dict[str, Any] | None,
    user: Any = None,
    ip_address: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """Orchestre la normalisation fiscale en 2 phases avec idempotence, verrou anti-TOCTOU et anti-orphelin."""
    validated, error = validate_normalization_input(body)
    if error is not None or validated is None:
        return error  # type: ignore[return-value]

    cfg, cfg_err = resolve_config_or_error(validated["entity"])
    if cfg_err is not None or cfg is None:
        return cfg_err  # type: ignore[return-value]

    pending_uid_to_cancel: str | None = None
    locked_facture_id: int | None = None
    previous_status: str | None = None

    with transaction.atomic():
        existing = (
            Facture.objects.select_for_update()
            .filter(
                entity=validated["entity"],
                reference_dossier=validated["dossier_ref"],
                type_facture=validated["invoice_type"],
            )
            .first()
        )
        if existing and existing.status == "NORMALISE":
            inv_obj = Facture.objects.with_items().get(pk=existing.pk)
            return (
                200,
                {
                    "success": True,
                    "already_normalized": True,
                    "message": f"Facture deja normalisee (Code MECeF: {existing.code_mecef}). Certificat restitue.",
                    "data": inv_obj.to_dict(include_items=True),
                },
            )

        if existing and existing.status in ("ANNULEE", Facture.STATUT_AVOIR_ANNULE):
            return (
                409,
                {
                    "success": False,
                    "message": (
                        f"La facture {validated['dossier_ref']} ({validated['invoice_type']}) a ete annulee par avoir. "
                        "Utilisez une nouvelle reference de dossier pour la reemettre."
                    ),
                },
            )

        if existing and existing.status == Facture.STATUT_EN_ATTENTE:
            if existing.dgi_uid:
                pending_uid_to_cancel = existing.dgi_uid
            else:
                return (
                    409,
                    {
                        "success": False,
                        "message": f"Normalisation deja en cours pour {validated['dossier_ref']}. Patientez quelques secondes.",
                    },
                )

        if existing:
            previous_status = existing.statut
            existing.statut = Facture.STATUT_EN_ATTENTE
            existing.save(update_fields=["statut", "updated_at"])
            locked_facture_id = existing.pk

    def _release_lock_to(new_status: str, motif: str | None = None) -> None:
        if locked_facture_id:
            upd: dict[str, Any] = {"statut": new_status}
            if motif is not None:
                upd["motif_rejet"] = motif
            Facture.objects.filter(pk=locked_facture_id).update(**upd)

    if pending_uid_to_cancel:
        cancelled = dgi_client.dgi_cancel_pending(cfg, pending_uid_to_cancel)
        if not cancelled:
            return (
                409,
                {
                    "success": False,
                    "message": (
                        f"Une requete DGI anterieure (uid {pending_uid_to_cancel}) est dans un etat incertain "
                        f"pour {validated['dossier_ref']}. Verifiez son statut sur la plateforme e-MECeF avant toute reemission."
                    ),
                },
            )

    dgi_items = []
    for it in validated["items"]:
        item_payload: dict[str, Any] = {
            "code": it["code"],
            "name": it["name"],
            "price": it["unit_price_ttc"],
            "quantity": it["quantity"],
            "taxGroup": it["tax_group"],
        }
        if it["tax_specific"] > 0:
            item_payload["taxSpecific"] = it["tax_specific"]
        dgi_items.append(item_payload)

    dgi_payload: dict[str, Any] = {
        "ifu": cfg.ifu,
        "type": validated["invoice_type"],
        "items": dgi_items,
        "client": {
            "ifu": validated["client_ifu"] or None,
            "name": validated["client_name"],
            "address": validated["client_address"] or "Cotonou, Benin",
            "contact": validated["client_contact"] or None,
        },
        "operator": validated.get("operator") or {"id": "OP-01", "name": f"SFE en ligne ({validated['entity']})"},
        "payment": [{"name": validated["payment_type"], "amount": validated["computed_total_ttc"]}],
    }
    if validated["aib_type"]:
        dgi_payload["aib"] = validated["aib_type"]
    if validated["invoice_type"] in ("FA", "EA"):
        dgi_payload["reference"] = validated["original_mecef"]

    # Etape 1 DGI : soumission hors transaction DB longue
    try:
        post_res = dgi_client.dgi_post_invoice(cfg, dgi_payload)
    except Exception as exc:
        _release_lock_to(previous_status or Facture.STATUT_BROUILLON)
        return 502, {"success": False, "message": f"Passerelle DGI injoignable: {exc}"}

    if not post_res.ok:
        _release_lock_to(previous_status or Facture.STATUT_BROUILLON)
        if post_res.status_code in (401, 403):
            try:
                from apps.core.notifications import send_system_alert
                send_system_alert(
                    "Expiration ou Révocation du Bearer Token e-MECeF",
                    f"La requête vers l'API DGI a été rejetée avec le code HTTP {post_res.status_code}.\n"
                    f"Veuillez renouveler d'urgence le jeton Bearer sur l'interface d'administration.\n"
                    f"Détail : {post_res.text}",
                )
            except Exception:
                pass
        return 502, {"success": False, "message": f"Rejet DGI ({post_res.status_code}): {post_res.text}"}

    post_data = post_res.data or {}
    if post_data.get("errorCode") or not post_data.get("uid"):
        err_msg = f"Rejet metier DGI (Code {post_data.get('errorCode')}): {post_data.get('errorDesc') or post_res.text}"
        _release_lock_to(Facture.STATUT_REJETE, err_msg)
        AuditLog.objects.create(
            utilisateur=user if (user and getattr(user, "is_authenticated", False)) else None,
            ip_address=ip_address,
            action="DGI_REJECT",
            dossier_ref=validated["dossier_ref"],
            statut_http=400,
            message=err_msg,
            payload_envoye=dgi_payload,
            reponse_recue=post_data,
        )
        return 400, {"success": False, "message": err_msg}

    uid = str(post_data["uid"])
    # Transaction courte 1 : tracer EN_ATTENTE + uid avant toute confirmation
    saved_id = save_pending_invoice(validated, cfg, uid)

    # Etape 2 DGI : confirmation hors transaction DB
    try:
        confirm_res = dgi_client.dgi_confirm_invoice(cfg, uid)
    except Exception as net_err:
        return (
            502,
            {
                "success": False,
                "message": (
                    f"Confirmation DGI injoignable ({net_err}). La facture reste EN ATTENTE "
                    f"(uid {uid}) ; relancez la normalisation pour regulariser."
                ),
            },
        )

    sec_data = confirm_res.data or {}
    confirm_error: tuple[int, str] | None = None
    if not confirm_res.ok:
        confirm_error = (502, f"Echec confirmation DGI: {confirm_res.text}")
    elif sec_data.get("errorCode") or not sec_data.get("codeMECeFDGI"):
        confirm_error = (
            400,
            f"Rejet DGI final (Code {sec_data.get('errorCode')}): {sec_data.get('errorDesc') or confirm_res.text}",
        )

    if confirm_error is not None:
        err_status, err_msg = confirm_error
        cancelled = dgi_client.dgi_cancel_pending(cfg, uid)
        # Ne passer en REJETE que si l'annulation DGI a reussi ; sinon garder EN_ATTENTE pour eviter tout uid orphelin
        Facture.objects.filter(pk=saved_id).update(
            statut=Facture.STATUT_REJETE if cancelled else Facture.STATUT_EN_ATTENTE,
            motif_rejet=err_msg,
        )
        AuditLog.objects.create(
            utilisateur=user if (user and getattr(user, "is_authenticated", False)) else None,
            ip_address=ip_address,
            action="DGI_REJECT",
            dossier_ref=validated["dossier_ref"],
            statut_http=err_status,
            message=err_msg,
            payload_envoye=dgi_payload,
            reponse_recue=sec_data,
        )
        suffix = (
            "(requete DGI annulee automatiquement)"
            if cancelled
            else f"(requete DGI uid {uid} toujours EN ATTENTE)"
        )
        return err_status, {"success": False, "message": f"{err_msg} {suffix}"}

    # Transaction courte 2 : passer en NORMALISE avec les elements de securite DGI
    mark_invoice_normalized(
        saved_id,
        post_data,
        sec_data,
        validated["computed_total_ttc"],
        dgi_payload=dgi_payload,
        user=user,
        ip_address=ip_address,
    )
    normalized_inv = Facture.objects.with_items().get(pk=saved_id)
    return (
        200,
        {
            "success": True,
            "already_normalized": False,
            "message": "Facture normalisee avec succes par la DGI.",
            "data": normalized_inv.to_dict(include_items=True),
        },
    )


def cancel_invoice_by_avoir(
    invoice_id: int,
    user: Any = None,
    ip_address: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """Annule une facture normalisee via emission automatique d'une facture d'avoir FA/EA."""
    with transaction.atomic():
        original = Facture.objects.select_for_update().with_items().filter(pk=invoice_id).first()
        if not original:
            return 404, {"success": False, "message": "Facture originale introuvable."}
        if original.statut in ("ANNULEE", Facture.STATUT_AVOIR_ANNULE):
            return 400, {"success": False, "message": "Cette facture est deja annulee par un avoir."}
        if original.invoice_type not in ("FV", "EV"):
            return 400, {"success": False, "message": "Seule une facture de vente (FV / EV) peut etre annulee par un avoir."}
        if original.statut != Facture.STATUT_NORMALISE or not original.code_mecef:
            return 400, {"success": False, "message": "La facture originale ne possede pas de Code MECeF valide."}

        avoir_type = "EA" if original.invoice_type == "EV" else "FA"
        orig_dict = original.to_dict(include_items=True)
        avoir_ref = f"{original.reference_dossier[:120]}-AVOIR"

    operator_payload = None
    if user and getattr(user, "is_authenticated", False):
        operator_payload = {"id": f"OP-{user.id:02d}", "name": user.get_full_name() or user.email}

    payload: dict[str, Any] = {
        "entity": original.entity,
        "dossier_ref": avoir_ref,
        "invoice_type": avoir_type,
        "original_mecef_code": original.code_mecef,
        "client": {
            "ifu": original.client_ifu,
            "name": original.client_name,
            "address": original.client_address,
            "contact": original.client_contact,
        },
        "vessel_name": original.vessel_name,
        "arrival_date": original.arrival_date,
        "bl_number": original.bl_number,
        "voyage": original.voyage,
        "custom_message": original.custom_message,
        "aib_type": original.aib_type,
        "payment_type": original.payment_type or "ESPECES",
        "items": [
            {
                "code": it["code"],
                "name": it["name"],
                "tax_group": it["tax_group"],
                "unit_price_ttc": it["unit_price_ttc"],
                "quantity": it["quantity"],
                "tax_specific": it.get("tax_specific", 0),
            }
            for it in orig_dict["items"]
        ],
    }
    if operator_payload:
        payload["operator"] = operator_payload

    status_code, body = perform_normalization(payload, user=user, ip_address=ip_address)

    if status_code == 200 and body.get("success") and (body.get("data") or {}).get("code_mecef"):
        Facture.objects.filter(pk=original.pk).update(statut=Facture.STATUT_AVOIR_ANNULE)
        AuditLog.objects.create(
            utilisateur=user if (user and getattr(user, "is_authenticated", False)) else None,
            ip_address=ip_address,
            action="CREATE_AVOIR",
            dossier_ref=avoir_ref,
            statut_http=200,
            message=f"Facture {original.reference_dossier} annulee par avoir {avoir_ref}.",
        )

    return status_code, body
