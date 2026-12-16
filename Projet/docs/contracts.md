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

**Livraisons :** v0 mi-S2 · final mi-S3.

---

## C2 — Résultats d'analyse et alertes (Manal → Firdaous)

Le pipeline vision produit trois objets JSON. Le module métier les enregistre en base (C6).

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

_À remplir par Firdaous._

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
- Codes d'erreur : `unknown_zone`, `not_started` (image ou `stop` reçus avant `start`), `bad_image`, `bad_message` (texte qui n'est pas un message JSON connu). Après une erreur, la session continue. Si le client se déconnecte sans `stop`, la session est fermée et son résumé enregistré.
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
- Erreurs : `422` si `question` est vide.

**Réponse fictive pour Firdaous :** l'exemple ci-dessus peut être copié tel quel dans `data/mock/`.

**Intégration dans `main.py` (Firdaous) :**

```python
from src.assistant.rag.answer import warmup as rag_warmup
from src.assistant.rag.api import router as knowledge_router

app.include_router(knowledge_router)
rag_warmup()   # au démarrage : charge l'index et les modèles une seule fois (~20 s), ensuite ~0,8 s par question
```

Prérequis : avoir construit l'index (`python -m training.reproduce --steps rag`).

**Livraison :** v1 fin S2 — ✅ route prête depuis le 16 déc. (recherche + reranker + abstention ; réponse rédigée par `FakeLLM` tant que le LLM n'est pas branché).

---

## C6 — Schéma PostgreSQL (Firdaous)

_À remplir par Firdaous (`docs/database.md`)._

---

## C7 — Interface LLM (Hajar → Firdaous)

Fichier : `src/assistant/llm.py`

```python
from src.assistant.llm import get_llm

llm = get_llm()            # FakeLLM tant que SAFETY_LLM=fake (défaut)
text = llm.generate(prompt)  # str -> str
```

- Un seul point d'entrée : `generate(prompt: str) -> str`.
- `FakeLLM` : réponse déterministe, aucune clé ni réseau ; `FakeLLM(reply="...")` pour forcer une réponse dans les tests.
- Le vrai LLM est choisi au checkpoint du 9 et branché dans `get_llm()` sans changer le code des assistants. La clé éventuelle va dans `.env` (jamais commitée).
- Règles : aucun envoi d'image, le LLM ne décide jamais de la conformité.
