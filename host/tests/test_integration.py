"""
Integration tests — End-to-end pipeline with mocked I/O.

Tests the full flow: transcription text → LLM intent → binary frame → serial TX
without requiring actual hardware or Ollama server.
"""

import json
import struct
import pytest
from unittest.mock import MagicMock, patch

from src.llm.client import OllamaClient, GenerateResponse
from src.llm.intent_parser import IntentParser
from src.llm.schemas import Action, Device, DeviceCommand
from src.serial_comm.framing import build_frame, parse_frame, crc16_ccitt
from src.serial_comm.protocol import CommandSerializer, CommandOpcode
from src.config import LLMConfig


class TestEndToEndIntentToFrame:
    """Integration: Transcription text → LLM → Binary Frame."""

    @pytest.fixture
    def mock_llm(self):
        client = MagicMock(spec=OllamaClient)
        return client

    def test_voice_to_frame_set_pin_high(self, mock_llm):
        """'turn on the LED' → SET_PIN_HIGH frame with pin=13."""
        mock_llm.generate.return_value = GenerateResponse(
            text=json.dumps({
                "action": "SET_PIN_HIGH",
                "device": "LED",
                "pin": 13,
                "parameters": {"duration_ms": 0, "frequency_hz": 0},
            }),
            model="phi4-mini",
        )

        # Step 1: Parse intent
        parser = IntentParser(client=mock_llm, config=LLMConfig())
        command = parser.parse("turn on the LED")

        assert command.action == Action.SET_PIN_HIGH
        assert command.pin == 13

        # Step 2: Serialize to frame
        frame = CommandSerializer.serialize(command)

        # Step 3: Verify frame content
        parsed = parse_frame(frame)
        assert parsed.cmd_id == CommandOpcode.SET_PIN_HIGH
        assert parsed.payload == b"\x0D"  # pin 13

    def test_voice_to_frame_blink(self, mock_llm):
        """'blink LED for 3 seconds at 2 Hz' → BLINK frame."""
        mock_llm.generate.return_value = GenerateResponse(
            text=json.dumps({
                "action": "BLINK",
                "device": "LED",
                "pin": 13,
                "parameters": {"duration_ms": 3000, "frequency_hz": 2},
            }),
            model="phi4-mini",
        )

        parser = IntentParser(client=mock_llm, config=LLMConfig())
        command = parser.parse("blink LED for 3 seconds at 2 Hz")

        frame = CommandSerializer.serialize(command)
        parsed = parse_frame(frame)

        assert parsed.cmd_id == CommandOpcode.BLINK
        pin, dur, freq = struct.unpack(">BHH", parsed.payload)
        assert pin == 13
        assert dur == 3000
        assert freq == 2

    def test_nop_skips_serialization(self, mock_llm):
        """Ambiguous command → NOP → should not crash if serialized."""
        mock_llm.generate.return_value = GenerateResponse(
            text=json.dumps({
                "action": "NOP",
                "device": "UNKNOWN",
                "pin": 0,
                "parameters": {},
            }),
            model="phi4-mini",
        )

        parser = IntentParser(client=mock_llm, config=LLMConfig())
        command = parser.parse("what time is it")

        assert command.is_nop
        # NOP should still serialize cleanly
        frame = CommandSerializer.serialize(command)
        parsed = parse_frame(frame)
        assert parsed.cmd_id == CommandOpcode.NOP


class TestCRCCrossValidation:
    """Verify CRC-16 produces consistent results for firmware compatibility."""

    @pytest.mark.parametrize("data,expected", [
        (b"123456789", 0x29B1),
        (b"", 0xFFFF),
        (b"\x00", 0xE1F0),
    ])
    def test_crc_known_vectors(self, data, expected):
        assert crc16_ccitt(data) == expected

    def test_crc_used_in_frame_matches(self):
        """CRC embedded in frame matches standalone computation."""
        cmd_id = 0x01
        payload = b"\x0D"
        frame = build_frame(cmd_id, payload)
        parsed = parse_frame(frame)

        # Recompute CRC manually
        inner_len = 1 + len(payload)
        crc_region = bytes([inner_len, cmd_id]) + payload
        expected_crc = crc16_ccitt(crc_region)
        assert parsed.crc == expected_crc


class TestAllCommandsSerialize:
    """Verify every Action serializes without error."""

    @pytest.mark.parametrize("action", list(Action))
    def test_all_actions_serialize(self, action):
        if action == Action.BLINK:
            from src.llm.schemas import CommandParameters
            cmd = DeviceCommand(
                action=action,
                device=Device.LED,
                pin=13,
                parameters=CommandParameters(duration_ms=1000, frequency_hz=1),
            )
        else:
            cmd = DeviceCommand(action=action, device=Device.LED, pin=13)

        frame = CommandSerializer.serialize(cmd)
        assert len(frame) >= 6
        parsed = parse_frame(frame)
        assert parsed.cmd_id == CommandSerializer.get_opcode(action)
