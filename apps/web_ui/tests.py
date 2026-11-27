"""Tests d'intégration pour la saisie manuelle de factures et la vue en-attente AJAX."""
import json
from django.test import Client as HttpClient, TestCase
from apps.core.models import Utilisateur
from apps.invoices.models import Client, Facture, LigneFacture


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

    def test_autocomplete_suggestions_client_ifu_ville_navire_voyage(self) -> None:
        Client.objects.create(
            nom="TRANS MD P/C",
            ifu="3201500443711",
            adresse="COTONOU/ BENIN",
        )
        Facture.objects.create(
            reference_dossier="COSU100001",
            numero_bl="COSU100001",
            entity="COSCO",
            client_nom="SOCOMAR SA",
            client_ifu="3201900112233",
            client_adresse="ABOMEY-CALAVI/ BENIN",
            nom_navire="ILONA",
            numero_voyage="I009W",
            cree_par=self.user,
        )
        Facture.objects.create(
            reference_dossier="COSU100002",
            numero_bl="COSU100002",
            entity="COSCO",
            client_nom="AUTRE CLIENT",
            client_ifu="3201900998877",
            client_adresse="NIAMEY/ NIGER",
            nom_navire="MSC ALINA",
            numero_voyage="V999E",
            cree_par=self.user,
        )

        # 1. Suggest client
        r_client = self.http.get("/factures/nouvelle?suggest=client&q=trans")
        self.assertEqual(r_client.status_code, 200)
        s_client = r_client.json()["suggestions"]
        self.assertEqual(len(s_client), 1)
        self.assertEqual(s_client[0]["nom"], "TRANS MD P/C")
        self.assertEqual(s_client[0]["ifu"], "3201500443711")
        self.assertEqual(s_client[0]["adresse"], "COTONOU/ BENIN")

        # 2. Suggest IFU
        r_ifu = self.http.get("/factures/nouvelle?suggest=ifu&q=320190011")
        self.assertEqual(r_ifu.status_code, 200)
        s_ifu = r_ifu.json()["suggestions"]
        self.assertEqual(len(s_ifu), 1)
        self.assertEqual(s_ifu[0]["ifu"], "3201900112233")
        self.assertEqual(s_ifu[0]["nom"], "SOCOMAR SA")
        self.assertEqual(s_ifu[0]["adresse"], "ABOMEY-CALAVI/ BENIN")

        # 3. Suggest ville (DB + standard)
        r_ville = self.http.get("/factures/nouvelle?suggest=ville&q=benin")
        self.assertEqual(r_ville.status_code, 200)
        s_ville = r_ville.json()["suggestions"]
        self.assertIn("ABOMEY-CALAVI/ BENIN", s_ville)
        self.assertIn("COTONOU/ BENIN", s_ville)

        # 4. Suggest navire
        r_nav = self.http.get("/factures/nouvelle?suggest=navire&q=ilo")
        self.assertEqual(r_nav.status_code, 200)
        self.assertEqual(r_nav.json()["suggestions"], ["ILONA"])

        # 5. Suggest voyage filtré en priorité par navire
        r_voy = self.http.get("/factures/nouvelle?suggest=voyage&q=&navire=ILONA")
        self.assertEqual(r_voy.status_code, 200)
        s_voy = r_voy.json()["suggestions"]
        self.assertGreaterEqual(len(s_voy), 2)
        self.assertEqual(s_voy[0], "I009W")

        # 6. Champ inconnu
        r_unknown = self.http.get("/factures/nouvelle?suggest=inconnu&q=abc")
        self.assertEqual(r_unknown.status_code, 200)
        self.assertEqual(r_unknown.json()["suggestions"], [])

    def test_post_saisie_manuelle_mixte_cosco_quatre_factures(self) -> None:
        payload = {
            "numero_bl": "COSU88880001",
            "categorie": "ORDINAIRE",
            "entity": "COSCO",
            "split_cosco": True,
            "type_facture": "FV",
            "mode_paiement": "VIREMENT",
            "taux_aib": 0,
            "client_nom": "CLIENT MIXTE BENIN",
            "client_adresse": "COTONOU",
            "lignes": [
                {"code": "ECHBL", "designation": "ECHANGE BL & DIVERS (AGL)", "groupe_taxe": "B", "part": "AGL", "montant_ttc": 59000},
                {"code": "ECHBC", "designation": "ECHANGE BL A REVERSER (COSCO)", "groupe_taxe": "B", "part": "COSCO", "montant_ttc": 23600},
                {"code": "SUR-AGL", "designation": "COMMISSION SUR SURESTARIES", "groupe_taxe": "B", "part": "AGL", "montant_ttc": 11800},
                {"code": "SUR-COS", "designation": "SURESTARIES (COMPTE COSCO)", "groupe_taxe": "B", "part": "COSCO", "montant_ttc": 118000},
            ],
        }
        resp = self.http.post("/factures/nouvelle", data=json.dumps(payload), content_type="application/json")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["success"])
        self.assertEqual(len(data["created"]), 4)
        refs = {c["ref"] for c in data["created"]}
        self.assertEqual(
            refs,
            {"COSU88880001-AGL", "COSU88880001-COSCO", "COSU88880001-SUR-AGL", "COSU88880001-SUR-COSCO"},
        )

    def test_autocomplete_suggestions_ligne_et_montant(self) -> None:
        fac = Facture.objects.create(
            reference_dossier="GOSU77770001",
            numero_bl="GOSU77770001",
            entity="AGL",
            client_nom="CLIENT LIGNE",
            cree_par=self.user,
        )
        LigneFacture.objects.create(
            facture=fac,
            numero_ligne=1,
            code="ECHBL",
            designation="ECHANGE BL & DIVERS",
            groupe_taxe="B",
            prix_unitaire_ttc=59000,
            quantite=1,
            total_ligne_ttc=59000,
        )

        r_ln = self.http.get("/factures/nouvelle?suggest=ligne&q=echbl")
        self.assertEqual(r_ln.status_code, 200)
        s_ln = r_ln.json()["suggestions"]
        self.assertGreaterEqual(len(s_ln), 1)
        self.assertEqual(s_ln[0]["code"], "ECHBL")
        self.assertEqual(s_ln[0]["montant_default"], 59000)

        r_mt = self.http.get("/factures/nouvelle?suggest=montant&code=ECHBL")
        self.assertEqual(r_mt.status_code, 200)
        s_mt = r_mt.json()["suggestions"]
        self.assertEqual(len(s_mt), 1)
        self.assertEqual(s_mt[0]["montant"], 59000)
        self.assertEqual(s_mt[0]["freq"], 1)
