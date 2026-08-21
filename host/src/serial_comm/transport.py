from __future__ import annotations
"""
Serial Transport — PySerial wrapper with ACK/NACK handling.

Manages the physical serial connection, frame transmission,
response reception, and retry logic. Thread-safe for concurrent access.
"""

import logging
import threading
import time
from dataclasses import dataclass
from enum import Enum, auto
from typing import Optional

import serial

from src.config import SerialConfig, ProtocolConfig
from src.serial_comm.framing import SOF, EOF, FrameError
from src.serial_comm.protocol import (
    AckResponse,
    NackResponse,
    ResponseDeserializer,
    SerializationError,
)

logger = logging.getLogger(__name__)

_PROTO = ProtocolConfig()


class TransportError(Exception):
    """Raised when serial transport fails."""


class TransportState(Enum):
    """Transport connection states."""
    DISCONNECTED = auto()
    CONNECTED = auto()
    ERROR = auto()


@dataclass
class SendResult:
    """Result of a frame transmission attempt."""
    success: bool
    response: AckResponse | NackResponse | None = None
    error: str = ""
    attempts: int = 0
    latency_ms: float = 0.0


class SerialTransport:
    """
    PySerial-based UART transport with ACK/NACK protocol.

    Handles connection management, frame TX/RX, and retry logic.
    Thread-safe via internal lock.

    Args:
        config: Serial port configuration.
    """

    def __init__(self, config: SerialConfig | None = None) -> None:
        self._config = config or SerialConfig()
        self._serial: serial.Serial | None = None
        self._lock = threading.Lock()
        self._state = TransportState.DISCONNECTED
        self._deserializer = ResponseDeserializer()

    @property
    def state(self) -> TransportState:
        return self._state

    @property
    def is_connected(self) -> bool:
        return (
            self._state == TransportState.CONNECTED
            and self._serial is not None
            and self._serial.is_open
        )

    def connect(self) -> None:
        """
        Open the serial port.

        Raises:
            TransportError: If the port cannot be opened.
        """
        with self._lock:
            if self.is_connected:
                logger.warning("Already connected to %s", self._config.port)
                return

            try:
                self._serial = serial.Serial(
                    port=self._config.port,
                    baudrate=self._config.baudrate,
                    bytesize=serial.EIGHTBITS,
                    parity=serial.PARITY_NONE,
                    stopbits=serial.STOPBITS_ONE,
                    timeout=self._config.timeout_s,
                    write_timeout=self._config.write_timeout_s,
                )
                # Flush stale data
                self._serial.reset_input_buffer()
                self._serial.reset_output_buffer()
                self._state = TransportState.CONNECTED

                logger.info(
                    "Serial connected: %s @ %d baud",
                    self._config.port,
                    self._config.baudrate,
                )
            except serial.SerialException as e:
                self._state = TransportState.ERROR
                raise TransportError(
                    f"Failed to open {self._config.port}: {e}"
                ) from e

    def disconnect(self) -> None:
        """Close the serial port."""
        with self._lock:
            if self._serial is not None:
                try:
                    self._serial.close()
                except Exception:
                    pass
                self._serial = None
            self._state = TransportState.DISCONNECTED
            logger.info("Serial disconnected")

    def send_command(self, frame: bytes, expect_ack: bool = True) -> SendResult:
        """
        Send a frame and optionally wait for ACK/NACK.

        Implements retry logic: retransmits up to max_retries times
        if ACK is not received within the timeout.

        Args:
            frame: Complete binary frame to transmit.
            expect_ack: Whether to wait for an ACK response.

        Returns:
            SendResult with success status and response.
        """
        if not self.is_connected:
            return SendResult(
                success=False,
                error="Not connected",
                attempts=0,
            )

        for attempt in range(1, self._config.max_retries + 1):
            t_start = time.monotonic()

            try:
                result = self._send_and_receive(frame, expect_ack, attempt)
                result.attempts = attempt
                result.latency_ms = (time.monotonic() - t_start) * 1000

                if result.success:
                    return result

                # If NACK, don't retry (MCU explicitly rejected)
                if isinstance(result.response, NackResponse):
                    logger.warning(
                        "NACK received: cmd=0x%02X, error=%s",
                        result.response.nacked_cmd_id,
                        result.response.error_name,
                    )
                    return result

            except TransportError as e:
                logger.error("Transport error (attempt %d): %s", attempt, e)
                if attempt == self._config.max_retries:
                    return SendResult(
                        success=False,
                        error=str(e),
                        attempts=attempt,
                        latency_ms=(time.monotonic() - t_start) * 1000,
                    )

            # Wait before retry (exponential backoff)
            if attempt < self._config.max_retries:
                wait = 0.1 * (2 ** (attempt - 1))
                logger.info("Retrying in %.1f s...", wait)
                time.sleep(wait)

        return SendResult(
            success=False,
            error=f"No ACK after {self._config.max_retries} attempts",
            attempts=self._config.max_retries,
        )

    def _send_and_receive(
        self,
        frame: bytes,
        expect_ack: bool,
        attempt: int,
    ) -> SendResult:
        """Send frame and read response (single attempt)."""
        with self._lock:
            if self._serial is None or not self._serial.is_open:
                raise TransportError("Serial port is closed")

            try:
                # Clear input buffer before sending
                self._serial.reset_input_buffer()

                # Transmit
                self._serial.write(frame)
                self._serial.flush()
                logger.debug(
                    "TX [%d bytes] (attempt %d/%d): %s",
                    len(frame),
                    attempt,
                    self._config.max_retries,
                    frame.hex(),
                )

                if not expect_ack:
                    return SendResult(success=True)

                # Receive response
                response_frame = self._read_frame()
                if response_frame is None:
                    return SendResult(
                        success=False,
                        error="ACK timeout",
                    )

                # Deserialize response
                response = self._deserializer.deserialize(response_frame)

                if isinstance(response, AckResponse):
                    logger.debug("ACK received for cmd 0x%02X", response.acked_cmd_id)
                    return SendResult(success=True, response=response)
                else:
                    return SendResult(success=False, response=response)

            except serial.SerialException as e:
                self._state = TransportState.ERROR
                raise TransportError(f"Serial I/O error: {e}") from e
            except (FrameError, SerializationError) as e:
                return SendResult(success=False, error=f"Response parse error: {e}")

    def _read_frame(self) -> Optional[bytes]:
        """
        Read a complete frame from the serial port.

        Hunts for SOF byte, then reads until EOF or timeout.

        Returns:
            Complete frame bytes, or None on timeout.
        """
        if self._serial is None:
            return None

        # Hunt for SOF
        deadline = time.monotonic() + self._config.ack_timeout_s
        buf = bytearray()
        found_sof = False

        while time.monotonic() < deadline:
            byte = self._serial.read(1)
            if not byte:
                continue  # Timeout on this read, but overall deadline not hit

            b = byte[0]

            if not found_sof:
                if b == SOF:
                    buf.append(b)
                    found_sof = True
                # else: discard noise before SOF
            else:
                buf.append(b)
                if b == EOF:
                    logger.debug("RX [%d bytes]: %s", len(buf), buf.hex())
                    return bytes(buf)

        logger.debug("Read frame timeout after %.1f s", self._config.ack_timeout_s)
        return None

    def __enter__(self) -> "SerialTransport":
        self.connect()
        return self

    def __exit__(self, *args) -> None:
        self.disconnect()
