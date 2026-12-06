"""RAG — embeddings Sentence Transformers et index ChromaDB.

Les passages produits par `ingest.py` sont encodés avec un modèle multilingue
(le corpus mélange français et anglais) et stockés dans une collection ChromaDB
persistante, avec leur document et leur page en métadonnées.

Usage :
    python -m src.assistant.rag.index data/rag_chunks.jsonl [--db data/chroma]
"""

from __future__ import annotations

import argparse
import json
import os
from functools import lru_cache
from pathlib import Path

EMBEDDING_MODEL = os.getenv("SAFETY_EMBEDDING_MODEL", "paraphrase-multilingual-mpnet-base-v2")
DB_PATH = Path(os.getenv("SAFETY_CHROMA_PATH", "data/chroma"))
COLLECTION = "safety_docs"
BATCH_SIZE = 64


@lru_cache(maxsize=2)
def get_embedder(model_name: str = EMBEDDING_MODEL):
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(model_name)


def embed(texts: list[str], model_name: str = EMBEDDING_MODEL) -> list[list[float]]:
    vectors = get_embedder(model_name).encode(
        texts, batch_size=BATCH_SIZE, normalize_embeddings=True, show_progress_bar=False
    )
    return vectors.tolist()


def get_collection(db_path: Path = DB_PATH, create: bool = False):
    import chromadb

    client = chromadb.PersistentClient(path=str(db_path))
    if create:
        return client.get_or_create_collection(
            COLLECTION, metadata={"hnsw:space": "cosine", "embedding_model": EMBEDDING_MODEL}
        )
    return client.get_collection(COLLECTION)


def build_index(chunks_path: Path, db_path: Path = DB_PATH, model_name: str = EMBEDDING_MODEL) -> int:
    """(Re)construit entièrement la collection à partir du fichier de passages."""
    import chromadb

    rows = [json.loads(line) for line in chunks_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    client = chromadb.PersistentClient(path=str(db_path))
    if COLLECTION in [c.name for c in client.list_collections()]:
        client.delete_collection(COLLECTION)
    collection = client.create_collection(
        COLLECTION, metadata={"hnsw:space": "cosine", "embedding_model": model_name}
    )
    for start in range(0, len(rows), BATCH_SIZE):
        batch = rows[start : start + BATCH_SIZE]
        collection.add(
            ids=[r["chunk_id"] for r in batch],
            documents=[r["text"] for r in batch],
            embeddings=embed([r["text"] for r in batch], model_name),
            metadatas=[{"document": r["document"], "page": r["page"]} for r in batch],
        )
    return collection.count()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("chunks", type=Path)
    ap.add_argument("--db", type=Path, default=DB_PATH)
    args = ap.parse_args()
    n = build_index(args.chunks, args.db)
    print(f"{n} passages indexés dans {args.db} (collection '{COLLECTION}', modèle {EMBEDDING_MODEL})")


if __name__ == "__main__":
    main()
