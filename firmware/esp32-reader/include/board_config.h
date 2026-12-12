#pragma once

/**
 * Hardware configuration for FocusTag ESP32 NFC Reader.
 *
 * IMPORTANT (ADR-001 / Hardware Safety):
 * Physical ESP32 board and PN532-class breakout pins, voltage, and interface
 * (I2C / SPI / HSU) MUST be verified on the actual hardware before flashing.
 * Do not guess or assume pinouts.
 */

#ifndef HARDWARE_PINS_VERIFIED
#define HARDWARE_PINS_VERIFIED 0
#endif

// Select interface after physical jumper (SEL0/SEL1) inspection:
// 1 = I2C, 2 = SPI, 3 = HSU_UART
#ifndef NFC_INTERFACE_MODE
#define NFC_INTERFACE_MODE 0
#endif

// Unverified placeholders (-1). Replace ONLY after physical board inspection.
constexpr int PIN_UNVERIFIED = -1;

struct HardwarePinMap {
    int sda = PIN_UNVERIFIED;
    int scl = PIN_UNVERIFIED;
    int sck = PIN_UNVERIFIED;
    int miso = PIN_UNVERIFIED;
    int mosi = PIN_UNVERIFIED;
    int ss = PIN_UNVERIFIED;
    int irq = PIN_UNVERIFIED;
    int rst = PIN_UNVERIFIED;
    int uart_rx = PIN_UNVERIFIED;
    int uart_tx = PIN_UNVERIFIED;
    int led_green = PIN_UNVERIFIED;
    int led_red = PIN_UNVERIFIED;
    int buzzer = PIN_UNVERIFIED;
};

#ifndef LED_ACTIVE_HIGH
#define LED_ACTIVE_HIGH 1
#endif

#ifndef BUZZER_IS_PASSIVE
#define BUZZER_IS_PASSIVE 0
#endif

#if HARDWARE_PINS_VERIFIED == 1 && NFC_INTERFACE_MODE == 0
#error "NFC_INTERFACE_MODE must be set (1=I2C, 2=SPI, 3=HSU) when HARDWARE_PINS_VERIFIED=1."
#endif
