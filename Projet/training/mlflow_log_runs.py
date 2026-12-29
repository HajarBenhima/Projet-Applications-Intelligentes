"""Envoie les expériences de Safety dans MLflow (suivi des runs et registre des modèles).

Les runs sont décrits dans `training/runs.yaml` ; leurs chiffres sont lus dans les fichiers
de résultats produits par les scripts d'évaluation (`evaluation/results/`, suivis par DVC) :
aucun chiffre n'est recopié à la main.

- expérience `safety-detection` : baseline, v0, v1 (paramètres, mAP sur le test, conformité
  sur SH17, vitesse, courbes d'entraînement par epoch, poids du modèle) ;
- expérience `safety-rag` : recherche seule et chaîne complète avec le LLM ;
- registre `safety-ppe-detector` : une version par modèle fine-tuné, alias `production`
  pour le modèle de l'application et `rejected` pour les essais non retenus.

Usage (depuis Projet/, environnement MLOps, voir docs/mlops.md) :
    python training/mlflow_log_runs.py            # ajoute les runs absents
    python training/mlflow_log_runs.py --reset    # repart de zéro (supprime les runs Safety)
    mlflow ui --backend-store-uri sqlite:///mlflow.db --port 5050   # http://127.0.0.1:5050

Le script n'utilise que MLflow et la bibliothèque standard : il ne charge aucun modèle.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
from pathlib import Path

import mlflow
import yaml
from mlflow.tracking import MlflowClient

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_URI = f"sqlite:///{ROOT / 'mlflow.db'}"

# Colonnes du journal d'entraînement Ultralytics → noms de métriques MLflow
EPOCH_COLUMNS = {
    "train/box_loss": "train/box_loss",
    "train/cls_loss": "train/cls_loss",
    "train/dfl_loss": "train/dfl_loss",
    "metrics/precision(B)": "val/precision",
    "metrics/recall(B)": "val/recall",
    "metrics/mAP50(B)": "val/mAP50",
    "metrics/mAP50-95(B)": "val/mAP50_95",
    "val/box_loss": "val/box_loss",
    "val/cls_loss": "val/cls_loss",
    "val/dfl_loss": "val/dfl_loss",
}


def load_json(rel: str) -> dict:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def existing_run_names(client: MlflowClient, experiment_id: str) -> set[str]:
    """Runs déjà enregistrés et terminés ; un run interrompu est supprimé pour être refait."""
    done = set()
    for r in client.search_runs([experiment_id], max_results=1000):
        if r.info.status == "FINISHED":
            done.add(r.info.run_name)
        else:
            client.delete_run(r.info.run_id)
    return done


def get_experiment(name: str, description: str) -> str:
    exp = mlflow.get_experiment_by_name(name)
    if exp is None:
        return mlflow.create_experiment(name, tags={"mlflow.note.content": description, "project": "safety"})
    return exp.experiment_id


def log_detection_test(result: dict) -> None:
    """mAP global et métriques par classe sur le test de Construction-PPE (200 images)."""
    mlflow.log_metrics({"test/mAP50": result["mAP50"], "test/mAP50_95": result["mAP50_95"]})
    for cls, m in result["per_class"].items():
        mlflow.log_metrics({
            f"test/{cls}/AP50": m["mAP50"],
            f"test/{cls}/AP50_95": m["mAP50_95"],
            f"test/{cls}/precision": m["precision"],
            f"test/{cls}/recall": m["recall"],
        })


def log_sh17(key: str, compliance: dict[str, dict]) -> None:
    """Évaluation de la conformité sur le jeu indépendant SH17 (70 situations), par zone."""
    for zone, data in compliance.items():
        summary = data["results"].get(key, {}).get("summary")
        if not summary:
            continue
        p = f"sh17_{zone}"
        mlflow.log_metrics({
            f"{p}/recall": summary["recall"],
            f"{p}/precision": summary["precision"],
            f"{p}/f1": summary["f1"],
            f"{p}/uncertain_rate": summary["uncertain_rate"],
        })
        for ppe, value in summary.get("ppe_recall", {}).items():
            mlflow.log_metric(f"{p}/recall_{ppe}", value)


def log_training_curve(rel: str) -> None:
    """Courbes d'entraînement : une valeur par epoch (graphiques dans l'interface MLflow)."""
    with open(ROOT / rel, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            row = {k.strip(): v for k, v in row.items()}
            step = int(float(row["epoch"]))
            mlflow.log_metrics({name: float(row[col]) for col, name in EPOCH_COLUMNS.items() if row.get(col)}, step=step)
    mlflow.log_artifact(str(ROOT / rel), artifact_path="training")


def log_detection(cfg: dict, client: MlflowClient) -> None:
    exp_id = get_experiment(cfg["experiment"], "Détection des EPI : baseline et modèles fine-tunés (docs/model_runs.md)")
    done = existing_run_names(client, exp_id)
    compliance = {z: load_json(f"evaluation/results/compliance_{z}.json") for z in ("chantier", "entrepot")}

    for run in cfg["runs"]:
        if run["name"] in done:
            print(f"  = {run['name']} déjà présent")
            continue
        with mlflow.start_run(experiment_id=exp_id, run_name=run["name"], description=run["description"]) as active:
            mlflow.set_tags({"status": run["status"], "adr": run["adr"], "date": run["date"]})
            mlflow.log_params(run["params"])
            if run.get("speed_ms_cpu") is not None:  # mesuré sur CPU i9, PyTorch (docs/model_runs.md)
                mlflow.log_metric("speed/ms_per_image_cpu", run["speed_ms_cpu"])

            log_detection_test(load_json(run["results"]["test"]))
            mlflow.log_artifact(str(ROOT / run["results"]["test"]), artifact_path="results")
            log_sh17(run["results"]["sh17_key"], compliance)
            if run.get("training_log"):
                log_training_curve(run["training_log"])

            weights = ROOT / run["weights"] if run.get("weights") else None
            if weights and weights.exists():
                mlflow.log_artifact(str(weights), artifact_path="model")
                register(client, cfg["registered_model"], active.info.run_id, weights.name, run)
            elif weights:
                print(f"    poids absents ({run['weights']}) : run enregistré sans le modèle")
        print(f"  + {run['name']}")


def register(client: MlflowClient, name: str, run_id: str, filename: str, run: dict) -> None:
    """Ajoute le modèle au registre, avec un alias qui dit s'il est utilisé par l'application."""
    try:
        client.get_registered_model(name)
    except mlflow.exceptions.MlflowException:
        client.create_registered_model(name, description="Détecteur casque / gilet / personne de Safety (contrat C1)")
    version = client.create_model_version(name, f"runs:/{run_id}/model/{filename}", run_id=run_id,
                                          description=run["description"], tags={"run": run["name"]})
    client.set_registered_model_alias(name, run["status"], version.version)
    print(f"    registre : {name} v{version.version} (alias « {run['status']} »)")


def log_rag(cfg: dict, client: MlflowClient) -> None:
    exp_id = get_experiment(cfg["experiment"], "Assistant documentaire (RAG) : 24 questions, docs/rag_corpus.md")
    done = existing_run_names(client, exp_id)
    for run in cfg["runs"]:
        if run["name"] in done:
            print(f"  = {run['name']} déjà présent")
            continue
        summary = load_json(run["results"])["summary"]
        with mlflow.start_run(experiment_id=exp_id, run_name=run["name"], description=run["description"]):
            mlflow.set_tag("adr", run["adr"])
            mlflow.log_params({**run["params"], "top_k": summary["k"], "abstention_threshold": summary["threshold"],
                               "n_questions": summary["n_questions"]})
            metrics = {k.replace("@", "_at_"): v for k, v in summary.items() if isinstance(v, (int, float))
                       and k not in ("k", "threshold", "n_questions")}
            mlflow.log_metrics(metrics)
            mlflow.log_artifact(str(ROOT / run["results"]), artifact_path="results")
        print(f"  + {run['name']}")


def reset(client: MlflowClient, cfg: dict) -> None:
    for section in ("detection", "rag"):
        exp = mlflow.get_experiment_by_name(cfg[section]["experiment"])
        if exp is not None:
            for r in client.search_runs([exp.experiment_id], max_results=1000):
                client.delete_run(r.info.run_id)
    try:
        client.delete_registered_model(cfg["detection"]["registered_model"])
    except mlflow.exceptions.MlflowException:
        pass


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", type=Path, default=ROOT / "training" / "runs.yaml")
    ap.add_argument("--reset", action="store_true", help="supprime les expériences Safety avant de les recréer")
    args = ap.parse_args()

    os.chdir(ROOT)  # les artefacts sont rangés dans Projet/mlruns
    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", DEFAULT_URI))
    client = MlflowClient()
    cfg = yaml.safe_load(args.config.read_text(encoding="utf-8"))

    if args.reset:
        reset(client, cfg)

    print(f"MLflow : {mlflow.get_tracking_uri()}")
    print("Détection")
    log_detection(cfg["detection"], client)
    print("RAG")
    log_rag(cfg["rag"], client)


if __name__ == "__main__":
    main()
