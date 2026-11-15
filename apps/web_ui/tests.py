"""
Tests unitaires pour l'interface web monolithique Django (apps.web_ui).
Verifie le bon rendu HTML DTL et les statuts HTTP 200/302.
"""
from django.test import TestCase, Client
from apps.invoices.models import Facture


class WebUiViewsTests(TestCase):
    """Verifie le bon rendu des templates Tailwind pour les 3 ecrans metier."""

    def setUp(self):
        self.client = Client()
        self.facture = Facture.objects.create(
            entity="AGL",
            dossier_ref="DOS-UI-TEST-001",
            invoice_type="FV",
            status="NORMALISE",
            client_name="TEST MARITIME CLIENT",
            hab=200000,
            vab=36000,
            taf=50000,
            total_ttc=286000,
            code_mecef="FV-TEST-UI-99"
        )

    def test_root_redirects_to_import_lot(self):
        """Verifie que l'URL racine redirige vers l'ecran d'import de lot."""
        response = self.client.get("/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/import-lot", response.url)

    def test_import_lot_view_rendering(self):
        """Verifie le rendu de l'ecran d'importation par lot."""
        response = self.client.get("/import-lot")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Traitement par Lot de Fichiers Excel ALIS")
        self.assertContains(response, "excelFilesInput")
        self.assertTemplateUsed(response, "web_ui/import_lot.html")
        self.assertTemplateUsed(response, "base.html")

    def test_speed_entry_view_rendering(self):
        """Verifie le rendu de l'ecran de saisie rapide."""
        response = self.client.get("/saisie-rapide")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Saisie Rapide de Facture Maritime")
        self.assertContains(response, "entitySelect")
        self.assertContains(response, "Ventilation Fiscale Conforme DGI e-MECeF")
        self.assertTemplateUsed(response, "web_ui/speed_entry.html")

    def test_journal_view_rendering(self):
        """Verifie le rendu de l'ecran de journal des factures avec presence des donnees."""
        response = self.client.get("/journal")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Journal Général des Factures")
        self.assertContains(response, "DOS-UI-TEST-001")
        self.assertContains(response, "TEST MARITIME CLIENT")
        self.assertContains(response, "FV-TEST-UI-99")
        self.assertTemplateUsed(response, "web_ui/journal.html")
