"""Modeles de persistance reproduisant exactement le schema valide factures_v2."""
from __future__ import annotations

from typing import Any

from django.db import models


class FactureQuerySet(models.QuerySet["Facture"]):
    """QuerySet dedie prevenant les requetes N+1 sur les lignes de factures."""

    def with_items(self) -> FactureQuerySet:
        """Precharge en une requete les lignes de chaque facture."""
        return self.prefetch_related("items")


class Facture(models.Model):
    """Facture normalisee ou en attente de confirmation e-MECeF DGI."""

    INVOICE_TYPE_CHOICES = [
        ("FV", "Facture de Vente"),
        ("FA", "Facture d'Avoir"),
        ("EV", "Facture d'Exportation"),
        ("EA", "Avoir d'Exportation"),
    ]
    STATUS_CHOICES = [
        ("EN_ATTENTE", "En attente"),
        ("NORMALISE", "Normalise"),
        ("ANNULEE", "Annulee"),
    ]

    entity = models.CharField(max_length=20)
    dossier_ref = models.CharField(max_length=128)
    invoice_type = models.CharField(max_length=2, choices=INVOICE_TYPE_CHOICES, default="FV")
    original_mecef_code = models.CharField(max_length=64, blank=True, null=True)

    client_ifu = models.CharField(max_length=13, blank=True, null=True)
    client_name = models.CharField(max_length=255)
    client_address = models.TextField(blank=True, null=True)
    client_contact = models.CharField(max_length=128, blank=True, null=True)

    vessel_name = models.CharField(max_length=255, blank=True, null=True)
    arrival_date = models.CharField(max_length=64, blank=True, null=True)
    bl_number = models.CharField(max_length=128, blank=True, null=True)
    voyage = models.CharField(max_length=128, blank=True, null=True)
    custom_message = models.TextField(blank=True, null=True)

    aib_type = models.CharField(max_length=1, blank=True, null=True)
    payment_type = models.CharField(max_length=32, default="ESPECES")

    taa = models.BigIntegerField(default=0)
    tab = models.BigIntegerField(default=0)
    tac = models.BigIntegerField(default=0)
    tad = models.BigIntegerField(default=0)
    tae = models.BigIntegerField(default=0)
    taf = models.BigIntegerField(default=0)
    hab = models.BigIntegerField(default=0)
    had = models.BigIntegerField(default=0)
    vab = models.BigIntegerField(default=0)
    vad = models.BigIntegerField(default=0)
    aib_amount = models.BigIntegerField(default=0)
    ts_amount = models.BigIntegerField(default=0)
    total_ttc = models.BigIntegerField(default=0)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="NORMALISE")
    dgi_uid = models.CharField(max_length=128, blank=True, null=True)
    nim = models.CharField(max_length=64, blank=True, null=True)
    code_mecef = models.CharField(max_length=64, blank=True, null=True)
    counters = models.CharField(max_length=64, blank=True, null=True)
    date_time = models.CharField(max_length=64, blank=True, null=True)
    qr_code = models.TextField(blank=True, null=True)

    emitter_ifu = models.CharField(max_length=32, blank=True, null=True)
    emitter_address = models.TextField(blank=True, null=True)
    emitter_contact = models.CharField(max_length=255, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = FactureQuerySet.as_manager()

    class Meta:
        db_table = "factures_v2"
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["entity", "dossier_ref", "invoice_type"],
                name="uniq_entity_dossier_type",
            )
        ]

    def to_dict(self, include_items: bool = True) -> dict[str, Any]:
        """Serialise la facture au format JSON exact attendu par le client React."""
        data: dict[str, Any] = {
            "id": self.id,
            "entity": self.entity,
            "dossier_ref": self.dossier_ref,
            "invoice_type": self.invoice_type,
            "original_mecef_code": self.original_mecef_code,
            "client_ifu": self.client_ifu,
            "client_name": self.client_name,
            "client_address": self.client_address,
            "client_contact": self.client_contact,
            "vessel_name": self.vessel_name,
            "arrival_date": self.arrival_date,
            "bl_number": self.bl_number,
            "voyage": self.voyage,
            "custom_message": self.custom_message,
            "aib_type": self.aib_type,
            "payment_type": self.payment_type,
            "taa": self.taa,
            "tab": self.tab,
            "tac": self.tac,
            "tad": self.tad,
            "tae": self.tae,
            "taf": self.taf,
            "hab": self.hab,
            "had": self.had,
            "vab": self.vab,
            "vad": self.vad,
            "aib_amount": self.aib_amount,
            "ts_amount": self.ts_amount,
            "total_ttc": self.total_ttc,
            "status": self.status,
            "dgi_uid": self.dgi_uid,
            "nim": self.nim,
            "code_mecef": self.code_mecef,
            "counters": self.counters,
            "date_time": self.date_time,
            "qr_code": self.qr_code,
            "emitter_ifu": self.emitter_ifu,
            "emitter_address": self.emitter_address,
            "emitter_contact": self.emitter_contact,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if include_items:
            data["items"] = [it.to_dict() for it in self.items.all()]
        return data


class FactureItem(models.Model):
    """Ligne unitaire d'une facture."""

    facture = models.ForeignKey(Facture, related_name="items", on_delete=models.CASCADE)
    line_number = models.IntegerField()
    code = models.CharField(max_length=64, blank=True, null=True)
    name = models.CharField(max_length=255)
    tax_group = models.CharField(max_length=1, default="B")
    unit_price_ttc = models.BigIntegerField()
    quantity = models.FloatField(default=1.0)
    tax_specific = models.BigIntegerField(default=0)
    line_total_ttc = models.BigIntegerField()

    class Meta:
        db_table = "facture_items"
        ordering = ["line_number", "id"]

    def to_dict(self) -> dict[str, Any]:
        """Serialise la ligne de facture au format JSON attendu par le client React."""
        return {
            "id": self.id,
            "facture_id": self.facture_id,
            "line_number": self.line_number,
            "code": self.code,
            "name": self.name,
            "tax_group": self.tax_group,
            "unit_price_ttc": self.unit_price_ttc,
            "quantity": self.quantity,
            "tax_specific": self.tax_specific,
            "line_total_ttc": self.line_total_ttc,
        }


class Client(models.Model):
    """Client maritime enregistre localement pour autocompletion."""

    ifu = models.CharField(max_length=13, unique=True, blank=True, null=True)
    name = models.CharField(max_length=255)
    address = models.TextField(blank=True, null=True)
    contact = models.CharField(max_length=128, blank=True, null=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "clients"
        ordering = ["-updated_at"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "ifu": self.ifu,
            "name": self.name,
            "address": self.address,
            "contact": self.contact,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class CatalogItem(models.Model):
    """Catalogue des rubriques maritimes par defaut."""

    code = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=255)
    tax_group = models.CharField(max_length=1)
    default_price_ttc = models.BigIntegerField(default=0)
    category = models.CharField(max_length=128)

    class Meta:
        db_table = "catalog_items"
        ordering = ["id"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "code": self.code,
            "name": self.name,
            "tax_group": self.tax_group,
            "default_price_ttc": self.default_price_ttc,
            "category": self.category,
        }


DEFAULT_CATALOG = [
    ("SRV-MAN", "MANUTENTION PORTUAIRE ET ACCONAGE", "B", 0, "Prestation Taxable (18%)"),
    ("SRV-MAG", "MAGASINAGE ET STOCKAGE TERMINAL", "B", 0, "Prestation Taxable (18%)"),
    ("SRV-SUR", "SURESTARIES ET DETENTION CONTENEUR", "B", 0, "Prestation Taxable (18%)"),
    ("SRV-BAD", "FRAIS DE DOSSIER ET BON A DELIVRER (BAD)", "B", 0, "Prestation Taxable (18%)"),
    ("SRV-HAD", "HONORAIRES D AGREEE EN DOUANE (HAD)", "B", 0, "Prestation Taxable (18%)"),
    ("SRV-TRN", "TRANSPORT ET LIVRAISON CONTENEUR", "B", 0, "Prestation Taxable (18%)"),
    ("DEB-DOU", "DEBOURS DROITS ET TAXES DE DOUANE", "A", 0, "Debours sans TVA (0%)"),
    ("DEB-PAC", "DEBOURS REDEVANCES PORT AUTONOME DE COTONOU (PAC)", "A", 0, "Debours sans TVA (0%)"),
    ("DEB-ESC", "DEBOURS FRAIS D ESCALE ET REMORQUAGE", "A", 0, "Debours sans TVA (0%)"),
    ("DEB-SCAN", "DEBOURS FRAIS DE SCANNER ET VISITE DOUANIERE", "A", 0, "Debours sans TVA (0%)"),
    ("EXP-MAN", "PRESTATIONS D EXPORTATION MARITIME", "C", 0, "Exportation (0%)"),
]


def ensure_default_seed() -> None:
    """Insere le catalogue initial et le client de test si les tables sont vides."""
    if not CatalogItem.objects.exists():
        CatalogItem.objects.bulk_create(
            [
                CatalogItem(
                    code=code,
                    name=name,
                    tax_group=tax_group,
                    default_price_ttc=price,
                    category=category,
                )
                for code, name, tax_group, price, category in DEFAULT_CATALOG
            ]
        )
    if not Client.objects.exists():
        Client.objects.get_or_create(
            ifu="0202430066359",
            defaults={
                "name": "AGENCE MARITIME COTONOU TEST",
                "address": "Port de Cotonou, Zone Portuaire",
                "contact": "0144242964",
            },
        )
