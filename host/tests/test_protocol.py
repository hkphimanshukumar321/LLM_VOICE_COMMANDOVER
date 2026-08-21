"""
Tests for the UART binary protocol — framing, CRC, serialization.
"""

import struct
import pytest

from src.serial_comm.framing import (
    CRCError,
    FrameSizeError,
    FrameSyncError,
    ParsedFrame,
    build_frame,
    byte_stuff,
    byte_unstuff,
    crc16_ccitt,
    parse_frame,
)
from src.serial_comm.protocol import (
    AckResponse,
    CommandOpcode,
    CommandSerializer,
    NackResponse,
    ResponseDeserializer,
    SerializationError,
)
from src.llm.schemas import Action, CommandParameters, Device, DeviceCommand


# ── CRC-16 Tests ────────────────────────────────────────────────


class TestCRC16:
    """Tests for CRC-16/CCITT implementation."""

    def test_known_vector_123456789(self):
        """Standard CRC-16/CCITT test vector."""
        result = crc16_ccitt(b"123456789")
        assert result == 0x29B1

    def test_empty_data(self):
        result = crc16_ccitt(b"")
        assert result == 0xFFFF  # Init value unchanged

    def test_single_byte(self):
        result = crc16_ccitt(b"\x00")
        assert isinstance(result, int)
        assert 0 <= result <= 0xFFFF

    def test_deterministic(self):
        """Same input always produces same output."""
        data = b"hello world"
        assert crc16_ccitt(data) == crc16_ccitt(data)

    def test_different_data_different_crc(self):
        assert crc16_ccitt(b"abc") != crc16_ccitt(b"abd")

    def test_all_zeros(self):
        result = crc16_ccitt(bytes(16))
        assert isinstance(result, int)

    def test_all_ff(self):
        result = crc16_ccitt(b"\xff" * 16)
        assert isinstance(result, int)


# ── Byte Stuffing Tests ─────────────────────────────────────────


class TestByteStuffing:
    """Tests for byte stuffing/unstuffing."""

    def test_no_special_bytes(self):
        data = b"\x01\x02\x03"
        assert byte_stuff(data) == data

    def test_stuff_sof(self):
        """SOF byte (0xAA) must be escaped."""
        data = b"\xAA"
        stuffed = byte_stuff(data)
        assert stuffed == b"\x7D\x8A"  # 0xAA ^ 0x20 = 0x8A

    def test_stuff_eof(self):
        """EOF byte (0x55) must be escaped."""
        data = b"\x55"
        stuffed = byte_stuff(data)
        assert stuffed == b"\x7D\x75"  # 0x55 ^ 0x20 = 0x75

    def test_stuff_escape(self):
        """ESCAPE byte (0x7D) must be escaped."""
        data = b"\x7D"
        stuffed = byte_stuff(data)
        assert stuffed == b"\x7D\x5D"  # 0x7D ^ 0x20 = 0x5D

    def test_roundtrip(self):
        """Stuff then unstuff should return original."""
        original = bytes(range(256))
        assert byte_unstuff(byte_stuff(original)) == original

    def test_unstuff_normal(self):
        data = b"\x01\x02\x03"
        assert byte_unstuff(data) == data

    def test_mixed_special_bytes(self):
        data = b"\x01\xAA\x02\x55\x03\x7D\x04"
        assert byte_unstuff(byte_stuff(data)) == data


# ── Frame Builder Tests ─────────────────────────────────────────


class TestBuildFrame:
    """Tests for frame builder."""

    def test_basic_frame_structure(self):
        frame = build_frame(0x01, b"\x0D")
        assert frame[0] == 0xAA    # SOF
        assert frame[-1] == 0x55   # EOF

    def test_empty_payload(self):
        frame = build_frame(0xFF, b"")
        assert frame[0] == 0xAA
        assert frame[-1] == 0x55
        assert len(frame) >= 6  # SOF + LEN + CMD + CRC_HI + CRC_LO + EOF

    def test_payload_too_large(self):
        with pytest.raises(FrameSizeError):
            build_frame(0x01, bytes(253))

    def test_roundtrip(self):
        """Build and parse should recover original cmd_id and payload."""
        cmd_id = 0x01
        payload = b"\x0D"
        frame = build_frame(cmd_id, payload)
        parsed = parse_frame(frame)
        assert parsed.cmd_id == cmd_id
        assert parsed.payload == payload

    def test_roundtrip_blink_payload(self):
        """Complex payload roundtrip."""
        cmd_id = 0x05
        payload = struct.pack(">BHH", 13, 3000, 5)
        frame = build_frame(cmd_id, payload)
        parsed = parse_frame(frame)
        assert parsed.cmd_id == cmd_id
        assert parsed.payload == payload

    def test_roundtrip_with_special_bytes_in_payload(self):
        """Payload containing SOF/EOF bytes should survive."""
        cmd_id = 0x01
        payload = b"\xAA\x55\x7D"  # All special bytes
        frame = build_frame(cmd_id, payload)
        parsed = parse_frame(frame)
        assert parsed.cmd_id == cmd_id
        assert parsed.payload == payload


# ── Frame Parser Tests ──────────────────────────────────────────


class TestParseFrame:
    """Tests for frame parser."""

    def test_frame_too_short(self):
        with pytest.raises(FrameSizeError):
            parse_frame(b"\xAA\x55")

    def test_invalid_sof(self):
        with pytest.raises(FrameSyncError):
            parse_frame(b"\xBB\x01\x01\x00\x00\x55")

    def test_invalid_eof(self):
        frame = build_frame(0x01, b"\x0D")
        corrupted = frame[:-1] + b"\xBB"
        with pytest.raises(FrameSyncError):
            parse_frame(corrupted)

    def test_corrupted_crc(self):
        frame = build_frame(0x01, b"\x0D")
        # Flip a bit in the middle of the frame
        frame_list = bytearray(frame)
        frame_list[2] ^= 0x01  # Corrupt a data byte
        with pytest.raises((CRCError, FrameSizeError)):
            parse_frame(bytes(frame_list))


# ── Command Serializer Tests ────────────────────────────────────


class TestCommandSerializer:
    """Tests for DeviceCommand → binary frame serialization."""

    def test_set_pin_high(self):
        cmd = DeviceCommand(action=Action.SET_PIN_HIGH, device=Device.LED, pin=13)
        frame = CommandSerializer.serialize(cmd)
        parsed = parse_frame(frame)
        assert parsed.cmd_id == CommandOpcode.SET_PIN_HIGH
        assert parsed.payload == b"\x0D"

    def test_set_pin_low(self):
        cmd = DeviceCommand(action=Action.SET_PIN_LOW, device=Device.RELAY, pin=12)
        frame = CommandSerializer.serialize(cmd)
        parsed = parse_frame(frame)
        assert parsed.cmd_id == CommandOpcode.SET_PIN_LOW
        assert parsed.payload == b"\x0C"

    def test_toggle_pin(self):
        cmd = DeviceCommand(action=Action.TOGGLE_PIN, device=Device.BUZZER, pin=11)
        frame = CommandSerializer.serialize(cmd)
        parsed = parse_frame(frame)
        assert parsed.cmd_id == CommandOpcode.TOGGLE_PIN
        assert parsed.payload == b"\x0B"

    def test_blink_serialization(self):
        cmd = DeviceCommand(
            action=Action.BLINK,
            device=Device.LED,
            pin=13,
            parameters=CommandParameters(duration_ms=3000, frequency_hz=5),
        )
        frame = CommandSerializer.serialize(cmd)
        parsed = parse_frame(frame)
        assert parsed.cmd_id == CommandOpcode.BLINK
        # Payload: pin(1) + duration_ms(2) + frequency_hz(2) = 5 bytes
        assert len(parsed.payload) == 5
        pin, dur, freq = struct.unpack(">BHH", parsed.payload)
        assert pin == 13
        assert dur == 3000
        assert freq == 5

    def test_nop_serialization(self):
        cmd = DeviceCommand.nop()
        frame = CommandSerializer.serialize(cmd)
        parsed = parse_frame(frame)
        assert parsed.cmd_id == CommandOpcode.NOP
        assert parsed.payload == b""


# ── Response Deserializer Tests ─────────────────────────────────


class TestResponseDeserializer:
    """Tests for ACK/NACK response deserialization."""

    def test_ack_deserialization(self):
        ack_frame = build_frame(CommandOpcode.ACK, b"\x01")
        response = ResponseDeserializer.deserialize(ack_frame)
        assert isinstance(response, AckResponse)
        assert response.acked_cmd_id == 0x01

    def test_nack_deserialization(self):
        nack_frame = build_frame(CommandOpcode.NACK, b"\x01\x02")
        response = ResponseDeserializer.deserialize(nack_frame)
        assert isinstance(response, NackResponse)
        assert response.nacked_cmd_id == 0x01
        assert response.error_code == 0x02

    def test_unexpected_opcode_raises(self):
        weird_frame = build_frame(0x99, b"\x01")
        with pytest.raises(SerializationError):
            ResponseDeserializer.deserialize(weird_frame)
