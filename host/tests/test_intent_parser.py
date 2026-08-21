"""
Tests for the intent parser and JSON extraction.
"""

import json
import pytest
from unittest.mock import MagicMock, patch

from src.llm.intent_parser import IntentParser, SYSTEM_PROMPT
from src.llm.client import OllamaClient, GenerateResponse, OllamaClientError
from src.llm.schemas import Action, Device, DeviceCommand
from src.config import LLMConfig


@pytest.fixture
def mock_client():
    """Create a mock OllamaClient."""
    return MagicMock(spec=OllamaClient)


@pytest.fixture
def parser(mock_client):
    """Create an IntentParser with a mocked client."""
    config = LLMConfig(max_retries=2)
    return IntentParser(client=mock_client, config=config)


def _make_response(json_dict: dict) -> GenerateResponse:
    """Helper to create a GenerateResponse from a dict."""
    return GenerateResponse(text=json.dumps(json_dict), model="test-model")


class TestIntentParserLLM:
    """Tests for LLM-based intent parsing."""

    def test_turn_on_led(self, parser, mock_client):
        mock_client.generate.return_value = _make_response({
            "action": "SET_PIN_HIGH",
            "device": "LED",
            "pin": 13,
            "parameters": {"duration_ms": 0, "frequency_hz": 0},
        })

        cmd = parser.parse("turn on the LED")
        assert cmd.action == Action.SET_PIN_HIGH
        assert cmd.device == Device.LED
        assert cmd.pin == 13

    def test_turn_off_led(self, parser, mock_client):
        mock_client.generate.return_value = _make_response({
            "action": "SET_PIN_LOW",
            "device": "LED",
            "pin": 13,
            "parameters": {},
        })

        cmd = parser.parse("switch off the light")
        assert cmd.action == Action.SET_PIN_LOW
        assert cmd.pin == 13

    def test_blink_command(self, parser, mock_client):
        mock_client.generate.return_value = _make_response({
            "action": "BLINK",
            "device": "LED",
            "pin": 13,
            "parameters": {"duration_ms": 5000, "frequency_hz": 2},
        })

        cmd = parser.parse("blink LED for 5 seconds")
        assert cmd.action == Action.BLINK
        assert cmd.parameters.duration_ms == 5000
        assert cmd.parameters.frequency_hz == 2

    def test_ambiguous_returns_nop(self, parser, mock_client):
        mock_client.generate.return_value = _make_response({
            "action": "NOP",
            "device": "UNKNOWN",
            "pin": 0,
            "parameters": {},
        })

        cmd = parser.parse("what's the weather?")
        assert cmd.is_nop

    def test_empty_transcription_returns_nop(self, parser, mock_client):
        cmd = parser.parse("")
        assert cmd.is_nop
        mock_client.generate.assert_not_called()

    def test_whitespace_only_returns_nop(self, parser, mock_client):
        cmd = parser.parse("   \n  ")
        assert cmd.is_nop
        mock_client.generate.assert_not_called()

    def test_ollama_error_returns_nop(self, parser, mock_client):
        mock_client.generate.side_effect = OllamaClientError("Connection refused")
        cmd = parser.parse("turn on LED")
        assert cmd.is_nop

    def test_invalid_json_retries_then_nop(self, parser, mock_client):
        mock_client.generate.return_value = GenerateResponse(
            text="I cannot parse that", model="test"
        )
        cmd = parser.parse("turn on LED")
        assert cmd.is_nop
        # Should have retried
        assert mock_client.generate.call_count == 2


class TestJSONExtraction:
    """Tests for _extract_json static method."""

    def test_clean_json(self):
        raw = '{"action":"SET_PIN_HIGH","device":"LED","pin":13}'
        result = IntentParser._extract_json(raw)
        assert json.loads(result)["action"] == "SET_PIN_HIGH"

    def test_json_in_code_fence(self):
        raw = '```json\n{"action":"SET_PIN_HIGH","device":"LED","pin":13}\n```'
        result = IntentParser._extract_json(raw)
        assert json.loads(result)["action"] == "SET_PIN_HIGH"

    def test_json_in_plain_code_fence(self):
        raw = '```\n{"action":"NOP","device":"UNKNOWN","pin":0}\n```'
        result = IntentParser._extract_json(raw)
        assert json.loads(result)["action"] == "NOP"

    def test_json_with_surrounding_text(self):
        raw = 'Here is the result: {"action":"SET_PIN_LOW","device":"LED","pin":13} done.'
        result = IntentParser._extract_json(raw)
        assert json.loads(result)["action"] == "SET_PIN_LOW"

    def test_no_json_raises(self):
        raw = "I don't understand the command"
        with pytest.raises(json.JSONDecodeError):
            IntentParser._extract_json(raw)


class TestRuleBasedFallback:
    """Tests for parse_without_llm fallback parser."""

    @pytest.fixture
    def parser_standalone(self):
        return IntentParser(config=LLMConfig())

    def test_turn_on_led(self, parser_standalone):
        cmd = parser_standalone.parse_without_llm("turn on the led")
        assert cmd is not None
        assert cmd.action == Action.SET_PIN_HIGH
        assert cmd.device == Device.LED
        assert cmd.pin == 13

    def test_switch_off_relay(self, parser_standalone):
        cmd = parser_standalone.parse_without_llm("switch off the relay")
        assert cmd is not None
        assert cmd.action == Action.SET_PIN_LOW
        assert cmd.device == Device.RELAY
        assert cmd.pin == 12

    def test_toggle_buzzer(self, parser_standalone):
        cmd = parser_standalone.parse_without_llm("toggle the buzzer")
        assert cmd is not None
        assert cmd.action == Action.TOGGLE_PIN
        assert cmd.device == Device.BUZZER
        assert cmd.pin == 11

    def test_blink_motor(self, parser_standalone):
        cmd = parser_standalone.parse_without_llm("blink the motor")
        assert cmd is not None
        assert cmd.action == Action.BLINK

    def test_unrecognized_returns_none(self, parser_standalone):
        cmd = parser_standalone.parse_without_llm("play some music")
        assert cmd is None

    def test_case_insensitive(self, parser_standalone):
        cmd = parser_standalone.parse_without_llm("TURN ON THE LED")
        assert cmd is not None
        assert cmd.action == Action.SET_PIN_HIGH
