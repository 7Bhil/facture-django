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

    def test_manual_mixed_invoice_recap_excel_fidelity(self) -> None:
        """Verifie cellule par cellule le Recap Excel et la scission auto recap1.xlsx (4 factures)."""
        import io
        import openpyxl

        # Entree exacte format recap1.xlsx (Comm/CommTimbre/Sydonia/Surestaries en HT ; Echange/Lettre/Rectif/ISPS en TTC)
        payload = {
            "numero_bl": "COSU6502830980",
            "categorie": "ORDINAIRE",
            "entity": "COSCO",
            "split_cosco": True,
            "auto_recap1": True,
            "type_facture": "FV",
            "mode_paiement": "ESPECES",
            "client_nom": "DOVI COMPANY",
            "client_adresse": "COTONOU/ BENIN",
            "lignes": [
                {"code": "REC-ISPS", "designation": "Redevance ISPS", "groupe_taxe": "F", "montant_ttc": 3694},
                {"code": "REC-ECH", "designation": "Echange Connaissement", "groupe_taxe": "B", "montant_ttc": 23954},
                {"code": "ADMIN-DOCS", "designation": "Administrative Docs Fees", "groupe_taxe": "B", "montant_ttc": 3593},
                {"code": "REC-STAM", "designation": "Timbre Fiscal", "groupe_taxe": "F", "montant_ttc": 3000},
                {"code": "COMM", "designation": "Commission", "groupe_taxe": "B", "montant_ttc": 118},
                {"code": "COMM-FISC", "designation": "Commission/Timbre Fiscal", "groupe_taxe": "B", "montant_ttc": 305},
                {"code": "CGUP", "designation": "Frais Sydonia / GUP", "groupe_taxe": "B", "montant_ttc": 1015},
                {"code": "REC-LET", "designation": "Lettre de garantie", "groupe_taxe": "B", "montant_ttc": 17965},
                {"code": "REC-REC", "designation": "Rectification de Manifeste", "groupe_taxe": "B", "montant_ttc": 43118},
                {"code": "DTMFL", "designation": "Redevance DTMFL", "groupe_taxe": "F", "montant_ttc": 19640},
                {"code": "CNCB", "designation": "Redevance CNCB", "groupe_taxe": "F", "montant_ttc": 7856},
                {"code": "SUR-DEB", "designation": "Total Débours", "groupe_taxe": "B", "montant_ttc": 577000},
                {"code": "SUR-COM", "designation": "Total Prestations", "groupe_taxe": "B", "montant_ttc": 22004},
            ],
        }

        expected_cells = {
            "C6": 3694,
            "C7": 23954,
            "C8": 3593,
            "C9": 3000,
            "C12": 118,
            "C13": 305,
            "C14": 1015,
            "C25": 17965,
            "C26": 43118,
            "C27": 7856,
            "C28": 19640,
            "N6": 577000,
            "N20": 22004,
        }

        # 1. Telechargement direct avant enregistrement (?action=recap)
        r_direct = self.http.post(
            "/factures/nouvelle?action=recap",
            data=json.dumps(payload),
            content_type="application/json",
        )
        self.assertEqual(r_direct.status_code, 200)
        ws_direct = openpyxl.load_workbook(io.BytesIO(r_direct.content)).active
        self.assertIsNone(ws_direct["B11"].value)
        self.assertIsNone(ws_direct["C11"].value)
        for cell, expected in expected_cells.items():
            self.assertAlmostEqual(float(ws_direct[cell].value), expected, places=2, msg=f"Direct {cell}")

        # 2. Enregistrement en base -> 4 sous-factures exactement scindees selon recap1.xlsx
        r_save = self.http.post(
            "/factures/nouvelle",
            data=json.dumps(payload),
            content_type="application/json",
        )
        self.assertEqual(r_save.status_code, 200)
        created = {c["ref"]: c for c in r_save.json()["created"]}
        self.assertEqual(
            set(created.keys()),
            {"COSU6502830980-AGL", "COSU6502830980-COSCO", "COSU6502830980-SUR-AGL", "COSU6502830980-SUR-COSCO"},
        )
        # Verification exacte des totaux recap1.xlsx :
        # AGL Ord = G6(17470) + G7(3000) + G8(8983) + G9(21559) + G10(7856) + G11(19640) = 78508
        # COSCO Ord = G19(13773) + G20(1694) + G21(8982) + G22(21559) = 46008
        # SUR-AGL = round(22004 * 1.18) = 25965 ; SUR-COSCO = round(577000 * 1.18) = 680860
        self.assertEqual(created["COSU6502830980-AGL"]["ttc"], 78508)
        self.assertEqual(created["COSU6502830980-COSCO"]["ttc"], 46008)
        self.assertEqual(created["COSU6502830980-SUR-AGL"]["ttc"], 25965)
        self.assertEqual(created["COSU6502830980-SUR-COSCO"]["ttc"], 680860)

        # 3. Telechargement depuis /api/invoices/<id>/recap (payload_recap persiste)
        agl_id = created["COSU6502830980-AGL"]["id"]
        r_saved = self.http.get(f"/api/invoices/{agl_id}/recap")
        self.assertEqual(r_saved.status_code, 200)
        ws_saved = openpyxl.load_workbook(io.BytesIO(r_saved.content)).active
        for cell, expected in expected_cells.items():
            self.assertAlmostEqual(float(ws_saved[cell].value), expected, places=2, msg=f"Saved {cell}")

    def test_web_ui_security_and_normalisees_search(self) -> None:
        """Verifie la recherche /factures/normalisees?q=, blocage Open Redirect et RBAC audit."""
        # 1. Recherche normalisees sans crash FieldError
        r_norm = self.http.get("/factures/normalisees?q=MECEF-TEST")
        self.assertEqual(r_norm.status_code, 200)

        # 2. Audit complet interdit au simple FACTURIER
        r_audit = self.http.get("/historiques/requetes-mecef")
        self.assertEqual(r_audit.status_code, 302)

        # 3. Open Redirect bloque sur /login
        anon = HttpClient()
        r_login = anon.post(
            "/login?next=https://evil.example/phish",
            {"email": "test.facturier@agl.bj", "password": "Password123!"},
        )
        self.assertEqual(r_login.status_code, 302)
        self.assertFalse(r_login["Location"].startswith("https://evil.example"))

    def test_duplicate_invoice_requires_confirmation_then_saves(self) -> None:
        """Verifie le flux confirmation doublon : 409 requires_confirmation, puis force_overwrite=True."""
        payload = {
            "numero_bl": "GOSU77779999",
            "categorie": "ORDINAIRE",
            "entity": "AGL",
            "split_cosco": False,
            "type_facture": "FV",
            "mode_paiement": "ESPECES",
            "client_nom": "CLIENT DOUBLON",
            "lignes": [{"code": "REC-ECH", "designation": "Echange Connaissement", "groupe_taxe": "B", "montant_ttc": 59000}],
        }
        r1 = self.http.post("/factures/nouvelle", data=json.dumps(payload), content_type="application/json")
        self.assertEqual(r1.status_code, 200)

        # 2e envoi sans confirmation -> 409 avec requires_confirmation=True
        payload["lignes"][0]["montant_ttc"] = 118000
        r2 = self.http.post("/factures/nouvelle", data=json.dumps(payload), content_type="application/json")
        self.assertEqual(r2.status_code, 409)
        d2 = r2.json()
        self.assertTrue(d2.get("requires_confirmation"))
        self.assertEqual(len(d2["existing"]), 1)
        self.assertEqual(d2["existing"][0]["action"], "replace")

        # 3e envoi avec confirmation utilisateur (force_overwrite=True) -> remplace le brouillon
        payload["force_overwrite"] = True
        r3 = self.http.post("/factures/nouvelle", data=json.dumps(payload), content_type="application/json")
        self.assertEqual(r3.status_code, 200)
        fac = Facture.objects.get(reference_dossier="GOSU77779999")
        self.assertEqual(fac.montant_ttc, 118000)

        # Si la facture est deja NORMALISE, force_overwrite=True cree une version -V2 sans toucher la certifiee
        fac.statut = Facture.STATUT_NORMALISE
        fac.save(update_fields=["statut"])
        r4 = self.http.post("/factures/nouvelle", data=json.dumps(payload), content_type="application/json")
        self.assertEqual(r4.status_code, 200)
        self.assertTrue(Facture.objects.filter(reference_dossier="GOSU77779999-V2", statut=Facture.STATUT_BROUILLON).exists())
