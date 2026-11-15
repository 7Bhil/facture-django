# ADR 0004 : Alignement Intégral sur les Spécifications Techniques v2.0 DSI AGL Bénin

- **Statut** : Accepte
- **Date** : 2026-11-15

## Contexte
Le prototype initial s'etait focalise sur la transcription directe du code Node.js/React. Le document officiel de reference de la DSI AGL Bénin (`SPECIFICATIONS_TECHNIQUES_PLATEFORME_FACTURATION_AGL_BENIN.pdf`, version 2.0 du 10.11.2026) exige une architecture applicative d'entreprise beaucoup plus complete et rigoureuse.

## Decisions Architecturales
1. **Modele Utilisateur & Controle d'Acces Rôle-Base (RBAC)** :
   - Mise en place d'un modele utilisateur personnalisé `Utilisateur` (heritant de `AbstractUser`) utilisant l'adresse électronique professionnelle comme identifiant unique.
   - Cloisonnement strict en deux rôles : `FACTURIER` et `ADMIN`.
2. **Refonte du Modèle de Données (MCD Officiel Section 2.7)** :
   - `Client` : Données d'identification (IFU local unique, raison sociale, adresse, contact).
   - `Facture` : Entité pivot (dossier, navire, voyage, date d'arrivée, BL, montants HT, TVA, débours, TTC, utilisateur créateur).
   - `LigneFacture` : Lignes unitaire de prestation ou débours avec `tax_group` ('A' ou 'B').
   - `NormalisationFiscale` : Entité 1..1 avec la facture pour persister les retours fiscaux DGI (`uid`, `nim`, `code_mecef`, `counters`, `date_time`, `qr_code`).
   - `AuditLog` : Traçabilité exhaustive de toutes les transactions et des flux JSON DGI bruts.
   - `SystemConfig` / Préférences : Configuration dynamique en base du Bearer Token DGI et de l'URL e-MECeF sans redémarrage du serveur.
3. **Cycle de Vie Formel de la Facture (Section 2.3.1)** :
   - États : `BROUILLON` -> `EN_ATTENTE` -> `NORMALISE` ou `REJETE`, et `AVOIR_ANNULE`.
4. **Modules Métier & Arborescence Complète (Section 2.8.1)** :
   - `FACTURES` : Importer classeur RECAP, Factures en attente, Registre des factures normalisées, Factures d'avoir.
   - `STATISTIQUES & TABLEAU DE BORD` : Suivi du CA HT, TVA, débours, volume et taux de succès.
   - `HISTORIQUES` : Imports Excel et échanges réseau e-MECeF avec codes HTTP et copies brutes des requêtes/réponses.
   - `PREFERENCES` : Gestion de l'URL et du Bearer Token DGI (réservé Admin).
   - `UTILISATEURS` : Administration des comptes (réservé Admin).
   - `AUTHENTIFICATION` : Connexion, déconnexion, profil et changement de mot de passe.

## Consequences
- Conformité absolue avec le cahier des charges DSI v2.0.
- Traçabilité et auditabilité totales pour la DGI et la DSI AGL Bénin.
