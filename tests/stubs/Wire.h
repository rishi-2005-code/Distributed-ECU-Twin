#pragma once
#include "Arduino.h"
#define IRAM_ATTR
constexpr int FALLING = 1;
inline void interrupts() {}
inline void noInterrupts() {}
inline int digitalPinToInterrupt(int i) { return i; }
inline void attachInterrupt(int, void (*)(), int) {}
inline uint32_t micros() { return clockMs * 1000; }
struct WireStub {
  uint16_t values[2][256]{};
  unsigned id = 0, reg = 0, idx = 0;
  bool missing = false;
  void begin(int, int, int) {}
  void setTimeOut(int) {}
  void beginTransmission(uint8_t addr) {
    assert(addr == 0x40 || addr == 0x41);
    id = addr - 0x40;
  }
  void write(uint8_t r) { reg = r; }
  int endTransmission(bool = true) { return id && missing ? 1 : 0; }
  int requestFrom(uint8_t, uint8_t n) {
    idx = 0;
    return n;
  }
  int read() { return idx++ == 0 ? values[id][reg] >> 8 : values[id][reg] & 255; }
};
static WireStub Wire;
