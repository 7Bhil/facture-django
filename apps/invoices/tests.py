"""
Tests unitaires pour l'application apps.invoices et la generation ReportLab apps.pdf_service.
Conformite stricte aux regles agent et aux specs DSI v2.0 (zero emoji, assertions explicites).
"""
import io
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient
from apps.invoices.models import Facture, LigneFacture, NormalisationFiscale, Client, CatalogItem
from apps.pdf_service.generator import generate_invoice_pdf_buffer


class InvoicesAppTests(TestCase):
    """Verifie le cycle de vie des factures, du catalogue et des requetes optimisees."""

    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(
            email="test_invoices_api@agl.bj",
            password="TestPassword123!",
            role="FACTURIER",
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.customer = Client.objects.create(
            ifu="0201810055555",
            nom="CLIENT MARITIME SARL",
            contact="+229 21 00 00 00",
            adresse="Zone Portuaire Cotonou"
        )
        self.facture = Facture.objects.create(
            entity="AGL",
            reference_dossier="DOS-2026-001",
            type_facture="FV",
            statut="NORMALISE",
            client_ifu=self.customer.ifu,
            client_nom=self.customer.nom,
            client_adresse=self.customer.adresse,
            client_contact=self.customer.contact,
            montant_ht=100000,
            montant_tva=18000,
            montant_ttc=118000
        )
        NormalisationFiscale.objects.create(
            facture=self.facture,
            dgi_uid="UID-TEST-INV",
            nim="MC00001234",
            code_mecef="FV-TEST-INV-001",
            counters="1/1 FV",
            date_time="2026-11-15 06:00:00",
            qr_code="F;MC00001234;FV-TEST-INV-001;0202430066359;20261115060000;118000"
        )
        self.item1 = LigneFacture.objects.create(
            facture=self.facture,
            numero_ligne=1,
            code="MANUT",
            designation="Manutention Portuaire",
            groupe_taxe="B",
            prix_unitaire_ttc=118000,
            quantite=1,
            total_ligne_ttc=118000
        )

    def test_queryset_with_items_prefetch(self):
        """Verifie que le QuerySet personnalisé with_items prefetch bien les lignes."""
        factures = list(Facture.objects.with_items().filter(id=self.facture.id))
        self.assertEqual(len(factures), 1)
        self.assertEqual(len(factures[0].lignes.all()), 1)
        self.assertEqual(factures[0].lignes.all()[0].code, "MANUT")

    def test_catalog_endpoint(self):
        """Verifie la consultation du catalogue d'articles via /api/catalog."""
        CatalogItem.objects.create(
            code="ISPS-TEST",
            name="Surete ISPS Conteneur Test",
            category="Debours",
            tax_group="F",
            default_price_ttc=3694
        )
        response = self.client.get("/api/catalog")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data.get("success"))
        self.assertTrue(any(item["code"] == "ISPS-TEST" for item in data["items"]))

    def test_client_lookup_endpoint(self):
        """Verifie la recherche de clients par IFU exact."""
        response = self.client.get(f"/api/clients/lookup?ifu={self.customer.ifu}")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data.get("success"))
        self.assertIsNotNone(data.get("client"))
        self.assertEqual(data["client"]["ifu"], self.customer.ifu)
        self.assertEqual(data["client"]["name"], "CLIENT MARITIME SARL")

    def test_invoices_list_and_details_endpoints(self):
        """Verifie les routes de consultation de factures avec items imbriques."""
        response = self.client.get("/api/invoices")
        self.assertEqual(response.status_code, 200)
        factures = response.json()
        self.assertGreaterEqual(len(factures), 1)

        detail_response = self.client.get(f"/api/invoices/{self.facture.id}")
        self.assertEqual(detail_response.status_code, 200)
        detail_data = detail_response.json()
        self.assertTrue(detail_data.get("success"))
        self.assertEqual(detail_data["data"]["dossier_ref"], "DOS-2026-001")
        self.assertEqual(len(detail_data["data"]["items"]), 1)

    def test_pdf_service_generation(self):
        """Verifie la generation d'un document PDF A4 sans erreur ReportLab."""
        pdf_bytes = generate_invoice_pdf_buffer(self.facture.to_dict(include_items=True))
        self.assertIsInstance(pdf_bytes, bytes)
        self.assertGreater(len(pdf_bytes), 1000)
        # Signature binaire d'un fichier PDF valide
        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))
