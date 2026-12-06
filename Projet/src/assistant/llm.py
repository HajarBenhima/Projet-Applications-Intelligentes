"""Interface LLM commune aux deux assistants (contrat C7).

Le reste du code dépend uniquement de `LLM.generate(prompt) -> str`.
Pendant le développement, on utilise `FakeLLM` ; le vrai fournisseur
sera branché après le checkpoint du mercredi 9 via `get_llm()`.

Règle du CDC : aucune image n'est jamais envoyée au LLM, et le LLM ne
décide jamais de la conformité.
"""

from __future__ import annotations

import os
from typing import Protocol


class LLM(Protocol):
    def generate(self, prompt: str) -> str:
        """Renvoie la réponse texte du modèle pour un prompt texte."""
        ...


class FakeLLM:
    """LLM factice et déterministe pour le développement et les tests.

    Il renvoie un texte modèle qui reprend le début du prompt, ce qui suffit
    pour construire et tester les pages et les API sans clé ni réseau.
    """

    def __init__(self, reply: str | None = None) -> None:
        self.reply = reply
        self.calls: list[str] = []

    def generate(self, prompt: str) -> str:
        self.calls.append(prompt)
        if self.reply is not None:
            return self.reply
        preview = " ".join(prompt.split())[:120]
        return f"[FakeLLM] Réponse fictive au prompt : « {preview} »"


def get_llm() -> LLM:
    """Retourne le LLM configuré par la variable d'environnement `SAFETY_LLM`.

    - `fake` (défaut) : FakeLLM
    - autre valeur : à brancher une fois le LLM choisi (checkpoint du 9).
    """
    provider = os.getenv("SAFETY_LLM", "fake").lower()
    if provider == "fake":
        return FakeLLM()
    raise NotImplementedError(
        f"Fournisseur LLM '{provider}' pas encore branché : utiliser SAFETY_LLM=fake."
    )
