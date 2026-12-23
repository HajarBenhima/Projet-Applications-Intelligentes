# ADR 001 : Construction-PPE comme dataset d'entraînement, ramené à 3 classes

Date : 06/12/2026 · Auteur : Benhima Hajar

## Contexte
Le modèle doit détecter personnes, casques et gilets sur des chantiers. Il faut des images annotées avec ces trois classes, sous une licence qui permet notre usage, et sans fuite entre entraînement et test.

## Options étudiées
| Option | Images | person / helmet / vest | Licence | Problème |
|---|---|---|---|---|
| **Construction-PPE** (Ultralytics, nov. 2026) | 1 000 | ✅ / ✅ / ✅ | CC BY 4.0 | Petit ; split par image (pas d'identifiant de séquence) |
| SH17 | 8 099 | ✅ / ✅ / ✅ | CC BY-NC-SA 4.0 | Usines, autre domaine ; téléchargement via Kaggle |
| PPE-Unified v1 | 17 951 | ? / ✅ / ✅ | CC BY 4.0 | Quasi-doublons train/test reconnus par les auteurs (erratum) |
| `min0619/ppe-dataset` (HF) | 15 500 | ❌ / ✅ / ✅ | MIT déclarée, origine invérifiable | Pas de classe person |
| `Voxel51/hard-hat-detection` (HF) | 1 000 – 10 000 | ❌ / ✅ / ❌ | CC0 | Casque seulement |

Audit de Construction-PPE (`training/audit_dataset.py`) : 0 label manquant, 0 ligne mal formée, 0 doublon exact entre train et val ; boîtes utiles : person 2 443, vest 1 816, helmet 1 576.

## Décision
Construction-PPE seul, ramené à 3 classes : `0 person`, `1 helmet`, `2 vest` (`training/prepare_dataset.py`). C'est la seule source vérifiée à la fois dans notre domaine (chantiers), avec les trois classes et une licence claire. Les classes `no_helmet` / `no_vest` sont retirées : l'absence d'un EPI est déduite par l'association EPI/personne (pipeline vision), pas par le détecteur.

Split : test = val officiel (200 images, jamais vu à l'entraînement) ; train / val = train officiel découpé 85 / 15, seed 42 (680 / 120). Aucun doublon MD5 entre les splits.

## Conséquences
- Licence CC BY 4.0 : attribution obligatoire dans le rapport.
- 680 images d'entraînement seulement : risque de mauvaise généralisation hors chantier (voir ADR 008, test sur SH17).
- Le test vient du même dataset que l'entraînement : il mesure la détection, pas la généralisation.
- SH17 reste réservé au test (ADR 008) : il ne doit plus être ajouté à l'entraînement.
