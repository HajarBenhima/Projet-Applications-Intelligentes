# Schéma de la base de données — Safety (contrat C6)

> Auteure : Firdaous (piste 🟪). Utilisé par toutes : le pipeline vision y enregistre ses objets (C2), l'application y lit les zones (C3), le dashboard et le Data Assistant y lisent les statistiques.
> Base : **PostgreSQL 16** (`docker-compose.yml`). Modèles : **SQLAlchemy 2**. Migrations : **Alembic**.

---

## Principes

- **Mêmes noms que les contrats** : les colonnes reprennent exactement les champs JSON de C2 et C3 (`session_id`, `track_id`, `ppe`, `evidence_path`…). Enregistrer un objet du pipeline revient à copier ses champs.
- **Aucune donnée d'identité des travailleurs** (CDC §5) : une personne n'existe qu'à travers son `track_id` temporaire, valable dans une seule session d'analyse.
- **Dates en UTC avec fuseau** (`timestamptz`), comme les `timestamp` ISO 8601 de C2.
- **Rien n'est effacé de l'historique** : les décisions du responsable HSE sont ajoutées, jamais modifiées. Les zones sont désactivées, pas supprimées.
- **Les règles importantes sont vérifiées par la base elle-même** (contraintes `CHECK`), pas seulement par l'application.

## Vue d'ensemble

```
users ──────────────┐  (qui a modifié une zone, qui a validé une alerte)
                    │
zones ◄──── analysis_sessions ◄──── person_results
  ▲          (image, vidéo, webcam)    (une personne à un instant)
  │                 ▲
  └───────────── alerts ◄──── alert_validations
               (un EPI manquant)    (historique des décisions)
```

---

## Tables

### `users` — comptes d'accès (CDC §2)

| Colonne | Type | Contraintes | Rôle |
|---|---|---|---|
| `id` | `integer` | clé primaire, auto-incrémentée | Identifiant interne |
| `username` | `text` | unique, non nul, 3 à 50 caractères | Identifiant de connexion |
| `password_hash` | `text` | non nul | Mot de passe **chiffré** (bcrypt), jamais en clair |
| `role` | `text` | `hse` ou `admin` | Responsable HSE ou administrateur |
| `active` | `boolean` | défaut `true` | Un compte désactivé ne peut plus se connecter |
| `created_at` | `timestamptz` | défaut maintenant | Date de création |

- L'**administrateur** gère les zones et les comptes ; il **ne valide pas** les alertes. Le **responsable HSE** lance les analyses, valide les alertes et consulte le dashboard (CDC §2).
- Les travailleurs n'ont pas de compte.

### `zones` — règles de zone (C3)

| Colonne | Type | Contraintes |
|---|---|---|
| `zone_id` | `text` | clé primaire, format `^[a-z0-9-]{2,32}$`, **non modifiable** |
| `name` | `text` | non nul, 1 à 80 caractères |
| `required_ppe` | `text[]` | au moins un élément, valeurs parmi `helmet`, `vest` |
| `conf_threshold` | `double precision` | strictement entre 0 et 1 |
| `persistence_s` | `double precision` | ≥ 0 |
| `cooldown_s` | `double precision` | ≥ 0 |
| `active` | `boolean` | défaut `true` |
| `updated_at` | `timestamptz` | non nul, défaut maintenant |
| `updated_by` | `integer` | → `users.id`, nul pour les zones créées au premier démarrage |

- Format, règles et endpoints : voir **C3** dans `docs/contracts.md`.
- L'absence de doublons dans `required_ppe` est vérifiée par l'application.

### `analysis_sessions` — une ligne par session d'analyse (C2, « Résumé de session »)

| Colonne | Type | Contraintes | Rôle |
|---|---|---|---|
| `session_id` | `uuid` | clé primaire | **Créé par le pipeline** (C2) |
| `source_type` | `text` | `image`, `video` ou `webcam` | Type d'entrée |
| `zone_id` | `text` | non nul, → `zones.zone_id` | Zone choisie |
| `zone_rules` | `jsonb` | non nul | **Copie des 6 champs C3 de la zone au démarrage** |
| `status` | `text` | `processing`, `done` ou `failed` | Mêmes valeurs que C2 |
| `error` | `text` | nul sauf si `failed` | Message d'erreur |
| `started_at` | `timestamptz` | non nul | Début |
| `ended_at` | `timestamptz` | nul tant que la session est en cours ; ≥ `started_at` | Fin |
| `n_frames`, `n_persons`, `n_compliant`, `n_non_compliant`, `n_uncertain`, `n_alerts` | `integer` | ≥ 0, nuls tant que la session est en cours | Comptes du résumé C2 |
| `created_by` | `integer` | → `users.id` | Compte qui a lancé l'analyse |

- **Webcam :** la ligne est créée au `start` (`processing`). Les alertes arrivent pendant la session ; le résumé complète la ligne au `stop`.
- **Image :** la ligne est créée directement avec `status = done`.
- `n_persons` reste une **estimation** (nombre de `track_id` distincts, C2).

### `person_results` — état d'une personne à un instant (C2, « Résultat par personne »)

| Colonne | Type | Contraintes |
|---|---|---|
| `id` | `bigint` | clé primaire, auto-incrémentée |
| `session_id` | `uuid` | non nul, → `analysis_sessions` (suppression en cascade) |
| `frame_idx` | `integer` | ≥ 0 |
| `timestamp` | `timestamptz` | non nul |
| `video_time_s` | `double precision` | ≥ 0 |
| `track_id` | `integer` | ≥ 1 |
| `bbox` | `double precision[]` | exactement 4 valeurs `[x1, y1, x2, y2]` |
| `person_conf` | `double precision` | entre 0 et 1 |
| `state` | `text` | `compliant`, `non_compliant` ou `uncertain` |
| `ppe_detected` | `jsonb` | liste `[{"ppe": "vest", "conf": 0.81}]` |
| `ppe_missing` | `text[]` | EPI parmi `helmet`, `vest` |
| `ppe_uncertain` | `text[]` | EPI parmi `helmet`, `vest` |
| `reason` | `text` | Explication affichée telle quelle |

- Index sur `(session_id, track_id)` et `(session_id, frame_idx)` pour afficher le détail d'une session.
- Volume attendu : environ 5 résultats par seconde et par personne (C2), soit environ 9 000 lignes pour 10 minutes de webcam avec 3 personnes. C'est sans difficulté pour PostgreSQL.

### `alerts` — une alerte = un EPI manquant (C2, « Événement d'alerte »)

| Colonne | Type | Contraintes | Rôle |
|---|---|---|---|
| `alert_id` | `uuid` | clé primaire | **Créé par le pipeline** (C2) |
| `session_id` | `uuid` | non nul, → `analysis_sessions` (suppression **interdite**) | Session d'origine |
| `zone_id` | `text` | non nul, → `zones.zone_id` | Zone (reprise de C2) |
| `track_id` | `integer` | ≥ 1 | « Person 2 » |
| `ppe` | `text` | `helmet` ou `vest` | **EPI signalé par le système, jamais modifié** |
| `confidence` | `double precision` | entre 0 et 1 | Confiance (C2) |
| `timestamp` | `timestamptz` | non nul | Moment de l'alerte |
| `frame_idx` | `integer` | ≥ 0 | |
| `video_time_s` | `double precision` | ≥ 0 | |
| `evidence_path` | `text` | non nul | Chemin de l'image justificative (C2) |
| `evidence_deleted_at` | `timestamptz` | nul tant que l'image existe | Date de suppression de l'image |
| `evidence_hold_reason` | `text` | 1 à 500 caractères, rempli avec `evidence_hold_at` | Motif de la conservation pour incident |
| `evidence_hold_by` | `integer` | → `users.id` | Compte HSE qui a demandé la conservation |
| `evidence_hold_at` | `timestamptz` | | Date de mise sous conservation |
| `evidence_hold_released_at` | `timestamptz` | ≥ `evidence_hold_at` | Date de levée de la conservation |
| `status` | `text` | `pending`, `confirmed`, `rejected` ou `corrected`, défaut `pending` | **Statut actuel** (= dernière décision) |
| `corrected_ppe` | `text` | `helmet` ou `vest`, nul sauf si `corrected` | EPI réellement manquant |
| `created_at` | `timestamptz` | défaut maintenant | Enregistrement en base |

**Contraintes de cohérence :**
- `status = corrected` ⇔ `corrected_ppe` est renseigné, et `corrected_ppe ≠ ppe` ;
- `zone_id` est le même que celui de la session (vérifié par l'application).
- Une image sous conservation (`evidence_hold_at` rempli, `evidence_hold_released_at` vide) ne peut pas être supprimée : `evidence_deleted_at` reste vide (contrainte `no_delete_while_held`, migration `0003`).

**Index :** `timestamp`, `(zone_id, timestamp)`, `status` et `ppe`, pour les filtres du dashboard.

### `alert_validations` — historique des décisions du responsable HSE (CDC §4 et §6)

| Colonne | Type | Contraintes | Rôle |
|---|---|---|---|
| `id` | `bigint` | clé primaire, auto-incrémentée | |
| `alert_id` | `uuid` | non nul, → `alerts` (suppression interdite) | Alerte concernée |
| `decision` | `text` | `confirmed`, `rejected` ou `corrected` | Décision |
| `corrected_ppe` | `text` | `helmet` ou `vest` | Seulement si `corrected` |
| `reject_reason` | `text` | voir la liste ci-dessous | Seulement si `rejected` |
| `comment` | `text` | 1000 caractères au maximum | Commentaire libre |
| `validated_by` | `integer` | non nul, → `users.id` | Responsable HSE |
| `validated_at` | `timestamptz` | non nul, défaut maintenant | Date de la décision |

**Signification des décisions :**

| Situation | Décision | Effet sur les statistiques |
|---|---|---|
| L'EPI manque vraiment | `confirmed` | Non-conformité comptée pour `ppe` |
| **Fausse alerte** : l'EPI est porté ou il ne s'agit pas d'une personne | `rejected` | **Non comptée** |
| Non-conformité réelle, mais **mauvais EPI signalé** | `corrected` | Non-conformité comptée pour `corrected_ppe` |

**Motifs de rejet (`reject_reason`)** — ils servent à l'analyse des fausses alertes (CDC §9) :

| Valeur | Signification |
|---|---|
| `ppe_worn_not_detected` | EPI porté mais non détecté |
| `wrong_association` | EPI attribué à la mauvaise personne |
| `not_a_person` | La détection n'est pas une personne |
| `other` | Autre : **commentaire obligatoire** |

**Contraintes de cohérence :**
- `corrected` ⇔ `corrected_ppe` renseigné ; `rejected` ⇔ `reject_reason` renseigné ;
- `reject_reason = other` ⇒ commentaire non vide.

**Règles :**
- **Table en ajout seul** : une décision n'est jamais modifiée ni supprimée. Changer d'avis = ajouter une nouvelle décision.
- L'ajout d'une décision et la mise à jour de `alerts.status` et `alerts.corrected_ppe` se font **dans la même transaction**.
- Seul un compte de rôle `hse` peut valider (vérifié par l'application).

---

## Définition des statistiques (dashboard et Data Assistant, ADR 026)

Calculées par `src/business/stats.py` (lecture seule), utilisées par `GET /api/stats` et par le Data Assistant.

| Indicateur | Calcul |
|---|---|
| Personnes détectées | Somme de `n_persons` des sessions `done` (estimation) |
| Conformes / non conformes / incertaines | Sommes de `n_compliant`, `n_non_compliant`, `n_uncertain` |
| **Taux de conformité** | `n_compliant / (n_compliant + n_non_compliant)`. **Les incertains sont exclus du taux et affichés à part** (CDC §6 : « cas incertains comptabilisés séparément ») |
| **EPI les plus manquants** | Alertes `confirmed` et `corrected`, par EPI effectif = `corrected_ppe` s'il existe, sinon `ppe`. Les alertes `pending` sont affichées **à part**, les `rejected` sont exclues |
| **Taux de non-conformité par EPI** | Personnes différentes (session, `track_id`) avec une alerte validée pour cet EPI ÷ `n_persons` des sessions dont les règles (`zone_rules`) rendaient cet EPI obligatoire |
| Alertes par statut | `pending`, `confirmed`, `corrected`, `rejected` ; validées = confirmées + corrigées |
| **Personnes avec une alerte validée** | Personnes différentes (session, `track_id`) ayant au moins une alerte validée. Une personne sans casque ni gilet a **2 alertes** (une par EPI, validables séparément) mais compte pour **1 personne** |
| Fausses alertes | Alertes `rejected`, groupées par motif de la **dernière** décision et par zone |
| Évolution | Alertes par journée, dans le fuseau `SAFETY_TIMEZONE` (défaut Africa/Casablanca), calculé en Python avec le paquet `tzdata` à jour (le Maroc est à UTC+0 depuis le 20/09/2026), pas avec la base de fuseaux de PostgreSQL |
| Comparaison des zones | Personnes, taux de conformité et alertes de chaque zone |
| Historique des alertes | `GET /api/alerts`, triée par `timestamp` |

**Filtres :**
- **date** : `started_at` des sessions et `timestamp` des alertes, période `[start, end[` ;
- **zone** : `zone_id` ;
- **type d'EPI** : EPI effectif, appliqué **aux indicateurs issus des alertes** (les résumés de session ne détaillent pas les EPI ; la réponse le précise dans `ppe_filter_applies_to`).

Les alertes automatiques (`pending`) restent **toujours distinctes** des alertes vérifiées (CDC §9).

---

## Images justificatives (CDC §9, ADR 025)

- Le fichier JPEG est écrit par le pipeline dans `data/evidence/<session_id>/<alert_id>.jpg` (C2). La base ne stocke que le **chemin**.
- **Accès restreint** : uniquement par `GET /api/alerts/{id}/evidence`, réservé au rôle `hse`, sans cache navigateur, et seulement si le fichier se trouve dans le dossier des images (`SAFETY_EVIDENCE_DIR`, défaut `data/evidence`) : un chemin modifié en base ne peut pas exposer un autre fichier.
- **Durée de conservation** : **365 jours** par défaut (`SAFETY_EVIDENCE_RETENTION_DAYS`). `python -m src.business.purge_evidence` supprime le fichier et renseigne `evidence_deleted_at`. **L'alerte et son historique sont conservés.**
- **Conservation pour incident** : le HSE exclut une image de la purge, avec un motif obligatoire (`PUT /api/alerts/{id}/evidence/hold`), puis lève la conservation (`DELETE …/evidence/hold`).
- **Suppression manuelle** par le HSE (`DELETE /api/alerts/{id}/evidence`), refusée si l'image est conservée.

## Données initiales

- **Zones** : `chantier` et `entrepot`, reprises de `config/zones_dev.yaml` (critère du CDC : deux zones aux règles différentes).
- **Compte administrateur** : créé au premier démarrage à partir de `SAFETY_ADMIN_USERNAME` et `SAFETY_ADMIN_PASSWORD` (`.env`). **Aucun mot de passe par défaut dans le code.**

## Migrations

- **Alembic** : `alembic.ini` à la racine de `Projet/`, migrations dans `src/business/migrations/`.
- Création de la base : `docker compose up -d` puis `alembic upgrade head`.
- Toute modification du schéma passe par une nouvelle migration, décidée à trois (zone partagée).

---

## Enregistrement des objets du pipeline (C2 → C6)

Module `src/business/recording.py`, appelé par le pipeline vision **par appel Python direct** (ADR 020). Les fonctions reçoivent les dictionnaires C2 tels que `VisionSession` les produit.

| Moment | Appel | Effet en base |
|---|---|---|
| Début d'une vidéo ou d'une webcam | `start_session(session_id, source_type, zone_id, started_at, created_by=None)` | Session `processing` + copie des 6 règles C3 de la zone (`zone_rules`) |
| Frame gardée (`out.stored`) | `record_results(out.results)` | Lignes `person_results` |
| Alerte émise | `record_alert(alert)` | Ligne `alerts` en `pending` ; renvoie `False` si elle existait déjà |
| Fin d'analyse | `finish_session(session.finish())` | Comptes du résumé, `ended_at`, `done` |
| Erreur | `fail_session(session_id, message)` | `failed` + message |
| Image fixe | `record_image_analysis(summary, results, alerts)` | Tout en **une seule transaction** |

- Zone inconnue ou inactive : `ZoneNotFound` (C3). Session absente : `SessionNotFound`. Alerte non `pending`, ou d'une autre zone que sa session : `ValueError`.
- **Idempotent** : rappeler `start_session` ou `record_alert` avec le même identifiant ne crée pas de doublon.
- Sans session SQLAlchemy fournie (`db=`), chaque fonction ouvre la sienne et valide sa transaction.
- Tests avec une vraie `VisionSession` : `tests/test_business_recording.py`.


## Points à valider avec Hajar et Manal

1. **Manal** : la façon dont le pipeline transmet ses objets au métier (appel Python direct, déjà proposé dans C2). Il faut au minimum : création d'une session d'analyse, enregistrement des résultats, enregistrement d'une alerte, fin de session avec son résumé.
2. **Hajar** : la définition de la **précision des alertes** pour l'évaluation, qui pourra s'appuyer sur la part d'alertes `rejected`.
3. **Toutes** : la signification de « corriger » (mauvais EPI signalé) et les motifs de rejet.
