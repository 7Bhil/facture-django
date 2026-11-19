# 10. Persistance intégrale du payload RECAP et fidélité de restitution Excel

Date : 19 Novembre 2026
Statut : Accepté

## Contexte
Lors du téléchargement des classeurs de synthèse `recap.xlsx` depuis l'interface ou l'API (`/api/invoices/<id>/recap`), le système essayait de recalculer rétroactivement les rubriques de la Table 1 (ISPS, Échange BL, Administrative Docs, Lettre de garantie) à partir des seules lignes fiscales stockées dans la base de données.
Cette déduction empirique créait une divergence comptable majeure sur les dossiers complexes (ex. connaissement `COSU6502899980` généré avec 58 542 F au lieu de 67 319 F et 85 285 F réels). De plus, la ligne de TVA / Prestation ne respectait pas la charte visuelle standard attendue (texte gras noir sur fond bleu de synthèse).

## Décision
1. Ajouter un champ `payload_recap = models.JSONField(blank=True, null=True)` sur le modèle `Facture` pour persister l'intégralité du dictionnaire d'extraction ALIS dès l'importation initiale.
2. Mettre à niveau le générateur de récapitulatifs (`apps/excel_parser/recap_generator.py`) pour injecter directement les montants exacts de la Table 1 (`redevanceIsps`, `echangeConnaissement`, `adminDocsFee`, `lettreGarantie`, etc.) sans altération ni calcul inverse.
3. Appliquer sur la ligne 11 (*TVA / Prestation*) la même mise en forme que la ligne 10 (*Total*) : surlignage bleu et police en gras noir (`bold=True`, `color='000000'`).
4. Rétro-migrer les 2 653 factures existantes en base en réinjectant leurs payloads RECAP d'origine.

## Conséquences
- Restitution 100% fidèle au franc près de l'ensemble des montants des feuilles RECAP téléchargées depuis n'importe quel écran.
- Alignement esthétique et réglementaire parfait du tableau de gauche de répartition COSCO.
- Préservation de l'intégrité de la base de données avec migration Django traçable (`0005_facture_payload_recap`).
