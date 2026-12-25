# ADR 009 : garder v0 comme modèle C1 après l'évaluation sur SH17

Date : 24/12/2026 · Auteur : Benhima Hajar

## Contexte
L'ADR 003 a déclaré v0 modèle final sur la foi du test du dataset (mAP@50 0,901 contre 0,836 pour la baseline). Le 23 décembre, l'évaluation de la conformité sur le jeu de test indépendant SH17 (ADR 008, 70 situations) a montré l'inverse : v0 fait moins bien que la baseline, surtout sur le gilet, car il prend les vêtements de couleur vive pour des gilets. Un run v1 a été entraîné le 24 décembre pour corriger ce défaut. Il faut choisir le modèle de l'application et du rapport, à deux jours du rendu.

## Options étudiées
Mesures sur SH17, zone chantier (`docs/compliance_eval.md`), et sur le test du dataset (`docs/model_runs.md`) :

| Option | Recall non-conformités (chantier) | Précision | Recall casque absent | Recall gilet absent | mAP@50 test dataset | CPU / image |
|---|---|---|---|---|---|---|
| Baseline SafetyVision (ADR 002) | **0,896** | 0,896 | 0,731 | **0,970** | 0,836 | 409 ms |
| **v0** (ADR 003) | 0,708 | **0,919** | **0,808** | 0,636 | **0,901** | **121 ms** |
| v1 : v0 + RF100 (exemples négatifs) | 0,771 | 0,881 | 0,615 | 0,818 | 0,898 | 121 ms |

v1 a été conçu **après** avoir vu les erreurs de v0 sur SH17 : ses chiffres SH17 sont optimistes. Zone entrepôt (gilet seul) : baseline 0,970, v0 0,636, v1 0,818.

## Décision
**v0 reste le modèle C1** (`models/ppe_best.pt`) et le résultat officiel du rapport.
- v1 corrige une partie du gilet mais fait reculer le casque de 19 points ; son gain est mesuré sur un jeu déjà consulté, on ne peut donc pas le présenter comme un résultat de test.
- La baseline est meilleure sur SH17, mais elle est 3,4 fois plus lente sur CPU (deux modèles) et plus faible sur le casque. La remettre dans l'application à deux jours du rendu obligerait le pipeline vision à revalider ses seuils.
- Les chiffres sont présentés tels quels : **l'objectif du CDC (+5 points de Recall face à la baseline) n'est pas atteint**.

## Conséquences
- Le rapport présente le résultat négatif, son explication (un seul dataset d'entraînement, vêtements colorés pris pour des gilets) et l'essai v1 comme piste.
- En démo, éviter de présenter un vêtement orange ou rouge sans gilet comme exemple : c'est le cas que v0 rate le plus. Le montrer plutôt comme limite connue.
- Pour une version suivante : équilibrer les données ajoutées pour ne pas perdre le casque, puis mesurer sur un **nouveau** jeu de test (SH17 a déjà servi).
- Les poids v1 restent hors de Git (`models/ppe_best_v1_from_v0_rf100_e40.pt`, reproductibles avec `notebooks/finetune_yolo_v1_colab.ipynb`).
