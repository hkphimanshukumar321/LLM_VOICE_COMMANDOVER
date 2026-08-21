# 🧪 Test Cases — Voice-to-Hardware Verification Suite

This folder contains end-to-end test scenarios that verify the full Bhavana Voice Controller pipeline **on your PC without needing an STM32 microcontroller**.

Instead of toggling a GPIO pin on a microcontroller, these tests toggle your **laptop camera** (the camera LED turns ON/OFF as a visual indicator).

---

## 📂 Directory Map

| File | Purpose |
|------|---------|
| `flashlight_test.py` | Voice → LLM → Camera LED toggle (standalone CLI test) |
| `pipeline_runner.py` | Full end-to-end pipeline orchestrator with logging |
| `dashboard.py` | WebSocket backend for the real-time UI dashboard |
| `dashboard.html` | Rich colorful browser UI showing speech, intent, and LED status |
| `run_test.ps1` | One-click Windows script to launch everything |
| `run_test.sh` | One-click Linux/macOS script |

---

## 🚀 Quick Start

### Option 1: One-Click Launch (Recommended)

**Windows:**
```powershell
powershell -ExecutionPolicy Bypass -File test_cases/run_test.ps1
```

**Linux/macOS:**
```bash
chmod +x test_cases/run_test.sh
./test_cases/run_test.sh
```

### Option 2: Manual Step-by-Step

```bash
# 1. Install extra test dependencies
pip install opencv-python websockets

# 2. Start Ollama (if not already running)
ollama serve

# 3a. Run CLI flashlight test
python test_cases/flashlight_test.py

# 3b. OR run the rich dashboard UI
python test_cases/dashboard.py
# Then open http://localhost:8765 in your browser
```

---

## 🎙️ Voice Commands to Try

| Say This | Expected Result |
|----------|----------------|
| "Turn on the light" | Camera LED turns ON (green indicator) |
| "Switch off the LED" | Camera LED turns OFF (red indicator) |
| "Toggle the light" | Camera LED toggles state |
| "Blink the LED" | Camera LED blinks rapidly |
| "What time is it?" | Ignored as NOP (no action) |

---

## ⚠️ Notes

- The **camera LED** on your laptop acts as a stand-in for the STM32 GPIO pin.
- When OpenCV opens the camera (`cv2.VideoCapture(0)`), the camera indicator LED physically turns ON.
- When released, the LED turns OFF.
- This proves the entire pipeline works: **Speech → STT → LLM → Intent → Action**.
- On desktops without a built-in camera, the test falls back to a **console-based simulated LED**.
