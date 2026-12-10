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
| v0 | YOLO11n | 60 | Construction-PPE | ⏳ | ⏳ | | À lancer sur Colab (`notebooks/finetune_yolo_colab.ipynb`) |
