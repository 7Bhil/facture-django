# ADR 0011 : Intégration de WebSockets pour la Synchronisation Temps Réel du Dashboard et des Compteurs

- **Statut** : Accepté
- **Date** : 2026-11-19

## Contexte
Lors de la normalisation par lot ou unitaire depuis la page des dossiers en attente (`/factures/en-attente`), les métriques du tableau de bord (`/statistiques`) et les badges globaux de la barre latérale n'étaient pas mis à jour en temps réel sans un rechargement manuel de page (`F5`). L'utilisateur requiert une mise à jour instantanée et réactive via WebSockets.

## Décisions Architecturales

1. **Adoption de Django Channels (`channels`)** :
   - Ajout de `daphne` en tête de `INSTALLED_APPS` pour supporter HTTP et WebSockets sous ASGI.
   - Configuration de `CHANNEL_LAYERS` avec support Redis en production et fallback `InMemoryChannelLayer` pour l'environnement de développement et les tests unitaires.
   - Routage ASGI avec `ProtocolTypeRouter`, `URLRouter` et `AuthMiddlewareStack` sécurisé (`ws/stats/` et `ws/notifications/`).

2. **Consumer WebSocket Dédié (`DashboardStatsConsumer`)** :
   - Écoute les abonnements sur le groupe global `dashboard_metrics`.
   - Émet automatiquement un message lors de toute certification fiscale réussie (`Facture` passant à `NORMALISE`).
   - Fournit l'état actualisé : `total_normalisees`, `total_en_attente`, `total_dossiers`, `taux_succes`, montants HT/TTC certifiés.

3. **Signal Django pour Diffusion Découplée** :
   - Un signal `post_save` sur le modèle `NormalisationFiscale` ou `Facture` relaie l'événement au `channel_layer`.
   - Permet à n'importe quel canal de normalisation (Web UI, API unitaire, traitement par lot, commande CLI) d'émettre l'actualisation sans modifier le cœur métier.

4. **Client WebSocket Front-end avec Reconnexion Automatique** :
   - Script JS universel dans `templates/base.html` ou sur les vues dédiées mettant à jour les compteurs (`pendingCountBadge`, `badgeCountRegular`, badges de la sidebar, cartes métriques du dashboard) à chaque message reçu sans interruption de travail.

## Conséquences
- Fin de la désynchronisation visuelle entre les pages.
- Feedback instantané lors des traitements par lots.
- Zéro dépendance externe lourde obligatoire en mode dev grâce au layer mémoire, et intégration Redis fluide en production.
