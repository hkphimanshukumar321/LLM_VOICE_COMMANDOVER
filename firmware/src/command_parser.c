/**
 * @file command_parser.c
 * @brief State machine frame parser implementation.
 *
 * Byte-by-byte state machine that assembles UART frames from the
 * ring buffer, handles byte-unstuffing, validates CRC-16, and
 * produces ParsedCommand_t structs for the GPIO controller.
 *
 * State transitions:
 *   IDLE → GOT_SOF → GOT_LEN → RECEIVING → GOT_CRC_HI → GOT_CRC_LO → (validate) → IDLE
 *   Any state → IDLE on framing error
 */

#include "command_parser.h"
#include "crc16.h"
#include "uart_driver.h"
#include <string.h>

/* ── Internal Helpers ────────────────────────────────────────── */

/**
 * @brief Reset parser to IDLE state.
 */
static void parser_reset(ParserContext_t *ctx)
{
    ctx->state = PARSER_STATE_IDLE;
    ctx->data_idx = 0;
    ctx->expected_len = 0;
    ctx->crc_received = 0;
    ctx->escape_next = false;
}

/* ── Public API ──────────────────────────────────────────────── */

void Parser_Init(ParserContext_t *ctx)
{
    memset(ctx, 0, sizeof(ParserContext_t));
    ctx->state = PARSER_STATE_IDLE;
}

bool Parser_FeedByte(ParserContext_t *ctx, uint8_t byte, ParsedCommand_t *cmd)
{
    /*
     * Handle byte-unstuffing globally:
     * If we see ESCAPE (0x7D), the NEXT byte is XOR'd with 0x20
     * to recover the original value. This applies in all states
     * except IDLE (where we're hunting for SOF).
     */
    if (ctx->state != PARSER_STATE_IDLE && ctx->escape_next) {
        byte ^= PROTO_ESCAPE_XOR;
        ctx->escape_next = false;
    } else if (ctx->state != PARSER_STATE_IDLE && byte == PROTO_ESCAPE) {
        ctx->escape_next = true;
        return false;  /* Consume escape byte, wait for next */
    }

    switch (ctx->state) {

    case PARSER_STATE_IDLE:
        if (byte == PROTO_SOF) {
            ctx->state = PARSER_STATE_GOT_SOF;
            ctx->data_idx = 0;
            ctx->escape_next = false;
        }
        /* else: discard noise — stay in IDLE */
        break;

    case PARSER_STATE_GOT_SOF:
        /* This byte is LEN (length of CMD_ID + PAYLOAD) */
        ctx->expected_len = byte;
        if (ctx->expected_len == 0 || ctx->expected_len > MAX_FRAME_PAYLOAD + 1) {
            /* Invalid length — reset */
            ctx->sync_errors++;
            parser_reset(ctx);
        } else {
            ctx->data_buf[0] = byte;  /* Store LEN for CRC calculation */
            ctx->data_idx = 1;
            ctx->state = PARSER_STATE_GOT_LEN;
        }
        break;

    case PARSER_STATE_GOT_LEN:
        /* Fall through to RECEIVING */
        ctx->state = PARSER_STATE_RECEIVING;
        /* FALLTHROUGH — process this byte as first data byte */
        __attribute__((fallthrough));

    case PARSER_STATE_RECEIVING:
        if (ctx->data_idx < sizeof(ctx->data_buf)) {
            ctx->data_buf[ctx->data_idx++] = byte;
        }

        /* Check if we've received all CMD+PAYLOAD bytes */
        /* data_idx counts: LEN(1) + CMD_ID(1) + PAYLOAD(expected_len - 1) */
        if (ctx->data_idx == (uint16_t)(1 + ctx->expected_len)) {
            /* All data received — next 2 bytes are CRC */
            ctx->state = PARSER_STATE_GOT_CRC_HI;
        }
        break;

    case PARSER_STATE_GOT_CRC_HI:
        ctx->crc_received = (uint16_t)byte << 8;
        ctx->state = PARSER_STATE_GOT_CRC_LO;
        break;

    case PARSER_STATE_GOT_CRC_LO:
        ctx->crc_received |= byte;

        /* Next byte should be EOF — but we validate CRC first */
        /* Actually, we expect EOF next. Let's read one more byte. */
        /* For simplicity, validate now and expect the caller to
         * handle EOF in the next feed. OR we handle it here. */

        /* Compute CRC over [LEN, CMD_ID, PAYLOAD...] */
        {
            uint16_t crc_computed = crc16_ccitt(
                ctx->data_buf,
                ctx->data_idx
            );

            if (crc_computed == ctx->crc_received) {
                /* CRC valid — extract command */
                cmd->cmd_id = ctx->data_buf[1];  /* data_buf[0]=LEN, [1]=CMD_ID */
                cmd->payload_len = ctx->expected_len - 1;  /* Subtract CMD_ID */
                if (cmd->payload_len > 0) {
                    memcpy(cmd->payload, &ctx->data_buf[2], cmd->payload_len);
                }
                cmd->valid = true;
                ctx->frames_parsed++;
                parser_reset(ctx);
                return true;
            } else {
                /* CRC mismatch */
                ctx->crc_errors++;
                Parser_SendNack(ctx->data_buf[1], ERR_CRC_MISMATCH);
                parser_reset(ctx);
            }
        }
        break;

    default:
        parser_reset(ctx);
        break;
    }

    return false;
}

/* ── ACK / NACK Transmission ─────────────────────────────────── */

/**
 * @brief Build a minimal response frame and transmit it.
 *
 * Frame: [SOF][LEN][CMD_ID][payload...][CRC_HI][CRC_LO][EOF]
 */
static void send_response_frame(uint8_t cmd_id, const uint8_t *payload,
                                 uint8_t payload_len)
{
    uint8_t frame[32];
    uint16_t idx = 0;

    /* SOF */
    frame[idx++] = PROTO_SOF;

    /* CRC region starts here */
    uint8_t crc_buf[16];
    uint8_t crc_idx = 0;

    /* LEN = CMD_ID(1) + payload_len */
    uint8_t len = 1 + payload_len;
    crc_buf[crc_idx++] = len;
    frame[idx++] = len;

    /* CMD_ID */
    crc_buf[crc_idx++] = cmd_id;
    frame[idx++] = cmd_id;

    /* Payload */
    for (uint8_t i = 0; i < payload_len; i++) {
        crc_buf[crc_idx++] = payload[i];
        frame[idx++] = payload[i];
    }

    /* CRC-16 */
    uint16_t crc = crc16_ccitt(crc_buf, crc_idx);
    frame[idx++] = (uint8_t)(crc >> 8);     /* CRC high */
    frame[idx++] = (uint8_t)(crc & 0xFF);   /* CRC low */

    /* EOF */
    frame[idx++] = PROTO_EOF;

    UART_TransmitFrame(frame, idx);
}

void Parser_SendAck(uint8_t acked_cmd_id)
{
    send_response_frame(CMD_ACK, &acked_cmd_id, 1);
}

void Parser_SendNack(uint8_t nacked_cmd_id, uint8_t error_code)
{
    uint8_t payload[2] = { nacked_cmd_id, error_code };
    send_response_frame(CMD_NACK, payload, 2);
}
