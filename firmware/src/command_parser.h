/**
 * @file command_parser.h
 * @brief State machine frame parser for UART protocol.
 *
 * Processes bytes from the ring buffer one at a time, assembling
 * complete frames and validating CRC before dispatching.
 *
 * Frame format:
 *   [SOF=0xAA][LEN][CMD_ID][PAYLOAD...][CRC16_HI][CRC16_LO][EOF=0x55]
 */

#ifndef COMMAND_PARSER_H
#define COMMAND_PARSER_H

#include <stdint.h>
#include <stdbool.h>

/* ── Protocol Constants ──────────────────────────────────────── */

#define PROTO_SOF           0xAAU
#define PROTO_EOF           0x55U
#define PROTO_ESCAPE        0x7DU
#define PROTO_ESCAPE_XOR    0x20U

#define MAX_FRAME_PAYLOAD   252U

/* Command Opcodes */
#define CMD_SET_PIN_HIGH    0x01U
#define CMD_SET_PIN_LOW     0x02U
#define CMD_TOGGLE_PIN      0x03U
#define CMD_READ_PIN        0x04U
#define CMD_BLINK           0x05U
#define CMD_ACK             0x06U
#define CMD_NACK            0x07U
#define CMD_NOP             0xFFU

/* NACK Error Codes */
#define ERR_CRC_MISMATCH    0x01U
#define ERR_INVALID_PIN     0x02U
#define ERR_INVALID_CMD     0x03U
#define ERR_PAYLOAD_TOO_LONG 0x04U

/* ── Parser State Machine ────────────────────────────────────── */

typedef enum {
    PARSER_STATE_IDLE,          /**< Waiting for SOF */
    PARSER_STATE_GOT_SOF,       /**< SOF received, waiting for LEN */
    PARSER_STATE_GOT_LEN,       /**< LEN received, receiving CMD+PAYLOAD */
    PARSER_STATE_RECEIVING,     /**< Receiving data bytes */
    PARSER_STATE_GOT_CRC_HI,   /**< First CRC byte received */
    PARSER_STATE_GOT_CRC_LO,   /**< Second CRC byte received, expecting EOF */
} ParserState_t;

/**
 * @brief Parsed command structure.
 */
typedef struct {
    uint8_t  cmd_id;                        /**< Command opcode */
    uint8_t  payload[MAX_FRAME_PAYLOAD];    /**< Payload data */
    uint16_t payload_len;                   /**< Actual payload length */
    bool     valid;                         /**< True if CRC passed */
} ParsedCommand_t;

/**
 * @brief Parser context (persists across byte-by-byte feeding).
 */
typedef struct {
    ParserState_t state;
    uint8_t  data_buf[MAX_FRAME_PAYLOAD + 2]; /**< CMD_ID + PAYLOAD (for CRC calc) */
    uint16_t data_idx;                        /**< Current write index into data_buf */
    uint8_t  expected_len;                    /**< Expected CMD+PAYLOAD length */
    uint16_t crc_received;                    /**< CRC from frame (big-endian) */
    bool     escape_next;                     /**< Byte-stuffing: next byte is escaped */

    /* Diagnostics */
    uint32_t frames_parsed;
    uint32_t crc_errors;
    uint32_t sync_errors;
} ParserContext_t;

/* ── Public API ───────────────────────────────────────────────── */

/**
 * @brief Initialize / reset the parser context.
 * @param ctx  Pointer to parser context.
 */
void Parser_Init(ParserContext_t *ctx);

/**
 * @brief Feed a single byte to the parser state machine.
 *
 * Call this in a loop from the main context, reading bytes
 * from the ring buffer one at a time.
 *
 * @param ctx  Pointer to parser context.
 * @param byte The byte to process.
 * @param cmd  Output: filled when a complete valid frame is parsed.
 * @return     true if a complete command is ready in `cmd`.
 */
bool Parser_FeedByte(ParserContext_t *ctx, uint8_t byte, ParsedCommand_t *cmd);

/**
 * @brief Build and transmit an ACK frame.
 * @param acked_cmd_id  The command opcode being acknowledged.
 */
void Parser_SendAck(uint8_t acked_cmd_id);

/**
 * @brief Build and transmit a NACK frame.
 * @param nacked_cmd_id  The command opcode being rejected.
 * @param error_code     The reason for rejection.
 */
void Parser_SendNack(uint8_t nacked_cmd_id, uint8_t error_code);

#endif /* COMMAND_PARSER_H */
