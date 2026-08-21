/**
 * @file gpio_controller.c
 * @brief GPIO pin control with direct register access.
 *
 * Uses BSRR (Bit Set/Reset Register) for atomic pin operations.
 * Writing to BSRR is a single ARM STR instruction — no
 * read-modify-write, no race condition, ISR-safe.
 *
 * Pin 13 on GPIOC is the onboard LED on Blue Pill (active LOW).
 * External LEDs with 220Ω resistor are driven active HIGH.
 *
 * Register-level detail:
 *   GPIOC->BSRR = (1 << 13)       → Sets bit 13 → pin 13 = 3.3V → LED ON
 *   GPIOC->BSRR = (1 << 13) << 16 → Resets bit 13 → pin 13 = 0V → LED OFF
 */

#include "gpio_controller.h"

/* ── Configuration ───────────────────────────────────────────── */

/**
 * We use GPIOC for our device pins. In a real product this would
 * be configurable via a pin-map table.
 */
static GPIO_TypeDef *device_port = GPIOC;

/* External RCC register (defined in uart_driver.c or system_stm32f1xx.c) */
extern volatile uint32_t RCC_APB2ENR;

/* ── Blink State ─────────────────────────────────────────────── */

static volatile struct {
    uint8_t  pin_number;
    uint16_t remaining_toggles;
    uint16_t toggle_interval_ms;
    uint32_t next_toggle_tick;
    bool     active;
} blink_state = { 0 };

/* Forward declaration — called from SysTick */
void GPIO_BlinkTickHandler(uint32_t current_tick);

/* ── Init ────────────────────────────────────────────────────── */

void GPIO_Controller_Init(void)
{
    /* Enable GPIOC clock */
    RCC_APB2ENR |= RCC_APB2ENR_IOPCEN;

    /*
     * Configure pins 10-13 as General Purpose Output Push-Pull, 2 MHz.
     *
     * CRH controls pins 8-15. Each pin uses 4 bits:
     *   MODE[1:0] = 0b10 (2 MHz output)
     *   CNF[1:0]  = 0b00 (push-pull)
     *   → 4-bit value = 0x2
     *
     * Pin 13 bits: [23:20], Pin 12: [19:16], Pin 11: [15:12], Pin 10: [11:8]
     */
    uint32_t crh = device_port->CRH;

    /* Clear and set config for pins 10-13 */
    crh &= ~(0xFUL << 8);   /* Pin 10 */
    crh |=  (0x2UL << 8);
    crh &= ~(0xFUL << 12);  /* Pin 11 */
    crh |=  (0x2UL << 12);
    crh &= ~(0xFUL << 16);  /* Pin 12 */
    crh |=  (0x2UL << 16);
    crh &= ~(0xFUL << 20);  /* Pin 13 */
    crh |=  (0x2UL << 20);

    device_port->CRH = crh;

    /* Start with all pins LOW */
    device_port->BRR = GPIO_PIN_10 | GPIO_PIN_11 | GPIO_PIN_12 | GPIO_PIN_13;
}

/* ── Pin Operations ──────────────────────────────────────────── */

bool GPIO_IsValidPin(uint8_t pin_number)
{
    return pin_number <= GPIO_MAX_PIN;
}

bool GPIO_SetPinHigh(uint8_t pin_number)
{
    if (!GPIO_IsValidPin(pin_number)) {
        return false;
    }

    /*
     * BSRR lower 16 bits: SET
     * Writing 1 to bit N sets ODR bit N → pin goes HIGH → 3.3V
     * This is ATOMIC — single STR instruction, no read-modify-write.
     */
    device_port->BSRR = (1UL << pin_number);
    return true;
}

bool GPIO_SetPinLow(uint8_t pin_number)
{
    if (!GPIO_IsValidPin(pin_number)) {
        return false;
    }

    /*
     * BSRR upper 16 bits: RESET
     * Writing 1 to bit (N+16) clears ODR bit N → pin goes LOW → 0V
     */
    device_port->BSRR = (1UL << (pin_number + 16));
    return true;
}

bool GPIO_TogglePin(uint8_t pin_number)
{
    if (!GPIO_IsValidPin(pin_number)) {
        return false;
    }

    /*
     * ODR XOR — toggles the pin.
     * NOTE: This is NOT atomic (read-modify-write).
     * Safe only if no ISR writes to the same ODR.
     */
    device_port->ODR ^= (1UL << pin_number);
    return true;
}

bool GPIO_ReadPin(uint8_t pin_number)
{
    if (!GPIO_IsValidPin(pin_number)) {
        return false;
    }

    /* Read from IDR (Input Data Register) */
    return (device_port->IDR & (1UL << pin_number)) != 0;
}

/* ── Blink ───────────────────────────────────────────────────── */

bool GPIO_StartBlink(uint8_t pin_number, uint16_t duration_ms, uint16_t frequency_hz)
{
    if (!GPIO_IsValidPin(pin_number)) {
        return false;
    }

    if (frequency_hz == 0) {
        frequency_hz = 1;  /* Default 1 Hz */
    }

    /* Calculate toggle interval: each toggle is half a period */
    uint16_t period_ms = 1000 / frequency_hz;
    uint16_t interval_ms = period_ms / 2;
    if (interval_ms == 0) interval_ms = 1;

    /* Number of toggles in the duration */
    uint16_t total_toggles = (duration_ms / interval_ms);
    if (total_toggles == 0) total_toggles = 2;  /* At least one full cycle */

    blink_state.pin_number = pin_number;
    blink_state.remaining_toggles = total_toggles;
    blink_state.toggle_interval_ms = interval_ms;
    blink_state.next_toggle_tick = 0;  /* Immediate first toggle */
    blink_state.active = true;

    return true;
}

/**
 * @brief Called from SysTick_Handler every 1ms to service blink.
 *
 * @param current_tick  Current SysTick counter (ms since boot).
 */
void GPIO_BlinkTickHandler(uint32_t current_tick)
{
    if (!blink_state.active) {
        return;
    }

    if (current_tick >= blink_state.next_toggle_tick) {
        GPIO_TogglePin(blink_state.pin_number);
        blink_state.remaining_toggles--;
        blink_state.next_toggle_tick = current_tick + blink_state.toggle_interval_ms;

        if (blink_state.remaining_toggles == 0) {
            /* Blink complete — ensure pin is LOW */
            GPIO_SetPinLow(blink_state.pin_number);
            blink_state.active = false;
        }
    }
}
