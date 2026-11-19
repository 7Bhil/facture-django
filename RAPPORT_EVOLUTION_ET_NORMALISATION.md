# Rapport d'Évolution et Architecture de Normalisation Fiscale (AGL & COSCO)

Date de mise à jour : 19 Novembre 2026  
Branche active : `developp`  
Projet : **Système de Facturation et Certification Fiscale e-MECeF (AGL Bénin)**

---

## 1. Synthèse des Réalisations et Commits Récents

Tous les travaux récents sont validés et enregistrés sur la branche `developp` :

| Commit | Module | Description synthétique |
| :--- | :--- | :--- |
| `68733a7` | **Recap Excel** | Persistance intégrale du `payload_recap` dans `Facture`, fidélité comptable 100% sans calcul inverse, et stylisation de la ligne TVA en gras noir sur fond bleu (ADR-0010). |
| `d86077d` | **MECeF Core** | Résolution résiliente des factures par référence scindée (`COSU...-AGL` / `COSU...-COSCO`) ou numéro brut de BL (`COSU...`) évitant les faux rejets « Nom client obligatoire ». |
| `0711a64` | **Avoirs UI** | Suppression du champ motif réglementaire superflu dans la modale d'émission d'avoir (`FA`/`EA`). |
| `77212d0` | **Normalisées UI** | Ajout de la colonne dédiée « Entité Émettrice » avec badges visuels distincts (`COSCO`, `AGL`, `SOCOPAO`) dans le registre des factures normalisées. |
| `b1d9519` | **En Attente UI** | Consolidation des dossiers COSCO en ligne unique avec boutons d'action dédiés **`Norm. AGL`** et **`Norm. COSCO`**. |
| `f2c682d` | **Backend Invoices** | Scission automatique des dossiers COSCO en deux sous-factures indépendantes en base et régularisation des 744 dossiers existants. |
| `de7e190` | **Recherche Globale** | Recherche instantanée réactive et bouton d'effacement rapide (`X`) sur l'ensemble des 8 barres de recherche de l'application. |

---

## 2. Architecture de Normalisation COSCO vs AGL

### A. Séparation Fiscale Stricte
Chaque connaissement maritime relevant de l'armateur COSCO fait l'objet d'une scission rigoureuse :
1. **Facture AGL (Prestations Agence & Transit)** :
   - Référence : `{BL}-AGL`
   - Émetteur : **AFRICA GLOBAL LOGISTICS BÉNIN**
   - Éléments facturés : Prestations de service AGL (Groupe B, TVA 18%) + Timbre fiscal 3 000 FCFA (Groupe F, 0%).
2. **Facture COSCO (Pour le compte de l'armateur)** :
   - Référence : `{BL}-COSCO`
   - Émetteur : **AFRICA GLOBAL LOGISTICS BENIN POUR LE COMPTE DE COSCO SHIPPING LINES**
   - Éléments facturés : Prestations à reverser armateur (Groupe B, TVA 18%) + Débours portuaire ISPS armateur (Groupe F, 0%).

---

## 3. Configuration des IFU et Jetons Bearer DGI (Dynamique & Modifiable)

Les identifiants fiscaux et jetons d'accès ne sont pas figés en dur dans le code : ils sont persistés dans la table `system_preferences` et pilotables directement via l'interface d'administration.

### A. Configuration Actuelle en Base

```
[Entité AGL BÉNIN]
- IFU Émetteur : 0202430066359
- Raison Sociale : AFRICA GLOBAL LOGISTICS BÉNIN
- Jeton Bearer DGI : Chiffré AES-128 Fernet dans la table `system_preferences`

[Entité COSCO BÉNIN]
- IFU Émetteur : 3202417552675
- Raison Sociale : AFRICA GLOBAL LOGISTICS BENIN POUR LE COMPTE DE COSCO SHIPPING LINES
- Jeton Bearer DGI : Chiffré AES-128 Fernet dans la table `system_preferences`
```

### B. Perspective de Modification et Gestion des Jetons

1. **Interface d'Administration Sécurisée** :
   - URL : `/preferences` (accessible via le menu latéral **Configuration DGI**).
   - Accès : Strictement restreint aux utilisateurs ayant le rôle Administrateur DSI.
   - Sécurité : Toute modification des IFU ou saisie d'un nouveau Token Bearer (AGL ou COSCO) requiert obligatoirement la confirmation du mot de passe de l'administrateur connecté.
   - Chiffrement au repos : Les jetons Bearer sont automatiquement chiffrés avec la clé Fernet (`apps/core/crypto.py`) avant insertion en base PostgreSQL.
2. **Bascule d'Environnement Sandbox / Production** :
   - Sélecteur direct dans l'interface entre :
     - **Développement / Sandbox** : `https://developper.impots.bj/sygmef-emcf`
     - **Production Réelle DGI** : `https://sygmef.impots.bj/emcf`
   - Le moteur résout automatiquement l'URL et les identifiants actifs via `apps/core/entities.py`.
3. **Alertes d'Expiration et de Révocation** :
   - Si un jeton DGI expire ou est révoqué (retour HTTP 401/403 de la DGI), le système suspend immédiatement le traitement en lot et envoie une alerte automatique par email à la DSI (`apps/core/notifications.py`) pour inviter au renouvellement du jeton sur l'interface.
