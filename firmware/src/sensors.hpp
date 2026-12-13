#pragma once
#include <Wire.h>
#include "bus.hpp"

namespace sensors {
inline bool writeReg(uint8_t addr, uint8_t reg, uint8_t value) {
  Wire.beginTransmission(addr);
  Wire.write(reg);
  Wire.write(value);
  return Wire.endTransmission() == 0;
}
inline bool readWord(uint8_t addr, uint8_t reg, uint16_t& word) {
  Wire.beginTransmission(addr);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0 || Wire.requestFrom(addr, uint8_t(2)) != 2) return false;
  const int hi = Wire.read(), lo = Wire.read();
  word = uint16_t((hi << 8) | lo);
  return true;
}

struct Counter {
  volatile uint32_t prev = 0, period = 0;
  void IRAM_ATTR pulse() {
    const uint32_t t = micros(), delta = t - prev;
    if (delta > 500) {
      period = prev ? delta : 0;
      prev = t;
    }
  }
  float rpm(unsigned ppr) {
    noInterrupts();
    const uint32_t dt = period, last = prev;
    interrupts();
    if (dt == 0 || micros() - last > 250000) return 0;
    return 60000000.f / (dt * ppr);
  }
};

#if ROLE == 2
Counter shaft;
void IRAM_ATTR hall() { shaft.pulse(); }
bool initOK = false;
void begin() {
  Wire.begin(21, 22, 400000);
  Wire.setTimeOut(3);
  pinMode(27, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(27), hall, FALLING);
  // MPU6050: wake up, 44 Hz DLPF, +/- 2g.
  initOK = writeReg(0x68, 0x6b, 1);
  delay(100);
  initOK = initOK && writeReg(0x68, 0x1a, 3) && writeReg(0x68, 0x1c, 0);
}
ecu::Sample measure(uint8_t seq) {
  ecu::Sample s;
  s.seq = seq;
  uint16_t raw = 0;
  float mv = analogReadMilliVolts(34);
  s.ok = initOK && readWord(0x68, 0x3b, raw) && mv >= 300 && mv <= 1750;
  s.accel = int16_t(raw) * 1000.f / 16384.f;
  s.temp = (mv - 500.f) / 10.f;
  s.rpm = shaft.rpm(6);
  return s;
}
#elif ROLE == 5
Counter tach;
void IRAM_ATTR fan() { tach.pulse(); }
constexpr float SHUNT_OHMS = 0.010f, LOAD_OHMS = 8.0f;
void begin() {
  Wire.begin(21, 22, 400000);
  Wire.setTimeOut(3);
  pinMode(27, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(27), fan, FALLING);
}
ecu::Sample measure(uint8_t seq) {
  ecu::Sample s;
  s.seq = seq;
  uint16_t bus = 0, shunt = 0, id = 0;
  s.ok = readWord(0x40, 0xfe, id) && id == 0x5449 && readWord(0x40, 2, bus) &&
         readWord(0x40, 1, shunt);
  s.voltage = bus * .00125f;
  s.current = int16_t(shunt) * .0000025f / SHUNT_OHMS;
  s.load = LOAD_OHMS;
#ifdef VARIABLE_LOAD
  // Second INA226 measures voltage across a resistive load and its branch current.
  uint16_t outputV = 0, outputShunt = 0, outputId = 0;
  bool seen = readWord(0x41, 0xfe, outputId) && outputId == 0x5449 &&
              readWord(0x41, 2, outputV) && readWord(0x41, 1, outputShunt);
  float generatorV = outputV * .00125f;
  float generatorA = int16_t(outputShunt) * .0000025f / SHUNT_OHMS;
  // At standstill there is no identifiable resistance. Retain the configured
  // startup value below 0.25 V and reject inconsistent readings under load.
  if (generatorV >= .25f) {
    s.ok = s.ok && generatorA > .005f;
    if (generatorA > .005f) s.load = generatorV / generatorA;
  }
  s.ok = s.ok && seen && s.load >= 2.f && s.load <= 25.f;
#endif
  s.fanRpm = tach.rpm(2);
  return s;
}
#endif
}  // namespace sensors
