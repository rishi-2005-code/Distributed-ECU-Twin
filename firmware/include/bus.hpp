#pragma once
#include <cmath>
#include <stdint.h>
#include <stdio.h>

namespace ecu {
constexpr uint16_t MOTION = 0x101, POWER = 0x102, COMMAND = 0x110, STATUS_FRAME = 0x111;
constexpr uint32_t PERIOD = 10, EXPIRY = 50;
constexpr float PI_F = 3.14159265f;

inline float clip(float x, float lo, float hi) { return x < lo ? lo : x > hi ? hi : x; }
struct Sample {
  uint8_t seq = 0;
  float rpm = 0, temp = 25, accel = 0, voltage = 12, current = 0, load = 8, fanRpm = 0;
  bool ok = true;
};
enum State : uint8_t { IDLE, RUN, TRIPPED };
enum Fault : uint16_t {
  STALE = 1,
  SENSOR = 2,
  HOT = 4,
  CURRENT = 8,
  SPEED = 16,
  FAN = 32,
  UNDERVOLT = 64,
  STALL = 128,
  STOP = 256,
  TIMING = 512
};
struct Output {
  uint8_t seq = 0;
  float duty = 0, fan = 0;
  uint16_t target = 0, faults = 0;
  State state = IDLE;
};
struct Frame {
  uint16_t id;
  uint8_t d[8];
  explicit Frame(uint16_t ident = 0, uint8_t seq = 0) : id(ident), d{seq} {}
  void put(int i, uint16_t v) {
    d[i] = v & 255;
    d[i + 1] = v >> 8;
  }
  uint16_t get(int i) const { return uint16_t(d[i]) | (uint16_t(d[i + 1]) << 8); }
};
inline Frame motion(const Sample& s) {
  Frame f(MOTION, s.seq);
  f.put(1, lroundf(clip(s.rpm, 0, 65535)));
  f.put(3, int16_t(lroundf(clip(s.temp * 100, -32768, 32767))));
  f.put(5, int16_t(lroundf(clip(s.accel, -32768, 32767))));
  f.d[7] = s.ok ? 1 : 0;
  return f;
}
inline Frame power(const Sample& s) {
  Frame f(POWER, s.seq);
  f.put(1, lroundf(clip(s.voltage * 1000, 0, 65535)));
  f.put(3, int16_t(lroundf(clip(s.current * 1000, -32768, 32767))));
  f.d[5] = lroundf(clip(s.load * 10, 0, 255));
  f.put(6, lroundf(clip(s.fanRpm, 0, 65534)));
  if (!s.ok) f.put(6, 65535);
  return f;
}
inline bool unpack(const Frame& m, const Frame& p, Sample& s) {
  if (m.id != MOTION || p.id != POWER || m.d[0] != p.d[0]) return false;
  s.seq = m.d[0];
  s.rpm = m.get(1);
  s.temp = int16_t(m.get(3)) / 100.f;
  s.accel = int16_t(m.get(5));
  s.voltage = p.get(1) / 1000.f;
  s.current = int16_t(p.get(3)) / 1000.f;
  s.load = p.d[5] / 10.f;
  s.fanRpm = p.get(6);
  s.ok = m.d[7] == 1 && p.get(6) != 65535;
  return true;
}
inline Frame command(const Output& c, uint16_t id = COMMAND) {
  Frame f(id, c.seq);
  f.d[1] = uint8_t(c.state);
  f.put(2, lroundf(c.duty * 1000));
  f.d[4] = lroundf(c.fan * 100);
  f.put(5, c.faults);
  f.d[7] = c.target / 10;
  return f;
}
inline bool unpack(const Frame& f, Output& c) {
  if ((f.id != COMMAND && f.id != STATUS_FRAME) || f.d[1] > TRIPPED || f.get(2) > 1000 ||
      f.d[4] > 100 || (f.d[1] != RUN && f.get(2)) || (f.d[1] == RUN && f.get(5)))
    return false;
  c.seq = f.d[0];
  c.state = State(f.d[1]);
  c.duty = f.get(2) / 1000.f;
  c.fan = f.d[4] / 100.f;
  c.faults = f.get(5);
  c.target = f.d[7] * 10;
  return true;
}
// CAN messages can arrive out of order. Only consume a fresh, complete pair once.
class Pair {
  Frame m, p;
  uint32_t mt = 0, pt = 0, last = 0;
  uint8_t prev = 0;
  bool seen = false;

 public:
  bool accept(const Frame& f, uint32_t now, Sample& s) {
    if (f.id == MOTION) {
      m = f;
      mt = now;
    } else if (f.id == POWER) {
      p = f;
      pt = now;
    } else
      return false;
    if (now - mt >= PERIOD || now - pt >= PERIOD || !unpack(m, p, s)) return false;
    m.id = p.id = 0;
    const uint8_t delta = s.seq - prev;
    if (seen && now - last < EXPIRY && (delta == 0 || delta > 127)) return false;
    prev = s.seq;
    last = now;
    seen = true;
    return true;
  }
};
constexpr const char* HEADER =
    "ms,seq,rpm,temp_c,accel_mg,bus_v,bus_a,load_ohm,fan_rpm,valid,duty,fan,target_rpm,state,"
    "faults";
inline void csv(char* line, size_t cap, uint32_t ms, const Sample& s, const Output& c,
                bool valid) {
  snprintf(line, cap, "%lu,%u,%.0f,%.2f,%.0f,%.3f,%.3f,%.1f,%.0f,%u,%.3f,%.2f,%u,%u,%u",
           (unsigned long)ms, unsigned(s.seq), s.rpm, s.temp, s.accel, s.voltage, s.current,
           s.load, s.fanRpm, unsigned(valid && s.ok), c.duty, c.fan, unsigned(c.target),
           unsigned(c.state), unsigned(c.faults));
}
}  // namespace ecu
