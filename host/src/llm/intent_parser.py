from __future__ import annotations
"""
Intent Parser — Converts natural language transcriptions to structured commands.

Assembles the system + user prompt, calls Ollama, extracts JSON from
the response, and validates it against the Pydantic DeviceCommand schema.
Falls back to NOP on unrecoverable parse errors.
"""

import json
import logging
import re
from typing import Optional

from src.config import LLMConfig
from src.llm.client import OllamaClient, OllamaClientError
from src.llm.schemas import DeviceCommand, Action, Device, DEFAULT_PIN_MAP

logger = logging.getLogger(__name__)

# System prompt for intent extraction — kept as a module constant
# so it can be tested and tuned independently.
SYSTEM_PROMPT = """You are a voice-command interpreter for an embedded device controller.
Extract the user's intent from their spoken command and return a JSON object.

Valid actions: "SET_PIN_HIGH", "SET_PIN_LOW", "TOGGLE_PIN", "READ_PIN", "BLINK", "NOP"
Valid devices: "LED", "RELAY", "BUZZER", "MOTOR"
Pin mapping: LED=13, RELAY=12, BUZZER=11, MOTOR=10

Respond ONLY with valid JSON. No explanation. No markdown. Schema:
{
  "action": "<ACTION>",
  "device": "<DEVICE>",
  "pin": <PIN_NUMBER>,
  "parameters": { "duration_ms": <optional_int>, "frequency_hz": <optional_int> }
}

If the command is ambiguous or unrecognized, return:
{"action": "NOP", "device": "UNKNOWN", "pin": 0, "parameters": {}}"""


class IntentParserError(Exception):
    """Raised when intent parsing fails irrecoverably."""


class IntentParser:
    """
    Parses natural language voice commands into structured DeviceCommands.

    Uses an Ollama-hosted LLM to extract intent, then validates the
    output with Pydantic. Implements retry logic for malformed JSON
    and falls back to NOP on failure.

    Args:
        client: OllamaClient instance for LLM communication.
        config: LLM configuration.
    """

    def __init__(
        self,
        client: OllamaClient | None = None,
        config: LLMConfig | None = None,
    ) -> None:
        self._config = config or LLMConfig()
        self._client = client or OllamaClient(self._config)

    def parse(self, transcription: str) -> DeviceCommand:
        """
        Parse a voice transcription into a DeviceCommand.

        Args:
            transcription: Raw text from STT engine.

        Returns:
            Validated DeviceCommand, or NOP if parsing fails.
        """
        if not transcription or not transcription.strip():
            logger.debug("Empty transcription — returning NOP")
            return DeviceCommand.nop()

        text = transcription.strip()
        logger.info("Parsing intent: '%s'", text)

        # Attempt LLM extraction with retries
        for attempt in range(1, self._config.max_retries + 1):
            try:
                response = self._client.generate(
                    prompt=text,
                    system=SYSTEM_PROMPT,
                )
                raw_json = self._extract_json(response.text)
                command = DeviceCommand.model_validate_json(raw_json)
                logger.info(
                    "Intent parsed: action=%s, device=%s, pin=%d",
                    command.action.value,
                    command.device.value,
                    command.pin,
                )
                return command

            except (json.JSONDecodeError, ValueError) as e:
                logger.warning(
                    "JSON parse error (attempt %d/%d): %s — raw: '%s'",
                    attempt,
                    self._config.max_retries,
                    e,
                    response.text[:200] if 'response' in dir() else "N/A",
                )
            except OllamaClientError as e:
                logger.error("LLM client error: %s", e)
                break  # Don't retry on connection failures
            except Exception as e:
                logger.error(
                    "Unexpected error during intent parsing (attempt %d/%d): %s",
                    attempt,
                    self._config.max_retries,
                    e,
                )

        logger.warning("All parse attempts failed — returning NOP")
        return DeviceCommand.nop()

    @staticmethod
    def _extract_json(raw_text: str) -> str:
        """
        Extract JSON from LLM output, handling markdown code fences.

        The LLM may wrap JSON in ```json ... ``` or ``` ... ``` blocks.
        This method strips those wrappers and returns clean JSON.

        Args:
            raw_text: Raw LLM response text.

        Returns:
            Clean JSON string.

        Raises:
            json.JSONDecodeError: If no valid JSON can be extracted.
        """
        text = raw_text.strip()

        # Try 1: Strip markdown code fences (```json ... ``` or ``` ... ```)
        fence_pattern = r"```(?:json)?\s*\n?(.*?)\n?\s*```"
        match = re.search(fence_pattern, text, re.DOTALL)
        if match:
            text = match.group(1).strip()

        # Try 2: Find first { ... } block
        brace_start = text.find("{")
        brace_end = text.rfind("}")
        if brace_start != -1 and brace_end != -1 and brace_end > brace_start:
            text = text[brace_start:brace_end + 1]

        # Validate it's parseable JSON
        json.loads(text)  # Raises JSONDecodeError if invalid
        return text

    def parse_without_llm(self, transcription: str) -> Optional[DeviceCommand]:
        """
        Rule-based fallback parser for simple commands.

        Handles common patterns without calling the LLM, useful for
        testing or when Ollama is unavailable.

        Args:
            transcription: Raw text from STT engine.

        Returns:
            DeviceCommand if a pattern matches, None otherwise.
        """
        text = transcription.lower().strip()

        # Pattern: "turn on/off <device>"
        for device_name, pin in DEFAULT_PIN_MAP.items():
            device_lower = device_name.lower()

            # "turn on" / "switch on" / "enable"
            on_patterns = [
                f"turn on the {device_lower}",
                f"turn on {device_lower}",
                f"switch on the {device_lower}",
                f"switch on {device_lower}",
                f"enable the {device_lower}",
                f"enable {device_lower}",
                f"{device_lower} on",
            ]
            for pattern in on_patterns:
                if pattern in text:
                    return DeviceCommand(
                        action=Action.SET_PIN_HIGH,
                        device=Device(device_name),
                        pin=pin,
                    )

            # "turn off" / "switch off" / "disable"
            off_patterns = [
                f"turn off the {device_lower}",
                f"turn off {device_lower}",
                f"switch off the {device_lower}",
                f"switch off {device_lower}",
                f"disable the {device_lower}",
                f"disable {device_lower}",
                f"{device_lower} off",
            ]
            for pattern in off_patterns:
                if pattern in text:
                    return DeviceCommand(
                        action=Action.SET_PIN_LOW,
                        device=Device(device_name),
                        pin=pin,
                    )

            # "toggle"
            if f"toggle the {device_lower}" in text or f"toggle {device_lower}" in text:
                return DeviceCommand(
                    action=Action.TOGGLE_PIN,
                    device=Device(device_name),
                    pin=pin,
                )

            # "blink"
            if f"blink the {device_lower}" in text or f"blink {device_lower}" in text:
                return DeviceCommand(
                    action=Action.BLINK,
                    device=Device(device_name),
                    pin=pin,
                )

        return None
