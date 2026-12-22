# Évaluation de la conformité — baseline vs approche améliorée

> Piste 🟦 Hajar · scripts prêts le 22 décembre 2026, à lancer dès que le jeu de test filmé est annoté (`docs/annotation_protocol.md`).

Métrique principale du CDC : **Recall des non-conformités** au niveau de la personne. Objectifs : Recall ≥ 90 %, précision ≥ 75 %, et **+5 points de Recall** par rapport à la baseline.

## Les deux approches comparées

| | Baseline (CDC §6) | Approche améliorée |
|---|---|---|
| Modèle EPI | SafetyVision YOLOv8s pré-entraîné, **sans fine-tuning** | `models/ppe_best.pt` (C1 final, `docs/model_card.md`) |
| Décision en vidéo | **image par image** : état le plus fréquent de la personne sur l'intervalle | **analyse temporelle** : non conforme dès qu'une alerte persistante est émise |
| Personnes, suivi, association, règles de zone | identiques (pipeline `src/vision`) | identiques |

L'écart mesuré vient donc du fine-tuning et de l'analyse temporelle. Le suivi est gardé dans la baseline pour pouvoir rattacher chaque personne à sa situation annotée.

## Procédure

```bash
# 0. Vérifier les annotations de chacune
python evaluation/check_annotations.py evaluation/test_set/annotations_hajar.csv --media data/test_set/hajar

# 1. Lancer le pipeline sur tous les fichiers annotés, pour chaque approche et chaque zone
python evaluation/run_pipeline.py evaluation/test_set/annotations_*.csv --approach baseline --zone chantier
python evaluation/run_pipeline.py evaluation/test_set/annotations_*.csv --approach improved --zone chantier

# 2. Comparer aux annotations
python evaluation/eval_compliance.py evaluation/test_set/annotations_*.csv \
    --pred baseline=evaluation/results/predictions_baseline_chantier.json \
    --pred improved=evaluation/results/predictions_improved_chantier.json \
    --zone chantier
```

- Les images et vidéos sont lues dans `data/test_set/<membre>/` (jamais dans Git).
- Recommencer avec `--zone entrepot` pour vérifier que deux zones aux règles différentes donnent des résultats différents (critère du CDC).
- Résultats : `evaluation/results/compliance_<zone>.json` (résumé + détail par situation).

## Règles de calcul (`evaluation/eval_compliance.py`)

1. **Retrouver la personne :** dans l'image, ou sur la frame analysée la plus proche de `t_ref_s` (à 0,5 s près), la boîte prédite ayant le meilleur IoU avec la boîte annotée, s'il est ≥ 0,5. Sinon la situation est **manquée**.
2. **État prédit :** règle C2 du résumé de session. `non_compliant` si la personne a déclenché une alerte pendant l'intervalle annoté (avec 1 s de marge après la fin, le temps de la persistance) ; sinon l'état le plus fréquent sur ses frames de l'intervalle.
3. **État de référence :** déduit des EPI annotés et des EPI obligatoires de la zone (`reference_state`, même règle que le module de conformité).
4. **Mesures** (positif = non conforme) :
   - **Recall** = TP / (TP + FN). Une situation non conforme prédite `uncertain`, `compliant` ou manquée est un FN.
   - Précision = TP / (TP + FP), F1.
   - Matrice de confusion référence × prédiction, avec la colonne `missed`.
   - **Taux d'incertains** et taux de personnes manquées, comptés à part comme le demande le CDC.
   - Rappel par EPI : parmi les EPI obligatoires annotés `absent`, part signalée (alerte ou EPI manquant sur au moins la moitié des frames).

La précision mesurée ici est celle des **situations** déclarées non conformes. La précision des alertes au sens du HSE (alertes confirmées / alertes émises) se mesurera dans l'application, à partir des validations (C6).

## Vérifications

- 11 tests unitaires (`tests/test_hajar_compliance.py`) sur annotations et prédictions fictives : appariement, intervalle des alertes, zones, matrice, objectif +5 points.
- Essai de bout en bout le 22 déc. sur 8 images du test Construction-PPE et 1 vidéo fabriquée, avec les vrais modèles : les deux approches tournent (≈ 1 s par image sur CPU), toutes les personnes sont retrouvées. Les chiffres de cet essai n'ont aucune valeur (annotations déduites automatiquement des labels) et ne sont pas conservés.

## Résultats

*À compléter après l'annotation du jeu de test.*
