"""Télécharge le corpus de PDF du RAG depuis les sources officielles.

Les PDF ne sont pas versionnés dans Git : chacune les récupère avec ce script.
Licences vérifiées le 6 décembre 2026 (détail dans `docs/rag_corpus.md`).

Usage :
    python -m src.assistant.rag.download_corpus [--dest data/rag_pdfs] [--with-inrs]
"""

from __future__ import annotations

import argparse
import urllib.request
from pathlib import Path

USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"

CORPUS = [
    {
        "file": "directive_89-656-CEE_EPI_fr.pdf",
        "url": "https://eur-lex.europa.eu/legal-content/FR/TXT/PDF/?uri=CELEX:31989L0656",
        "licence": "Réutilisation autorisée avec mention de la source (décision 2011/833/UE)",
    },
    {
        "file": "HSE_L25_PPE_at_work_2022.pdf",
        "url": "https://www.hse.gov.uk/pubns/priced/l25.pdf",
        "licence": "Open Government Licence v3 (Crown copyright)",
    },
    {
        "file": "OSHA_3151_PPE_2023.pdf",
        "url": "https://www.osha.gov/sites/default/files/publications/OSHA3151.pdf",
        "licence": "Domaine public (mention dans le document)",
    },
]

# Droit d'auteur INRS : à n'utiliser qu'après accord écrit de l'INRS.
INRS_OPTIONAL = [
    {
        "file": "INRS_ED993_casques_de_protection.pdf",
        "url": "https://inrs.fr/dam/jcr:246a5203-ee25-4e84-8a66-42c1f76d0a79/ed993.pdf",
        "licence": "© INRS — reproduction soumise à autorisation",
    },
    {
        "file": "INRS_ED6546_vetements_de_protection.pdf",
        "url": "https://www.inrs.fr/dam/inrs/CataloguePapier/ED/TI-ED-6546.pdf",
        "licence": "© INRS — reproduction soumise à autorisation",
    },
]


def download(entry: dict, dest: Path) -> Path:
    out = dest / entry["file"]
    if out.exists():
        print(f"déjà présent : {out.name}")
        return out
    req = urllib.request.Request(entry["url"], headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = resp.read()
    if not data.startswith(b"%PDF"):
        raise RuntimeError(f"{entry['url']} n'a pas renvoyé un PDF")
    out.write_bytes(data)
    print(f"téléchargé : {out.name} ({len(data) // 1024} Ko) — {entry['licence']}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", type=Path, default=Path("data/rag_pdfs"))
    ap.add_argument("--with-inrs", action="store_true", help="seulement si l'INRS a donné son accord")
    args = ap.parse_args()

    args.dest.mkdir(parents=True, exist_ok=True)
    for entry in CORPUS + (INRS_OPTIONAL if args.with_inrs else []):
        download(entry, args.dest)


if __name__ == "__main__":
    main()
