from __future__ import annotations
"""
STT Engine Module — Speech-to-Text abstraction with Vosk backend.

Provides a protocol-based interface so the STT backend can be swapped
(e.g., Vosk → faster-whisper) without changing downstream code.
"""

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from src.config import STTConfig

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TranscriptionResult:
    """Result from STT engine."""
    text: str
    confidence: float = 0.0
    is_final: bool = False

    @property
    def is_empty(self) -> bool:
        return not self.text.strip()


class STTEngineError(Exception):
    """Raised when the STT engine encounters an error."""


@runtime_checkable
class STTEngine(Protocol):
    """Abstract interface for speech-to-text engines."""

    def load_model(self) -> None:
        """Load the STT model into memory."""
        ...

    def feed(self, audio_chunk: bytes) -> TranscriptionResult:
        """
        Feed an audio chunk and return partial/final transcription.

        Args:
            audio_chunk: Raw PCM audio bytes (16-bit, mono).

        Returns:
            TranscriptionResult with text and finality flag.
        """
        ...

    def reset(self) -> None:
        """Reset the recognizer state for a new utterance."""
        ...

    def finalize(self) -> TranscriptionResult:
        """Force-finalize any pending audio and return the result."""
        ...


class VoskSTT:
    """
    Vosk-based speech-to-text engine.

    Provides low-latency streaming transcription suitable for
    real-time voice command recognition.

    Args:
        config: STT configuration with model path and sample rate.
    """

    def __init__(self, config: STTConfig | None = None) -> None:
        self._config = config or STTConfig()
        self._model = None
        self._recognizer = None
        self._is_loaded = False

    def load_model(self) -> None:
        """Load the Vosk model from disk."""
        try:
            from vosk import Model, KaldiRecognizer, SetLogLevel
        except ImportError as e:
            raise STTEngineError(
                "Vosk is not installed. Run: pip install vosk"
            ) from e

        model_path = Path(self._config.model_path)
        if not model_path.exists():
            raise STTEngineError(
                f"Vosk model not found at '{model_path}'. "
                f"Download from https://alphacephei.com/vosk/models"
            )

        # Suppress Vosk's verbose logging
        SetLogLevel(-1)

        logger.info("Loading Vosk model from '%s'...", model_path)
        self._model = Model(str(model_path))
        self._recognizer = KaldiRecognizer(self._model, self._config.sample_rate)
        self._recognizer.SetWords(True)
        self._is_loaded = True
        logger.info("Vosk model loaded successfully")

    def feed(self, audio_chunk: bytes) -> TranscriptionResult:
        """
        Feed audio chunk to recognizer.

        Args:
            audio_chunk: Raw 16-bit PCM audio bytes.

        Returns:
            Partial or final transcription result.
        """
        if not self._is_loaded or self._recognizer is None:
            raise STTEngineError("Model not loaded. Call load_model() first.")

        is_final = self._recognizer.AcceptWaveform(audio_chunk)

        if is_final:
            result = json.loads(self._recognizer.Result())
            text = result.get("text", "").strip()
            confidence = self._extract_confidence(result)
            return TranscriptionResult(
                text=text,
                confidence=confidence,
                is_final=True,
            )
        else:
            partial = json.loads(self._recognizer.PartialResult())
            text = partial.get("partial", "").strip()
            return TranscriptionResult(
                text=text,
                confidence=0.0,
                is_final=False,
            )

    def reset(self) -> None:
        """Reset recognizer for a new utterance."""
        if self._recognizer is not None and self._model is not None:
            from vosk import KaldiRecognizer
            self._recognizer = KaldiRecognizer(
                self._model, self._config.sample_rate
            )
            self._recognizer.SetWords(True)

    def finalize(self) -> TranscriptionResult:
        """Force-finalize pending audio."""
        if not self._is_loaded or self._recognizer is None:
            raise STTEngineError("Model not loaded. Call load_model() first.")

        result = json.loads(self._recognizer.FinalResult())
        text = result.get("text", "").strip()
        confidence = self._extract_confidence(result)
        return TranscriptionResult(
            text=text,
            confidence=confidence,
            is_final=True,
        )

    @staticmethod
    def _extract_confidence(result: dict) -> float:
        """Extract average word confidence from Vosk result."""
        words = result.get("result", [])
        if not words:
            return 0.0
        confidences = [w.get("conf", 0.0) for w in words]
        return sum(confidences) / len(confidences)

    @property
    def is_loaded(self) -> bool:
        return self._is_loaded
