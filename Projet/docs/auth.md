# Comptes et authentification — Safety

> Auteure : Firdaous (piste 🟪). Décision et mesures : [ADR 022](adr/022-auth-cookie-httponly.md). Code : `src/business/auth.py`, `src/api/routes/auth.py`, `src/api/routes/users.py`, `src/business/create_admin.py`. Tests : `tests/test_business_auth.py`.

## Rôles (CDC §2)

| Rôle | Accès | Interdit |
|---|---|---|
| `hse` — responsable HSE | Analyses image/vidéo, webcam, alertes et validation, dashboard, assistants | Zones et comptes |
| `admin` — administrateur | Zones, EPI obligatoires, comptes | Analyses, **validation des alertes** |

Les travailleurs n'ont aucun compte. `/health` reste public.

## Choix : jeton JWT dans un cookie `httpOnly`

Après la connexion, le serveur dépose un cookie `safety_session` qui contient un **jeton JWT signé** (identifiant du compte, date d'émission, expiration).

| Propriété du cookie | Valeur | Raison |
|---|---|---|
| `HttpOnly` | oui | Illisible par le JavaScript : un script injecté ne peut pas voler la session |
| `SameSite` | `Lax` | Le navigateur ne l'envoie pas sur une requête `POST` ou un WebSocket venant d'un autre site (protection CSRF) |
| `Secure` | `SAFETY_COOKIE_SECURE` (0 en local) | À activer derrière HTTPS |
| Durée | `SAFETY_SESSION_HOURS` (8 h par défaut) | Une journée de travail |

**Pourquoi un cookie plutôt que l'en-tête `Authorization`** : deux fonctionnalités obligatoires ne peuvent pas envoyer d'en-tête — les **images justificatives** affichées avec `<img>` (accès restreint, CDC §9) et le **WebSocket de la webcam** (C4). Avec un cookie, le navigateur l'envoie automatiquement dans les deux cas, sans mettre le jeton dans l'adresse.

**À chaque requête**, le jeton est vérifié (signature, expiration) puis **le compte est relu en base** : un compte désactivé perd l'accès immédiatement, et le rôle utilisé est toujours celui de la base.

## Mots de passe

- Chiffrés avec **bcrypt** ; jamais stockés ni journalisés en clair ; jamais renvoyés par l'API.
- Politique : **10 caractères minimum**, 72 octets maximum (limite de bcrypt).
- Connexion refusée : toujours le même message, « Identifiant ou mot de passe incorrect » (compte inexistant, mot de passe faux ou compte désactivé), avec le même temps de réponse et une pause d'une seconde, pour ne pas révéler quels comptes existent et ralentir les essais en série.

## Routes

| Méthode | Route | Accès | Rôle |
|---|---|---|---|
| `POST` | `/api/auth/login` | public | `{username, password}` → cookie + `{id, username, role}` · `401` sinon |
| `POST` | `/api/auth/logout` | public | supprime le cookie · `204` |
| `GET` | `/api/auth/me` | connecté | compte courant · `401` sinon |
| `GET` | `/api/users` | admin | liste des comptes (sans mot de passe) |
| `POST` | `/api/users` | admin | `{username, password, role}` → `201` · `409` identifiant pris · `422` données invalides |
| `PATCH` | `/api/users/{id}` | admin | `{active?, password?}` → `200` · `404` · `409` si l'admin se désactive lui-même |

**Protection des routes des autres pistes** : dans `src/api/main.py`, à l'inclusion des routeurs, sans modifier leur code — `/api/analysis/*`, `/api/live/ws` et `/api/assistant/knowledge` sont réservés au rôle `hse` (`401` sans connexion, `403` pour l'admin). Le WebSocket est refusé à la connexion sans cookie valide.

Pour les routes à venir : `Depends(require_hse)`, `Depends(require_admin)` ou `Depends(get_current_user)` (`src/business/auth.py`).

## Interface React

- En développement, **le proxy de Vite** (`web/vite.config.js`) transmet `/api` (y compris le WebSocket) et `/health` à FastAPI : pour le navigateur, page et API ont la même adresse, donc le cookie fonctionne et le CORS est inutile.
- `web/src/api/client.js` envoie les requêtes avec `credentials: "include"` et transforme les erreurs en `ApiError` (`status` 401, 403, 422…).
- Ouvrir l'interface sur `http://localhost:5173` (lancée avec `npm run dev`).

## Mise en place

1. Dans `.env` : `SAFETY_SECRET_KEY` (≥ 32 caractères, générée avec `python -c "import secrets; print(secrets.token_urlsafe(48))"`), `SAFETY_ADMIN_USERNAME` et `SAFETY_ADMIN_PASSWORD`.
2. `alembic upgrade head`
3. `python -m src.business.create_admin` — crée le premier administrateur ; ne change rien s'il existe déjà.
4. L'administrateur crée ensuite les comptes HSE depuis l'application (`POST /api/users`).

Sans `SAFETY_SECRET_KEY` valide, le serveur démarre mais le signale dans le terminal, et aucune connexion n'est possible.

Si PostgreSQL est arrêté, le serveur le signale au démarrage ; les routes qui utilisent la base répondent `503` (« Base de données indisponible : vérifier que PostgreSQL tourne ») au lieu d'une erreur 500, et `/health` indique `"database": "error"`. Solution : lancer Docker Desktop puis `docker compose up -d`.

## Limites (MVP)

- Pas de limitation du nombre d'essais par adresse IP au-delà de la pause d'une seconde.
- Pas de « mot de passe oublié » : l'administrateur peut redéfinir un mot de passe (`PATCH /api/users/{id}`).
- La déconnexion supprime le cookie ; un jeton copié avant la déconnexion reste valable jusqu'à son expiration (8 h), sauf si le compte est désactivé.
