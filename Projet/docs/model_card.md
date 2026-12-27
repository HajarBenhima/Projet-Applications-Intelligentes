# Fiche du modèle final — détection EPI (C1 final)

> Piste 🟦 Hajar · modèle déclaré **final** le 22 décembre 2026 · détails des runs : `docs/model_runs.md`.

## Identité

| | |
|---|---|
| Fichier | `models/ppe_best.pt` (versionné dans Git) |
| Version | **v0**, entraîné le 16 déc. 2026 (Colab, GPU T4) |
| Architecture | YOLO11n (Ultralytics 8.4), 2,6 M de paramètres, 5,5 Mo |
| SHA-256 | `352e5e5f6a463746f3822726f7052b14efb1315520fb2cecaeda8dbe1d5d8902` |
| Classes (ordre fixe) | 0 `person` · 1 `helmet` · 2 `vest` |
| Entrée | image BGR/RGB quelconque, redimensionnée à 640 px |
| Sortie | liste C1 `{class, bbox: [x1, y1, x2, y2] en pixels, conf}` |

## Usage prévu

- **Prévu :** détecter personnes, casques de chantier et gilets haute visibilité sur des images et vidéos de chantier ou d'entrepôt, pour alimenter le contrôle de conformité de Safety (association EPI/personne, règles de zone, alertes vérifiées par un responsable HSE).
- **Utilisateurs :** le pipeline vision de l'application ; les décisions sont relues par un humain (confirmer / rejeter / corriger).
- **Hors usage :** sanction ou décision disciplinaire automatique ; identification des personnes ; autres EPI (gants, lunettes, harnais, chaussures) ; EPI médicaux ou de pompier ; caméras infrarouges ; personnes très éloignées (au-delà d'environ 10 m). Une absence de détection ne prouve pas l'absence d'un EPI : c'est le pipeline qui décide « non conforme » ou « incertain » selon la visibilité de la zone du corps.

## Pourquoi v0 est le modèle final

- Il dépasse la baseline sur les trois classes, surtout sur le **casque** (+16,7 points de rappel), qui était son point faible.
- Sur `val`, le mAP@50 plafonne vers 0,90–0,91 dès l'époque ~40 sur 60 : relancer plus longtemps sur les mêmes 680 images n'apporterait presque rien.
- Il est déjà intégré dans le pipeline vision (Manal) ; un nouveau modèle à quelques jours de l'intégration (26–29 déc.) imposerait de revalider les seuils.
- Le juge restant n'est pas le mAP mais le **Recall des non-conformités** sur notre jeu de test filmé (`evaluation/eval_compliance.py`).

## Données

| | |
|---|---|
| Dataset | Construction-PPE (Ultralytics, nov. 2026), licence **CC BY 4.0** |
| Classes d'origine | 12, ramenées à 3 (`training/prepare_dataset.py`, voir `docs/data_decision.md`) |
| Découpage | train 680 · val 120 (split officiel `train` découpé 85/15, seed 42) · **test 200** (split officiel `val`, jamais vu à l'entraînement) |
| Doublons | aucun entre les splits (vérifié par hachage des images) |

## Entraînement

Pré-entraîné COCO (`yolo11n.pt`) · 60 époques · imgsz 640 · batch 16 · AdamW (lr0 ≈ 0,0014) · patience 15 · seed 42 · `cos_lr` · `close_mosaic=10` · autres paramètres par défaut. Meilleure époque sur `val` : 43. Courbes : `evaluation/training_logs/results_v0_yolo11n_e60.csv`. Notebook : `notebooks/finetune_yolo_colab.ipynb`.

## Résultats sur le test (200 images)

Calcul : `evaluation/eval_detection.py` (style COCO, AP sur 101 points ; précision et rappel à conf 0,25 et IoU 0,5).

| Classe | Vérités | AP@50 | AP@50-95 | Précision | Rappel |
|---|---|---|---|---|---|
| person | 481 | 0,940 | 0,763 | 0,931 | 0,898 |
| helmet | 294 | 0,841 | 0,663 | 0,879 | 0,813 |
| vest | 340 | 0,923 | 0,738 | 0,933 | 0,903 |
| **moyenne** | | **0,901** | **0,721** | | |

Comparaison avec la baseline (SafetyVision YOLOv8s pour casques et gilets + YOLO11n COCO pour les personnes) :

| | Baseline | v0 final | Écart |
|---|---|---|---|
| mAP@50 | 0,836 | **0,901** | +6,6 pts |
| mAP@50-95 | 0,513 | **0,721** | +20,8 pts |
| Rappel casque | 0,646 | **0,813** | +16,7 pts |
| Rappel gilet | 0,818 | **0,903** | +8,5 pts |
| Rappel personne | 0,834 | **0,898** | +6,4 pts |
| Temps par image (CPU i9, PyTorch) | 409 ms (2 modèles) | **121 ms** | ×3,4 plus rapide |

Résultats bruts : `evaluation/results/detection_{baseline,finetuned}_test.json`.

## Seuil de confiance

Le modèle infère avec un seuil bas (`conf=0.10`) et c'est la **zone** qui fixe le seuil réel (`conf_threshold`, C3 ; 0,40 dans `chantier` et `entrepot`). Précision et rappel sur le test selon le seuil (IoU 0,5) :

| Seuil | person P / R | helmet P / R | vest P / R |
|---|---|---|---|
| 0,10 | 0,843 / 0,927 | 0,759 / 0,833 | 0,858 / 0,927 |
| 0,25 (évaluation) | 0,931 / 0,898 | 0,879 / 0,813 | 0,933 / 0,903 |
| **0,40 (zones)** | **0,955 / 0,882** | **0,947 / 0,793** | **0,959 / 0,891** |
| 0,50 | 0,974 / 0,869 | 0,970 / 0,765 | 0,974 / 0,888 |

- **Effet sur la conformité :** un casque **raté** peut faire déclarer à tort « sans casque » (fausse alerte, que le HSE rejettera) ; un **faux** casque fait manquer une vraie non-conformité (le cas le plus grave pour le CDC). Monter le seuil réduit les faux casques (précision 0,947 à 0,40 contre 0,759 à 0,10) au prix de quelques casques ratés : 0,40 favorise donc le Recall des non-conformités.
- Plage conseillée dans l'administration des zones : 0,25 à 0,60 (C3). Le seuil définitif sera confirmé par l'évaluation de la conformité (`docs/compliance_eval.md`).

## Utilisation

```python
from ultralytics import YOLO
model = YOLO("models/ppe_best.pt")
result = model.predict(image, conf=0.10, imgsz=640, verbose=False)[0]
```

- Inférence conseillée à `conf=0.10`, puis filtrage par le `conf_threshold` de la zone (C3).
- Dans l'application, le pipeline vision utilise ce modèle pour les **casques et gilets** ; les personnes et le suivi viennent de YOLO11n COCO + ByteTrack (ADR 010 de Manal). Raison mesurée à la webcam : la classe `person` de ce modèle trouvait la personne sur **55 %** des images, contre **94 %** pour YOLO11n COCO (gros plans et cadrages de webcam, absents du dataset de chantier).

## Limites connues

- **Même domaine :** le test vient du même dataset que l'entraînement. Une partie du gain en mAP@50-95 vient du style d'annotation des boîtes, pas seulement d'une meilleure détection. La baseline, elle, est évaluée hors de son domaine.
- **Hors domaine, le gilet ne tient pas (mesuré le 23 déc.) :** sur le jeu de test SH17 (70 situations, photos d'ateliers et de chantiers variés), le recall des non-conformités tombe à 0,708 en zone chantier contre 0,896 pour la baseline ; le casque progresse (+7,7 points) mais le gilet absent n'est retrouvé que dans 64 % des cas contre 97 % (`docs/compliance_eval.md`). Le gain en mAP sur le test du dataset ne se transpose donc pas hors domaine.
- **Peu de données :** 680 images d'entraînement d'un seul dataset, surtout des chantiers en extérieur, de jour.
- **Faux EPI :** un vêtement de couleur vive est souvent pris pour un gilet (polo rouge détecté à 0,81, tee-shirt orange à 0,72 sur SH17) ; un bob en tissu a été pris pour un casque. Piste : ajouter des exemples négatifs et des datasets plus variés.
- **Faux casques en temps réel (tests webcam de Manal, 27 déc., `docs/vision.md` § 4 septies) :** une **casquette** a reçu une boîte casque à 0,48, au-dessus du seuil de la zone chantier (0,40), sur au moins une image (l'alerte casque est quand même partie à 2 s) ; des **mains posées sur la tête** ont aussi été vues comme un casque. Même famille d'erreurs que le bob en tissu sur SH17 : le modèle réagit à une forme arrondie sur le haut de la tête.
- **Casque noir vu de dos :** non détecté. Sur 10 vidéos Pexels où tout le monde porte casque et gilet (135 s), 2 des fausses alertes viennent de là (le même ouvrier, dans deux vidéos). Les casques jaunes et blancs passent bien, de face, de dos et de loin (0 alerte sur 8 ouvriers vus d'en haut). Le dataset d'entraînement contient surtout des casques clairs.
- **Petites personnes :** au-delà de ~10 m, le casque devient trop petit ; le pipeline classe alors la personne `uncertain` plutôt que non conforme.
- **Licences :** le dataset est sous CC BY 4.0 (attribution dans le rapport). Les poids sont produits avec Ultralytics (AGPL-3.0) : usage académique dans ce projet.
