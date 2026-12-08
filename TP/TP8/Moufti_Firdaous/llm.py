"""Transforme le message d'un technicien en incident vérifié.

Usage : python -m maintai.llm "la presse 3 chauffe, 85 °C, et vibre fort"
"""

import json
import sys
from collections.abc import Callable
from typing import Literal

import httpx
from pydantic import BaseModel, Field, ValidationError

from maintai.config import get_settings


LLM = Callable[[str], str]


class Incident(BaseModel):
    """Décrit un incident de maintenance extrait d'un message."""

    machine: str
    symptome: Literal["surchauffe", "vibration", "bruit", "fuite", "arret", "autre"]
    urgence: int = Field(ge=1, le=3)
    temperature_c: float | None = Field(default=None, ge=-20, le=150)


def ollama(consigne: str, schema: dict | None = None) -> str:
    """Envoie une consigne à Ollama et renvoie le texte de sa réponse."""
    settings = get_settings()
    corps = {
        "model": settings.llm_model,
        "stream": False,
        "options": {"temperature": 0},
        "messages": [{"role": "user", "content": consigne}],
    }
    if schema is not None:
        corps["format"] = schema

    reponse = httpx.post(f"{settings.llm_url}/api/chat", json=corps, timeout=120)
    reponse.raise_for_status()
    return reponse.json()["message"]["content"]


def ollama_incident(consigne: str) -> str:
    """Appelle Ollama en imposant le schéma JSON de la classe Incident."""
    return ollama(consigne, schema=Incident.model_json_schema())


def extraire_incident(message: str, llm: LLM) -> Incident:
    """Extrait un incident et demande une seule correction en cas de réponse invalide."""
    consigne = (
        "Extrais l'incident de ce message de technicien. Réponds uniquement en JSON "
        f"avec les champs machine, symptome, urgence (1 à 3), temperature_c.\n\n{message}"
    )

    brut = llm(consigne)
    try:
        return Incident.model_validate_json(brut)
    except ValidationError as erreur:
        detail = erreur.errors()[0]["msg"]
        consigne += f"\n\nRéponse invalide : {detail}"

    brut = llm(consigne)
    try:
        return Incident.model_validate_json(brut)
    except ValidationError as erreur:
        raise ValueError("Le LLM n'a pas produit de JSON valide") from erreur


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print('Usage : python -m maintai.llm "message du technicien"')
        return 2

    incident = extraire_incident(" ".join(argv), ollama_incident)
    print(json.dumps(incident.model_dump(), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())