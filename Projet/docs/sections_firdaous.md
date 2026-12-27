# Sections prêtes à intégrer : piste 🟪 Firdaous

> Parties de la piste Firdaous (application, métier, Data Assistant) pour le **rapport final**, sur le modèle de `docs/sections_hajar.md`. Le **README** est déjà à la racine (`README.md`). Chaque chiffre vient d'une mesure notée dans un ADR (`docs/adr/020` à `026`) ; machine de mesure : Intel i5-10300H, PostgreSQL 16, sans GPU.

---

## A. Rapport final : architecture de l'application (piste Firdaous)

### Rôle de la piste
Transformer les résultats du pipeline vision (C2) en un **outil de supervision HSE** : base de données, comptes et rôles, zones et règles d'EPI, enregistrement des analyses, validation des alertes, images justificatives, statistiques, Data Assistant et interface web.

### Choix principaux

| Sujet | Décision | Pourquoi, en chiffres | ADR |
|---|---|---|---|
| Backend | **Un seul serveur FastAPI** ; vision, métier et assistants s'appellent en Python | Appel direct 0,96 ms contre 3,92 ms par HTTP local ; un seul service à lancer | 020 |
| Base de données | **PostgreSQL 16 dans Docker**, SQLAlchemy 2, migrations Alembic ; **copie des règles de la zone dans chaque session** | Image enregistrée en une transaction : 16,9 ms ; 5 000 résultats de vidéo : 1,0 s ; lecture d'une zone : 0,58 ms | 021 |
| Authentification | **JWT signé dans un cookie httpOnly**, compte relu en base à chaque requête, rôles `hse` et `admin` | Le jeton n'est pas lisible par JavaScript ; désactiver un compte prend effet immédiatement ; connexion ≈ 260 ms (bcrypt), surcoût ≈ 2,3 ms par requête | 022 |
| Validation des alertes | **Confirmer, rejeter avec un motif, corriger l'EPI** ; historique en **ajout seul**, garanti par un déclencheur | Décision enregistrée en 6,3 ms, liste paginée en 2,6 ms ; les motifs de rejet servent à analyser les erreurs du modèle | 023 |
| Images justificatives | Accès **réservé au responsable HSE**, conservées **1 an**, **conservation pour incident**, suppression manuelle possible | Purge de 1 000 images en 0,81 s ; une image conservée ne peut pas être supprimée, même par erreur (contrainte en base) | 025 |
| Statistiques | **Un seul module de requêtes** pour le dashboard et le Data Assistant ; taux par EPI ; journées au fuseau local | Dashboard complet sur 2 000 sessions et 10 000 alertes : 57 ms (17 ms filtré) ; fuseau à jour (Maroc à UTC+0 depuis le 20/09/2026) | 026 |
| Data Assistant | **Règles d'abord, LLM en secours** sur une liste fermée de 10 requêtes ; phrase du LLM **refusée si un nombre n'est pas dans les données** | Analyse de la question en 66 µs ; réponse sans LLM en 9 ms ; un seul appel au LLM pour les questions habituelles ; question inhabituelle (deux appels) : 12 s sur le PC de démonstration, modèle chargé | 024 |

### Parcours dans l'application

| Rôle | Pages | Ce qu'il peut faire |
|---|---|---|
| Administrateur | Zones, Utilisateurs | Créer et modifier les zones (EPI obligatoires, seuil, persistance, délai entre alertes), désactiver une zone utilisée ; créer et désactiver des comptes. **Aucun accès aux alertes** (séparation des rôles) |
| Responsable HSE | Analyse, Alertes, Dashboard, Assistant | Lancer une analyse (image, vidéo, ou webcam dans l'onglet fourni par la piste vision), valider les alertes, consulter les statistiques, interroger les deux assistants |

L'interface (React, thème clair, menu en haut) affiche les personnes encadrées par état (vert conforme, rouge non conforme, jaune incertain), une miniature de l'image sur chaque alerte, un anneau de conformité et des graphiques sur le dashboard. Avec un filtre EPI, les chiffres globaux non filtrables sont remplacés par ceux de l'EPI choisi, pour qu'aucun chiffre affiché ne soit trompeur (ADR 026).

### Qualité
- **230 tests** pour la piste (métier et API), tous sur une vraie base PostgreSQL temporaire créée par les migrations ; l'enregistrement est testé avec la vraie `VisionSession` de la piste vision.
- Chiffres du dashboard et du Data Assistant **vérifiés à la main** sur un jeu de données calculé à l'avance ; 21 questions de test du Data Assistant (français et anglais) et les cas hors périmètre.
- Interface : lint et build sans erreur ; chaque page parcourue dans un navigateur sans interface graphique, sur des réponses réelles de l'API, sans erreur JavaScript.
- Deux défauts trouvés et corrigés grâce aux tests : journées du dashboard décalées d'une heure (ancienne règle de fuseau dans PostgreSQL) et conservation d'une image refusée par la base dans un cas particulier (ordre des écritures).

---

## B. Rapport final : résultats face aux critères du CDC (piste Firdaous)

| Critère (CDC §6 et §9) | Objectif | Mesuré | Verdict |
|---|---|---|---|
| Contenu de chaque alerte | date et heure, zone, identifiant temporaire, EPI, score de confiance, image justificative, statut, commentaire | Tous les champs présents en base, dans l'API (`/api/alerts`) et dans la page Alertes ; l'EPI corrigé est gardé à côté de l'EPI signalé | ✅ |
| Validation HSE avec historique | oui | Confirmer, rejeter (4 motifs), corriger ; chaque décision datée, avec son auteur ; modification et suppression de l'historique refusées par la base | ✅ |
| Alertes automatiques distinctes des alertes confirmées | oui | Statut `pending` jusqu'à la décision ; les alertes en attente sont comptées à part partout (cartes, graphiques, Data Assistant) | ✅ |
| Dashboard | personnes détectées, conformes, non conformes, taux, EPI les plus manquants, historique, filtres date / zone / EPI | Tous présents, plus le taux par EPI, l'évolution par jour, la comparaison des zones et les fausses alertes par motif ; historique dans la page Alertes, mêmes filtres | ✅ |
| Data Assistant sur un jeu de questions de test | réponses correctes | 21 / 21 questions comprises et chiffres exacts (vérifiés à la main) ; questions sur les règles renvoyées vers le RAG ; « pas de données » sans appeler le LLM ; 48 tests | ✅ (avec le LLM : 12 s pour une question inhabituelle, modèle chargé) |
| Deux zones aux règles différentes | oui | Zones en base, modifiables par l'administrateur, relues au début de chaque analyse par la vision ; règles copiées dans chaque session | ✅ (avec la piste vision) |
| Images : accès restreint, durée définie, suppression possible | oui | Réservées au rôle HSE, 365 jours puis purge, conservation pour incident, suppression manuelle | ✅ |
| Aucune identification des travailleurs | oui | Seul un numéro temporaire par session est enregistré ; aucune donnée d'identité dans le schéma | ✅ |
| Parcours complet analyse → alerte → validation → statistiques | oui | Les analyses (image, vidéo, webcam) sont enregistrées en base par les routes de la vision (Manal, `tests/test_api_recording.py`) ; les alertes arrivent « en attente » dans la page Alertes avec leur image, puis dans le dashboard et le Data Assistant | ✅ |

---

## C. Rapport final : coût (piste Firdaous)

| Poste | Mesure | Coût financier |
|---|---|---|
| Base de données | PostgreSQL 16 en local (Docker), image `postgres:16-alpine` | 0 € |
| Enregistrement d'une analyse | 16,9 ms par image ; ≈ 0,2 ms par résultat de vidéo | 0 € |
| Dashboard | 57 ms pour 2 000 sessions et 10 000 alertes | 0 € |
| Data Assistant | 9 ms sans LLM ; **un appel au LLM local** par question habituelle, deux pour une formulation inhabituelle (12 s mesurées, modèle chargé ; 112 s au premier appel, chargement du modèle) ; **aucun appel à une API externe** | 0 € |
| Connexion | ≈ 260 ms (bcrypt, voulu contre les essais de mots de passe) | 0 € |
| Stockage des images | une image JPEG par alerte (1 280 px au plus, C2), conservée 1 an | négligeable |
| Interface | 89 Ko compressés au chargement ; la page Dashboard (graphiques) n'est chargée qu'à la première visite | 0 € |

**Lecture :** la piste ne coûte rien en argent et n'envoie aucune donnée à l'extérieur. Le seul coût visible est la **latence du LLM local** dans le Data Assistant ; elle est limitée à un appel par question, et la réponse calculée reste disponible en quelques millisecondes si le LLM est arrêté.

---

## D. Rapport final : risques et limites (piste Firdaous)

| Risque | Probabilité / impact | Mesure en place | Ce qui reste |
|---|---|---|---|
| Le LLM écrit un chiffre faux dans une réponse du Data Assistant | Moyenne / élevé | Chiffres calculés par des requêtes prédéfinies ; phrase refusée si elle contient un nombre absent des données | Un chiffre écrit en lettres ou un mot faux (« confirmées » au lieu de « en attente ») ne serait pas détecté |
| Question formulée autrement que prévu | Moyenne / faible | Règles français et anglais, puis LLM en secours sur la liste fermée ; sinon, exemples proposés | Pas de darija ; une question qui combine deux demandes reçoit une seule réponse |
| Comptages de personnes surestimés | Moyenne / moyen | Une personne = (session, numéro de suivi) ; présentés comme des estimations (CDC §9) | Un changement de numéro par le suivi compte une personne deux fois |
| Changement de règle de fuseau horaire | Faible / moyen | Journées calculées avec le paquet `tzdata` à jour, pas avec PostgreSQL ; testé avant et après le 20/09/2026 | Mettre `tzdata` à jour si les règles changent encore |
| Base arrêtée pendant la démo | Faible / élevé | `/health` l'indique ; l'API répond 503 avec un message clair au lieu de planter | Lancer Docker avant la démo |
| Images conservées trop longtemps | Faible / moyen | Purge après 365 jours (`python -m src.business.purge_evidence`) | Planifier la purge chaque jour sur un vrai déploiement |
| Session volée sur un réseau non chiffré | Faible en local / élevé en production | Cookie httpOnly et SameSite ; option `SAFETY_COOKIE_SECURE=1` | HTTPS obligatoire pour un déploiement réel |
| Démo sur une base presque vide | Moyenne / moyen | Parcours complet branché (analyse → alerte → validation → statistiques) ; données de démonstration possibles sur une base séparée | Faire quelques analyses avant la démo pour que le dashboard ait de l'historique |
