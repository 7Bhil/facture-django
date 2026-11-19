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
        self.assertContains(resp_pref, "Configuration du système")
        self.assertContains(resp_pref, "IFU émetteur")
        self.assertContains(resp_pref, "IFU COSCO Bénin")
        self.assertContains(resp_pref, "disabled")

        resp_users = self.client.get("/utilisateurs")
        self.assertEqual(resp_users.status_code, 200)
        self.assertContains(resp_users, "Gestion des comptes utilisateurs")
        self.assertContains(resp_users, "facturier@aglgroup.com")

        resp_add = self.client.get("/utilisateurs/ajouter")
        self.assertEqual(resp_add.status_code, 200)
        self.assertContains(resp_add, "Créer un compte collaborateur")

    def test_preferences_save_requires_admin_password(self):
        """La mise à jour des préférences sensibles requiert le mot de passe administrateur."""
        from apps.core.models import SystemPreference
        self.client.login(username="admin@aglgroup.com", password="adminpwd")

        # 1. Échec avec mauvais mot de passe
        post_fail = {
            "action_type": "save_prefs",
            "ifu_emetteur": "0202430066359",
            "bearer_token": "nouveau_token_agl",
            "confirm_password": "mauvais_password",
        }
        res_fail = self.client.post("/preferences", data=post_fail, follow=True)
        self.assertContains(res_fail, "Mot de passe administrateur incorrect")

        # 2. Succès avec bon mot de passe
        post_ok = {
            "action_type": "save_prefs",
            "ifu_emetteur": "0202430066359",
            "bearer_token": "token_agl_secret_123456789",
            "ifu_cosco": "3202417552675",
            "bearer_token_cosco": "token_cosco_secret_987654321",
            "notification_email": "alerte@aglgroup.com",
            "confirm_password": "adminpwd",
        }
        res_ok = self.client.post("/preferences", data=post_ok, follow=True)
        self.assertContains(res_ok, "Paramètres fiscaux (AGL &amp; COSCO) et serveur SMTP enregistrés avec succès")

        prefs = SystemPreference.get_solo()
        # En base de données, les jetons sont chiffrés et non stockés en clair
        self.assertTrue(prefs.bearer_token.startswith("enc::"))
        self.assertTrue(prefs.bearer_token_cosco.startswith("enc::"))
        self.assertEqual(prefs.get_token_agl(), "token_agl_secret_123456789")
        self.assertEqual(prefs.get_token_cosco(), "token_cosco_secret_987654321")

        # 3. Vérifier que sur la page de consultation le token est masqué (non affiché en clair)
        res_page = self.client.get("/preferences")
        self.assertNotContains(res_page, "token_agl_secret_123456789")
        self.assertNotContains(res_page, "token_cosco_secret_987654321")
        self.assertContains(res_page, "token_...456789")


    def test_admin_can_create_user(self):
        """Création d'un collaborateur simplifié (sans matricule ni téléphone)."""
        self.client.login(username="admin@aglgroup.com", password="adminpwd")
        post_data = {
            "first_name": "Awa",
            "last_name": "Toure",
            "email": "awa.toure@aglgroup.com",
            "role": "FACTURIER",
            "service": "Facturation Maritime",
            "password": "SecuredPassword2026!",
        }
        resp = self.client.post("/utilisateurs/ajouter", data=post_data, follow=True)
        self.assertRedirects(resp, "/utilisateurs")
        created = Utilisateur.objects.filter(email="awa.toure@aglgroup.com").first()
        self.assertIsNotNone(created)
        self.assertEqual(created.first_name, "Awa")
        self.assertEqual(created.last_name, "Toure")
        self.assertEqual(created.service, "Facturation Maritime")
        self.assertTrue(created.check_password("SecuredPassword2026!"))

    def test_admin_toggle_user_status(self):
        """Activation / désactivation d'un compte utilisateur."""
        self.client.login(username="admin@aglgroup.com", password="adminpwd")
        # Toggle facturier -> Inactif
        resp = self.client.post(f"/utilisateurs/{self.facturier.id}/toggle-statut", follow=True)
        self.assertRedirects(resp, "/utilisateurs")
        self.facturier.refresh_from_db()
        self.assertFalse(self.facturier.is_active)

        # Toggle facturier -> Réactivé
        resp2 = self.client.post(f"/utilisateurs/{self.facturier.id}/toggle-statut", follow=True)
        self.assertRedirects(resp2, "/utilisateurs")
        self.facturier.refresh_from_db()
        self.assertTrue(self.facturier.is_active)

        # Empêcher l'admin de se désactiver lui-même
        resp_self = self.client.post(f"/utilisateurs/{self.admin.id}/toggle-statut", follow=True)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_admin_reinitialiser_mot_de_passe(self):
        """Réinitialisation de mot de passe d'un utilisateur par un admin."""
        self.client.login(username="admin@aglgroup.com", password="adminpwd")
        post_data = {"new_password": "NewSecret2026!Password"}
        resp = self.client.post(f"/utilisateurs/{self.facturier.id}/reinitialiser-mot-de-passe", data=post_data, follow=True)
        self.assertRedirects(resp, "/utilisateurs")
        self.facturier.refresh_from_db()
        self.assertTrue(self.facturier.check_password("NewSecret2026!Password"))

    def test_admin_supprimer_utilisateur(self):
        """Suppression sécurisée d'un compte utilisateur par un administrateur."""
        self.client.login(username="admin@aglgroup.com", password="adminpwd")
        # Créer un utilisateur temporaire à supprimer
        user_to_delete = Utilisateur.objects.create_user(
            email="temp.user@aglgroup.com",
            password="TempPassword123!",
            role=Utilisateur.ROLE_FACTURIER,
        )

        # 1. Empêcher l'administrateur de se supprimer lui-même
        resp_self = self.client.post(f"/utilisateurs/{self.admin.id}/supprimer", follow=True)
        self.assertRedirects(resp_self, "/utilisateurs")
        self.assertTrue(Utilisateur.objects.filter(id=self.admin.id).exists())

        # 2. Supprimer l'utilisateur temporaire
        resp_del = self.client.post(f"/utilisateurs/{user_to_delete.id}/supprimer", follow=True)
        self.assertRedirects(resp_del, "/utilisateurs")
        self.assertFalse(Utilisateur.objects.filter(id=user_to_delete.id).exists())

    def test_historique_requetes_view_payload_and_dossier_filter(self):
        """Vérifie l'affichage du journal des requêtes et le filtrage par dossier_ref."""
        self.client.login(username="admin@aglgroup.com", password="adminpwd")
        AuditLog.objects.create(
            action="SUBMIT_DGI",
            dossier_ref="COSU6502899980-AGL",
            statut_http=200,
            message="Transmission e-MECeF réussie",
            payload_envoye={"ifu": "0202430066359", "type": "FV"},
            reponse_recue={"nim": "TS01020135"},
        )
        # Test affichage et données JSON
        resp = self.client.get("/historiques/requetes-mecef")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("audit_logs_json", resp.context)
        self.assertContains(resp, "COSU6502899980-AGL")
        self.assertContains(resp, 'id="auditLogsData"')

        # Test recherche par dossier_ref
        resp_filter = self.client.get("/historiques/requetes-mecef?q=COSU6502899980")
        self.assertEqual(resp_filter.status_code, 200)
        self.assertContains(resp_filter, "COSU6502899980-AGL")

    def test_navigation_and_stats_dashboard(self):
        """Vérifie le calcul des statistiques et la consultation du registre."""
        self.client.login(username="facturier@aglgroup.com", password="pwd123")
        resp_stats = self.client.get("/statistiques")
        self.assertEqual(resp_stats.status_code, 200)
        self.assertContains(resp_stats, "Tableau de bord financier")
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

    def test_fichiers_importes_display_and_deletion_security(self):
        """Vérifie l'affichage et la suppression sécurisée avec mot de passe et permissions."""
        from django.core.files.base import ContentFile
        from apps.invoices.models import FichierImporte

        # Créer deux autres utilisateurs
        autre_facturier = Utilisateur.objects.create_user(
            email="autre.facturier@aglgroup.com",
            password="autrepassword",
            first_name="Autre",
            last_name="Facturier",
            role=Utilisateur.ROLE_FACTURIER
        )

        # Créer un fichier déposé par l'utilisateur connecté (Jean Facturier)
        f1 = FichierImporte(
            nom_original="ALIS_FACTURATION_01.xlsx",
            taille_octets=2048,
            uploaded_by=self.facturier,
            nombre_factures=10,
        )
        f1.fichier.save("ALIS_FACTURATION_01.xlsx", ContentFile(b"dummy content 1"), save=True)

        # Créer un fichier déposé par un autre utilisateur (Autre Facturier)
        f2 = FichierImporte(
            nom_original="ALIS_FACTURATION_AUTRE.xlsx",
            taille_octets=4096,
            uploaded_by=autre_facturier,
            nombre_factures=5,
        )
        f2.fichier.save("ALIS_FACTURATION_AUTRE.xlsx", ContentFile(b"dummy content 2"), save=True)

        # 1. Vérification affichage sur la page /factures/importer
        self.client.login(username="facturier@aglgroup.com", password="pwd123")
        res_page = self.client.get("/factures/importer")
        self.assertEqual(res_page.status_code, 200)
        self.assertContains(res_page, "Fichiers Sources Archivés")
        self.assertContains(res_page, "ALIS_FACTURATION_01.xlsx")
        self.assertContains(res_page, "ALIS_FACTURATION_AUTRE.xlsx")

        # 2. Tentative de suppression avec mauvais mot de passe
        del_fail = self.client.post(
            "/factures/fichiers/supprimer",
            {"file_id": str(f1.id), "password": "mauvais_mot_de_passe"},
            follow=True,
        )
        self.assertContains(del_fail, "Mot de passe de confirmation incorrect")
        self.assertTrue(FichierImporte.objects.filter(id=f1.id).exists())

        # 3. Facturier tente de supprimer le document d'un autre sans droit admin -> refusé
        del_unauthorized = self.client.post(
            "/factures/fichiers/supprimer",
            {"file_id": str(f2.id), "password": "pwd123"},
            follow=True,
        )
        msgs = [m.message for m in del_unauthorized.context["messages"]]
        self.assertTrue(any("droits" in m for m in msgs), f"Messages trouvés: {msgs}")
        self.assertTrue(FichierImporte.objects.filter(id=f2.id).exists())

        # 4. Facturier supprime son propre document avec le bon mot de passe -> succès
        del_success = self.client.post(
            "/factures/fichiers/supprimer",
            {"file_id": str(f1.id), "password": "pwd123"},
            follow=True,
        )
        self.assertContains(del_success, "1 fichier(s) supprimé(s) avec succès")
        self.assertFalse(FichierImporte.objects.filter(id=f1.id).exists())

        # 5. Créer deux fichiers pour le test de suppression en masse par l'administrateur
        f3 = FichierImporte(
            nom_original="BULK_01.xlsx",
            taille_octets=1024,
            uploaded_by=autre_facturier,
            nombre_factures=2,
        )
        f3.fichier.save("BULK_01.xlsx", ContentFile(b"bulk 1"), save=True)

        self.client.login(username="admin@aglgroup.com", password="adminpwd")
        del_admin_bulk = self.client.post(
            "/factures/fichiers/supprimer",
            {"file_ids": [str(f2.id), str(f3.id)], "password": "adminpwd"},
            follow=True,
        )
        self.assertContains(del_admin_bulk, "2 fichier(s) supprimé(s) avec succès")
        self.assertFalse(FichierImporte.objects.filter(id__in=[f2.id, f3.id]).exists())


