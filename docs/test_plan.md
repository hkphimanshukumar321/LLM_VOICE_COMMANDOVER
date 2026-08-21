# Test & Validation Plan

## 1. Test Architecture

The testing strategy is structured into three tiers:
1. **Unit Testing**: Tests components in isolation with mocks.
2. **Integration Testing**: Verifies cross-module data flow (STT ➔ LLM ➔ Protocol Serialization).
3. **Smoke & Hardware-in-the-Loop (HIL) Testing**: End-to-end verification against real hardware.

---

## 2. Test Suites Summary

| Test File | Target Module | Scope |
|---|---|---|
| `tests/test_schemas.py` | `src/llm/schemas.py` | Pydantic model validation, boundaries, enum safety |
| `tests/test_intent_parser.py` | `src/llm/intent_parser.py` | Prompt parsing, Markdown fence extraction, retries, rule fallback |
| `tests/test_protocol.py` | `src/serial_comm/` | CRC-16 vectors, byte-stuffing roundtrips, serializer, frame builder |
| `tests/test_transport.py` | `src/serial_comm/transport.py` | Serial port connect/disconnect, ACK reception, timeout recovery |
| `tests/test_stt_engine.py` | `src/stt/` | VAD calculation, audio energy thresholds, Vosk exception handling |
| `tests/test_integration.py` | Full Pipeline | End-to-end intent-to-frame flow, CRC cross-verification |

---

## 3. Running Automated Tests

```bash
cd host
python -m pytest tests/ -v --tb=short
```

---

## 4. Manual Hardware Verification (HIL) Checklist

1. Connect STM32 Blue Pill to USB-UART (PA9=TX, PA10=RX, GND=GND).
2. Connect external LED with 220Ω current limiting resistor to PC13.
3. Start local Ollama runtime: `ollama serve`.
4. Launch host script: `python -m src.main`.
5. Speak `"Turn on the LED"`:
   - Check CLI log indicates: `Action: SET_PIN_HIGH, Device: LED, Pin: 13`.
   - Check oscilloscope / multimeter shows **3.3V** on PC13.
   - Verify LED lights up.
   - Verify ACK returned within 100ms.
