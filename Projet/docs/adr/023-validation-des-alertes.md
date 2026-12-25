# ADR 023 : Validation des alertes : confirmer, rejeter avec motif ou corriger l'EPI, historique en ajout seul

Date : 24/12/2026 · Auteur : Moufti Firdaous

## Contexte
Le CDC (§4, §6) demande que le responsable HSE puisse **confirmer, rejeter ou corriger** chaque alerte, avec un commentaire, et que **chaque décision soit conservée avec sa date**. Il ne définit pas « corriger ». Les statistiques (taux de conformité, EPI les plus manquants) et l'évaluation (précision des alertes) dépendent de ces décisions : elles doivent être sans ambiguïté.

## Options étudiées

| Question | Options | Critère décisif |
|---|---|---|
| Sens de « corriger » | (a) toute modification de l'alerte · (b) **non-conformité réelle, mais mauvais EPI signalé** | (b) se distingue nettement du rejet : une correction **compte** dans les statistiques (avec l'EPI corrigé), un rejet **non** |
| Rejet | (a) rejet libre · (b) **rejet avec motif obligatoire** dans une liste fermée | (b) permet d'analyser les fausses alertes (CDC §9) : EPI porté non détecté (modèle), mauvaise association (pipeline), pas une personne (détection) |
| Historique | (a) statut modifié sur place · (b) **table de décisions en ajout seul** + statut courant | (b) garde chaque décision et son auteur, même si le HSE change d'avis |
| Protection de l'historique | (a) règle dans le code seulement · (b) **trigger PostgreSQL** qui refuse toute modification | (b) protège aussi contre le SQL écrit à la main |

Mesures (Intel i5-10300H, PostgreSQL 16, 1 000 alertes) : une validation (décision + statut + relecture du détail) prend **6,3 ms** en médiane ; la liste filtrée (zone + EPI, page de 20) **2,6 ms**.

## Décision
- `POST /api/alerts/{id}/validations`, réservé au rôle `hse` (l'administrateur ne valide pas, CDC §2).
- `confirmed` : l'EPI manque vraiment. `rejected` : fausse alerte, avec `reject_reason` parmi `ppe_worn_not_detected`, `wrong_association`, `not_a_person`, `other` (commentaire obligatoire). `corrected` : `corrected_ppe` différent de l'EPI signalé.
- La décision est **ajoutée** à `alert_validations` et `alerts.status` (et `corrected_ppe`) est mis à jour **dans la même transaction**. L'EPI signalé par le système (`ppe`) n'est jamais modifié.
- Les règles de cohérence sont vérifiées trois fois : par Pydantic (message clair, `422`), par le code métier (EPI corrigé ≠ EPI signalé), et par les contraintes `CHECK` de la base (filet de sécurité).

## Conséquences
- Statistiques sans ambiguïté : alertes `confirmed` et `corrected` comptées avec l'**EPI effectif** (`corrected_ppe`, sinon `ppe`), alertes `rejected` exclues, alertes `pending` affichées à part.
- La part d'alertes rejetées et leurs motifs alimentent l'évaluation de la précision des alertes (piste Hajar) et le réglage des seuils de zone.
- Changer d'avis est toujours possible, sans rien effacer : le détail d'une alerte montre toute la suite des décisions.
- 11 décisions incohérentes refusées par les tests (`tests/test_business_alerts.py`), sans rien enregistrer.
