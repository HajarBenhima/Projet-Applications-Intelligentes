# Pipeline vision — choix et paramètres (piste 🟩 Manal)

> Document de référence du pipeline vision, tenu à jour du 7 au 27 décembre 2026. Les seuils fixés au départ ont ensuite été vérifiés sur le jeu de test SH17 et par les tests webcam (§ 4 septies).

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

- Configuration par défaut d'Ultralytics (`bytetrack.yaml`), sauf la mémoire des personnes disparues.
- **Mémoire : 6 s, quelle que soit la cadence.** ByteTrack compte en frames (30 par défaut). Avec OpenVINO, la webcam tourne à environ 20 img/s, et ces 30 frames ne faisaient plus que 1,5 s : sur une session de 2 min avec une seule personne qui bougeait, 9 identifiants avaient été créés. Le tracker mesure maintenant la cadence réelle et règle la mémoire à `6 s × img/s` (attribut `max_frames_lost` d'Ultralytics 8.4).
- Les identifiants bruts de ByteTrack peuvent sauter des numéros : ils sont renumérotés dans l'ordre d'apparition (Person 1, 2, 3…).
- **Recollage de pistes.** ByteTrack ne retrouve une personne perdue que si sa nouvelle boîte chevauche la position prédite. Test webcam du 7 décembre (`tools/track_demo.py`, rapport « Stabilité du tracking ») : aucun changement d'identifiant tant que la personne bouge dans le cadre, mais **1 → 2 → 3 en 0,3 s en passant le bord**, puis 4 au retour 2 s plus tard, avec de **nouvelles alertes pour la même personne**.
  - Règle ajoutée : un nouvel identifiant qui apparaît à moins de 0,75 × la taille de la boîte de l'endroit où une personne a été perdue, **depuis moins de 6 s**, reprend son numéro (et donc son historique d'alertes).
  - Seules la position et la durée sont utilisées, sans aucune caractéristique d'apparence : ce n'est pas de la réidentification.
  - **Limite :** si une autre personne entre au même endroit dans les 6 s, elle hérite du numéro, et une de ses alertes peut être retardée. Ce cas est jugé rare, et à mesurer sur les vidéos de test.
- **Boîtes « morceau de personne ».** Session webcam de 5 min du 27 décembre (`tools/live_perf.py`) : la personne a changé de numéro (1 → 3) **sans sortir du champ**, avec 2 alertes en double. Le relevé image par image d'une session de 90 s, avec les mêmes mouvements, a montré la cause probable : très près de la webcam, le détecteur renvoie, en plus de la boîte de la personne (`[94, 0, 640, 473]`), une boîte sur la moitié droite de son corps (`[415, 4, 638, 474]`), de même hauteur et entièrement contenue dans la première. ByteTrack en fait une deuxième personne (2 s, dont 3 images « non conforme ») ; si la vraie piste se perd, c'est elle qui reste.
  - Règle ajoutée : une boîte contenue à au moins 95 % dans une autre, d'au moins 85 % de sa hauteur et d'au plus 80 % de sa largeur, est écartée avant la numérotation. Si la grande boîte se perd, le morceau restant est recollé au même numéro.
  - Une vraie personne au fond de la pièce reste comptée : elle est plus petite en hauteur que la personne au premier plan. L'élimination classique des doublons du détecteur (NMS, IoU ≥ 0,7) ne suffisait pas : ici l'IoU des deux boîtes n'est que de 0,40.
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
  - Pour la webcam (640×480, aucune réduction), le seuil reste de 64 px réels.
  - Une boîte à **6 px ou moins du bord haut, en pixels vus par le modèle**, signifie une tête coupée. *Corrigé le 27 décembre* : la marge était de 2 px dans l'image d'origine, et des têtes hors champ ont été jugées visibles (boîtes à 2-20 px du bord en 1080p et en 4K, soit 0,5 à 3,2 px pour le modèle ; voir les fausses alertes, § 4 septies). Le torse est jugé visible si la tête l'est, ou si la silhouette reste verticale (hauteur ≥ 1,5 × largeur).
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

## 4 ter. Analyse temporelle et alertes (`src/vision/temporal.py`)

**Vidéo et webcam : une alerte = une non-conformité persistante**, pour un couple (personne, EPI) :

| Règle | Valeur | Pourquoi |
|---|---|---|
| Fenêtre observée | `persistence_s` de la zone (2 s en chantier, 3 s en entrepôt) | Paramètre métier (C3) |
| Part des frames où l'EPI doit manquer | ≥ 80 % | Une détection qui clignote une frame sur dix n'empêche pas l'alerte |
| Frames minimales dans la fenêtre | 3 | Pas d'alerte sur une ou deux frames isolées |
| Frames « incertaines » | ne comptent **pas** comme manquantes | Dans le doute, pas d'alerte (faux positifs, CDC §3) |
| Une seule alerte | par personne et par EPI | CDC §4 |
| Nouvelle alerte pour le même couple | seulement si l'EPI a été remis (vu dans ≥ 80 % des frames pendant **10 s**), puis retiré, **et** au moins `cooldown_s` après la précédente | Pas de répétition (critère d'acceptation). 10 s et non 2 s : voir ci-dessous |
| Confiance de l'alerte | moyenne de la confiance de la personne sur les frames où l'EPI manque | Champ `confidence` de C2 |

L'historique d'une personne absente depuis 60 s est oublié.

**Remise d'un EPI : 10 s (27 décembre).** Au départ, l'EPI était considéré comme remis dès qu'il était vu pendant la fenêtre de persistance (2 s). Session webcam de 5 min, personne sans casque : les **mains posées sur la tête** ont été prises pour un casque par le modèle pendant 2,6 s, 5 s puis 14 s. À chaque fois, le système a cru le casque remis, puis a émis une nouvelle alerte casque dès la fin du délai de 60 s : 3 alertes en double pour la même infraction. Un casque vraiment remis reste sur la tête bien plus longtemps qu'un geste : la remise exige maintenant 10 s. Rejouée avec cette règle, la même session donne 7 alertes au lieu de 9. Le cas des mains gardées 14 s sur la tête reste une erreur du modèle (casque détecté à tort), signalée pour le modèle EPI.

**Image fixe :** il n'y a pas de persistance possible, donc on exige une confiance de la personne ≥ `conf_threshold` + 0,10 (0,50 en chantier). En dessous, la personne non conforme devient **incertaine** et aucune alerte n'est créée (CDC §4 : « sinon l'état incertain est affiché »).

**Vérification :** 17 tests (`tests/test_vision_temporal.py`, analyse temporelle, images fixes et suivi). Sur une vidéo de 5 s avec 4 piétons sans EPI, il y a exactement 8 alertes (4 personnes × 2 EPI), toutes à 2,0 s, puis aucune répétition.

## 4 quater. Sortie au format C2 (`src/vision/alerts.py`, `src/vision/session.py`)

- `VisionSession(zone, "image" | "video" | "webcam")` enchaîne le pipeline et produit les trois objets de C2. C'est le point d'entrée des endpoints d'analyse et du WebSocket.
- **Alerte :** identifiant UUID, date en UTC, statut `pending`. L'image justificative est écrite dans `data/evidence/<session_id>/<alert_id>.jpg` (ignoré par Git), réduite à 1 280 px au maximum, en JPEG de qualité 85. Seule la personne concernée est encadrée.
- **Résultats par personne :** environ 5 par seconde sont gardés dans l'historique de session, en mémoire (une webcam à 20 img/s ne la remplit pas). En base, seules les images fixes gardent leurs résultats par personne ; la vidéo et la webcam gardent la session, les alertes et le résumé.
- **Résumé :** l'état retenu par personne est `non_compliant` si elle a déclenché une alerte, sinon l'état le plus fréquent sur ses frames. `n_persons` est une estimation.
- `python tools/track_demo.py --source … --alerts-json alertes.json` écrit les alertes C2 dans un fichier : utile pour vérifier le format des alertes sans lancer l'application.

## 4 quinquies. Endpoints d'analyse (`src/api/routes/analysis.py`)

- Routes de C2 : `POST /api/analysis/image`, `POST /api/analysis/video`, `GET /api/analysis/{session_id}`, `GET /api/analysis/{session_id}/results`.
- **Modèles chargés une seule fois** au démarrage du serveur (`get_service().warmup()`), puis partagés par toutes les requêtes. Une seule inférence à la fois : le processeur est déjà occupé à 100 % par une analyse.
- **Vidéos analysées une à la fois**, en tâche de fond, dans une file d'attente : le suivi des personnes garde un état qui ne sert qu'à une vidéo. Une vidéo en attente reste `processing` avec `progress = 0`. Le fichier est copié dans un fichier temporaire, supprimé après l'analyse.
- Formats acceptés : `.jpg`, `.jpeg`, `.png` pour les images, `.mp4` pour les vidéos. Un fichier illisible renvoie aussi `415`.
- En cas d'échec d'une vidéo, `status` vaut `failed` et un champ `error` donne la cause.
- Sessions gardées **en mémoire** (les 100 dernières terminées) pour les routes `GET` ; l'enregistrement en base passe par le module métier (`src/business/recording.py`).
- Serveur de test sans base de données ni compte : `python tools/analysis_app.py` (zones de `config/zones_dev.yaml`), puis `http://127.0.0.1:8000/docs`.
- **Mesures (7 décembre, OpenVINO, i7-1355U) :** image de Construction-PPE analysée en 0,3 s ; vidéo de 3 s (15 frames analysées) en 2,1 s.
- **Correction :** à 5 img/s pile, l'écart entre deux frames vaut parfois 0,19999 s à cause des arrondis, et environ 40 % des résultats n'étaient pas gardés. Une tolérance de 1 ms règle le problème.
- **Vérification :** 9 tests (`tests/test_api_analysis.py`), sans modèle YOLO (détecteurs fictifs).

## 4 sexies. WebSocket webcam (`src/api/routes/live.py`)

- Messages du contrat C4. Le navigateur ouvre la webcam après un clic, envoie une image JPEG, attend la réponse, puis envoie la suivante : pas de file d'attente, la cadence suit la vitesse du serveur.
- La webcam a **son propre suivi des personnes** : une vidéo analysée en même temps n'en mélange pas les pistes. Les modèles EPI sont partagés, avec une seule inférence à la fois.
- Le temps de la session (`video_time_s`, persistance des alertes) est mesuré depuis le `start`.
- `fps` : moyenne glissante sur les 10 dernières images.
- Page de test : `tools/live_test.html`. Elle dessine les boîtes sur l'image envoyée (et non sur l'image actuelle de la webcam), pour qu'elles tombent juste. Le bandeau « Analyse en cours » reste visible pendant toute la session (CDC).
- **Mesure (7 décembre, OpenVINO, i7-1355U, images de 640 px) :** 17 img/s, aller-retour médian de 57 ms.
- **Vérification :** 4 tests (`tests/test_api_live.py`) avec une horloge simulée : session complète, erreurs, une seule session à la fois, déconnexion sans `stop`.

## 4 septies. Mesures temps réel (`tools/live_perf.py`)

L'outil joue le rôle du navigateur : il lit la webcam, réduit chaque image à 640 px de large, l'envoie en JPEG (qualité 80) au WebSocket et attend la réponse avant l'image suivante, comme `tools/live_test.html`. Il mesure le chemin complet de l'application (encodage, WebSocket, pipeline), pas seulement le modèle.

- **Délai d'alerte :** du début de l'absence d'un EPI (première image où le serveur le déclare manquant pour cette personne) à la réception de l'alerte. Il comprend la persistance de 2 s. Les nouvelles alertes après remise d'un EPI sont comptées à part : elles attendent aussi le délai de 60 s.
- Chaque session écrit un rapport JSON et l'état des personnes de chaque image dans `runs/live_perf/` (non versionné).

**Session de 5 min (27 décembre, OpenVINO, i7-1355U, zone chantier, une personne sans casque ni gilet, puis une deuxième).** Déroulé : immobile, mouvements (rapprochements de la webcam, penchée, bras levés), sorties du champ de 3 à 5 s, sortie de 18 s, deuxième personne derrière.

| Mesure | Résultat | Objectif (CDC) |
|---|---|---|
| Durée sans erreur ni coupure | 300 s, 4 365 images, 0 erreur | ≥ 5 min |
| Débit moyen · minimum sur 10 s | 14,5 img/s · 9,5 img/s | ≈ 5 img/s |
| Aller-retour d'une image (médiane · 95 %) | 61 ms · 96 ms | — |
| Délai de la première alerte, personne bien visible | 2,1 à 2,2 s | < 3 s |
| Délai, personne en partie cachée (derrière) | 22 s (« incertaine » sur 56 % des images) | — |
| Identifiants | la personne garde son numéro pendant 180 s, malgré trois sorties courtes ; nouveau numéro après la sortie de 18 s (attendu) | — |
| Mémoire du serveur | 377 → 389 Mo | stable |

- Le délai de 22 s pour la personne en partie cachée est voulu : les images « incertaines » ne comptent pas comme manquantes (dans le doute, pas d'alerte).
- Session webcam faite avec la correction des boîtes « morceau de personne » (§ 2). Elle a produit 9 alertes, dont 3 en double causées par des mains posées sur la tête ; la règle de remise en 10 s (§ 4 ter) a été ajoutée ensuite, et vérifiée en rejouant l'état enregistré des images : 7 alertes, 1 seul doublon restant.

**Session de 5 min dans l'application (27 décembre).** Page Analyse, onglet « Webcam en direct », zone chantier, compte HSE, base PostgreSQL ; une seule personne, sans EPI.

| Mesure | Résultat | Objectif |
|---|---|---|
| Durée sans erreur | 297 s, 2 901 images, aucune erreur dans le journal du serveur | ≥ 5 min |
| Débit moyen | **9,8 img/s** (moins que les 14,5 img/s du client de test : le navigateur encode aussi les images) | ≈ 5 img/s |
| Délai de l'alerte | ≈ 2 s : 2,1 s au début, 1,9 s après le retour de la personne | < 3 s |
| Alertes | 6 (3 × casque + gilet), aucune en double pour un même numéro ; toutes enregistrées en base (`pending`), image justificative lisible dans la page Alertes | — |

- Sortie courte du champ : même numéro. Sortie de ≈ 9 s : nouveau numéro et 2 nouvelles alertes, comme attendu sans réidentification (CDC §4).
- **Changement de numéro d'une même personne** (206 s) : revenue vite du fond de la pièce jusqu'à la caméra, sa boîte a doublé de taille en 0,2 s. Le centre a bougé de 229 px pour une limite de recollage de 222 px (0,75 × 296 px, § 2) : nouveau numéro et **2 alertes répétées** pour la même personne. Le seuil n'a pas été modifié, parce qu'un réglage sur ce seul cas ne serait pas vérifié. C'est une limite connue de l'approche sans réidentification.
- **Bug corrigé** : sur 4 images, deux boîtes portaient le numéro « Person 2 ». Une piste ByteTrack retrouvée gardait le numéro déjà donné par recollage à une autre piste. Un numéro n'est maintenant jamais affiché deux fois sur une même image (`tracker.py`, test dédié).

**Robustesse de la webcam (`tools/robustness_webcam.py`, 27 décembre).** Le CDC (§5) attend face à l'éclairage, aux mouvements et aux occultations un état « incertain » plutôt qu'une erreur. Test fait **sans EPI**, zone chantier : « non conforme » est la bonne réponse, « incertain » un doute acceptable, « conforme » une non-conformité ratée. Analyse identique à l'application, en local ; chaque condition repart de zéro. « Personne principale » : la plus sûre de chaque image.

| Condition | Durée | Débit | Personne trouvée | Non conforme · incertain · **conforme** | Numéros | Alertes (1ʳᵉ) |
|---|---|---|---|---|---|---|
| Référence (assise à ≈ 1 m) | 30 s | 18,7 img/s | 100 % | 100 · 0 · **0** % | 1 | 2 (2,0 s) |
| Lumière faible | 30 s | 15,9 | 100 % | 98 · 2 · **0** % | 1 | 2 (2,9 s) |
| Contre-jour (lampe au plafond) | 30 s | 15,0 | 100 % | 100 · 0 · **0** % | 2 | 2 (2,1 s) |
| Loin (debout au fond de la pièce) | 20 s | 20,2 | 100 % | 93 · 7 · **0** % | 2 | 2 (2,5 s) |
| Très près | 6 s | 21,1 | 100 % | 100 · 0 · **0** % | 1 | 2 (2,0 s) |
| Mouvements (marche, de profil, de dos) | 11 s | 20,1 | 96 % | 91 · 9 · **0** % | 2 | 2 (3,0 s) |
| Occultation (moitié du corps, visage caché par les mains) | 11 s | 20,1 | 100 % | 100 · 0 · **0** % | 1 | 2 (2,0 s) |
| Faux EPI (casquette sur la tête) | 18 s | 18,3 | 100 % | 100 · 0 · **0** % | 1 | 2 (2,0 s) |
| Deux personnes (côte à côte, puis l'une derrière l'autre) | 19 s | 19,4 | 100 % | 100 · 0 · **0** % | 5 | 4 (2,0 s) |

- **Aucune non-conformité ratée** : jamais « conforme » à tort, dans aucune condition ; la personne est trouvée sur 96 à 100 % des images.
- Les incertitudes ont les causes attendues : EPI peu sûr dans la pénombre, tête ou torse hors champ en marchant, personne partiellement masquée, personne peu sûre de dos.
- Délai de la première alerte entre 2,0 et 3,0 s. Il est plus long dans la pénombre et en mouvement, parce que les images incertaines ne comptent pas comme manquantes.
- Casquette : l'alerte casque part à 2,0 s, donc elle n'a pas été prise pour un casque au début. Mais le modèle EPI y a vu un casque à 0,48 sur au moins une image, au-dessus du seuil de la zone (0,40) : sur ces images, elle a pu compter comme un casque. L'état est resté « non conforme » parce que le gilet manquait ; ce test ne permet donc pas de conclure pour une zone où seul le casque serait obligatoire. Les mains devant le visage n'ont pas été prises pour un casque. Un bonnet ou une capuche n'ont pas été testés.
- Deux personnes : 5 numéros pour 2 personnes quand l'une passe derrière l'autre (changements de numéro, sans réidentification), mais aucune alerte en double (4 = 2 × 2).
- Limites : une seule personne testée (et une deuxième pour la dernière condition, avec son accord), une seule pièce, une seule webcam ; plusieurs conditions arrêtées avant 30 s. Images annotées dans `runs/robustness/` (non versionnées).

**Fausses alertes (`tools/false_alerts.py`, 27 décembre).** Sans EPI à disposition pour les essais webcam, elles sont mesurées sur 10 vidéos Pexels (licence gratuite, liste dans `data/videos/equipes/SOURCES.txt`, non versionné) où **toutes les personnes portent casque et gilet** : toute alerte y est fausse. Chaque vidéo est analysée comme par l'API vidéo (5 images par seconde), zone chantier, et chaque alerte est vérifiée sur son image justificative.

| Vidéos | Durée totale | Personnes (estimation) | Alertes | Fausses alertes |
|---|---|---|---|---|
| 10 (vues de face, de dos, de près, de loin, en hauteur, 1 à 8 personnes) | 135 s | 25 | 6 | **6** |

Mesure du 27 décembre, élargie le même jour : 6 vidéos au départ (75 s, 2 fausses alertes), puis 4 de plus. Sur 13 vidéos Pexels candidates, 9 ont été écartées après contrôle visuel parce qu'au moins une personne n'avait pas de casque ou de gilet (`SOURCES.txt`).

Les 6 fausses alertes, vérifiées une à une sur leur image justificative, ont trois causes :

| Cause | Alertes | Origine |
|---|---|---|
| Casque **noir vu de dos** non détecté (le même ouvrier, dans deux vidéos) | 2 | Modèle EPI |
| **Tête hors de l'image** mais boîte de la personne pas collée au bord haut : la tête est jugée visible, donc le casque « manquant » (ouvrier coupé par le haut, gros plan sur le torse en 4K) | 3 (2 casques, 1 gilet coupé avec le haut du corps) | Règle de visibilité (§ 3) : la marge de 2 px en pixels d'origine était trop faible, surtout sur une image 4K (corrigé, voir plus bas) |
| Ouvrier **penché en avant** : son casque est sur le côté de la boîte, pas en haut, donc hors de la région « tête » | 1 | Règle d'association (§ 3) : régions pensées pour une personne debout |

- Les casques jaunes et blancs bien visibles, de face, de dos ou de loin, ne donnent aucune fausse alerte (8 ouvriers vus de haut dans une même vidéo : 0 alerte).
- Rapporté à l'heure, cela ferait environ 160 fausses alertes/h. Le chiffre reste **peu représentatif** (135 s de vidéos courtes, choisies pour varier les angles), mais il montre que les fausses alertes ne sont pas rares sur des vues difficiles. Chaque alerte passe par la validation du responsable HSE.

**Correction de la marge du bord haut (27 décembre).** La marge est maintenant mesurée en pixels vus par le modèle (6 px, § 3), comme le seuil de taille.

| Mesure | Avant | Après |
|---|---|---|
| Fausses alertes, 10 vidéos équipées (135 s) | 6 (≈ 160/h) | **4 (≈ 107/h)** |
| SH17, zone chantier : recall · précision · incertains | 0,729 · 0,946 · 18,6 % | identiques |
| SH17, zone entrepôt : recall · précision · incertains | 0,636 · 0,840 · 14,3 % | identiques |

- Supprimées : les 2 alertes casque « tête hors de l'image ». Il reste le gilet de l'ouvrier coupé par le haut (son torse est jugé visible car la silhouette reste verticale), l'ouvrier penché et les 2 casques noirs de dos.
- Comme les vidéos équipées ont servi à trouver la correction, elle est vérifiée sur un **autre** jeu : le test SH17 d'Hajar (70 situations annotées, `evaluation/`), avec la même commande avant et après. Les 70 verdicts sont identiques : aucune vraie non-conformité ratée en plus. SH17 contient peu de personnes coupées par le haut (7 boîtes à 12 px ou moins du bord, pixels du modèle) : ce test montre l'absence de régression, pas le gain.
- Pistes restantes, non faites : images de casques sombres de dos (modèle), régions du corps pour une personne penchée (règle). Elles demandent des données qu'on n'a pas.

## 5. Zones de développement (`config/zones_dev.yaml`)

| Zone | EPI obligatoires | `conf_threshold` | `persistence_s` | `cooldown_s` |
|---|---|---|---|---|
| `chantier` | casque, gilet | 0,40 | 2 s | 60 s |
| `entrepot` | gilet | 0,40 | 3 s | 120 s |

Depuis l'intégration du 27 décembre, l'application lit les zones dans PostgreSQL (module de Firdaous, C3) au début de chaque analyse. Ce fichier ne sert plus qu'aux outils et aux tests qui tournent sans base (`tools/analysis_app.py`, `tools/false_alerts.py`). Les décisions de la piste vision sont résumées dans les ADR 010 à 019 (`docs/adr/`).
