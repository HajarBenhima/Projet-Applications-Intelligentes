# ADR 003 : clé API et origines autorisées

Date : 29/11/2026 · Auteurs : Ouafri Manal

## Contexte
L'API ne doit répondre qu'aux clients qui ont une clé, et la clé ne doit être ni dans le code ni dans Git. Seule la page web servie sur `http://localhost:5500` doit pouvoir appeler l'API depuis un navigateur.

## Options étudiées
**Où transmettre la clé ?**
1. En-tête `X-API-Key` : n'apparaît ni dans l'URL ni dans les données.
2. URL (`?key=...`) : simple, mais la clé est enregistrée dans les journaux et l'historique.
3. Corps JSON : mélange la clé et les données du relevé, et ne marche pas pour les GET.

**Quelles origines autoriser ?**
1. Une liste précise dans `.env` : contrôle total, modifiable sans toucher au code.
2. `*` : aucune configuration, mais n'importe quel site peut appeler l'API.

## Décision
- La clé passe dans l'en-tête `X-API-Key`. L'URL ferait fuiter la clé ; le corps mélangerait authentification et données.
- Les origines sont une liste dans `.env` (`MAINTAI_CORS_ORIGINS`). `*` ferait perdre le contrôle sur les sites qui appellent l'API.

## Conséquences
- `.env` n'est jamais commité ; `.env.example` l'est, avec une fausse valeur.
- uvicorn doit être lancé avec `--env-file .env` (sinon 500), et relancé après chaque modification de `.env`.
- CORS ne bloque que les navigateurs : curl passe quand même, c'est la clé qui protège l'API.
