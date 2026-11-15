# 0006. Améliorations Ergonomiques et Fonctionnelles des 12 Pages Web UI

Date: 2026-11-15
Statut: Accepté
Décideurs: DSI AGL Bénin, Équipe Ingénierie Plateforme Facturation

## Contexte
La plateforme monolithique Django intègre 12 pages clés réparties entre Authentification, Ingestion Maritime, Normalisation Fiscale e-MECeF, Audit et Administration RBAC.
Une revue ergonomique a révélé plusieurs axes d'optimisation indispensables pour la productivité opérationnelle des facturiers maritimes et le monitoring de la DSI.

## Décision
Déploiement d'un lot cohérent d'améliorations UI/UX et fonctionnelles sur les 12 interfaces :
1. **Page Connexion (`login.html`)** : Ajout du bouton œil bascule afficher/masquer le mot de passe, pastille de disponibilité e-MECeF en direct et coordonnées du support DSI.
2. **Page Ingestion Maritime (`importer.html`)** : Filtre instantané en temps réel par Connaissement (BL), Navire ou Client sur le tableau des résultats extraits.
3. **Page Factures en Attente (`en_attente.html`)** : Ajout de la certification groupée par lot avec barre de progression dynamique.
4. **Page Factures Normalisées (`normalisees.html`)** : Copie du Code MECeF officiel dans le presse-papier en un clic, recherche textuelle et sélection du motif légal lors de l'émission d'un avoir.
5. **Page Notes d'Avoir (`avoirs.html`)** : Lien direct cliquable vers la facture certifiée d'origine.
6. **Page Tableau de Bord & Statistiques (`dashboard.html`)** : Graphiques d'indicateurs de ventilation fiscale (Prestations B 18% vs Débours A 0%) et répartition des statuts.
7. **Page Historique des Imports (`imports.html`)** : Champ de filtrage instantané du journal des fichiers Excel téléversés.
8. **Page Historique des Requêtes e-MECeF (`requetes.html`)** : Modal d'inspection détaillée des échanges JSON (payload émis et réponse e-MECeF) et filtrage instantané.
9. **Page Profil (`modifier_mot_de_passe.html`)** : Bouton afficher/masquer le mot de passe et jauge dynamique de robustesse DSI.
10. **Page Liste Utilisateurs (`liste.html`)** : Badge visuel d'état du compte (Actif/Inactif) et filtrage instantané des accès.
11. **Page Ajout Utilisateur (`ajouter.html`)** : Générateur de mot de passe temporaire robuste conforme aux règles DSI et copie presse-papier automatique.
12. **Page Paramètres & Préférences (`parametres.html`)** : Bouton de test interactif pour les notifications d'alertes SMTP et API DGI.

## Conséquences
- Confort opérateur accru et réduction des temps de traitement des dossiers maritimes.
- Conformité stricte aux exigences de traçabilité, de contrôle fiscal et d'audit DSI.
- Zéro régression : 24 tests unitaires sur 24 validés avec succès.
