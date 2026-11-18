# 0008. Évolution Schéma Base de Données : Suivi Fichiers Importés, Motifs de Rejet et Sécurisation Multi-Armateurs

Date: 2026-11-18
Statut: Accepté
Décideurs: DSI AGL Bénin, Équipe Ingénierie Plateforme Facturation

## Contexte
L'exploitation en conditions réelles et le traitement de flux volumineux maritimes nécessitent :
1. Une traçabilité granulaire de chaque classeur Excel importé pour éviter les doublons et auditer les lots d'injection.
2. Un suivi détaillé des rejets fiscaux par facture avec enregistrement explicite du motif d'anomalie DGI/e-Mecef.
3. Le stockage sécurisé et chiffré des tokens API multi-armateurs (e.g. COSCO) et la gestion des modes d'environnement (test/production).

## Décision
1. **Migrations Core** :
   - `0003_systempreference_bearer_token_cosco_and_more.py` : Prise en charge des configurations armateurs et jetons porteurs sécurisés.
   - `0004_systempreference_mode_environnement_and_more.py` : Isolation stricte des environnements test vs production.
2. **Migrations Invoices** :
   - `0003_fichierimporte.py` : Création de la table d'audit `FichierImporte` reliant les imports de classeurs à l'historique opérateur.
   - `0004_facture_motif_rejet.py` : Ajout du champ `motif_rejet` sur le modèle `Facture` pour catégorisation et filtrage dans la file des rejets.
3. **Validation & Non-régression** :
   - Validé via suite de tests unitaires automatisés Django (`Ran 18 tests - OK`).
   - Précision financière et intégrité référentielle garanties sans perte de données.

## Conséquences
- Traçabilité complète des classeurs maritimes et visibilité immédiate des rejets d'émission DGI.
- Respect strict des politiques de sécurité et conformité aux garde-fous architecturaux AGL.
