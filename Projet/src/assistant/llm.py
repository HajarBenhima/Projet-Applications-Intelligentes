"""Interface LLM commune aux deux assistants (contrat C7).

Le reste du code dépend uniquement de `LLM.generate(prompt) -> str`.
Le fournisseur est choisi par la variable d'environnement `SAFETY_LLM` :

- `fake` (défaut) : `FakeLLM`, déterministe, pour le développement et les tests ;
- `ollama` : modèle local servi par Ollama (aucune clé, aucune donnée ne sort de la machine).

Si le modèle local ne répond pas, `generate` lève `LLMUnavailable` : chaque assistant
décide alors de son mode de secours (le RAG renvoie les passages trouvés).

Règle du CDC : aucune image n'est jamais envoyée au LLM, et le LLM ne
décide jamais de la conformité.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Protocol

OLLAMA_HOST = os.getenv("SAFETY_OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("SAFETY_OLLAMA_MODEL", "qwen3.5:4b")
# Sur CPU, une réponse de quelques phrases prend ~40 s avec qwen3.5:4b.
OLLAMA_TIMEOUT = float(os.getenv("SAFETY_OLLAMA_TIMEOUT", "120"))
MAX_TOKENS = int(os.getenv("SAFETY_LLM_MAX_TOKENS", "300"))


class LLMUnavailable(RuntimeError):
    """Le LLM n'a pas pu répondre (serveur arrêté, modèle absent, délai dépassé)."""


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


class OllamaLLM:
    """Modèle local servi par Ollama (API HTTP `/api/chat`, sans streaming).

    Température 0 pour des réponses reproductibles ; le mode « réflexion » des
    modèles qui en ont un est désactivé (trop lent sur CPU).
    """

    def __init__(
        self,
        model: str = OLLAMA_MODEL,
        host: str = OLLAMA_HOST,
        timeout: float = OLLAMA_TIMEOUT,
        max_tokens: int = MAX_TOKENS,
    ) -> None:
        self.model = model
        self.host = host.rstrip("/")
        self.timeout = timeout
        self.max_tokens = max_tokens

    def _post(self, path: str, body: dict, timeout: float) -> dict:
        request = urllib.request.Request(
            self.host + path,
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as e:
            raise LLMUnavailable(f"Ollama a répondu {e.code} pour le modèle '{self.model}'") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise LLMUnavailable(f"Ollama injoignable sur {self.host} : {e}") from e

    def generate(self, prompt: str) -> str:
        body = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "think": False,
            "keep_alive": "30m",
            "options": {"temperature": 0, "num_predict": self.max_tokens},
        }
        data = self._post("/api/chat", body, self.timeout)
        try:
            return data["message"]["content"]
        except (KeyError, TypeError) as e:
            raise LLMUnavailable("Réponse d'Ollama illisible") from e

    def warmup(self) -> None:
        """Charge le modèle en mémoire (sinon la première question attend le chargement)."""
        self._post("/api/generate", {"model": self.model, "keep_alive": "30m"}, self.timeout)


def get_llm() -> LLM:
    """Retourne le LLM configuré par la variable d'environnement `SAFETY_LLM` (`fake` ou `ollama`)."""
    provider = os.getenv("SAFETY_LLM", "fake").lower()
    if provider == "fake":
        return FakeLLM()
    if provider == "ollama":
        return OllamaLLM()
    raise ValueError(f"Fournisseur LLM inconnu : '{provider}' (valeurs possibles : fake, ollama).")
