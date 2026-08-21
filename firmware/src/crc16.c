/**
 * @file crc16.c
 * @brief CRC-16/CCITT implementation.
 *
 * Polynomial: 0x1021 (x^16 + x^12 + x^5 + 1)
 * Initial value: 0xFFFF
 *
 * This MUST be bit-identical to the Python host:
 *   def crc16_ccitt(data, init=0xFFFF):
 *       crc = init
 *       for byte in data:
 *           crc ^= byte << 8
 *           for _ in range(8):
 *               if crc & 0x8000:
 *                   crc = (crc << 1) ^ 0x1021
 *               else:
 *                   crc = crc << 1
 *               crc &= 0xFFFF
 *       return crc
 */

#include "crc16.h"

uint16_t crc16_update(uint16_t crc, uint8_t byte)
{
    crc ^= (uint16_t)byte << 8;

    for (uint8_t i = 0; i < 8; i++) {
        if (crc & 0x8000) {
            crc = (crc << 1) ^ 0x1021;
        } else {
            crc = crc << 1;
        }
    }

    return crc & 0xFFFF;
}

uint16_t crc16_ccitt(const uint8_t *data, size_t length)
{
    uint16_t crc = 0xFFFF;

    for (size_t i = 0; i < length; i++) {
        crc = crc16_update(crc, data[i]);
    }

    return crc;
}
