"""
Bhavana Voice Controller — Central Configuration

All tunable parameters for STT, LLM, Serial, and GPIO pin mappings
are centralized here. Override via environment variables where noted.
"""

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class STTConfig:
    """Speech-to-Text engine configuration."""
    model_path: str = os.getenv(
        "BHAVANA_VOSK_MODEL",
        "models/vosk-model-en-us-0.22-lgraph"
    )
    sample_rate: int = 16000
    chunk_size: int = 4096          # bytes per audio chunk (~128ms at 16kHz mono 16-bit)
    channels: int = 1
    sample_width: int = 2           # 16-bit = 2 bytes
    silence_threshold: float = 300.0  # Energy threshold for VAD gate
    silence_duration_s: float = 1.5   # Seconds of silence to finalize utterance


@dataclass(frozen=True)
class LLMConfig:
    """Ollama LLM configuration."""
    base_url: str = os.getenv("BHAVANA_OLLAMA_URL", "http://localhost:11434")
    model: str = os.getenv("BHAVANA_LLM_MODEL", "phi4-mini")
    temperature: float = 0.0        # Deterministic output for intent extraction
    timeout_s: float = 10.0
    max_retries: int = 3
    retry_backoff_s: float = 1.0


@dataclass(frozen=True)
class SerialConfig:
    """UART serial port configuration."""
    port: str = os.getenv("BHAVANA_SERIAL_PORT", "COM3")
    baudrate: int = int(os.getenv("BHAVANA_BAUD_RATE", "115200"))
    timeout_s: float = 2.0
    write_timeout_s: float = 2.0
    max_retries: int = 3
    ack_timeout_s: float = 2.0


@dataclass(frozen=True)
class ProtocolConfig:
    """Binary UART protocol constants."""
    SOF: int = 0xAA
    EOF: int = 0x55
    ESCAPE: int = 0x7D
    ESCAPE_XOR: int = 0x20
    MAX_PAYLOAD_LEN: int = 252

    # Command opcodes
    CMD_SET_PIN_HIGH: int = 0x01
    CMD_SET_PIN_LOW: int = 0x02
    CMD_TOGGLE_PIN: int = 0x03
    CMD_READ_PIN: int = 0x04
    CMD_BLINK: int = 0x05
    CMD_ACK: int = 0x06
    CMD_NACK: int = 0x07
    CMD_NOP: int = 0xFF

    # Error codes (in NACK payload)
    ERR_CRC_MISMATCH: int = 0x01
    ERR_INVALID_PIN: int = 0x02
    ERR_INVALID_CMD: int = 0x03
    ERR_PAYLOAD_TOO_LONG: int = 0x04


@dataclass(frozen=True)
class PinMapping:
    """Default GPIO pin assignments for devices."""
    LED: int = 13
    RELAY: int = 12
    BUZZER: int = 11
    MOTOR: int = 10

    def get_pin(self, device_name: str) -> int:
        """Resolve device name to pin number."""
        mapping = {
            "LED": self.LED,
            "RELAY": self.RELAY,
            "BUZZER": self.BUZZER,
            "MOTOR": self.MOTOR,
        }
        return mapping.get(device_name.upper(), 0)


@dataclass(frozen=True)
class AppConfig:
    """Top-level application configuration."""
    stt: STTConfig = field(default_factory=STTConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    serial: SerialConfig = field(default_factory=SerialConfig)
    protocol: ProtocolConfig = field(default_factory=ProtocolConfig)
    pins: PinMapping = field(default_factory=PinMapping)
    log_level: str = os.getenv("BHAVANA_LOG_LEVEL", "INFO")


# Singleton config instance
config = AppConfig()
