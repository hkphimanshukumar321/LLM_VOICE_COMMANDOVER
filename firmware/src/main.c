/**
 * @file main.c
 * @brief Firmware entry point — UART → Parser → GPIO command dispatch.
 *
 * Main loop architecture (super-loop, no RTOS for simplicity):
 *   1. Read bytes from UART ring buffer
 *   2. Feed each byte to the state machine parser
 *   3. When a complete frame is parsed → dispatch command
 *   4. Command dispatcher calls GPIO controller
 *   5. Send ACK/NACK back to host
 *
 * Interrupt context:
 *   - USART1_IRQHandler: byte → ring buffer (uart_driver.c)
 *   - SysTick_Handler: 1ms tick for blink timing
 */

#include "uart_driver.h"
#include "command_parser.h"
#include "gpio_controller.h"
#include <stdint.h>
#include <stdbool.h>

/* ── SysTick ─────────────────────────────────────────────────── */

static volatile uint32_t systick_ms = 0;

/**
 * @brief SysTick interrupt — fires every 1 ms.
 */
void SysTick_Handler(void)
{
    systick_ms++;
    GPIO_BlinkTickHandler(systick_ms);
}

/* ── Command Dispatcher ──────────────────────────────────────── */

/**
 * @brief Dispatch a parsed command to the appropriate GPIO function.
 *
 * This is the decision layer that maps binary opcodes to
 * hardware actions. After execution, sends ACK or NACK.
 *
 * @param cmd  Pointer to the parsed command.
 */
static void dispatch_command(const ParsedCommand_t *cmd)
{
    bool success = false;
    uint8_t pin;
    uint16_t duration_ms;
    uint16_t frequency_hz;

    switch (cmd->cmd_id) {

    case CMD_SET_PIN_HIGH:
        if (cmd->payload_len < 1) {
            Parser_SendNack(cmd->cmd_id, ERR_INVALID_CMD);
            return;
        }
        pin = cmd->payload[0];
        if (!GPIO_IsValidPin(pin)) {
            Parser_SendNack(cmd->cmd_id, ERR_INVALID_PIN);
            return;
        }
        success = GPIO_SetPinHigh(pin);
        break;

    case CMD_SET_PIN_LOW:
        if (cmd->payload_len < 1) {
            Parser_SendNack(cmd->cmd_id, ERR_INVALID_CMD);
            return;
        }
        pin = cmd->payload[0];
        if (!GPIO_IsValidPin(pin)) {
            Parser_SendNack(cmd->cmd_id, ERR_INVALID_PIN);
            return;
        }
        success = GPIO_SetPinLow(pin);
        break;

    case CMD_TOGGLE_PIN:
        if (cmd->payload_len < 1) {
            Parser_SendNack(cmd->cmd_id, ERR_INVALID_CMD);
            return;
        }
        pin = cmd->payload[0];
        if (!GPIO_IsValidPin(pin)) {
            Parser_SendNack(cmd->cmd_id, ERR_INVALID_PIN);
            return;
        }
        success = GPIO_TogglePin(pin);
        break;

    case CMD_READ_PIN:
        if (cmd->payload_len < 1) {
            Parser_SendNack(cmd->cmd_id, ERR_INVALID_CMD);
            return;
        }
        pin = cmd->payload[0];
        if (!GPIO_IsValidPin(pin)) {
            Parser_SendNack(cmd->cmd_id, ERR_INVALID_PIN);
            return;
        }
        /* TODO: Send pin state back in ACK payload */
        (void)GPIO_ReadPin(pin);
        success = true;
        break;

    case CMD_BLINK:
        if (cmd->payload_len < 5) {
            Parser_SendNack(cmd->cmd_id, ERR_INVALID_CMD);
            return;
        }
        pin = cmd->payload[0];
        duration_ms  = ((uint16_t)cmd->payload[1] << 8) | cmd->payload[2];
        frequency_hz = ((uint16_t)cmd->payload[3] << 8) | cmd->payload[4];
        if (!GPIO_IsValidPin(pin)) {
            Parser_SendNack(cmd->cmd_id, ERR_INVALID_PIN);
            return;
        }
        success = GPIO_StartBlink(pin, duration_ms, frequency_hz);
        break;

    case CMD_NOP:
        /* Heartbeat — just ACK */
        success = true;
        break;

    default:
        Parser_SendNack(cmd->cmd_id, ERR_INVALID_CMD);
        return;
    }

    if (success) {
        Parser_SendAck(cmd->cmd_id);
    } else {
        Parser_SendNack(cmd->cmd_id, ERR_INVALID_CMD);
    }
}

/* ── Main ────────────────────────────────────────────────────── */

int main(void)
{
    /* ── System Initialization ─────────────────────────────── */

    /* Configure SysTick for 1ms interrupts (72 MHz / 1000) */
    /* In real code: SysTick_Config(SystemCoreClock / 1000); */

    /* Initialize GPIO outputs */
    GPIO_Controller_Init();

    /* Initialize UART at 115200 baud */
    UART_Init(115200);

    /* Initialize command parser */
    ParserContext_t parser;
    Parser_Init(&parser);

    /* Get reference to RX ring buffer */
    RingBuffer_t *rx_buf = UART_GetRxBuffer();

    /* ── Super Loop ────────────────────────────────────────── */

    while (1) {
        uint8_t byte;
        ParsedCommand_t cmd;

        /* Process all available bytes from ring buffer */
        while (RingBuffer_Read(rx_buf, &byte)) {
            if (Parser_FeedByte(&parser, byte, &cmd)) {
                /* Complete frame received — dispatch */
                dispatch_command(&cmd);
            }
        }

        /*
         * Low-power: In a real RTOS, we'd yield or sleep here.
         * For bare-metal, WFI (Wait For Interrupt) saves power
         * until the next UART byte or SysTick fires.
         */
        __asm volatile ("wfi");
    }

    return 0;  /* Never reached */
}
