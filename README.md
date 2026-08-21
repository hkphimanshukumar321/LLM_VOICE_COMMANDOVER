# 🎤 Bhavana RTOS — Voice-Commanded LLM-to-LED Controller

> **Speak a command → LLM understands intent → UART transmits → Microcontroller toggles GPIO → LED turns ON at 3.3V**

An enterprise-grade, end-to-end voice-controlled embedded system that bridges **Python** (laptop) and **Embedded C** (microcontroller) through a custom **binary UART protocol** with CRC-16 integrity checks.

---

## 📋 Table of Contents

- [Architecture Overview](#architecture-overview)
- [System Flow — Step by Step](#system-flow--step-by-step)
- [Technology Stack](#technology-stack)
- [Project Structure](#project-structure)
- [How the Language Bridge Works](#how-the-language-bridge-works)
- [UART Binary Protocol Specification](#uart-binary-protocol-specification)
- [LLM Intent Extraction](#llm-intent-extraction)
- [Firmware Design](#firmware-design)
- [Setup & Installation](#setup--installation)
- [Running the System](#running-the-system)
- [Testing](#testing)
- [Hardware Requirements](#hardware-requirements)
- [Roadmap](#roadmap)

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        LAPTOP  (Python 3.10)                           │
│                                                                         │
│  ┌──────────┐    ┌───────────────┐    ┌──────────────┐    ┌──────────┐ │
│  │ 🎤 Mic    │───▶│  Vosk STT     │───▶│  Ollama LLM  │───▶│ Pydantic │ │
│  │ PyAudio  │    │  (Offline)    │    │  Phi-4-mini  │    │ Validate │ │
│  └──────────┘    └───────────────┘    └──────────────┘    └────┬─────┘ │
│                                                                │       │
│                          ┌─────────────────────────────────────┘       │
│                          ▼                                             │
│               ┌─────────────────────┐    ┌─────────────────────┐       │
│               │  Binary Serializer  │───▶│  PySerial UART TX   │       │
│               │  CRC-16 + Framing   │    │  115200 baud        │       │
│               └─────────────────────┘    └──────────┬──────────┘       │
└──────────────────────────────────────────────────────┼──────────────────┘
                                                       │
                                          USB-UART Cable (TX/RX)
                                                       │
┌──────────────────────────────────────────────────────┼──────────────────┐
│                     MICROCONTROLLER  (Embedded C)     │                  │
│                       STM32F103 / Blue Pill           │                  │
│                                                       ▼                  │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────────────────┐   │
│  │  UART RX ISR │───▶│  Ring Buffer │───▶│  State Machine Parser    │   │
│  │  USART1->DR  │    │  256 bytes   │    │  SOF→LEN→DATA→CRC→EOF   │   │
│  └──────────────┘    └──────────────┘    └────────────┬─────────────┘   │
│                                                       │                  │
│                                                       ▼                  │
│                                          ┌────────────────────────┐     │
│                                          │  Command Dispatcher    │     │
│                                          │  SET_PIN_HIGH → GPIO   │     │
│                                          └────────────┬───────────┘     │
│                                                       │                  │
│                                                       ▼                  │
│                                          ┌────────────────────────┐     │
│                                          │  GPIO Register Write   │     │
│                                          │  GPIOC->BSRR = 1<<13  │     │
│                                          │  Pin 13 → 3.3V HIGH   │     │
│                                          └────────────┬───────────┘     │
│                                                       │                  │
│                                                       ▼                  │
│                                                  🔴 LED ON              │
└──────────────────────────────────────────────────────────────────────────┘
```

---

## System Flow — Step by Step

| Step | Layer | What Happens | Language |
|------|-------|-------------|----------|
| 1 | **Audio** | Microphone captures PCM audio (16kHz, mono, 16-bit) | Python |
| 2 | **VAD** | Energy-threshold gate filters silence (avoids sending noise to LLM) | Python |
| 3 | **STT** | Vosk transcribes speech to text: `"turn on the LED"` | Python |
| 4 | **LLM** | Ollama + Phi-4-mini extracts intent → `{"action":"SET_PIN_HIGH","device":"LED","pin":13}` | Python |
| 5 | **Validation** | Pydantic validates JSON schema, rejects bad pins/actions | Python |
| 6 | **Serialize** | `DeviceCommand` → binary frame: `[0xAA][02][0x01][0x0D][CRC16][0x55]` | Python |
| 7 | **UART TX** | PySerial writes frame bytes over USB-UART cable at 115200 baud | Python |
| 8 | **UART RX ISR** | `USART1_IRQHandler` reads `USART1->DR`, stores byte in ring buffer | C |
| 9 | **Parse** | State machine assembles frame, validates CRC-16, extracts command | C |
| 10 | **Dispatch** | Command dispatcher maps opcode `0x01` → `GPIO_SetPinHigh(13)` | C |
| 11 | **Register Write** | `GPIOC->BSRR = (1 << 13)` — atomic set, single ARM instruction | C |
| 12 | **Hardware** | Pin 13 voltage rises to **3.3V**, current flows through 220Ω → LED → GND | Physics |
| 13 | **ACK** | MCU sends ACK frame back to host confirming execution | C → Python |

---

## Technology Stack

| Component | Technology | Why |
|-----------|-----------|-----|
| **Speech-to-Text** | [Vosk](https://alphacephei.com/vosk/) | Offline, real-time, low-latency, runs on CPU |
| **LLM Engine** | [Ollama](https://ollama.com/) + Phi-4-mini (3.8B, Q4_K_M) | Offline, ~4GB RAM, deterministic JSON output |
| **Schema Validation** | [Pydantic v2](https://docs.pydantic.dev/) | Type-safe JSON parsing with rich error messages |
| **Serial Communication** | [PySerial](https://pyserial.readthedocs.io/) | Industry-standard UART library for Python |
| **Audio Capture** | [PyAudio](https://people.csail.mit.edu/hubert/pyaudio/) | Cross-platform microphone access |
| **Microcontroller** | STM32F103C8T6 (Blue Pill) | $3, ARM Cortex-M3, 72MHz, 20KB RAM |
| **Test Framework** | [pytest](https://pytest.org/) (Python) / [Unity](http://www.throwtheswitch.org/unity) (C) | Enterprise-standard testing |

---

## Project Structure

```
bhavana_rtos/
│
├── .gitignore
├── README.md                          ← You are here
├── requirements.txt
│
├── host/                              # 🖥️ Laptop-side Python application
│   ├── pyproject.toml
│   ├── src/
│   │   ├── config.py                  # Central configuration (env-overridable)
│   │   ├── main.py                    # Pipeline orchestrator
│   │   ├── stt/
│   │   │   ├── audio_capture.py       # Mic stream + VAD energy gate
│   │   │   └── engine.py              # Vosk STT abstraction
│   │   ├── llm/
│   │   │   ├── schemas.py             # Pydantic DeviceCommand models
│   │   │   ├── client.py              # Ollama HTTP client w/ retries
│   │   │   └── intent_parser.py       # Prompt engineering + JSON extraction
│   │   └── serial_comm/
│   │       ├── framing.py             # CRC-16, byte-stuffing, frame build/parse
│   │       ├── protocol.py            # Command serializer / deserializer
│   │       └── transport.py           # PySerial transport with ACK/NACK
│   └── tests/
│       ├── test_schemas.py            # 19 tests
│       ├── test_intent_parser.py      # 18 tests
│       ├── test_protocol.py           # 26 tests
│       ├── test_transport.py          # 8 tests
│       ├── test_stt_engine.py         # 11 tests
│       └── test_integration.py        # 27 tests  → Total: 109 tests ✅
│
└── firmware/                          # 🔧 Microcontroller C code
    └── src/
        ├── main.c                     # Super-loop + command dispatch
        ├── uart_driver.c / .h         # ISR + ring buffer
        ├── command_parser.c / .h      # State machine frame parser
        ├── gpio_controller.c / .h     # BSRR-based GPIO pin control
        └── crc16.c / .h               # CRC-16/CCITT (matches Python)
```

---

## How the Language Bridge Works

Python and C run on **different hardware** (laptop vs MCU). They cannot call each other's functions. The bridge is a **physical USB-UART cable** carrying **binary bytes**.

### The 5-Layer Translation Stack

```
Layer 5  │  "turn on the LED"              │  Human language (speech)
─────────┼─────────────────────────────────┼───────────────────────────
Layer 4  │  {"action":"SET_PIN_HIGH",...}   │  JSON  (Python ↔ Ollama)
─────────┼─────────────────────────────────┼───────────────────────────
Layer 3  │  DeviceCommand(pin=13)          │  Pydantic object  (Python)
─────────┼─────────────────────────────────┼───────────────────────────
Layer 2  │  [AA][02][01][0D][CRC16][55]    │  Binary frame  (Python → C)
─────────┼─────────────────────────────────┼───────────────────────────
Layer 1  │  USART1->DR = 0x0D             │  Register byte  (C / ISR)
─────────┼─────────────────────────────────┼───────────────────────────
Layer 0  │  GPIOC->BSRR = (1<<13)         │  Voltage on pin  (Hardware)
```

**Layer 2 is the contract.** Both Python and C implement the same binary frame format and CRC-16 algorithm. If the CRC matches, the frame is trusted.

---

## UART Binary Protocol Specification

### Frame Format

```
┌──────┬──────┬────────┬─────────────────────┬───────┬──────┐
│ SOF  │ LEN  │ CMD_ID │     PAYLOAD         │ CRC16 │ EOF  │
│ 0xAA │ 1B   │ 1B     │   0..252 bytes      │ 2B    │ 0x55 │
└──────┴──────┴────────┴─────────────────────┴───────┴──────┘
       │◄────────── CRC covers this ─────────►│
```

### Command Opcodes

| Opcode | Name | Payload | Description |
|--------|------|---------|-------------|
| `0x01` | `SET_PIN_HIGH` | `[pin: u8]` | Set GPIO pin HIGH → 3.3V → LED ON |
| `0x02` | `SET_PIN_LOW` | `[pin: u8]` | Set GPIO pin LOW → 0V → LED OFF |
| `0x03` | `TOGGLE_PIN` | `[pin: u8]` | Toggle GPIO pin |
| `0x04` | `READ_PIN` | `[pin: u8]` | Read pin state |
| `0x05` | `BLINK` | `[pin, duration_ms, freq_hz]` | Blink at frequency |
| `0x06` | `ACK` | `[acked_cmd_id]` | MCU acknowledges command |
| `0x07` | `NACK` | `[cmd_id, error_code]` | MCU rejects command |
| `0xFF` | `NOP` | `[]` | Heartbeat / no-op |

### Integrity

- **CRC-16/CCITT** (polynomial `0x1021`, init `0xFFFF`) over `[LEN..PAYLOAD]`
- **Byte-stuffing**: SOF (`0xAA`), EOF (`0x55`), and ESCAPE (`0x7D`) in payload are escaped with `[0x7D, byte ^ 0x20]`
- **ACK/NACK**: Every command gets a response. Host retries 3× on timeout.

---

## LLM Intent Extraction

### Model

**Phi-4-mini (3.8B parameters, Q4_K_M quantized)** via Ollama

- Runs 100% offline on CPU
- ~4 GB RAM required
- Response latency: 1-3 seconds
- Temperature: 0.0 (deterministic)

### Prompt

The LLM receives a system prompt defining valid actions, devices, and pin mappings, then returns structured JSON:

```json
{
  "action": "SET_PIN_HIGH",
  "device": "LED",
  "pin": 13,
  "parameters": { "duration_ms": 0, "frequency_hz": 0 }
}
```

### Fallback

A **rule-based parser** handles common patterns (`"turn on the LED"`, `"switch off relay"`) without calling the LLM — useful for testing or when Ollama is unavailable.

---

## Firmware Design

### ISR + Ring Buffer (Producer-Consumer)

```
USART1_IRQHandler (ISR)          main() loop (Consumer)
        │                               │
        ▼                               ▼
  Read USART1->DR ──▶ Ring Buffer ──▶ State Machine Parser
  Clear error flags    (256 bytes)     │
                       volatile        ▼
                                    Command Dispatcher
                                       │
                                       ▼
                                    GPIO_SetPinHigh(13)
                                       │
                                       ▼
                                    GPIOC->BSRR = (1<<13)
                                       │
                                       ▼
                                    Pin 13 = 3.3V → LED ON
```

### Key Design Decisions

| Decision | Rationale |
|----------|-----------|
| **BSRR for GPIO** | Atomic set/reset — no read-modify-write race |
| **Power-of-2 buffer** | Bit-masking (`& 0xFF`) instead of modulo — faster |
| **`volatile` indices** | Prevents compiler from caching head/tail across ISR boundary |
| **Error flag clearing** | ORE/FE/NE/PE flags cleared in ISR to prevent interrupt storms |
| **WFI in main loop** | Low-power idle — CPU sleeps until next UART byte |

---

## Setup & Installation

### Prerequisites

- Python 3.10+
- [Ollama](https://ollama.com/download) installed
- USB microphone
- (For hardware testing) STM32 Blue Pill + USB-UART adapter + ST-Link

### 1. Clone & Install Python Dependencies

```bash
git clone https://github.com/hkphimanshukumar321/LLM_VOICE_COMMANDOVER.git
cd LLM_VOICE_COMMANDOVER

# Option A: pip
pip install -r requirements.txt

# Option B: editable install with dev deps
cd host
pip install -e ".[dev]"
```

### 2. Install & Pull LLM Model

```bash
# Install Ollama (Windows)
winget install Ollama.Ollama

# Pull the model (~2.3 GB download)
ollama pull phi4-mini
```

### 3. Download Vosk Model

Download `vosk-model-en-us-0.22-lgraph` (~128 MB) from [Vosk Models](https://alphacephei.com/vosk/models) and extract to `host/models/`.

---

## Running the System

```bash
# Terminal 1: Start Ollama server
ollama serve

# Terminal 2: Run the voice controller
cd host
python -m src.main
```

Speak a command like **"turn on the LED"** and watch the pipeline process it.

### Environment Variable Overrides

| Variable | Default | Description |
|----------|---------|-------------|
| `BHAVANA_SERIAL_PORT` | `COM3` | Serial port for UART |
| `BHAVANA_BAUD_RATE` | `115200` | UART baud rate |
| `BHAVANA_LLM_MODEL` | `phi4-mini` | Ollama model name |
| `BHAVANA_OLLAMA_URL` | `http://localhost:11434` | Ollama server URL |
| `BHAVANA_VOSK_MODEL` | `models/vosk-model-en-us-0.22-lgraph` | Vosk model path |
| `BHAVANA_LOG_LEVEL` | `INFO` | Logging level |

---

## Testing

```bash
cd host

# Run all 109 tests
python -m pytest tests/ -v

# Run with coverage
python -m pytest tests/ --cov=src --cov-report=term-missing

# Run a specific test file
python -m pytest tests/test_protocol.py -v
```

### Test Breakdown

| Suite | Tests | Coverage |
|-------|-------|----------|
| Schema validation | 19 | Enums, pin ranges, JSON roundtrip |
| Intent parser | 18 | LLM mock, JSON extraction, retries, fallback |
| Protocol & framing | 26 | CRC-16, byte-stuffing, frame roundtrip |
| Serial transport | 8 | Connect, ACK, timeout, retry |
| STT engine | 11 | Energy/VAD, error handling |
| Integration (E2E) | 27 | Full pipeline with mocks |
| **Total** | **109** | **All passing ✅** |

---

## Hardware Requirements

| Item | Qty | ~Cost | Notes |
|------|-----|-------|-------|
| STM32F103C8T6 (Blue Pill) | 1 | $3 | ARM Cortex-M3, 72MHz |
| ST-Link V2 (clone) | 1 | $3 | Programmer / debugger |
| USB-UART adapter (CP2102) | 1 | $2 | Laptop ↔ MCU bridge |
| LED (red, 3mm/5mm) | 5 | $0.50 | Output indicator |
| 220Ω resistor | 5 | $0.20 | Current limiting |
| Breadboard + jumpers | 1 set | $3 | Prototyping |
| USB microphone | 1 | $5-15 | Audio input |
| **Total** | | **~$17-27** | |

---

## Roadmap

- [x] Phase 0 — Project scaffolding & config
- [x] Phase 1 — Speech-to-Text (Vosk)
- [x] Phase 2 — LLM intent extraction (Ollama + Phi-4-mini)
- [x] Phase 3 — UART binary protocol (Python side)
- [x] Phase 4 — Firmware (ISR, ring buffer, parser, GPIO)
- [x] Phase 5 — Pipeline orchestrator & integration tests
- [ ] Phase 6 — Firmware C unit tests (Unity framework)
- [ ] Phase 7 — Hardware integration testing
- [ ] Phase 8 — Multi-device support (relay, buzzer, motor)
- [ ] Phase 9 — Web dashboard / TUI for monitoring

---

## License

MIT

---

*Built with 🎤 voice, 🧠 LLM, and ⚡ bare-metal register writes.*
