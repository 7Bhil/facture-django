# ADR 0005 : Refonte Cockpit Maritime et Intégration du Logo Officiel AGL

- **Date** : 2026-11-15
- **Statut** : Accepté
- **Décideurs** : DSI AGL Bénin, Équipe Ingénierie

## Contexte
L'interface initiale en gabarits Tailwind bruts présentait un aspect générique sans identité maritime propre, contrastant avec les exigences ergonomiques de la DSI pour les facturiers au Port de Cotonou. Par ailleurs, les actions de transmission et d'annulation n'offraient pas de modales de validation avec code d'autorisation conforme aux règles de sécurité DSI v2.0.

## Décision
1. Déployer le logo institutionnel AGL Bénin dans `static/img/agl-logo.png` et l'intégrer dans le header persistant ainsi que sur l'écran d'authentification (`templates/web_ui/auth/login.html`).
2. Adopter le Design System Cockpit Maritime :
   - Palette corporate AGL (bleu marine `#002B49`, bleu océan `#00A3E0`, fond technique `#F1F5F9`).
   - Typographie typée (Inter pour l'interface, JetBrains Mono pour les données financières, références BL, NIM et codes MECeF).
   - Indicateurs d'état e-MECeF en temps réel dans l'en-tête (statut passerelle, NIM, IFU émetteur).
   - Modale d'inspection de feuille RECAP complète avant normalisation.
   - Modale de sécurité avec saisie du code d'autorisation DSI pour les actions sensibles (normalisation unitaire et émission de note d'avoir US-04).

## Conséquences
- **Positives** : Élimination complète de l'aspect générique. Ergonomie taillée pour les facturiers maritimes. Traçabilité et conformité aux spécifications DSI v2.0.
- **Vérification** : Suite de tests de non-régression (24 tests unitaires) validée avec succès.
