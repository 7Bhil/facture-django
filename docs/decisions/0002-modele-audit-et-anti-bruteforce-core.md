# ADR 0002 : Persistance du Journal d'Audit et Protection Anti-Bruteforce en Base

- **Statut** : Accepte
- **Date** : 2026-11-15

## Contexte
La securisation des endpoints sensibles (purge de la base de donnees, deverrouillage de securite via `X-Unlock-Code`) necessite une persistance fiable et partagee entre l'ensemble des workers Gunicorn. L'utilisation d'une structure en memoire volatile ne permet pas de se premunir contre les attaques par force brute redistribuees entre differents processus.

## Decisions Architecturales
1. **Creation de l'application core et de ses migrations initiales** :
   - Mise en place du modele `UnlockAttempt` persistant chaque tentative de saisie du code de deverrouillage avec adresse IP, horodatage et indicateur de succes.
   - Implementation de la verification anti-bruteforce (limite stricte a 5 echecs sur une fenetre glissante de 15 minutes) directement adossee a la base de donnees.
   - Mise en place du modele `AuditLog` pour tracer de maniere immuable les operations critiques d'administration et de maintenance (purge de base, modification sensible).
2. **Resolution Stricte des Entites Emettrices** :
   - Centralisation des configurations des 6 entites maritimes (`AGL`, `COSCO`, `SOCOPAO`, `OOCL`, `GSL`, `MUO`) dans `apps/core/entities.py`.
   - Rejet explicite avec statut HTTP 400 pour tout code entite non reconnu sans recours a une entite par defaut.

## Consequences
- Protection anti-bruteforce resistante au redemarrage des workers et fonctionnelle en environnement distribue.
- Tracabilite comptable et securitaire conforme aux exigences d'audit.
