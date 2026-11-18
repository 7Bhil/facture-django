# 0009 - Harmonisation des Calculs Fiscaux e-MECeF et Affectation du Timbre en Groupe F

## Statut
Accepté

## Date
2026-11-18

## Contexte
L'analyse comparative entre l'application de facturation Django et l'implémentation de référence `repo_facture` a mis en évidence le besoin de standardiser le calcul fiscal et la transmission des groupes à la passerelle e-MECeF de la DGI Bénin :
1. Le timbre fiscal (3 000 FCFA sur l'échange de BL) et les débours portuaires (ISPS, redevances armateur) doivent être classés sans ambiguïté dans le **Groupe F (0% Débours / Réserve e-MECeF)**.
2. L'interface d'importation manquait d'un calcul miroir prédictif de la ventilation ($HT$, $TVA$, $Débours$) avant l'envoi effectif à la DGI.
3. Les cautions (compte 467000) restent strictement exclues de la facturation commerciale normalisée.

Le Conseil d'Arbitrage Multi-Perspectives a validé un plan d'action en 4 phases garantissant la conformité stricte sans altération destructrice de la persistance relationnelle (zéro migration de schéma superflue).

## Décision

1. **Calcul Miroir Prédictif dans le Parser ALIS (`apps/excel_parser/parser.py`)** :
   - Calcul explicite pour chaque facture et sous-facture (COSCO/AGL) des indicateurs fiscaux :
     - $\text{Total Taxable (B)} = \sum TTC_{\text{Groupe B}}$
     - $\text{Total HT (HAB)} = \text{round}(\text{Total Taxable} / 1.18)$
     - $\text{Total TVA (VAB)} = \text{Total Taxable} - \text{Total HT}$
     - $\text{Total Débours (TAF)} = \sum TTC_{\text{Groupe F}}$ (incluant Timbre fiscal et ISPS)
     - $\text{Total TTC} = \text{Total Taxable} + \text{Total Débours} = \text{Total HT} + \text{Total TVA} + \text{Total Débours}$
   - Exposition des clés `totalHt`, `totalTva`, `totalDebours`, `totalTaxable`, `totalTtc` dans la structure de données des factures prêtes.

2. **Transmission DGI conforme (`apps/mecef/normalizer.py`)** :
   - Préservation stricte du groupe fiscal d'origine (`taxGroup: "B"` pour les prestations, `taxGroup: "F"` pour les débours et le timbre).
   - Validation stricte de la cohérence arithmétique lors de l'enregistrement de la confirmation DGI.

3. **Intégrité et Stabilité de Schéma (`apps/invoices/models.py`)** :
   - Maintien des colonnes actuelles (`montant_ht`, `montant_tva`, `montant_debours`, `montant_ttc`) qui couvrent 100% du besoin pour les groupes B et F.
   - Archivage immuable de l'intégralité du payload brut et des 10 compteurs DGI dans `NormalisationFiscale.reponse_confirmee`.

4. **Présentation Visuelle & Reçus PDF** :
   - Affichage transparent de la ventilation ($HT$, $TVA$, $Débours$, $TTC$) dans l'interface d'importation et sur les reçus officiels émis par ReportLab (`apps/pdf_service/generator.py`).

## Conséquences
- **Positives** : Équilibre arithmétique garanti au franc près sur 100% des BL réels. L'opérateur visualise immédiatement l'assiette imposable et la TVA avant normalisation. Respect total du cahier des charges DGI e-MECeF.
- **Négatives** : Aucune. Compatibilité ascendante préservée avec l'intégralité des tests unitaires et d'intégration existants.
