# TP4 — MaintAI devient un package Python

**Groupe** 5IADA-G2 · **Membre** Firdaous Moufti · **Date** 10/11/2026

Le but de ce TP est de pouvoir lancer une prédiction depuis le terminal sans démarrer l’API.

## 1. Mise en place

J’ai créé un environnement virtuel et installé les dépendances du TP4. Après avoir généré les données et entraîné le modèle, j’ai lancé les tests.

```text
=================== 2 failed, 25 passed, 1 warning in 5.37s ===================
```

Les deux tests qui échouent se trouvent dans `tests/test_package.py`.

- `test_installed_version_matches_the_code` ne trouve pas la version de MaintAI, car le package n’est pas encore installé.
- `test_command_is_declared` échoue parce que la commande `maintai-predict` n’est pas encore déclarée.

## 2. Sprint 1 — Installation éditable

J’ai complété `pyproject.toml` avec les dépendances de MaintAI et la commande à installer.

```toml
dependencies = [
    "numpy>=1.26",
    "pandas>=2.2",
    "scikit-learn>=1.5",
    "joblib>=1.4",
    "httpx>=0.27",
]

[project.scripts]
maintai-predict = "maintai.cli:main"
```

J’ai laissé `pytest` et `fastapi` dans les groupes optionnels. Le premier sert à lancer les tests et le second à faire fonctionner l’API. On peut faire une prédiction dans le terminal sans les installer.

Après l’installation avec `pip install -e .`, j’ai vérifié la version avec `pip show maintai`.

```text
Name: maintai
Version: 0.2.0
Summary: Estime le risque de panne à partir de relevés de capteurs industriels.
Home-page:
```

J’ai ensuite essayé la commande et relancé les tests. Cette fois, les 27 tests passent.

```text
> maintai-predict 72 6 85 15000
Probabilité de panne : 95 % (ALERTE)
> python -m pytest
======================== 27 passed, 1 warning in 3.89s ========================
```

**La commande fonctionne-t-elle depuis un autre dossier ?**

```text
> Push-Location $env:TEMP
> maintai-predict 72 6 85 15000
Probabilité de panne : 95 % (ALERTE)
> python -c "import maintai; print(maintai.__file__)"
D:\Emsi\S9\3_dev_dev_app_Inteligente\TP4\maintai-starter-tp4\maintai\__init__.py
> Pop-Location
```

Oui, j’obtiens la même prédiction depuis le dossier temporaire. Le chemin affiché montre que Python retrouve le code dans mon dossier du TP4. J’ai aussi pu lancer l’interface avec `streamlit run ui/app.py`.

**Que se passe-t-il si je modifie le message dans `cli.py` ?**

```text
> maintai-predict 72 6 85 15000
[TP4] Probabilité de panne : 95 % (ALERTE)
```

Le préfixe `[TP4]` apparaît tout de suite, sans réinstallation. En mode éditable, la commande utilise directement le fichier que je viens de modifier. J’ai ensuite remis le message d’origine.

## 3. Sprint 2 — Construction et installation du wheel

La commande `python -m build` a créé deux fichiers dans `dist/`.

```text
> python -m build
Successfully built maintai-0.2.0.tar.gz and maintai-0.2.0-py3-none-any.whl
> Get-ChildItem dist | Format-Table LastWriteTime,Length,Name
LastWriteTime       Length Name
-------------       ------ ----
16/12/2026 10:37:11  11641 maintai-0.2.0-py3-none-any.whl
16/12/2026 10:37:07  12240 maintai-0.2.0.tar.gz
```

**Contenu du wheel**

```text
> tar -tf dist/maintai-0.2.0-py3-none-any.whl
maintai/__init__.py
maintai/cli.py
maintai/client.py
maintai/config.py
maintai/data.py
maintai/dataset.py
maintai/predict.py
maintai/train.py
maintai/api/__init__.py
maintai/api/main.py
maintai/api/schemas.py
maintai/api/security.py
maintai-0.2.0.dist-info/METADATA
maintai-0.2.0.dist-info/WHEEL
maintai-0.2.0.dist-info/entry_points.txt
maintai-0.2.0.dist-info/top_level.txt
maintai-0.2.0.dist-info/RECORD
```

La règle `include = ["maintai*"]` sélectionne le package `maintai` et ses sous-packages. Le modèle, les tests et l’interface `ui/` se trouvent en dehors de ce dossier et ne sont donc pas inclus.

**Essai dans un nouvel environnement**

J’ai installé le wheel dans `%TEMP%\essai` et relancé `maintai-predict 72 6 85 15000` après chaque étape.

| Étape | Résultat |
|---|---|
| Premier lancement | « Modèle introuvable » |
| Après avoir indiqué le dossier `models/` dans `MAINTAI_MODELS_DIR` | Trois avertissements `InconsistentVersionWarning`, puis 95 % (ALERTE) |
| Après `pip install scikit-learn==1.8.0` | 95 % (ALERTE) sans avertissement |

**D’où venait l’avertissement ?**

Dans le nouvel environnement, pip avait installé scikit-learn 1.9.1. En ouvrant `models/model_info.json`, j’ai retrouvé la version utilisée pour entraîner le modèle.

```json
"sklearn_version": "1.8.0"
```

En réinstallant cette version, j’ai obtenu la même prédiction sans avertissement.

## 4. Questions de compréhension

**Quelle différence entre `requirements.txt` et `dependencies` ?**

Dans ce TP, `requirements.txt` fixe les versions exactes pour reproduire l’environnement de travail. La liste `dependencies` indique les versions minimales nécessaires au package. C’est pour cela que pip a pu installer une version plus récente de scikit-learn.

**Quelle différence entre l’installation éditable et le wheel ?**

Avec `pip install -e .`, mes modifications sont visibles immédiatement. Avec le wheel, pip installe une copie du code. Pour y retrouver mes changements, je dois reconstruire et réinstaller le wheel.

**À quoi sert un point d’entrée ?**

Il relie une commande à une fonction Python. Ici, `maintai-predict` appelle la fonction `main` de `maintai/cli.py`. Sous Windows, pip crée le fichier `.venv\Scripts\maintai-predict.exe`.


