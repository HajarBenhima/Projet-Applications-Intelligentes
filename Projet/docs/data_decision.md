# Décision sur les données et la baseline — piste 🟦 Hajar

> Statut : brouillon du 6 décembre 2026, à présenter au checkpoint du mercredi 9.

## 1. Dataset principal : Construction-PPE (Ultralytics)

Audit lancé localement avec `training/audit_dataset.py` (résultat complet : `evaluation/audit_construction_ppe.json`).

| Élément | Constat |
|---|---|
| Version | Novembre 2026 (Ultralytics), téléchargée depuis `github.com/ultralytics/assets/releases/download/v0.0.0/construction-ppe.zip` |
| Licence réelle | **CC BY 4.0** (fichier `LICENSE.txt` de l'archive) — attribution obligatoire dans le rapport |
| Images | 1 000 : 800 train · 200 val · pas de test officiel |
| Classes | 12 : helmet, gloves, vest, boots, goggles, Person, no_helmet, no_goggle, no_gloves, no_boots, forklift, no_vest |
| Qualité | 0 label manquant, 0 label vide, 0 ligne mal formée, 0 doublon exact entre train et val |
| Boîtes utiles (train + val) | Person 2 443 · vest 1 816 · helmet 1 576 |

> ⚠️ Certaines pages traduites de la documentation Ultralytics décrivent encore l'ancienne version (1 416 images, 11 classes, AGPL-3.0). Les chiffres ci-dessus viennent de l'archive réellement téléchargée.

## 2. Harmonisation et split (`training/prepare_dataset.py`)

- Classes gardées : `Person → 0 person`, `helmet → 1 helmet`, `vest → 2 vest`. Les autres classes, y compris `no_helmet` et `no_vest`, sont retirées : l'absence d'un EPI est déduite par l'association EPI/personne (piste Manal), pas par le détecteur.
- `test` = le `val` officiel (200 images), réservé à l'évaluation finale.
- `train` / `val` = le `train` officiel découpé 85 / 15, graine 42.
- Pas d'identifiant de séquence dans le dataset : split **par image**. Doublons exacts (MD5) vérifiés : aucun.

| Split | Images | person | helmet | vest |
|---|---|---|---|---|
| train | 680 | 1 680 | 1 098 | 1 263 |
| val | 120 | 282 | 184 | 213 |
| test | 200 | 481 | 294 | 340 |

## 3. Sources complémentaires

| Source | Statut | À vérifier |
|---|---|---|
| SH17 | ⏳ non auditée | Nombre d'images, classes, licence |
| Kaggle PPE Unified V1 | ⏳ non auditée | Nombre d'images, classes, licence |
| Hugging Face (1–2 jeux) | ⏳ non auditée | Nombre d'images, classes, licence |

**Décision provisoire :** on entraîne la v0 sur Construction-PPE seul. Une source complémentaire ne sera ajoutée que si le Recall de `helmet` ou `vest` sur `val` reste insuffisant, et seulement si sa licence le permet.

## 4. Baseline (modèle public sans fine-tuning)

| | |
|---|---|
| Casques et gilets | **SafetyVision YOLOv8 v2** (YOLOv8s), Hugging Face `ayushgupta7777/safetyvision-yolov8`, `v2/best.pt`, AGPL-3.0 |
| Données d'entraînement | 5 jeux Roboflow Universe (80 304 images), pas Construction-PPE → pas de fuite vers notre test |
| Personnes | **YOLO11n COCO** (classe `person`) |
| Script | `training/baseline_predict.py` (sortie au format C1) |

**Pourquoi deux modèles :** sur les 200 images de test, SafetyVision (conf 0.25) ne sort que **15** boîtes `Person` pour **481** dans la vérité terrain, alors qu'il sort 236 `Hardhat` (294 attendus) et 285 `Safety Vest` (340 attendus). Sans personnes, l'association EPI/personne est impossible ; on prend donc les personnes d'un YOLO COCO standard.

Candidats écartés :

| Modèle | Raison |
|---|---|
| `keremberke/yolov8m-protective-equipment-detection` | Pas de classe vest ni person ; mAP@50 de validation déclaré 0,27 |
| `killuminati1/construction-ppe-yolov8` | 19 classes, pas de classe person (seulement `Worker`), données mal documentées |
| `melihuzunoglu/ppe-detection` | Données « custom » non décrites, aucune métrique publiée |
| `Nexus3/yolov8n-ppe-detection-6classes` | Aucune métrique ni usage, 0 téléchargement |

## 5. Points à décider ensemble (checkpoint du 9)

- Valider la baseline « SafetyVision + YOLO11n COCO ».
- Licence AGPL-3.0 de SafetyVision et d'Ultralytics : acceptable pour un projet académique, à mentionner dans le rapport.
