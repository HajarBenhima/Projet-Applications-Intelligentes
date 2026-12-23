# ADR 008 : jeu de test indépendant tiré du dataset public SH17

Date : 22/12/2026 · Auteur : Benhima Hajar

## Contexte
Le CDC demande un jeu de test **indépendant**, annoté au niveau de la personne (objectif : 100 situations dont 40 non conformes), pour mesurer le Recall des non-conformités. Le protocole prévoyait de filmer nous-mêmes, mais l'équipe n'a ni casques ni gilets, et le test de Construction-PPE vient du même dataset que l'entraînement.

## Options étudiées
| Option | Indépendance | Non-conformités et faux EPI | Coût | Problème |
|---|---|---|---|---|
| Filmer nous-mêmes | ✅ | à jouer | achat d'EPI, accords écrits | pas d'EPI disponibles |
| Test de Construction-PPE | ❌ même dataset que l'entraînement | peu | 0 | ne mesure pas la généralisation |
| **SH17** (photos Pexels, CC BY-NC-SA 4.0) | ✅ aucun de nos modèles ne l'a vu | nombreux | 0 | autre domaine (usines) ; annotations du miroir HF à corriger |
| Clips vidéo libres de droits (Pexels, Pixabay) | ✅ | variables | annotation manuelle | seulement pour la partie vidéo |

## Décision
70 situations tirées de SH17 (`evaluation/prepare_sh17_test.py`, seed 42) : pré-annotation à partir des boîtes SH17, faux EPI repérés avec CLIP, images originales téléchargées depuis Pexels, puis **relecture humaine de chaque situation** (`evaluation/review_annotations.py`). Les vidéos publiques viendront compléter la partie suivi et persistance.

## Conséquences
- Référence en zone chantier : **18 conformes, 48 non conformes, 4 incertains** ; l'objectif de 40 non-conformités est atteint.
- Pré-annotation juste pour 122 valeurs sur 140 (87 %) : la relecture est indispensable. Règle fixée : un gilet doit avoir à la fois un fond fluo et des bandes réfléchissantes.
- Le miroir Hugging Face n'utilise pas l'ordre officiel des classes : correspondance vérifiée visuellement, sinon les visages étaient pris pour des casques.
- Risque résiduel : une même photo Pexels pourrait être dans un des datasets Roboflow de la baseline.
- SH17 ne doit plus jamais servir à l'entraînement. Contrôle croisé de 10 situations à l'aveugle (`evaluation/cross_check.py`) avant toute évaluation.
