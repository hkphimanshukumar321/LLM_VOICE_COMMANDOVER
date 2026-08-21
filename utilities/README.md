# 🧰 Bhavana RTOS Utilities & Initialization Guide

Welcome to the **Bhavana Voice Controller Utilities Suite**. This folder contains all the tools and scripts required to bootstrap, diagnose, test, and run the voice-commanded LLM-to-GPIO hardware pipeline on any host device (Windows, Linux, macOS, or Raspberry Pi).

---

## 📂 Utilities Directory Map

| File | Purpose | Platform |
|---|---|---|
| [`audit.md`](file:///c:/Users/hkphi/OneDrive/Desktop/bhavana_rtos/utilities/audit.md) | Full system audit report, verification matrix, & safety checks | All |
| [`device_doctor.py`](file:///c:/Users/hkphi/OneDrive/Desktop/bhavana_rtos/utilities/device_doctor.py) | Comprehensive diagnostic health check (Mic, Ollama, Vosk, Serial, Deps) | Cross-platform |
| [`bootstrap.ps1`](file:///c:/Users/hkphi/OneDrive/Desktop/bhavana_rtos/utilities/bootstrap.ps1) | One-click Windows initializer (installs deps, Ollama, Phi-4-mini, Vosk) | Windows |
| [`bootstrap.sh`](file:///c:/Users/hkphi/OneDrive/Desktop/bhavana_rtos/utilities/bootstrap.sh) | One-click POSIX initializer | Linux / macOS |
| [`download_vosk_model.py`](file:///c:/Users/hkphi/OneDrive/Desktop/bhavana_rtos/utilities/download_vosk_model.py) | Auto-downloader for lightweight offline speech model (~40 MB) | Cross-platform |
| [`run_pipeline.ps1`](file:///c:/Users/hkphi/OneDrive/Desktop/bhavana_rtos/utilities/run_pipeline.ps1) | One-click launcher with auto-Ollama startup & COM configuration | Windows |
| [`run_pipeline.sh`](file:///c:/Users/hkphi/OneDrive/Desktop/bhavana_rtos/utilities/run_pipeline.sh) | POSIX one-click launcher | Linux / macOS |
| [`test_all.ps1`](file:///c:/Users/hkphi/OneDrive/Desktop/bhavana_rtos/utilities/test_all.ps1) | Runs all 109 automated tests with code coverage report | Windows |
| [`run_smoke_test.py`](file:///c:/Users/hkphi/OneDrive/Desktop/bhavana_rtos/utilities/run_smoke_test.py) | Hardware-in-the-loop (HIL) direct serial actuator & ACK verification | Cross-platform |

---

## 🚀 Step-by-Step: Initializing on a New Machine

### Step 1: One-Click Bootstrap

Run the bootstrap script corresponding to your operating system. It will automatically check Python, install all dependencies from `requirements.txt`, install Ollama, pull `phi4-mini`, and download the offline Vosk speech recognition model:

#### On Windows (PowerShell):
```powershell
powershell -ExecutionPolicy Bypass -File utilities/bootstrap.ps1
```

#### On Linux / macOS / Raspberry Pi:
```bash
chmod +x utilities/bootstrap.sh
./utilities/bootstrap.sh
```

---

### Step 2: Run Diagnostics with Device Doctor

Check that your microphone, Ollama server, Vosk models, and COM ports are detected properly:
```bash
python utilities/device_doctor.py
```

Expected output:
```
  Diagnostic Summary
============================================================
  1. Dependencies     : ✅ READY
  2. Microphone       : ✅ READY
  3. Ollama Server    : ✅ READY
  4. Vosk Model       : ✅ READY
  5. Serial Ports     : ✅ DETECTED
============================================================
```

---

### Step 3: Run the Automated Test Suite

Verify that all 109 unit and integration tests pass:
```bash
# Windows
powershell -ExecutionPolicy Bypass -File utilities/test_all.ps1

# Or standard cross-platform pytest
python -m pytest host/tests/ -v --tb=short
```

---

### Step 4: Test Microcontroller Hardware (HIL Smoke Test)

Plug your STM32 / Arduino / ESP32 board into USB, then run the direct hardware actuator test:
```bash
# Windows (specifying your COM port)
python utilities/run_smoke_test.py --port COM3 --baud 115200

# Linux (specifying your tty port)
python3 utilities/run_smoke_test.py --port /dev/ttyUSB0 --baud 115200
```
This tests:
1. `SET_PIN_HIGH (0x01)` on Pin 13 ➔ LED turns ON at 3.3V
2. `SET_PIN_LOW (0x02)` on Pin 13 ➔ LED turns OFF
3. `BLINK (0x05)` on Pin 13 for 3000ms @ 2 Hz ➔ LED blinks
4. Verifies binary CRC-16 calculation and ACK reception

---

### Step 5: Start the Full Voice Controller Pipeline

Launch the continuous voice-controlled pipeline:

#### Windows:
```powershell
powershell -ExecutionPolicy Bypass -File utilities/run_pipeline.ps1 -Port COM3 -Baud 115200
```

#### Linux / macOS:
```bash
chmod +x utilities/run_pipeline.sh
./utilities/run_pipeline.sh /dev/ttyUSB0 115200
```

#### Spoken Commands to Try:
- 🎙️ *"Turn on the LED"*
- 🎙️ *"Switch off the light"*
- 🎙️ *"Toggle the LED"*
- 🎙️ *"Blink the LED for 5 seconds"*
- 🎙️ *"What time is it?"* ➔ Discarded safely as `NOP`
