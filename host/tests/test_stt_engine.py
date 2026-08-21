"""
Tests for the STT engine module.
"""

import pytest
from unittest.mock import MagicMock, patch
from pathlib import Path

from src.stt.engine import VoskSTT, STTEngineError, TranscriptionResult
from src.stt.audio_capture import AudioCapture
from src.config import STTConfig


class TestTranscriptionResult:
    """Tests for TranscriptionResult dataclass."""

    def test_empty_result(self):
        result = TranscriptionResult(text="")
        assert result.is_empty
        assert not result.is_final

    def test_whitespace_only_is_empty(self):
        result = TranscriptionResult(text="   ")
        assert result.is_empty

    def test_non_empty_result(self):
        result = TranscriptionResult(text="turn on the LED", confidence=0.95, is_final=True)
        assert not result.is_empty
        assert result.is_final
        assert result.confidence == 0.95


class TestVoskSTT:
    """Tests for VoskSTT engine."""

    def test_feed_before_load_raises(self):
        stt = VoskSTT()
        with pytest.raises(STTEngineError, match="Model not loaded"):
            stt.feed(b"\x00" * 4096)

    def test_finalize_before_load_raises(self):
        stt = VoskSTT()
        with pytest.raises(STTEngineError, match="Model not loaded"):
            stt.finalize()

    def test_missing_model_raises(self):
        config = STTConfig(model_path="/nonexistent/model/path")
        stt = VoskSTT(config)
        with pytest.raises(STTEngineError, match="not found"):
            stt.load_model()

    def test_is_loaded_initially_false(self):
        stt = VoskSTT()
        assert not stt.is_loaded


class TestAudioCapture:
    """Tests for AudioCapture utility methods."""

    def test_compute_energy_empty(self):
        assert AudioCapture.compute_energy(b"") == 0.0

    def test_compute_energy_silence(self):
        """All-zero PCM should have zero energy."""
        silence = b"\x00" * 4096
        assert AudioCapture.compute_energy(silence) == 0.0

    def test_compute_energy_loud(self):
        """Max-amplitude PCM should have high energy."""
        import struct
        # 2048 samples of max amplitude (32767)
        loud = struct.pack(f"<{2048}h", *([32767] * 2048))
        energy = AudioCapture.compute_energy(loud)
        assert energy > 30000

    def test_is_speech_silence(self):
        config = STTConfig(silence_threshold=300.0)
        capture = AudioCapture(config)
        silence = b"\x00" * 4096
        assert not capture.is_speech(silence)

    def test_is_speech_loud(self):
        import struct
        config = STTConfig(silence_threshold=300.0)
        capture = AudioCapture(config)
        loud = struct.pack(f"<{2048}h", *([10000] * 2048))
        assert capture.is_speech(loud)
