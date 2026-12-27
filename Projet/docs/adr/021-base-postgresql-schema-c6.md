# ADR 021 : Base PostgreSQL, schéma C6 et copie des règles de zone dans chaque session

Date : 27/12/2026 · Auteur : Moufti Firdaous

## Contexte
L'application doit conserver les comptes, les zones (C3), les sessions d'analyse, les résultats par personne et les alertes du pipeline (C2), les décisions du responsable HSE et l'historique, puis en tirer des statistiques filtrables (CDC §6). Les règles d'une zone peuvent changer à tout moment (administrateur) alors que les anciennes analyses doivent rester interprétables. Les personnes filmées ne doivent pas être identifiées (CDC §9). Trois personnes développent sur Windows et Mac, sans serveur commun.

## Options étudiées

| Question | Options | Choix et raison |
|---|---|---|
| Moteur | (a) SQLite · (b) MongoDB · (c) **PostgreSQL 16** | (c) : écritures simultanées (vidéo en tâche de fond + interface), contraintes `CHECK` et déclencheurs pour les règles métier, `jsonb` pour les règles copiées, fuseaux et `timestamptz` ; (a) verrouille le fichier entier en écriture, (b) n'offre ni contraintes ni jointures pour les statistiques |
| Installation | (a) PostgreSQL installé sur chaque PC · (b) **Docker Compose** (`postgres:16-alpine`) | (b) : même version pour les trois, une commande (`docker compose up -d`), données dans un volume ; port réglable (`POSTGRES_PORT`) si un PostgreSQL local occupe déjà 5432 |
| Accès | (a) SQL écrit à la main · (b) **SQLAlchemy 2 typé + migrations Alembic** | (b) : modèles relus par les tests, schéma versionné (0001 schéma, 0002 zones initiales, 0003 conservation des images), `alembic upgrade head` met chaque base au même niveau |
| Règles d'une analyse passée | (a) relire la zone actuelle · (b) **copier les 6 champs C3 dans la session** (`analysis_sessions.zone_rules`, `jsonb`) | (b) : une analyse reste jugée avec les règles du moment ; les statistiques par EPI utilisent cette copie (ADR 026) ; une zone utilisée se désactive au lieu d'être supprimée |
| Identité des personnes | (a) identifiant persistant · (b) **`track_id` temporaire, valable dans la session** | (b) : aucune donnée d'identité, aucune réidentification (CDC §9) ; le nombre de personnes reste une estimation |
| Dates | (a) heure locale · (b) **UTC (`timestamptz`)**, journées calculées au fuseau de l'utilisateur | (b) : pas d'ambiguïté au changement d'heure (le Maroc est revenu à UTC+0 le 20/09/2026, ADR 026) |

Mesures (Intel i5-10300H, PostgreSQL 16, 27/12/2026) :

| Opération | Temps |
|---|---|
| Créer le schéma complet (3 migrations Alembic) | 0,78 s |
| Enregistrer une analyse d'image (session, 5 personnes, 2 alertes, résumé) en **une transaction** | 16,9 ms (médiane sur 30) |
| Enregistrer 5 000 résultats de vidéo par lots de 50 | 1,0 s (≈ 0,2 ms par ligne) |
| Lire les règles d'une zone (`get_zone`, au début de chaque analyse) | 0,58 ms |

## Décision
**PostgreSQL 16 dans Docker**, schéma C6 de six tables (`users`, `zones`, `analysis_sessions`, `person_results`, `alerts`, `alert_validations`) décrit dans `docs/database.md`, modèles SQLAlchemy 2 (`src/business/models.py`) et migrations Alembic. Chaque session d'analyse **copie les règles de sa zone** au démarrage. Le pipeline écrit en base par appels Python directs (`src/business/recording.py`, ADR 020) ; l'enregistrement d'une image se fait en une seule transaction, celui d'une vidéo au fil de l'eau.

## Conséquences
- Les règles métier sont aussi garanties par la base : statut et décision cohérents (`CHECK`), historique des validations en ajout seul (déclencheur, ADR 023), image conservée pour incident impossible à supprimer (ADR 025).
- Modifier une zone n'altère ni les anciennes analyses ni leurs statistiques ; une zone déjà utilisée ne peut que se désactiver.
- Docker est nécessaire pour lancer l'application ; sans base, `/health` signale `database: error` et les routes répondent 503 au lieu de planter.
- Le coût d'enregistrement (≈ 17 ms par image, 0,2 ms par résultat) reste faible devant l'aller-retour d'une image webcam dans le pipeline (61 ms en médiane, `docs/vision.md`).
- Tests : chaque module de tests crée une base PostgreSQL temporaire et y applique les migrations (`tests/pg_fixtures.py`) ; ils sont ignorés si PostgreSQL n'est pas joignable.
