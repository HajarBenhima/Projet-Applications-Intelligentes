# Compte rendu · TP7 : intégration continue, surveillance et déploiement

**Groupe :** G22  ·  **Membres :** Ouafri Manal  ·  **Date :** 08/12/2026

> Remplissez chaque partie dans ce fichier, puis rendez-le avec la pull request du TP7.
> Collez les sorties du terminal entre les lignes ``` (trois accents graves).

---

## 1. Mise en place (dans `TP/TP7`)

Où se trouve votre fichier `ci.yml` dans le dépôt (chemin complet depuis la racine) ?

`.github/workflows/ci.yml`, à la racine du dépôt, parce que GitHub ne lit les workflows qu'à cet endroit. Le `working-directory` du fichier pointe vers le dossier du projet, `TP/TP7/Projet`.

Dernière ligne de `python -m pytest` après la mise en place :

```
8 failed, 42 passed
```

## 2. Sprint 1 : le fichier ci.yml

Votre fichier `ci.yml` (les deux jobs) :

```yaml
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with:
          python-version: "3.11"
          cache: pip
          cache-dependency-path: TP/TP7/requirements.txt
      - run: pip install -r requirements.txt
      - run: pip install -e .
      - run: ruff check maintai tests ui
      - run: python -m maintai.dataset
      - run: python -m maintai.train
      - run: python -m pytest
      - uses: actions/upload-artifact@v6
        with:
          name: maintai-modele
          path: |
            TP/TP7/models/
            TP/TP7/data/sensors.csv

  image:
    needs: test
    runs-on: ubuntu-latest
    permissions:
      contents: read
      packages: write
    steps:
      - uses: actions/checkout@v5
      - run: docker build -t maintai:ci .
      - name: Publier l'image (tags v* seulement)
        if: startsWith(github.ref, 'refs/tags/v')
        run: |
          IMAGE=ghcr.io/${GITHUB_REPOSITORY_OWNER,,}/maintai:${GITHUB_REF_NAME}
          echo "${{ secrets.GITHUB_TOKEN }}" | docker login ghcr.io -u "${{ github.actor }}" --password-stdin
          docker tag maintai:ci "$IMAGE"
          docker push "$IMAGE"
          echo "Image publiée : $IMAGE"
```

Le premier run de la pull request :

| Question | Réponse |
|---|---|
| lien du run (onglet Actions) | https://github.com/HajarBenhima/Projet-Applications-Intelligentes/actions/runs/48124813546 |
| durée | 1 min 8 s (job `test`) |
| étape en échec | `python -m pytest` (installation, ruff, données et modèle sont verts) |
| étapes et job « skipped » | les étapes `upload-artifact` et `Post Run setup-python` du job `test`, et tout le job `image` (il dépend de `test` par `needs`) |
| tests en échec (journal de l'étape rouge) | `5 failed, 45 passed` : les 5 tests de `tests/test_monitoring.py` (journal des requêtes, `/stats`, journal des prédictions, `mean_shift`, rapport de dérive) |

**Piège.** Avec `ci.yml` resté dans `TP/TP7/.github/workflows/`, que montre l'onglet Actions ? Pourquoi ?

L'onglet Actions reste vide : aucun run ne se lance. GitHub ne cherche les workflows que dans `.github/workflows/` à la racine du dépôt. Un fichier placé dans un sous-dossier est traité comme un fichier ordinaire.

Pourquoi ne faut-il pas fusionner une pull request rouge ?

Un run rouge veut dire que le code casse au moins une vérification (style, entraînement, tests ou construction de l'image). Si on fusionne quand même, `main` n'est plus garanti testé : tout le monde récupère le bug, et un tag posé sur ce commit publierait une image défectueuse.

## 3. Sprint 2 : surveiller

Trois lignes de `docker compose logs api` :

```
api-1  | 2026-12-08 18:11:05,879 INFO POST /v1/predict 200 62.9 ms
api-1  | 2026-12-08 18:11:05,915 INFO POST /v1/predict 200 16.0 ms
api-1  | 2026-12-08 18:11:08,569 INFO GET /stats 200 2.1 ms
```

Réponse de `GET /stats` après vos essais :

```
{"requests":101,"errors":0,"mean_latency_ms":23.8,"by_status":{"200":101}}
```

| Relevés envoyés | Commande | Sortie de `python -m maintai.drift` (variable, écart) | Code de sortie |
|---|---|---|---|
| normaux | `simulate --key ...` | 50 relevés : temperature_c 0.02, vibration_mm_s 0.06, load_pct 0.02, runtime_hours 0.12 : « Pas de dérive. » | 0 |
| puis plus chauds | `simulate --key ... --hotter 15 --seed 2` | 100 relevés : temperature_c **0.76 DÉRIVE**, vibration_mm_s 0.03, load_pct 0.04, runtime_hours 0.13 | 1 |

Le run de la pull request après le sprint 2 : lien, durée, résultat.

https://github.com/HajarBenhima/Projet-Applications-Intelligentes/actions/runs/48125341567 · 2 min 47 s (job `test` 1 min 26 s, job `image` 1 min 15 s) · vert : `50 passed`, ruff ok, image construite ; « Publier l'image » est skipped, car ce n'est pas un tag.

## 4. Sprint 3 : publier et déployer

Le nom complet de l'image publiée (dernière ligne de l'étape « Publier l'image ») :

```
Image publiée : ghcr.io/hajarbenhima/maintai:v0.5.0
```

Sur le PC de déploiement (prénom du membre : Hajar), sortie de `docker compose ps` :

```
NAME                 IMAGE                                 COMMAND                  SERVICE   STATUS         PORTS
maintai-prod-api-1   ghcr.io/hajarbenhima/maintai:v0.5.0   "uvicorn maintai.api…"   api       Up 8 seconds   0.0.0.0:8080->8000/tcp
maintai-prod-ui-1    ghcr.io/hajarbenhima/maintai:v0.5.0   "python -m streamlit…"   ui        Up 8 seconds   0.0.0.0:8501->8501/tcp
```

L'API est publiée sur le port 8080 et non sur le 8000, parce que le port 8000 était déjà utilisé sur ce PC. Il a suffi de changer `"8080:8000"` dans `compose.yaml`.

| Essai, depuis un **autre** PC | Adresse utilisée | Réponse |
|---|---|---|
| `GET /health` | `http://192.168.20.251:8080/health` | `{"status":"ok","model_loaded":true}` |
| l'interface Streamlit | `http://192.168.20.251:8501` | la page MaintAI s'affiche |
| `simulate --url ... --hotter 15` | `http://192.168.20.251:8080` | `50 relevés envoyés à http://192.168.20.251:8080 : 16 alertes` |

Titre de `/docs` : MaintAI API 0.5.0.

Sortie de `docker compose exec api python -m maintai.drift` sur le PC de déploiement :

```
50 relevés reçus, comparés à 5000 relevés d'entraînement
  temperature_c    écart  1.48   DÉRIVE
  vibration_mm_s   écart  0.06   ok
  load_pct         écart  0.02   ok
  runtime_hours    écart  0.12   ok
Dérive sur : temperature_c. Vérifiez les capteurs, puis réentraînez si besoin.
```

Code de sortie : 1.

Pourquoi l'écart de `temperature_c` est-il plus grand ici qu'au sprint 2, pour des relevés aussi chauds ?

`maintai.drift` compare la **moyenne de tous les relevés reçus** à celle de l'entraînement. Au sprint 2, sur mon PC, le journal contenait d'abord 50 relevés normaux, puis 50 relevés chauds : la moyenne des 100 relevés ne montait que d'environ la moitié des +15 °C (écart 0.76). Sur le PC de déploiement, le journal est neuf et ne contient que des relevés chauds : la moyenne monte de +15 °C entiers, donc l'écart est environ deux fois plus grand (1.48 au lieu de 0.76). La dérive dépend donc de la fenêtre de relevés observée.

Mise à jour puis retour arrière :

| Étape | Valeur de `MAINTAI_IMAGE` | Version affichée dans `/docs` | Durée |
|---|---|---|---|
| version 1 | `ghcr.io/hajarbenhima/maintai:v0.5.0` | 0.5.0 | ≈ 10 s (image déjà téléchargée) |
| version 2 | `ghcr.io/hajarbenhima/maintai:v0.5.1` | 0.5.1 | 87,8 s (avec le téléchargement de la nouvelle image) |
| retour arrière | `ghcr.io/hajarbenhima/maintai:v0.5.0` | 0.5.0 | 4,9 s |

Le retour arrière est presque instantané : l'image v0.5.0 est encore sur le PC, Docker se contente de recréer les conteneurs. Le passage en v0.5.1 est plus long parce qu'il faut d'abord télécharger l'image depuis ghcr.io.

Que faut-il sur le PC de déploiement ? Qu'est-ce qui n'y est **pas** ?

Il faut Docker Desktop, le dossier `deploy` (`compose.yaml`), un `.env` écrit à la main (`MAINTAI_IMAGE`, la clé d'API) et les dossiers `models/` et `data/` de l'artefact `maintai-modele`. Il n'y a **pas** Python, ni le code source, ni Git, ni `requirements.txt` : tout cela est déjà dans l'image téléchargée depuis ghcr.io, et on n'y fait aucun `docker build`.

## 5. Comparaison : MLflow + Docker + GitHub Actions, Kubeflow, Azure ML

Une page au plus. Complétez le tableau avec la démonstration et vos lectures.

| Critère | Notre chaîne (MLflow, DVC, Docker, Actions) | Kubeflow | Azure ML |
|---|---|---|---|
| Où ça tourne | nos PC, les machines prêtées par GitHub, ghcr.io | un cluster Kubernetes (sur site ou cloud) que l'on administre | le cloud Microsoft Azure |
| Ce qu'il faut installer ou payer | outils gratuits et open source ; Docker Desktop ; minutes Actions gratuites pour un dépôt public | gratuit, mais il faut un cluster Kubernetes et des personnes pour l'exploiter | abonnement Azure, paiement à l'usage (calcul, stockage, endpoints) |
| Suivi des expériences | MLflow (paramètres, métriques, modèles), DVC pour les données | Kubeflow Pipelines + métadonnées ; souvent couplé à MLflow | intégré (jobs, métriques, registre de modèles, compatible MLflow) |
| Pipeline d'entraînement planifié | à écrire nous-mêmes (workflow Actions avec `schedule:`) | Kubeflow Pipelines : étapes en conteneurs, planifiables | pipelines Azure ML et planifications intégrées |
| Mise en service du modèle | image Docker + `docker compose` sur un PC, version = ligne du `.env` | KServe : service sur Kubernetes, montée en charge, déploiement progressif | endpoints gérés (en ligne ou batch), retour arrière par déploiement |
| Surveillance | `/health`, `/stats`, journal, `maintai.drift` maison | à ajouter (Prometheus, Grafana…) | monitoring intégré (dérive des données, alertes, Application Insights) |
| Quand ça vaut la complexité | petite équipe, un modèle, un seul serveur | beaucoup de modèles, une équipe plateforme, déjà sur Kubernetes | entreprise déjà sur Azure, besoin de sécurité et de conformité gérées |

Pour MaintAI aujourd'hui, que recommandez-vous, et à partir de quand changeriez-vous d'avis ?

Je recommande de garder notre chaîne : un seul modèle, peu de requêtes et un seul PC de déploiement. Elle est gratuite, chaque partie se comprend, et elle couvre déjà les tests, la publication, le retour arrière et la dérive. Je changerais d'avis s'il fallait servir plusieurs usines ou plusieurs modèles avec de la montée en charge, réentraîner automatiquement à partir de la dérive, ou si l'entreprise imposait le cloud. Si l'entreprise est déjà sur Azure, je choisirais Azure ML ; si elle a déjà un cluster Kubernetes et une équipe pour l'exploiter, Kubeflow.

## 6. Décision : l'ADR 006

Dans `docs/adr/006-deploiement.md` : comment l'image et le modèle arrivent sur le PC de déploiement, et comment revenir en arrière. Résumez en deux phrases :

Un tag `v*` fait publier par la CI l'image sur ghcr.io. Le PC de déploiement la récupère par `MAINTAI_IMAGE` dans son `.env`, avec le modèle de l'artefact `maintai-modele` du même run, puis lance `docker compose up -d`. Pour revenir en arrière, on remet le tag précédent dans `MAINTAI_IMAGE` et on relance `docker compose up -d`, ce qui prend quelques secondes puisque l'ancienne image est déjà sur le PC.

## 7. Questions de compréhension

1. Intégration continue : que vérifie-t-elle, et que ne vérifie-t-elle pas ?
   Elle vérifie, sur une machine neuve, que le projet s'installe, respecte le style (ruff), que les données et le modèle se produisent, que les tests passent et que l'image Docker se construit. Elle ne vérifie pas ce que les tests ne couvrent pas : la qualité réelle des prédictions en production, la dérive des données, les performances sous charge, ni le bon fonctionnement sur le PC de déploiement (réseau, pare-feu, `.env`).
2. Pourquoi l'image n'est-elle publiée que pour un tag `v*`, et pas à chaque push ?
   Un tag marque une version choisie, testée et nommée, qu'on peut déployer et retrouver plus tard pour revenir en arrière. Publier à chaque push remplirait le registre d'images intermédiaires sans nom clair, et la version en service ne serait plus une version décidée.
3. Le mot de passe de ghcr.io n'apparaît nulle part dans `ci.yml`. D'où vient-il ?
   De `secrets.GITHUB_TOKEN`, un jeton temporaire que GitHub crée automatiquement pour chaque run et qui expire à la fin. Ses droits sont ceux de `permissions:` (ici `packages: write`). Il est masqué dans les journaux.
4. `/health` répond `ok` mais les prédictions sont fausses. Lequel des trois niveaux de surveillance peut le voir ?
   Seul le troisième niveau, celui du modèle : la dérive des données (`maintai.drift`) et, idéalement, la comparaison des prédictions avec les vraies pannes. `/health` dit seulement que le service répond, et `/stats` que les requêtes se passent bien (codes 200, durée).

