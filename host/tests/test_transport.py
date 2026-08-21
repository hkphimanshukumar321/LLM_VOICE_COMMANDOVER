"""
Tests for the serial transport layer.
"""

import pytest
from unittest.mock import MagicMock, patch, PropertyMock
import serial

from src.serial_comm.transport import (
    SerialTransport,
    TransportError,
    TransportState,
    SendResult,
)
from src.serial_comm.framing import build_frame
from src.serial_comm.protocol import CommandOpcode
from src.config import SerialConfig


@pytest.fixture
def mock_serial():
    """Create a mock serial.Serial object."""
    mock = MagicMock(spec=serial.Serial)
    mock.is_open = True
    return mock


@pytest.fixture
def transport():
    """Create a transport with test config."""
    config = SerialConfig(port="COM99", baudrate=115200, max_retries=2, ack_timeout_s=0.5)
    return SerialTransport(config=config)


class TestTransportConnection:
    """Tests for connect/disconnect lifecycle."""

    def test_initial_state_disconnected(self, transport):
        assert transport.state == TransportState.DISCONNECTED
        assert not transport.is_connected

    @patch("src.serial_comm.transport.serial.Serial")
    def test_connect_success(self, mock_serial_cls, transport):
        mock_instance = MagicMock()
        mock_instance.is_open = True
        mock_serial_cls.return_value = mock_instance

        transport.connect()
        assert transport.state == TransportState.CONNECTED
        assert transport.is_connected

    @patch("src.serial_comm.transport.serial.Serial")
    def test_connect_failure(self, mock_serial_cls, transport):
        mock_serial_cls.side_effect = serial.SerialException("Port not found")

        with pytest.raises(TransportError, match="Failed to open"):
            transport.connect()
        assert transport.state == TransportState.ERROR

    @patch("src.serial_comm.transport.serial.Serial")
    def test_disconnect(self, mock_serial_cls, transport):
        mock_instance = MagicMock()
        mock_instance.is_open = True
        mock_serial_cls.return_value = mock_instance

        transport.connect()
        transport.disconnect()
        assert transport.state == TransportState.DISCONNECTED


class TestSendCommand:
    """Tests for frame transmission and ACK handling."""

    def test_send_not_connected(self, transport):
        frame = build_frame(0x01, b"\x0D")
        result = transport.send_command(frame)
        assert not result.success
        assert "Not connected" in result.error

    @patch("src.serial_comm.transport.serial.Serial")
    def test_send_with_ack(self, mock_serial_cls, transport):
        """Successful send → ACK received."""
        mock_ser = MagicMock()
        mock_ser.is_open = True

        # Build the expected ACK frame
        ack_frame = build_frame(CommandOpcode.ACK, b"\x01")

        # Mock read to return ACK bytes one at a time
        read_idx = 0
        def mock_read(size=1):
            nonlocal read_idx
            if read_idx < len(ack_frame):
                byte = bytes([ack_frame[read_idx]])
                read_idx += 1
                return byte
            return b""

        mock_ser.read = mock_read
        mock_serial_cls.return_value = mock_ser

        transport.connect()
        frame = build_frame(0x01, b"\x0D")
        result = transport.send_command(frame, expect_ack=True)
        assert result.success

    @patch("src.serial_comm.transport.serial.Serial")
    def test_send_no_ack_expected(self, mock_serial_cls, transport):
        """Send without expecting ACK."""
        mock_ser = MagicMock()
        mock_ser.is_open = True
        mock_serial_cls.return_value = mock_ser

        transport.connect()
        frame = build_frame(0x01, b"\x0D")
        result = transport.send_command(frame, expect_ack=False)
        assert result.success

    @patch("src.serial_comm.transport.serial.Serial")
    def test_send_timeout(self, mock_serial_cls, transport):
        """No response from MCU → timeout after retries."""
        mock_ser = MagicMock()
        mock_ser.is_open = True
        mock_ser.read.return_value = b""  # Always timeout
        mock_serial_cls.return_value = mock_ser

        transport.connect()
        frame = build_frame(0x01, b"\x0D")
        result = transport.send_command(frame, expect_ack=True)
        assert not result.success
        assert result.attempts == 2  # max_retries


class TestContextManager:
    """Tests for context manager usage."""

    @patch("src.serial_comm.transport.serial.Serial")
    def test_context_manager(self, mock_serial_cls):
        mock_ser = MagicMock()
        mock_ser.is_open = True
        mock_serial_cls.return_value = mock_ser

        config = SerialConfig(port="COM99")
        with SerialTransport(config=config) as t:
            assert t.is_connected
        # After exit, should be disconnected
        assert not t.is_connected
