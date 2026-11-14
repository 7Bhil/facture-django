# ADR 0001 : Architecture Django 5 et Machine a Etats e-MECeF en 2 Phases

- **Statut** : Accepte
- **Date** : 2026-11-14

## Contexte
La migration du backend de reference Node.js/Express (`repo_facture/server`) vers Django 5 + DRF (`django_facture`) necessite une garantie stricte de non-regression fiscale (DGI e-MECeF Benin) et de resilience transactionnelle en environnement multi-workers (Gunicorn).

## Decisions Architecturales
1. **Transactions DB Courtes en 2 Phases (Hors Appels Reseau DGI)** :
   - Interdiction d'englober `POST /api/invoice` et `PUT /api/invoice/{uid}/confirm` dans un `@transaction.atomic` unique.
   - Une premiere transaction courte enregistre `status='EN_ATTENTE'` et `dgi_uid` juste apres `POST /api/invoice`.
   - En cas d'echec reseau a l'etape `/confirm`, la trace `EN_ATTENTE` est conservee pour annulation automatique a la relance.
2. **Verrouillage & Anti-Bruteforce Partages en Base** :
   - Remplacement des structures memoire (`Set`, `Map`) par `UniqueConstraint(fields=['entity', 'dossier_ref', 'invoice_type'])` avec `select_for_update()`, et modele `UnlockAttempt` pour le compteur anti-bruteforce `X-Unlock-Code` (5 essais / 15 min).
3. **Nomenclature Fiscale DGI Exacte & Multi-Entites** :
   - Prestations taxables en Groupe `B` (18%) et debours maritimes en Groupe `F` (`RESERVE`, 0%).
   - Resolution stricte des 6 entites (`AGL`, `COSCO`, `SOCOPAO`, `OOCL`, `GSL`, `MUO`) sans repli silencieux.
   - `APPEND_SLASH = False` pour compatibilite directe avec les requetes `POST` du client React.

## Consequences
- Zero requete orpheline sur la passerelle DGI et fonctionnement fiable sous plusieurs processus workers.
- Couverture de parite complete via les tests automatises `apps.excel_parser` et `apps.mecef`.
