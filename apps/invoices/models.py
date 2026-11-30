"""
Modèles métier conformes au MCD et Diagramme de Classes UML (Section 2.7 des specs DSI AGL).
Entités : Client, Facture, LigneFacture, NormalisationFiscale.
Cycle de vie : BROUILLON, EN_ATTENTE, NORMALISE, REJETE, AVOIR_ANNULE.
"""
from __future__ import annotations
from typing import Any
from django.db import models
from apps.core.models import Utilisateur


class Client(models.Model):
    """Bénéficiaire de la facture identifié par son IFU unique pour les entités locales."""

    ifu = models.CharField(max_length=13, unique=True, blank=True, null=True)
    nom = models.CharField(max_length=255)
    adresse = models.TextField(blank=True, null=True)
    contact = models.CharField(max_length=128, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "clients"
        ordering = ["nom"]

    def __str__(self) -> str:
        return f"{self.nom} (IFU: {self.ifu or 'Non renseigné'})"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "ifu": self.ifu,
            "name": self.nom,
            "nom": self.nom,
            "address": self.adresse,
            "adresse": self.adresse,
            "contact": self.contact,
        }


class FactureQuerySet(models.QuerySet["Facture"]):
    """QuerySet optimisé prévenant les requêtes N+1."""

    def with_items(self) -> FactureQuerySet:
        return self.prefetch_related("lignes", "normalisation")


class Facture(models.Model):
    """
    Entité pivot regroupant données d'entête maritimes, totaux financiers et état de cycle de vie.
    """

    STATUT_BROUILLON = "BROUILLON"
    STATUT_EN_ATTENTE = "EN_ATTENTE"
    STATUT_NORMALISE = "NORMALISE"
    STATUT_REJETE = "REJETE"
    STATUT_AVOIR_ANNULE = "AVOIR_ANNULE"

    STATUT_CHOICES = [
        (STATUT_BROUILLON, "Brouillon"),
        (STATUT_EN_ATTENTE, "En attente"),
        (STATUT_NORMALISE, "Normalisé"),
        (STATUT_REJETE, "Rejeté / Erreur"),
        (STATUT_AVOIR_ANNULE, "Avoir / Annulé"),
    ]

    TYPE_FV = "FV"
    TYPE_EV = "EV"
    TYPE_FA = "FA"
    TYPE_EA = "EA"

    TYPE_CHOICES = [
        (TYPE_FV, "Facture de Vente (FV)"),
        (TYPE_EV, "Facture d'Exportation (EV)"),
        (TYPE_FA, "Facture d'Avoir (FA)"),
        (TYPE_EA, "Avoir d'Exportation (EA)"),
    ]

    reference_dossier = models.CharField(max_length=128, db_index=True)
    entity = models.CharField(max_length=20, default="AGL")
    type_facture = models.CharField(max_length=2, choices=TYPE_CHOICES, default=TYPE_FV)
    statut = models.CharField(max_length=20, choices=STATUT_CHOICES, default=STATUT_BROUILLON, db_index=True)

    client = models.ForeignKey(Client, on_delete=models.PROTECT, related_name="factures", null=True, blank=True)
    client_nom = models.CharField(max_length=255)
    client_ifu = models.CharField(max_length=13, blank=True, null=True)
    client_adresse = models.TextField(blank=True, null=True)
    client_contact = models.CharField(max_length=128, blank=True, null=True)

    nom_navire = models.CharField(max_length=255, blank=True, null=True)
    numero_voyage = models.CharField(max_length=128, blank=True, null=True)
    date_arrivee = models.CharField(max_length=64, blank=True, null=True)
    numero_bl = models.CharField(max_length=128, blank=True, null=True, db_index=True)

    # Référence pour facture d'avoir (Code MECeF d'origine)
    code_mecef_origine = models.CharField(max_length=64, blank=True, null=True)

    # Rejet et Erreurs de normalisation DGI
    motif_rejet = models.TextField(blank=True, null=True, help_text="Dernier motif d'erreur ou de rejet renvoyé par la DGI")

    # Totaux financiers
    montant_ht = models.BigIntegerField(default=0)
    montant_tva = models.BigIntegerField(default=0)
    montant_debours = models.BigIntegerField(default=0)
    montant_aib = models.BigIntegerField(default=0)
    montant_ttc = models.BigIntegerField(default=0)

    taux_aib = models.IntegerField(default=0)
    mode_paiement = models.CharField(max_length=32, default="ESPECES")

    fichier_source = models.CharField(max_length=255, blank=True, null=True)
    payload_recap = models.JSONField("Payload RECAP ALIS", blank=True, null=True)
    cree_par = models.ForeignKey(Utilisateur, on_delete=models.SET_NULL, null=True, blank=True, related_name="factures_creees")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = FactureQuerySet.as_manager()

    class Meta:
        db_table = "factures"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["entity", "reference_dossier", "type_facture"],
                name="unique_facture_par_dossier_et_type",
            )
        ]

    def __str__(self) -> str:
        return f"{self.entity} - {self.reference_dossier} ({self.statut}) - {self.montant_ttc} F"

    # Alias de compatibilité pour le code existant
    @property
    def dossier_ref(self) -> str:
        return self.reference_dossier

    @property
    def bl_number(self) -> str | None:
        return self.numero_bl

    @property
    def vessel_name(self) -> str | None:
        return self.nom_navire

    @property
    def voyage(self) -> str | None:
        return self.numero_voyage

    @property
    def arrival_date(self) -> str | None:
        return self.date_arrivee

    @property
    def invoice_type(self) -> str:
        return self.type_facture

    @property
    def status(self) -> str:
        return self.statut

    @property
    def client_name(self) -> str:
        return self.client_nom

    @property
    def client_address(self) -> str | None:
        return self.client_adresse

    @property
    def custom_message(self) -> str | None:
        return None

    @property
    def aib_type(self) -> str | None:
        return "A" if self.taux_aib == 1 else ("B" if self.taux_aib == 5 else None)

    @property
    def payment_type(self) -> str:
        return self.mode_paiement

    @property
    def hab(self) -> int:
        return self.montant_ht

    @property
    def vab(self) -> int:
        return self.montant_tva

    @property
    def taf(self) -> int:
        return self.montant_debours

    @property
    def total_ttc(self) -> int:
        return self.montant_ttc

    @property
    def code_mecef(self) -> str | None:
        norm = getattr(self, "normalisation", None)
        return norm.code_mecef if norm else None

    @property
    def nim(self) -> str | None:
        norm = getattr(self, "normalisation", None)
        return norm.nim if norm else None

    @property
    def dgi_uid(self) -> str | None:
        norm = getattr(self, "normalisation", None)
        return norm.dgi_uid if norm else None

    @property
    def counters(self) -> str | None:
        norm = getattr(self, "normalisation", None)
        return norm.counters if norm else None

    @property
    def qr_code(self) -> str | None:
        norm = getattr(self, "normalisation", None)
        return norm.qr_code if norm else None

    @property
    def date_time(self) -> str | None:
        norm = getattr(self, "normalisation", None)
        return norm.date_time if norm else None

    def to_dict(self, include_items: bool = True) -> dict[str, Any]:
        norm = getattr(self, "normalisation", None)
        from apps.core.entities import get_entity_config, resolve_entity
        cfg = get_entity_config(resolve_entity(self.entity)) if resolve_entity(self.entity) else None

        # Extraire les compteurs fiscaux DGI exacts (et fallback propre depuis les colonnes Facture)
        pd = (norm.payload_demande if norm and isinstance(norm.payload_demande, dict) else {}) or {}
        req_payload = pd.get("request") if isinstance(pd.get("request"), dict) else {}
        hab = int(pd.get("hab") if pd.get("hab") is not None else self.montant_ht)
        vab = int(pd.get("vab") if pd.get("vab") is not None else self.montant_tva)
        tab = int(pd.get("tab") if pd.get("tab") is not None else (hab + vab))
        taa = int(pd.get("taa") or 0)
        tac = int(pd.get("tac") or 0)
        tad = int(pd.get("tad") or 0)
        had = int(pd.get("had") or 0)
        vad = int(pd.get("vad") or 0)
        tae = int(pd.get("tae") or 0)
        taf = int(pd.get("taf") if pd.get("taf") is not None else max(0, self.montant_debours - taa - tac - tae))
        aib_amt = int(pd.get("aib") if pd.get("aib") is not None else self.montant_aib)
        ts_amt = int(pd.get("ts") or 0)

        # Fallback si facture en brouillon (pas de payload DGI) contenant des lignes Groupe A
        if not pd and include_items:
            lignes_list = list(self.lignes.all())
            sum_a = sum(int(ln.total_ligne_ttc or 0) for ln in lignes_list if ln.groupe_taxe == "A")
            sum_f = sum(int(ln.total_ligne_ttc or 0) for ln in lignes_list if ln.groupe_taxe == "F")
            if sum_a:
                taa = sum_a
                taf = sum_f

        operator_info = req_payload.get("operator") if isinstance(req_payload.get("operator"), dict) else None
        if not operator_info and self.cree_par_id:
            op_name = self.cree_par.get_full_name() or self.cree_par.email
            operator_info = {"id": f"OP-{self.cree_par_id:02d}", "name": op_name}

        data = {
            "id": self.id,
            "entity": self.entity,
            "dossier_ref": self.reference_dossier,
            "reference_dossier": self.reference_dossier,
            "original_mecef_code": self.code_mecef_origine,
            "invoice_type": self.type_facture,
            "type_facture": self.type_facture,
            "status": self.statut,
            "statut": self.statut,
            "motif_rejet": self.motif_rejet,
            "client_name": self.client_nom,
            "client_nom": self.client_nom,
            "client_ifu": self.client_ifu,
            "client_address": self.client_adresse,
            "client_contact": self.client_contact,
            "vessel_name": self.nom_navire,
            "nom_navire": self.nom_navire,
            "voyage": self.numero_voyage,
            "arrival_date": self.date_arrivee,
            "bl_number": self.numero_bl,
            "numero_bl": self.numero_bl,
            "payment_type": self.mode_paiement or "ESPECES",
            "mode_paiement": self.mode_paiement or "ESPECES",
            "taux_aib": self.taux_aib,
            "aib_type": self.aib_type,
            "operator": operator_info,
            "emitter_ifu": cfg.ifu if cfg else "0202430066359",
            "emitter_address": cfg.address if cfg else "Zone Portuaire Cotonou",
            "emitter_contact": cfg.contact if cfg else "+229 21 00 00 00",
            "montant_ht": self.montant_ht,
            "hab": hab,
            "montant_tva": self.montant_tva,
            "vab": vab,
            "tab": tab,
            "taa": taa,
            "tac": tac,
            "tad": tad,
            "had": had,
            "vad": vad,
            "tae": tae,
            "montant_debours": self.montant_debours,
            "taf": taf,
            "montant_aib": aib_amt,
            "aib": aib_amt,
            "ts": ts_amt,
            "montant_ttc": self.montant_ttc,
            "total_ttc": self.montant_ttc,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "code_mecef": norm.code_mecef if norm else None,
            "nim": norm.nim if norm else None,
            "counters": norm.counters if norm else None,
            "qr_code": norm.qr_code if norm else None,
            "date_time": norm.date_time if norm else None,
            "recap": self.payload_recap or {},
            "payload_recap": self.payload_recap or {},
        }
        if include_items:
            data["items"] = [ligne.to_dict() for ligne in self.lignes.all()]
        return data


class LigneFacture(models.Model):
    """
    Détail unitaire des prestations et débours maritimes (Section 2.7).
    Le champ groupe_taxe sépare strictement les Prestations (B - 18%) et Débours (A/F - 0%).
    """

    TAX_GROUP_CHOICES = [
        ("A", "Groupe A (0% Exonéré / Débours)"),
        ("B", "Groupe B (18% Prestations Taxables)"),
        ("F", "Groupe F (0% Débours Maritimes Réserve)"),
    ]

    facture = models.ForeignKey(Facture, on_delete=models.CASCADE, related_name="lignes")
    numero_ligne = models.PositiveIntegerField(default=1)
    code = models.CharField(max_length=64, blank=True, null=True)
    designation = models.CharField(max_length=255)
    groupe_taxe = models.CharField(max_length=1, choices=TAX_GROUP_CHOICES, default="B")
    prix_unitaire_ttc = models.BigIntegerField()
    quantite = models.DecimalField(max_digits=10, decimal_places=2, default=1)
    taxe_specifique = models.BigIntegerField(default=0)
    total_ligne_ttc = models.BigIntegerField()

    class Meta:
        db_table = "lignes_factures"
        ordering = ["numero_ligne", "id"]
        indexes = [
            models.Index(fields=["code", "total_ligne_ttc"], name="idx_ligne_code_ttc"),
        ]

    def __str__(self) -> str:
        return f"{self.numero_ligne}. {self.designation} ({self.groupe_taxe}) - {self.total_ligne_ttc} F"

    # Alias compatibilité
    @property
    def line_number(self) -> int:
        return self.numero_ligne

    @property
    def name(self) -> str:
        return self.designation

    @property
    def tax_group(self) -> str:
        return self.groupe_taxe

    @property
    def unit_price_ttc(self) -> int:
        return self.prix_unitaire_ttc

    @property
    def line_total_ttc(self) -> int:
        return self.total_ligne_ttc

    @property
    def tax_specific(self) -> int:
        return self.taxe_specifique

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "facture_id": self.facture_id,
            "line_number": self.numero_ligne,
            "numero_ligne": self.numero_ligne,
            "code": self.code,
            "name": self.designation,
            "designation": self.designation,
            "tax_group": self.groupe_taxe,
            "groupe_taxe": self.groupe_taxe,
            "unit_price_ttc": self.prix_unitaire_ttc,
            "quantity": float(self.quantite),
            "tax_specific": self.taxe_specifique,
            "line_total_ttc": self.total_ligne_ttc,
        }


class NormalisationFiscale(models.Model):
    """
    Enregistrement strict et irrévocable des retours officiels de la DGI (Section 2.7).
    Relation exclusive 1..1 avec la Facture une fois certifiée.
    """

    facture = models.OneToOneField(Facture, on_delete=models.CASCADE, related_name="normalisation")
    dgi_uid = models.CharField(max_length=128, db_index=True)
    nim = models.CharField(max_length=64)
    code_mecef = models.CharField(max_length=64, unique=True)
    counters = models.CharField(max_length=64)
    date_time = models.CharField(max_length=64)
    qr_code = models.TextField()
    payload_demande = models.JSONField(blank=True, null=True)
    reponse_confirmee = models.JSONField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "normalisations_fiscales"

    def __str__(self) -> str:
        return f"{self.code_mecef} (NIM: {self.nim}) pour Facture #{self.facture_id}"


class CatalogItem(models.Model):
    """Catalogue standard des prestations maritimes et débours."""

    code = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=255)
    tax_group = models.CharField(max_length=1, default="B")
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
    """Insère le catalogue initial et le client de test si les tables sont vides."""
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
        Client.objects.create(
            ifu="0201800543210",
            nom="CLIENT MARITIME TEST",
            adresse="Zone Industrielle Cotonou",
            contact="+229 21 00 00 00",
        )


# Alias de rétro-compatibilité
FactureItem = LigneFacture


class FichierImporte(models.Model):
    """
    Fichier classeur ALIS/Excel uploadé lors d'une session d'ingestion.
    Stocke les métadonnées, le fichier physique, l'utilisateur auteur et les liens avec les factures.
    """

    nom_original = models.CharField(max_length=255)
    fichier = models.FileField(upload_to="imports_excel/%Y/%m/")
    taille_octets = models.BigIntegerField(default=0)
    uploaded_by = models.ForeignKey(
        Utilisateur,
        on_delete=models.CASCADE,
        related_name="fichiers_importes",
    )
    nombre_factures = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "fichiers_importes"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.nom_original} ({self.taille_octets} octets) par {self.uploaded_by.email}"

    @property
    def taille_lisible(self) -> str:
        if self.taille_octets < 1024:
            return f"{self.taille_octets} o"
        elif self.taille_octets < 1024 * 1024:
            return f"{self.taille_octets / 1024:.1f} Ko"
        return f"{self.taille_octets / (1024 * 1024):.1f} Mo"

