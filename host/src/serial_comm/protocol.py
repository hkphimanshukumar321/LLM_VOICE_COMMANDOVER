from __future__ import annotations
"""
Command Protocol — Serializes DeviceCommands to binary frames.

Bridges the high-level Pydantic DeviceCommand model to the low-level
binary frame format. Also deserializes ACK/NACK responses from the MCU.
"""

import struct
import logging
from dataclasses import dataclass
from enum import IntEnum
from typing import Optional

from src.config import ProtocolConfig
from src.llm.schemas import DeviceCommand, Action
from src.serial_comm.framing import build_frame, parse_frame, ParsedFrame, FrameError

logger = logging.getLogger(__name__)

_PROTO = ProtocolConfig()


class CommandOpcode(IntEnum):
    """Binary command opcodes matching firmware expectations."""
    SET_PIN_HIGH = _PROTO.CMD_SET_PIN_HIGH
    SET_PIN_LOW = _PROTO.CMD_SET_PIN_LOW
    TOGGLE_PIN = _PROTO.CMD_TOGGLE_PIN
    READ_PIN = _PROTO.CMD_READ_PIN
    BLINK = _PROTO.CMD_BLINK
    ACK = _PROTO.CMD_ACK
    NACK = _PROTO.CMD_NACK
    NOP = _PROTO.CMD_NOP


class NackErrorCode(IntEnum):
    """Error codes returned in NACK payload."""
    CRC_MISMATCH = _PROTO.ERR_CRC_MISMATCH
    INVALID_PIN = _PROTO.ERR_INVALID_PIN
    INVALID_CMD = _PROTO.ERR_INVALID_CMD
    PAYLOAD_TOO_LONG = _PROTO.ERR_PAYLOAD_TOO_LONG


# Action enum → binary opcode mapping
_ACTION_TO_OPCODE: dict[Action, CommandOpcode] = {
    Action.SET_PIN_HIGH: CommandOpcode.SET_PIN_HIGH,
    Action.SET_PIN_LOW: CommandOpcode.SET_PIN_LOW,
    Action.TOGGLE_PIN: CommandOpcode.TOGGLE_PIN,
    Action.READ_PIN: CommandOpcode.READ_PIN,
    Action.BLINK: CommandOpcode.BLINK,
    Action.NOP: CommandOpcode.NOP,
}


class SerializationError(Exception):
    """Raised when command serialization fails."""


@dataclass(frozen=True)
class AckResponse:
    """Parsed ACK from MCU."""
    acked_cmd_id: int


@dataclass(frozen=True)
class NackResponse:
    """Parsed NACK from MCU."""
    nacked_cmd_id: int
    error_code: NackErrorCode

    @property
    def error_name(self) -> str:
        return self.error_code.name


class CommandSerializer:
    """
    Converts DeviceCommand objects to binary UART frames.

    Handles the mapping from high-level Action/Device enums to
    binary opcodes and payload packing.
    """

    @staticmethod
    def serialize(command: DeviceCommand) -> bytes:
        """
        Serialize a DeviceCommand into a complete binary frame.

        Args:
            command: Validated DeviceCommand from the intent parser.

        Returns:
            Complete frame bytes ready for serial.write().

        Raises:
            SerializationError: If the command cannot be serialized.
        """
        opcode = _ACTION_TO_OPCODE.get(command.action)
        if opcode is None:
            raise SerializationError(f"Unknown action: {command.action}")

        # Build payload based on command type
        if command.action in (Action.SET_PIN_HIGH, Action.SET_PIN_LOW,
                              Action.TOGGLE_PIN, Action.READ_PIN):
            # Payload: [pin: u8]
            payload = struct.pack("B", command.pin)

        elif command.action == Action.BLINK:
            # Payload: [pin: u8, duration_ms: u16, frequency_hz: u16]
            payload = struct.pack(
                ">BHH",
                command.pin,
                command.parameters.duration_ms,
                command.parameters.frequency_hz,
            )

        elif command.action == Action.NOP:
            # No payload
            payload = b""

        else:
            raise SerializationError(f"Unhandled action: {command.action}")

        frame = build_frame(opcode, payload)
        logger.debug(
            "Serialized %s(pin=%d) → %d bytes",
            command.action.value,
            command.pin,
            len(frame),
        )
        return frame

    @staticmethod
    def get_opcode(action: Action) -> int:
        """Get the binary opcode for an action."""
        opcode = _ACTION_TO_OPCODE.get(action)
        if opcode is None:
            raise SerializationError(f"Unknown action: {action}")
        return int(opcode)


class ResponseDeserializer:
    """
    Parses ACK/NACK response frames from the MCU.
    """

    @staticmethod
    def deserialize(raw: bytes) -> AckResponse | NackResponse:
        """
        Parse a response frame from the MCU.

        Args:
            raw: Complete frame bytes received from serial.read().

        Returns:
            AckResponse or NackResponse.

        Raises:
            FrameError: If the frame is malformed.
            SerializationError: If the response type is unknown.
        """
        parsed: ParsedFrame = parse_frame(raw)

        if parsed.cmd_id == CommandOpcode.ACK:
            if len(parsed.payload) < 1:
                raise SerializationError("ACK payload too short")
            return AckResponse(acked_cmd_id=parsed.payload[0])

        elif parsed.cmd_id == CommandOpcode.NACK:
            if len(parsed.payload) < 2:
                raise SerializationError("NACK payload too short")
            try:
                error_code = NackErrorCode(parsed.payload[1])
            except ValueError:
                error_code = NackErrorCode.INVALID_CMD  # Unknown error
            return NackResponse(
                nacked_cmd_id=parsed.payload[0],
                error_code=error_code,
            )

        else:
            raise SerializationError(
                f"Unexpected response opcode: 0x{parsed.cmd_id:02X}"
            )
