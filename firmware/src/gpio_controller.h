/**
 * @file gpio_controller.h
 * @brief GPIO pin control API for STM32F103.
 *
 * Uses direct register writes (BSRR) for atomic, ISR-safe
 * pin toggling without read-modify-write races.
 */

#ifndef GPIO_CONTROLLER_H
#define GPIO_CONTROLLER_H

#include <stdint.h>
#include <stdbool.h>

/* ── STM32F103 GPIO Register Definitions ─────────────────────── */

#ifndef GPIOA_BASE

typedef struct {
    volatile uint32_t CRL;      /**< Configuration Register Low (pins 0-7) */
    volatile uint32_t CRH;      /**< Configuration Register High (pins 8-15) */
    volatile uint32_t IDR;      /**< Input Data Register */
    volatile uint32_t ODR;      /**< Output Data Register */
    volatile uint32_t BSRR;     /**< Bit Set/Reset Register */
    volatile uint32_t BRR;      /**< Bit Reset Register */
    volatile uint32_t LCKR;     /**< Lock Register */
} GPIO_TypeDef;

#define GPIOA_BASE  0x40010800UL
#define GPIOB_BASE  0x40010C00UL
#define GPIOC_BASE  0x40011000UL

#define GPIOA       ((GPIO_TypeDef *)GPIOA_BASE)
#define GPIOB       ((GPIO_TypeDef *)GPIOB_BASE)
#define GPIOC       ((GPIO_TypeDef *)GPIOC_BASE)

/* RCC for GPIO clock enable */
#define RCC_APB2ENR_IOPAEN  (1UL << 2)
#define RCC_APB2ENR_IOPBEN  (1UL << 3)
#define RCC_APB2ENR_IOPCEN  (1UL << 4)

#endif /* GPIOA_BASE */

/* ── GPIO Pin Definitions ────────────────────────────────────── */

#define GPIO_PIN_0      (1U << 0)
#define GPIO_PIN_1      (1U << 1)
#define GPIO_PIN_2      (1U << 2)
#define GPIO_PIN_3      (1U << 3)
#define GPIO_PIN_4      (1U << 4)
#define GPIO_PIN_5      (1U << 5)
#define GPIO_PIN_6      (1U << 6)
#define GPIO_PIN_7      (1U << 7)
#define GPIO_PIN_8      (1U << 8)
#define GPIO_PIN_9      (1U << 9)
#define GPIO_PIN_10     (1U << 10)
#define GPIO_PIN_11     (1U << 11)
#define GPIO_PIN_12     (1U << 12)
#define GPIO_PIN_13     (1U << 13)
#define GPIO_PIN_14     (1U << 14)
#define GPIO_PIN_15     (1U << 15)

/* Maximum valid pin number on our port */
#define GPIO_MAX_PIN    15U

/* ── Public API ───────────────────────────────────────────────── */

/**
 * @brief Initialize GPIO pins used for device control.
 *
 * Configures output pins as push-pull, 2 MHz.
 * Enables GPIO port clocks.
 */
void GPIO_Controller_Init(void);

/**
 * @brief Set a GPIO pin HIGH (3.3V).
 *
 * Uses BSRR for atomic operation — safe to call from ISR.
 * This is the final step that turns the LED ON.
 *
 * @param pin_number  Pin number (0-15).
 * @return            true if pin is valid.
 */
bool GPIO_SetPinHigh(uint8_t pin_number);

/**
 * @brief Set a GPIO pin LOW (0V).
 *
 * Uses BSRR upper half for atomic reset.
 *
 * @param pin_number  Pin number (0-15).
 * @return            true if pin is valid.
 */
bool GPIO_SetPinLow(uint8_t pin_number);

/**
 * @brief Toggle a GPIO pin state.
 *
 * Uses ODR XOR — NOT atomic, should NOT be called from ISR
 * if the same pin is written elsewhere.
 *
 * @param pin_number  Pin number (0-15).
 * @return            true if pin is valid.
 */
bool GPIO_TogglePin(uint8_t pin_number);

/**
 * @brief Read the current state of a GPIO pin.
 *
 * @param pin_number  Pin number (0-15).
 * @return            true if pin is HIGH.
 */
bool GPIO_ReadPin(uint8_t pin_number);

/**
 * @brief Validate a pin number.
 * @param pin_number  Pin number to check.
 * @return            true if within valid range.
 */
bool GPIO_IsValidPin(uint8_t pin_number);

/**
 * @brief Non-blocking blink initiation.
 *
 * Starts a blink sequence managed by a timer/systick callback.
 *
 * @param pin_number   Pin to blink.
 * @param duration_ms  Total blink duration.
 * @param frequency_hz Blink frequency (default 1 Hz).
 * @return             true if blink started.
 */
bool GPIO_StartBlink(uint8_t pin_number, uint16_t duration_ms, uint16_t frequency_hz);

#endif /* GPIO_CONTROLLER_H */
