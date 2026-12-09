# Compte rendu · TP7 : intégration continue, surveillance et déploiement

**Groupe :** G22  ·  **Membres :** Benhima Hajar  ·  **Date :** 08/12/2026

> Remplissez chaque partie dans ce fichier, puis rendez-le avec la pull request du TP7.
> Collez les sorties du terminal entre les lignes ``` (trois accents graves).

---

## 1. Mise en place (dans `TP/TP7`)

Où se trouve votre fichier `ci.yml` dans le dépôt (chemin complet depuis la racine) ?

`.github/workflows/ci.yml`, à la racine du dépôt (pas dans `TP/TP7`). Le projet est dans `TP/TP7/Projet` (`working-directory`).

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

En local après le sprint 1 : `5 failed, 45 passed`.

Le premier run de la pull request :

| Question | Réponse |
|---|---|
| lien du run (onglet Actions) | https://github.com/HajarBenhima/Projet-Applications-Intelligentes/actions/runs/48124813546 |
| durée | 1 min 8 s (job `test`) |
| étape en échec | `python -m pytest` (job `test`) |
| étapes et job « skipped » | `upload-artifact` et `Post Run setup-python` ; tout le job `image` (il dépend de `test`) |
| tests en échec (journal de l'étape rouge) | les 5 tests de `tests/test_monitoring.py` : journal des requêtes, `/stats`, journal des prédictions, `mean_shift`, dérive |

**Piège.** Avec `ci.yml` resté dans `TP/TP7/.github/workflows/`, que montre l'onglet Actions ? Pourquoi ?

Rien : l'onglet est vide. GitHub lit les workflows seulement dans `.github/workflows` à la racine du dépôt.

Pourquoi ne faut-il pas fusionner une pull request rouge ?

Parce que `main` aurait du code cassé : tests qui échouent, et l'image ne serait pas construite.

## 3. Sprint 2 : surveiller

Trois lignes de `docker compose logs api` :

```
2026-12-08 17:40:31,530 INFO GET /health 200 2.2 ms
2026-12-08 17:40:32,622 INFO POST /v1/predict 200 10.8 ms
2026-12-08 17:40:41,083 INFO GET /stats 200 1.6 ms
```

Réponse de `GET /stats` après vos essais :

```
{"requests":101,"errors":0,"mean_latency_ms":4.8,"by_status":{"200":101}}
```

| Relevés envoyés | Commande | Sortie de `python -m maintai.drift` (variable, écart) | Code de sortie |
|---|---|---|---|
| normaux | `simulate --key ...` | 50 relevés : temperature_c 0.02 ok, vibration 0.06, load 0.02, runtime 0.12 → « Pas de dérive » | 0 |
| puis plus chauds | `simulate --key ... --hotter 15 --seed 2` | 100 relevés : temperature_c **0.76 DÉRIVE**, les autres ok | 1 |

Le run de la pull request après le sprint 2 : lien, durée, résultat.

https://github.com/HajarBenhima/Projet-Applications-Intelligentes/actions/runs/48125341567 · 2 min 47 s (job `test` 1 min 26 s, job `image` 1 min 15 s) · vert : `50 passed`, `ruff` ok, image construite ; « Publier l'image » skipped car ce n'est pas un tag.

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
(port 8080 au lieu de 8000 : le port 8000 était déjà pris sur ce PC.)

| Essai, depuis un **autre** PC | Adresse utilisée | Réponse |
|---|---|---|
| `GET /health` | `http://192.168.20.251:8080/health` | `{"status":"ok","model_loaded":true}` (ouvert depuis le PC Windows d'une collègue) |
| l'interface Streamlit | `http://192.168.20.251:8501` | la page MaintAI s'affiche (code 200) |
| `simulate --url ... --hotter 15` | `http://192.168.20.251:8080` | `50 relevés envoyés à http://192.168.20.251:8080 : 16 alertes` |

Titre de `/docs` : MaintAI API **0.5.0**.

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

Au sprint 2, le journal avait 50 relevés normaux + 50 chauds : la moyenne est diluée (+7,5 °C, écart ≈ 0,76). Ici le journal est neuf et n'a que les 50 relevés chauds (+15 °C, écart ≈ 1,5).

Mise à jour puis retour arrière :

| Étape | Valeur de `MAINTAI_IMAGE` | Version affichée dans `/docs` | Durée |
|---|---|---|---|
| version 1 | `ghcr.io/hajarbenhima/maintai:v0.5.0` | 0.5.0 | ≈ 10 s (image déjà téléchargée) |
| version 2 | `ghcr.io/hajarbenhima/maintai:v0.5.1` | 0.5.1 | 87,8 s (téléchargement de la nouvelle image compris) |
| retour arrière | `ghcr.io/hajarbenhima/maintai:v0.5.0` | 0.5.0 | 4,9 s (image déjà sur le PC) |

Le retour arrière est rapide car l'ancienne image est encore sur le PC : il suffit de recréer les conteneurs.

Que faut-il sur le PC de déploiement ? Qu'est-ce qui n'y est **pas** ?

Il faut : Docker, `compose.yaml`, un `.env` (image + clé), `models/` et `data/` (l'artefact de la CI).
Il n'y a **pas** : Python, le code source, Git, ni `docker build`.

## 5. Comparaison : MLflow + Docker + GitHub Actions, Kubeflow, Azure ML

| Critère | Notre chaîne (MLflow, DVC, Docker, Actions) | Kubeflow | Azure ML |
|---|---|---|---|
| Où ça tourne | nos PC + GitHub (runners) + un PC avec Docker | un cluster Kubernetes (chez nous ou dans le cloud) | le cloud Microsoft Azure |
| Ce qu'il faut installer ou payer | Docker, Python ; gratuit (quota GitHub) | Kubernetes + Kubeflow : lourd à installer et à maintenir | un abonnement Azure ; on paie le calcul et le stockage |
| Suivi des expériences | MLflow en local (`mlflow ui`) | Kubeflow Pipelines / intégration MLflow | intégré (compatible MLflow) |
| Pipeline d'entraînement planifié | à la main, ou un `schedule` dans GitHub Actions | Kubeflow Pipelines, planifiés sur le cluster | pipelines Azure ML, planifiés |
| Mise en service du modèle | image Docker + `docker compose`, un seul PC | KServe : plusieurs répliques, montée en charge | endpoints gérés (en ligne ou par lots) |
| Surveillance | `/health`, `/stats`, journal, `maintai.drift` maison | à ajouter (Prometheus, Grafana…) | monitoring intégré (données, dérive, alertes) |
| Quand ça vaut la complexité | petite équipe, un modèle, peu de trafic | beaucoup de modèles, équipe qui gère déjà Kubernetes | entreprise déjà sur Azure, besoin de sécurité et d'échelle sans gérer de serveurs |

Pour MaintAI aujourd'hui, que recommandez-vous, et à partir de quand changeriez-vous d'avis ?

Garder notre chaîne : un seul modèle, une petite équipe, coût nul. On changerait avec beaucoup de modèles ou de machines, un réentraînement fréquent, ou un besoin de haute disponibilité : Azure ML si l'entreprise est déjà sur Azure, Kubeflow si elle a déjà Kubernetes.

## 6. Décision : l'ADR 006

Dans `docs/adr/006-deploiement.md` : comment l'image et le modèle arrivent sur le PC de déploiement, et comment revenir en arrière. Résumez en deux phrases :

Un tag `v*` fait publier l'image par la CI sur ghcr.io, et le modèle se télécharge depuis l'artefact `maintai-modele` du même run ; le PC de déploiement les lance avec `docker compose up -d`. Pour revenir en arrière, on remet l'ancien tag dans `MAINTAI_IMAGE` du `.env` et on relance `docker compose up -d`.

## 7. Questions de compréhension

1. Intégration continue : que vérifie-t-elle, et que ne vérifie-t-elle pas ?
   Elle vérifie que le code s'installe, respecte le style (ruff), entraîne un modèle, passe les tests et que l'image se construit. Elle ne vérifie pas que l'image démarre vraiment, ni la qualité du modèle sur des données réelles, ni ce qui n'est pas testé.
2. Pourquoi l'image n'est-elle publiée que pour un tag `v*`, et pas à chaque push ?
   Pour publier seulement des versions choisies et nommées (v0.5.0…), qu'on peut déployer et retrouver pour un retour arrière, sans remplir le registre d'images à chaque push.
3. Le mot de passe de ghcr.io n'apparaît nulle part dans `ci.yml`. D'où vient-il ?
   De `secrets.GITHUB_TOKEN` : un jeton créé automatiquement par GitHub pour chaque run, avec les droits de `permissions` (`packages: write`).
4. `/health` répond `ok` mais les prédictions sont fausses. Lequel des trois niveaux de surveillance peut le voir ?
   Le niveau 3, le modèle : le journal des prédictions et `python -m maintai.drift` (les entrées ne ressemblent plus aux données d'entraînement).

## 8. Le rendu Git

- Lien de la pull request : https://github.com/HajarBenhima/Projet-Applications-Intelligentes/pull/1
- La CI est verte sur la pull request : oui
- Le tag `tp7` existe sur GitHub : oui / non (à compléter)
- `git status` avant le commit : `.env`, `models/`, `logs/` ou `data/*.csv` apparaissaient-ils ? non (ils sont dans `.gitignore`)

## 9. Ce qui reste flou

Comment garder le modèle avec l'image sans le copier à la main (artefact supprimé après 90 jours), et comment rendre le déploiement automatique (CD) sans risque.
