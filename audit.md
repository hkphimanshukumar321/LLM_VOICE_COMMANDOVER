# 🔍 System Architecture Function Call Audit: Bhavana RTOS

> **Comprehensive End-to-End Call Graph, Execution Flow, and Function Call Audit Matrix**  
> *Bridging Voice Command Processing (Python) to Bare-Metal Register Writes (Embedded C)*

---

## 📑 Table of Contents

1. [System Architecture Overview](#1-system-architecture-overview)
2. [End-to-End Execution Flow (Chronological Sequence)](#2-end-to-end-execution-flow-chronological-sequence)
3. [Component Call Graph & Interaction Diagrams](#3-component-call-graph--interaction-diagrams)
4. [Layer-by-Layer Function Call Audit](#4-layer-by-layer-function-call-audit)
   - [Layer 1: Audio Capture & VAD (PyAudio)](#layer-1-audio-capture--vad-pyaudio)
   - [Layer 2: Speech-to-Text Engine (Vosk)](#layer-2-speech-to-text-engine-vosk)
   - [Layer 3: LLM Intent Parsing & Validation (Ollama + Pydantic)](#layer-3-llm-intent-parsing--validation-ollama--pydantic)
   - [Layer 4: Binary Protocol Serialization & Framing (CRC-16 + Byte Stuffing)](#layer-4-binary-protocol-serialization--framing-crc-16--byte-stuffing)
   - [Layer 5: Serial Transport & ACK/NACK Handling (PySerial)](#layer-5-serial-transport--acknack-handling-pyserial)
   - [Layer 6: Firmware UART RX Interrupt & Ring Buffer (STM32 USART1 ISR)](#layer-6-firmware-uart-rx-interrupt--ring-buffer-stm32-usart1-isr)
   - [Layer 7: Firmware State Machine Parser & CRC Validation](#layer-7-firmware-state-machine-parser--crc-validation)
   - [Layer 8: Command Dispatcher & Register-Level GPIO Control](#layer-8-command-dispatcher--register-level-gpio-control)
   - [Layer 9: Return ACK Path (MCU → Host)](#layer-9-return-ack-path-mcu--host)
5. [Comprehensive Function Audit Matrix](#5-comprehensive-function-audit-matrix)
6. [Data Transformation Pipeline](#6-data-transformation-pipeline)
7. [Concurrency, Timing, and Safety Analysis](#7-concurrency-timing-and-safety-analysis)

---

## 1. System Architecture Overview

As specified in `README.md`, the Bhavana RTOS system connects human voice to physical microcontroller hardware across **two independent computing environments**:
1. **Host Computer (Python 3.10)**: Real-time audio stream acquisition, Voice Activity Detection (VAD), Vosk speech recognition, Ollama/Phi-4-mini intent inference, Pydantic data validation, and CRC-16 binary frame packaging.
2. **Embedded Microcontroller (STM32F103 ARM Cortex-M3 in C)**: Interrupt-driven UART reception into a volatile lock-free ring buffer, finite state machine frame parser with byte-unstuffing and CRC-16 check, command dispatch, and atomic GPIO register manipulation via `BSRR`.

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│                                   HOST SYSTEM (PYTHON 3.10)                                      │
│                                                                                                  │
│  [ Microphone ] ──▶ [ AudioCapture ] ──▶ [ VoskSTT ] ──▶ [ IntentParser ] ──▶ [ Serializer ]     │
│     (PyAudio)          (VAD Gate)        (Offline)       (Ollama Phi-4-mini)   (CRC16 + Frame)   │
│                                                                                      │           │
│                                                                                      ▼           │
│                                                                             [ SerialTransport ]  │
│                                                                                (PySerial TX)     │
└──────────────────────────────────────────────────┬───────────────────────────────────────────────┘
                                                   │ Physical USB-UART (115200 Baud, 8N1)
                                                   ▼
┌──────────────────────────────────────────────────┴───────────────────────────────────────────────┐
│                                  FIRMWARE (EMBEDDED C / STM32)                                   │
│                                                                                                  │
│  [ USART1 ISR ] ──▶ [ RingBuffer ] ──▶ [ Parser State Machine ] ──▶ [ Dispatcher ] ──▶ [ GPIO ]  │
│    (USART1->DR)       (256 Bytes)        (Unstuffing + CRC16)         (Opcode Map)    (BSRR Set) │
│                                                                                          │       │
│                                                                                          ▼       │
│                                                                                     [ 🔴 LED ]   │
│                                                                                     (3.3V HIGH)  │
└──────────────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. End-to-End Execution Flow (Chronological Sequence)

The lifecycle of a single voice command (e.g., *"turn on the LED"*) proceeds through **13 deterministic steps**:

```mermaid
sequenceDiagram
    autonumber
    actor User as 👤 User
    participant Mic as 🎤 PyAudio / AudioCapture
    participant STT as 🗣️ VoskSTT Engine
    participant Main as 🔄 Pipeline (main.py)
    participant LLM as 🧠 IntentParser / Ollama
    participant Ser as 📦 CommandSerializer / Framing
    participant UART_H as 🔌 SerialTransport (Host)
    participant ISR as ⚡ USART1_IRQHandler (MCU)
    participant RB as 🔄 RingBuffer (MCU)
    participant Parser as 🧩 Command Parser (MCU)
    participant Disp as 🎯 Command Dispatcher (MCU)
    participant GPIO as ⚡ GPIO Controller (BSRR)
    participant LED as 🔴 Hardware LED

    User->>Mic: Speaks: "turn on the LED"
    Mic->>Mic: AudioCapture._audio_callback() -> put into Queue
    Main->>Mic: stream() -> yields PCM chunk
    Main->>Mic: compute_energy() & is_speech() [VAD gate]
    Main->>STT: feed(chunk)
    STT->>STT: KaldiRecognizer.AcceptWaveform()
    Main->>STT: finalize() / feed() -> TranscriptionResult("turn on the led")
    Main->>LLM: parse("turn on the led")
    LLM->>LLM: OllamaClient.generate() -> Phi-4-mini JSON output
    LLM->>LLM: DeviceCommand.model_validate_json()
    LLM-->>Main: DeviceCommand(Action.SET_PIN_HIGH, Device.LED, pin=13)
    Main->>Ser: serialize(command)
    Ser->>Ser: build_frame(0x01, payload=[0x0D])
    Ser->>Ser: crc16_ccitt([0x02, 0x01, 0x0D]) -> 0xXXXX
    Ser->>Ser: byte_stuff() -> [0xAA, 0x02, 0x01, 0x0D, CRC_HI, CRC_LO, 0x55]
    Main->>UART_H: send_command(frame, expect_ack=True)
    UART_H->>UART_H: serial.write(frame)
    UART_H-->>ISR: Physical UART transmission (115200 baud)
    ISR->>ISR: Read USART1->DR & clear error flags
    ISR->>RB: RingBuffer_Write(&rx_ring, byte)
    Main->>Parser: [Firmware superloop in main.c]
    Parser->>RB: RingBuffer_Read(&rx_ring, &byte)
    Parser->>Parser: Parser_FeedByte(&parser, byte, &cmd)
    Note over Parser: State Machine: SOF -> LEN -> DATA -> CRC -> EOF
    Parser->>Parser: crc16_ccitt() verification
    Parser-->>Disp: dispatch_command(&cmd)
    Disp->>GPIO: GPIO_SetPinHigh(13)
    GPIO->>GPIO: GPIOC->BSRR = (1 << 13) [Atomic Set]
    GPIO-->>LED: Pin 13 rises to 3.3V (Current flows -> LED ON)
    Disp->>Parser: Parser_SendAck(CMD_SET_PIN_HIGH)
    Parser->>UART_H: UART_TransmitFrame([0xAA, 0x02, 0x06, 0x01, CRC, 0x55])
    UART_H->>UART_H: _read_frame() -> ResponseDeserializer.deserialize()
    UART_H-->>Main: SendResult(success=True, response=AckResponse(0x01))
```

---

## 3. Component Call Graph & Interaction Diagrams

### Host Subsystem Call Graph

```mermaid
graph TD
    subgraph CLI Entry
        main_entry["main() (src/main.py)"]
    end

    subgraph Pipeline Orchestration
        pipe_init["Pipeline.__init__()"]
        pipe_start["Pipeline.start()"]
        pipe_run["Pipeline.run()"]
        pipe_process["Pipeline._process_transcription()"]
        pipe_stop["Pipeline.stop()"]
    end

    subgraph STT Subsystem
        ac_init["AudioCapture.__init__()"]
        ac_start["AudioCapture.start()"]
        ac_stream["AudioCapture.stream()"]
        ac_vad["AudioCapture.is_speech()"]
        ac_energy["AudioCapture.compute_energy()"]
        vosk_load["VoskSTT.load_model()"]
        vosk_feed["VoskSTT.feed()"]
        vosk_finalize["VoskSTT.finalize()"]
    end

    subgraph LLM Intent Subsystem
        intent_parse["IntentParser.parse()"]
        intent_extract["IntentParser._extract_json()"]
        intent_fallback["IntentParser.parse_without_llm()"]
        ollama_avail["OllamaClient.is_available()"]
        ollama_gen["OllamaClient.generate()"]
        pydantic_val["DeviceCommand.model_validate_json()"]
    end

    subgraph Serialization Subsystem
        ser_serialize["CommandSerializer.serialize()"]
        frame_build["framing.build_frame()"]
        frame_crc["framing.crc16_ccitt()"]
        frame_stuff["framing.byte_stuff()"]
    end

    subgraph Serial Transport Subsystem
        trans_conn["SerialTransport.connect()"]
        trans_send["SerialTransport.send_command()"]
        trans_send_recv["SerialTransport._send_and_receive()"]
        trans_read["SerialTransport._read_frame()"]
        trans_deser["ResponseDeserializer.deserialize()"]
        frame_parse["framing.parse_frame()"]
    end

    main_entry --> pipe_init
    main_entry --> pipe_run
    pipe_run --> pipe_start
    pipe_start --> vosk_load
    pipe_start --> ollama_avail
    pipe_start --> trans_conn
    pipe_start --> ac_start

    pipe_run --> ac_stream
    pipe_run --> ac_vad
    ac_vad --> ac_energy
    pipe_run --> vosk_feed
    pipe_run --> vosk_finalize
    pipe_run --> pipe_process

    pipe_process --> intent_parse
    intent_parse --> ollama_gen
    intent_parse --> intent_extract
    intent_parse --> pydantic_val

    pipe_process --> ser_serialize
    ser_serialize --> frame_build
    frame_build --> frame_crc
    frame_build --> frame_stuff

    pipe_process --> trans_send
    trans_send --> trans_send_recv
    trans_send_recv --> trans_read
    trans_send_recv --> trans_deser
    trans_deser --> frame_parse
    pipe_run --> pipe_stop
```

---

### Firmware Subsystem Call Graph

```mermaid
graph TD
    subgraph Reset & Initialization
        m_main["main() (firmware/src/main.c)"]
        gpio_init["GPIO_Controller_Init()"]
        uart_init["UART_Init(115200)"]
        parser_init["Parser_Init()"]
        rb_get["UART_GetRxBuffer()"]
    end

    subgraph Interrupt Service Routines
        isr_uart["USART1_IRQHandler()"]
        isr_systick["SysTick_Handler()"]
    end

    subgraph Superloop Execution
        rb_read["RingBuffer_Read()"]
        parser_feed["Parser_FeedByte()"]
        disp_cmd["dispatch_command()"]
        wfi_sleep["__asm volatile ('wfi')"]
    end

    subgraph Parser & CRC Engine
        c_crc["crc16_ccitt()"]
        c_crc_up["crc16_update()"]
        send_ack["Parser_SendAck()"]
        send_nack["Parser_SendNack()"]
        send_resp["send_response_frame()"]
        uart_tx_frame["UART_TransmitFrame()"]
        uart_tx["UART_Transmit()"]
    end

    subgraph GPIO Hardware Drivers
        gpio_high["GPIO_SetPinHigh()"]
        gpio_low["GPIO_SetPinLow()"]
        gpio_tog["GPIO_TogglePin()"]
        gpio_read["GPIO_ReadPin()"]
        gpio_blink["GPIO_StartBlink()"]
        gpio_tick["GPIO_BlinkTickHandler()"]
        gpio_val["GPIO_IsValidPin()"]
    end

    subgraph Registers
        reg_dr["USART1->DR"]
        reg_sr["USART1->SR"]
        reg_bsrr["GPIOC->BSRR"]
        reg_odr["GPIOC->ODR"]
        reg_crh["GPIOC->CRH"]
    end

    m_main --> gpio_init
    gpio_init --> reg_crh
    m_main --> uart_init
    m_main --> parser_init
    m_main --> rb_get

    isr_uart --> reg_sr
    isr_uart --> reg_dr
    isr_uart --> RingBuffer_Write

    isr_systick --> gpio_tick
    gpio_tick --> gpio_tog

    m_main --> rb_read
    m_main --> parser_feed
    parser_feed --> c_crc
    c_crc --> c_crc_up
    parser_feed --> send_nack
    m_main --> disp_cmd
    m_main --> wfi_sleep

    disp_cmd --> gpio_val
    disp_cmd --> gpio_high
    disp_cmd --> gpio_low
    disp_cmd --> gpio_tog
    disp_cmd --> gpio_read
    disp_cmd --> gpio_blink

    gpio_high --> reg_bsrr
    gpio_low --> reg_bsrr
    gpio_tog --> reg_odr

    disp_cmd --> send_ack
    disp_cmd --> send_nack
    send_ack --> send_resp
    send_nack --> send_resp
    send_resp --> c_crc
    send_resp --> uart_tx_frame
    uart_tx_frame --> uart_tx
    uart_tx --> reg_dr
```

---

## 4. Layer-by-Layer Function Call Audit

### Layer 1: Audio Capture & VAD (PyAudio)
**Source File**: [`host/src/stt/audio_capture.py`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/host/src/stt/audio_capture.py)

| Function | Caller | Callee | Role & Significance |
|---|---|---|---|
| `AudioCapture.__init__(config)` | `Pipeline.__init__` | `queue.Queue()`, `threading.Event()` | Initializes thread-safe queue (capacity 100) and synchronization primitives. |
| `AudioCapture.start()` | `Pipeline.start()` | `pyaudio.PyAudio()`, `PyAudio.open()` | Initializes audio hardware, opens 16kHz 1-channel 16-bit PCM input stream in non-blocking callback mode. |
| `AudioCapture._audio_callback(...)` | PortAudio native OS audio thread | `queue.Queue.put_nowait()` | ISR-equivalent for host OS. Pushes raw audio chunks into FIFO queue; drops overflow gracefully. |
| `AudioCapture.stream(timeout_s)` | `Pipeline.run()` | `queue.Queue.get()` | Generator that yields audio chunks to the main pipeline thread. |
| `AudioCapture.compute_energy(chunk)` | `AudioCapture.is_speech()` | `struct.unpack()` | Computes RMS energy across raw PCM bytes: $\sqrt{\frac{1}{N}\sum s_i^2}$. |
| `AudioCapture.is_speech(chunk)` | `Pipeline.run()` | `AudioCapture.compute_energy()` | Energy threshold gate (VAD). Prevents feeding background silence to STT. |
| `AudioCapture.stop()` | `Pipeline.stop()` | `AudioCapture._cleanup()` | Gracefully stops and terminates PortAudio streams and drains queue. |

---

### Layer 2: Speech-to-Text Engine (Vosk)
**Source File**: [`host/src/stt/engine.py`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/host/src/stt/engine.py)

| Function | Caller | Callee | Role & Significance |
|---|---|---|---|
| `VoskSTT.__init__(config)` | `Pipeline.__init__` | None | Binds model path and configuration. |
| `VoskSTT.load_model()` | `Pipeline.start()` | `vosk.Model()`, `vosk.KaldiRecognizer()` | Loads local acoustic/language model (`vosk-model-en-us-0.22-lgraph`) into memory. |
| `VoskSTT.feed(audio_chunk)` | `Pipeline.run()` | `KaldiRecognizer.AcceptWaveform()`, `json.loads()` | Feeds PCM chunk to Kaldi HMM-DNN recognizer. Returns partial or final `TranscriptionResult`. |
| `VoskSTT.finalize()` | `Pipeline.run()` | `KaldiRecognizer.FinalResult()`, `json.loads()` | Triggered on silence duration timeout to flush remaining acoustic buffers into final text. |
| `VoskSTT._extract_confidence(result)` | `feed()`, `finalize()` | None | Computes mean word confidence score from Kaldi posterior lattice output. |
| `VoskSTT.reset()` | `Pipeline.run()` | `vosk.KaldiRecognizer()` | Resets decoder state graph for the next utterance. |

---

### Layer 3: LLM Intent Parsing & Validation (Ollama + Pydantic)
**Source Files**: [`host/src/llm/intent_parser.py`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/host/src/llm/intent_parser.py), [`host/src/llm/client.py`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/host/src/llm/client.py), [`host/src/llm/schemas.py`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/host/src/llm/schemas.py)

| Function | Caller | Callee | Role & Significance |
|---|---|---|---|
| `OllamaClient.is_available()` | `Pipeline.start()` | `httpx.Client.get('/api/tags')` | Pre-flight health check to verify local Ollama daemon is running. |
| `OllamaClient.generate(prompt, system)` | `IntentParser.parse()` | `httpx.Client.post('/api/generate')` | Dispatches deterministic JSON extraction request (temperature=0.0) with exponential backoff retry. |
| `IntentParser.parse(transcription)` | `Pipeline._process_transcription()` | `OllamaClient.generate()`, `_extract_json()`, `DeviceCommand.model_validate_json()` | Converts unstructured text (*"turn on the LED"*) to strictly validated `DeviceCommand`. Returns `NOP` on failure. |
| `IntentParser._extract_json(raw_text)` | `IntentParser.parse()` | `re.search()`, `json.loads()` | Strips markdown code blocks (````json ... ````) and isolates valid JSON `{...}` substring. |
| `IntentParser.parse_without_llm(...)` | Fallback / unit tests | Pattern matching | Regex/keyword rule-based fallback if Ollama service is unavailable. |
| `DeviceCommand.model_validate_json(...)` | `IntentParser.parse()` | `validate_pin_range()` | Pydantic v2 validation enforcing schema integrity, valid enums (`Action`, `Device`), and pin boundaries (0-255). |

---

### Layer 4: Binary Protocol Serialization & Framing (CRC-16 + Byte Stuffing)
**Source Files**: [`host/src/serial_comm/protocol.py`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/host/src/serial_comm/protocol.py), [`host/src/serial_comm/framing.py`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/host/src/serial_comm/framing.py)

| Function | Caller | Callee | Role & Significance |
|---|---|---|---|
| `CommandSerializer.serialize(cmd)` | `Pipeline._process_transcription()` | `build_frame()`, `struct.pack()` | Maps Pydantic `Action` enum to binary opcode (`SET_PIN_HIGH` → `0x01`) and packs pin/parameters into payload. |
| `framing.crc16_ccitt(data, init)` | `build_frame()`, `parse_frame()` | Bitwise shift & XOR | Software implementation of CRC-16/CCITT ($x^{16}+x^{12}+x^5+1$, init `0xFFFF`) over `[LEN..PAYLOAD]`. |
| `framing.byte_stuff(data)` | `build_frame()` | Byte scanning | Escapes delimiter bytes (`0xAA` SOF, `0x55` EOF, `0x7D` ESC) with `[0x7D, b ^ 0x20]`. |
| `framing.byte_unstuff(data)` | `parse_frame()` | Byte scanning | Reverses escape sequences to reconstruct original frame payload. |
| `framing.build_frame(cmd_id, payload)` | `CommandSerializer.serialize()` | `crc16_ccitt()`, `byte_stuff()`, `struct.pack()` | Assembles complete frame: `[SOF][stuffed(LEN + CMD + PAYLOAD + CRC)][EOF]`. |
| `framing.parse_frame(raw)` | `ResponseDeserializer.deserialize()` | `byte_unstuff()`, `crc16_ccitt()` | Unstuffs frame, verifies SOF/EOF markers, length header, and validates computed vs received CRC-16. |
| `ResponseDeserializer.deserialize(raw)` | `SerialTransport._send_and_receive()` | `parse_frame()` | Converts MCU return frame into strongly-typed `AckResponse` or `NackResponse`. |

---

### Layer 5: Serial Transport & ACK/NACK Handling (PySerial)
**Source File**: [`host/src/serial_comm/transport.py`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/host/src/serial_comm/transport.py)

| Function | Caller | Callee | Role & Significance |
|---|---|---|---|
| `SerialTransport.connect()` | `Pipeline.start()` | `serial.Serial()`, `reset_input_buffer()` | Opens COM port at 115200 baud 8N1, flushes input/output FIFOs. |
| `SerialTransport.send_command(...)` | `Pipeline._process_transcription()` | `_send_and_receive()`, `time.sleep()` | High-level transmission wrapper managing up to 3 retransmission attempts on timeout with backoff. |
| `SerialTransport._send_and_receive(...)` | `SerialTransport.send_command()` | `serial.write()`, `serial.flush()`, `_read_frame()`, `ResponseDeserializer.deserialize()` | Atomic single attempt: writes frame bytes, blocks for ACK/NACK frame response. |
| `SerialTransport._read_frame()` | `_send_and_receive()` | `serial.read(1)` | Hunts for `0xAA` SOF byte, then captures subsequent bytes until `0x55` EOF or deadline timeout. |
| `SerialTransport.disconnect()` | `Pipeline.stop()` | `serial.Serial.close()` | Releases OS serial handle. |

---

### Layer 6: Firmware UART RX Interrupt & Ring Buffer (STM32 USART1 ISR)
**Source Files**: [`firmware/src/uart_driver.h`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/uart_driver.h), [`firmware/src/uart_driver.c`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/uart_driver.c)

| Function | Caller | Callee | Role & Significance |
|---|---|---|---|
| `UART_Init(baudrate)` | `main()` (main.c) | `RingBuffer_Reset()`, register writes | Enables `RCC_APB2ENR_USART1EN`, sets baud rate divisor in `USART1->BRR`, enables RX/TX/RXNEIE in `CR1`, enables NVIC IRQ. |
| `USART1_IRQHandler()` | Hardware NVIC on RX byte | `RingBuffer_Write()`, register reads | **Critical ISR**: First clears error flags (`ORE`/`FE`/`NE`/`PE`) via `SR`+`DR` read, then reads `USART1->DR` and writes to ring buffer. |
| `RingBuffer_Write(rb, byte)` | `USART1_IRQHandler()` | None | Producer write: stores byte at `head`, increments `head = (head + 1) & 0xFF`. Lock-free single producer. |
| `RingBuffer_Read(rb, byte)` | `main()` superloop | None | Consumer read: checks `head != tail`, reads byte at `tail`, increments `tail = (tail + 1) & 0xFF`. |
| `RingBuffer_IsEmpty(rb)` | `RingBuffer_Read()` | None | Fast condition check: `head == tail`. |
| `RingBuffer_IsFull(rb)` | Diagnostic check | None | Condition check: `((head + 1) & MASK) == tail`. |
| `UART_Transmit(data, len)` | `UART_TransmitFrame()` | `USART1->SR`, `USART1->DR` | Polled blocking transmission: waits for `TXE` bit, writes byte to `DR`, waits for `TC` bit. |
| `UART_TransmitFrame(data, len)` | `send_response_frame()` | `UART_Transmit()` | Direct wrapper to output framed bytes over physical wire. |
| `UART_GetRxBuffer()` | `main()` | None | Returns pointer to singleton `rx_ring`. |

---

### Layer 7: Firmware State Machine Parser & CRC Validation
**Source Files**: [`firmware/src/command_parser.h`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/command_parser.h), [`firmware/src/command_parser.c`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/command_parser.c), [`firmware/src/crc16.c`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/crc16.c)

| Function | Caller | Callee | Role & Significance |
|---|---|---|---|
| `Parser_Init(ctx)` | `main()` | `memset()` | Clears state machine context, sets initial state to `PARSER_STATE_IDLE`. |
| `Parser_FeedByte(ctx, byte, cmd)` | `main()` superloop | `crc16_ccitt()`, `Parser_SendNack()`, `parser_reset()` | **Heart of parser**: Handles byte-unstuffing (`0x7D` escape decoding) and executes state transitions: `IDLE` → `GOT_SOF` → `GOT_LEN` → `RECEIVING` → `GOT_CRC_HI` → `GOT_CRC_LO`. Validates CRC; populates `cmd`. |
| `parser_reset(ctx)` | `Parser_FeedByte()` | None | Resets state index, expected length, and escape flag back to `IDLE`. |
| `crc16_ccitt(data, length)` | `Parser_FeedByte()`, `send_response_frame()` | `crc16_update()` | Calculates 16-bit CRC over received buffer using bitwise CCITT tableless algorithm. Bit-identical to Python. |
| `crc16_update(crc, byte)` | `crc16_ccitt()` | Bitwise shift & XOR | Single-byte CRC accumulation step. |
| `send_response_frame(cmd, payload, len)` | `Parser_SendAck()`, `Parser_SendNack()` | `crc16_ccitt()`, `UART_TransmitFrame()` | Packages ACK/NACK frame `[SOF][LEN][CMD][payload][CRC16][EOF]` and transmits over UART. |
| `Parser_SendAck(acked_cmd_id)` | `dispatch_command()` | `send_response_frame()` | Sends `CMD_ACK` (`0x06`) with acknowledged command ID payload. |
| `Parser_SendNack(nacked_cmd_id, error_code)` | `Parser_FeedByte()`, `dispatch_command()` | `send_response_frame()` | Sends `CMD_NACK` (`0x07`) with error reason (`CRC_MISMATCH`, `INVALID_PIN`, `INVALID_CMD`). |

---

### Layer 8: Command Dispatcher & Register-Level GPIO Control
**Source Files**: [`firmware/src/main.c`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/main.c), [`firmware/src/gpio_controller.h`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/gpio_controller.h), [`firmware/src/gpio_controller.c`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/gpio_controller.c)

| Function | Caller | Callee | Role & Significance |
|---|---|---|---|
| `main()` | MCU Reset Handler | `GPIO_Controller_Init()`, `UART_Init()`, `Parser_Init()`, `RingBuffer_Read()`, `Parser_FeedByte()`, `dispatch_command()` | Firmware superloop entry point. Constantly drains ring buffer into parser, dispatches valid commands, and enters low-power `wfi` idle. |
| `SysTick_Handler()` | ARM Cortex-M3 1ms SysTick ISR | `GPIO_BlinkTickHandler()` | Millisecond timebase generator for non-blocking LED blinking. |
| `dispatch_command(cmd)` | `main()` superloop | `GPIO_IsValidPin()`, `GPIO_SetPinHigh()`, `GPIO_SetPinLow()`, `GPIO_TogglePin()`, `GPIO_ReadPin()`, `GPIO_StartBlink()`, `Parser_SendAck()`, `Parser_SendNack()` | Opcode routing hub: maps `0x01` (`SET_PIN_HIGH`) → `GPIO_SetPinHigh(pin)`. Generates ACK on success or NACK on failure. |
| `GPIO_Controller_Init()` | `main()` | `RCC_APB2ENR`, `GPIOC->CRH`, `GPIOC->BRR` | Enables GPIOC clock, configures Pins 10-13 as General Purpose Push-Pull Output (2MHz), initializes all outputs LOW. |
| `GPIO_IsValidPin(pin)` | `dispatch_command()`, GPIO functions | None | Bounds check: verifies $pin \le 15$. |
| `GPIO_SetPinHigh(pin)` | `dispatch_command()` | `GPIOC->BSRR = (1 << pin)` | **Physical LED Activation**: Writes to lower 16 bits of BSRR. Atomic single ARM instruction. Pin voltage goes to 3.3V. |
| `GPIO_SetPinLow(pin)` | `dispatch_command()` | `GPIOC->BSRR = (1 << (pin + 16))` | **Physical LED Deactivation**: Writes to upper 16 bits of BSRR. Atomic pin reset to 0V (GND). |
| `GPIO_TogglePin(pin)` | `dispatch_command()`, `GPIO_BlinkTickHandler()` | `GPIOC->ODR ^= (1 << pin)` | XORs output data register to toggle pin state. |
| `GPIO_ReadPin(pin)` | `dispatch_command()` | `GPIOC->IDR` | Reads physical voltage state from Input Data Register. |
| `GPIO_StartBlink(pin, duration, freq)` | `dispatch_command()` | None | Sets up non-blocking SysTick blink state machine. |
| `GPIO_BlinkTickHandler(current_tick)` | `SysTick_Handler()` | `GPIO_TogglePin()`, `GPIO_SetPinLow()` | Services active blink sequences without blocking the main superloop. |

---

### Layer 9: Return ACK Path (MCU → Host)

1. **Firmware Generation**:
   - `dispatch_command()` completes `GPIO_SetPinHigh(13)` successfully.
   - Calls `Parser_SendAck(CMD_SET_PIN_HIGH)`.
   - `send_response_frame()` constructs frame: `[0xAA, 0x02, 0x06, 0x01, CRC_HI, CRC_LO, 0x55]`.
   - `UART_TransmitFrame()` transmits byte-by-byte via `USART1->DR`.
2. **Host Reception & Completion**:
   - `SerialTransport._read_frame()` reads incoming stream from FTDI/CP2102 USB-UART buffer until `0x55` EOF.
   - `ResponseDeserializer.deserialize()` calls `framing.parse_frame()`, validates CRC-16.
   - Returns `AckResponse(acked_cmd_id=0x01)` to `send_command()`.
   - `Pipeline._process_transcription()` logs:  
     `✅ Command sent successfully (XX.X ms, 1 attempt(s))` and increments `self._commands_sent`.

---

## 5. Comprehensive Function Audit Matrix

| Identifier / Symbol | Language | File Location | Execution Context | Inbound Callers | Outbound Callees | Hardware / Register Impact |
|---|---|---|---|---|---|---|
| `main()` (Host) | Python | [`host/src/main.py:216`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/host/src/main.py#L216) | Process Main Thread | OS Shell (`python -m src.main`) | `Pipeline.run()`, `logging.basicConfig()` | None |
| `Pipeline.start()` | Python | [`host/src/main.py:54`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/host/src/main.py#L54) | Process Main Thread | `Pipeline.run()` | `VoskSTT.load_model()`, `OllamaClient.is_available()`, `SerialTransport.connect()`, `AudioCapture.start()` | Opens USB-Audio & USB-UART hardware devices |
| `Pipeline.run()` | Python | [`host/src/main.py:96`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/host/src/main.py#L96) | Process Main Thread | `main()` | `AudioCapture.stream()`, `AudioCapture.is_speech()`, `VoskSTT.feed()`, `VoskSTT.finalize()`, `_process_transcription()` | Main host event loop |
| `Pipeline._process_transcription()` | Python | [`host/src/main.py:144`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/host/src/main.py#L144) | Process Main Thread | `Pipeline.run()` | `IntentParser.parse()`, `CommandSerializer.serialize()`, `SerialTransport.send_command()` | Dispatches inference & UART transmission |
| `AudioCapture._audio_callback()` | Python | [`host/src/stt/audio_capture.py:46`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/host/src/stt/audio_capture.py#L46) | PortAudio Worker Thread | PortAudio Native Driver | `queue.Queue.put_nowait()` | Reads sound card ADC FIFO buffer |
| `VoskSTT.feed()` | Python | [`host/src/stt/engine.py:108`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/host/src/stt/engine.py#L108) | Process Main Thread | `Pipeline.run()` | `KaldiRecognizer.AcceptWaveform()` | CPU Vectorized Matrix Multiplications |
| `IntentParser.parse()` | Python | [`host/src/llm/intent_parser.py:67`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/host/src/llm/intent_parser.py#L67) | Process Main Thread | `Pipeline._process_transcription()` | `OllamaClient.generate()`, `_extract_json()`, `DeviceCommand.model_validate_json()` | Network socket to local Ollama HTTP server |
| `CommandSerializer.serialize()` | Python | [`host/src/serial_comm/protocol.py:84`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/host/src/serial_comm/protocol.py#L84) | Process Main Thread | `Pipeline._process_transcription()` | `framing.build_frame()`, `struct.pack()` | Memory byte allocation |
| `framing.crc16_ccitt()` | Python | [`host/src/serial_comm/framing.py:49`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/host/src/serial_comm/framing.py#L49) | Process Main Thread | `build_frame()`, `parse_frame()` | None | Pure bitwise algorithmic computation |
| `SerialTransport.send_command()` | Python | [`host/src/serial_comm/transport.py:133`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/host/src/serial_comm/transport.py#L133) | Process Main Thread | `Pipeline._process_transcription()` | `_send_and_receive()` | Manages retry state & timestamps |
| `SerialTransport._send_and_receive()` | Python | [`host/src/serial_comm/transport.py:196`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/host/src/serial_comm/transport.py#L196) | Process Main Thread | `send_command()` | `serial.write()`, `_read_frame()`, `ResponseDeserializer.deserialize()` | Writes USB endpoints to FTDI/CH340 driver |
| `main()` (Firmware) | C | [`firmware/src/main.c:143`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/main.c#L143) | Microcontroller Main Loop | ARM Cortex-M3 Reset Sequence | `GPIO_Controller_Init()`, `UART_Init()`, `Parser_Init()`, `RingBuffer_Read()`, `Parser_FeedByte()`, `dispatch_command()` | Executes `wfi` (Wait-For-Interrupt) sleep |
| `SysTick_Handler()` | C | [`firmware/src/main.c:30`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/main.c#L30) | Hardware ISR (SysTick IRQ) | ARM Core Timer (1 kHz rate) | `GPIO_BlinkTickHandler()` | Core system tick increment |
| `dispatch_command()` | C | [`firmware/src/main.c:46`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/main.c#L46) | Microcontroller Main Loop | `main()` | `GPIO_SetPinHigh()`, `GPIO_SetPinLow()`, `GPIO_TogglePin()`, `GPIO_StartBlink()`, `Parser_SendAck()`, `Parser_SendNack()` | Decisions affecting peripheral registers |
| `UART_Init()` | C | [`firmware/src/uart_driver.c:124`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/uart_driver.c#L124) | Initialization Context | `main()` | `RingBuffer_Reset()`, `NVIC_EnableIRQ()` | Modifies `RCC->APB2ENR`, `USART1->BRR`, `USART1->CR1` |
| `USART1_IRQHandler()` | C | [`firmware/src/uart_driver.c:154`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/uart_driver.c#L154) | Hardware ISR (USART1 IRQ #37) | STM32 USART1 RX Data Ready Flag | `RingBuffer_Write()` | Reads `USART1->SR`, reads `USART1->DR` |
| `RingBuffer_Write()` | C | [`firmware/src/uart_driver.c:101`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/uart_driver.c#L101) | Hardware ISR Context | `USART1_IRQHandler()` | None | Modifies volatile memory buffer & `head` |
| `RingBuffer_Read()` | C | [`firmware/src/uart_driver.c:90`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/uart_driver.c#L90) | Microcontroller Main Loop | `main()` | `RingBuffer_IsEmpty()` | Reads volatile memory buffer, increments `tail` |
| `UART_Transmit()` | C | [`firmware/src/uart_driver.c:174`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/uart_driver.c#L174) | Microcontroller Main Loop | `UART_TransmitFrame()` | None | Polls `USART1->SR` (`TXE`, `TC`), writes `USART1->DR` |
| `Parser_FeedByte()` | C | [`firmware/src/command_parser.c:41`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/command_parser.c#L41) | Microcontroller Main Loop | `main()` | `crc16_ccitt()`, `Parser_SendNack()`, `parser_reset()` | Drives parser state transitions |
| `Parser_SendAck()` | C | [`firmware/src/command_parser.c:195`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/command_parser.c#L195) | Microcontroller Main Loop | `dispatch_command()` | `send_response_frame()` | Transmits ACK byte frame |
| `Parser_SendNack()` | C | [`firmware/src/command_parser.c:200`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/command_parser.c#L200) | Microcontroller Main Loop | `Parser_FeedByte()`, `dispatch_command()` | `send_response_frame()` | Transmits NACK error code frame |
| `crc16_ccitt()` (MCU) | C | [`firmware/src/crc16.c:39`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/crc16.c#L39) | Microcontroller Main Loop | `Parser_FeedByte()`, `send_response_frame()` | `crc16_update()` | Pure bitwise mathematical check |
| `GPIO_Controller_Init()` | C | [`firmware/src/gpio_controller.c:45`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/gpio_controller.c#L45) | Initialization Context | `main()` | None | Modifies `RCC->APB2ENR`, `GPIOC->CRH`, `GPIOC->BRR` |
| `GPIO_SetPinHigh()` | C | [`firmware/src/gpio_controller.c:85`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/gpio_controller.c#L85) | Microcontroller Main Loop | `dispatch_command()` | `GPIO_IsValidPin()` | **`GPIOC->BSRR = (1 << pin)`** (Atomic 3.3V Output) |
| `GPIO_SetPinLow()` | C | [`firmware/src/gpio_controller.c:100`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/gpio_controller.c#L100) | Microcontroller Main Loop | `dispatch_command()`, `GPIO_BlinkTickHandler()` | `GPIO_IsValidPin()` | **`GPIOC->BSRR = (1 << (pin + 16))`** (Atomic 0V Output) |
| `GPIO_TogglePin()` | C | [`firmware/src/gpio_controller.c:114`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/gpio_controller.c#L114) | Microcontroller Main Loop / SysTick | `dispatch_command()`, `GPIO_BlinkTickHandler()` | `GPIO_IsValidPin()` | Modifies `GPIOC->ODR ^= (1 << pin)` |
| `GPIO_StartBlink()` | C | [`firmware/src/gpio_controller.c:141`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/gpio_controller.c#L141) | Microcontroller Main Loop | `dispatch_command()` | `GPIO_IsValidPin()` | Modifies `blink_state` struct |
| `GPIO_BlinkTickHandler()` | C | [`firmware/src/gpio_controller.c:174`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/gpio_controller.c#L174) | Hardware ISR (SysTick) | `SysTick_Handler()` | `GPIO_TogglePin()`, `GPIO_SetPinLow()` | Non-blocking timer-based pin manipulation |

---

## 6. Data Transformation Pipeline

The data representation undergoes strict, verifiable transformations across the language boundary:

```
[1] Physical Acoustic Sound Wave
    │
    ▼ (PyAudio ADC Sampling at 16kHz, 16-bit Mono Little-Endian)
[2] Raw PCM Byte Array: b'\x12\x00\x34\x00...'
    │
    ▼ (Vosk HMM-DNN Acoustic Model + Language Graph)
[3] Natural Language String: "turn on the LED"
    │
    ▼ (Ollama REST API + Phi-4-mini with System Prompt)
[4] Structured JSON Payload:
    {
      "action": "SET_PIN_HIGH",
      "device": "LED",
      "pin": 13,
      "parameters": { "duration_ms": 0, "frequency_hz": 0 }
    }
    │
    ▼ (Pydantic v2 Type Coercion & Field Validation)
[5] Host Python Object: DeviceCommand(action=Action.SET_PIN_HIGH, device=Device.LED, pin=13)
    │
    ▼ (CommandSerializer: Map Action->0x01, Pack Pin 13->0x0D, Compute CRC-16)
[6] Wire Binary Frame: [0xAA, 0x02, 0x01, 0x0D, CRC_HI, CRC_LO, 0x55]
    │
    ▼ (Physical UART Transmission over USB-to-TTL Cable at 115200 Baud 8N1)
[7] STM32 USART1 Shift Register -> USART1->DR -> rx_ring buffer
    │
    ▼ (Firmware Parser State Machine: Unstuff + Validate CRC-16)
[8] Firmware Struct: ParsedCommand_t { cmd_id = 0x01, payload = [13], payload_len = 1, valid = true }
    │
    ▼ (Command Dispatcher: Map 0x01 -> GPIO_SetPinHigh(13))
[9] ARM Cortex-M3 Register Write: GPIOC->BSRR = (1UL << 13)
    │
    ▼ (Physical Electrical Result)
[10] Microcontroller Pin PC13 voltage rises to 3.3V -> Current flows through LED -> 🔴 LIGHT EMITTED
```

---

## 7. Concurrency, Timing, and Safety Analysis

### 1. Lock-Free Single-Producer Single-Consumer (SPSC) Ring Buffer
- **Producer Context**: `USART1_IRQHandler()` (Interrupt context).
- **Consumer Context**: `main()` superloop (Thread context).
- **Safety Mechanism**: 
  - Buffer length is strictly power-of-2 ($256 = 2^8$).
  - Index increments use bitwise masking: `(idx + 1) & 0xFF`.
  - `head` and `tail` pointers are declared `volatile uint16_t` to prevent compiler register caching across interrupt boundaries.
  - The producer only modifies `head`; the consumer only modifies `tail`. No mutex or disabling of interrupts (`__disable_irq()`) is needed.

### 2. Interrupt Storm Prevention
- Serial lines are prone to line bounce and electrical noise on connection.
- In [`firmware/src/uart_driver.c:158-163`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/uart_driver.c#L158-L163), `USART1_IRQHandler` explicitly checks error flags:
  ```c
  if (sr & (USART_SR_ORE | USART_SR_FE | USART_SR_NE | USART_SR_PE)) {
      (void)USART1->DR; // Clear flags per STM32 Reference Manual (RM0008)
      return;
  }
  ```
  This guarantees that overrun errors (`ORE`) or framing errors (`FE`) do not cause an infinite unhandled interrupt lockup.

### 3. Atomic GPIO Writes (Race Condition Elimination)
- Standard read-modify-write (`GPIOC->ODR |= (1 << 13)`) compiles into 3 assembly instructions (`LDR`, `ORR`, `STR`), creating a race condition if an ISR interrupts mid-execution.
- [`firmware/src/gpio_controller.c:96`](file:///c:/Users/hkphi/OneDrive/Desktop/WORK/bhavana_rtos/firmware/src/gpio_controller.c#L96) uses STM32 **BSRR** (Bit Set/Reset Register):
  ```c
  device_port->BSRR = (1UL << pin_number); // Single atomic STR instruction
  ```
  Setting or clearing pins is completely atomic and reentrant.

### 4. Wire Framing & CRC-16 Integrity
- Payloads containing framing bytes (`0xAA`, `0x55`, `0x7D`) are dynamically escaped using byte-stuffing (`0x7D`, `byte ^ 0x20`) on the host and unescaped in `Parser_FeedByte` on the MCU.
- CCITT CRC-16 is verified before any command is dispatched. Any corrupt byte immediately triggers a `Parser_SendNack(cmd_id, ERR_CRC_MISMATCH)`, causing the host `SerialTransport` to retry or report the failure.

---
*Audit completed for Bhavana RTOS codebase according to `README.md` specification.*
