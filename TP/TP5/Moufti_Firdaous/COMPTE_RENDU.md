# TP5 · Mes essais avec MLflow et DVC

**Groupe** 5IADAG2 · **Membre** Moufti Firdaous · **Date** 17/11/2026

## 1. Mise en place

J’ai relancé les tests sur une copie du projet de départ pour voir ce qui manquait.

```text
================== 5 failed, 27 passed, 2 warnings in 12.51s ==================
```

Les cinq tests qui échouent sont dans `tests/test_tracking.py`. Le modèle s’entraîne, mais `log_run` renvoie une chaîne vide. Les tests ne trouvent donc aucun résultat dans MLflow.

Avec l’environnement du TP4, `maintai` pointe d’abord vers le TP4. Après `pip install -e .`, il pointe vers le TP5. Dans mon cas, le TP5 avait déjà son propre environnement. J’ai vérifié le chemin avec `pip show maintai`.

```text
Editable project location: D:\Emsi\S9\3_dev_dev_app_Inteligente\TP5\TP5
```

## 2. Sprint 1 · MLflow

### La fonction `log_run` dans `maintai/tracking.py`

```python
def log_run(params: dict, metrics: dict, model, X_example, data_path: Path) -> str:
    mlflow.set_experiment(EXPERIMENT)

    with mlflow.start_run() as run:
        mlflow.log_params(params)
        mlflow.log_param("data_md5", file_md5(data_path))
        mlflow.log_metrics(metrics)

        mlflow.sklearn.log_model(
            model,
            name="model",
            input_example=X_example,
            skops_trusted_types=TRUSTED_TYPES
        )

        return run.info.run_id
```

Avec cette fonction, les 32 tests passent.

```text
======================= 32 passed, 4 warnings in 30.30s =======================
```

### Mes essais sur la v1

Pour comparer les réglages, j’ai gardé les mêmes 4 000 relevés pour l’entraînement et les mêmes 1 000 pour le test.

| Commande | Recall | Precision | Accuracy | Début de l’ID MLflow |
|---|---:|---:|---:|---|
| `python -m maintai.train` | 0,750 | 0,622 | 0,904 | `d6c980c2` |
| `python -m maintai.train --C 0.01` | 0,691 | 0,653 | 0,908 | `aa1c78c3` |
| `python -m maintai.train --threshold 0.2` | **0,838** | 0,543 | 0,882 | `4dfd6b76` |
| `python -m maintai.train --model forest` | 0,728 | 0,562 | 0,886 | `4c9082a2` |
| `python -m maintai.train --threshold 0.25` | 0,794 | 0,581 | 0,894 | `43190d2e` |

**Quel modèle choisir ?**

J’ai choisi la régression logistique avec **C = 1 et un seuil de 0,20**. Sur 136 pannes, elle en détecte 114, contre 102 au seuil de 0,30. Les fausses alertes passent de 62 à 96. J’accepte ce compromis parce qu’une panne manquée coûte plus cher qu’une fausse alerte.

J’ai aussi essayé un seuil intermédiaire de 0,25. Le rappel atteint 79,4 %, contre 83,8 % à 0,20. La forêt aléatoire, elle, détecte moins de pannes que la régression logistique au même seuil de 0,30.

Dans le `requirements.txt` du modèle, j’ai trouvé `scikit-learn==1.8.0`. Je sais donc quelle version installer pour éviter les problèmes de compatibilité évoqués au TP4.

MLflow garde les paramètres et les scores dans `mlflow.db`, et les modèles dans `mlruns/`. Ces fichiers changent à chaque essai et peuvent prendre beaucoup de place. Ils sont donc exclus de Git.

## 3. Sprint 2 · DVC

### Première version

Après `dvc add data/sensors.csv`, voici ce que j’ai trouvé dans `data/sensors.csv.dvc`.

```yaml
outs:
- md5: 73e0b7cb3c6f795c70c3ddf970b99c15
  size: 126815
  hash: md5
  path: sensors.csv
```

J’ai retrouvé le même MD5 dans le paramètre `data_md5` de mon dernier essai sur la v1. Ça me permet de vérifier quel fichier a servi à entraîner le modèle.

Git garde le petit fichier `.dvc` et DVC s’occupe du CSV. On évite ainsi d’alourdir le dépôt à chaque nouvelle version.

### Deuxième version et restauration

J’ai généré 8 000 relevés avec `python -m maintai.dataset --n 8000 --seed 7`. La commande `dvc status` a bien repéré le changement.

```text
data\sensors.csv.dvc:
    changed outs:
        modified:           data\sensors.csv
```

J’ai sauvegardé les deux versions dans le dossier local `dvc-stockage` avec `dvc push`.

| Version | Commit Git local | MD5 abrégé | Relevés hors en-tête |
|---|---|---|---:|
| v1 | `d0f6aab Données v1` | `73e0b7cb` | 5 000 |
| v2 | `b731aab Données v2` | `93fdeef2` | 8 000 |

Avec `git checkout`, j’ai récupéré le fichier `.dvc` de la v1. Après `dvc checkout`, j’ai retrouvé les 5 000 relevés. J’ai refait la même manipulation pour la v2 et j’ai bien récupéré les 8 000 relevés.

J’ai ensuite mis de côté le CSV et le cache pour voir si je pouvais récupérer les données sans les générer à nouveau. J’ai lancé `dvc pull`, puis `dvc status`.

```text
A       data\sensors.csv
1 file fetched and 1 file added
Data and pipelines are up to date.
```

DVC a recréé le cache et restauré la v2. J’ai vérifié que le MD5 du CSV commence bien par `93fdeef2`.

## 4. Relier modèle et données

J’ai comparé les deux versions avec les réglages par défaut de `python -m maintai.train` (C = 1 et seuil de 0,30).

| Run MLflow | data_md5 | n_train | Recall | Precision |
|---|---|---:|---:|---:|
| v1 · `d6c980c233cc45d0ba6f7a09ba0ee0e5` | `73e0b7cb` | 4 000 | 0,750 | 0,622 |
| v2 · `a034da967ed8474a8839574b917348f0` | `93fdeef2` | 6 400 | 0,741 | 0,650 |

Avec la v2, la précision augmente, mais le rappel passe de 75 % à 74,1 %. Difficile de dire si le modèle est meilleur puisque les données de test ont aussi changé. Pour le vérifier, je testerais les deux modèles sur les mêmes relevés, jamais utilisés pendant l’entraînement.

## 5. Décision · ADR 004

J’ai expliqué mon choix dans l’[ADR 004](docs/adr/004-choix-du-modele.md). Le run retenu est `4dfd6b7605e64015aa4fb6eb6486ec3a`, entraîné sur la v1 avec un seuil de 0,20.

## 6. Questions de compréhension

**Quelle différence entre les trois outils ?**

J’utilise Git pour suivre les modifications du code, DVC pour retrouver les différentes versions des données et MLflow pour comparer les entraînements et retrouver les modèles.

**Pourquoi utiliser `--local` ?**

Le chemin du stockage dépend de mon PC. Avec `--local`, il reste dans `.dvc/config.local`, un fichier ignoré par Git. Pour travailler en groupe, il faudrait un stockage commun accessible à chaque membre.

**Que faut-il livrer ?**

Il faut le code de prédiction, le modèle entraîné et les versions des bibliothèques. Le code est dans Git et peut être distribué en wheel. MLflow conserve le modèle et son fichier `requirements.txt`.


