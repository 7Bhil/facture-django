"""Tests d'intégration pour la saisie manuelle de factures et la vue en-attente AJAX."""
import json
from django.test import Client as HttpClient, TestCase
from apps.core.models import Utilisateur
from apps.invoices.models import Facture


class FacturesNouvelleTests(TestCase):
    def setUp(self) -> None:
        self.user = Utilisateur.objects.create_user(
            email="test.facturier@agl.bj",
            password="Password123!",
        )
        self.http = HttpClient()
        self.http.force_login(self.user)

    def test_get_nouvelle_page(self) -> None:
        resp = self.http.get("/factures/nouvelle")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Saisie manuelle")

    def test_post_saisie_manuelle_simple_nominal(self) -> None:
        payload = {
            "numero_bl": "GOSU99990001",
            "categorie": "ORDINAIRE",
            "entity": "AGL",
            "split_cosco": False,
            "type_facture": "FV",
            "mode_paiement": "ESPECES",
            "taux_aib": 0,
            "client_nom": "CLIENT TEST BENIN",
            "client_ifu": "3201500443711",
            "client_adresse": "COTONOU",
            "lignes": [
                {"code": "ECHBL", "designation": "ECHANGE BL & DIVERS", "groupe_taxe": "B", "montant_ttc": 59000},
                {"code": "STAM", "designation": "TIMBRE FISCAL", "groupe_taxe": "F", "montant_ttc": 3000},
            ],
        }
        resp = self.http.post("/factures/nouvelle", data=json.dumps(payload), content_type="application/json")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["success"])
        self.assertEqual(len(data["created"]), 1)

        fac = Facture.objects.get(reference_dossier="GOSU99990001")
        self.assertEqual(fac.montant_ht, 50000)
        self.assertEqual(fac.montant_tva, 9000)
        self.assertEqual(fac.montant_debours, 3000)
        self.assertEqual(fac.montant_ttc, 62000)
        self.assertEqual(fac.fichier_source, "SAISIE_MANUELLE")
        self.assertEqual(fac.lignes.count(), 2)

    def test_post_saisie_manuelle_scission_cosco(self) -> None:
        payload = {
            "numero_bl": "COSU99990002",
            "categorie": "SURESTARIES",
            "entity": "COSCO",
            "split_cosco": True,
            "type_facture": "FV",
            "mode_paiement": "VIREMENT",
            "taux_aib": 0,
            "client_nom": "CLIENT TRANSIT NIGER",
            "client_adresse": "NIAMEY",
            "lignes": [
                {"code": "SUR-AGL", "designation": "COMMISSION SUR SURESTARIES", "groupe_taxe": "B", "part": "AGL", "montant_ttc": 23600},
                {"code": "SUR-COS", "designation": "SURESTARIES (COMPTE COSCO)", "groupe_taxe": "B", "part": "COSCO", "montant_ttc": 118000},
            ],
        }
        resp = self.http.post("/factures/nouvelle", data=json.dumps(payload), content_type="application/json")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["success"])
        self.assertEqual(len(data["created"]), 2)
        self.assertTrue(Facture.objects.filter(reference_dossier="COSU99990002-SUR-AGL", entity="AGL").exists())
        self.assertTrue(Facture.objects.filter(reference_dossier="COSU99990002-SUR-COSCO", entity="COSCO").exists())

    def test_post_saisie_manuelle_erreurs_validation(self) -> None:
        # IFU invalide
        resp_ifu = self.http.post(
            "/factures/nouvelle",
            data=json.dumps({"numero_bl": "BL-ERR", "client_nom": "X", "client_ifu": "123", "lignes": [{"designation": "A", "montant_ttc": 1000}]}),
            content_type="application/json",
        )
        self.assertEqual(resp_ifu.status_code, 400)

        # BL manquant
        resp_bl = self.http.post(
            "/factures/nouvelle",
            data=json.dumps({"numero_bl": "", "client_nom": "X", "lignes": [{"designation": "A", "montant_ttc": 1000}]}),
            content_type="application/json",
        )
        self.assertEqual(resp_bl.status_code, 400)
