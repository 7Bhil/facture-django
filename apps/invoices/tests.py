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
        """Verifie la generation d'un document PDF A4 avec ventilation Groupe B et pagination."""
        inv_dict = self.facture.to_dict(include_items=True)
        # Verifier que tab est present dans to_dict() pour la ventilation B (18%)
        self.assertEqual(inv_dict["tab"], 118000)
        self.assertEqual(inv_dict["hab"], 100000)
        self.assertEqual(inv_dict["vab"], 18000)
        pdf_bytes = generate_invoice_pdf_buffer(inv_dict)
        self.assertIsInstance(pdf_bytes, bytes)
        self.assertGreater(len(pdf_bytes), 1000)
        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))

        # Test multi-pages (>15 articles) sans erreur ReportLab
        inv_many = dict(inv_dict)
        inv_many["items"] = [dict(inv_dict["items"][0], line_number=i + 1) for i in range(20)]
        pdf_many = generate_invoice_pdf_buffer(inv_many)
        self.assertTrue(pdf_many.startswith(b"%PDF-"))

    def test_api_filters_rbac_and_immutability(self):
        """Verifie absence de FieldError, blocage PATCH sur NORMALISE, RBAC clear-all et rejet PDF PENDING."""
        # 1. Filtres list_invoices et clients_lookup (anciens HTTP 500 FieldError)
        r_list = self.client.get("/api/invoices?type=FV&search=DOS-2026")
        self.assertEqual(r_list.status_code, 200)
        self.assertEqual(len(r_list.json()["invoices"]), 1)

        r_cli = self.client.get("/api/clients/lookup?q=MARITIME")
        self.assertEqual(r_cli.status_code, 200)
        self.assertEqual(len(r_cli.json()["clients"]), 1)

        # 2. Interdiction de modifier une facture deja NORMALISE via PATCH
        r_patch = self.client.patch(
            f"/api/invoices/{self.facture.id}",
            {"client_nom": "FRAUDE SARL"},
            format="json",
        )
        self.assertEqual(r_patch.status_code, 409)

        # 3. Interdiction pour un FACTURIER de purger la BDD via clear-all
        r_clear = self.client.post(
            "/api/invoices/clear-all",
            {},
            format="json",
            HTTP_X_UNLOCK_CODE="TestPassword123!",
        )
        self.assertEqual(r_clear.status_code, 403)

        # 4. Interdiction de generer un PDF certifie pour une facture REJETE avec PENDING-UID
        f_rej = Facture.objects.create(
            entity="AGL",
            reference_dossier="DOS-REJET-001",
            type_facture="FV",
            statut=Facture.STATUT_REJETE,
            client_nom="CLIENT REJET",
            montant_ttc=10000,
        )
        NormalisationFiscale.objects.create(
            facture=f_rej,
            dgi_uid="UID-REJ",
            nim="",
            code_mecef="PENDING-UID-REJ",
            counters="",
            date_time="",
            qr_code="",
        )
        r_pdf_rej = self.client.get(f"/api/invoices/{f_rej.id}/pdf")
        self.assertEqual(r_pdf_rej.status_code, 409)
