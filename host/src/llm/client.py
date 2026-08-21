from __future__ import annotations
"""
Ollama HTTP Client — Communicates with the local Ollama LLM server.

Handles connection, retry logic, and raw text generation.
This is the low-level transport; prompt assembly happens in intent_parser.
"""

import logging
import time
from dataclasses import dataclass

import httpx

from src.config import LLMConfig

logger = logging.getLogger(__name__)


class OllamaClientError(Exception):
    """Raised when Ollama communication fails."""


@dataclass
class GenerateResponse:
    """Raw response from Ollama /api/generate."""
    text: str
    model: str
    total_duration_ns: int = 0
    eval_count: int = 0

    @property
    def latency_ms(self) -> float:
        """Response latency in milliseconds."""
        return self.total_duration_ns / 1_000_000


class OllamaClient:
    """
    HTTP client for the Ollama REST API.

    Sends generation requests to a locally running Ollama instance
    with retry logic and timeout handling.

    Args:
        config: LLM configuration with base URL, model name, etc.
    """

    def __init__(self, config: LLMConfig | None = None) -> None:
        self._config = config or LLMConfig()
        self._client = httpx.Client(
            base_url=self._config.base_url,
            timeout=httpx.Timeout(self._config.timeout_s),
        )

    def is_available(self) -> bool:
        """Check if the Ollama server is reachable."""
        try:
            resp = self._client.get("/api/tags")
            return resp.status_code == 200
        except (httpx.ConnectError, httpx.TimeoutException):
            return False

    def generate(self, prompt: str, system: str = "") -> GenerateResponse:
        """
        Send a generation request to Ollama.

        Args:
            prompt: The user message / transcription text.
            system: The system prompt for intent extraction.

        Returns:
            GenerateResponse with the LLM's text output.

        Raises:
            OllamaClientError: After all retries exhausted.
        """
        payload = {
            "model": self._config.model,
            "prompt": prompt,
            "system": system,
            "stream": False,
            "options": {
                "temperature": self._config.temperature,
            },
        }

        last_error: Exception | None = None

        for attempt in range(1, self._config.max_retries + 1):
            try:
                logger.debug(
                    "Ollama request (attempt %d/%d): model=%s",
                    attempt,
                    self._config.max_retries,
                    self._config.model,
                )
                resp = self._client.post("/api/generate", json=payload)
                resp.raise_for_status()
                data = resp.json()

                result = GenerateResponse(
                    text=data.get("response", ""),
                    model=data.get("model", self._config.model),
                    total_duration_ns=data.get("total_duration", 0),
                    eval_count=data.get("eval_count", 0),
                )
                logger.info(
                    "Ollama responded in %.1f ms (%d tokens)",
                    result.latency_ms,
                    result.eval_count,
                )
                return result

            except httpx.TimeoutException as e:
                last_error = e
                logger.warning(
                    "Ollama timeout (attempt %d/%d)",
                    attempt,
                    self._config.max_retries,
                )
            except httpx.HTTPStatusError as e:
                last_error = e
                logger.error(
                    "Ollama HTTP %d: %s",
                    e.response.status_code,
                    e.response.text[:200],
                )
            except httpx.ConnectError as e:
                last_error = e
                logger.error("Cannot connect to Ollama at %s", self._config.base_url)

            if attempt < self._config.max_retries:
                wait = self._config.retry_backoff_s * (2 ** (attempt - 1))
                logger.info("Retrying in %.1f s...", wait)
                time.sleep(wait)

        raise OllamaClientError(
            f"Ollama request failed after {self._config.max_retries} attempts: {last_error}"
        )

    def close(self) -> None:
        """Close the HTTP client."""
        self._client.close()

    def __enter__(self) -> "OllamaClient":
        return self

    def __exit__(self, *args) -> None:
        self.close()
