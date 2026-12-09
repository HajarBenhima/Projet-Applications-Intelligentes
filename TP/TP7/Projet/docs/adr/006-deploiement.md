# ADR 006 : déployer MaintAI depuis une image publiée par la CI

Date : 08/12/2026 · Auteurs : Benhima Hajar, Ouafri Manal, Moufti Firdaous

## Contexte
L'image Docker n'existait que sur le PC qui l'avait construite. Il faut installer une version testée sur un autre PC, et pouvoir revenir à la version précédente en une minute.

## Options étudiées
1. Copier le code et faire `docker build` sur le PC de déploiement : simple, mais l'image n'est pas celle testée par la CI, et il faut le code et Python.
2. Image publiée par GitHub Actions sur ghcr.io pour chaque tag `v*`, tirée par `docker compose` : l'image est testée et versionnée, le PC n'a besoin que de Docker. Inconvénient : dépendance à GitHub et au réseau.
3. Plateforme (Kubeflow, Azure ML) : complète, mais trop lourde et payante pour un seul service.

## Décision
Option 2. Un tag `v*` publie l'image `ghcr.io/<compte>/maintai:<tag>`. Sur le PC de déploiement : `compose.yaml`, un `.env` écrit à la main (`MAINTAI_IMAGE`, clé API), et le modèle (`models/`, `data/`) téléchargé depuis l'artefact `maintai-modele` du même run. Retour arrière : remettre l'ancien tag dans `MAINTAI_IMAGE`, puis `docker compose up -d`.

## Conséquences
- Facile : une version = une ligne du `.env` ; retour arrière en moins d'une minute ; pas de Python ni de code sur le serveur.
- Coût : le modèle est copié à la main (artefact gardé 90 jours) ; il faut rendre le paquet public ou se connecter à ghcr.io ; pas de mise en service automatique.
- À surveiller : `/health` (`model_loaded`), `docker compose logs api`, et `python -m maintai.drift` dans le conteneur.
