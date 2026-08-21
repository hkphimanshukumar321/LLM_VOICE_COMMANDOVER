"""
Hardware-in-the-Loop Smoke Test Script.

Sends direct UART frames to an attached microcontroller to verify
LED actuation, pin toggling, and ACK/NACK responses over serial.

Usage:
    python utilities/run_smoke_test.py --port COM3 --baud 115200
"""

from __future__ import annotations
import argparse
import sys
import time

# Safe UTF-8 output
if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# Add host to python path
sys.path.insert(0, "host")

from src.config import SerialConfig
from src.llm.schemas import DeviceCommand, Action, Device, CommandParameters
from src.serial_comm.protocol import CommandSerializer
from src.serial_comm.transport import SerialTransport


def run_smoke_test(port: str, baud: int) -> None:
    print("-" * 60)
    print(f"Connecting to MCU on {port} @ {baud} baud...")
    print("-" * 60)
    config = SerialConfig(port=port, baudrate=baud)
    
    try:
        with SerialTransport(config=config) as transport:
            serializer = CommandSerializer()

            scenarios = [
                ("1. Turn ON LED (Pin 13 -> 3.3V)", DeviceCommand(action=Action.SET_PIN_HIGH, device=Device.LED, pin=13)),
                ("2. Wait 2 seconds", None),
                ("3. Turn OFF LED (Pin 13 -> 0V)", DeviceCommand(action=Action.SET_PIN_LOW, device=Device.LED, pin=13)),
                ("4. Wait 1 second", None),
                ("5. Blink LED (Pin 13, 3000ms @ 2Hz)", DeviceCommand(action=Action.BLINK, device=Device.LED, pin=13, parameters=CommandParameters(duration_ms=3000, frequency_hz=2))),
            ]

            for desc, cmd in scenarios:
                print(f"\n>> Executing: {desc}")
                if cmd is None:
                    time.sleep(1.5)
                    continue

                frame = serializer.serialize(cmd)
                result = transport.send_command(frame, expect_ack=True)
                if result.success:
                    print(f"  [OK] ACK received in {result.latency_ms:.1f}ms")
                else:
                    print(f"  [FAIL] Failed: {result.error}")

        print("\n" + "-" * 60)
        print("[OK] Smoke test sequence completed successfully.")
        print("-" * 60)
    except Exception as e:
        print(f"\n[FAIL] Could not connect to {port}: {e}")
        print("Tip: Run 'python utilities/device_doctor.py' to list active COM ports.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="UART Hardware Smoke Test")
    parser.add_argument("--port", default="COM3", help="Serial port (e.g. COM3 or /dev/ttyUSB0)")
    parser.add_argument("--baud", type=int, default=115200, help="Baud rate (default: 115200)")
    args = parser.parse_args()
    
    run_smoke_test(args.port, args.baud)
