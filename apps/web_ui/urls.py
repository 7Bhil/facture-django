"""
Routage complet de l'interface Web UI respectant le menu officiel DSI v2.0 (Section 2.8.1).
"""
from django.urls import path
from apps.web_ui.views import (
    dashboard_stats_view,
    factures_avoirs_view,
    factures_en_attente_view,
    factures_import_view,
    factures_normalisees_view,
    factures_nouvelle_view,
    factures_rejets_view,
    factures_supprimer_fichier_view,
    historique_imports_view,
    historique_requetes_view,
    login_view,
    logout_view,
    preferences_view,
    profil_password_view,
    root_redirect,
    utilisateur_ajouter_view,
    utilisateur_reinitialiser_mot_de_passe_view,
    utilisateur_supprimer_view,
    utilisateur_toggle_statut_view,
    utilisateurs_liste_view,
)

app_name = "web_ui"

urlpatterns = [
    # Authentification
    path("login", login_view, name="login"),
    path("logout", logout_view, name="logout"),
    path("", root_redirect, name="root"),

    # PROFIL
    path("profil/modifier-mot-de-passe", profil_password_view, name="profil_password"),

    # FACTURES
    path("importer", factures_import_view, name="importer_alias"),
    path("factures/importer", factures_import_view, name="factures_import"),
    path("factures/fichiers/supprimer", factures_supprimer_fichier_view, name="factures_supprimer_fichier"),
    path("factures/en-attente", factures_en_attente_view, name="factures_en_attente"),
    path("factures/nouvelle", factures_nouvelle_view, name="factures_nouvelle"),
    path("factures/normalisees", factures_normalisees_view, name="factures_normalisees"),
    path("factures/rejets", factures_rejets_view, name="factures_rejets"),
    path("factures/avoirs", factures_avoirs_view, name="factures_avoirs"),

    # STATISTIQUES ET TABLEAU DE BORD
    path("statistiques", dashboard_stats_view, name="dashboard_stats"),

    # HISTORIQUES
    path("historiques/imports", historique_imports_view, name="historique_imports"),
    path("historiques/requetes-mecef", historique_requetes_view, name="historique_requetes"),

    # PRÉFÉRENCES (Admin)
    path("preferences", preferences_view, name="preferences"),

    # UTILISATEURS (Admin)
    path("utilisateurs", utilisateurs_liste_view, name="utilisateurs_liste"),
    path("utilisateurs/ajouter", utilisateur_ajouter_view, name="utilisateur_ajouter"),
    path("utilisateurs/<int:user_id>/toggle-statut", utilisateur_toggle_statut_view, name="utilisateur_toggle_statut"),
    path("utilisateurs/<int:user_id>/reinitialiser-mot-de-passe", utilisateur_reinitialiser_mot_de_passe_view, name="utilisateur_reinitialiser_mot_de_passe"),
    path("utilisateurs/<int:user_id>/supprimer", utilisateur_supprimer_view, name="utilisateur_supprimer"),
]
