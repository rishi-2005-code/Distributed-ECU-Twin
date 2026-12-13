#pragma once
#include <Arduino.h>
#include <Wire.h>
#include "recorder_data.hpp"
#ifdef FLEET_WIRELESS
#include "wireless.hpp"
#endif

namespace rig {
constexpr uint8_t ACCEL = 0x68, INA = 0x40, TACH_PIN = 27, TMP_PIN = 34;
static portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
static volatile uint32_t lastEdge = 0, period = 0;
static volatile bool seen = false;
static uint32_t nextSample = 0, sequence = 0;
static bool imuOK = false, inaOK = false;

void IRAM_ATTR tick() {
  const uint32_t now = micros();
  portENTER_CRITICAL_ISR(&mux);
  const uint32_t dt = now - lastEdge;
  if (!seen || dt >= 200) {
    period = seen ? dt : 0;
    seen = true;
    lastEdge = now;
  }
  portEXIT_CRITICAL_ISR(&mux);
}
bool readReg(uint8_t addr, uint8_t reg, uint8_t* data, uint8_t n) {
  Wire.beginTransmission(addr);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0 || Wire.requestFrom(addr, n) != n) return false;
  for (unsigned i = 0; i < n; ++i) data[i] = uint8_t(Wire.read());
  return true;
}
bool reg16(uint8_t reg, uint16_t& out) {
  uint8_t b[2];
  if (!readReg(INA, reg, b, 2)) return false;
  out = uint16_t(b[0] << 8) | b[1];
  return true;
}
bool mpu(uint8_t reg, uint8_t value) {
  Wire.beginTransmission(ACCEL);
  Wire.write(reg);
  Wire.write(value);
  return Wire.endTransmission() == 0;
}
bool setupMeter() {
  uint16_t maker = 0, chip = 0;
  if (!reg16(0xfe, maker) || maker != 0x5449 || !reg16(0xff, chip) || (chip >> 4) != 0x226)
    return false;
  Wire.beginTransmission(INA);
  Wire.write(0);
  Wire.write(0x41);
  Wire.write(0x27);
  return Wire.endTransmission() == 0;
}
void sample(uint32_t now, bool late) {
  Reading r = {};
  r.ms = now;
  r.seq = sequence++;
  if (late) r.flags |= LATE;
  portENTER_CRITICAL(&mux);
  uint32_t dt = period, age = micros() - lastEdge;
  if (age > 250000) {
    seen = false;
    period = 0;
  }
  portEXIT_CRITICAL(&mux);
  r.speed = rpm(dt, age);
  uint8_t data[6];
  if (imuOK && readReg(ACCEL, 0x3b, data, 6)) {
    for (unsigned i = 0; i < 3; ++i) r.axes[i] = int16_t(data[2 * i] << 8 | data[2 * i + 1]);
  } else
    r.flags |= IMU;
  uint16_t shunt = 0;
  if (!inaOK || !reg16(2, r.bus) || !reg16(1, shunt)) r.flags |= METER;
  r.shunt = int16_t(shunt);
  r.mv = analogReadMilliVolts(TMP_PIN);
#ifdef FLEET_WIRELESS
  radio::ingest(r);
#endif
  char line[160];
  if (encode(line, sizeof(line), r)) Serial.println(line);
}
}  // namespace rig

void setup() {
  using namespace rig;
  Serial.begin(230400);
#ifdef FLEET_WIRELESS
  radio::start();
#endif
  pinMode(TACH_PIN, INPUT);
  attachInterrupt(digitalPinToInterrupt(TACH_PIN), tick, FALLING);
  pinMode(TMP_PIN, INPUT);
  analogSetPinAttenuation(TMP_PIN, ADC_11db);
  Wire.begin(21, 22, 400000);
  Wire.setTimeOut(3);
  delay(100);
  uint8_t id = 0;
  imuOK = readReg(ACCEL, 0x75, &id, 1) && id == 0x68 && mpu(0x6b, 1);
  delay(100);
  // ±2 g, DLPF 21 Hz, internal rate 1 kHz divided by 10.
  imuOK = imuOK && mpu(0x1a, 4) && mpu(0x1c, 0) && mpu(0x19, 9);
  inaOK = setupMeter();
  nextSample = millis() + 20;
}
void loop() {
  using namespace rig;
  if (Serial.available() && Serial.read() == '?') Serial.println("ID recorder-v1");
  const uint32_t now = millis();
  if (int32_t(now - nextSample) < 0) {
    delay(1);
    return;
  }
  bool late = (now - nextSample) >= 10;
  nextSample = (late ? now : nextSample) + 10;
  sample(now, late);
}
