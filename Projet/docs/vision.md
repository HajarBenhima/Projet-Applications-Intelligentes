# Pipeline vision — choix et paramètres (piste 🟩 Manal)

> Statut : brouillon du 7 décembre 2026. Les seuils sont des valeurs de départ, à recalibrer sur les vidéos de test (S2) puis pendant l'évaluation (S3).

## 1. Détection des personnes

| Paramètre | Valeur | Justification |
|---|---|---|
| Modèle | YOLO11n COCO (`models/yolo11n.pt`, classe 0) | Même modèle que la baseline de Hajar (`docs/data_decision.md`) ; le plus léger, pour tenir ≈ 5 img/s sur CPU |
| Seuil d'inférence | 0,10 | Contrat C1 : seuil bas, le vrai seuil vient de la zone (`conf_threshold`). ByteTrack utilise aussi les détections faibles pour garder les pistes |
| Taille d'entrée | 640 px | Taille d'entraînement des modèles YOLO |
| Cadence vidéo | 5 frames analysées par seconde de vidéo | Objectif du CDC ; les autres frames sont sautées sans être décodées |

## 2. Tracking (ByteTrack)

- Configuration par défaut d'Ultralytics (`bytetrack.yaml`). Une personne disparue est oubliée après 30 frames analysées, soit environ 6 s à 5 img/s.
- Les identifiants bruts de ByteTrack peuvent sauter des numéros : ils sont renumérotés dans l'ordre d'apparition (Person 1, 2, 3…).
- Les identifiants sont remis à zéro à chaque session. Aucune réidentification : une personne qui revient après 6 s reçoit un nouveau numéro. Les comptes de personnes sont donc des **estimations**.

## 3. Association EPI/personne (`src/vision/association.py`)

Un EPI est rattaché à une personne si **son centre** est dans la région attendue **et** si au moins **50 %** de sa boîte y est contenue.

| Région | Hauteur (fraction de la boîte personne, 0 = haut) | EPI |
|---|---|---|
| Tête | de −0,15 à 0,30 (le casque dépasse souvent du haut) | casque |
| Torse | de 0,15 à 0,75 | gilet |

La largeur de chaque région est élargie de 10 % de chaque côté.

- **Ambiguïté :** si un EPI convient à deux personnes avec moins de 0,15 d'écart de score, il n'est attribué à personne. Les deux personnes passent en « incertain » pour cet EPI, sauf si elles ont déjà le leur.
- **Visibilité :** une personne de moins de 48 px de haut est trop petite pour juger ses EPI. Une boîte collée au bord haut de l'image signifie une tête coupée. Le torse est jugé visible si la tête l'est, ou si la silhouette reste verticale (hauteur ≥ 1,5 × largeur).
- **Masquage :** une personne recouverte à 40 % ou plus par une autre est considérée comme partiellement masquée.

## 4. Conformité (`src/vision/compliance.py`)

Pour chaque EPI obligatoire de la zone, dans cet ordre :

1. EPI associé avec une confiance ≥ `conf_threshold` → **détecté**
2. Région non visible, personne masquée, EPI ambigu, EPI associé avec une confiance trop faible, ou confiance de la personne trop faible → **incertain**
3. Sinon → **manquant**

État de la personne : `non_compliant` si au moins un EPI manque, sinon `uncertain` si au moins un EPI est incertain, sinon `compliant`.

Un EPI détecté avec une confiance faible rend la personne incertaine, pas non conforme. On évite ainsi de signaler à tort quelqu'un dont le casque est mal vu (faux positif, CDC §3).

## 5. Zones de développement (`config/zones_dev.yaml`)

| Zone | EPI obligatoires | `conf_threshold` | `persistence_s` | `cooldown_s` |
|---|---|---|---|---|
| `chantier` | casque, gilet | 0,40 | 2 s | 60 s |
| `entrepot` | gilet | 0,40 | 3 s | 120 s |

Elles seront remplacées par l'API zones de Firdaous (C3) lors de l'intégration.
