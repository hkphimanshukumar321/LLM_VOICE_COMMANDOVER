# UART Protocol Specification

## 1. Frame Structure

The link layer uses fixed Start-of-Frame (`SOF`) and End-of-Frame (`EOF`) delimiter markers with byte-stuffing and CRC-16 error detection.

```
┌──────┬──────┬────────┬──────────────────────────┬───────┬──────┐
│ SOF  │ LEN  │ CMD_ID │        PAYLOAD           │ CRC16 │ EOF  │
│ 0xAA │ 1B   │ 1B     │      0..252 Bytes        │ 2B    │ 0x55 │
└──────┴──────┴────────┴──────────────────────────┴───────┴──────┘
       │◄───────────── CRC Region ───────────────►│
```

- **SOF (`0xAA`)**: Start of Frame delimiter.
- **LEN (1 Byte)**: Number of bytes in `[CMD_ID + PAYLOAD]`. Max length = 253.
- **CMD_ID (1 Byte)**: Command Opcode identifier.
- **PAYLOAD (0..252 Bytes)**: Command arguments (Big-Endian).
- **CRC-16 (2 Bytes)**: CRC-16/CCITT over `[LEN, CMD_ID, PAYLOAD]`. Big-Endian byte order.
- **EOF (`0x55`)**: End of Frame delimiter.

---

## 2. Byte Stuffing (Escaping)

If any payload byte contains `0xAA`, `0x55`, or `0x7D`, it is escaped by transmitting `0x7D` followed by the byte XORed with `0x20`:

| Original Byte | Transmitted Sequence |
|---|---|
| `0xAA` | `0x7D 0x8A` |
| `0x55` | `0x7D 0x75` |
| `0x7D` | `0x7D 0x5D` |

---

## 3. Command Matrix

| Opcode | Command Name | Payload Layout | Description |
|---|---|---|---|
| `0x01` | `CMD_SET_PIN_HIGH` | `[pin: uint8]` | Sets target GPIO pin HIGH (3.3V) |
| `0x02` | `CMD_SET_PIN_LOW` | `[pin: uint8]` | Sets target GPIO pin LOW (0V) |
| `0x03` | `CMD_TOGGLE_PIN` | `[pin: uint8]` | Inverts target GPIO pin state |
| `0x04` | `CMD_READ_PIN` | `[pin: uint8]` | Reads pin state from IDR |
| `0x05` | `CMD_BLINK` | `[pin: uint8, dur_ms: uint16, freq: uint16]` | Initiates non-blocking blink |
| `0x06` | `CMD_ACK` | `[acked_cmd_id: uint8]` | Positive acknowledgment from MCU |
| `0x07` | `CMD_NACK` | `[nacked_cmd_id: uint8, err_code: uint8]` | Negative acknowledgment from MCU |
| `0xFF` | `CMD_NOP` | `[]` | Heartbeat / No Operation |

### NACK Error Codes
- `0x01`: `ERR_CRC_MISMATCH`
- `0x02`: `ERR_INVALID_PIN`
- `0x03`: `ERR_INVALID_CMD`
- `0x04`: `ERR_PAYLOAD_TOO_LONG`
