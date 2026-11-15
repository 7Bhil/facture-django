# ADR 0003 : Architecture Full Django Monolithique avec Templates DTL et Tailwind CSS

- **Statut** : Accepte
- **Date** : 2026-11-15

## Contexte
La solution initiale reposait sur une architecture hybride : un backend d'API REST (Django 5) et un frontend separe en React/Vite. L'utilisateur a explicitement demande d'evoluer vers une architecture "Full Django" monolithique avec Tailwind CSS, supprimant la dependance au serveur de build Node.js / Vite en production.

## Decisions Architecturales
1. **Adoption du Moteur de Templates Django (DTL)** :
   - Mise en place d'une application dediee a l'interface utilisateur web (`apps/web_ui/`).
   - Creation d'un layout global `templates/base.html` integrant le design maritime AGL, la navigation principale, et les composants utilitaires Tailwind CSS.
   - Conversion des 3 ecrans metier en templates DTL :
     - Import & Traitement par lot Excel ALIS (`templates/web_ui/import_lot.html`).
     - Saisie rapide & Certification de factures individuelles (`templates/web_ui/speed_entry.html`).
     - Journal des factures normalisees, consultation et telechargement PDF/Recap (`templates/web_ui/journal.html`).
2. **Integration Tailwind CSS Autonome** :
   - Integration via la distribution CSS compilee / CDN Tailwind autonome de haute performance ou assets statiques locaux dedies, sans necessiter de pipeline Node.js lourd pour faire tourner l'application.
3. **Maintien de la Double Interface (Web UI & REST API)** :
   - Les vues Web UI DTL fournissent le rendu HTML direct pour les utilisateurs en navigateur.
   - Les endpoints REST API de `apps/invoices`, `apps/mecef`, `apps/excel_parser` restent pleinement operationnels et testes pour supporter les integrations machine-to-machine, les appels asynchrones (AJAX / Fetch dans les templates) et les flux ReportLab PDF.

## Consequences
- Simplification du deploiement : un seul processus serveur (Gunicorn / Django) heberge a la fois le frontend et le backend.
- Suppression de l'obligation de maintenir l'infrastructure front Node.js / npm en production.
- Couverture de tests enrichie pour valider le code HTTP 200 et le rendu de chaque ecran web.
