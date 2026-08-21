/**
 * @file crc16.h
 * @brief CRC-16/CCITT implementation for UART frame integrity.
 *
 * Polynomial: 0x1021, Initial value: 0xFFFF
 * MUST produce identical results to the host Python implementation.
 */

#ifndef CRC16_H
#define CRC16_H

#include <stdint.h>
#include <stddef.h>

/**
 * @brief Compute CRC-16/CCITT over a byte buffer.
 *
 * @param data   Pointer to the data buffer.
 * @param length Number of bytes in the buffer.
 * @return       16-bit CRC value.
 */
uint16_t crc16_ccitt(const uint8_t *data, size_t length);

/**
 * @brief Update a running CRC with a single byte.
 *
 * Useful for computing CRC incrementally in the state machine parser.
 *
 * @param crc  Current CRC value.
 * @param byte The byte to fold in.
 * @return     Updated CRC value.
 */
uint16_t crc16_update(uint16_t crc, uint8_t byte);

#endif /* CRC16_H */
