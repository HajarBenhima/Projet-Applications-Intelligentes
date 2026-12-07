# Pipeline vision — choix et paramètres (piste 🟩 Manal)

> Statut : brouillon du 7 décembre 2026. Les seuils sont des valeurs de départ, à recalibrer sur les vidéos de test (S2) puis pendant l'évaluation (S3).

## 1. Détection des personnes

| Paramètre | Valeur | Justification |
|---|---|---|
| Modèle | YOLO11n COCO (`models/yolo11n.pt`, classe 0) | Même modèle que la baseline de Hajar (`docs/data_decision.md`) ; le plus léger, pour tenir ≈ 5 img/s sur CPU |
| Seuil d'inférence | 0,10 | Contrat C1 : seuil bas, le vrai seuil vient de la zone (`conf_threshold`). ByteTrack utilise aussi les détections faibles pour garder les pistes |
| Taille d'entrée | 640 px | Taille d'entraînement des modèles YOLO |
| Cadence vidéo | 5 frames analysées par seconde de vidéo | Objectif du CDC ; les autres frames sont sautées sans être décodées |
| Confiance minimale d'une personne sur image fixe | 0,25 | Même valeur que le seuil de création de piste de ByteTrack (`track_high_thresh`) ; évite les « personnes fantômes » à 0,1 |

## 1 bis. Détection des EPI (`src/vision/ppe.py`)

- Si `models/ppe_best.pt` existe (modèle fine-tuné de Hajar, C1), il est utilisé automatiquement. Sinon, c'est la baseline publique **SafetyVision YOLOv8 v2** (AGPL-3.0), téléchargée depuis Hugging Face au premier lancement.
- Correspondance des classes : `Hardhat` → `helmet` et `Safety Vest` → `vest`. Les classes `NO-…` et les autres EPI sont ignorés : l'absence est déduite par l'association.
- Les personnes viennent toujours du YOLO COCO, car SafetyVision en détecte très peu (`docs/data_decision.md`). Deux modèles tournent donc sur chaque frame ; l'effet sur le nombre d'images par seconde est à mesurer.

## 1 ter. Vitesse d'inférence : OpenVINO

Mesures avec `tools/bench_vision.py` : une image de webcam 640×480, médiane sur 20 passages, CPU Intel Core i7-1355U, sans GPU.

| Format | Taille d'entrée | Personnes (ms) | EPI (ms) | Total (ms) | img/s max |
|---|---|---|---|---|---|
| PyTorch | 640 | 104 | 247 | 351 | 2,8 |
| PyTorch | 480 | 90 | 168 | 258 | 3,9 |
| **OpenVINO** ✅ | **640** | **24** | **29** | **53** | **18,9** |
| OpenVINO | 480 | 109 | 1 070 | 1 180 | 0,8 |

- **Choix : OpenVINO en 640.** Il est environ 7 fois plus rapide que PyTorch, sans réduire la taille d'entrée, donc sans perte de précision. L'objectif d'environ 5 img/s du CDC est atteint avec de la marge.
- L'export OpenVINO en 480 est lent : le modèle exporté a une entrée fixe de 480×480, mal adaptée aux images 640×480. Cette taille n'est pas retenue.
- Les modèles sont convertis automatiquement au premier lancement (`<nom>_640_openvino_model/`, ignoré par Git), puis réutilisés.
- Sans le paquet `openvino`, ou avec `SAFETY_VISION_BACKEND=pytorch`, le code utilise PyTorch.
- À remesurer en conditions réelles (S3) : cadence de bout en bout avec tracking, affichage et WebSocket.

## 2. Tracking (ByteTrack)

- Configuration par défaut d'Ultralytics (`bytetrack.yaml`). Une personne disparue est oubliée après 30 frames analysées, soit environ 6 s à 5 img/s.
- ⚠️ **Constaté le 7 décembre :** avec OpenVINO, la webcam tourne à environ 20 img/s, et ces 30 frames ne font plus que 1,5 s. Sur une session de 2 min avec une seule personne qui bougeait, 9 identifiants ont été créés. **À corriger au début de la Phase 2** : exprimer la mémoire du tracker en secondes, quelle que soit la cadence.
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
- **Visibilité :** une personne de moins de **64 px de haut dans l'image vue par le modèle** est trop petite pour juger ses EPI. Sa taille d'origine est multipliée par le facteur de réduction du modèle : 640 / plus grand côté de l'image, plafonné à 1.
  - *Constaté le 7 décembre* sur une vue aérienne de Construction-PPE (2048 px) : 7 ouvriers tous équipés, de 85 à 180 px (27 à 56 px pour le modèle). Les EPI n'étaient pas détectés à cette taille, et 3 ouvriers étaient déclarés **non conformes à tort**. Avec le seuil en pixels « modèle », ils passent en incertain.
  - Pour la webcam (640×480, aucune réduction), le seuil reste de 64 px réels. Une boîte collée au bord haut de l'image signifie une tête coupée. Le torse est jugé visible si la tête l'est, ou si la silhouette reste verticale (hauteur ≥ 1,5 × largeur).
- **Masquage :** une personne recouverte à 40 % ou plus par une autre est considérée comme partiellement masquée.

## 4. Conformité (`src/vision/compliance.py`)

Pour chaque EPI obligatoire de la zone, dans cet ordre :

1. EPI associé avec une confiance ≥ `conf_threshold` → **détecté**
2. Région non visible, personne masquée, EPI ambigu, EPI associé avec une confiance trop faible, ou confiance de la personne trop faible → **incertain**
3. Sinon → **manquant**

État de la personne : `non_compliant` si au moins un EPI manque, sinon `uncertain` si au moins un EPI est incertain, sinon `compliant`.

Un EPI détecté avec une confiance faible rend la personne incertaine, pas non conforme. On évite ainsi de signaler à tort quelqu'un dont le casque est mal vu (faux positif, CDC §3).

## 4 bis. Vérification sur images réelles (7 décembre)

`python tools/check_images.py data/raw/construction-ppe/images/val --seed 1` : 20 images du test de Construction-PPE, contrôle visuel du rapport HTML.

| | Conformes | Non conformes | Incertains |
|---|---|---|---|
| Zone `chantier`, avant correction de la taille minimale | 7 | 20 | 13 |
| Zone `chantier`, après correction | 7 | 10 | 23 |
| Zone `entrepot`, après correction | 16 | 6 | 18 |

- **Corrigé :** les petites personnes des vues aériennes étaient déclarées non conformes à tort (voir la visibilité, § 3).
- **Vérifié juste :** casque porté bien rattaché à la tête, gilet absent correctement signalé, et la même personne non conforme en `chantier` mais conforme en `entrepot`.
- **Erreur restante, côté détecteur :** un ouvrier avec un casque vert et un gilet jaune est déclaré « casque absent ». SafetyVision ne détecte pas ce casque, et ne voit le gilet qu'à 0,35. Les règles ne peuvent pas compenser une détection manquée. → **à signaler à Hajar** pour le fine-tuning (casques de couleurs variées).
- Il y a beaucoup d'incertains sur les vues larges. C'est voulu (CDC §3 : pas d'alerte injustifiée), mais à surveiller avec le modèle fine-tuné.

## 5. Zones de développement (`config/zones_dev.yaml`)

| Zone | EPI obligatoires | `conf_threshold` | `persistence_s` | `cooldown_s` |
|---|---|---|---|---|
| `chantier` | casque, gilet | 0,40 | 2 s | 60 s |
| `entrepot` | gilet | 0,40 | 3 s | 120 s |

Elles seront remplacées par l'API zones de Firdaous (C3) lors de l'intégration.
