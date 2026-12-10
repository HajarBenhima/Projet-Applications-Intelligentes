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

Audit sur documentation (10 décembre 2026) : README, fiche du dataset et article associé. Les archives n'ont pas été téléchargées (Kaggle demande un compte ; SH17 pèse plusieurs Go).

| Source | Images | Classes utiles pour nous | Licence | Points d'attention |
|---|---|---|---|---|
| **SH17** (`ahmadmughees/SH17dataset`, Kaggle `mugheesahmad/sh17-dataset-for-ppe-detection`) | 8 099 · 75 994 boîtes · 17 classes | `Person`, `Helmet`, `Safety-vest` ✅ | **CC BY-NC-SA 4.0** (README) + licence Pexels pour les images ; Zenodo marqué « restricted » | Images d'**usines** (manufacturing), très haute résolution (min. 1920×1002) : domaine différent des chantiers. Usage académique OK, pas commercial, partage à l'identique. |
| **PPE-Unified** (Kaggle `quocdatlam/ppe-unified-v1`) | 17 951 · 51 179 boîtes · 12 classes | 6 paires conforme / violation ; présence d'une classe `person` **non confirmée** | CC BY 4.0 (dépôt GitHub du benchmark) | Les auteurs publient un **erratum** : la v1 contient des quasi-doublons entre train et test. La remplace la **v1.1** (Kaggle `ppe-unified-v1fix-v11`). Ne pas utiliser la v1. Leur test zéro-shot sur SH17 perd 70 à 88 points de mAP : un changement de domaine impose un fine-tuning. |
| **Hugging Face** `min0619/ppe-dataset` | 15 500 · 60 991 boîtes | `helmet`, `vest` (+ `head` = tête sans casque) ; **pas de `person`** | MIT déclarée, mais origine des images non indiquée | Probable regroupement de jeux Roboflow : licence réelle invérifiable. |
| **Hugging Face** `Voxel51/hard-hat-detection` | 1 000 à 10 000 | casque uniquement | CC0 1.0 | Pas de gilet ni de personne. |

**Décision :**
- La **v0** est entraînée sur **Construction-PPE seul** : licence claire (CC BY 4.0), même domaine (chantiers), les trois classes présentes.
- Si le Recall de `helmet` ou `vest` sur `val` reste insuffisant après la v0, la source complémentaire sera **SH17** : seule source vérifiée qui a les trois classes, et sa licence permet notre usage académique. Ses images seront ajoutées **au train uniquement**, jamais au test, pour que la comparaison avec la baseline reste faite sur le même test.
- PPE-Unified v1 est écarté (fuite train/test reconnue par ses auteurs) ; la v1.1 reste une option à vérifier si SH17 ne suffit pas.
- Les jeux Hugging Face sont écartés : pas de classe `person`, ou licence invérifiable.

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
