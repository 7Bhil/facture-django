"""
Tests complets de l'application apps.web_ui : Authentification, Permissions RBAC et Menus DSI v2.0.
"""
from django.test import TestCase, Client
from apps.core.models import Utilisateur, AuditLog
from apps.invoices.models import Facture, NormalisationFiscale


class WebUiAuthAndRbacTests(TestCase):
    """Vérifie le contrôle d'accès strict entre Facturier et Administrateur."""

    def setUp(self):
        self.client = Client()
        self.facturier = Utilisateur.objects.create_user(
            email="facturier@aglgroup.com",
            password="pwd123",
            first_name="Jean",
            last_name="Facturier",
            role=Utilisateur.ROLE_FACTURIER
        )
        self.admin = Utilisateur.objects.create_superuser(
            email="admin@aglgroup.com",
            password="adminpwd",
            first_name="Paul",
            last_name="Admin",
            role=Utilisateur.ROLE_ADMIN
        )
        self.facture = Facture.objects.create(
            entity="AGL",
            reference_dossier="DOS-TEST-RBAC-01",
            type_facture="FV",
            statut="NORMALISE",
            client_nom="CLIENT RBAC TEST",
            montant_ht=100000,
            montant_tva=18000,
            montant_debours=30000,
            montant_ttc=148000
        )
        NormalisationFiscale.objects.create(
            facture=self.facture,
            dgi_uid="UID-TEST-RBAC",
            nim="MC00009999",
            code_mecef="FV-RBAC-TEST-0001",
            counters="1/1 FV",
            date_time="2026-11-15 06:00:00",
            qr_code="F;MC00009999;FV-RBAC-TEST-0001;0202430066359;20261115060000;148000"
        )

    def test_unauthenticated_redirects_to_login(self):
        """Un utilisateur non connecté est redirigé vers la page de login."""
        response = self.client.get("/factures/importer")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.url)

    def test_login_success_and_audit_log(self):
        """La connexion réussie redirige vers l'import et consigne un log d'audit."""
        response = self.client.post("/login", {
            "email": "facturier@aglgroup.com",
            "password": "pwd123"
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(AuditLog.objects.filter(action="LOGIN", utilisateur=self.facturier).exists())

    def test_facturier_cannot_access_admin_preferences(self):
        """Le rôle Facturier se voit refuser l'accès aux Préférences système (réservé Admin)."""
        self.client.login(username="facturier@aglgroup.com", password="pwd123")
        response = self.client.get("/preferences", follow=True)
        self.assertContains(response, "Accès réservé aux administrateurs de la DSI.")

    def test_admin_can_access_preferences_and_utilisateurs(self):
        """Le rôle Administrateur a plein accès aux préférences et à la gestion des utilisateurs."""
        self.client.login(username="admin@aglgroup.com", password="adminpwd")
        resp_pref = self.client.get("/preferences")
        self.assertEqual(resp_pref.status_code, 200)
        self.assertContains(resp_pref, "Paramètres Système e-MECeF")

        resp_users = self.client.get("/utilisateurs")
        self.assertEqual(resp_users.status_code, 200)
        self.assertContains(resp_users, "Gestion des Accès & Rôles")
        self.assertContains(resp_users, "facturier@aglgroup.com")

    def test_navigation_and_stats_dashboard(self):
        """Vérifie le calcul des statistiques et la consultation du registre."""
        self.client.login(username="facturier@aglgroup.com", password="pwd123")
        resp_stats = self.client.get("/statistiques")
        self.assertEqual(resp_stats.status_code, 200)
        self.assertContains(resp_stats, "STATISTIQUES ET TABLEAU DE BORD")
        self.assertContains(resp_stats, "100000 F")  # HT

        resp_reg = self.client.get("/factures/normalisees")
        self.assertEqual(resp_reg.status_code, 200)
        self.assertContains(resp_reg, "DOS-TEST-RBAC-01")
        self.assertContains(resp_reg, "FV-RBAC-TEST-0001")

    def test_custom_404_view_rendering(self):
        """Vérifie le rendu du template d'erreur 404 personnalisé avec animation."""
        response = self.client.get("/cette-page-n-existe-absolument-pas-sur-le-serveur")
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "ERREUR HTTP 404", status_code=404)
        self.assertContains(response, "Dossier Maritime Hors de Portée", status_code=404)
        self.assertContains(response, "ship-float", status_code=404)
        self.assertTemplateUsed(response, "404.html")
