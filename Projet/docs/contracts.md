# Contrats d'interface — brouillons

> Brouillons écrits le lundi 7 décembre, à valider au checkpoint du mercredi 9.
> Chaque fournisseuse remplit sa section ; les autres travaillent dès maintenant avec un substitut au même format.

---

## C1 — Modèle de détection (Hajar → Manal)

**Fichier livré :** `models/ppe_best.pt` (poids Ultralytics YOLO, hors Git ou via Git LFS).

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

_À remplir par Manal._

---

## C3 — Règles de zone (Firdaous → Manal)

_À remplir par Firdaous._

---

## C4 — Messages WebSocket webcam (Manal)

_À remplir par Manal._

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

**Livraison :** v1 fin S2.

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
