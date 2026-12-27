# ADR 011 : inférence OpenVINO en 640 px sur CPU

Date : 07/12/2026 · Auteur : Ouafri Manal

## Contexte
Le CDC vise environ 5 images analysées par seconde, sur un ordinateur portable sans GPU. Le pipeline enchaîne deux modèles sur chaque image (ADR 010).

## Options étudiées
Mesures `tools/bench_vision.py` : image de webcam 640×480, médiane sur 20 passages, CPU Intel Core i7-1355U.

| Format | Taille d'entrée | Personnes (ms) | EPI (ms) | Total (ms) | img/s max |
|---|---|---|---|---|---|
| PyTorch | 640 | 104 | 247 | 351 | 2,8 |
| PyTorch | 480 | 90 | 168 | 258 | 3,9 |
| **OpenVINO** ✅ | **640** | **24** | **29** | **53** | **18,9** |
| OpenVINO | 480 | 109 | 1 070 | 1 180 | 0,8 |

## Décision
OpenVINO en 640 px. Il est environ 7 fois plus rapide que PyTorch **sans réduire l'image**, donc sans perte de précision. PyTorch en 480 reste sous l'objectif, et l'export OpenVINO en 480 a une entrée fixe carrée, mal adaptée aux images 640×480.

## Conséquences
- Objectif atteint avec de la marge : 14,5 img/s en moyenne sur une session webcam de 5 min, de bout en bout (`docs/vision.md` § 4 septies).
- Les modèles sont convertis au premier lancement (dossiers `*_640_openvino_model/`, ignorés par Git) : le premier démarrage est plus long.
- Sans le paquet `openvino`, ou avec `SAFETY_VISION_BACKEND=pytorch`, le code revient à PyTorch : l'application marche partout, mais plus lentement.
