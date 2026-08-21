"""
Pipeline Runner — Full End-to-End Pipeline Orchestrator.

Runs all pipeline stages in sequence with detailed timing and logging:
  Stage 1: Audio Capture + VAD
  Stage 2: Vosk STT Transcription
  Stage 3: Ollama LLM Intent Extraction
  Stage 4: Pydantic Schema Validation
  Stage 5: Binary Frame Serialization
  Stage 6: Action Execution (Camera LED / Console)

Usage:
    python test_cases/pipeline_runner.py
    python test_cases/pipeline_runner.py --text-mode
"""

from __future__ import annotations
import sys
import time
import struct
from pathlib import Path

if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).parent.parent / "host"))

from src.config import LLMConfig
from src.llm.schemas import Action, DeviceCommand
from src.llm.intent_parser import IntentParser
from src.serial_comm.framing import build_frame, crc16_ccitt
from src.serial_comm.protocol import CommandSerializer, CommandOpcode


def format_hex(data: bytes) -> str:
    """Format bytes as hex string with spacing."""
    return " ".join(f"{b:02X}" for b in data)


def run_pipeline_step(text: str, parser: IntentParser, step_num: int) -> None:
    """Run the full pipeline for a single text input."""

    print(f"\n{'='*60}")
    print(f"  Pipeline Run #{step_num}")
    print(f"  Input: \"{text}\"")
    print(f"{'='*60}")

    # ── Stage 1: Input ──────────────────────────────────────
    t0 = time.perf_counter()
    print(f"\n  [Stage 1] Input Text")
    print(f"    Transcription: \"{text}\"")
    print(f"    Length: {len(text)} chars")

    # ── Stage 2: LLM Intent Extraction ──────────────────────
    t1 = time.perf_counter()
    print(f"\n  [Stage 2] LLM Intent Extraction (Ollama)")

    cmd = parser.parse(text)
    t2 = time.perf_counter()

    print(f"    Action : {cmd.action}")
    print(f"    Device : {cmd.device}")
    print(f"    Pin    : {cmd.pin}")
    print(f"    Params : duration={cmd.parameters.duration_ms}ms, freq={cmd.parameters.frequency_hz}Hz")
    print(f"    Latency: {(t2-t1)*1000:.0f} ms")

    # ── Stage 3: Schema Validation ──────────────────────────
    print(f"\n  [Stage 3] Pydantic Schema Validation")
    json_str = cmd.model_dump_json(indent=2)
    print(f"    Valid JSON:")
    for line in json_str.split("\n"):
        print(f"      {line}")
    print(f"    is_actionable: {cmd.is_actionable}")
    print(f"    is_nop       : {cmd.is_nop}")

    # ── Stage 4: Binary Serialization ───────────────────────
    t3 = time.perf_counter()
    print(f"\n  [Stage 4] Binary Frame Serialization")

    frame = CommandSerializer.serialize(cmd)
    opcode = CommandSerializer.get_opcode(cmd.action)
    t4 = time.perf_counter()

    print(f"    Opcode  : 0x{opcode:02X} ({cmd.action})")
    print(f"    Frame   : [{format_hex(frame)}]")
    print(f"    Size    : {len(frame)} bytes")
    print(f"    SOF     : 0x{frame[0]:02X}")
    print(f"    EOF     : 0x{frame[-1]:02X}")

    # Extract CRC from frame for display
    # CRC region = everything between SOF and EOF (unstuffed)
    inner = frame[1:-1]  # Strip SOF and EOF
    print(f"    Payload : [{format_hex(inner)}]")
    print(f"    Latency : {(t4-t3)*1000:.2f} ms")

    # ── Stage 5: CRC Verification ───────────────────────────
    print(f"\n  [Stage 5] CRC-16/CCITT Cross-Verification")
    # Re-parse the frame to verify CRC
    from src.serial_comm.framing import parse_frame
    try:
        parsed = parse_frame(frame)
        print(f"    CRC Match : YES")
        print(f"    CRC Value : 0x{parsed.crc:04X}")
        print(f"    Cmd ID    : 0x{parsed.cmd_id:02X}")
        print(f"    Payload   : [{format_hex(parsed.payload)}]")
    except Exception as e:
        print(f"    CRC Match : FAILED ({e})")

    # ── Stage 6: Action Result ──────────────────────────────
    t_total = time.perf_counter() - t0
    print(f"\n  [Stage 6] Execution Result")
    if cmd.action == Action.SET_PIN_HIGH:
        print(f"    ACTION: GPIO Pin {cmd.pin} -> HIGH (3.3V) -> LED ON")
    elif cmd.action == Action.SET_PIN_LOW:
        print(f"    ACTION: GPIO Pin {cmd.pin} -> LOW (0V) -> LED OFF")
    elif cmd.action == Action.TOGGLE_PIN:
        print(f"    ACTION: GPIO Pin {cmd.pin} -> TOGGLE")
    elif cmd.action == Action.BLINK:
        print(f"    ACTION: GPIO Pin {cmd.pin} -> BLINK {cmd.parameters.duration_ms}ms @ {cmd.parameters.frequency_hz}Hz")
    elif cmd.action == Action.NOP:
        print(f"    ACTION: NOP (No Operation)")
    else:
        print(f"    ACTION: {cmd.action}")

    print(f"\n  Total Pipeline Latency: {t_total*1000:.0f} ms")
    print(f"{'='*60}")


def main():
    print("=" * 60)
    print("  Bhavana Voice Controller - Pipeline Runner")
    print("=" * 60)

    llm_config = LLMConfig()
    parser = IntentParser(config=llm_config)

    # Predefined test scenarios
    test_inputs = [
        "turn on the LED",
        "switch off the light",
        "toggle the LED",
        "blink the LED for 3 seconds",
        "what time is it",
    ]

    if "--text-mode" in sys.argv:
        print("\nInteractive mode. Type commands (or 'quit' to exit):\n")
        step = 1
        while True:
            try:
                text = input(f"[Run #{step}] > ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if text.lower() in ("quit", "exit", "q"):
                break
            if text:
                run_pipeline_step(text, parser, step)
                step += 1
    else:
        print(f"\nRunning {len(test_inputs)} predefined test scenarios...\n")
        for i, text in enumerate(test_inputs, 1):
            run_pipeline_step(text, parser, i)
            time.sleep(0.5)

    print("\n[DONE] Pipeline runner complete.")


if __name__ == "__main__":
    main()
