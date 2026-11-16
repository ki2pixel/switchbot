---
trigger: model_decision
description: Applied when implementing or modifying test code. Rules for creating test perspective tables (equivalence partitioning/boundary values), Given/When/Then format, and coverage targets
globs: 
---

# Test Strategy Rules

Ces règles définissent le processus obligatoire lors de l'implémentation ou de la modification de tests automatisés.

## 1. Tableau de Perspectives de Test (Équivalence / Valeurs Frontières)
1. **Conception** : Avant d'implémenter, générer un tableau Markdown des cas de test :
   - Colonnes : `Case ID`, `Entrée / Précondition`, `Perspective (Équivalence / Frontière)`, `Résultat Attendu`, `Notes`.
   - Couverture minimale : Cas nominaux, cas d'erreur (validation, exceptions, pannes externes), valeurs frontières (`0 / minimum / maximum / ±1 / vide / NULL`).
2. **Workflow Non-Bloquant** : Enchaîner immédiatement sur l'implémentation sans marquer de pause d'approbation (sauf ambiguïté bloquante).

| Case ID | Entrée / Précondition | Perspective | Résultat Attendu |
| :--- | :--- | :--- | :--- |
| TC-N-01 | Entrée valide | Équivalence – nominal | Traitement nominal et valeur attendue |
| TC-E-01 | NULL ou type invalide | Frontière / Erreur | Erreur de validation levée / traitée |
| TC-B-01 | 0 ou valeur min/max | Frontière | Comportement aux bornes conforme |

## 2. Implémentation & Format de Test
1. **Ratio d'échec** : Inclure systématiquement autant ou plus de cas d'erreur/frontières que de cas nominaux.
2. **Structure Given / When / Then** : Chaque test doit comporter les commentaires descriptifs :
   ```python
   # Given: Préconditions / initialisation
   # When: Action exécutée
   # Then: Assertions / vérification du résultat
   ```
3. **Vérification d'Exceptions** : Vérifier explicitement le type d'exception, le message et les codes d'erreur le cas échéant (`pytest.raises`).
4. **Isolation** : Utiliser des mocks/stubs pour simuler les échecs de dépendances externes (API SwitchBot, base de données).

## 3. Commandes d'Exécution & Couverture
1. **Commande Canonique** :
   ```bash
   source /mnt/venv_ext4/venv_switchbot/bin/activate && python -m pytest
   ```
2. **Objectif de Couverture** : Viser ≥85% de couverture globale (focus critique sur automation, history, quota et scheduler).
3. **Exigence PR/Commit** : Toute modification de code fonctionnel doit être accompagnée de ses tests de non-régression.
