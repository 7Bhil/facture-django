# ADR 0012 : Index PostgreSQL sur `lignes_factures` et cache des suggestions de montants

- **Date** : 2026-11-27
- **Statut** : Accepté
- **Portée** : `apps/invoices/models.py`, `apps/invoices/migrations/0006_lignefacture_idx_ligne_code_ttc.py`, `apps/web_ui/views.py`, `templates/web_ui/factures/nouvelle.html`

## Contexte
La saisie manuelle (`/factures/nouvelle`) suggère automatiquement les montants TTC les plus fréquents par code de prestation depuis `lignes_factures` (déjà > 7 700 lignes et appelé à croître fortement en production). Une agrégation `GROUP BY (code, total_ligne_ttc)` exécutée à chaque focus sur un champ montant risquerait d'introduire plusieurs centaines de millisecondes de latence.

## Décision
1. **Index composite PostgreSQL** `idx_ligne_code_ttc` sur `(code, total_ligne_ttc)` via la migration `0006_lignefacture_idx_ligne_code_ttc.py` afin d'accélérer les agrégations par code.
2. **Cache serveur Django** (`web_ui:top_amounts_by_code:v1`, TTL 10 min) stockant le top 5 des montants par code.
3. **Injection directe dans le template** (`TOP_AMOUNTS`) pour une résolution instantanée (0 ms de latence réseau) au focus sur `TTC (F)`, avec fallback AJAX uniquement pour les codes absents du cache local.
4. **Alignement des présets** sur les codes réels ALIS (`REC-ECH-AGL`, `REC-ECH-COS`, `REC-ISPS`, `REC-ISPS-COS`, `REC-LET-AGL`, `REC-LET-COS`, `REC-STAM`, `SUR-*`) avec pré-remplissage du montant le plus fréquent.

## Conséquences
- Latence nulle côté utilisateur sur les suggestions de montants courants.
- Charge PostgreSQL quasi nulle (1 requête indexée toutes les 10 minutes maximum).
- Surcoût d'écriture négligeable pour l'index B-Tree sur deux colonnes scalaires.
