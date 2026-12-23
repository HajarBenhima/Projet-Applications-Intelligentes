# ADR 002 : baseline = SafetyVision pour les EPI + YOLO11n COCO pour les personnes

Date : 10/12/2026 · Auteur : Benhima Hajar

## Contexte
Le CDC (§6) demande une baseline : un YOLO pré-entraîné **déjà capable de détecter casques et gilets**, utilisé sans fine-tuning. Elle doit aussi détecter les personnes, sinon l'association EPI/personne est impossible.

## Options étudiées
| Modèle public | Classes utiles | Mesure ou problème |
|---|---|---|
| **SafetyVision YOLOv8s v2** (`ayushgupta7777/safetyvision-yolov8`, AGPL-3.0) | Hardhat, Safety Vest, Person | Sur nos 200 images de test (conf 0,25) : 236 casques pour 294, 285 gilets pour 340, mais **15 personnes pour 481** |
| `keremberke/yolov8m-protective-equipment-detection` | ni vest ni person | mAP@50 de validation déclaré 0,27 |
| `killuminati1/construction-ppe-yolov8` | pas de person (`Worker`) | données mal documentées |
| `melihuzunoglu/ppe-detection` | ? | données non décrites, aucune métrique |
| YOLO11n COCO | person seulement | ne connaît pas les EPI (refusé seul par le CDC) |

## Décision
Deux modèles : SafetyVision v2 pour `helmet` et `vest`, YOLO11n COCO pour `person` (`training/baseline_predict.py`, sortie au format C1). SafetyVision a été entraîné sur 5 jeux Roboflow (80 304 images), pas sur Construction-PPE : pas de fuite vers notre test.

## Conséquences
- Baseline sur le test (200 images) : mAP@50 **0,836**, mAP@50-95 0,513 ; rappel casque 0,646, gilet 0,818, personne 0,834. Le casque est le point faible.
- Deux modèles à enchaîner : 409 ms par image sur CPU (contre 121 ms pour notre modèle).
- Licence AGPL-3.0 (SafetyVision et Ultralytics) : acceptable pour un projet académique, à citer.
- La même baseline sert à l'évaluation de la conformité (`evaluation/run_pipeline.py --approach baseline`).
