# Résultats de détection — piste 🟦 Hajar

> Toutes les comparaisons se font avec **`evaluation/eval_detection.py`**, sur le split `test` (200 images, jamais vues à l'entraînement), pour la baseline comme pour chaque modèle fine-tuné.

## Protocole

```bash
python evaluation/eval_detection.py baseline  --split test
python evaluation/eval_detection.py finetuned --weights models/ppe_best.pt --split test
```

- Calcul : appariement glouton par confiance décroissante (style COCO), IoU de 0,50 à 0,95 ; AP sur 101 points de rappel ; seuil de confiance 0,001 pour le mAP.
- Précision et rappel sont donnés à **conf 0,25** et IoU 0,5.
- Résultats JSON dans `evaluation/results/`.
- La sortie de chaque modèle est vérifiée au format C1 (`training/c1_format.py`) avant le calcul.

**Validation du calcul (10 déc.) :** appliqué aux prédictions exactes de `yolo val` (fichier `predictions.json`), le script retrouve les chiffres d'Ultralytics (helmet 0,510 / 0,315 et vest 0,397 / 0,191 identiques ; person 0,338 contre 0,330 en AP@50).

⚠️ **Ne pas comparer avec les chiffres affichés par Colab.** Pour un même modèle, `yolo val` donne des mAP plus bas que `predict` (prétraitement des images différent ; jusqu'à 10 points d'écart sur un modèle peu entraîné). Les chiffres de Colab servent à suivre l'entraînement ; la comparaison avec la baseline se fait toujours avec ce script.

## Baseline (sans fine-tuning) — test

Personnes : YOLO11n COCO · casques et gilets : SafetyVision YOLOv8s v2 (voir `docs/data_decision.md`).

| Classe | Vérités | AP@50 | AP@50-95 | Précision (conf 0,25) | Rappel (conf 0,25) |
|---|---|---|---|---|---|
| person | 481 | 0,921 | 0,737 | 0,966 | 0,834 |
| helmet | 294 | **0,682** | 0,303 | 0,795 | **0,646** |
| vest | 340 | 0,904 | 0,500 | 0,982 | 0,818 |
| **moyenne** | | **0,836** | **0,513** | | |

**Lecture :**
- La baseline est déjà forte sur les personnes et les gilets.
- Le **casque est son point faible** : un tiers des casques est manqué à conf 0,25. C'est là que le fine-tuning doit apporter le plus.
- Objectif du CDC : +5 points de **Recall de non-conformité** (évaluation de la conformité, S3). Côté détection, le modèle fine-tuné devra au minimum dépasser 0,836 de mAP@50 moyen, et surtout le Recall du casque.

## Modèles fine-tunés

| Run | Modèle | Époques | Données | mAP@50 test | mAP@50-95 test | Date | Remarque |
|---|---|---|---|---|---|---|---|
| essai CPU | YOLO11n | 1 | Construction-PPE | 0,47 | 0,24 | 10 déc. | Vérification de la chaîne seulement |
| **v0** | YOLO11n | 60 | Construction-PPE (680 images) | **0,901** | **0,721** | 16 déc. | Colab T4 · meilleure époque (val) : 43 · livré comme C1 v0 → `models/ppe_best.pt` · **déclaré C1 final le 22 déc.** (`docs/model_card.md`) |
| v1 | YOLO11n, repart de v0 | 40 | Construction-PPE + RF100 construction-safety (1 206 images, CC BY 4.0) | 0,898 | 0,707 | 24 déc. | **Non retenu comme C1** : sur SH17, recall gilet 0,636 → 0,818 mais casque 0,808 → 0,615 ; mesuré sur un jeu déjà consulté (`docs/compliance_eval.md`) · Lancé après l'analyse des erreurs sur SH17 (vêtements colorés pris pour des gilets, `docs/compliance_eval.md`) · `notebooks/finetune_yolo_v1_colab.ipynb` · données : `training/prepare_extra.py` (1 085 images ajoutées au train, 119 au val ; 2 images RF100 écartées car ce sont les mêmes photos que `sh17_007` et `sh17_050` du jeu de test, trouvées par dHash + CLIP sur les 1 206 images) |

## v0 — fine-tuné vs baseline (test, 200 images)

| Classe | AP@50 baseline | AP@50 v0 | Δ | AP@50-95 baseline | AP@50-95 v0 | Δ | Rappel baseline | Rappel v0 | Δ |
|---|---|---|---|---|---|---|---|---|---|
| person | 0,920 | 0,940 | +2,0 | 0,737 | 0,763 | +2,6 | 0,834 | 0,898 | +6,4 |
| helmet | 0,682 | **0,841** | **+15,9** | 0,303 | **0,663** | **+36,0** | 0,646 | **0,813** | **+16,7** |
| vest | 0,904 | 0,923 | +1,9 | 0,500 | 0,738 | +23,9 | 0,818 | 0,903 | +8,5 |
| **moyenne** | **0,836** | **0,901** | **+6,6** | **0,513** | **0,721** | **+20,8** | | | |

Rappel et précision à conf 0,25 et IoU 0,5. Résultats bruts : `evaluation/results/detection_{baseline,finetuned}_test.json` ; historique d'entraînement : `evaluation/training_logs/results_v0_yolo11n_e60.csv`.

**Hyperparamètres v0 :** `yolo11n.pt` (pré-entraîné COCO), 60 époques, imgsz 640, batch 16, patience 15, seed 42, `cos_lr`, `close_mosaic=10`, le reste par défaut (Ultralytics). Sur `val`, le mAP@50 plafonne vers 0,90–0,91 à partir de l'époque ~40.

**Vitesse (CPU Intel i9, PyTorch, 30 images du test, conf 0,25) :** v0 **121 ms/image (≈ 8,3 img/s)** contre 409 ms/image (≈ 2,4 img/s) pour la baseline, qui enchaîne deux modèles. Un seul modèle suffit maintenant pour les personnes, les casques et les gilets.

**Lecture :**
- Le gain principal est sur le **casque** (+16,7 points de rappel), le point faible de la baseline. Personnes et gilets progressent aussi : le risque d'une baisse sur `person` (YOLO COCO très fort) ne s'est pas réalisé.
- Les gros gains en mAP@50-95 viennent en partie du **style d'annotation** : v0 a appris des boîtes dessinées comme celles du test (même dataset), alors que la baseline vient d'autres datasets. Ce n'est pas uniquement une meilleure détection.
- ⚠️ **Limite :** le test vient du même dataset que l'entraînement (Construction-PPE). La baseline, elle, est évaluée hors de son domaine. Le vrai juge sera **notre jeu de test filmé** (`docs/annotation_protocol.md`), où les deux approches seront comparées sur le **Recall des non-conformités** (objectif CDC : +5 points).
