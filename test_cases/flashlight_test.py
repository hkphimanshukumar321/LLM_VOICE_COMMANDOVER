"""
Flashlight Test — Voice-Controlled Camera LED Toggle.

This test replaces the STM32 GPIO with your laptop camera LED:
  - "Turn on the LED"  → Opens camera → camera LED physically turns ON
  - "Turn off the LED" → Releases camera → camera LED turns OFF
  - "Toggle the LED"   → Toggles camera state
  - "Blink the LED"    → Rapid on/off blink cycle

Proves the full pipeline works: Mic → Vosk STT → Ollama LLM → Intent → Action

Usage:
    python test_cases/flashlight_test.py
    python test_cases/flashlight_test.py --no-camera   # Simulated mode (no cam)
"""

from __future__ import annotations
import argparse
import json
import sys
import time
import threading
from pathlib import Path

# Safe UTF-8 output
if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# Add host source to path
sys.path.insert(0, str(Path(__file__).parent.parent / "host"))

from src.config import LLMConfig, STTConfig
from src.llm.schemas import Action, Device, DeviceCommand
from src.llm.intent_parser import IntentParser

# ── Camera LED Controller ────────────────────────────────────────


class CameraLED:
    """
    Controls the laptop camera LED as a GPIO substitute.

    When cv2.VideoCapture(0) is opened, the camera indicator LED
    physically turns ON. When released, it turns OFF.
    This is a real hardware actuation — not a simulation.
    """

    def __init__(self, use_camera: bool = True):
        self._camera = None
        self._is_on = False
        self._use_camera = use_camera
        self._cv2 = None

        if use_camera:
            try:
                import cv2
                self._cv2 = cv2
                print("[Camera LED] OpenCV loaded. Camera LED control enabled.")
            except ImportError:
                print("[Camera LED] OpenCV not installed. Falling back to simulation.")
                print("  Install with: pip install opencv-python")
                self._use_camera = False

    @property
    def is_on(self) -> bool:
        return self._is_on

    def turn_on(self) -> None:
        """Open camera → LED turns ON."""
        if self._is_on:
            return

        if self._use_camera and self._cv2 is not None:
            self._camera = self._cv2.VideoCapture(0)
            if self._camera.isOpened():
                # Read one frame to fully activate the camera pipeline
                self._camera.read()
                self._is_on = True
                print("[Camera LED] >>> LED ON (Camera LED activated) <<<")
            else:
                print("[Camera LED] Warning: Could not open camera.")
                self._is_on = True  # Still mark as on for logic flow
        else:
            self._is_on = True
            print("[Simulated LED] >>> LED ON <<<")

    def turn_off(self) -> None:
        """Release camera → LED turns OFF."""
        if not self._is_on:
            return

        if self._use_camera and self._camera is not None:
            self._camera.release()
            self._camera = None
            self._is_on = False
            print("[Camera LED] >>> LED OFF (Camera released) <<<")
        else:
            self._is_on = False
            print("[Simulated LED] >>> LED OFF <<<")

    def toggle(self) -> None:
        """Toggle camera LED state."""
        if self._is_on:
            self.turn_off()
        else:
            self.turn_on()

    def blink(self, duration_s: float = 3.0, freq_hz: float = 2.0) -> None:
        """Blink the camera LED."""
        interval = 1.0 / (freq_hz * 2)
        cycles = int(duration_s * freq_hz * 2)
        print(f"[Camera LED] Blinking for {duration_s}s at {freq_hz}Hz...")
        for i in range(cycles):
            self.toggle()
            time.sleep(interval)
        self.turn_off()

    def cleanup(self) -> None:
        """Release camera resources."""
        if self._camera is not None:
            self._camera.release()
        self._is_on = False


# ── Command Executor ─────────────────────────────────────────────


def execute_command(cmd: DeviceCommand, led: CameraLED) -> str:
    """Execute a parsed DeviceCommand against the camera LED."""
    action_name = cmd.action

    if action_name == Action.SET_PIN_HIGH:
        led.turn_on()
        return "LED ON"

    elif action_name == Action.SET_PIN_LOW:
        led.turn_off()
        return "LED OFF"

    elif action_name == Action.TOGGLE_PIN:
        led.toggle()
        return f"LED {'ON' if led.is_on else 'OFF'}"

    elif action_name == Action.BLINK:
        dur = cmd.parameters.duration_ms / 1000.0 if cmd.parameters.duration_ms > 0 else 3.0
        freq = cmd.parameters.frequency_hz if cmd.parameters.frequency_hz > 0 else 2.0
        led.blink(dur, freq)
        return "BLINK COMPLETE"

    elif action_name == Action.NOP:
        return "NOP (No hardware action)"

    else:
        return f"UNKNOWN ACTION: {action_name}"


# ── STT Integration ─────────────────────────────────────────────


def run_stt_loop(parser: IntentParser, led: CameraLED) -> None:
    """Continuous speech recognition loop using Vosk."""
    try:
        from src.stt.engine import VoskSTT
        from src.stt.audio_capture import AudioCapture
    except ImportError:
        print("[ERROR] Vosk or PyAudio not installed.")
        print("  Run: pip install vosk pyaudio")
        return

    stt_config = STTConfig()
    stt = VoskSTT(stt_config)

    try:
        stt.load_model()
    except Exception as e:
        print(f"[ERROR] Failed to load Vosk model: {e}")
        print("  Run: python utilities/download_vosk_model.py")
        return

    capture = AudioCapture(stt_config)

    print("\n" + "=" * 60)
    print("  VOICE COMMAND MODE ACTIVE")
    print("  Speak commands like: 'Turn on the LED', 'Switch off'")
    print("  Press Ctrl+C to exit")
    print("=" * 60 + "\n")

    try:
        capture.start()
        while True:
            audio_chunk = capture.get_chunk(timeout=0.5)
            if audio_chunk is None:
                continue

            if not capture.is_speech(audio_chunk):
                continue

            result = stt.feed(audio_chunk)
            if result and not result.is_empty:
                text = result.text.strip()
                print(f"\n[STT] Heard: \"{text}\"")

                # Parse intent via LLM
                cmd = parser.parse(text)
                print(f"[LLM] Intent: action={cmd.action}, device={cmd.device}, pin={cmd.pin}")

                # Execute
                status = execute_command(cmd, led)
                print(f"[EXEC] Result: {status}")

    except KeyboardInterrupt:
        print("\n\n[EXIT] Stopping voice capture...")
    finally:
        capture.stop()
        led.cleanup()


# ── Fallback Interactive Mode ────────────────────────────────────


def run_interactive_mode(parser: IntentParser, led: CameraLED) -> None:
    """Type commands manually when microphone/Vosk are not available."""
    print("\n" + "=" * 60)
    print("  INTERACTIVE TEXT MODE (No microphone needed)")
    print("  Type commands like: 'turn on the LED'")
    print("  Type 'quit' to exit")
    print("=" * 60 + "\n")

    while True:
        try:
            text = input("[You] > ").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if text.lower() in ("quit", "exit", "q"):
            break

        if not text:
            continue

        # Try rule-based first (no LLM needed)
        cmd = parser.parse_without_llm(text)
        if cmd is None:
            # Try LLM
            cmd = parser.parse(text)

        print(f"[LLM] Intent: action={cmd.action}, device={cmd.device}, pin={cmd.pin}")

        status = execute_command(cmd, led)
        print(f"[EXEC] Result: {status}\n")

    led.cleanup()
    print("[EXIT] Goodbye.")


# ── Main ────────────────────────────────────────────────────────


def main():
    arg_parser = argparse.ArgumentParser(description="Voice-Controlled Camera Flashlight Test")
    arg_parser.add_argument("--no-camera", action="store_true", help="Use simulated LED instead of camera")
    arg_parser.add_argument("--text-mode", action="store_true", help="Type commands instead of speaking")
    args = arg_parser.parse_args()

    print("=" * 60)
    print("  Bhavana Voice Controller - Camera Flashlight Test")
    print("=" * 60)

    # Initialize camera LED
    led = CameraLED(use_camera=not args.no_camera)

    # Initialize LLM intent parser
    llm_config = LLMConfig()
    parser = IntentParser(config=llm_config)

    if args.text_mode:
        run_interactive_mode(parser, led)
    else:
        try:
            run_stt_loop(parser, led)
        except Exception as e:
            print(f"\n[WARN] Voice mode unavailable ({e}). Falling back to text mode.")
            run_interactive_mode(parser, led)


if __name__ == "__main__":
    main()
