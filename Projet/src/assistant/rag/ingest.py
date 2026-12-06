"""RAG — extraction des PDF (PyMuPDF) et découpage en passages.

Chaque passage garde le nom du document et le numéro de page, pour que
les réponses puissent citer leurs sources (contrat C5).

Usage :
    python -m src.assistant.rag.ingest data/rag_pdfs --out data/rag_chunks.jsonl
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import fitz  # PyMuPDF

CHUNK_SIZE = 800      # caractères par passage
CHUNK_OVERLAP = 150   # chevauchement entre deux passages successifs
MIN_CHUNK_CHARS = 80  # on ignore les fragments trop courts (en-têtes, numéros)


@dataclass
class Chunk:
    chunk_id: str
    document: str
    page: int  # numéro de page humain (commence à 1)
    text: str


def clean_text(text: str) -> str:
    text = text.replace("­", "")              # tirets conditionnels
    text = re.sub(r"-\n(\w)", r"\1", text)         # mots coupés en fin de ligne
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{2,}", "\n\n", text)
    text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)   # retours à la ligne internes
    return text.strip()


def extract_pages(pdf_path: Path) -> list[tuple[int, str]]:
    """Retourne [(numéro de page, texte nettoyé)] pour les pages non vides."""
    pages = []
    with fitz.open(pdf_path) as doc:
        for i, page in enumerate(doc, start=1):
            text = clean_text(page.get_text("text"))
            if text:
                pages.append((i, text))
    return pages


def split_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Découpe en passages d'environ `size` caractères, en coupant de préférence
    à la fin d'une phrase, avec un chevauchement de `overlap` caractères."""
    if overlap >= size:
        raise ValueError("overlap doit être plus petit que size")
    chunks, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            cut = max(text.rfind(". ", start, end), text.rfind("\n", start, end))
            if cut > start + size // 2:
                end = cut + 1
        piece = text[start:end].strip()
        # un fragment court est ignoré, sauf s'il est le seul contenu de la page
        if len(piece) >= MIN_CHUNK_CHARS or (piece and not chunks and end >= len(text)):
            chunks.append(piece)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks


def chunk_pdf(pdf_path: Path) -> list[Chunk]:
    """Découpe page par page : un passage n'est jamais à cheval sur deux pages,
    donc la citation (document, page) reste exacte."""
    out = []
    for page_no, text in extract_pages(pdf_path):
        for j, piece in enumerate(split_text(text)):
            out.append(Chunk(f"{pdf_path.stem}-p{page_no}-{j}", pdf_path.name, page_no, piece))
    return out


def ingest_folder(folder: Path) -> list[Chunk]:
    chunks = []
    for pdf in sorted(folder.glob("*.pdf")):
        chunks.extend(chunk_pdf(pdf))
    return chunks


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("folder", type=Path)
    ap.add_argument("--out", type=Path, default=Path("data/rag_chunks.jsonl"))
    args = ap.parse_args()

    chunks = ingest_folder(args.folder)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(asdict(c), ensure_ascii=False) + "\n")
    docs = {c.document for c in chunks}
    print(f"{len(chunks)} passages extraits de {len(docs)} PDF → {args.out}")


if __name__ == "__main__":
    main()
