# Contrats d'interface — brouillons

> Brouillons écrits le lundi 7 décembre, à valider au checkpoint du mercredi 9.
> Chaque fournisseuse remplit sa section ; les autres travaillent dès maintenant avec un substitut au même format.

---

## C1 — Modèle de détection (Hajar → Manal)

**Fichier livré :** `models/ppe_best.pt` (poids Ultralytics YOLO, ~5,5 Mo, **versionné dans Git** : un `git pull` suffit). La version en place est indiquée dans `docs/model_runs.md`.

**Classes du modèle fine-tuné (ordre fixe) :**

| id | nom |
|---|---|
| 0 | `person` |
| 1 | `helmet` |
| 2 | `vest` |

**Sortie attendue par frame** (une liste, une entrée par détection) :

```json
[
  {"class": "person", "bbox": [x1, y1, x2, y2], "conf": 0.91},
  {"class": "helmet", "bbox": [x1, y1, x2, y2], "conf": 0.84}
]
```

- `bbox` en pixels de l'image d'origine, format `[x1, y1, x2, y2]`.
- Pas de classes « no_helmet » ou « no_vest » : l'absence d'un EPI est déduite par l'association EPI/personne (piste Manal).
- Le seuil de confiance n'est **pas** appliqué dans le modèle : il vient de la zone (`conf_threshold`, C3). Inférence conseillée avec `conf=0.10`, puis filtrage par zone.

**Modèle à utiliser en attendant (baseline publique) :**

| | |
|---|---|
| Modèle | SafetyVision YOLOv8 **v2** (YOLOv8s) |
| Source | Hugging Face `ayushgupta7777/safetyvision-yolov8`, fichier `v2/best.pt` |
| Licence | AGPL-3.0 |
| Données d'entraînement | 5 jeux Roboflow Universe fusionnés (80 304 images), **pas** Construction-PPE → pas de fuite vers notre évaluation |
| Classes utiles | `Person` (11), `Hardhat` (3), `Safety Vest` (12) — les 10 autres classes sont ignorées |
| Correspondance vers C1 | `Person → person`, `Hardhat → helmet`, `Safety Vest → vest` |

Chargement :

```python
from huggingface_hub import hf_hub_download
from ultralytics import YOLO
model = YOLO(hf_hub_download("ayushgupta7777/safetyvision-yolov8", "v2/best.pt"))
```

Le script `training/baseline_predict.py` fait déjà la correspondance des classes et renvoie le format C1.

**Livraisons :** v0 mi-S2 · ✅ **final le 22 déc.** : v0 déclaré final, fichier inchangé (fiche : `docs/model_card.md`).

---

## C2 — Résultats d'analyse et alertes (Manal → Firdaous)

Le pipeline vision produit trois objets JSON. Le module métier les enregistre en base (C6).

**Enregistrement ✅ 27 déc. (image, vidéo, webcam) :** les routes d'analyse appellent directement `src.business.recording` (Firdaous, ADR 020), avec le compte connecté comme `created_by`. Choix validés avec Firdaous :

- **Image :** `record_image_analysis` enregistre tout en une seule transaction.
- **Vidéo et webcam :**
  - `start_session` au début (webcam : au `start`) ;
  - `record_alert` dès qu'une alerte est émise ;
  - `finish_session` à la fin (webcam : `stop` ou déconnexion), ou `fail_session` si l'analyse échoue ;
  - **pas de résultats image par image en base** : le dashboard et le Data Assistant lisent seulement les résumés et les alertes. Le détail par personne reste dans `GET /api/analysis/{session_id}/results`, tant que la session est en mémoire.
- **Base en panne pendant une analyse :**
  - l'analyse continue et l'erreur est journalisée ;
  - une alerte non enregistrée est gardée et renvoyée à l'alerte suivante, puis à la fin. `record_alert` ne crée jamais de doublon ;
  - si la session n'a pas pu être créée, sa création est retentée avant, car une alerte ne part jamais sans sa session ;
  - s'il reste des alertes non enregistrées à la fin, la session passe `failed` (« Enregistrement incomplet »).

**Conventions communes :**

- `session_id` : UUID (chaîne) créé par le pipeline au début de chaque analyse (une image, une vidéo ou une session webcam).
- `bbox` : `[x1, y1, x2, y2]` en pixels de l'image d'origine (même format que C1).
- `track_id` : entier ≥ 1, temporaire, valable seulement dans la session. Il est affiché « Person 1 », « Person 2 »… Pour une image fixe, les personnes sont numérotées de 1 à n.
- `timestamp` : date et heure ISO 8601 en UTC (`2026-12-14T10:32:05.120Z`).
- `video_time_s` : position dans la vidéo en secondes (`0.0` pour une image). Pour la webcam, temps écoulé depuis le début de la session.
- EPI : noms des classes C1 (`helmet`, `vest`).
- `state` : `compliant`, `non_compliant` ou `uncertain`.

### Résultat par personne et par frame analysée

```json
{
  "session_id": "3f2b9c1e-8a47-4d1b-9c55-0e6a1f2d7b10",
  "frame_idx": 125,
  "timestamp": "2026-12-14T10:32:05.120Z",
  "video_time_s": 4.17,
  "track_id": 2,
  "bbox": [412.0, 96.5, 590.3, 640.0],
  "person_conf": 0.88,
  "state": "non_compliant",
  "ppe_detected": [{"ppe": "vest", "conf": 0.81}],
  "ppe_missing": ["helmet"],
  "ppe_uncertain": [],
  "reason": "helmet absent, tête visible"
}
```

- `ppe_missing` : EPI obligatoires de la zone absents alors que la région du corps (tête ou torse) est visible.
- `ppe_uncertain` : EPI obligatoires non vérifiables (région masquée ou hors champ, confiance trop faible, association ambiguë).
- Règle d'état : `non_compliant` si `ppe_missing` n'est pas vide, sinon `uncertain` si `ppe_uncertain` n'est pas vide, sinon `compliant`.
- `reason` : courte explication lisible, affichée telle quelle dans l'interface.

### Événement d'alerte

```json
{
  "alert_id": "b71e0c4a-2f6d-4a8e-9d0b-5c3e7a91f4d2",
  "session_id": "3f2b9c1e-8a47-4d1b-9c55-0e6a1f2d7b10",
  "zone_id": "chantier",
  "track_id": 2,
  "ppe": "helmet",
  "confidence": 0.86,
  "timestamp": "2026-12-14T10:32:07.480Z",
  "frame_idx": 139,
  "video_time_s": 4.63,
  "evidence_path": "data/evidence/3f2b9c1e-8a47-4d1b-9c55-0e6a1f2d7b10/b71e0c4a-2f6d-4a8e-9d0b-5c3e7a91f4d2.jpg",
  "status": "pending"
}
```

- Une alerte concerne **un seul EPI** : une personne sans casque ni gilet génère deux alertes.
- Vidéo et webcam : l'alerte est émise quand la non-conformité persiste pendant `persistence_s` (C3). Elle n'est émise qu'une fois par `(track_id, ppe)`, puis plus rien pendant `cooldown_s`.
- Image fixe : l'alerte est émise seulement si la non-conformité est clairement visible (confiance ≥ `conf_threshold`). Sinon, la personne est `uncertain` et aucune alerte n'est créée.
- `confidence` : confiance moyenne de détection de la personne sur la fenêtre de persistance (sur une image : celle de la personne).
- `evidence_path` : image JPEG annotée (boîte de la personne, EPI manquant, zone, date, confiance), chemin relatif à `Projet/` de la forme `data/evidence/<session_id>/<alert_id>.jpg`, réduite à 1280 px de côté au maximum. Le pipeline écrit le fichier ; le métier en gère l'accès et la suppression.
- `status` vaut toujours `"pending"` à la création. Confirmer, rejeter et corriger relèvent du métier.

### Résumé de session

```json
{
  "session_id": "3f2b9c1e-8a47-4d1b-9c55-0e6a1f2d7b10",
  "source_type": "video",
  "zone_id": "chantier",
  "started_at": "2026-12-14T10:32:00.950Z",
  "ended_at": "2026-12-14T10:32:41.300Z",
  "n_frames": 1210,
  "n_persons": 3,
  "n_compliant": 1,
  "n_non_compliant": 1,
  "n_uncertain": 1,
  "n_alerts": 2
}
```

- `source_type` : `image`, `video` ou `webcam`.
- `n_persons` est une **estimation** (nombre de `track_id` distincts) : un changement d'identifiant peut le gonfler.
- État retenu pour chaque personne dans les comptes : `non_compliant` si elle a déclenché au moins une alerte, sinon l'état le plus fréquent sur ses frames.

### Endpoints d'analyse (`src/api/routes/analysis.py`)

| Méthode | Route | Entrée | Sortie |
|---|---|---|---|
| `POST` | `/api/analysis/image` | multipart : `file` (JPEG/PNG), `zone_id` | `200` `{summary, results, alerts}` |
| `POST` | `/api/analysis/video` | multipart : `file` (MP4), `zone_id` | `202` `{session_id, status: "processing"}` |
| `GET` | `/api/analysis/{session_id}` | — | `{session_id, status, progress, summary, alerts}` |
| `GET` | `/api/analysis/{session_id}/results` | `?track_id=` facultatif | liste des résultats par personne |

- `status` : `processing`, `done` ou `failed` (`progress` entre 0 et 1). La vidéo est traitée en tâche de fond.
- Pour une vidéo, les résultats sont gardés **une frame analysée sur N** (par défaut 5 par seconde), pas toutes les frames.
- Erreurs : `404` si la session ou la zone est inconnue, `415` si le format de fichier n'est pas accepté (images : `.jpg`, `.jpeg`, `.png` ; vidéos : `.mp4`) ou si le fichier est illisible.
- Si `status` vaut `failed`, la réponse contient aussi un champ `error`.
- Les vidéos sont analysées une à la fois : une vidéo en attente reste `processing` avec `progress = 0`.
- Une image analysée reste consultable avec `GET /api/analysis/{session_id}` (`status: "done"`).
- Intégration dans `main.py` : `app.include_router(router)` depuis `src.api.routes.analysis`, et `get_service().warmup()` au démarrage pour charger les modèles une seule fois.

**Fichiers fictifs pour Firdaous :** les exemples ci-dessus peuvent être copiés dans `data/mock/results_mock.json` et `data/mock/alerts_mock.json`.

**Point à décider au checkpoint du 9 :** comment le pipeline transmet ses objets au métier. Proposition : un appel direct de fonction Python, puisque le backend est unique (par exemple `business.save_alert(alert: dict)`), plutôt qu'un appel HTTP interne.

**Livraison :** v0 fin S2.

---

## C3 — Règles de zone (Firdaous → Manal)

Une zone est un lieu surveillé avec ses propres règles : les EPI obligatoires et les paramètres qui déclenchent une alerte. Le module métier conserve les zones dans PostgreSQL (C6). L'administrateur les gère depuis l'application. Le pipeline vision les lit pour calculer la conformité.

**Format d'une zone** (mêmes champs que `config/zones_dev.yaml`) :

```json
{
  "zone_id": "chantier",
  "name": "Chantier - gros oeuvre",
  "required_ppe": ["helmet", "vest"],
  "conf_threshold": 0.40,
  "persistence_s": 2.0,
  "cooldown_s": 60.0,
  "active": true,
  "updated_at": "2026-12-20T09:15:00.000Z",
  "updated_by": "admin"
}
```

| Champ | Type | Rôle |
|---|---|---|
| `zone_id` | texte : minuscules, chiffres et `-` (2 à 32 caractères) | Identifiant unique, repris dans les alertes (C2) et le message `start` de la webcam (C4) |
| `name` | texte (1 à 80 caractères) | Nom affiché dans l'interface |
| `required_ppe` | liste non vide, sans doublon, parmi `helmet`, `vest` (noms des classes C1) | EPI obligatoires dans la zone |
| `conf_threshold` | nombre strictement entre 0 et 1 | Confiance minimale d'une détection (personne ou EPI) |
| `persistence_s` | nombre ≥ 0, en secondes | Durée de non-conformité avant une alerte (vidéo, webcam) |
| `cooldown_s` | nombre ≥ 0, en secondes | Délai avant une nouvelle alerte pour la même personne et le même EPI |
| `active` | booléen | Une zone inactive ne peut plus être choisie pour une nouvelle analyse |
| `updated_at`, `updated_by` | date ISO 8601 UTC, identifiant du compte | Traçabilité de la dernière modification (création comprise) |

- Les six premiers champs sont **exactement** ceux de l'objet `Zone` de `src/vision/compliance.py`. `active`, `updated_at` et `updated_by` concernent seulement le métier : le pipeline les ignore.
- Les règles de validation reprennent celles de `Zone.from_dict` : `required_ppe` non vide et limité aux classes C1, `0 < conf_threshold < 1`, durées positives ou nulles, `zone_id` unique. Le métier ajoute seulement le format de `zone_id` et la longueur de `name`.

**Règles métier** (point de vue du responsable HSE) :

- **`zone_id` non modifiable** après la création : les alertes déjà enregistrées y font référence. Pour renommer une zone, on change seulement `name`.
- **Pas de suppression définitive** d'une zone qui possède des sessions d'analyse ou des alertes : elle passe à `active = false`. L'historique et le dashboard restent intacts. Une zone jamais utilisée peut être supprimée.
- **Règles figées par session d'analyse** : une session d'analyse (une image, une vidéo, ou une webcam entre `start` et `stop`, avec son propre `session_id` C2) garde les règles de la zone au moment de son démarrage. Une modification ne vaut que pour les sessions d'analyse suivantes. Elle ne dépend pas de la connexion de l'utilisateur : inutile de se déconnecter ou de redémarrer le serveur.
- **Règles enregistrées avec chaque session d'analyse** : le métier conserve une copie des six champs de la zone dans la session d'analyse (C6). On sait ainsi avec quelles règles chaque alerte a été produite, même si la zone change ensuite.
- **Aucune zone sans EPI obligatoire** : une liste vide rendrait tout le monde « conforme » sans contrôle. Elle est refusée (`422`).
- **Plages conseillées**, affichées comme avertissement dans la page d'administration, sans bloquer l'enregistrement :
  - `conf_threshold` entre 0,25 et 0,60 : trop haut, des EPI réellement portés ne sont plus vus ; trop bas, de fausses détections sont acceptées ;
  - `persistence_s` entre 1 et 5 s : en dessous, les fausses alertes se multiplient ; au-delà, l'objectif d'une alerte en moins de 3 s (CDC §6) devient difficile à tenir ;
  - `cooldown_s` d'au moins 30 s, pour éviter les alertes répétées.
- **Deux zones au minimum** sont créées au premier démarrage, reprises de `config/zones_dev.yaml` (`chantier` et `entrepot`) : c'est le critère du CDC sur les zones aux règles différentes.

**Endpoints** (`src/api/routes/zones.py`) :

| Méthode | Route | Rôle requis | Entrée | Sortie |
|---|---|---|---|---|
| `GET` | `/api/zones` | HSE, administrateur | `?active=true` facultatif | liste des zones |
| `GET` | `/api/zones/{zone_id}` | HSE, administrateur | — | une zone (même inactive) |
| `POST` | `/api/zones` | administrateur | les six champs C3 (+ `active`, `true` par défaut) | `201` zone créée |
| `PUT` | `/api/zones/{zone_id}` | administrateur | tous les champs modifiables : `name`, `required_ppe`, `conf_threshold`, `persistence_s`, `cooldown_s`, `active` | `200` zone modifiée |
| `DELETE` | `/api/zones/{zone_id}` | administrateur | — | `204` si la zone n'a jamais été utilisée, sinon `409` (la désactiver) |

- `GET /api/zones` sans filtre renvoie **toutes** les zones, inactives comprises : le dashboard doit pouvoir filtrer l'historique sur une ancienne zone. La page Analyse et la vue webcam utilisent `?active=true`.
- `PUT` remplace la zone entière : tous les champs modifiables sont obligatoires. Un `zone_id` différent dans le corps de la requête est refusé (`422`).
- `updated_at` et `updated_by` sont remplis par le serveur, jamais par le client.
- Erreurs : `404` zone inconnue · `409` `zone_id` déjà pris, ou suppression d'une zone utilisée · `422` données invalides · `401` non connecté · `403` rôle insuffisant.
- Le responsable HSE **voit** les zones mais ne les **modifie pas** (CDC §2).

**Utilisation par le pipeline vision** (à l'intégration) :

Le backend est unique, donc le pipeline lit les zones par un appel Python direct plutôt qu'en HTTP, comme `save_alert` proposé dans C2 :

```python
from src.business.zones import ZoneNotFound, get_zone, list_zones
from src.vision.compliance import Zone

zones = {z["zone_id"]: Zone.from_dict(z) for z in list_zones(active_only=True)}

try:
    zone = Zone.from_dict(get_zone("chantier", active_only=True))
except ZoneNotFound:
    ...  # 404 pour /api/analysis/*, erreur "unknown_zone" pour la webcam (C4)
```

- `list_zones(active_only=False)` renvoie une liste de `dict` au format ci-dessus ; `get_zone(zone_id, active_only=False)` renvoie un seul `dict`.
- `ZoneNotFound` (sous-classe de `KeyError`) est levée quand la zone n'existe pas, ou quand elle est inactive avec `active_only=True`.
- La conversion en `Zone` reste du côté vision : le métier ne dépend pas du module vision. `Zone.from_dict` ignore les champs en plus (`active`, `updated_at`, `updated_by`).
- **Zone lue à chaque nouvelle analyse** : le service d'analyse appelle `get_zone(zone_id, active_only=True)` au début de chaque analyse image, vidéo ou webcam (`AnalysisService.find_zone`). Ainsi, une modification de l'administrateur est prise en compte dès la session d'analyse suivante, sans redémarrer le serveur. Une analyse déjà commencée garde les règles lues à son début.
- Une zone inconnue **ou inactive** est refusée pour une nouvelle analyse : `404` pour `/api/analysis/*`, erreur `unknown_zone` pour la webcam (C4). Base arrêtée : `503` pour `/api/analysis/*` (gestionnaire de `main.py`), erreur `zones_unavailable` pour la webcam.
- `config/zones_dev.yaml` sert encore aux outils et aux tests qui tournent **sans base** (`tools/analysis_app.py`, `tools/false_alerts.py`, `evaluation/run_pipeline.py`) : les deux sources ont le même format.

**Intégration :** ✅ 27 déc. (Manal) — `src/api/routes/analysis.py` et `live.py` lisent la base ; tests : `tests/test_api_zones_integration.py` (deux zones, modification prise en compte sans redémarrage, zone inactive, base arrêtée).

**Points à valider avec Hajar et Manal :** l'appel direct `list_zones()` / `get_zone()` à la place du fichier YAML, le refus d'une zone inactive, et la copie des règles dans chaque session d'analyse (liée à C6).

**Livraison :** ✅ 23 déc. — `src/business/zones.py` (fonctions pour le pipeline), `src/api/routes/zones.py` (API), zones initiales par la migration `0002`. Tests : `tests/test_business_zones.py`.

---

## C4 — Messages WebSocket webcam (Manal)

**Route :** `WS /api/live/ws` (`src/api/routes/live.py`).

**Principe :** la webcam est ouverte **dans le navigateur**, seulement après un clic explicite de l'utilisateur. Le composant React envoie des images JPEG au serveur. Le serveur répond, pour chaque image, avec les personnes suivies et leur état, et pousse les alertes dès qu'elles apparaissent. Aucune image n'est conservée, sauf les images justificatives des alertes (C2).

**Cadence :** le client n'envoie l'image suivante qu'après avoir reçu la réponse `frame` de la précédente. Le débit s'adapte ainsi seul à la vitesse du serveur, sans file d'attente (objectif ≈ 5 images/s). Les images sont redimensionnées côté client à 640 px de large au maximum.

### Client → serveur

| Message | Format | Rôle |
|---|---|---|
| `start` | texte JSON `{"type": "start", "zone_id": "chantier"}` | Ouvre une session webcam pour la zone choisie |
| image | **binaire** : une image JPEG | Image à analyser |
| `stop` | texte JSON `{"type": "stop"}` | Termine la session |

### Serveur → client

```json
{"type": "session_started", "session_id": "3f2b9c1e-…", "zone_id": "chantier", "required_ppe": ["helmet", "vest"]}
```

```json
{
  "type": "frame",
  "frame_idx": 57,
  "video_time_s": 11.4,
  "fps": 5.2,
  "persons": [
    {
      "track_id": 1,
      "label": "Person 1",
      "bbox": [120.0, 40.0, 300.0, 470.0],
      "state": "compliant",
      "ppe_detected": [{"ppe": "helmet", "conf": 0.9}, {"ppe": "vest", "conf": 0.83}],
      "ppe_missing": [],
      "ppe_uncertain": [],
      "reason": "EPI obligatoires détectés"
    }
  ],
  "ppe_boxes": [{"class": "helmet", "bbox": [170.0, 40.0, 240.0, 95.0], "conf": 0.9}]
}
```

```json
{"type": "alert", "alert": { "…": "objet Événement d'alerte de C2" }}
```

```json
{"type": "session_ended", "summary": { "…": "objet Résumé de session de C2" }}
```

```json
{"type": "error", "code": "unknown_zone", "message": "Zone inconnue : chantier-2"}
```

- `bbox` : en pixels de **l'image envoyée** par le client, pour pouvoir dessiner directement par-dessus.
- `fps` : moyenne glissante du nombre d'images analysées par seconde, affichée dans la vue.
- Une alerte n'est envoyée qu'**une fois** (mêmes règles de persistance et de délai que C2). Objectif : moins de 3 s entre la confirmation de la non-conformité et l'affichage.
- `reason` : même texte que dans C2, affichable tel quel. `ppe_boxes` : seulement les boîtes EPI dont la confiance atteint le `conf_threshold` de la zone.
- Pour une image, les messages `alert` éventuels sont envoyés **avant** le message `frame`.
- Codes d'erreur : `unknown_zone` (zone inconnue ou inactive), `zones_unavailable` (zones illisibles : base arrêtée), `not_started` (image ou `stop` reçus avant `start`), `bad_image`, `bad_message` (texte qui n'est pas un message JSON connu). Après une erreur, la session continue. Si le client se déconnecte sans `stop`, la session est fermée et son résumé enregistré.
- Un nouveau `start` sans `stop` termine la session en cours (message `session_ended`), puis en ouvre une nouvelle.
- Une session webcam terminée reste consultable avec `GET /api/analysis/{session_id}` (C2).
- Une seule session webcam à la fois (limite du CDC) : une seconde connexion reçoit `{"type": "error", "code": "busy"}`, puis est fermée.

**Page de test autonome :** `tools/live_test.html`, servie par `python tools/analysis_app.py` à l'adresse `http://127.0.0.1:8000/live`, en attendant le composant React.

**Intégration dans `main.py` :** `app.include_router(router)` depuis `src.api.routes.live`, en plus du routeur d'analyse (les modèles sont partagés).

**Livraison :** S3.

---

## C5 — API RAG (Hajar → Firdaous)

`POST /api/assistant/knowledge`

Requête :

```json
{"question": "Quand le port du casque est-il obligatoire ?"}
```

Réponse (200) :

```json
{
  "answer": "Le casque est obligatoire dans toute zone où ... [1]",
  "sources": [
    {"document": "guide_epi.pdf", "page": 12, "excerpt": "Le port du casque ..."}
  ],
  "found": true
}
```

- `sources` : passages réellement utilisés, avec le nom du document et la page (numérotée à partir de 1).
- `excerpt` : court extrait (≤ 300 caractères) pour l'affichage dans la page Assistant.
- **Abstention** : si aucun passage pertinent n'est trouvé, `found = false`, `sources = []` et `answer` = « Je n'ai pas trouvé cette information dans les documents indexés. »
- Si le LLM explique qu'il n'a pas trouvé l'information sans citer de passage (par exemple pour la loi d'un pays non couvert), `found = false`, `sources = []` et `answer` garde son explication.
- **Mode de secours** : si le LLM ne répond pas (Ollama arrêté, délai dépassé), `answer` commence par « Le modèle de langage n'est pas disponible pour le moment : voici les passages les plus pertinents des documents. », suivi des 2 meilleurs extraits numérotés [1], [2] ; `found = true` et `sources` contient ces 2 passages. Le format ne change pas.
- Temps de réponse sur CPU : ~30–40 s avec le LLM local (afficher un indicateur de chargement) ; abstention et mode de secours : < 2 s.
- Erreurs : `422` si `question` est vide.

**Réponse fictive pour Firdaous :** l'exemple ci-dessus peut être copié tel quel dans `data/mock/`.

**Intégration dans `main.py` (Firdaous) :**

```python
from src.assistant.rag.answer import warmup as rag_warmup
from src.assistant.rag.api import router as knowledge_router

app.include_router(knowledge_router)
rag_warmup()   # au démarrage : charge l'index, les modèles et le LLM local une seule fois
```

Prérequis : avoir construit l'index (`python -m training.reproduce --steps rag`).

**Livraison :** v1 fin S2 — ✅ route prête depuis le 16 déc., incluse dans `main.py` par Firdaous ; ✅ réponse rédigée par le LLM local (Ollama) depuis le 22 déc., avec mode extractif de secours.

---

## C6 — Schéma PostgreSQL (Firdaous)

Schéma complet : **`docs/database.md`** (tables, colonnes, contraintes, statistiques, conservation des images).

**Six tables**, dont les colonnes reprennent les champs de C2 et C3 :

| Table | Contenu | Source |
|---|---|---|
| `users` | Comptes (`hse` / `admin`), mot de passe chiffré | CDC §2 |
| `zones` | Règles de zone | C3 |
| `analysis_sessions` | Une ligne par session d'analyse, avec la copie des règles de la zone (`zone_rules`) et les comptes du résumé | C2 (résumé de session) |
| `person_results` | État d'une personne à un instant | C2 (résultat par personne) |
| `alerts` | Une alerte par EPI manquant, statut actuel (`pending` / `confirmed` / `rejected` / `corrected`) | C2 (événement d'alerte) |
| `alert_validations` | Historique des décisions du responsable HSE, en ajout seul | CDC §4 et §6 |

- **Confirmer** : l'EPI manque vraiment. **Rejeter** : fausse alerte, avec un motif obligatoire (`ppe_worn_not_detected`, `wrong_association`, `not_a_person`, `other`). **Corriger** : non-conformité réelle, mais mauvais EPI signalé (`corrected_ppe`).
- Statistiques : les alertes `rejected` sont exclues, les `pending` affichées à part ; le taux de conformité exclut les incertains, affichés séparément.
- Aucune donnée d'identité des travailleurs. Dates en UTC (`timestamptz`). Migrations avec Alembic.

**Points validés :**
- **Transmission du pipeline au métier** : appels Python directs à `src/business/recording.py` (ADR 020, 021). Image : `record_image_analysis` (une transaction). Vidéo et webcam : `start_session`, `record_alert` au fil de l'eau, `finish_session` ou `fail_session` ; pas de résultats image par image (le dashboard et le Data Assistant lisent les résumés et les alertes). Branché dans les routes de la vision par Manal (`tests/test_api_recording.py`).
- **« Corriger » et motifs de rejet** : ADR 023.
- **Précision des alertes à partir des rejets** : fausses alertes par motif et par zone dans le dashboard (ADR 026).

**Livraison :** ✅ schéma le 20 déc. ; modèles SQLAlchemy (`src/business/models.py`), 3 migrations Alembic et fonctions d'enregistrement le 23 déc. ; choix et mesures : ADR 021. Tests : `tests/test_business_db.py`, `tests/test_business_recording.py`.

---

## C7 — Interface LLM (Hajar → Firdaous)

Fichier : `src/assistant/llm.py`

```python
from src.assistant.llm import get_llm

from src.assistant.llm import LLMUnavailable, get_llm

llm = get_llm()                  # selon SAFETY_LLM : "ollama" (application) ou "fake" (tests, défaut)
try:
    text = llm.generate(prompt)  # str -> str
except LLMUnavailable:
    ...                          # mode de secours propre à chaque assistant
```

- Un seul point d'entrée : `generate(prompt: str) -> str`.
- **LLM retenu : modèle local `qwen3.5:4b` servi par Ollama** (choix du 22 déc.). Aucune clé, aucun coût, aucune donnée ne sort de la machine ; fonctionne sur CPU (~30–40 s pour une réponse de quelques phrases). Comparé sur les questions du RAG à `qwen2.5:3b` (citations moins fiables) et `qwen2.5:1.5b` (réponses fausses).
- Installation : installer Ollama, puis `ollama pull qwen3.5:4b`. Dans `.env` : `SAFETY_LLM=ollama` ; modèle, adresse et délai réglables (`SAFETY_OLLAMA_MODEL`, `SAFETY_OLLAMA_HOST`, `SAFETY_OLLAMA_TIMEOUT`).
- Température 0, réponse limitée à 300 tokens, modèle gardé en mémoire 30 min ; `llm.warmup()` le charge au démarrage.
- `LLMUnavailable` est levée si Ollama est arrêté, si le modèle n'est pas installé ou si le délai est dépassé. Le RAG passe alors en mode extractif (voir C5) ; le Data Assistant peut, par exemple, afficher directement le résultat de la requête.
- `FakeLLM` : réponse déterministe, aucune clé ni réseau ; `FakeLLM(reply="...")` pour forcer une réponse dans les tests.
- Règles : aucun envoi d'image, le LLM ne décide jamais de la conformité.
