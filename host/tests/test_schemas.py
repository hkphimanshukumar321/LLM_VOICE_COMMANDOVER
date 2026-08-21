"""
Tests for Pydantic command schemas.
"""

import pytest
from pydantic import ValidationError

from src.llm.schemas import (
    Action,
    CommandParameters,
    Device,
    DeviceCommand,
    DEFAULT_PIN_MAP,
)


class TestAction:
    """Tests for the Action enum."""

    def test_all_actions_exist(self):
        expected = {"SET_PIN_HIGH", "SET_PIN_LOW", "TOGGLE_PIN", "READ_PIN", "BLINK", "NOP"}
        actual = {a.value for a in Action}
        assert actual == expected

    def test_action_is_string_enum(self):
        assert Action.SET_PIN_HIGH == "SET_PIN_HIGH"
        assert isinstance(Action.NOP, str)


class TestDevice:
    """Tests for the Device enum."""

    def test_all_devices_exist(self):
        expected = {"LED", "RELAY", "BUZZER", "MOTOR", "UNKNOWN"}
        actual = {d.value for d in Device}
        assert actual == expected


class TestCommandParameters:
    """Tests for CommandParameters validation."""

    def test_defaults(self):
        params = CommandParameters()
        assert params.duration_ms == 0
        assert params.frequency_hz == 0

    def test_valid_parameters(self):
        params = CommandParameters(duration_ms=5000, frequency_hz=2)
        assert params.duration_ms == 5000
        assert params.frequency_hz == 2

    def test_max_duration(self):
        params = CommandParameters(duration_ms=60000)
        assert params.duration_ms == 60000

    def test_negative_duration_rejected(self):
        with pytest.raises(ValidationError):
            CommandParameters(duration_ms=-1)

    def test_excessive_duration_rejected(self):
        with pytest.raises(ValidationError):
            CommandParameters(duration_ms=60001)

    def test_excessive_frequency_rejected(self):
        with pytest.raises(ValidationError):
            CommandParameters(frequency_hz=10001)


class TestDeviceCommand:
    """Tests for DeviceCommand model."""

    def test_valid_set_pin_high(self):
        cmd = DeviceCommand(
            action=Action.SET_PIN_HIGH,
            device=Device.LED,
            pin=13,
        )
        assert cmd.action == Action.SET_PIN_HIGH
        assert cmd.device == Device.LED
        assert cmd.pin == 13
        assert cmd.is_actionable is True
        assert cmd.is_nop is False

    def test_nop_command(self):
        cmd = DeviceCommand.nop()
        assert cmd.action == Action.NOP
        assert cmd.device == Device.UNKNOWN
        assert cmd.pin == 0
        assert cmd.is_actionable is False
        assert cmd.is_nop is True

    def test_pin_range_valid_min(self):
        cmd = DeviceCommand(action=Action.NOP, device=Device.LED, pin=0)
        assert cmd.pin == 0

    def test_pin_range_valid_max(self):
        cmd = DeviceCommand(action=Action.NOP, device=Device.LED, pin=255)
        assert cmd.pin == 255

    def test_pin_negative_rejected(self):
        with pytest.raises(ValidationError):
            DeviceCommand(action=Action.NOP, device=Device.LED, pin=-1)

    def test_pin_too_large_rejected(self):
        with pytest.raises(ValidationError):
            DeviceCommand(action=Action.NOP, device=Device.LED, pin=256)

    def test_json_roundtrip(self):
        original = DeviceCommand(
            action=Action.BLINK,
            device=Device.LED,
            pin=13,
            parameters=CommandParameters(duration_ms=3000, frequency_hz=5),
        )
        json_str = original.model_dump_json()
        restored = DeviceCommand.model_validate_json(json_str)
        assert restored == original

    def test_from_json_string(self):
        json_str = '{"action":"SET_PIN_HIGH","device":"LED","pin":13,"parameters":{"duration_ms":0,"frequency_hz":0}}'
        cmd = DeviceCommand.model_validate_json(json_str)
        assert cmd.action == Action.SET_PIN_HIGH
        assert cmd.device == Device.LED
        assert cmd.pin == 13

    def test_missing_parameters_uses_defaults(self):
        json_str = '{"action":"SET_PIN_LOW","device":"RELAY","pin":12}'
        cmd = DeviceCommand.model_validate_json(json_str)
        assert cmd.parameters.duration_ms == 0
        assert cmd.parameters.frequency_hz == 0

    def test_invalid_action_rejected(self):
        with pytest.raises(ValidationError):
            DeviceCommand(action="INVALID", device=Device.LED, pin=13)

    def test_invalid_device_rejected(self):
        with pytest.raises(ValidationError):
            DeviceCommand(action=Action.NOP, device="INVALID", pin=0)


class TestPinMapping:
    """Tests for default pin mapping."""

    def test_led_pin(self):
        assert DEFAULT_PIN_MAP["LED"] == 13

    def test_relay_pin(self):
        assert DEFAULT_PIN_MAP["RELAY"] == 12

    def test_buzzer_pin(self):
        assert DEFAULT_PIN_MAP["BUZZER"] == 11

    def test_motor_pin(self):
        assert DEFAULT_PIN_MAP["MOTOR"] == 10
