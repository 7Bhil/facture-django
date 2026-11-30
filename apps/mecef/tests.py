"""Tests securite, idempotence, avoirs, resilience DGI, PDF et recap Excel."""
from __future__ import annotations

import os
from typing import Any
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.core.entities import get_entity_config, resolve_entity
from apps.core.security import reset_unlock_failures
from apps.excel_parser.recap_generator import generate_recap_excel_buffer
from apps.invoices.models import Facture, LigneFacture
from apps.mecef.client import DgiHttpResponse


class ServerSecurityAndMecefTests(TestCase):
    """Couvre tous les scenarios critiques de serverSecurity.test.js et des endpoints PDF/Excel."""

    def setUp(self) -> None:
        os.environ["APP_ENV"] = "dev"
        os.environ["DGI_UNLOCK_CODE"] = "secret-test-9999"
        os.environ["AGL_DEV_TOKEN"] = "mock-agl-token"
        os.environ["COSCO_DEV_TOKEN"] = "mock-cosco-token"
        reset_unlock_failures()
        User = get_user_model()
        self.user = User.objects.create_user(
            email="test_mecef_api@agl.bj",
            password="TestPassword123!",
            role="FACTURIER",
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.dgi_calls: list[dict[str, Any]] = []
        self.mock_behavior: dict[str, Any] = {}

    def _mock_dgi_request(self, cfg: Any, method: str, path: str, payload: dict[str, Any] | None = None, timeout: float = 30.0) -> DgiHttpResponse:
        self.dgi_calls.append({"method": method, "path": path, "body": payload})
        if path == "/api/invoice" and method == "POST":
            if self.mock_behavior.get("post_fail"):
                return DgiHttpResponse(ok=False, status_code=500, text="DGI Error", data=None)
            return DgiHttpResponse(
                ok=True,
                status_code=200,
                text="",
                data={
                    "uid": self.mock_behavior.get("uid", "UID-TEST-1234"),
                    "taa": 10000,
                    "tab": 59000,
                    "hab": 50000,
                    "vab": 9000,
                    "total": 69000,
                },
            )
        if path.endswith("/confirm") and method == "PUT":
            if self.mock_behavior.get("confirm_network_error"):
                raise ConnectionError("ECONNRESET DGI")
            if self.mock_behavior.get("confirm_reject"):
                return DgiHttpResponse(
                    ok=True,
                    status_code=200,
                    text="",
                    data={"errorCode": "99", "errorDesc": "Rejet test confirmation"},
                )
            return DgiHttpResponse(
                ok=True,
                status_code=200,
                text="",
                data={
                    "nim": "TS01020135",
                    "codeMECeFDGI": self.mock_behavior.get("code_mecef", "TEST-AAAA-BBBB-CCCC-DDDD-EEEE"),
                    "counters": "10/10 FV",
                    "dateTime": "06/11/2026 11:30:00",
                    "qrCode": "F;TS01020135;TESTAAAABBBBCCCCDDDDEEEE;0202430066359;20261106113000",
                },
            )
        if path.endswith("/cancel") and method == "PUT":
            if self.mock_behavior.get("cancel_fail"):
                return DgiHttpResponse(ok=False, status_code=500, text="Cancel error", data=None)
            return DgiHttpResponse(ok=True, status_code=200, text="", data={"status": True})
        return DgiHttpResponse(ok=True, status_code=200, text="", data={"status": True})

    def test_unlock_guard_and_bruteforce(self) -> None:
        res_no_code = self.client.post("/api/normalize", {"dossier_ref": "DOS-001"}, format="json")
        self.assertEqual(res_no_code.status_code, 401)

        for _ in range(4):
            r = self.client.post(
                "/api/normalize",
                {"dossier_ref": "DOS-001"},
                format="json",
                HTTP_X_UNLOCK_CODE="mauvais-code",
            )
            self.assertEqual(r.status_code, 401)

        res_locked = self.client.post(
            "/api/normalize",
            {"dossier_ref": "DOS-001"},
            format="json",
            HTTP_X_UNLOCK_CODE="secret-test-9999",
        )
        self.assertEqual(res_locked.status_code, 429)

    def test_strict_entity_resolution(self) -> None:
        self.assertEqual(resolve_entity("AGL"), "AGL")
        self.assertEqual(resolve_entity("COSCO"), "COSCO")
        self.assertEqual(resolve_entity("SOCOPAO"), "SOCOPAO")
        self.assertIsNone(resolve_entity("ENTITE_INCONNUE"))

        res = self.client.post(
            "/api/normalize",
            {
                "entity": "MAERSK_INCONNU",
                "dossier_ref": "DOS-ERR",
                "client": {"name": "CLIENT TEST"},
                "items": [{"name": "Prestation", "unit_price_ttc": 10000, "tax_group": "B"}],
            },
            format="json",
            HTTP_X_UNLOCK_CODE="secret-test-9999",
        )
        self.assertEqual(res.status_code, 400)

    def test_normalize_idempotence_avoir_and_pdf(self) -> None:
        self.mock_behavior = {"uid": "UID-COSCO-01", "code_mecef": "COSC-1111-2222-3333-4444-5555"}
        payload = {
            "entity": "COSCO",
            "dossier_ref": "COSU123456-COSCO",
            "invoice_type": "FV",
            "client": {"name": "SOCIETE IMPORT BENIN", "ifu": "0202430066359"},
            "items": [
                {"code": "SRV-01", "name": "Frais Echange BL", "unit_price_ttc": 59000, "tax_group": "B", "quantity": 1, "tax_specific": 500},
                {"code": "DEB-01", "name": "Redevance ISPS", "unit_price_ttc": 10000, "tax_group": "F", "quantity": 1},
            ],
            "aib_type": "A",
            "force": True,
        }

        with patch("apps.mecef.client.dgi_request", side_effect=self._mock_dgi_request):
            res1 = self.client.post("/api/normalize", payload, format="json", HTTP_X_UNLOCK_CODE="secret-test-9999")
            self.assertEqual(res1.status_code, 200)
            data1 = res1.json()
            self.assertTrue(data1["success"])
            self.assertFalse(data1["already_normalized"])
            self.assertEqual(data1["data"]["code_mecef"], "COSC-1111-2222-3333-4444-5555")
            self.assertEqual(len(self.dgi_calls), 2)

            cosco_cfg = get_entity_config("COSCO")
            self.assertEqual(data1["data"]["emitter_address"], cosco_cfg.address)
            self.assertEqual(data1["data"]["emitter_contact"], cosco_cfg.contact)

            # 2e appel identique -> aucun appel DGI supplementaire
            res2 = self.client.post("/api/normalize", payload, format="json", HTTP_X_UNLOCK_CODE="secret-test-9999")
            data2 = res2.json()
            self.assertTrue(data2["already_normalized"])
            self.assertEqual(len(self.dgi_calls), 2)

            # PDF disponible pour facture certifiee
            inv_id = data1["data"]["id"]
            pdf_res = self.client.get(f"/api/invoices/{inv_id}/pdf")
            self.assertEqual(pdf_res.status_code, 200)
            self.assertEqual(pdf_res["Content-Type"], "application/pdf")
            self.assertTrue(pdf_res.content.startswith(b"%PDF"))

            # Annulation par avoir
            self.dgi_calls = []
            self.mock_behavior = {"uid": "UID-AVOIR-01", "code_mecef": "AVOI-1111-2222-3333-4444-5555"}
            res_cancel = self.client.post(
                "/api/invoices/cancel-by-avoir",
                {"invoiceId": inv_id},
                format="json",
                HTTP_X_UNLOCK_CODE="secret-test-9999",
            )
            self.assertEqual(res_cancel.status_code, 200)
            cancel_data = res_cancel.json()
            self.assertEqual(cancel_data["data"]["invoice_type"], "FA")
            self.assertEqual(cancel_data["data"]["original_mecef_code"], "COSC11112222333344445555")

            post_call = next(c for c in self.dgi_calls if c["method"] == "POST")
            self.assertEqual(post_call["body"]["aib"], "A")
            self.assertEqual(post_call["body"]["reference"], "COSC11112222333344445555")
            self.assertEqual(post_call["body"]["items"][0]["taxSpecific"], 500)
            self.assertEqual(post_call["body"]["items"][0]["taxGroup"], "B")
            self.assertEqual(post_call["body"]["items"][1]["taxGroup"], "F")

            # Reemission interdite apres annulation
            res_reemit = self.client.post(
                "/api/normalize",
                {
                    "entity": "COSCO",
                    "dossier_ref": "COSU123456-COSCO",
                    "invoice_type": "FV",
                    "client": {"name": "SOCIETE IMPORT BENIN"},
                    "items": [{"name": "Frais Echange BL", "unit_price_ttc": 59000, "tax_group": "B"}],
                },
                format="json",
                HTTP_X_UNLOCK_CODE="secret-test-9999",
            )
            self.assertEqual(res_reemit.status_code, 409)

    def test_resilience_coupure_reseau_dgi(self) -> None:
        self.mock_behavior = {"uid": "UID-PENDING-77", "confirm_network_error": True}
        payload = {
            "entity": "AGL",
            "dossier_ref": "DOS-RESILIENCE-01",
            "invoice_type": "FV",
            "client": {"name": "CLIENT RESILIENCE"},
            "items": [{"name": "Manutention", "unit_price_ttc": 25000, "tax_group": "B"}],
        }
        with patch("apps.mecef.client.dgi_request", side_effect=self._mock_dgi_request):
            res_fail = self.client.post("/api/normalize", payload, format="json", HTTP_X_UNLOCK_CODE="secret-test-9999")
            self.assertEqual(res_fail.status_code, 502)

            pending_row = Facture.objects.get(reference_dossier="DOS-RESILIENCE-01")
            self.assertEqual(pending_row.status, "EN_ATTENTE")
            self.assertEqual(pending_row.dgi_uid, "UID-PENDING-77")

            # PDF bloque sur facture EN_ATTENTE
            pdf_blocked = self.client.get(f"/api/invoices/{pending_row.pk}/pdf")
            self.assertEqual(pdf_blocked.status_code, 409)

            self.dgi_calls = []
            self.mock_behavior = {"uid": "UID-FINAL-88", "code_mecef": "FINA-1111-2222-3333-4444-5555"}
            res_retry = self.client.post("/api/normalize", payload, format="json", HTTP_X_UNLOCK_CODE="secret-test-9999")
            self.assertEqual(res_retry.status_code, 200)
            self.assertEqual(self.dgi_calls[0]["path"], "/api/invoice/UID-PENDING-77/cancel")

            final_row = Facture.objects.get(reference_dossier="DOS-RESILIENCE-01")
            self.assertEqual(final_row.status, "NORMALISE")
            self.assertEqual(final_row.dgi_uid, "UID-FINAL-88")
            self.assertEqual(final_row.code_mecef, "FINA-1111-2222-3333-4444-5555")

    def test_recap_download_in_memory(self) -> None:
        buf = generate_recap_excel_buffer(
            {
                "blNumber": "COSU9507565610",
                "recap": {
                    "coscoSplit": {"isCosco": True},
                    "tableau1": {"redevanceIsps": 11084, "echangeConnaissement": 35400, "timbreFiscal": 3000},
                    "surestaries": {},
                },
            }
        )
        self.assertTrue(len(buf) > 1000)
        self.assertTrue(buf.startswith(b"PK"))

    def test_normalize_resolves_split_cosco_sub_facture(self) -> None:
        """Vérifie que la normalisation via le BL nu met bien à jour la sous-facture scindée existante."""
        f_cos = Facture.objects.create(
            reference_dossier="COSU999888777-COSCO",
            numero_bl="COSU999888777",
            entity="COSCO",
            type_facture="FV",
            client_nom="BENIN LOGISTICS CO",
            statut=Facture.STATUT_BROUILLON,
            montant_ht=30000,
            montant_tva=0,
            montant_debours=5000,
            montant_ttc=35000,
        )
        LigneFacture.objects.create(
            facture=f_cos,
            numero_ligne=1,
            code="SRV-COS",
            designation="Frais COSCO",
            groupe_taxe="B",
            prix_unitaire_ttc=35000,
            quantite=1,
            total_ligne_ttc=35000,
        )

        self.mock_behavior = {"uid": "UID-SPLIT-01", "code_mecef": "SPLI-1111-2222-3333-4444-5555"}
        payload = {
            "entity": "COSCO",
            "dossier_ref": "COSU999888777",  # Appel avec le BL nu
        }

        with patch("apps.mecef.client.dgi_request", side_effect=self._mock_dgi_request):
            res = self.client.post("/api/normalize", payload, format="json", HTTP_X_UNLOCK_CODE="secret-test-9999")
            self.assertEqual(res.status_code, 200)

            f_cos.refresh_from_db()
            self.assertEqual(f_cos.statut, Facture.STATUT_NORMALISE)
            self.assertEqual(f_cos.reference_dossier, "COSU999888777-COSCO")
            self.assertFalse(Facture.objects.filter(reference_dossier="COSU999888777").exists())

    def test_api_endpoints_require_authentication(self) -> None:
        """Verifie que tous les endpoints API REST refusent les requetes anonymes (403)."""
        anon = APIClient()
        self.assertEqual(anon.get("/api/invoices").status_code, 403)
        self.assertEqual(anon.post("/api/invoices/clear-all", {}, format="json").status_code, 403)
        self.assertEqual(anon.post("/api/invoices/cancel-by-avoir", {}, format="json").status_code, 403)
        self.assertEqual(anon.get("/api/catalog").status_code, 403)
        self.assertEqual(anon.get("/api/emcf-status/AGL").status_code, 403)
        self.assertEqual(anon.post("/api/normalize", {}, format="json").status_code, 403)
        self.assertEqual(anon.post("/api/excel/parse-batch", {}).status_code, 403)

    def test_rbac_pending_cancel_and_strict_entity_and_operator_spoofing(self) -> None:
        """Verifie RBAC admin sur emcf-pending/status, rejet FAKE_COSCO et anti-spoofing operator."""
        # 1. resolve_entity rejette les sous-chaines forgees
        self.assertIsNone(resolve_entity("FAKE_COSCO_123"))

        # 2. Un FACTURIER ne peut ni voir emcf-status ni annuler des requetes pending
        self.assertEqual(self.client.get("/api/emcf-status/AGL").status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/emcf-pending/AGL/cancel",
                {"uids": ["UID-1"]},
                format="json",
                HTTP_X_UNLOCK_CODE="secret-test-9999",
            ).status_code,
            403,
        )

        # 3. Un ADMIN peut annuler pending sans FieldError
        User = get_user_model()
        admin_user = User.objects.create_user(
            email="admin_mecef@agl.bj",
            password="AdminPassword123!",
            role="ADMIN",
        )
        admin_client = APIClient()
        admin_client.force_authenticate(user=admin_user)
        with patch("apps.mecef.client.dgi_cancel_pending", return_value=True):
            r_adm = admin_client.post(
                "/api/emcf-pending/AGL/cancel",
                {"uids": ["UID-PENDING-TEST"]},
                format="json",
                HTTP_X_UNLOCK_CODE="secret-test-9999",
            )
            self.assertEqual(r_adm.status_code, 200)
            self.assertEqual(r_adm.json()["cancelledCount"], 1)

        # 4. Anti-spoofing operator : operator envoye par le client est ecrase par l'utilisateur connecte
        payload = {
            "entity": "AGL",
            "dossier_ref": "DOS-ANTISPOOF-01",
            "client": {"name": "CLIENT TEST"},
            "operator": {"id": "HACK", "name": "FAKE ADMIN"},
            "items": [{"code": "SRV", "name": "Prestation", "tax_group": "B", "unit_price_ttc": 11800, "quantity": 1}],
        }
        with patch("apps.mecef.client.dgi_request", side_effect=self._mock_dgi_request):
            res = self.client.post("/api/normalize", payload, format="json", HTTP_X_UNLOCK_CODE="secret-test-9999")
            self.assertEqual(res.status_code, 200)
            post_call = next(c for c in self.dgi_calls if c["path"] == "/api/invoice")
            self.assertEqual(post_call["body"]["operator"]["name"], "test_mecef_api@agl.bj")
