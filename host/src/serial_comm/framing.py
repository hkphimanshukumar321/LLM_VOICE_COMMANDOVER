"""
UART Binary Framing — CRC-16, frame builder, and parser.

Implements the binary frame protocol for serial communication:
    [SOF=0xAA][LEN][CMD_ID][PAYLOAD...][CRC16_HI][CRC16_LO][EOF=0x55]

CRC-16/CCITT (polynomial 0x1021, init 0xFFFF) is computed over
the range [LEN..PAYLOAD]. Byte-stuffing escapes SOF/EOF bytes
in the payload to prevent false frame detection.
"""

import struct
import logging
from dataclasses import dataclass
from typing import Optional

from src.config import ProtocolConfig

logger = logging.getLogger(__name__)

# Protocol constants (module-level for performance in tight loops)
_PROTO = ProtocolConfig()
SOF = _PROTO.SOF
EOF = _PROTO.EOF
ESCAPE = _PROTO.ESCAPE
ESCAPE_XOR = _PROTO.ESCAPE_XOR


class FrameError(Exception):
    """Base exception for framing errors."""


class CRCError(FrameError):
    """Raised when CRC validation fails."""


class FrameSizeError(FrameError):
    """Raised when frame exceeds maximum size."""


class FrameSyncError(FrameError):
    """Raised when SOF/EOF markers are missing."""


# ──────────────────────────────────────────────────────────────────
#  CRC-16/CCITT
# ──────────────────────────────────────────────────────────────────

def crc16_ccitt(data: bytes, init: int = 0xFFFF) -> int:
    """
    Compute CRC-16/CCITT over a byte sequence.

    Uses polynomial 0x1021 with initial value 0xFFFF.
    This MUST produce identical results to the firmware's crc16.c.

    Args:
        data: Bytes to compute CRC over.
        init: Initial CRC value (default 0xFFFF).

    Returns:
        16-bit CRC value.

    Examples:
        >>> hex(crc16_ccitt(b"123456789"))
        '0x29b1'
    """
    crc = init
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = (crc << 1) ^ 0x1021
            else:
                crc = crc << 1
            crc &= 0xFFFF
    return crc


# ──────────────────────────────────────────────────────────────────
#  Byte Stuffing
# ──────────────────────────────────────────────────────────────────

def byte_stuff(data: bytes) -> bytes:
    """
    Escape SOF (0xAA), EOF (0x55), and ESCAPE (0x7D) bytes in payload.

    Each escaped byte is replaced with [ESCAPE, byte ^ ESCAPE_XOR].

    Args:
        data: Raw payload bytes.

    Returns:
        Escaped payload bytes (may be longer than input).
    """
    result = bytearray()
    for b in data:
        if b in (SOF, EOF, ESCAPE):
            result.append(ESCAPE)
            result.append(b ^ ESCAPE_XOR)
        else:
            result.append(b)
    return bytes(result)


def byte_unstuff(data: bytes) -> bytes:
    """
    Reverse byte-stuffing to recover original payload.

    Args:
        data: Escaped payload bytes.

    Returns:
        Original unescaped payload bytes.
    """
    result = bytearray()
    i = 0
    while i < len(data):
        if data[i] == ESCAPE and i + 1 < len(data):
            result.append(data[i + 1] ^ ESCAPE_XOR)
            i += 2
        else:
            result.append(data[i])
            i += 1
    return bytes(result)


# ──────────────────────────────────────────────────────────────────
#  Frame Builder
# ──────────────────────────────────────────────────────────────────

def build_frame(cmd_id: int, payload: bytes = b"") -> bytes:
    """
    Build a complete binary frame for UART transmission.

    Frame structure:
        [SOF][LEN][CMD_ID][PAYLOAD...][CRC16_HI][CRC16_LO][EOF]

    CRC is computed over [LEN, CMD_ID, PAYLOAD] (before byte-stuffing).
    The stuffed content is what goes on the wire.

    Args:
        cmd_id: Command opcode (0x00-0xFF).
        payload: Raw payload bytes (will be byte-stuffed).

    Returns:
        Complete frame bytes ready for serial.write().

    Raises:
        FrameSizeError: If payload exceeds maximum length.
    """
    # Validate payload size
    inner_len = 1 + len(payload)  # CMD_ID + PAYLOAD
    if inner_len > 253:
        raise FrameSizeError(
            f"Payload too large: {len(payload)} bytes (max 252)"
        )

    # Build CRC region: [LEN, CMD_ID, PAYLOAD...]
    len_byte = inner_len & 0xFF
    crc_region = bytes([len_byte, cmd_id]) + payload
    crc = crc16_ccitt(crc_region)

    # Assemble: SOF + stuffed(LEN + CMD_ID + PAYLOAD + CRC_HI + CRC_LO) + EOF
    inner_with_crc = crc_region + struct.pack(">H", crc)
    stuffed = byte_stuff(inner_with_crc)

    frame = bytes([SOF]) + stuffed + bytes([EOF])

    logger.debug(
        "Built frame: cmd=0x%02X, payload=%d bytes, CRC=0x%04X, total=%d bytes",
        cmd_id,
        len(payload),
        crc,
        len(frame),
    )
    return frame


# ──────────────────────────────────────────────────────────────────
#  Frame Parser
# ──────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class ParsedFrame:
    """Result of successfully parsing a binary frame."""
    cmd_id: int
    payload: bytes
    crc: int


def parse_frame(raw: bytes) -> ParsedFrame:
    """
    Parse and validate a complete binary frame.

    Args:
        raw: Complete frame bytes including SOF and EOF.

    Returns:
        ParsedFrame with cmd_id and payload.

    Raises:
        FrameSyncError: If SOF/EOF markers are wrong.
        FrameSizeError: If frame is too short.
        CRCError: If CRC validation fails.
    """
    if len(raw) < 6:
        raise FrameSizeError(f"Frame too short: {len(raw)} bytes (min 6)")

    if raw[0] != SOF:
        raise FrameSyncError(f"Invalid SOF: 0x{raw[0]:02X} (expected 0x{SOF:02X})")

    if raw[-1] != EOF:
        raise FrameSyncError(f"Invalid EOF: 0x{raw[-1]:02X} (expected 0x{EOF:02X})")

    # Unstuff the inner content (everything between SOF and EOF)
    inner_stuffed = raw[1:-1]
    inner = byte_unstuff(inner_stuffed)

    if len(inner) < 4:
        raise FrameSizeError(f"Inner frame too short after unstuffing: {len(inner)} bytes")

    # Extract fields
    length = inner[0]
    cmd_id = inner[1]
    payload = inner[2:-2]       # Everything between cmd_id and CRC
    crc_received = struct.unpack(">H", inner[-2:])[0]

    # Validate length
    expected_len = 1 + len(payload)  # CMD_ID + PAYLOAD
    if length != expected_len:
        raise FrameSizeError(
            f"Length mismatch: header says {length}, actual {expected_len}"
        )

    # Validate CRC
    crc_region = inner[:-2]     # [LEN, CMD_ID, PAYLOAD...]
    crc_computed = crc16_ccitt(crc_region)
    if crc_computed != crc_received:
        raise CRCError(
            f"CRC mismatch: received 0x{crc_received:04X}, "
            f"computed 0x{crc_computed:04X}"
        )

    logger.debug(
        "Parsed frame: cmd=0x%02X, payload=%d bytes, CRC=0x%04X ✓",
        cmd_id,
        len(payload),
        crc_received,
    )
    return ParsedFrame(cmd_id=cmd_id, payload=payload, crc=crc_received)
