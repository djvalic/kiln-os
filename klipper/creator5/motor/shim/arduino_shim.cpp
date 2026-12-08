// SPDX-License-Identifier: GPL-3.0-or-later
//
// Kiln's Arduino stand-in for SimpleFOC: time, pins, Print, and SimpleFOC's
// PWM hardware API, on the backend hooks of simplefoc_platform.h.
// See Arduino.h in this folder and docs/creator5/simplefoc.md.
#include "Arduino.h"
#include "simplefoc_platform.h"

// SimpleFOC's hardware API declarations (drivers/hardware_api.h), so the
// signatures below are checked against the pinned SimpleFOC.
#include "drivers/hardware_api.h"

// ---- time ----

unsigned long micros(void) { return simplefoc_platform_micros(); }
unsigned long millis(void) { return simplefoc_platform_micros() / 1000u; }
void delay(unsigned long ms) { simplefoc_platform_delay_us((uint32_t)(ms * 1000u)); }
void delayMicroseconds(unsigned int us) { simplefoc_platform_delay_us(us); }

// ---- pins ----
// SimpleFOC sets pin modes in its driver init; the board's power stage
// driver owns the pins, so modes are ignored here.

void pinMode(int, int) {}
void digitalWrite(int pin, int value) { simplefoc_platform_digital_write(pin, value); }
int digitalRead(int) { return 0; }
int analogRead(int) { return 0; }
void analogWrite(int, int) {}

// ---- SimpleFOC's PWM hardware API: four-PWM (two-phase) only ----
// The other variants (1, 2, 3, 6 PWM) are not linked: a build that needs
// them fails at link time instead of running on a stub.

void *_configure4PWM(long pwm_frequency, const int pin1A, const int pin1B,
                     const int pin2A, const int pin2B)
{
    const int pins[4] = {pin1A, pin1B, pin2A, pin2B};
    return simplefoc_platform_pwm4_configure(pwm_frequency, pins);
}

void _writeDutyCycle4PWM(float dc_1a, float dc_1b, float dc_2a, float dc_2b,
                         void *params)
{
    const float duty[4] = {dc_1a, dc_1b, dc_2a, dc_2b};
    simplefoc_platform_pwm4_write(params, duty);
}

// ---- Print ----

size_t Print::write(const uint8_t *buf, size_t len)
{
    size_t n = 0;
    while (len--)
        n += write(*buf++);
    return n;
}

size_t Print::print(const char *s) { return write((const uint8_t *)s, strlen(s)); }
size_t Print::print(const __FlashStringHelper *s) { return print((const char *)s); }
size_t Print::print(const String &s) { return print(s.c_str()); }
size_t Print::print(char c) { return write((uint8_t)c); }

static size_t print_unsigned(Print &p, unsigned long v, int base)
{
    char buf[8 * sizeof(long) + 1];
    char *e = buf + sizeof(buf), *s = e;
    if (base < 2 || base > 16)
        base = 10;
    do {
        unsigned d = v % base;
        *--s = (char)(d < 10 ? '0' + d : 'A' + d - 10);
        v /= base;
    } while (v);
    return p.write((const uint8_t *)s, e - s);
}

size_t Print::print(unsigned long v, int base) { return print_unsigned(*this, v, base); }
size_t Print::print(unsigned int v, int base) { return print_unsigned(*this, v, base); }
size_t Print::print(long v, int base)
{
    if (base == 10 && v < 0)
        return print('-') + print_unsigned(*this, 0ul - (unsigned long)v, 10);
    return print_unsigned(*this, (unsigned long)v, base);
}
size_t Print::print(int v, int base) { return print((long)v, base); }

size_t Print::print(double v, int digits)
{
    if (isnan(v))
        return print("nan");
    if (isinf(v))
        return print(v < 0 ? "-inf" : "inf");
    if (v > 4294967040.0 || v < -4294967040.0)
        return print("ovf");
    size_t n = 0;
    if (v < 0) {
        n += print('-');
        v = -v;
    }
    double rounding = 0.5;
    for (int i = 0; i < digits; i++)
        rounding /= 10.0;
    v += rounding;
    unsigned long whole = (unsigned long)v;
    n += print_unsigned(*this, whole, 10);
    if (digits > 0)
        n += print('.');
    double rest = v - (double)whole;
    while (digits-- > 0) {
        rest *= 10.0;
        int d = (int)rest;
        n += print((char)('0' + d));
        rest -= d;
    }
    return n;
}

size_t Print::println(void) { return print('\n'); }
size_t Print::println(const char *s) { return print(s) + println(); }
size_t Print::println(const __FlashStringHelper *s) { return print(s) + println(); }
size_t Print::println(const String &s) { return print(s) + println(); }
size_t Print::println(char c) { return print(c) + println(); }
size_t Print::println(int v, int base) { return print(v, base) + println(); }
size_t Print::println(unsigned int v, int base) { return print(v, base) + println(); }
size_t Print::println(long v, int base) { return print(v, base) + println(); }
size_t Print::println(unsigned long v, int base) { return print(v, base) + println(); }
size_t Print::println(double v, int digits) { return print(v, digits) + println(); }

size_t ShimSerial::write(uint8_t c)
{
    simplefoc_platform_write((const char *)&c, 1);
    return 1;
}

size_t ShimSerial::write(const uint8_t *buf, size_t len)
{
    simplefoc_platform_write((const char *)buf, len);
    return len;
}

ShimSerial Serial;
