"""Reproduit toute la chaîne de la piste Hajar, du téléchargement à l'évaluation.

Étapes (dans l'ordre) :
    data       télécharge Construction-PPE, l'audite, harmonise les classes et crée le split
    baseline   évalue la baseline publique sur le test
    train      entraîne localement (facultatif : l'entraînement normal se fait sur Colab)
    finetuned  évalue models/ppe_best.pt sur le test (ignorée si le fichier n'existe pas)
    rag        télécharge le corpus, extrait les passages, construit l'index, évalue le RAG

Usage (depuis Projet/) :
    python -m training.reproduce                      # data, baseline, finetuned, rag
    python -m training.reproduce --steps data,rag
    python -m training.reproduce --steps train --epochs 60 --device cpu
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

DATASET_URL = "https://github.com/ultralytics/assets/releases/download/v0.0.0/construction-ppe.zip"
RAW = Path("data/raw")
RAW_DATASET = RAW / "construction-ppe"
PROCESSED = Path("data/processed/safety-ppe")
WEIGHTS = Path("models/ppe_best.pt")
DEFAULT_STEPS = ["data", "baseline", "finetuned", "rag"]
ALL_STEPS = ["data", "baseline", "train", "finetuned", "rag"]


def run(*args: str) -> None:
    print("→", " ".join(args), flush=True)
    subprocess.run([sys.executable, *args], check=True)


def step_data() -> None:
    if not RAW_DATASET.exists():
        RAW.mkdir(parents=True, exist_ok=True)
        archive = RAW / "construction-ppe.zip"
        print(f"→ téléchargement de {DATASET_URL} (≈ 650 Mo)", flush=True)
        urllib.request.urlretrieve(DATASET_URL, archive)
        with zipfile.ZipFile(archive) as z:
            z.extractall(RAW)
    run("training/audit_dataset.py", str(RAW_DATASET), "--yaml", str(RAW_DATASET / "data.yaml"),
        "--out", "evaluation/audit_construction_ppe.json")
    run("training/prepare_dataset.py", str(RAW_DATASET), str(PROCESSED))


def step_baseline() -> None:
    run("evaluation/eval_detection.py", "baseline", "--split", "test")


def step_train(epochs: int, device: str, model: str) -> None:
    from ultralytics import YOLO

    project = Path("runs").resolve()
    name = f"local_{Path(model).stem}_e{epochs}"
    YOLO(model).train(data=str(PROCESSED / "data.yaml"), epochs=epochs, imgsz=640, batch=8, seed=42,
                      cos_lr=True, patience=15, device=device, project=str(project), name=name, exist_ok=True)
    best = project / name / "weights" / "best.pt"
    WEIGHTS.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(best, WEIGHTS)
    print(f"→ poids copiés dans {WEIGHTS}")


def step_finetuned() -> None:
    if not WEIGHTS.exists():
        print(f"→ {WEIGHTS} absent : évaluation du modèle fine-tuné ignorée")
        return
    run("evaluation/eval_detection.py", "finetuned", "--weights", str(WEIGHTS), "--split", "test")


def step_rag() -> None:
    run("-m", "src.assistant.rag.download_corpus")
    run("-m", "src.assistant.rag.ingest", "data/rag_pdfs", "--out", "data/rag_chunks.jsonl")
    run("-m", "src.assistant.rag.index", "data/rag_chunks.jsonl")
    run("evaluation/eval_rag.py")


def main() -> None:
    ap = argparse.ArgumentParser(description="Reproduit la chaîne données → modèle → évaluation → RAG.")
    ap.add_argument("--steps", default=",".join(DEFAULT_STEPS), help=f"parmi {','.join(ALL_STEPS)}")
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--model", default="models/yolo11n.pt")
    args = ap.parse_args()

    steps = [s.strip() for s in args.steps.split(",") if s.strip()]
    unknown = set(steps) - set(ALL_STEPS)
    if unknown:
        ap.error(f"étapes inconnues : {', '.join(sorted(unknown))}")

    for s in sorted(steps, key=ALL_STEPS.index):
        print(f"\n===== {s} =====", flush=True)
        if s == "train":
            step_train(args.epochs, args.device, args.model)
        else:
            {"data": step_data, "baseline": step_baseline, "finetuned": step_finetuned, "rag": step_rag}[s]()
    print("\n✅ terminé — résultats dans evaluation/ et evaluation/results/")


if __name__ == "__main__":
    main()
