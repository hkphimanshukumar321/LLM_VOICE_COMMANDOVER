"""
LLM Command Schemas — Pydantic models for device commands.

These models define the contract between the LLM output and the
UART binary protocol. Every command the LLM produces must conform
to these schemas before serialization.
"""

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class Action(str, Enum):
    """Valid device actions that map to UART command opcodes."""
    SET_PIN_HIGH = "SET_PIN_HIGH"
    SET_PIN_LOW = "SET_PIN_LOW"
    TOGGLE_PIN = "TOGGLE_PIN"
    READ_PIN = "READ_PIN"
    BLINK = "BLINK"
    NOP = "NOP"


class Device(str, Enum):
    """Valid target devices."""
    LED = "LED"
    RELAY = "RELAY"
    BUZZER = "BUZZER"
    MOTOR = "MOTOR"
    UNKNOWN = "UNKNOWN"


class CommandParameters(BaseModel):
    """Optional parameters for extended commands (blink, PWM, etc.)."""
    duration_ms: int = Field(
        default=0,
        ge=0,
        le=60000,
        description="Duration in milliseconds (0 = indefinite)",
    )
    frequency_hz: int = Field(
        default=0,
        ge=0,
        le=10000,
        description="Frequency in Hz for blink/PWM (0 = default 1Hz)",
    )


class DeviceCommand(BaseModel):
    """
    Structured command extracted by the LLM from voice input.

    This is the central data model that bridges natural language
    to binary UART protocol. Every field is validated before
    the command is serialized to bytes.

    Example:
        >>> cmd = DeviceCommand(
        ...     action=Action.SET_PIN_HIGH,
        ...     device=Device.LED,
        ...     pin=13,
        ... )
        >>> cmd.is_actionable
        True
    """
    action: Action = Field(
        description="The action to perform on the device",
    )
    device: Device = Field(
        description="The target device",
    )
    pin: int = Field(
        ge=0,
        le=255,
        description="GPIO pin number (0-255)",
    )
    parameters: CommandParameters = Field(
        default_factory=CommandParameters,
        description="Optional command parameters",
    )

    @field_validator("pin")
    @classmethod
    def validate_pin_range(cls, v: int) -> int:
        """Ensure pin number is within MCU GPIO range."""
        if v < 0 or v > 255:
            raise ValueError(f"Pin must be 0-255, got {v}")
        return v

    @property
    def is_actionable(self) -> bool:
        """Whether this command should be transmitted (not a NOP)."""
        return self.action != Action.NOP

    @property
    def is_nop(self) -> bool:
        """Whether this is a no-operation command."""
        return self.action == Action.NOP

    @classmethod
    def nop(cls) -> "DeviceCommand":
        """Create a NOP (no-operation) command."""
        return cls(
            action=Action.NOP,
            device=Device.UNKNOWN,
            pin=0,
        )


# Default pin mapping for device name resolution
DEFAULT_PIN_MAP: dict[str, int] = {
    "LED": 13,
    "RELAY": 12,
    "BUZZER": 11,
    "MOTOR": 10,
}
