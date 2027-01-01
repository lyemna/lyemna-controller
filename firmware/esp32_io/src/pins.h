// SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
// Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
//
// Pin map of the ESP32 test I/O on a YD-ESP32-S3 (ESP32-S3-DevKitC-1
// layout, N16R8). Change a list here, then start esp32_io.py with the
// same counts (--inputs, --outputs, --adcs, --touches): it checks them
// against the board's H line. tests/test_esp32_io.py reads this file.
//
// Pins left out on purpose:
//   0, 3, 45, 46  strapping pins (how the chip boots); 0 is the BOOT
//                 button, read as the "boot" pin
//   19, 20        the native USB port (the link to the PC)
//   35, 36, 37    used by the N16R8's octal PSRAM
//   43, 44        UART0, the board's "COM" USB port
//   48            the on-board RGB LED (led-red / -green / -blue)
// All pins are 3.3 V: never put 5 V or 24 V on them.
#pragma once
#include <stdint.h>

// Buttons and switches to GND (internal pull-up): in-00, in-01...
static const uint8_t INPUT_PINS[] = {6, 7, 8, 9, 10, 11, 40, 41, 42, 47};
// LEDs through a 220-330 ohm resistor to GND: out-00, out-01...
static const uint8_t OUTPUT_PINS[] = {14, 15, 16, 17, 18, 21, 38, 39};
// Potentiometers / joystick between 3.3 V and GND (ADC1 pins): adc-0...
static const uint8_t ADC_PINS[] = {1, 2, 4, 5};
// Touch pads (a bare wire or the terminal's screw): touch-0...
static const uint8_t TOUCH_PINS[] = {12, 13};

static const uint8_t BOOT_PIN = 0;
static const uint8_t RGB_LED_PIN = 48;
static const uint8_t RGB_LEVEL = 40;   // 0..255: bright enough, not blinding

#define COUNT(a) (sizeof(a) / sizeof((a)[0]))
