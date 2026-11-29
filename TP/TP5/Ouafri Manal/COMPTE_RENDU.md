# Compte rendu · TP5 : suivre les entraînements (MLflow) et versionner les données (DVC)

**Groupe :** G22  ·  **Membres :** Manal Ouafri  

---

## 1. Mise en place (dans `TP/TP5`)

Dernière ligne de `python -m pytest` après `pip install -r requirements.txt` et `pip install -e .` :

```
5 failed, 27 passed
```

Quels tests échouent, et pourquoi ?

Les 5 tests de `tests/test_tracking.py`. `log_run` n'est pas encore écrite : elle n'enregistre aucun run dans MLflow.


## 2. Sprint 1 : MLflow

Votre fonction `log_run` (`maintai/tracking.py`) :

```python
def log_run(params: dict, metrics: dict, model, X_example, data_path: Path) -> str:
    """Enregistre un entraînement dans MLflow."""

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

Dernière ligne de `python -m pytest` à la fin du sprint 1 :

```
32 passed, 4 warnings in 26.61s
```

Vos runs (au moins quatre), relevés dans `mlflow ui` (mode « Model training ») :

| Commande | recall | precision | accuracy |
|---|---|---|---|
| `python -m maintai.train` | 0.750 | 0.622 | 0.904 |
| `python -m maintai.train --C 0.01` | 0.691 | 0.653 | 0.908 |
| `python -m maintai.train --threshold 0.2` | 0.838 | 0.543 | 0.882 |
| `python -m maintai.train --model forest` | 0.728 | 0.562 | 0.886 |
| (votre essai) `python -m maintai.train --threshold 0.2` sur les données v2 | 0.824 | 0.567 | 0.897 |

Quel run choisiriez-vous pour MaintAI, et pourquoi ? (Rappel : une panne manquée coûte plus cher qu'une fausse alerte.)

Le run `--threshold 0.2`, car il a le meilleur recall (0.838) : il manque le moins de pannes. On accepte en échange plus de fausses alertes. La forêt aléatoire n'est pas meilleure : son recall (0.728) est plus bas.

Dans `mlflow ui`, ouvrez le modèle d'un run. Quelle version de scikit-learn est indiquée dans son `requirements.txt` ? Quel problème du TP4 cela règle-t-il ?

`scikit-learn==1.8.0`. Au TP4, rien n'indiquait avec quelle version le modèle avait été entraîné, et le recharger avec une autre version pouvait poser problème. MLflow enregistre maintenant les versions exactes avec le modèle.

Où MLflow enregistre-t-il les runs sur votre disque ? Ces fichiers vont-ils dans Git ? Pourquoi ?

Dans `mlflow.db` (paramètres et métriques) et `mlruns/` (modèles). Ils ne vont pas dans Git (`.gitignore`) : ce sont des fichiers lourds, qui changent à chaque entraînement et sont propres à chaque machine.

## 3. Sprint 2 : DVC

Contenu de `data/sensors.csv.dvc` après `dvc add data/sensors.csv` :

```
outs:
- md5: 73e0b7cb3c6f795c70c3ddf970b99c15
  size: 126815
  hash: md5
  path: sensors.csv
```

Comparez la valeur `md5` de ce fichier au paramètre `data_md5` de votre dernier run MLflow. Que constatez-vous ?

Ils sont identiques (`73e0b7cb…`). On peut donc retrouver les données exactes utilisées par un run.

Pourquoi `data/sensors.csv` ne va pas dans Git, alors que `data/sensors.csv.dvc` y va ?

Git gère mal les gros fichiers de données. Le fichier est stocké par DVC ; Git ne garde que le petit reçu `.dvc` (md5 et taille), qui suffit à le retrouver.

Après `python -m maintai.dataset --n 8000 --seed 7`, que dit `dvc status` ?

```
data\sensors.csv.dvc:
	changed outs:
		modified:           data\sensors.csv
```

| Version | Commit Git (`git log --oneline`) | md5 (8 premiers caractères) | Nombre de lignes |
|---|---|---|---|
| v1 | `16a693b` Données v1 | `73e0b7cb` | 5000 |
| v2 | `5bef828` Données v2 | `93fdeef2` | 8000 |

Revenez à la v1 (`git checkout <commit> -- data/sensors.csv.dvc`, puis `dvc checkout`). Combien de lignes contient `data/sensors.csv` ? Puis revenez à la v2.

5000 lignes en v1, puis 8000 après le retour à la v2. La v1 n'étant plus dans le cache local, il a fallu un `dvc pull` pour la récupérer.

Supprimez `data/sensors.csv` et le dossier `.dvc/cache`, puis lancez `dvc pull`. Que se passe-t-il ?

```
A       data\sensors.csv
1 file fetched and 1 file added
```

DVC retélécharge le fichier depuis le stockage grâce au reçu `.dvc` : on retrouve les 8000 lignes.

## 4. Relier modèle et données

Entraînez un modèle sur la v2. Dans `mlflow ui`, comparez ce run à celui de la v1 avec les mêmes réglages (`logreg`, C = 1.0, seuil 0.3) :

| Run | data_md5 (8 caractères) | n_train | recall | precision |
|---|---|---|---|---|
| v1 (`4b06fe29`) | `73e0b7cb` | 4000 | 0.750 | 0.622 |
| v2 (`e9d62c3b`) | `93fdeef2` | 6400 | 0.741 | 0.650 |

Peut-on dire que le modèle v2 est « meilleur » ? Pourquoi faut-il être prudent en comparant deux runs entraînés sur des données différentes ?

Non. Le recall baisse un peu et la precision monte. Surtout, les deux runs ne sont pas testés sur les mêmes données : on ne peut pas comparer leurs résultats directement.

## 5. Décision : l'ADR 004

Voir [`docs/adr/004-choix-du-modele.md`](docs/adr/004-choix-du-modele.md) : régression logistique, C = 1.0, seuil 0.2. Run `7208d43273824b52bd35c11a5f44ce98`, données v2 (`data_md5` = `93fdeef2cac1893c4f720c16457eea75`).

## 6. Questions de compréhension

1. Quelle différence entre Git, DVC et MLflow ? Que versionne chacun ?
   Git versionne le code et les reçus `.dvc`. DVC versionne les fichiers de données. MLflow garde chaque entraînement : paramètres, métriques, données utilisées et modèle.
2. Pourquoi le stockage DVC est-il ajouté avec `--local` dans ce TP ? Que faudrait-il pour que tout le groupe partage les mêmes données ?
   Le stockage est un dossier de mon PC : son chemin ne doit pas aller dans Git. Pour partager, il faudrait un stockage commun (S3, Google Drive, serveur), ajouté sans `--local`.
3. Livrer un modèle, c'est trois choses (TP4). Lesquelles, et où sont-elles maintenant ?
   Le code : dans Git. Les données : dans DVC. Le modèle et ses versions exactes : dans MLflow.
