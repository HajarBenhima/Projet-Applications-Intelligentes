# Safety : détection et surveillance intelligente du port des EPI

**Rapport final** · Module Développement et déploiement d'applications intelligentes · EMSI, S9, décembre 2026

| Membre | Piste |
|---|---|
| Benhima Hajar | Données, modèle YOLO, évaluation, assistant documentaire (RAG), LLM |
| Ouafri Manal | Pipeline vision, suivi, conformité, alertes, temps réel |
| Moufti Firdaous | Base de données, API métier, comptes, validation, statistiques, Data Assistant, interface |

Documents de référence : cahier des charges `docs/CDC-Safety.md`, contrats entre pistes `docs/contracts.md` (C1 à C7), décisions `docs/adr/`, installation `README.md`.

---

## 1. Résumé

Safety aide un responsable HSE à vérifier le port du **casque** et du **gilet haute visibilité** sur des images, des vidéos ou le flux d'une webcam. Chaque personne est classée **conforme**, **non conforme** ou **incertaine** selon les EPI obligatoires de la zone choisie. Une non-conformité persistante crée une **alerte « en attente »**, avec une image justificative, que le responsable **confirme, rejette ou corrige**. Un **dashboard** et deux **assistants** complètent l'outil : un Data Assistant sur les résultats enregistrés, et un assistant documentaire (RAG) qui cite le document et la page.

L'approche est hybride :
- du **deep learning** pour détecter : YOLO11n fine-tuné pour les EPI, YOLO11n COCO pour les personnes ;
- un **algorithme de suivi** (ByteTrack) ;
- des **règles métier** pour l'association, la conformité et les alertes ;
- un **LLM local**, qui ne reçoit aucune image et ne décide jamais de la conformité.

La décision finale reste toujours humaine.

**Résultats principaux :**

| Ce qui est tenu | Ce qui ne l'est pas |
|---|---|
| Temps réel : 14,5 img/s pour un objectif de 5 ; alerte en 2,1 s pour un objectif < 3 s | Recall des non-conformités : 70,8 % pour un objectif de 90 % |
| Précision des alertes : 91,9 % (objectif 75 %) | Gain de recall face à la baseline : −18,8 points pour un objectif de +5 |
| Validation avec historique, dashboard filtrable | |
| Data Assistant : 21/21 questions de test | |
| RAG cité à 100 %, aucune réponse inventée hors corpus | |

Le modèle fine-tuné bat la baseline sur son propre dataset, mais pas sur un jeu de test d'un autre domaine (SH17). Ce résultat est présenté tel quel, avec sa cause (§ 4.2).

---

## 2. Besoin et décision

- **Utilisateur principal :** le responsable HSE. L'**administrateur** gère seulement les zones, les EPI obligatoires et les comptes ; il ne valide pas les alertes. Les travailleurs n'ont aucun compte.
- **Décision aidée :** quelles personnes nécessitent une vérification du port des EPI. C'est une aide à la vérification, jamais une sanction.
- **Coût des erreurs :**
  - un **faux négatif** (personne sans EPI non signalée) laisse un risque d'accident : **c'est l'erreur la plus grave** ;
  - un **faux positif** fait perdre du temps et peut mettre un travailleur en cause injustement.
- **Conséquence :**
  - la métrique principale est le **recall des non-conformités au niveau de la personne** ;
  - les faux positifs sont limités par l'état « incertain », la persistance et la validation humaine.

---

## 3. Architecture

### 3.1 Vue d'ensemble

```
                         Navigateur (React + Vite, web/)
                REST + cookie de session   │   WebSocket (webcam, une image à la fois)
                                           ▼
                        API FastAPI unique (src/api/main.py)
   ┌───────────────────────────┬───────────────────────────┬──────────────────────────────┐
   │ Vision (src/vision/)      │ Métier (src/business/)    │ Assistant (src/assistant/)   │
   │ YOLO11n COCO : personnes  │ comptes, rôles, zones     │ RAG : ChromaDB, embeddings,  │
   │ YOLO11n fine-tuné : EPI   │ enregistrement, alertes   │ reranker, citations          │
   │ ByteTrack, association,   │ validation, statistiques  │ Interface LLM (Ollama,       │
   │ conformité, persistance   │ Data Assistant            │ qwen3.5:4b) + faux LLM       │
   └─────────────┬─────────────┴─────────────┬─────────────┴──────────────┬───────────────┘
                 │ appels Python directs (ADR 020)                         │
                 ▼                           ▼                             ▼
     models/ppe_best.pt (C1)      PostgreSQL 16 (Docker, C6)      data/chroma/ (index RAG)
     convertis en OpenVINO        data/evidence/ (images          Ollama local (port 11434,
                                  justificatives, accès HSE)      joint seulement par l'API)
```

**Contrats entre pistes** (`docs/contracts.md`) :

| Contrat | Objet | Sens |
|---|---|---|
| C1 | Modèle de détection : classes, format des boîtes, seuils | Hajar → Manal |
| C2 | Résultats d'analyse et alertes | Manal → Firdaous |
| C3 | Règles de zone | Firdaous → Manal |
| C4 | Messages WebSocket de la webcam | Manal |
| C5 | API RAG | Hajar → Firdaous |
| C6 | Schéma PostgreSQL | Firdaous |
| C7 | Interface LLM | Hajar → Firdaous |

**Rôles et sécurité :**
- deux rôles, `hse` et `admin`, avec un jeton JWT signé dans un cookie `HttpOnly` et `SameSite=Lax` ;
- le compte est relu en base à chaque requête ;
- mots de passe chiffrés avec bcrypt ;
- les secrets sont dans `.env`, jamais versionné (modèle : `.env.example`) ;
- `/health` est public ;
- codes de réponse : 401 si l'utilisateur n'est pas connecté, 403 si son rôle n'a pas le droit (ADR 022).

### 3.2 Données et modèle de détection (piste Hajar)

| Étape | Choix | Pourquoi | ADR |
|---|---|---|---|
| Dataset | **Construction-PPE** (Ultralytics, CC BY 4.0), ramené à 3 classes : `person`, `helmet`, `vest` | Seule source vérifiée qui réunit notre domaine (chantiers), les trois classes et une licence claire. Les classes « sans casque / sans gilet » sont retirées : l'absence se déduit de l'association | 001 |
| Découpage | test = validation officielle (**200 images**, jamais vues) ; entraînement / validation = 85 / 15 du train officiel, **seed 42** (**680 / 120**) ; aucun doublon MD5 entre les splits | Pas de fuite entre l'entraînement et le test | 001 |
| Baseline | **SafetyVision v2** (YOLOv8s, 80 304 images Roboflow) pour les EPI + **YOLO11n COCO** pour les personnes, sans fine-tuning, décision image par image | Le CDC exige un modèle déjà capable de détecter les EPI ; un modèle COCO seul ne les connaît pas | 002 |
| Modèle | **YOLO11n fine-tuné** : 60 époques, image 640, batch 16, seed 42 ; GPU T4 sur Colab (≈ 21 min) ; 2,6 M de paramètres, 5,5 Mo | Bat la baseline sur les trois classes du test du dataset (rappel casque 0,813 contre 0,646) et reste léger sur CPU | 003 |
| Seuil | Inférence à 0,10, puis filtrage par le **`conf_threshold` de la zone (0,40)** | À 0,40, la précision des casques est de 0,947 contre 0,759 à 0,10. Un faux casque cache une vraie non-conformité, l'erreur la plus grave | fiche du modèle |
| Test indépendant | **SH17** (autre domaine) : 70 situations annotées au niveau de la personne, dont 48 non conformes en zone chantier ; protocole écrit ; contrôle croisé à l'aveugle (accord de 100 % sur l'état de référence, kappa 1,0) ; jeu gelé | Le test du dataset vient des mêmes chantiers que l'entraînement et surestime le modèle | 008 |
| Après l'analyse des erreurs | Essai **v1** : 1 204 images d'un autre domaine, dont des vêtements de couleur vive comme exemples négatifs. Il améliore le gilet mais fait reculer le casque de 19 points ; **v0 est gardé** | v1 a été conçu après avoir vu SH17 : son gain ne peut pas être présenté comme un résultat de test | 009 |

**Traçabilité :**
- les données ne sont pas dans Git, et `python -m training.reproduce --steps data` reconstruit le même dataset (même source, même seed, contrôle MD5) ;
- les runs (hyperparamètres, métriques de v0 et v1) sont notés dans `docs/model_runs.md` ;
- le notebook `notebooks/finetune_yolo_colab.ipynb` refait l'entraînement ;
- la fiche du modèle est `docs/model_card.md` ;
- seul le modèle final (`models/ppe_best.pt`, 5,5 Mo) est versionné, pour que les autres pistes puissent travailler sans réentraîner.

### 3.3 Assistant documentaire et LLM (piste Hajar)

```
question ─► embedding (paraphrase-multilingual-mpnet-base-v2) ─► ChromaDB : 20 passages candidats
        ─► reranker cross-encoder multilingue ─► 4 meilleurs passages
        ─► meilleur passage < 0,46 ?  oui ─► « Je n'ai pas trouvé… » (le LLM n'est pas appelé)
                                       non ─► LLM local : réponse en français, citée [1] [2]…
        ─► vérification des citations ─► réponse + sources (document, page, extrait)
        (LLM indisponible ─► mode extractif : 2 meilleurs passages cités, < 1 s)
```

| Sujet | Choix | Pourquoi | ADR |
|---|---|---|---|
| Corpus | 3 PDF publics : directive 89/656/CEE (EUR-Lex), HSE L25 (OGL v3), OSHA 3151 (domaine public) ; morceaux de 800 caractères, chevauchement de 150 → **343 passages** | Sources officielles relues par l'équipe ; aucun envoi de documents par les utilisateurs | — |
| Embeddings | `paraphrase-multilingual-mpnet-base-v2`, le même modèle pour l'index et les questions | Questions en français, deux documents en anglais | 004 |
| Reranker | Cross-encoder `mmarco-mMiniLMv2-L12` sur 20 candidats | Meilleur que la recherche hybride sur nos questions | 005 |
| Abstention | Seuil **0,46** sur la similarité du meilleur passage, avant le LLM | Milieu de la marge entre la pire question du corpus (0,530) et la meilleure hors corpus (0,396) | 006 |
| LLM | **qwen3.5:4b** via Ollama, en local (4,2 Md de paramètres, quantifié 4 bits, 3,3 Go) | Coût nul, aucune donnée ne sort ; il refuse la question piège sur la loi marocaine | 007 |
| Consigne | Répondre en français, seulement à partir des passages, en 2 à 5 phrases, citer chaque information [n], signaler un pays non couvert, sinon une phrase d'abstention exacte | Le CDC exige des réponses citées et l'absence d'invention | 006, 007 |
| Citations vérifiées par le code | Seuls les numéros [n] qui correspondent à un passage réellement fourni sont gardés ; un « pas trouvé » reformulé sans citation est traité comme une abstention | « Une règle de la consigne est un souhait ; seul ce que le code vérifie est garanti » | — |
| Tests | Le LLM est un **paramètre** de `answer_question`, et un **faux LLM** (`SAFETY_LLM=fake`) rend les tests rapides et déterministes, sans réseau ni Ollama | Les tests prouvent la réaction du code ; la qualité du vrai LLM est mesurée à part (`evaluation/eval_rag.py --with-llm`) | — |

### 3.4 Pipeline vision et temps réel (piste Manal)

```
image / vidéo (5 img/s) / webcam (WebSocket, une image à la fois)
        │
        ├─► YOLO11n COCO ─► personnes ─► ByteTrack + recollage ─► Person 1, 2…   (ADR 010, 012, 013, 017)
        └─► YOLO11n fine-tuné (C1) ─► casques, gilets                              (ADR 010, 011)
                    │
        Association EPI/personne : régions tête / torse, ambiguïtés, visibilité   (ADR 014)
                    │
        Conformité selon la zone (C3, lue dans PostgreSQL) :                       (ADR 015)
        conforme / non conforme / incertain, avec le motif en clair
                    │
        Analyse temporelle : absence sur ≥ 80 % des images pendant persistence_s   (ADR 016, 018)
        → une alerte par personne et par EPI, avec image justificative
                    │
        Sortie C2 : résultats par personne, alertes, résumé de session
```

| Étape | Choix | Pourquoi |
|---|---|---|
| Personnes | YOLO11n COCO, séparé du modèle EPI | À la webcam, la personne est trouvée sur 94 % des images, contre 55 % pour la classe `person` du modèle fine-tuné (ADR 010) |
| EPI | Modèle fine-tuné (C1) | Rappel casque 0,813 contre 0,646 pour la baseline |
| Vitesse | OpenVINO en 640 px, sur CPU | 53 ms pour les deux modèles, contre 351 ms en PyTorch (ADR 011) |
| Suivi | ByteTrack, mémoire de 6 s, recollage par position | Identifiants temporaires, sans réidentification ni reconnaissance (CDC §9) |
| Association | Régions du corps + taille minimale en pixels du modèle | Évite de déclarer non conformes des personnes trop petites pour juger (ADR 014) |
| Conformité | Trois états ; « incertain » pour une cause précise | Un EPI non vu n'est pas forcément absent (CDC §3) |
| Alertes | Persistance sur la fenêtre de la zone (2 s en chantier, 3 s en entrepôt) ; image fixe : confiance de la personne ≥ seuil + 0,10 ; remise d'un EPI exigée pendant 10 s | Pas d'alerte sur une image isolée, pas de répétition (ADR 016, 018) |
| Webcam | WebSocket : l'image suivante part après la réponse | La cadence suit la vitesse du serveur, sans retard qui s'accumule (ADR 019) |

**Confidentialité :**
- la webcam ne s'ouvre qu'après un clic, avec un bandeau « Analyse en cours » visible ;
- aucune image n'est conservée, sauf l'image justificative de chaque alerte (`data/evidence/`, accès protégé) ;
- aucune image n'est envoyée au LLM ni à un service externe.

### 3.5 Application, métier et interface (piste Firdaous)

| Sujet | Décision | Pourquoi, en chiffres | ADR |
|---|---|---|---|
| Backend | Un seul serveur FastAPI ; vision, métier et assistants s'appellent en Python | Appel direct en 0,96 ms contre 3,92 ms par HTTP local ; un seul service à lancer | 020 |
| Base de données | PostgreSQL 16 dans Docker, SQLAlchemy 2, migrations Alembic ; copie des règles de la zone dans chaque session | Une image enregistrée en une transaction : 16,9 ms ; 5 000 résultats de vidéo : 1,0 s | 021 |
| Authentification | JWT signé dans un cookie httpOnly, rôles `hse` et `admin` | Les balises `<img>` (images justificatives) et le WebSocket ne peuvent pas envoyer d'en-tête ; un compte désactivé perd l'accès immédiatement | 022 |
| Validation | Confirmer, rejeter avec un motif, corriger l'EPI ; historique en ajout seul, garanti par un déclencheur | Décision enregistrée en 6,3 ms ; les motifs de rejet servent à analyser les erreurs du modèle | 023 |
| Images justificatives | Réservées au HSE, conservées 1 an, conservation pour incident, suppression manuelle | Purge de 1 000 images en 0,81 s | 025 |
| Statistiques | Un seul module de requêtes pour le dashboard et le Data Assistant ; journées au fuseau local | Dashboard complet sur 2 000 sessions et 10 000 alertes : 57 ms | 026 |
| Data Assistant | Règles d'abord (10 requêtes prédéfinies en lecture seule) ; LLM en secours, avec une sortie JSON **vérifiée contre une liste fermée** ; phrase du LLM refusée si un nombre n'est pas dans les données | Le LLM n'écrit jamais de SQL et ne peut pas inventer un chiffre ; réponse sans LLM en 9 ms | 024 |

**Interface (React + Vite) :**
- barre de navigation latérale à icônes, thème clair ou sombre, version mobile, page de connexion et page Profil ;
- **responsable HSE** :
  - Dashboard : période (aujourd'hui, 7 jours, 30 jours), alertes par jour, EPI les plus manquants, comparaison des zones ;
  - Analyse : image, vidéo ou webcam en direct, avec les personnes encadrées en vert, rouge ou jaune ;
  - Alertes : image justificative, confirmer, rejeter ou corriger ;
  - Assistant : conversations, choix de la source, citations cliquables, données utilisées affichées ;
- **administrateur** : Zones et Utilisateurs ;
- l'assistant n'invente aucune interaction : pas de faux streaming, et le temps d'attente réel est affiché.

**Qualité :**
- ≈ 290 tests pytest au total, dont 230 pour la piste métier et API, sur une vraie base PostgreSQL temporaire ;
- tests de la vision sans modèle ni webcam ;
- tests du modèle et du RAG sans réseau ni LLM ;
- interface : lint et build sans erreur.

### 3.6 Liste des décisions d'architecture (ADR)

| N° | Décision | Piste |
|---|---|---|
| 001 | Construction-PPE, ramené à 3 classes | Hajar |
| 002 | Baseline : SafetyVision (EPI) + YOLO11n COCO (personnes) | Hajar |
| 003 | YOLO11n v0 fine-tuné, déclaré modèle final | Hajar |
| 004 | Embeddings multilingues mpnet pour le RAG | Hajar |
| 005 | Reranker cross-encoder plutôt que recherche hybride | Hajar |
| 006 | Seuil d'abstention du RAG à 0,46 | Hajar |
| 007 | LLM local qwen3.5:4b (Ollama) + mode extractif de secours | Hajar |
| 008 | Jeu de test indépendant tiré de SH17 | Hajar |
| 009 | v0 reste le modèle après l'évaluation sur SH17 (v1 non retenu) | Hajar |
| 010 | Personnes détectées par YOLO11n COCO, EPI par le modèle C1 | Manal |
| 011 | Inférence OpenVINO en 640 px sur CPU | Manal |
| 012 | ByteTrack avec une mémoire de 6 s quelle que soit la cadence | Manal |
| 013 | Recollage des pistes par position et durée, sans réidentification | Manal |
| 014 | Association EPI/personne par régions du corps, taille minimale en pixels | Manal |
| 015 | Trois états, « incertain » plutôt que « non conforme » dans le doute | Manal |
| 016 | Alerte sur absence persistante (80 % sur `persistence_s`), règle à part pour les images fixes | Manal |
| 017 | Boîtes « morceau de personne » écartées avant le suivi | Manal |
| 018 | Un EPI n'est considéré comme remis qu'après 10 s | Manal |
| 019 | Webcam par WebSocket, une image à la fois | Manal |
| 020 | Backend FastAPI unique, appels Python directs entre vision et métier | Firdaous |
| 021 | PostgreSQL 16 dans Docker, schéma C6, copie des règles de zone dans chaque session | Firdaous |
| 022 | Authentification : JWT dans un cookie httpOnly, compte relu en base | Firdaous |
| 023 | Validation : confirmer, rejeter avec motif, corriger l'EPI ; historique en ajout seul | Firdaous |
| 024 | Data Assistant : règles d'abord, LLM en secours sur une liste fermée, phrase contrôlée | Firdaous |
| 025 | Images justificatives : 1 an, conservation pour incident, accès protégé | Firdaous |
| 026 | Statistiques partagées par le dashboard et le Data Assistant ; journées au fuseau local | Firdaous |

---

## 4. Résultats face aux critères d'acceptation et à la baseline

### 4.1 Tableau des critères (CDC §6)

| Critère | Objectif | Mesuré | Verdict |
|---|---|---|---|
| Jeu de test indépendant, le même pour les deux approches | ≥ 100 situations, dont 40 non conformes | 70 situations SH17, dont 48 non conformes (zone chantier), images seulement | ⚠️ partiel : 40 non conformes ✅, 100 situations ❌ |
| **Recall des non-conformités** (approche améliorée, zone chantier) | ≥ 90 % | **70,8 %** (baseline : 89,6 %) | ❌ |
| Précision des alertes | ≥ 75 % | **91,9 %** (baseline : 89,6 %) | ✅ |
| Gain de recall face à la baseline | ≥ +5 points | **−18,8 points** (zone entrepôt : −33,4) | ❌ |
| Cas incertains comptés à part | oui | 17,1 % des situations (baseline : 11,4 %) ; état `uncertain` avec son motif | ✅ |
| mAP@50 / mAP@50-95 par classe | mesurés | test du dataset : 0,901 / 0,721 (baseline 0,836 / 0,513) | ✅ mesuré |
| Session webcam stable | ≥ 5 min à ≈ 5 img/s | 300 s, 4 365 images, 0 erreur, **14,5 img/s** (p95 de l'aller-retour : 96 ms) ; dans l'application : 297 s, 9,8 img/s, 0 erreur | ✅ |
| Alerte après confirmation | < 3 s, sans répétition | **2,1 à 2,2 s** ; 1 doublon restant à la webcam (mains sur la tête vues comme un casque) | ✅ délai · ⚠️ presque sans répétition |
| Contenu de chaque alerte | date, zone, identifiant, EPI, score, image, statut, commentaire | Tous les champs présents en base, dans l'API et dans la page Alertes | ✅ |
| Validation HSE avec historique | oui | Confirmer, rejeter (4 motifs), corriger ; décisions datées, avec leur auteur ; historique non modifiable (déclencheur en base) | ✅ |
| Deux zones aux règles différentes | modifient les résultats | Chantier (casque + gilet) et entrepôt (gilet) : la même image est non conforme dans l'une et conforme dans l'autre | ✅ |
| Dashboard et filtres | personnes, conformes, non conformes, taux, EPI manquants, historique, filtres date / zone / EPI | Tous présents, plus l'évolution par jour, la comparaison des zones et les fausses alertes par motif | ✅ |
| Data Assistant | réponses correctes sur un jeu de test | **21 / 21** questions comprises, chiffres exacts vérifiés à la main | ✅ |
| Réponses RAG citant leurs sources | oui | **100 %** citent un document et une page ; 13 / 16 citent la page attendue ; hit@1 0,75, hit@4 0,875 | ✅ |
| Abstention hors corpus | aucune réponse inventée | **0 / 8** réponse inventée ; 0 / 16 fausse abstention | ✅ |
| Aucune identification des travailleurs | oui | Seul un numéro temporaire par session est enregistré | ✅ |

### 4.2 Lecture des résultats

**Détection et conformité.** Le modèle fine-tuné bat la baseline sur le test de son propre dataset (mAP@50 0,901 contre 0,836), mais pas sur SH17, qui vient d'un autre domaine : son recall des non-conformités est de 70,8 % contre 89,6 % pour la baseline.
- **Cause principale, vérifiée sur les images :** le modèle prend les vêtements de couleur vive pour des gilets (polo rouge détecté comme gilet à 0,81). Il a été entraîné sur 680 images d'un seul type de chantier.
- **Version finale du pipeline (27 décembre) :** avec le même modèle, le recall SH17 est de 72,9 % en chantier (précision 94,6 %) et de 63,6 % en entrepôt. La correction du bord haut de l'image ne change aucun des 70 verdicts (`docs/vision.md`), et la conclusion reste la même.
- **Essai v1 :** il corrige une partie du gilet (zone entrepôt 0,636 → 0,818) mais fait reculer le casque. Il a été conçu après avoir vu SH17, donc il n'est pas retenu comme résultat (ADR 009).
- **Arguments pour garder notre modèle malgré tout :**
  - la baseline est **3,4 fois plus lente** sur CPU (409 ms contre 121 ms par image, deux modèles) ;
  - elle est plus faible sur le casque ;
  - la réintégrer à deux jours du rendu aurait obligé à revalider tous les seuils de la vision.
- **Conclusion :** l'objectif de +5 points de recall n'est pas atteint.

**Temps réel.** Les critères sont tenus avec de la marge : près de 3 fois la cadence demandée, et l'alerte arrive sous 3 s. Le point faible est la fausse alerte sur des vues difficiles :
- 6 fausses alertes sur 135 s de vidéos où tout le monde est équipé, puis **4 après correction de la règle du bord haut** ;
- leurs causes : un casque sombre vu de dos, une tête coupée par le haut de l'image, une personne penchée.

Une personne en partie cachée est signalée tard (22 s) : c'est le prix de la règle « dans le doute, pas d'alerte ».

**Application et assistants.** Le parcours complet est branché et vérifié :

analyse → alerte « en attente » → validation → statistiques → Data Assistant.

Le RAG cite toujours ses sources et n'a inventé aucune réponse hors corpus. Le piège de la « loi marocaine » passe le seuil d'abstention (similarité 0,69), mais le LLM refuse de répondre grâce à la consigne.

---

## 5. Coût

| Poste | Mesure | Coût financier |
|---|---|---|
| Entraînement du modèle (v0) | 60 époques en 21 min sur GPU T4 (Colab gratuit) | 0 € |
| Run v1 (essai) | 40 époques sur GPU T4, 1 204 images ajoutées | 0 € |
| Détection EPI seule | 121 ms / image sur CPU (baseline : 409 ms) ; 2,6 M de paramètres, 5,5 Mo | 0 € (matériel existant) |
| Pipeline complet (personnes + EPI, OpenVINO) | 53 ms / image sur CPU (351 ms en PyTorch) ; image fixe ≈ 0,3 s de bout en bout ; 3 s de vidéo analysées en 2,1 s | 0 € |
| Webcam | 14,5 img/s ; mémoire du serveur ≈ 390 Mo, stable | 0 € |
| Base de données | PostgreSQL 16 en local (Docker) ; 16,9 ms par image enregistrée ; dashboard en 57 ms | 0 € |
| Index du RAG | 343 passages, 6 Mo, construit en ≈ 1 min sur CPU | 0 € |
| Recherche RAG | ≈ 0,8 s par question (embeddings + reranker), après un préchargement de ≈ 20 s | 0 € |
| **Appels au LLM** | LLM **local** (qwen3.5:4b) : **0 appel à une API externe**. Assistant documentaire : ≈ 30–40 s par réponse sur CPU, < 2 s en cas d'abstention (LLM non appelé). Data Assistant : un appel par question habituelle, deux pour une formulation inhabituelle (12 s, modèle chargé ; 112 s au premier appel) ; 9 ms sans LLM | 0 € |
| Stockage | Une image JPEG par alerte (1 280 px au plus), conservée 1 an | négligeable |

**Lecture :** Safety ne coûte rien en argent et n'envoie aucune donnée à l'extérieur. Le coût réel est la **latence du LLM sur un CPU sans GPU**. Avec un GPU ou une API externe, une réponse prendrait quelques secondes, au prix d'un coût par appel et de l'envoi des questions à un tiers (ADR 007). Le processeur limite aussi l'application à une seule webcam à la fois.

---

## 6. Risques

| Risque | Probabilité / impact | Mesure en place | Ce qui reste |
|---|---|---|---|
| Le modèle généralise mal hors chantier | Élevée / élevé | Test indépendant SH17 ; état « incertain » ; validation humaine | Mesuré : recall 0,708 sur SH17 ; v1 essayé, non retenu |
| Faux EPI pris pour de vrais (vêtement vif, casquette, mains sur la tête, bob) | Moyenne / élevé (non-conformité manquée) | Seuil de zone à 0,40 ; remise d'un EPI exigée pendant 10 s | Polo rouge vu comme un gilet à 0,81 ; casquette vue comme un casque à 0,48 |
| Fausse alerte sur une personne équipée | Moyenne / élevé (travailleur mis en cause) | Persistance ; image justificative et motif ; validation humaine de chaque alerte | 4 fausses alertes sur 135 s de vidéos difficiles |
| Changement d'identifiant d'une personne | Moyenne / moyen | Mémoire de 6 s, recollage, boîtes « morceau de personne » écartées | Comptes de personnes présentés comme des estimations |
| Le RAG invente ou cite mal | Faible / élevé | Seuil d'abstention, reranker, consigne, citations vérifiées par le code | 3 / 16 réponses ne citent pas la page attendue |
| Le Data Assistant écrit un chiffre faux | Moyenne / élevé | Chiffres calculés par des requêtes prédéfinies ; phrase refusée si un nombre est absent des données | Un chiffre écrit en lettres ou un mot faux ne serait pas détecté |
| Injection de consigne | Faible / moyen | Corpus fermé et relu, pas d'envoi de documents par les utilisateurs ; assistants réservés au HSE ; longueur maximale (500 / 1 000 caractères) ; réponse affichée, jamais exécutée ; aucune requête écrite par le LLM ; Ollama joint seulement par l'API | La consigne ne dit pas explicitement que les passages sont des données et non des ordres ; pas de filtre à l'indexation |
| Question sur une réglementation non couverte (Maroc) | Moyenne / moyen | La consigne demande de signaler les pays non couverts ; testé | Corpus limité à l'UE, au Royaume-Uni et aux États-Unis |
| Vie privée des personnes filmées | Faible / élevé | Aucune identité ; webcam après un clic, bandeau visible ; seules les images d'alerte sont gardées, avec un accès HSE, 365 jours puis purge ; aucun envoi externe | Purge à planifier chaque jour sur un vrai déploiement |
| Session volée sur un réseau non chiffré | Faible en local / élevé en production | Cookie httpOnly et SameSite ; option `SAFETY_COOKIE_SECURE=1` | HTTPS obligatoire pour un déploiement réel |
| Service indisponible pendant la démo (base, LLM) | Faible / élevé | `/health` ; 503 avec un message clair ; mode extractif du RAG et phrase calculée du Data Assistant sans LLM | Lancer Docker et Ollama avant la démo ; plan B en vidéo enregistrée |
| Annotations du test biaisées | Moyenne / élevé | Protocole écrit, contrôle croisé à l'aveugle | Mesuré : accord de 100 % sur l'état de référence (10 situations) ; casque 90 %, gilet 80 % |
| Licences | Faible / moyen | CC BY 4.0 (Construction-PPE), CC BY-NC-SA 4.0 (SH17, usage académique), OGL v3 (HSE), domaine public (OSHA), EUR-Lex ; AGPL-3.0 (Ultralytics, SafetyVision) | Sources citées en annexe |

---

## 7. Limites

**Ce que le système ne fait pas encore :**
- **Recall en dessous de l'objectif** (70,8 % pour 90 %) et inférieur à la baseline sur un autre domaine. Il faudrait des données d'entraînement plus variées et plus nombreuses, mesurées sur un nouveau jeu de test jamais consulté.
- **Jeu de test de 70 situations** au lieu de 100, et des images seulement : l'analyse temporelle n'est pas mesurée par ce test, mais par les sessions webcam et les vidéos de la piste vision.
- **Tracking non annoté** : pas de mesure IDF1 ou HOTA ; fausses alertes par heure mesurées sur des vidéos courtes (135 s).
- **Latence du LLM** : 30 à 40 s sur CPU pour l'assistant documentaire.
- **Industrialisation incomplète par rapport aux séances 7 à 9 :**
  - pas de suivi des runs dans MLflow ni de données versionnées avec DVC (la traçabilité passe par `model_runs.md`, `training/reproduce.py` et les ADR) ;
  - pas d'image Docker de l'application (seule la base PostgreSQL est conteneurisée) ;
  - pas d'intégration continue ni d'adresse déployée : l'application tourne sur le poste de démonstration.

**Ce qu'il ne fera pas (hors périmètre, CDC §9) :**
- reconnaissance faciale ou identification des travailleurs ;
- sanctions automatiques ;
- détection de situations dangereuses (proximité piéton–chariot) ;
- suivi entre plusieurs caméras ;
- vérification de l'état ou de la bonne fixation d'un EPI ;
- certification réglementaire.

Le prototype vise les casques et les gilets, avec une seule webcam à la fois.

---

## 8. Conclusion

Safety réalise le parcours complet demandé par le cahier des charges :
- analyse d'images, de vidéos et d'une webcam ;
- conformité par zone, avec un état « incertain » quand on ne voit pas assez ;
- alertes justifiées et validées par un humain ;
- dashboard ;
- deux assistants qui ne répondent qu'à partir de données ou de documents vérifiables.

Les critères **temps réel**, **validation**, **dashboard**, **Data Assistant** et **RAG cité** sont tenus. Le critère de **recall** ne l'est pas : le modèle de détection, entraîné sur un seul domaine, généralise mal à d'autres lieux et à d'autres tenues. L'évaluation indépendante a permis de le mesurer honnêtement plutôt que de le découvrir en production.

Les prochaines étapes sont, dans l'ordre :
1. des données d'entraînement plus variées et un nouveau jeu de test gelé ;
2. un GPU ou un LLM plus rapide pour l'assistant ;
3. l'industrialisation : image Docker de l'API, intégration continue, suivi MLflow et DVC, déploiement en HTTPS.

---

## Annexes

- **Installation, lancement, tests :** `README.md` (ordre : installer → générer les données → entraîner → lancer → tester).
- **Détails par piste :** `docs/sections_hajar.md`, `docs/sections_manal.md`, `docs/sections_firdaous.md`.
- **Évaluations :**
  - conformité : `docs/compliance_eval.md`, `docs/annotation_protocol.md` ;
  - modèle : `docs/model_runs.md`, `docs/model_card.md` ;
  - RAG : `docs/rag_corpus.md` ;
  - temps réel : `docs/vision.md` (§ 4 septies) ;
  - Data Assistant : `docs/data_assistant.md`.
- **Sources des images du test :** `evaluation/test_set/sources_sh17.csv`.
- La clé et les comptes de démonstration sont communiqués à part, jamais dans ce rapport.
