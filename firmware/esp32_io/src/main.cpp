// SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
// Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
//
// ESP32 test I/O: an ESP32-S3 as HAL inputs and outputs over USB, for
// esp32_io.py. The line protocol is described in cnc_ui/esp32_io_protocol.py
// (docs/dev/esp32-io.md). Not a safety device.
#include <Arduino.h>

#include "pins.h"

static const int PROTOCOL = 1;
static const uint32_t DEBOUNCE_MS = 5;
static const uint32_t STATE_PERIOD_MS = 50;
static const uint32_t WATCHDOG_MS = 500;     // outputs off without an O line
static const size_t IO_LINE_MAX = 96;
static const uint32_t TOUCH_CALIBRATE_MS = 300;

static_assert(COUNT(INPUT_PINS) <= 32 && COUNT(OUTPUT_PINS) <= 32, "masks are 32 bits");
static_assert(COUNT(ADC_PINS) <= 8 && COUNT(TOUCH_PINS) <= 8, "esp32_io_protocol limits");

static uint32_t stableInputs = 0;     // debounced, bit n = INPUT_PINS[n] closed to GND
static uint32_t rawInputs = 0;
static uint32_t rawSince = 0;
static uint32_t touches = 0;
static uint32_t touchBase[COUNT(TOUCH_PINS)];
static bool boot = false;
static uint32_t lastSent = 0;
static uint32_t lastOutputs = 0;      // when the PC last sent an O line
static char line[IO_LINE_MAX + 1];
static size_t lineLen = 0;
static bool lineTooLong = false;

static void sendHello() {
  Serial.printf("H esp32_io %d %u %u %u %u\n", PROTOCOL, (unsigned)COUNT(INPUT_PINS),
                (unsigned)COUNT(OUTPUT_PINS), (unsigned)COUNT(ADC_PINS), (unsigned)COUNT(TOUCH_PINS));
}

static void sendState() {
  char out[IO_LINE_MAX + 1];
  int n = snprintf(out, sizeof(out), "S %lx %lx %d", (unsigned long)stableInputs, (unsigned long)touches,
                   boot ? 1 : 0);
  for (size_t i = 0; i < COUNT(ADC_PINS) && n > 0 && n < (int)sizeof(out); i++) {
    n += snprintf(out + n, sizeof(out) - n, " %u", (unsigned)analogRead(ADC_PINS[i]));
  }
  if (n > 0 && n < (int)sizeof(out) - 1) {
    out[n++] = '\n';
    Serial.write((const uint8_t *)out, n);
  }
}

static void setOutputs(uint32_t mask, uint8_t rgb) {
  for (size_t i = 0; i < COUNT(OUTPUT_PINS); i++) {
    digitalWrite(OUTPUT_PINS[i], (mask >> i) & 1 ? HIGH : LOW);
  }
  neopixelWrite(RGB_LED_PIN, rgb & 1 ? RGB_LEVEL : 0, rgb & 2 ? RGB_LEVEL : 0, rgb & 4 ? RGB_LEVEL : 0);
}

// "O <hex> <rgb>": anything else (or a bit above the outputs) is ignored,
// so a garbled line never switches an output.
static void handleLine(const char *text) {
  if (text[0] == '?' && text[1] == '\0') {
    sendHello();
    return;
  }
  if (text[0] != 'O' || text[1] != ' ') return;
  char *end = nullptr;
  unsigned long mask = strtoul(text + 2, &end, 16);
  if (end == text + 2 || *end != ' ') return;
  char *end2 = nullptr;
  unsigned long rgb = strtoul(end + 1, &end2, 10);
  if (end2 == end + 1 || *end2 != '\0' || rgb > 7) return;
  if (COUNT(OUTPUT_PINS) < 32 && (mask >> COUNT(OUTPUT_PINS))) return;
  setOutputs((uint32_t)mask, (uint8_t)rgb);
  lastOutputs = millis();
}

static void readSerial() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\r') continue;
    if (c == '\n') {
      line[lineLen] = '\0';
      if (!lineTooLong && lineLen > 0) handleLine(line);
      lineLen = 0;
      lineTooLong = false;
    } else if (lineLen < IO_LINE_MAX) {
      line[lineLen++] = c;
    } else {
      lineTooLong = true;   // dropped whole at its end of line
    }
  }
}

static uint32_t readInputs() {
  uint32_t mask = 0;
  for (size_t i = 0; i < COUNT(INPUT_PINS); i++) {
    if (digitalRead(INPUT_PINS[i]) == LOW) mask |= 1UL << i;   // closed to GND = on
  }
  return mask;
}

// On the ESP32-S3 a touch raises touchRead(); a third above the value
// read at start (nothing touching) counts as touched.
static uint32_t readTouches() {
  uint32_t mask = 0;
  for (size_t i = 0; i < COUNT(TOUCH_PINS); i++) {
    uint32_t value = touchRead(TOUCH_PINS[i]);
    if (value > touchBase[i] + touchBase[i] / 3) mask |= 1UL << i;
  }
  return mask;
}

void setup() {
  for (size_t i = 0; i < COUNT(OUTPUT_PINS); i++) {
    pinMode(OUTPUT_PINS[i], OUTPUT);
    digitalWrite(OUTPUT_PINS[i], LOW);
  }
  for (size_t i = 0; i < COUNT(INPUT_PINS); i++) pinMode(INPUT_PINS[i], INPUT_PULLUP);
  pinMode(BOOT_PIN, INPUT_PULLUP);
  analogReadResolution(12);
  setOutputs(0, 0);
  Serial.begin(115200);
  uint32_t start = millis();
  uint32_t samples = 0;
  uint64_t sums[COUNT(TOUCH_PINS)] = {0};
  while (millis() - start < TOUCH_CALIBRATE_MS) {   // nobody touches the pads at power on
    for (size_t i = 0; i < COUNT(TOUCH_PINS); i++) sums[i] += touchRead(TOUCH_PINS[i]);
    samples++;
  }
  for (size_t i = 0; i < COUNT(TOUCH_PINS); i++) touchBase[i] = samples ? sums[i] / samples : 0;
  stableInputs = rawInputs = readInputs();
  rawSince = millis();
  lastOutputs = millis();
  sendHello();
}

void loop() {
  uint32_t now = millis();
  readSerial();

  bool changed = false;
  uint32_t inputs = readInputs();
  if (inputs != rawInputs) {
    rawInputs = inputs;
    rawSince = now;
  } else if (inputs != stableInputs && now - rawSince >= DEBOUNCE_MS) {
    stableInputs = inputs;
    changed = true;
  }
  uint32_t t = readTouches();
  if (t != touches) {
    touches = t;
    changed = true;
  }
  bool b = digitalRead(BOOT_PIN) == LOW;
  if (b != boot) {
    boot = b;
    changed = true;
  }

  if (now - lastOutputs > WATCHDOG_MS) {
    setOutputs(0, 0);          // the PC is gone: nothing stays on
    lastOutputs = now;         // and re-checked every WATCHDOG_MS
  }
  if (changed || now - lastSent >= STATE_PERIOD_MS) {
    sendState();
    lastSent = now;
  }
  delay(1);
}
