"""
Device Doctor — Hardware & Software Health Diagnostic Tool.

Checks:
1. Python environment & required library versions
2. Audio input (microphone detection & PCM read test)
3. Ollama server connection & phi-4-mini model availability
4. Vosk offline speech model availability
5. Serial ports (detects available USB-UART COM/TTY devices)

Usage:
    python utilities/device_doctor.py
"""

from __future__ import annotations
import importlib
import os
import sys
from pathlib import Path

# Ensure UTF-8 output on Windows consoles
if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def check_python_environment() -> bool:
    print("-" * 60)
    print("[1] Checking Python Environment & Dependencies")
    print("-" * 60)
    print(f"Python Version: {sys.version.split()[0]} ({sys.executable})")

    required_pkgs = [
        ("pydantic", "2.0"),
        ("serial", "3.5"),
        ("httpx", "0.27.0"),
        ("vosk", "0.3.45"),
        ("pyaudio", "0.2.14"),
        ("pytest", "8.0"),
    ]

    all_passed = True
    for mod_name, min_ver in required_pkgs:
        try:
            mod = importlib.import_module(mod_name)
            ver = getattr(mod, "__version__", "installed")
            print(f"  [OK] {mod_name:<12} : {ver}")
        except ImportError:
            print(f"  [FAIL] {mod_name:<12} : NOT INSTALLED (Required >={min_ver})")
            all_passed = False

    return all_passed


def check_audio_hardware() -> bool:
    print("\n" + "-" * 60)
    print("[2] Checking Audio Hardware (Microphone)")
    print("-" * 60)

    try:
        import pyaudio
        p = pyaudio.PyAudio()
        info = p.get_default_input_device_info()
        print(f"  Default Input Device: {info.get('name')} (Index: {info.get('index')})")
        print(f"  Sample Rate: {int(info.get('defaultSampleRate', 0))} Hz")
        print(f"  Channels   : {info.get('maxInputChannels')}")

        # Quick capture test
        stream = p.open(
            format=pyaudio.paInt16,
            channels=1,
            rate=16000,
            input=True,
            frames_per_buffer=1024,
        )
        data = stream.read(1024, exception_on_overflow=False)
        stream.stop_stream()
        stream.close()
        p.terminate()

        if len(data) == 2048:
            print("  [OK] Audio capture read test passed (1024 samples @ 16kHz)")
            return True
        else:
            print("  [WARN] Audio captured unexpected buffer size")
            return False

    except Exception as e:
        print(f"  [FAIL] Audio Hardware Error: {e}")
        return False


def check_ollama_server() -> bool:
    print("\n" + "-" * 60)
    print("[3] Checking Ollama LLM Server")
    print("-" * 60)

    try:
        import httpx
        url = os.getenv("BHAVANA_OLLAMA_URL", "http://localhost:11434")
        resp = httpx.get(f"{url}/api/tags", timeout=3.0)
        if resp.status_code == 200:
            models = resp.json().get("models", [])
            model_names = [m.get("name") for m in models]
            print(f"  [OK] Ollama server reachable at {url}")
            print(f"  Available models: {', '.join(model_names) if model_names else 'None'}")

            target_model = os.getenv("BHAVANA_LLM_MODEL", "phi4-mini")
            found = any(target_model in m for m in model_names)
            if found:
                print(f"  [OK] Target model '{target_model}' is pulled and ready")
                return True
            else:
                print(f"  [WARN] Target model '{target_model}' not found. Run: ollama pull {target_model}")
                return False
        else:
            print(f"  [FAIL] Ollama returned HTTP status {resp.status_code}")
            return False

    except Exception as e:
        print("  [FAIL] Ollama Server Not Reachable!")
        print("     To start Ollama, run: ollama serve")
        print(f"     Details: {e}")
        return False


def check_vosk_model() -> bool:
    print("\n" + "-" * 60)
    print("[4] Checking Vosk STT Model")
    print("-" * 60)

    model_path = Path(os.getenv("BHAVANA_VOSK_MODEL", "host/models/vosk-model-en-us-0.22-lgraph"))
    alt_path = Path("host/models")

    if model_path.exists() and model_path.is_dir():
        print(f"  [OK] Vosk model found at: {model_path}")
        return True
    elif alt_path.exists() and any(alt_path.iterdir()):
        sub = list(alt_path.iterdir())[0]
        print(f"  [OK] Vosk model found at: {sub}")
        return True
    else:
        print(f"  [WARN] Vosk model directory missing at '{model_path}'")
        print("     To auto-download, run: python utilities/download_vosk_model.py")
        return False


def check_serial_ports() -> bool:
    print("\n" + "-" * 60)
    print("[5] Checking Serial (UART) Ports")
    print("-" * 60)

    try:
        import serial.tools.list_ports
        ports = list(serial.tools.list_ports.comports())
        if ports:
            print(f"  Found {len(ports)} serial port(s):")
            for p in ports:
                print(f"  -> {p.device:<10} : {p.description} [{p.hwid}]")
            print("  [OK] Serial interface hardware available")
            return True
        else:
            print("  [WARN] No serial / COM ports detected. Connect USB-UART bridge (CP2102/CH340/ST-Link).")
            return False
    except Exception as e:
        print(f"  [FAIL] Serial port query error: {e}")
        return False


def main():
    print("=" * 60)
    print("  Bhavana RTOS - Device Doctor Diagnostic Suite")
    print("=" * 60)

    p1 = check_python_environment()
    p2 = check_audio_hardware()
    p3 = check_ollama_server()
    p4 = check_vosk_model()
    p5 = check_serial_ports()

    print("\n" + "=" * 60)
    print("  Diagnostic Summary")
    print("=" * 60)
    print(f"  1. Dependencies     : {'[OK] READY' if p1 else '[FAIL] MISSING PKGS'}")
    print(f"  2. Microphone       : {'[OK] READY' if p2 else '[FAIL] CHECK MIC'}")
    print(f"  3. Ollama Server    : {'[OK] READY' if p3 else '[WARN] START OLLAMA'}")
    print(f"  4. Vosk Model       : {'[OK] READY' if p4 else '[WARN] DOWNLOAD MODEL'}")
    print(f"  5. Serial Ports     : {'[OK] DETECTED' if p5 else '[WARN] NO MCU PLUGGED'}")
    print("=" * 60)


if __name__ == "__main__":
    main()
