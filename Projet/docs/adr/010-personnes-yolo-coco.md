# ADR 010 : les personnes viennent d'un YOLO11n COCO séparé, les EPI du modèle C1

Date : 07/12/2026, comparaison ajoutée le 27/12/2026 · Auteur : Ouafri Manal

## Contexte
Toute la conformité se juge **par personne** (CDC §4) : sans boîte de personne fiable, pas d'association des EPI, pas de suivi, pas d'alerte. Une personne manquée n'est jamais contrôlée ; une personne inventée n'a ni casque ni gilet, et peut déclencher une fausse alerte. Le CDC (§4, étape 1) prévoyait **un seul YOLO fine-tuné** pour les personnes, les casques et les gilets. Le pipeline devait pourtant démarrer le 7 décembre, avant que ce modèle (C1) n'existe.

## Options étudiées
| Source des personnes | Mesure ou problème |
|---|---|
| Classe `Person` de SafetyVision (baseline EPI) | 15 personnes détectées sur 481 dans le test de Construction-PPE (ADR 002) : inutilisable |
| Classe `person` du modèle C1 (`ppe_best.pt`, livré le 16 déc.) | Rappel 0,898 sur le test de Construction-PPE, mais ce test vient du même jeu que son entraînement (680 images de chantier) ; voir la comparaison ci-dessous |
| **YOLO11n COCO** (classe 0) ✅ | Rappel 0,834 sur le même test ; entraîné sur COCO (scènes variées) ; disponible dès le premier jour |

**Comparaison sur des images qu'aucun des deux modèles n'a vues** (`tools/compare_person_models.py`, 27 déc.). Nombre de personnes connu et constant : la bonne réponse est connue pour chaque image. Mêmes images pour les deux modèles (5 par seconde), même traitement que le pipeline, seuil 0,40 des zones.

| Vidéo | Mesure | YOLO11n COCO | C1 (`ppe_best`) |
|---|---|---|---|
| Webcam, 60 s, une personne (face, profil, dos, assise, près, loin, à moitié sortie, bras levés) — 300 images | Personne trouvée | **94,0 %** | 55,3 % |
| | Images où la personne manque | **18** | 134 |
| | Images avec une personne en trop | 5 | **0** |
| | Confiance médiane | **0,85** | 0,63 |
| Pexels, chantier, un ouvrier de dos — 80 images | Bon nombre de personnes | **100 %** | 65 % |
| | Images avec une personne en trop | **0** | 28 (un mur avec un ruban rouge, à 0,56) |
| Temps par image (OpenVINO, i7-1355U) | | 20 à 28 ms | 17 à 21 ms |

## Décision
Les personnes sont détectées par YOLO11n COCO (`src/vision/detector.py`), avec un seuil d'inférence bas (0,10, contrat C1) : le vrai seuil vient de la zone (`conf_threshold`, C3), et ByteTrack se sert des détections faibles pour garder les pistes. Le modèle C1 ne sert qu'aux casques et aux gilets (`src/vision/ppe.py`), là où son fine-tuning apporte le plus (rappel casque 0,646 → 0,813 face à la baseline).

C'est un **écart assumé au CDC** pour les personnes seulement : la comparaison montre que, hors des images de chantier de son entraînement, la classe `person` de C1 rate la personne sur près de la moitié des images de webcam, et en invente sur la vidéo de chantier. Son meilleur rappel sur le test de Construction-PPE ne se généralise pas. Les EPI restent détectés par le modèle fine-tuné, comme prévu.

## Conséquences
- Le pipeline a pu être développé dès le premier jour, puis le modèle EPI a été remplacé sans rien changer d'autre (SafetyVision, puis `ppe_best.pt`).
- Deux modèles tournent sur chaque image : environ 53 ms au total avec OpenVINO (ADR 011), compatible avec le temps réel.
- COCO n'est pas parfait non plus : 6 % d'images de webcam sans la personne (positions difficiles), et quelques boîtes en trop. Les règles de persistance (ADR 016) et l'état « incertain » (ADR 015) absorbent ces erreurs ponctuelles.
- Limite de la mesure : une seule personne filmée, deux vidéos. Elle suffit à départager deux modèles aussi éloignés, pas à donner un taux précis.
