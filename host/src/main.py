from __future__ import annotations
"""
Main Pipeline Orchestrator — Voice → STT → LLM → UART → LED.

This is the entry point that wires all modules together into a
continuous voice command processing pipeline.
"""

import logging
import signal
import sys
import time
from typing import Optional

from src.config import config, AppConfig
from src.stt.audio_capture import AudioCapture, AudioCaptureError
from src.stt.engine import VoskSTT, STTEngineError, TranscriptionResult
from src.llm.client import OllamaClient, OllamaClientError
from src.llm.intent_parser import IntentParser
from src.llm.schemas import DeviceCommand
from src.serial_comm.protocol import CommandSerializer, SerializationError
from src.serial_comm.transport import SerialTransport, TransportError, SendResult

logger = logging.getLogger(__name__)


class Pipeline:
    """
    End-to-end voice command processing pipeline.

    Orchestrates: Microphone → STT → LLM Intent → Binary Frame → UART TX

    Args:
        app_config: Application configuration (uses global singleton by default).
    """

    def __init__(self, app_config: AppConfig | None = None) -> None:
        self._config = app_config or config
        self._running = False

        # Initialize components (lazy — connected in start())
        self._audio: Optional[AudioCapture] = None
        self._stt: Optional[VoskSTT] = None
        self._llm_client: Optional[OllamaClient] = None
        self._intent_parser: Optional[IntentParser] = None
        self._serializer = CommandSerializer()
        self._transport: Optional[SerialTransport] = None

        # Metrics
        self._commands_sent = 0
        self._commands_failed = 0
        self._nops_skipped = 0

    def start(self) -> None:
        """
        Initialize all components and begin processing.

        Raises:
            STTEngineError: If Vosk model cannot be loaded.
            OllamaClientError: If Ollama server is unreachable.
            TransportError: If serial port cannot be opened.
        """
        logger.info("=" * 60)
        logger.info("  Bhavana Voice Controller — Starting Pipeline")
        logger.info("=" * 60)

        # 1. Load STT engine
        logger.info("[1/4] Loading STT engine...")
        self._stt = VoskSTT(self._config.stt)
        self._stt.load_model()

        # 2. Connect to Ollama
        logger.info("[2/4] Connecting to Ollama (%s)...", self._config.llm.model)
        self._llm_client = OllamaClient(self._config.llm)
        if not self._llm_client.is_available():
            raise OllamaClientError(
                f"Ollama server not reachable at {self._config.llm.base_url}. "
                f"Start it with: ollama serve"
            )
        self._intent_parser = IntentParser(self._llm_client, self._config.llm)

        # 3. Connect serial port
        logger.info("[3/4] Opening serial port %s...", self._config.serial.port)
        self._transport = SerialTransport(self._config.serial)
        self._transport.connect()

        # 4. Open microphone
        logger.info("[4/4] Opening microphone...")
        self._audio = AudioCapture(self._config.stt)
        self._audio.start()

        self._running = True
        logger.info("Pipeline ready — speak a command!")
        logger.info("-" * 60)

    def run(self) -> None:
        """
        Main processing loop. Blocks until interrupted.

        Listens for speech, transcribes, extracts intent,
        serializes, and transmits via UART.
        """
        if not self._running:
            self.start()

        # Accumulate speech chunks for silence-based utterance detection
        silence_chunks = 0
        max_silence_chunks = int(
            self._config.stt.silence_duration_s
            / (self._config.stt.chunk_size / self._config.stt.sample_width
               / self._config.stt.sample_rate)
        )

        try:
            for chunk in self._audio.stream():
                if not self._running:
                    break

                # VAD gate — skip silence
                if not self._audio.is_speech(chunk):
                    silence_chunks += 1
                    if silence_chunks >= max_silence_chunks:
                        # Long silence — finalize any pending speech
                        result = self._stt.finalize()
                        if not result.is_empty:
                            self._process_transcription(result)
                        self._stt.reset()
                        silence_chunks = 0
                    continue

                silence_chunks = 0

                # Feed audio to STT
                result = self._stt.feed(chunk)

                if result.is_final and not result.is_empty:
                    self._process_transcription(result)

        except KeyboardInterrupt:
            logger.info("Interrupted by user")
        finally:
            self.stop()

    def _process_transcription(self, result: TranscriptionResult) -> None:
        """Process a finalized transcription through the pipeline."""
        logger.info("━" * 50)
        logger.info("🎤 Heard: \"%s\" (confidence: %.2f)", result.text, result.confidence)

        # LLM intent extraction
        try:
            command = self._intent_parser.parse(result.text)
        except Exception as e:
            logger.error("Intent parsing failed: %s", e)
            self._commands_failed += 1
            return

        if command.is_nop:
            logger.info("⏭️  NOP — no actionable command detected")
            self._nops_skipped += 1
            return

        logger.info(
            "🧠 Intent: %s %s (pin %d)",
            command.action.value,
            command.device.value,
            command.pin,
        )

        # Serialize to binary frame
        try:
            frame = self._serializer.serialize(command)
        except SerializationError as e:
            logger.error("Serialization failed: %s", e)
            self._commands_failed += 1
            return

        # Transmit via UART
        try:
            result = self._transport.send_command(frame, expect_ack=True)
            if result.success:
                logger.info(
                    "✅ Command sent successfully (%.1f ms, %d attempt(s))",
                    result.latency_ms,
                    result.attempts,
                )
                self._commands_sent += 1
            else:
                logger.warning("❌ Command failed: %s", result.error)
                self._commands_failed += 1
        except TransportError as e:
            logger.error("Transport error: %s", e)
            self._commands_failed += 1

    def stop(self) -> None:
        """Shut down all components gracefully."""
        self._running = False
        logger.info("-" * 60)
        logger.info("Shutting down pipeline...")

        if self._audio is not None:
            self._audio.stop()
        if self._transport is not None:
            self._transport.disconnect()
        if self._llm_client is not None:
            self._llm_client.close()

        logger.info(
            "Stats: %d sent, %d failed, %d NOPs skipped",
            self._commands_sent,
            self._commands_failed,
            self._nops_skipped,
        )
        logger.info("Pipeline stopped.")


def main() -> None:
    """CLI entry point."""
    # Configure logging
    logging.basicConfig(
        level=getattr(logging, config.log_level, logging.INFO),
        format="%(asctime)s [%(levelname)-7s] %(name)-25s │ %(message)s",
        datefmt="%H:%M:%S",
    )

    pipeline = Pipeline()

    # Handle graceful shutdown on Ctrl+C
    def signal_handler(sig, frame):
        logger.info("Signal %s received — stopping...", sig)
        pipeline.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    try:
        pipeline.run()
    except (STTEngineError, OllamaClientError, TransportError) as e:
        logger.error("Fatal startup error: %s", e)
        sys.exit(1)
    except Exception as e:
        logger.exception("Unexpected error: %s", e)
        sys.exit(1)


if __name__ == "__main__":
    main()
