"""Tests fiscaux et de parsing ALIS reproduisant la suite taxRules.test.js."""
from __future__ import annotations

import os
from pathlib import Path

from django.test import TestCase

from apps.excel_parser.parser import parse_alis_excel_buffers


class ExcelTaxRulesTests(TestCase):
    """Verifie la parite stricte au franc pres entre Django et Node.js."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        repo_dir = Path(__file__).resolve().parents[3] / "repo_facture"
        cls.file_chara = repo_dir / "FACTURATION_CHARA_08-07-2026.xlsx"
        cls.file_aout = repo_dir / "FACTURATION_ALIS_CN 31-08-2026.xlsx"
        cls.file_juillet = repo_dir / "FACTURATION_ALIS_CN Juillet 2026.xlsx"

        cls.parsed_chara = parse_alis_excel_buffers([cls.file_chara.read_bytes()])
        cls.parsed_aout = parse_alis_excel_buffers([cls.file_aout.read_bytes()])
        cls.parsed_juillet = parse_alis_excel_buffers([cls.file_juillet.read_bytes()])

    def test_gold_star_line_hors_cosco(self) -> None:
        inv = next((i for i in self.parsed_chara["invoices"] if i["blNumber"] == "GOSUQIN6409526"), None)
        self.assertIsNotNone(inv)
        assert inv is not None
        self.assertEqual(sorted(inv["alisInvoices"]), sorted(["FI02608315", "FI02608316"]))
        self.assertEqual(inv["totalTtc"], 84646)
        self.assertEqual(inv["totalTaxable"], 74896)
        self.assertEqual(inv["totalDebours"], 9750)
        self.assertFalse(inv["isCosco"])

    def test_cosco_recap_unique_et_deux_sous_factures(self) -> None:
        cosco_invoices = [i for i in self.parsed_aout["invoices"] if i["blNumber"] == "COSU9507565610"]
        self.assertEqual(len(cosco_invoices), 1)
        recap_bl = cosco_invoices[0]
        self.assertTrue(recap_bl["isCosco"])
        self.assertEqual(recap_bl["totalTtc"], 116666)

        inv_agl = recap_bl["factureAgl"]
        self.assertEqual(inv_agl["totalTtc"], 61279)
        self.assertEqual(inv_agl["totalTaxable"], 58279)
        self.assertEqual(inv_agl["totalDebours"], 3000)

        inv_cosco = recap_bl["factureCosco"]
        self.assertEqual(inv_cosco["totalTtc"], 55387)
        self.assertEqual(inv_cosco["totalTaxable"], 50303)
        self.assertEqual(inv_cosco["totalDebours"], 5084)
        self.assertEqual(inv_agl["totalTtc"] + inv_cosco["totalTtc"], 116666)

    def test_cosco_juillet_cosu6502678340(self) -> None:
        cosco_invoices = [i for i in self.parsed_juillet["invoices"] if i["blNumber"] == "COSU6502678340"]
        self.assertEqual(len(cosco_invoices), 1)
        recap_bl = cosco_invoices[0]
        self.assertEqual(recap_bl["totalTtc"], 148050)

        inv_agl = recap_bl["factureAgl"]
        self.assertEqual(inv_agl["totalTtc"], 77196)
        self.assertEqual(inv_agl["totalTaxable"], 74196)
        self.assertEqual(inv_agl["totalDebours"], 3000)

        inv_cosco = recap_bl["factureCosco"]
        self.assertEqual(inv_cosco["totalTtc"], 70854)
        self.assertEqual(inv_cosco["totalTaxable"], 64075)
        self.assertEqual(inv_cosco["totalDebours"], 6779)
        self.assertEqual(inv_agl["totalTtc"] + inv_cosco["totalTtc"], 148050)

    def test_cosco_deux_conteneurs(self) -> None:
        inv = next((i for i in self.parsed_aout["invoices"] if i["blNumber"] == "COSU9507209540"), None)
        self.assertIsNotNone(inv)
        assert inv is not None
        self.assertEqual(inv["totalTtc"], 85285)

        inv_agl = inv["factureAgl"]
        self.assertEqual(inv_agl["totalTtc"], 45366)
        self.assertEqual(inv_agl["totalTaxable"], 42366)
        self.assertEqual(inv_agl["totalDebours"], 3000)

        inv_cosco = inv["factureCosco"]
        self.assertEqual(inv_cosco["totalTtc"], 39919)
        self.assertEqual(inv_cosco["totalTaxable"], 36530)
        self.assertEqual(inv_cosco["totalDebours"], 3389)

    def test_exclusion_stricte_cautions(self) -> None:
        inv = next((i for i in self.parsed_aout["invoices"] if i["blNumber"] == "COSU9507565610"), None)
        self.assertIsNotNone(inv)
        assert inv is not None
        self.assertIn("FI02610167", inv["alisInvoices"])
        self.assertIn("FI02610257", inv["alisInvoices"])
        self.assertIsNone(next((it for it in inv["items"] if it["code"] == "REC-CAU"), None))
        self.assertEqual(inv["recap"]["tableau1"]["caution"], 1000000)
        self.assertEqual(inv["totalTtc"], 116666)

    def test_equilibre_arithmetique_dgi(self) -> None:
        for inv in self.parsed_chara["invoices"][:30]:
            sum_lines = 0
            for it in inv["items"]:
                sum_lines += it["line_total_ttc"]
                self.assertIn(it["tax_group"], ("B", "F"))
            self.assertEqual(inv["totalTtc"], sum_lines)
            self.assertEqual(inv["totalTtc"], inv["totalTaxable"] + inv["totalDebours"])
            self.assertEqual(inv["totalTaxable"], inv["totalHt"] + inv["totalTva"])
            self.assertEqual(inv["totalTtc"], inv["totalHt"] + inv["totalTva"] + inv["totalDebours"])

    def test_support_multi_fichiers(self) -> None:
        parsed = parse_alis_excel_buffers(
            [self.file_juillet.read_bytes(), self.file_aout.read_bytes()]
        )
        self.assertGreater(parsed["totalRowsAnalyzed"], 20000)
        self.assertGreater(parsed["totalInvoicesReady"], 1500)

        bl_dossier = next((i for i in parsed["invoices"] if i["blNumber"] == "COSU9507563530"), None)
        self.assertIsNotNone(bl_dossier)
        assert bl_dossier is not None
        self.assertTrue(bl_dossier["isCosco"])
        for num in ("FI02609700", "FI02609701", "FI02610465", "FI02611008"):
            self.assertIn(num, bl_dossier["alisInvoices"])

    def test_endpoint_parse_batch_upload_http(self) -> None:
        """Verifie l'appel HTTP reel sur /api/excel/parse-batch avec multipart upload."""
        from django.test import Client as HttpClient
        from django.core.files.uploadedfile import SimpleUploadedFile
        http_client = HttpClient(enforce_csrf_checks=True)
        excel_content = self.file_chara.read_bytes()
        upload_file = SimpleUploadedFile(
            name="FACTURATION_CHARA_08-07-2026.xlsx",
            content=excel_content,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        response = http_client.post("/api/excel/parse-batch", {"files": upload_file})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data.get("success"))
        self.assertIn("invoices", data)
        self.assertGreater(len(data["invoices"]), 0)
