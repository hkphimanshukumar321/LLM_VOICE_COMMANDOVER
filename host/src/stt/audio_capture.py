from __future__ import annotations
"""
Audio Capture Module — Microphone PCM stream via PyAudio.

Provides a thread-safe, callback-based audio capture with a simple
energy-threshold Voice Activity Detection (VAD) gate to avoid
sending silence to downstream consumers.
"""

import logging
import queue
import struct
import threading
from typing import Generator

import pyaudio

from src.config import STTConfig

logger = logging.getLogger(__name__)


class AudioCaptureError(Exception):
    """Raised when microphone capture fails."""


class AudioCapture:
    """
    Captures PCM audio from the default microphone.

    Uses PyAudio's callback API to push audio chunks into a thread-safe
    queue. Consumers pull chunks via the `stream()` generator.

    Args:
        config: STT configuration with sample rate, chunk size, etc.
    """

    def __init__(self, config: STTConfig | None = None) -> None:
        self._config = config or STTConfig()
        self._audio: pyaudio.PyAudio | None = None
        self._stream: pyaudio.Stream | None = None
        self._queue: queue.Queue[bytes] = queue.Queue(maxsize=100)
        self._running = threading.Event()
        self._lock = threading.Lock()

    def _audio_callback(
        self,
        in_data: bytes | None,
        frame_count: int,
        time_info: dict,
        status: int,
    ) -> tuple[None, int]:
        """PyAudio callback — pushes audio chunks to the queue."""
        if in_data and self._running.is_set():
            try:
                self._queue.put_nowait(in_data)
            except queue.Full:
                logger.warning("Audio queue full — dropping chunk")
        return (None, pyaudio.paContinue)

    def start(self) -> None:
        """Open the microphone stream."""
        with self._lock:
            if self._running.is_set():
                logger.warning("Audio capture already running")
                return

            try:
                self._audio = pyaudio.PyAudio()
                self._stream = self._audio.open(
                    format=pyaudio.paInt16,
                    channels=self._config.channels,
                    rate=self._config.sample_rate,
                    input=True,
                    frames_per_buffer=self._config.chunk_size // self._config.sample_width,
                    stream_callback=self._audio_callback,
                )
                self._running.set()
                logger.info(
                    "Microphone started: %d Hz, %d-ch, chunk=%d bytes",
                    self._config.sample_rate,
                    self._config.channels,
                    self._config.chunk_size,
                )
            except Exception as e:
                self._cleanup()
                raise AudioCaptureError(f"Failed to open microphone: {e}") from e

    def stop(self) -> None:
        """Stop the microphone stream and release resources."""
        with self._lock:
            self._running.clear()
            self._cleanup()
            logger.info("Microphone stopped")

    def _cleanup(self) -> None:
        """Release PyAudio resources."""
        if self._stream is not None:
            try:
                if self._stream.is_active():
                    self._stream.stop_stream()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

        if self._audio is not None:
            try:
                self._audio.terminate()
            except Exception:
                pass
            self._audio = None

        # Drain the queue
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break

    def stream(self, timeout_s: float = 0.5) -> Generator[bytes, None, None]:
        """
        Yield audio chunks from the microphone.

        Args:
            timeout_s: Max seconds to wait for each chunk before yielding nothing.

        Yields:
            Raw PCM audio bytes (16-bit, mono, 16kHz).
        """
        while self._running.is_set():
            try:
                chunk = self._queue.get(timeout=timeout_s)
                yield chunk
            except queue.Empty:
                continue

    @staticmethod
    def compute_energy(chunk: bytes) -> float:
        """
        Compute RMS energy of a PCM audio chunk for VAD.

        Args:
            chunk: Raw 16-bit PCM audio bytes.

        Returns:
            RMS energy as a float.
        """
        if not chunk or len(chunk) < 2:
            return 0.0

        n_samples = len(chunk) // 2
        samples = struct.unpack(f"<{n_samples}h", chunk[:n_samples * 2])
        sum_sq = sum(s * s for s in samples)
        return (sum_sq / n_samples) ** 0.5

    def is_speech(self, chunk: bytes) -> bool:
        """
        Simple energy-threshold VAD.

        Args:
            chunk: Raw PCM audio bytes.

        Returns:
            True if the chunk likely contains speech.
        """
        return self.compute_energy(chunk) > self._config.silence_threshold

    @property
    def is_running(self) -> bool:
        """Whether the capture stream is active."""
        return self._running.is_set()

    def __enter__(self) -> "AudioCapture":
        self.start()
        return self

    def __exit__(self, *args) -> None:
        self.stop()
