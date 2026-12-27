# Sections prêtes à intégrer — piste 🟩 Manal

> Ce fichier regroupe les parties de la piste Manal (pipeline vision et temps réel) destinées à deux documents communs : le **README** (installation et lancement, tenu par Firdaous) et le **rapport final** (architecture, résultats face aux critères, coût, risques et limites). Copier chaque section à sa place. Détails et mesures complètes : `docs/vision.md` ; décisions : ADR 010 à 019 (`docs/adr/`).

---

## A. README : sections de la piste Manal

> Toutes les commandes se lancent depuis `Projet/`, avec l'environnement Python activé.

### Installer (compléments pour la vision)

Rien de plus que `pip install -r requirements.txt`. Les poids sont dans le dépôt : `models/yolo11n.pt` (personnes, 5,4 Mo) et `models/ppe_best.pt` (casques et gilets, modèle d'Hajar, 5,2 Mo).

- **Premier lancement :** les deux modèles sont convertis au format OpenVINO (une seule fois, le démarrage est donc plus long), dans `models/*_640_openvino_model/` (ignorés par Git).
- Sans le paquet `openvino`, ou avec `SAFETY_VISION_BACKEND=pytorch` dans `.env`, PyTorch est utilisé : tout marche, environ 7 fois plus lentement.

### Lancer

L'analyse d'images et de vidéos (`/api/analysis/*`) et la webcam en direct (`/api/live/ws`) sont servies par l'API principale. Au démarrage, les modèles sont chargés et préchauffés une fois (quelques secondes). Les zones sont lues dans PostgreSQL au début de chaque analyse : la base doit tourner.

**Sans base de données** (essai rapide de la vision seule, zones de `config/zones_dev.yaml`, sans connexion) :

```bash
python tools/analysis_app.py        # http://127.0.0.1:8000/docs  et  http://127.0.0.1:8000/live (webcam)
```

### Tester et mesurer

```bash
pytest tests/test_vision_*.py tests/test_api_analysis.py tests/test_api_live.py tests/test_api_zones_integration.py tests/test_api_recording.py   # 89 tests, sans modèle ni webcam
python tools/bench_vision.py --openvino                        # vitesse des modèles (PyTorch / OpenVINO)
python tools/track_demo.py --source 0                          # webcam : boîtes, Person n, états, alertes
python tools/robustness_webcam.py                              # robustesse webcam : 9 conditions guidées de 30 s
python tools/check_images.py <dossier_images> --seed 1         # conformité sur des images, rapport HTML
python tools/live_perf.py --duration 300                       # session webcam de 5 min par le WebSocket (serveur lancé)
python tools/false_alerts.py <dossier_videos>                  # fausses alertes sur des vidéos où tous sont équipés
python tools/compare_person_models.py --record --seconds 60    # détecteur de personnes : COCO contre modèle C1
```

Les rapports sont écrits dans `runs/` et les images justificatives dans `data/evidence/` (non versionnés).

---

## B. Rapport final : architecture du pipeline vision

Le module vision (`src/vision/`) transforme une image, une vidéo ou le flux d'une webcam en **états par personne** et en **alertes**, au format du contrat C2. Il est appelé par les routes `/api/analysis/*` (image, vidéo en tâche de fond) et `/api/live/ws` (webcam), dans le backend FastAPI unique.

```
image / vidéo (5 img/s) / webcam (WebSocket, une image à la fois)
        │
        ├─► YOLO11n COCO ─► personnes ─► ByteTrack + recollage ─► Person 1, 2…   (ADR 010, 012, 013, 017)
        └─► YOLO11n fine-tuné (C1, Hajar) ─► casques, gilets                       (ADR 010, 011)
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
| Personnes | YOLO11n COCO, séparé du modèle EPI | Webcam : personne trouvée sur 94 % des images, contre 55 % pour la classe `person` du modèle fine-tuné (écart assumé au CDC, ADR 010) |
| EPI | Modèle fine-tuné d'Hajar (C1) | Rappel casque 0,813 contre 0,646 pour la baseline |
| Vitesse | OpenVINO en 640 px, sur CPU | 53 ms pour les deux modèles, contre 351 ms en PyTorch (ADR 011) |
| Suivi | ByteTrack, mémoire de 6 s, recollage par position | Identifiants temporaires, sans réidentification ni reconnaissance (CDC §9) |
| Association | Régions du corps + taille minimale en pixels du modèle | Évite de déclarer non conformes des personnes trop petites pour juger (ADR 014) |
| Conformité | Trois états ; « incertain » pour une cause précise | Un EPI non vu n'est pas forcément absent (CDC §3) |
| Alertes | Persistance sur la fenêtre de la zone ; remise d'un EPI exigée pendant 10 s | Pas d'alerte sur une image isolée, pas de répétition (ADR 016, 018) |
| Webcam | WebSocket : l'image suivante part après la réponse | La cadence suit la vitesse du serveur, sans retard qui s'accumule (ADR 019) |

**Confidentialité :** la webcam s'ouvre dans le navigateur, après un clic, avec un bandeau « Analyse en cours » visible. Aucune image n'est conservée, sauf l'image justificative de chaque alerte (`data/evidence/`, accès protégé par l'API des alertes). Aucune image n'est envoyée au LLM ni à un service externe.

---

## C. Rapport final : résultats face aux critères du CDC (piste Manal)

Critères du CDC §6. Mesures du 27 décembre 2026, ordinateur portable sans GPU (Intel Core i7-1355U), OpenVINO, zone chantier (casque et gilet obligatoires). Protocoles détaillés dans `docs/vision.md` § 4 septies.

| Critère | Objectif | Mesuré | Verdict |
|---|---|---|---|
| Session webcam stable | ≥ 5 min | Client de test : 300 s, 4 365 images, **0 erreur**, mémoire du serveur stable (377 → 389 Mo). **Dans l'application** (page Analyse, compte HSE, base) : 297 s, 2 901 images, 0 erreur, 6 alertes enregistrées et visibles dans la page Alertes | ✅ |
| Cadence de la webcam | ≈ 5 images/s | **14,5 img/s** en moyenne avec le client de test (9,5 au minimum sur 10 s ; aller-retour médian 61 ms, 95 % : 96 ms) ; **9,8 img/s** dans l'application, où le navigateur encode aussi les images | ✅ |
| Alerte après confirmation | < 3 s | **2,1 à 2,2 s** entre le début de l'absence d'un EPI et la réception de l'alerte, persistance de 2 s comprise | ✅ |
| Sans répétition | aucune alerte en double | Vidéo de 4 piétons sans EPI : 8 alertes (4 × 2 EPI), aucune répétition. Webcam : 3 doublons dus à des mains sur la tête vues comme un casque ; après la règle de remise en 10 s (ADR 018), **1 doublon** restant au rejeu (erreur du modèle EPI). Session dans l'application : aucune alerte en double pour un même numéro, mais 2 alertes répétées quand la personne a changé de numéro en revenant vite du fond de la pièce (pas de réidentification, CDC §4) | ⚠️ presque |
| Fausses alertes par heure | mesurées | 10 vidéos Pexels où tous sont équipés (135 s, ≈ 25 personnes) : 6 fausses alertes (≈ 160/h). Causes vérifiées sur les images : casque noir de dos non détecté (2, modèle), tête hors de l'image jugée visible (3, règle), ouvrier penché (1, règle). Après correction de la marge du bord haut : **4 fausses alertes (≈ 107/h)**, sans changement sur le test SH17 d'Hajar (recall 0,729 chantier, 0,636 entrepôt). Taux peu représentatif (vidéos courtes) | ✅ mesuré · résultat à améliorer |
| Stabilité du tracking | mesurée (IDF1 ou HOTA **si le tracking est annoté**, CDC §6) | Les pistes n'ont pas été annotées : IDF1/HOTA ne s'appliquent pas. Mesure directe sur la session de 5 min : **même identifiant pendant 180 s** malgré trois sorties courtes du champ, aucun changement d'identifiant tant que la personne reste visible ; nouveau numéro après 18 s d'absence (attendu : pas de réidentification). Dans l'application : un changement de numéro d'une personne revenue vite du fond vers la caméra ; un bug de numéro affiché deux fois a été trouvé et corrigé | ✅ mesurée (IDF1 non applicable) |
| Robustesse : éclairage, mouvements, occultations (CDC §5) | « incertain » plutôt qu'une erreur | 9 conditions à la webcam, sans EPI (`tools/robustness_webcam.py`) : lumière faible, contre-jour, loin, très près, mouvements, occultation, casquette (faux casque), deux personnes. **Jamais « conforme » à tort**, personne trouvée sur 96 à 100 % des images, alerte en 2,0 à 3,0 s ; incertitudes dues à la pénombre, au champ et au masquage. Limites : une pièce, une webcam, deux personnes ; casquette vue comme un casque à 0,48 sur au moins une image (au-dessus du seuil de 0,40, sans effet ici car le gilet manquait) | ✅ |
| Cas incertains comptés à part | oui | État `uncertain` avec son motif dans chaque résultat, compté à part dans le résumé de session | ✅ |
| Deux zones aux règles différentes | modifient les résultats | Même image : non conforme en chantier (casque manquant), conforme en entrepôt (gilet seul) ; règles lues dans la base à chaque analyse, une modification de l'administrateur compte sans redémarrage (tests) | ✅ |
| Contenu de chaque alerte (part vision) | date, zone, identifiant, EPI, score, image, statut | Les 7 champs sont produits par le pipeline (C2) ; statut `pending` à la création. Le commentaire et la validation relèvent du métier (Firdaous) | ✅ |
| Affichage des détections en direct | oui | Composant React `LiveView` : bandeau « Analyse en cours » avec le débit, boîtes Person n colorées par état, boîtes EPI, alertes en direct, résumé à l'arrêt ; essayé à la webcam, affiché dans l'onglet « Webcam en direct » de la page Analyse ; sessions et alertes enregistrées en base | ✅ |

**Lecture :** les critères temps réel sont tenus avec de la marge (près de 3 fois la cadence demandée, alerte sous 3 s). Le point faible est la **fausse alerte sur des vues difficiles** : sur 6 fausses alertes vérifiées, 2 venaient du modèle EPI (casque sombre de dos) et 4 des règles de visibilité et d'association (tête hors de l'image, personne penchée). La règle du bord haut a été corrigée (6 → 4), puis vérifiée sans régression sur un autre jeu, le test SH17. D'autres erreurs du modèle (mains sur la tête vues comme un casque) ont été remontées à Hajar. Une personne en partie cachée est signalée tard (22 s, « incertaine » sur 56 % des images) : c'est le prix de la règle « dans le doute, pas d'alerte ».

---

## D. Rapport final : coût (piste Manal)

| Poste | Mesure | Coût financier |
|---|---|---|
| Inférence (personnes + EPI) | **53 ms / image** sur CPU (OpenVINO), contre 351 ms en PyTorch | 0 € (matériel existant) |
| Image fixe (API) | ≈ 0,3 s de bout en bout | 0 € |
| Vidéo (API) | 3 s de vidéo analysées en 2,1 s (5 images par seconde de vidéo) | 0 € |
| Webcam | 14,5 img/s ; mémoire du serveur ≈ 390 Mo, stable sur 5 min | 0 € |
| Conversion OpenVINO | une seule fois, au premier lancement | 0 € |
| Stockage | Une image JPEG par alerte (1 280 px au plus, qualité 85) ; résultats gardés 5 fois par seconde au plus | — |
| Services externes | Aucun : pas de GPU, pas d'API, aucune image envoyée à l'extérieur | 0 € |

**Lecture :** la vision tourne entièrement en local sur un portable sans GPU. Le coût réel est le processeur : une seule webcam à la fois (limite du CDC), et les vidéos sont analysées l'une après l'autre.

---

## E. Rapport final : risques et limites (piste Manal)

| Risque | Probabilité / impact | Mesure en place | Ce qui reste |
|---|---|---|---|
| Fausse alerte sur une personne équipée | Moyenne / élevé (temps perdu, travailleur mis en cause) | Persistance de 2 s ; validation humaine de chaque alerte ; motif et image justificative | **Mesuré** : 6 fausses alertes sur 135 s de vidéos difficiles, **4 après correction** de la règle du bord haut (sans régression sur SH17). Restent : casque noir de dos (2, modèle), gilet d'un ouvrier coupé par le haut et ouvrier penché (2, règles) |
| Objet pris pour un EPI (mains sur la tête vues comme un casque) | Moyenne / moyen (alerte en double ou manquée) | Remise d'un EPI exigée pendant 10 s (ADR 018) | **Mesuré** : 3 doublons → 1 au rejeu |
| Changement d'identifiant d'une personne | Moyenne / moyen (alerte en double, comptes faussés) | Mémoire de 6 s, recollage par position, boîtes « morceau de personne » écartées (ADR 012, 013, 017) | Comptes de personnes présentés comme des **estimations** ; une autre personne au même endroit dans les 6 s peut hériter du numéro |
| Personne masquée, coupée ou trop petite | Élevée / moyen (non-conformité signalée tard) | État « incertain » avec son motif, jamais d'alerte dans le doute | Alerte retardée (22 s mesurées pour une personne en partie cachée) |
| Processeur plus lent le jour de la démo | Faible / moyen | La cadence de la webcam s'adapte seule (ADR 019) ; 3 fois la cadence demandée en marge | Prévoir le plan B (vidéo enregistrée) |
| Base de données arrêtée | Faible / élevé | Erreur claire : `503` pour l'analyse, `zones_unavailable` pour la webcam, sans planter le serveur | Lancer PostgreSQL avant la démo |
| Vie privée des personnes filmées | Faible / élevé | Webcam après un clic, bandeau visible ; aucune image gardée sauf les images justificatives ; aucun envoi externe ; vidéos de test avec accord ou sous licence (Pexels) | Vidéos et images justificatives non versionnées |

**Limites :** une seule webcam à la fois ; casques et gilets seulement ; pas de réidentification (une personne qui revient après 6 s est comptée à nouveau) ; seuils réglés sur peu de vidéos (une session webcam, 10 vidéos Pexels) ; pas de mesure IDF1/HOTA faute de pistes annotées ; le taux de fausses alertes par heure demanderait plusieurs heures de vidéos de chantier.
