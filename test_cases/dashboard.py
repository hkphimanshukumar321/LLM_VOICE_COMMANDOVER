"""
Dashboard Server — Real-Time Voice Control Dashboard.

Serves a rich colorful web UI and handles voice commands via WebSocket.
The browser shows:
  - Real-time speech transcription
  - LLM intent parsing results
  - Camera LED status (ON/OFF with visual indicator)
  - Command history with timestamps

Architecture:
  Browser (HTML/CSS/JS) ←WebSocket→ Python Server ← Vosk STT ← Microphone

Usage:
    python test_cases/dashboard.py
    Then open http://localhost:8765 in your browser.
"""

from __future__ import annotations
import asyncio
import json
import sys
import time
import threading
import os
from pathlib import Path
from http.server import HTTPServer, SimpleHTTPRequestHandler
from functools import partial

if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).parent.parent / "host"))

from src.config import LLMConfig
from src.llm.schemas import Action, DeviceCommand
from src.llm.intent_parser import IntentParser
from src.serial_comm.protocol import CommandSerializer
from src.serial_comm.framing import parse_frame

# ── Camera LED Controller ────────────────────────────────────────

camera_lock = threading.Lock()
camera_instance = None
led_state = False


def camera_on():
    global camera_instance, led_state
    with camera_lock:
        if led_state:
            return
        try:
            import cv2
            camera_instance = cv2.VideoCapture(0)
            if camera_instance.isOpened():
                camera_instance.read()
            led_state = True
        except Exception:
            led_state = True  # Simulated


def camera_off():
    global camera_instance, led_state
    with camera_lock:
        if not led_state:
            return
        try:
            if camera_instance is not None:
                camera_instance.release()
                camera_instance = None
        except Exception:
            pass
        led_state = False


def camera_toggle():
    if led_state:
        camera_off()
    else:
        camera_on()


def camera_blink(duration_s=3.0, freq_hz=2.0):
    interval = 1.0 / (freq_hz * 2)
    cycles = int(duration_s * freq_hz * 2)
    for _ in range(cycles):
        camera_toggle()
        time.sleep(interval)
    camera_off()


# ── Process voice command ────────────────────────────────────────

parser = IntentParser(config=LLMConfig())


def process_command(text: str) -> dict:
    """Process text through the full pipeline and return results."""
    t_start = time.perf_counter()

    # Try rule-based parser first (instant, no Ollama needed)
    cmd = parser.parse_without_llm(text)
    parse_method = "Rule-Based"

    # Fall back to LLM if rule-based couldn't match
    if cmd is None:
        cmd = parser.parse(text)
        parse_method = "LLM (Ollama)"

    t_llm = time.perf_counter()

    # Serialize to binary frame
    frame = CommandSerializer.serialize(cmd)
    parsed = parse_frame(frame)

    # Execute action
    action_result = "NOP"
    if cmd.action == Action.SET_PIN_HIGH:
        camera_on()
        action_result = "LED ON"
    elif cmd.action == Action.SET_PIN_LOW:
        camera_off()
        action_result = "LED OFF"
    elif cmd.action == Action.TOGGLE_PIN:
        camera_toggle()
        action_result = f"LED {'ON' if led_state else 'OFF'}"
    elif cmd.action == Action.BLINK:
        dur = cmd.parameters.duration_ms / 1000.0 if cmd.parameters.duration_ms > 0 else 3.0
        freq = cmd.parameters.frequency_hz if cmd.parameters.frequency_hz > 0 else 2.0
        threading.Thread(target=camera_blink, args=(dur, freq), daemon=True).start()
        action_result = "BLINKING"
    elif cmd.action == Action.NOP:
        action_result = "NOP"

    t_end = time.perf_counter()

    hex_frame = " ".join(f"{b:02X}" for b in frame)

    return {
        "type": "command_result",
        "transcription": text,
        "action": str(cmd.action.value),
        "device": str(cmd.device.value),
        "pin": cmd.pin,
        "duration_ms": cmd.parameters.duration_ms,
        "frequency_hz": cmd.parameters.frequency_hz,
        "binary_frame": hex_frame,
        "frame_size": len(frame),
        "crc": f"0x{parsed.crc:04X}",
        "action_result": action_result,
        "led_state": led_state,
        "llm_latency_ms": round((t_llm - t_start) * 1000),
        "total_latency_ms": round((t_end - t_start) * 1000),
        "timestamp": time.strftime("%H:%M:%S"),
    }


# ── WebSocket Server ─────────────────────────────────────────────

connected_clients = set()


async def ws_handler(websocket):
    connected_clients.add(websocket)
    print(f"[WS] Client connected ({len(connected_clients)} total)")
    try:
        async for message in websocket:
            data = json.loads(message)
            if data.get("type") == "voice_command":
                text = data.get("text", "").strip()
                if text:
                    print(f"[WS] Processing: \"{text}\"")
                    result = await asyncio.get_event_loop().run_in_executor(
                        None, process_command, text
                    )
                    for client in connected_clients:
                        await client.send(json.dumps(result))

            elif data.get("type") == "status_request":
                await websocket.send(json.dumps({
                    "type": "status",
                    "led_state": led_state,
                }))
    except Exception as e:
        print(f"[WS] Client error: {e}")
    finally:
        connected_clients.discard(websocket)
        print(f"[WS] Client disconnected ({len(connected_clients)} total)")


# ── HTTP Server for the Dashboard HTML ───────────────────────────

class DashboardHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, directory=None, **kwargs):
        super().__init__(*args, directory=directory, **kwargs)

    def do_GET(self):
        if self.path == "/" or self.path == "/index.html":
            self.path = "/dashboard.html"
        return super().do_GET()

    def log_message(self, format, *args):
        pass  # Suppress HTTP access logs


def start_http_server(port: int = 8765):
    """Serve the dashboard HTML file."""
    directory = str(Path(__file__).parent)
    handler = partial(DashboardHandler, directory=directory)
    server = HTTPServer(("localhost", port), handler)
    print(f"[HTTP] Dashboard serving at http://localhost:{port}")
    server.serve_forever()


# ── Main ─────────────────────────────────────────────────────────

async def main():
    print("=" * 60)
    print("  Bhavana Voice Controller - Real-Time Dashboard")
    print("=" * 60)

    # Start HTTP server in background thread
    http_thread = threading.Thread(target=start_http_server, args=(8765,), daemon=True)
    http_thread.start()

    # Start WebSocket server
    try:
        import websockets
    except ImportError:
        print("[ERROR] websockets package not installed.")
        print("  Run: pip install websockets")
        sys.exit(1)

    ws_server = await websockets.serve(ws_handler, "localhost", 8766)
    print(f"[WS] WebSocket server at ws://localhost:8766")
    print(f"\n>>> Open http://localhost:8765 in your browser <<<\n")

    await asyncio.Future()  # Run forever


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        camera_off()
        print("\n[EXIT] Dashboard stopped.")
