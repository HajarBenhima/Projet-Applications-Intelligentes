# Évaluation de la conformité — baseline vs approche améliorée

> Piste 🟦 Hajar · scripts prêts le 22 décembre 2026 · évaluation lancée le 23 décembre sur le jeu de test SH17 (70 situations, `docs/annotation_protocol.md` §9), annotations figées avant de voir les prédictions.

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

Jeu de test : 70 situations (images publiques SH17, `docs/adr/008-jeu-de-test-public-sh17.md`), relues par Hajar, contrôle croisé à l'aveugle sur 10 situations (accord 100 % sur l'état de référence en zone chantier). Les annotations n'ont pas été modifiées après le calcul. Fichiers : `evaluation/results/compliance_chantier.json`, `compliance_entrepot.json`.

### Zone chantier (casque + gilet) · référence : 18 conformes, 48 non conformes, 4 incertains

| | Baseline | Améliorée | Objectif CDC |
|---|---|---|---|
| **Recall des non-conformités** | **0,896** | 0,708 | ≥ 0,90 · +0,05 vs baseline |
| Précision | 0,896 | **0,919** | ≥ 0,75 |
| F1 | **0,896** | 0,800 | |
| Taux d'incertains | 0,114 | 0,171 | |
| Personnes manquées | 0,057 | 0,057 | |
| Recall casque absent | 0,731 | **0,808** | |
| Recall gilet absent | **0,970** | 0,636 | |

### Zone entrepôt (gilet seul) · référence : 33 conformes, 33 non conformes, 4 incertains

| | Baseline | Améliorée |
|---|---|---|
| **Recall des non-conformités** | **0,970** | 0,636 |
| Précision | **0,865** | 0,840 |
| F1 | **0,914** | 0,724 |
| Taux d'incertains | 0,114 | 0,143 |

### Lecture

- **L'objectif de +5 points de Recall n'est pas atteint** : l'approche améliorée perd 18,8 points en zone chantier et 33,4 points en zone entrepôt. Seule la précision dépasse les objectifs du CDC dans les deux approches.
- **Les deux zones donnent bien des résultats différents** (critère du CDC) : même pipeline, mêmes images, états de référence et prédictions différents selon les EPI exigés.
- **Le casque progresse** (+7,7 points de recall), comme sur le test du dataset (`docs/model_card.md`).
- **Le gilet chute** : sur les 11 non-conformités de gilet ratées par l'approche améliorée en zone entrepôt, 5 sont prédites conformes et 6 incertaines.
  - *Conformes à tort* : le modèle affiné détecte un gilet avec une confiance élevée sur des vêtements **vivement colorés sans bandes** (polo rouge 0,81 sur `sh17_037`, tee-shirt orange 0,72 sur `sh17_066`) ou sur une veste de pompier à bandes (0,44 sur `sh17_051`). Il a appris « torse de couleur vive = gilet », ce qui est exactement le piège des faux EPI.
  - *Incertaines* : une détection de gilet faible (0,13 à 0,34) sur des vêtements orange ou de travail, entre le seuil d'inférence (0,10) et le seuil de la zone (0,40) ; la règle C2 rend alors la personne incertaine au lieu de non conforme.
- **Pourquoi l'écart avec le test du dataset** (mAP50 0,901 contre 0,836 pour la baseline) : le modèle affiné n'a vu qu'un seul dataset (Construction-PPE), où les gilets sont presque tous de vrais gilets fluo ; SH17 (photos Pexels, ateliers, pompiers, soudeurs) est hors domaine. La baseline SafetyVision a été entraînée sur cinq datasets Roboflow plus variés et généralise mieux sur le gilet.
- **Ce que ce test ne mesure pas** : SH17 ne contient que des images fixes, donc l'analyse temporelle (le second apport de l'approche améliorée) n'intervient pas. L'écart mesuré vient uniquement du modèle.

### Run v1, après l'analyse des erreurs (24 décembre)

Pour corriger la confusion gilet / vêtement coloré, v1 repart de v0 et ajoute RF100 construction-safety (1 085 images, personnes en chemise ou tee-shirt de couleur sans gilet annoté ; `docs/model_runs.md`). Les 2 images RF100 identiques à des situations SH17 ont été écartées.

⚠️ **v1 a été conçu après avoir vu les erreurs de v0 sur SH17.** Ses chiffres sur SH17 sont donc optimistes : ce n'est plus un test à l'aveugle. **Le résultat officiel reste celui de v0** (tableaux ci-dessus).

| Zone chantier | Baseline | v0 (officiel) | v1 |
|---|---|---|---|
| **Recall des non-conformités** | **0,896** | 0,708 | 0,771 |
| Précision | 0,896 | **0,919** | 0,881 |
| F1 | **0,896** | 0,800 | 0,822 |
| Taux d'incertains | 0,114 | 0,171 | 0,143 |
| Recall casque absent | 0,731 | **0,808** | 0,615 |
| Recall gilet absent | **0,970** | 0,636 | 0,818 |

| Zone entrepôt | Baseline | v0 (officiel) | v1 |
|---|---|---|---|
| **Recall des non-conformités** | **0,970** | 0,636 | 0,818 |
| Précision | **0,865** | 0,840 | 0,818 |
| F1 | **0,914** | 0,724 | 0,818 |

Sur le test du dataset (200 images Construction-PPE), v1 reste au niveau de v0 : mAP50 0,898 contre 0,901, mAP50-95 0,707 contre 0,721 (`evaluation/results/detection_v1_test.json`).

**Lecture :**
- Les exemples négatifs marchent pour le **gilet** : +18 points de recall par rapport à v0 (0,636 → 0,818), sans perte sur le test du dataset.
- Mais le **casque recule** (0,808 → 0,615) : v1 voit plus souvent un casque là où il n'y en a pas. C'est un nouvel effet de bord des données ajoutées, à analyser.
- **Ni v0 ni v1 n'atteignent la baseline sur SH17.** L'objectif de +5 points de Recall n'est pas atteint.
- v1 n'est pas retenu comme C1 : son gain est mesuré sur un jeu déjà consulté, et il dégrade le casque.

### Ce qu'on en fait

- Les seuils n'ont pas été réglés sur ce jeu de test (ce serait tricher). Les chiffres ci-dessus sont ceux du rapport.
- Piste d'amélioration en partie testée (v1 ci-dessus) : les exemples négatifs corrigent une partie du gilet. La suite serait d'équilibrer les données pour ne pas perdre le casque, puis de mesurer sur un **nouveau** jeu de test, pas sur SH17 qui a déjà servi.
- Pour la démo et l'application, le choix du modèle se discute : le modèle affiné est meilleur sur le casque et plus rapide sur CPU (121 ms contre 409 ms), la baseline est meilleure sur le gilet hors domaine.
