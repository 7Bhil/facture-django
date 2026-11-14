# Backend Django — Plateforme de Normalisation & Facturation AGL Bénin

Application **Django 5 + Django REST Framework** dédiée à l'ingestion des classeurs Excel ALIS/RECAP, au contrôle fiscal et à la normalisation électronique auprès de l'API **e-MECeF / SyGMEF v1.0 (DGI Bénin)** pour **AGL Bénin**, **SOCOPAO** et les armateurs représentés (**COSCO**, **OOCL**, **GSL**, **MUO**).

---

## Architecture Modulaire (`django_facture/`)

```text
django_facture/
├── config/                     # Settings (.env, APPEND_SLASH=False, CORS, DRF, DB), urls.py
├── apps/
│   ├── core/                   # Résolution stricte des 6 entités, garde-fou X-Unlock-Code, AuditLog
│   ├── invoices/               # Modèles Facture (schéma factures_v2), FactureItem, Client, CatalogItem
│   ├── mecef/                  # Client HTTP e-MECeF DGI, machine à états 2 phases, avoirs FA/EA
│   ├── excel_parser/           # Parsing ALIS openpyxl (multi-fichiers, coscoSplit) & export RECAP
│   └── pdf_service/            # Génération PDF A4 certifié (ReportLab + QR Code DGI)
├── media/                      # Fichiers générés temporaires
└── static/                     # Ressources statiques
```

---

## Règles Critiques d'Implémentation

1. **Groupes Fiscaux DGI** : Prestations taxables = **Groupe B (18%)** ; Débours maritimes (ISPS, Timbre fiscal, CNCB, DTMFL) = **Groupe F (Réserve / 0%)** ; Export = **Groupe C (0%)**.
2. **Transactions & Concurrence** : Ne jamais englober les appels réseau DGI dans un `@transaction.atomic` unique. Utiliser 2 transactions courtes (`EN_ATTENTE` + `dgi_uid` après `POST /api/invoice`, puis `NORMALISE` après `PUT /confirm`) et un verrou SQL `select_for_update()` sur l'unicité composite `(entity, dossier_ref, invoice_type)`.
3. **Sécurité Multi-Workers** : Compteur anti-bruteforce `X-Unlock-Code` (5 échecs / 15 min → `429`) partagé via `DatabaseCache` et comparaison SHA-256 via `hmac.compare_digest`.
4. **Compatibilité React** : `APPEND_SLASH = False` pour préserver les routes `POST` sans slash final (`/api/normalize`, `/api/excel/parse-alis`, etc.).

---

## Démarrage Rapide (Environnement Python)

```bash
# Créer et activer l'environnement virtuel
python3 -m venv .venv
source .venv/bin/activate

# Installer les dépendances
pip install django djangorestframework django-cors-headers openpyxl reportlab qrcode pillow requests python-dotenv

# Appliquer les migrations et lancer les tests
python3 manage.py migrate
python3 manage.py test

# Démarrer le serveur de développement
python3 manage.py runserver 0.0.0.0:8000
```

---

## Références

- Plan d'architecture fiabilisé : [`../repo_facture/PLAN_MIGRATION_DJANGO_FIABILISE.md`](../repo_facture/PLAN_MIGRATION_DJANGO_FIABILISE.md)
- Documentation des API (MD & PDF) : [`../DOCUMENTATION_API_FACTURATION_AGL.md`](../DOCUMENTATION_API_FACTURATION_AGL.md) / [`../DOCUMENTATION_API_FACTURATION_AGL.pdf`](../DOCUMENTATION_API_FACTURATION_AGL.pdf)
# facture-django
