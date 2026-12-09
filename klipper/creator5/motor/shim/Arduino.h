// SPDX-License-Identifier: GPL-3.0-or-later
//
// Kiln's stand-in for the Arduino core, for building SimpleFOC without it
// (docs/creator5/simplefoc.md, "The shim").
//
// SimpleFOC includes "Arduino.h" from nearly every header. This file
// declares only what SimpleFOC's portable part (motor, FOC loop, PID,
// low-pass filter, stepper driver, generic current sense, generic sensor,
// the MXLEMMING observer) uses: time, a few pin functions, a minimal Print
// class and the abs/min/max helpers. The functions are implemented in
// arduino_shim.cpp on top of the backend in simplefoc_platform.h (the
// host simulation's clock here, Klipper's timer on the MCU later).
//
// Written from the Arduino API's documented behavior, not from the Arduino
// core's code.
#ifndef KILN_SIMPLEFOC_SHIM_ARDUINO_H
#define KILN_SIMPLEFOC_SHIM_ARDUINO_H

#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include <math.h>
#include <stdlib.h>

#ifdef __cplusplus
#include <cmath>
#include <cstdlib>
// Arduino's abs() takes any arithmetic type. SimpleFOC calls it on floats
// (StepperDriver4PWM::setPwm, the observer), where C's int abs() would
// truncate: take the C++ overloads into the global namespace.
using std::abs;
#endif

#define HIGH 1
#define LOW 0
#define INPUT 0
#define OUTPUT 1
#define INPUT_PULLUP 2

typedef bool boolean;
typedef uint8_t byte;

#ifdef __cplusplus

unsigned long micros(void);
unsigned long millis(void);
void delay(unsigned long ms);
void delayMicroseconds(unsigned int us);

void pinMode(int pin, int mode);
void digitalWrite(int pin, int value);
int digitalRead(int pin);
int analogRead(int pin);
void analogWrite(int pin, int value);

#include <type_traits>
// By value (a reference return would dangle: the arguments are copies).
template <typename A, typename B>
static inline typename std::common_type<A, B>::type min(A a, B b) { return a < b ? a : b; }
template <typename A, typename B>
static inline typename std::common_type<A, B>::type max(A a, B b) { return a > b ? a : b; }

// F("text") marks flash strings on AVR; here a plain string.
class __FlashStringHelper;
#define F(s) (reinterpret_cast<const __FlashStringHelper *>(s))

// Only so SimpleFOCDebug's String overloads compile; nothing builds one.
class String {
public:
    explicit String(const char *s = "") : s_(s) {}
    const char *c_str() const { return s_; }
private:
    const char *s_;
};
class StringSumHelper : public String {
public:
    explicit StringSumHelper(const char *s = "") : String(s) {}
};

// A text sink: one virtual write(), formatting in arduino_shim.cpp
// without printf (no float printf in the MCU build).
// No virtual destructor: Print objects are never deleted, and a trivial
// destructor keeps the global Serial free of a static constructor (Klipper's
// start-up runs none) and of an atexit registration.
class Print {
protected:
    ~Print() = default;
public:
    virtual size_t write(uint8_t c) = 0;
    virtual size_t write(const uint8_t *buf, size_t len);

    size_t print(const char *s);
    size_t print(const __FlashStringHelper *s);
    size_t print(const String &s);
    size_t print(char c);
    size_t print(int v, int base = 10);
    size_t print(unsigned int v, int base = 10);
    size_t print(long v, int base = 10);
    size_t print(unsigned long v, int base = 10);
    size_t print(double v, int digits = 2);

    size_t println(void);
    size_t println(const char *s);
    size_t println(const __FlashStringHelper *s);
    size_t println(const String &s);
    size_t println(char c);
    size_t println(int v, int base = 10);
    size_t println(unsigned int v, int base = 10);
    size_t println(long v, int base = 10);
    size_t println(unsigned long v, int base = 10);
    size_t println(double v, int digits = 2);
};

// SimpleFOCDebug::enable() defaults to &Serial. Writes go to the
// backend's text output (simplefoc_platform_write).
class ShimSerial : public Print {
public:
    size_t write(uint8_t c) override;
    size_t write(const uint8_t *buf, size_t len) override;
};
extern ShimSerial Serial;

#endif // __cplusplus

#endif // KILN_SIMPLEFOC_SHIM_ARDUINO_H
