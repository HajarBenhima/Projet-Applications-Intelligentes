# Détection et surveillance intelligente des équipements de protection individuelle (EPI) — Safety

## 1. Présentation du projet

Safety est une application web qui aide le responsable HSE à vérifier le port des équipements de protection individuelle, principalement sur les **chantiers de construction**, avec une possibilité d'adaptation aux **environnements industriels et aux usines**. Elle analyse des **images**, des **vidéos préenregistrées** et le **flux d'une webcam** activé explicitement par l'utilisateur.

Le système détecte les personnes et leurs EPI, associe chaque équipement à la bonne personne, suit temporairement chaque personne dans une vidéo et vérifie sa conformité selon les EPI obligatoires de la zone. Chaque personne est classée **conforme**, **non conforme** ou **incertaine**. Les non-conformités avérées génèrent des **alertes** accompagnées d'une **image justificative**, que le responsable HSE peut **confirmer, rejeter ou corriger**. Un **dashboard** présente les indicateurs, et un **assistant intelligent** répond aux questions sur les résultats enregistrés et sur quelques documents de sécurité.

Les personnes ne sont jamais identifiées : seuls des **identifiants temporaires** (Person 1, Person 2…) sont utilisés pendant l'analyse. L'enregistrement complet des sessions webcam et le **bilan automatique d'inspection** sont des extensions facultatives. La décision d'intervenir reste humaine.

## 2. Utilisateur principal

L'utilisateur principal est le **responsable HSE (Hygiène, Sécurité et Environnement)**. Il lance les analyses et les sessions webcam, consulte les détections, vérifie les alertes et leurs images justificatives, les confirme, les rejette ou les corrige, ajoute des commentaires, consulte les statistiques par zone et par période et interroge l'assistant.

Un **administrateur** gère uniquement les zones, les EPI obligatoires de chaque zone et les comptes d'accès. Il ne valide pas les alertes. Les travailleurs n'ont aucun rôle dans l'application.

## 3. Décision, fréquence et coût des erreurs

**Décision :** déterminer quelles personnes nécessitent une vérification du port des EPI selon les exigences de la zone. Le responsable HSE confirme, rejette, corrige ou laisse une alerte en attente, puis intervient si nécessaire. Le résultat automatique est une **aide à la vérification**, jamais une décision disciplinaire ou une sanction.

**Fréquence :** à chaque image ou vidéo analysée et en continu pendant une session webcam. Le dashboard est consulté à la fin d'une session ou pour une période choisie.

- **Faux négatif :** une personne sans EPI obligatoire n'est pas signalée ; un risque reste inaperçu.
- **Faux positif :** une personne correctement équipée est signalée à tort ; le responsable perd du temps et le travailleur peut être mis en cause injustement.

La priorité est de limiter les faux négatifs sans multiplier les alertes injustifiées. Un équipement non détecté n'est pas automatiquement considéré comme absent : s'il est **masqué, hors champ ou insuffisamment visible**, la personne est classée **incertaine**, sans alerte de non-conformité.

## 4. Approche retenue

L'approche est hybride : **Deep Learning** pour la détection, **tracking** pour la cohérence temporelle et **règles métier** pour la décision de conformité. Le pipeline comprend les étapes suivantes :

1. **Person Detection et PPE Detection** — un modèle **YOLO** préentraîné est adapté aux données du projet par fine-tuning afin de détecter les personnes, les **casques** et les **gilets**. Les gants, lunettes, chaussures de sécurité et masques sont des extensions conditionnées aux données disponibles.
2. **Person Tracking** — **ByteTrack** attribue à chaque personne un identifiant temporaire dans la vidéo. Il ne sert pas à identifier les travailleurs ; aucune réidentification n'est prévue.
3. **PPE-Person Association** — des règles géométriques rattachent chaque équipement à une personne, selon le chevauchement des boîtes et la position attendue sur le corps (casque sur la tête, gilet sur le torse). Une simple proximité ne suffit pas : les cas ambigus sont classés incertains.
4. **Compliance Checking** — la conformité est évaluée selon les EPI obligatoires de la zone choisie. Une personne est **non conforme** seulement si un EPI obligatoire manque alors que la région du corps concernée est visible ; elle est **incertaine** si la visibilité, la confiance ou l'association sont insuffisantes.
5. **Temporal Analysis** — pour les vidéos et la webcam, l'état est confirmé sur plusieurs frames successives ; une alerte n'est générée qu'en cas de **non-conformité persistante**, une seule fois par personne et par EPI. Pour une **image fixe**, une alerte est créée si la non-conformité est clairement visible avec une confiance suffisante ; sinon l'état incertain est affiché.

Chaque alerte est créée avec le statut **« en attente »**. Le responsable HSE la **confirme, la rejette ou la corrige** et peut ajouter un commentaire ; chaque décision est conservée avec sa date. Une **zone** est définie simplement par un nom, une liste d'EPI obligatoires et quelques paramètres de conformité ; au moins deux zones aux règles différentes seront configurées.

L'**assistant intelligent** comprend deux fonctions distinctes. Dans les deux cas, le **LLM ne prend aucune décision visuelle** et ne reçoit aucune image.

- **Data Assistant :** le LLM répond en langage naturel à des questions sur les résultats enregistrés (*How many workers are non-compliant? Which PPE is missing the most? What is the compliance rate?*). Il s'appuie sur un ensemble de **requêtes prédéfinies en lecture seule** et ne formule sa réponse qu'à partir des données obtenues ; si aucune donnée ne correspond, il l'indique.
- **Safety Knowledge Assistant (RAG) :** un RAG simple interroge quelques documents de sécurité en PDF (extraction du texte, découpage, embeddings avec Sentence Transformers, recherche dans ChromaDB, génération par le LLM) et **cite le document et la page** utilisés.

Si le temps le permet, le LLM rédigera un **bilan d'inspection** à partir des données enregistrées, en distinguant les alertes confirmées, rejetées et en attente.

## 5. Données

Source principale envisagée : **Construction-PPE d'Ultralytics**, jeu d'images de chantiers annotées au format YOLO. Des sources complémentaires sont possibles (**SH17**, **Kaggle PPE Unified V1**, jeux **Hugging Face**), sans hypothèse sur leur utilisation effective. Le nombre d'images, les classes et la **licence** de chaque source seront confirmés sur les versions téléchargées, et le dataset final sera choisi après audit de la qualité des annotations. Toute fusion exigera l'harmonisation des noms de classes et des formats d'annotation.

Les classes prioritaires sont **Person**, **Helmet** et **Safety Vest**. Les annotations d'absence (« No Helmet », « No Vest ») ne sont pas indispensables, puisque l'absence est déduite de l'analyse de la personne et de la visibilité de la région concernée. Si d'autres EPI sont ajoutés, il faudra distinguer lunettes ordinaires et lunettes de protection, ainsi que masques médicaux et protections respiratoires.

Les doublons seront éliminés et les données séparées **par séquence, caméra ou journée** lorsque c'est possible. Un **jeu de test indépendant** sera annoté au niveau de la personne. Des vidéos courtes et des séquences webcam obtenues avec autorisation serviront aux tests du tracking et des alertes.

Les données métier comprennent les **zones et leurs règles**, les **sessions d'inspection**, les **alertes**, leurs **images justificatives**, **validations** et **commentaires**, ainsi que les **statistiques** de conformité. Aucune donnée d'identité des travailleurs n'est stockée. Les **trois à cinq documents PDF** du RAG, issus de sources publiques, sont sélectionnés et indexés par l'équipe ; aucune interface de gestion des documents n'est prévue dans le MVP.

## 6. Baseline, métriques et critères d'acceptation

**Baseline :** modèle YOLO préentraîné **déjà capable de détecter les casques et les gilets**, utilisé sans fine-tuning sur le dataset du projet, avec association géométrique simple et décision image par image. Un modèle COCO seul ne convient pas, car il ne reconnaît pas ces EPI.

**Approche améliorée :** YOLO fine-tuné, association personne-équipement complète, analyse temporelle et règles de persistance des alertes. Les deux approches seront évaluées sur le **même jeu de test indépendant**.

**Métrique principale :** **Recall** des non-conformités = **TP / (TP + FN)**, mesuré au niveau de la personne, car manquer une non-conformité est plus grave qu'une vérification inutile.

**Mesures complémentaires :** précision des alertes, F1-score, **mAP@50** et **mAP@50-95** par classe, **IDF1 ou HOTA** si le tracking est annoté, **FPS**, latence des alertes et nombre de fausses alertes par heure. Les cas incertains sont comptabilisés séparément.

Une **situation individuelle** correspond à une personne observée dans une image fixe ou suivie pendant une séquence vidéo continue, avec un état de référence annoté manuellement ; les frames d'une même séquence ne sont pas comptées séparément.

**Critères d'acceptation** (les valeurs chiffrées sont des objectifs expérimentaux, non des performances garanties) :

- Recall **≥ 90 %** et précision des alertes **≥ 75 %**, sur un objectif d'au moins **100 situations individuelles dont 40 non conformes**, à adapter aux données disponibles.
- Amélioration d'au moins **5 points de recall** par rapport à la baseline.
- Session webcam stable d'au moins **5 minutes** à environ **5 images analysées par seconde**, avec affichage des détections en direct.
- Alerte affichée en moins de **3 secondes** après confirmation d'une non-conformité persistante, sans répétition.
- Pour chaque alerte : date et heure, zone, identifiant temporaire, EPI concerné, score de confiance, image justificative, statut de validation et commentaire.
- Validation des alertes par le responsable HSE, avec conservation de l'historique.
- Au moins **deux zones** aux règles différentes, modifiant correctement les résultats.
- Dashboard affichant le nombre de personnes détectées, conformes et non conformes, le taux de conformité, les EPI les plus manquants et l'historique des alertes, avec **filtres par date, zone et type d'EPI**.
- Data Assistant répondant correctement à un jeu de questions de test, et réponses RAG **citant leurs sources**.

## 7. Architecture prévue

**Entrée (image, vidéo ou webcam)** → **backend Python FastAPI** (YOLO, ByteTrack, association, conformité, analyse temporelle, événements et alertes) → **PostgreSQL** → **interface React et dashboard HSE**.

Un **backend Python unique, développé avec FastAPI**, regroupe le traitement visuel, les fonctions métier et l'assistant. Ce choix évite de maintenir deux services et deux langages, et permet une intégration directe avec YOLO, ByteTrack et le RAG. Le code est organisé en modules distincts : un module **vision** (détection, tracking, association, conformité, analyse temporelle), un module **métier** (zones, comptes, sessions, alertes, validation, statistiques et requêtes du Data Assistant) et un module **assistant** (RAG et appels au LLM). Les traitements vidéo s'exécutent en tâche de fond pour ne pas bloquer les requêtes de l'interface. **PostgreSQL** conserve les données métier ; les images justificatives sont stockées dans un espace de fichiers protégé. **ChromaDB** contient l'index des documents RAG. Les échanges reposent sur des **API REST**, complétées par **WebSocket** pour l'affichage en direct de la webcam et des alertes.

## 8. Choix technologiques prévus

| Composant | Technologie |
|---|---|
| Détection et apprentissage | Python, PyTorch, Ultralytics YOLO |
| Images, vidéos et tracking | OpenCV, ByteTrack |
| Backend (IA, métier et API) | Python, FastAPI |
| Interface web et dashboard | React |
| Base de données | PostgreSQL |
| Assistant | LLM (API ou modèle local), Sentence Transformers, ChromaDB |
| Entraînement et collaboration | Google Colab, Git/GitHub |

Le modèle YOLO exact, le LLM, le modèle d'embeddings et les seuils de conformité seront définis pendant la phase de réalisation. Aucun framework d'agents autonomes n'est utilisé.

## 9. Risques, éthique, confidentialité et limites

**Risques techniques :**

- **Éclairage, mouvements et occultations :** état « incertain » et vérification humaine des alertes.
- **Fausses alertes :** persistance sur plusieurs frames, ajustement des seuils et analyse des alertes rejetées.
- **Erreurs d'association ou de tracking :** cas ambigus classés incertains ; un changement d'identifiant peut fausser les comptages, qui sont présentés comme des estimations.
- **Données peu représentatives :** généralisation limitée hors chantier ; résultats mesurés par type d'EPI.
- **Réponses erronées de l'assistant :** requêtes prédéfinies, réponses fondées uniquement sur les données ou passages récupérés, citation des sources.

**Éthique et confidentialité :** l'analyse webcam ne démarre qu'après **activation explicite**, avec une **indication visible**. Seules les **images justificatives** des alertes sont conservées, avec un accès restreint, une durée de conservation définie et une possibilité de suppression. Aucune image ni vidéo n'est transmise au LLM ou à un service externe sans autorisation. Les personnes filmées pour les tests sont informées et donnent leur accord. Les alertes automatiques restent distinctes des alertes confirmées, et aucune prédiction ne peut devenir une sanction automatique.

**Limites et hors périmètre :** le prototype vise principalement les **casques et gilets** et prend en charge **une seule webcam à la fois**. Sont exclus : la **reconnaissance faciale**, l'**identification des travailleurs**, la **détection de situations dangereuses**, la **proximité piéton–chariot**, le **suivi inter-caméras**, les **sanctions automatiques**, la **certification réglementaire des EPI** et la vérification de leur **état ou de leur bonne fixation**. Le RAG se limite à quelques documents et ne remplace pas la réglementation.

Safety est un **outil d'aide à la supervision HSE** : **la décision finale appartient toujours au responsable HSE**.
