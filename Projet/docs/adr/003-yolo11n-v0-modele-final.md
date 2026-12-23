# ADR 003 : YOLO11n fine-tuné (v0) déclaré modèle final

Date : 22/12/2026 · Auteur : Benhima Hajar

## Contexte
Le planning prévoyait un fine-tuning « final » en S3. Le 22 décembre, il reste 4 jours avant l'intégration : un nouveau modèle obligerait le pipeline vision à revalider ses seuils. Il faut décider si la v0 suffit.

## Options étudiées
Mesures sur le test (200 images, `evaluation/eval_detection.py`) :

| Option | mAP@50 | mAP@50-95 | Rappel casque | CPU / image | Coût |
|---|---|---|---|---|---|
| Baseline (ADR 002) | 0,836 | 0,513 | 0,646 | 409 ms | — |
| **v0 : YOLO11n, 60 époques** | **0,901** | **0,721** | **0,813** | **121 ms** | 21 min de GPU T4 (Colab) |
| Relancer plus longtemps (même données) | plafond ≈ 0,90–0,91 sur val | — | — | 121 ms | nouveau run + revalidation |
| Modèle plus gros (YOLO11s) | non mesuré | — | — | plus lent (non mesuré) | entraînement + revalidation |

Sur `val`, le mAP@50 de la v0 plafonne vers 0,90–0,91 dès l'époque ~40 : plus d'époques sur les mêmes 680 images n'apporteraient presque rien.

## Décision
La v0 (`models/ppe_best.pt`, YOLO11n, 60 époques, imgsz 640, batch 16, seed 42) est le modèle final (C1 final). Elle dépasse la baseline sur les trois classes (+16,7 points de rappel sur le casque) et elle est déjà intégrée dans le pipeline.

## Conséquences
- Fiche du modèle : `docs/model_card.md` ; historique des runs : `docs/model_runs.md`.
- Une partie du gain en mAP@50-95 vient du style d'annotation commun à l'entraînement et au test : le vrai juge est le **Recall des non-conformités** sur le jeu de test indépendant (ADR 008).
- Pour une version suivante, la piste est d'ajouter des données d'un autre domaine (entrepôts, intérieur), pas d'entraîner plus longtemps.
