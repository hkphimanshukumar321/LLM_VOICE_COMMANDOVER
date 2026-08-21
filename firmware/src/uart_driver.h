/**
 * @file uart_driver.h
 * @brief UART driver with ISR-safe ring buffer for STM32F103.
 *
 * The ring buffer uses a power-of-2 size with masking for lockless
 * single-producer (ISR) / single-consumer (main) operation.
 */

#ifndef UART_DRIVER_H
#define UART_DRIVER_H

#include <stdint.h>
#include <stdbool.h>

/* ── Ring Buffer Configuration ────────────────────────────────── */

/** Buffer size MUST be a power of 2 for masking to work. */
#define UART_RX_BUF_SIZE    256U
#define UART_RX_BUF_MASK    (UART_RX_BUF_SIZE - 1U)

#define UART_TX_BUF_SIZE    256U
#define UART_TX_BUF_MASK    (UART_TX_BUF_SIZE - 1U)

/**
 * @brief ISR-safe ring (circular) buffer.
 *
 * head: written by producer (ISR for RX, main for TX)
 * tail: read by consumer (main for RX, ISR for TX)
 *
 * Both indices are volatile to prevent compiler reordering.
 */
typedef struct {
    volatile uint8_t  buffer[UART_RX_BUF_SIZE];
    volatile uint16_t head;     /**< Write index (producer) */
    volatile uint16_t tail;     /**< Read index (consumer) */
    volatile uint32_t overflow_count;  /**< Dropped bytes counter */
} RingBuffer_t;

/* ── Public API ───────────────────────────────────────────────── */

/**
 * @brief Initialize UART1 peripheral and ring buffers.
 * @param baudrate  Desired baud rate (e.g., 115200).
 */
void UART_Init(uint32_t baudrate);

/**
 * @brief Number of bytes available to read from the RX ring buffer.
 * @param rb  Pointer to the ring buffer.
 * @return    Number of bytes available.
 */
uint16_t RingBuffer_Available(const RingBuffer_t *rb);

/**
 * @brief Check if the ring buffer is empty.
 * @param rb  Pointer to the ring buffer.
 * @return    true if empty.
 */
bool RingBuffer_IsEmpty(const RingBuffer_t *rb);

/**
 * @brief Check if the ring buffer is full.
 * @param rb  Pointer to the ring buffer.
 * @return    true if full.
 */
bool RingBuffer_IsFull(const RingBuffer_t *rb);

/**
 * @brief Read a single byte from the ring buffer.
 * @param rb    Pointer to the ring buffer.
 * @param byte  Output: the byte read.
 * @return      true if a byte was read, false if buffer was empty.
 */
bool RingBuffer_Read(RingBuffer_t *rb, uint8_t *byte);

/**
 * @brief Write a single byte to the ring buffer.
 *
 * Called from ISR context for RX, or main context for TX.
 *
 * @param rb    Pointer to the ring buffer.
 * @param byte  The byte to write.
 * @return      true if written, false if buffer was full (byte dropped).
 */
bool RingBuffer_Write(RingBuffer_t *rb, uint8_t byte);

/**
 * @brief Reset the ring buffer to empty state.
 * @param rb  Pointer to the ring buffer.
 */
void RingBuffer_Reset(RingBuffer_t *rb);

/**
 * @brief Transmit a byte array over UART (blocking).
 * @param data  Pointer to data buffer.
 * @param len   Number of bytes to transmit.
 */
void UART_Transmit(const uint8_t *data, uint16_t len);

/**
 * @brief Transmit a complete protocol frame (with SOF/EOF).
 * @param data  Frame bytes including SOF and EOF.
 * @param len   Total frame length.
 */
void UART_TransmitFrame(const uint8_t *data, uint16_t len);

/**
 * @brief Get pointer to the RX ring buffer (for main loop consumption).
 * @return  Pointer to the global RX ring buffer.
 */
RingBuffer_t* UART_GetRxBuffer(void);

#endif /* UART_DRIVER_H */
