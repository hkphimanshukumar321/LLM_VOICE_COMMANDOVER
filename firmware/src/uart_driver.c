/**
 * @file uart_driver.c
 * @brief UART1 driver with ISR + ring buffer for STM32F103.
 *
 * Architecture:
 *   - USART1_IRQHandler (ISR): reads USART1->DR → writes to rx_ring
 *   - Main loop: reads from rx_ring → feeds to command parser
 *   - Transmit: blocking write to USART1->DR
 *
 * The ISR clears all error flags (ORE, FE, NE, PE) to prevent
 * interrupt storms from electrical noise on the serial line.
 */

#include "uart_driver.h"

/* ── STM32F103 Register Definitions ──────────────────────────── */
/* In a real project these come from stm32f1xx.h / CMSIS.        */
/* Defined here for portability and unit testing.                 */

#ifndef USART1_BASE
#define USART1_BASE         0x40013800UL

/* USART Register offsets */
typedef struct {
    volatile uint32_t SR;       /**< Status Register */
    volatile uint32_t DR;       /**< Data Register */
    volatile uint32_t BRR;      /**< Baud Rate Register */
    volatile uint32_t CR1;      /**< Control Register 1 */
    volatile uint32_t CR2;      /**< Control Register 2 */
    volatile uint32_t CR3;      /**< Control Register 3 */
    volatile uint32_t GTPR;     /**< Guard Time and Prescaler Register */
} USART_TypeDef;

#define USART1              ((USART_TypeDef *)USART1_BASE)

/* SR bit definitions */
#define USART_SR_PE         (1UL << 0)      /**< Parity Error */
#define USART_SR_FE         (1UL << 1)      /**< Framing Error */
#define USART_SR_NE         (1UL << 2)      /**< Noise Error */
#define USART_SR_ORE        (1UL << 3)      /**< Overrun Error */
#define USART_SR_RXNE       (1UL << 5)      /**< RX Not Empty */
#define USART_SR_TC         (1UL << 6)      /**< Transmission Complete */
#define USART_SR_TXE        (1UL << 7)      /**< TX Empty */

/* CR1 bit definitions */
#define USART_CR1_RE        (1UL << 2)      /**< Receiver Enable */
#define USART_CR1_TE        (1UL << 3)      /**< Transmitter Enable */
#define USART_CR1_RXNEIE    (1UL << 5)      /**< RXNE Interrupt Enable */
#define USART_CR1_UE        (1UL << 13)     /**< USART Enable */

/* NVIC (simplified for this driver) */
#define USART1_IRQn         37
extern void NVIC_EnableIRQ(uint32_t irq);

/* RCC (simplified) */
#define RCC_APB2ENR         (*(volatile uint32_t *)0x40021018UL)
#define RCC_APB2ENR_USART1EN (1UL << 14)

/* System clock for baud rate calculation */
#define SYSTEM_CLOCK_HZ     72000000UL

#endif /* USART1_BASE */

/* ── Global Ring Buffers ─────────────────────────────────────── */

static RingBuffer_t rx_ring = {
    .buffer = {0},
    .head = 0,
    .tail = 0,
    .overflow_count = 0,
};

/* ── Ring Buffer Implementation ──────────────────────────────── */

uint16_t RingBuffer_Available(const RingBuffer_t *rb)
{
    return (rb->head - rb->tail) & UART_RX_BUF_MASK;
}

bool RingBuffer_IsEmpty(const RingBuffer_t *rb)
{
    return rb->head == rb->tail;
}

bool RingBuffer_IsFull(const RingBuffer_t *rb)
{
    return ((rb->head + 1U) & UART_RX_BUF_MASK) == rb->tail;
}

bool RingBuffer_Read(RingBuffer_t *rb, uint8_t *byte)
{
    if (RingBuffer_IsEmpty(rb)) {
        return false;
    }

    *byte = rb->buffer[rb->tail];
    rb->tail = (rb->tail + 1U) & UART_RX_BUF_MASK;
    return true;
}

bool RingBuffer_Write(RingBuffer_t *rb, uint8_t byte)
{
    uint16_t next_head = (rb->head + 1U) & UART_RX_BUF_MASK;

    if (next_head == rb->tail) {
        /* Buffer full — drop the byte */
        rb->overflow_count++;
        return false;
    }

    rb->buffer[rb->head] = byte;
    rb->head = next_head;
    return true;
}

void RingBuffer_Reset(RingBuffer_t *rb)
{
    rb->head = 0;
    rb->tail = 0;
    rb->overflow_count = 0;
}

/* ── UART Initialization ─────────────────────────────────────── */

void UART_Init(uint32_t baudrate)
{
    /* Reset ring buffer */
    RingBuffer_Reset(&rx_ring);

    /* Enable USART1 clock */
    RCC_APB2ENR |= RCC_APB2ENR_USART1EN;

    /* Configure baud rate */
    USART1->BRR = SYSTEM_CLOCK_HZ / baudrate;

    /* Enable RX, TX, RXNE interrupt, and USART */
    USART1->CR1 = USART_CR1_RE | USART_CR1_TE | USART_CR1_RXNEIE | USART_CR1_UE;

    /* 8N1 (default in CR1/CR2) — no changes needed */

    /* Enable USART1 interrupt in NVIC */
    NVIC_EnableIRQ(USART1_IRQn);
}

/* ── USART1 Interrupt Service Routine ────────────────────────── */

/**
 * @brief USART1 ISR — Reads received byte into ring buffer.
 *
 * CRITICAL: All error flags (ORE, FE, NE, PE) are cleared to prevent
 * interrupt storms. The overrun flag in particular must be cleared by
 * reading SR then DR, per the STM32 reference manual.
 */
void USART1_IRQHandler(void)
{
    uint32_t sr = USART1->SR;

    /* Handle errors FIRST to prevent ISR storm */
    if (sr & (USART_SR_ORE | USART_SR_FE | USART_SR_NE | USART_SR_PE)) {
        /* Clear error flags: read SR then read DR (per RM0008 §27.6.1) */
        (void)USART1->DR;
        return;
    }

    /* Normal data reception */
    if (sr & USART_SR_RXNE) {
        uint8_t byte = (uint8_t)(USART1->DR & 0xFFU);
        RingBuffer_Write(&rx_ring, byte);
    }
}

/* ── Transmit Functions ──────────────────────────────────────── */

void UART_Transmit(const uint8_t *data, uint16_t len)
{
    for (uint16_t i = 0; i < len; i++) {
        /* Wait for TX buffer empty */
        while (!(USART1->SR & USART_SR_TXE)) {
            /* Spin — in RTOS, yield here */
        }
        USART1->DR = data[i];
    }

    /* Wait for transmission complete */
    while (!(USART1->SR & USART_SR_TC)) {
        /* Spin */
    }
}

void UART_TransmitFrame(const uint8_t *data, uint16_t len)
{
    /* Direct pass-through — frame is already built with SOF/EOF */
    UART_Transmit(data, len);
}

/* ── Accessor ────────────────────────────────────────────────── */

RingBuffer_t* UART_GetRxBuffer(void)
{
    return &rx_ring;
}
