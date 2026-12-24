# ADR 022 : Authentification par jeton JWT dans un cookie httpOnly, compte relu en base à chaque requête

Date : 23/12/2026 · Auteur : Moufti Firdaous

## Contexte
Le CDC (§2) distingue deux rôles : le responsable HSE (analyses, webcam, alertes, dashboard, assistants) et l'administrateur (zones et comptes, **pas** de validation des alertes). Les images justificatives doivent avoir un accès restreint (§9). Deux éléments de l'interface ne peuvent pas envoyer d'en-tête HTTP : la balise `<img>` des images justificatives et le WebSocket de la webcam (C4).

## Options étudiées
Mesures sur la machine de développement (Intel i5-10300H, CPU), PostgreSQL 16, médiane de 300 requêtes :

| Option | `<img>` protégée | WebSocket webcam | Jeton lisible par le JavaScript | Désactivation immédiate d'un compte |
|---|---|---|---|---|
| JWT dans l'en-tête `Authorization` (stockage `localStorage`) | ❌ chaque image à télécharger en JavaScript | ❌ jeton dans l'adresse (`?token=…`), donc dans les journaux | oui (vol possible par un script injecté) | non, attendre l'expiration |
| Session côté serveur (table de sessions) | ✅ | ✅ | non | oui, mais une table et un ménage en plus |
| **JWT dans un cookie `HttpOnly`, `SameSite=Lax`, compte relu en base** | **✅** | **✅** | **non** | **oui** |

Coût mesuré de l'option retenue :

| Mesure | Valeur |
|---|---|
| Connexion (`POST /api/auth/login`, bcrypt coût 12) | ≈ 260 ms (hachage bcrypt ≈ 216 ms) |
| Requête authentifiée (`GET /api/auth/me` : signature + compte relu en base) | 5,6 ms, contre 3,2 ms pour `/health` non protégé : **≈ 2,3 ms de surcoût** |
| Vérification de la signature seule | ≈ 55 µs |
| Taille du jeton / du cookie | 143 / ≈ 205 caractères |

## Décision
Un jeton JWT signé (HS256, clé `SAFETY_SECRET_KEY` ≥ 32 caractères, expiration 8 h) est déposé dans le cookie `safety_session` (`HttpOnly`, `SameSite=Lax`, `Secure` derrière HTTPS). À chaque requête, la signature et l'expiration sont vérifiées **puis le compte est relu en base** : son état actif et son rôle viennent toujours de PostgreSQL, pas du jeton. Mots de passe chiffrés avec bcrypt (coût 12, 10 caractères minimum). Les routes d'analyse, de webcam et du RAG sont réservées au rôle `hse` dans `src/api/main.py`, sans modifier le code des autres pistes. En développement, le proxy de Vite donne la même adresse à la page et à l'API.

## Conséquences
- Images justificatives et WebSocket protégés sans code spécial côté React : le navigateur envoie le cookie seul.
- Un compte désactivé ou changé de rôle par l'administrateur est pris en compte à la requête suivante ; le surcoût (≈ 2 ms) est négligeable devant une analyse d'image.
- Refus de connexion indistinct (compte inexistant, mot de passe faux, compte désactivé), temps de réponse égalisé et pause d'1 s : ≈ 1 essai par seconde au plus.
- Protection CSRF assurée par `SameSite=Lax` : le navigateur n'envoie pas le cookie sur un `POST` ou un WebSocket venant d'un autre site.
- À surveiller : la page et l'API doivent avoir la même adresse (proxy Vite en développement, ou FastAPI qui sert le React compilé pour la démo) ; `SAFETY_COOKIE_SECURE=1` obligatoire derrière HTTPS ; une déconnexion ne révoque pas un jeton copié avant (il reste valable jusqu'à 8 h, sauf compte désactivé).
- 34 tests (`tests/test_business_auth.py`) couvrent ces règles. Détails : `docs/auth.md`.
