# System Architecture Specification

## 1. Executive Summary

Bhavana Voice Controller is an enterprise-grade voice-controlled hardware actuation pipeline. The system translates spoken natural language into low-latency, deterministic embedded hardware register actions without relying on third-party cloud APIs.

```
[Spoken Voice] ──▶ [Vosk STT] ──▶ [Ollama LLM (Phi-4-mini)] ──▶ [Binary Serializer]
                                                                        │
                                                                   [USB-UART]
                                                                        │
[3.3V LED ON] ◀── [BSRR Register] ◀── [GPIO API] ◀── [State Machine Parser] ◀── [UART RX ISR]
```

---

## 2. Layered Architecture

### 2.1 Host Layer (Python 3.10+)
- **Audio Capture Subsystem (`src/stt/audio_capture.py`)**: 
  - Streams 16 kHz, 16-bit mono PCM via PyAudio callback queue.
  - Energy-threshold Voice Activity Detection (VAD) prevents noise/silence propagation.
- **Speech-to-Text Subsystem (`src/stt/engine.py`)**:
  - Implements `STTEngine` protocol.
  - Offloads speech frames to local Kaldi-based Vosk speech models.
- **LLM Intent Extraction (`src/llm/intent_parser.py` & `src/llm/client.py`)**:
  - Issues local HTTP requests to Ollama runtime hosting Phi-4-mini (3.8B, Q4_K_M).
  - Enforces JSON structured responses and maps ambiguous utterances to `NOP`.
- **Command Validation (`src/llm/schemas.py`)**:
  - Pydantic models validate action, device target, pin bounds (`0-255`), and timing parameters.
- **Binary Framing & Transport (`src/serial_comm/`)**:
  - Packs struct fields, adds CRC-16/CCITT checksums, handles byte-stuffing, and sends over PySerial with ACK/NACK validation and timeout retry logic.

### 2.2 Microcontroller Firmware Layer (Embedded C99)
- **UART Driver (`firmware/src/uart_driver.c`)**:
  - Interrupt-driven `USART1_IRQHandler` pushes incoming bytes into a 256-byte circular ring buffer.
  - Clears `ORE`, `FE`, `NE`, `PE` error flags to prevent ISR storming.
- **State Machine Parser (`firmware/src/command_parser.c`)**:
  - State progression: `IDLE` ➔ `GOT_SOF` ➔ `GOT_LEN` ➔ `RECEIVING` ➔ `GOT_CRC_HI` ➔ `GOT_CRC_LO` ➔ `VALIDATE`.
  - Reconstructs escaped byte-stuffed bytes and validates the 16-bit CRC against local calculations.
- **GPIO Hardware Controller (`firmware/src/gpio_controller.c`)**:
  - Direct atomic register write into `GPIOC->BSRR` to drive Pin 13 HIGH (3.3V) or LOW (0V).
- **Command Dispatcher (`firmware/src/main.c`)**:
  - Evaluates verified opcodes, executes GPIO calls, and transmits structured binary ACK / NACK frames back to the host.

---

## 3. Data Integrity & Reliability

1. **Deterministic Execution**: Zero dynamic memory allocation (`malloc`) on the firmware side.
2. **Atomic Register Operations**: Direct manipulation of `BSRR` ensures atomic pin changes without read-modify-write race conditions.
3. **Cross-Language CRC Match**: Both Python and C execute the identical CCITT-16 (Polynomial `0x1021`, init `0xFFFF`) algorithm.
4. **Resilience to Line Noise**: Frame-hunting state machine ignores garbage bytes before `SOF (0xAA)`.
