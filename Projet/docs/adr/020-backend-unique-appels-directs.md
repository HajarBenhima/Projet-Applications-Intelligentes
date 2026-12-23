# ADR 020 : Backend FastAPI unique, et appels Python directs entre la vision et le métier

Date : 23/12/2026 · Auteur : Moufti Firdaous

## Contexte
Le CDC (§7) prévoit un backend unique en Python qui regroupe la vision, le métier et l'assistant. Deux échanges relient la vision (piste Manal) au métier : le pipeline doit **lire les règles d'une zone** au début de chaque analyse (C3) et **enregistrer ses objets** (sessions, résultats, alertes, C2) dans PostgreSQL (C6). Il fallait choisir comment ces modules se parlent.

## Options étudiées
Mesures sur la machine de développement (Intel i5-10300H, CPU), PostgreSQL 16, médiane de 300 appels pour lire une zone :

| Option | Lecture d'une zone | Authentification du pipeline | Pièces à maintenir |
|---|---|---|---|
| Deux services (vision et métier séparés, échanges HTTP) | non mesuré : réseau en plus | compte technique et jeton à gérer | 2 serveurs, 2 déploiements |
| Un seul serveur, mais la vision appelle l'API métier en HTTP | **3,92 ms** | le pipeline doit se connecter (cookie, compte HSE) | un client HTTP interne |
| **Un seul serveur, appels Python directs** (`get_zone`, `recording.*`) | **0,96 ms** | aucune : même processus, droits vérifiés à l'entrée de la route | des fonctions documentées |

## Décision
Un seul serveur FastAPI (`src/api/main.py`), découpé en modules : `src/vision/` (Manal), `src/business/` (métier), `src/assistant/` (Hajar). La vision appelle le métier **par appel Python direct** :
- lecture des zones : `src.business.zones.get_zone(zone_id, active_only=True)` et `list_zones()` (C3) ;
- enregistrement : `src.business.recording.start_session`, `record_results`, `record_alert`, `finish_session`, `fail_session` et `record_image_analysis` (C2 vers C6).

Les fonctions reçoivent les dictionnaires C2 **tels que le pipeline les produit** ; elles ouvrent leur propre session de base de données si on ne leur en donne pas. Les droits restent contrôlés à l'entrée des routes HTTP (ADR 022), pas entre modules.

## Conséquences
- Environ 4 fois plus rapide qu'un appel HTTP local, et aucun compte technique à gérer pour le pipeline.
- Chaque module reste dans sa zone de code : le métier ne dépend pas du module vision (il renvoie des dictionnaires C3 ; `Zone.from_dict` les convertit côté vision).
- Les objets C2 sont vérifiés à l'enregistrement : zone connue et active, alerte `pending`, zone de l'alerte égale à celle de la session. Une analyse d'image est enregistrée en une seule transaction (tout ou rien), et chaque appel est idempotent (pas de doublon si le pipeline réessaie).
- Testé avec une vraie `VisionSession` du pipeline (faux analyseur) : `tests/test_business_recording.py`.
- À surveiller : un seul processus, donc une analyse vidéo longue partage le CPU avec l'API (déjà géré par la file d'attente des vidéos de la piste vision) ; un passage à plusieurs services demanderait de transformer ces appels en API HTTP.
