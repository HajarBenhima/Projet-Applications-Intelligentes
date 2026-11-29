# ADR 005 : ce qui entre dans l'image Docker de MaintAI

Auteurs : Ouafri Manal

## Contexte
MaintAI est emballé dans une image Docker pour tourner sur n'importe quelle machine. Il faut décider ce qui va dans l'image et ce qui arrive au lancement, notamment le modèle et la clé API.

## Décision 1 : le modèle arrive par un volume

### Options étudiées
1. **Modèle dans l'image** : image autonome, prête à l'emploi. Mais il faut reconstruire l'image à chaque nouveau modèle, et elle devient plus lourde.
2. **Modèle par un volume** : on change de modèle sans reconstruire l'image. Mais si on oublie le volume, l'API ne peut pas prédire (503).

### Décision
Option 2. Le modèle change plus souvent que le code (nouveaux entraînements) : un volume évite de reconstruire l'image à chaque fois. Le volume est déclaré dans `compose.yaml`, ce qui limite le risque d'oubli.

## Décision 2 : ce que `.dockerignore` laisse dehors

| Laissé dehors | Pourquoi | Si on l'incluait |
|---|---|---|
| `.env` | c'est un secret | gain : rien à passer au lancement ; perte : la clé visible par quiconque a l'image |
| `models/` | arrive par un volume | voir décision 1 |
| `data/` | lourd, et change sans changer le code | gain : interface autonome ; perte : image plus lourde, à reconstruire à chaque nouvelle donnée |
| `mlflow.db`, `mlruns/`, `.dvc/` | servent à entraîner, pas à servir | perte : image plus lourde pour rien |
| `.venv/`, caches, `.git/`, `tests/` | locaux ou inutiles dans l'image | perte : image plus lourde, build plus lent |

## Conséquences
- Une seule image sert l'API et l'interface ; changer de modèle, de données ou de clé ne demande pas de rebuild.
- Il faut entraîner le modèle et créer `.env` avant de lancer les conteneurs.
- À surveiller : la version de scikit-learn de l'image doit rester celle qui a écrit le modèle (1.8.0).
