# 0007. Harmonisation Visuelle Sobre et Épuration du Verbiage Artificiel

Date: 2026-11-15
Statut: Accepté
Décideurs: DSI AGL Bénin, Équipe Ingénierie Plateforme Facturation

## Contexte
Les interfaces utilisateur de la plateforme présentaient un excès de citations de spécifications techniques ("Conforme US-01", "Section 2.2.3", "v2.0", etc.) et des contrastes de couleurs agressifs (dégradés vifs, clignotements artificiels) non représentatifs des standards logiciels professionnels d'AGL Bénin.

## Décision
1. **Épuration du verbiage artificiel sur les 12 pages** :
   - Suppression des références explicites au cahier des charges (`US-01`, `US-03`, `US-04`, `v2.0`).
   - Remplacement par des intitulés métiers clairs, directs et concis.
2. **Harmonisation chromatique sobre** :
   - Remplacement des dégradés flashy et pastilles criardes par des aplats gris ardoise/marine corporate (`slate-900`, `slate-800`, `slate-100`).
   - Épuration de la page d'authentification (`login.html`), du tableau de bord, des registres de factures et des modules d'administration.
3. **Maintien de l'exhaustivité des tests** :
   - Mise à jour des assertions des tests d'intégration Web UI (`tests.py`) pour refléter les nouveaux intitulés sobres.
   - Les 24 tests unitaires sont validés à 100%.

## Conséquences
- Interface utilisateur élégante, mature et crédible pour les équipes de facturation et la DSI.
- Clarté visuelle et réduction de la fatigue cognitive des opérateurs maritimes.
