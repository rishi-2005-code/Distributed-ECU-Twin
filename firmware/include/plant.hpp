#pragma once
#include "bus.hpp"
#include <string.h>

namespace ecu {
enum Scenario {
  HEALTHY,
  DRAG,
  IMBALANCE,
  WINDING,
  HEAT,
  FAN_LOSS,
  DISCONNECT,
  DROPOUT,
  JAM,
  BROWNOUT,
  BIAS,
  N_CASES
};
constexpr const char* NAMES[] = {"healthy", "drag",    "imbalance", "winding",  "heat", "fan",
                                 "sensor",  "dropout", "jam",       "brownout", "bias"};
inline int scenario(const char* name) {
  for (int i = 0; i < N_CASES; i++)
    if (!strcmp(NAMES[i], name)) return i;
  return -1;
}
struct X {
  float i = 0, w = 0, t = 25;
  X() = default;
  X(float a, float b, float c) : i(a), w(b), t(c) {}
  X operator+(X b) const { return X(i + b.i, w + b.w, t + b.t); }
  X operator*(float a) const { return X(i * a, w * a, t * a); }
};
// Averaged 12 V drive with ideal freewheel and resistively loaded PM generator.
class Plant {
  uint32_t rng;
  Scenario mode;
  float b0, r0, ambient, supply, phase = 0, fanSpeed = 0, previousDuty = 0;
  float drag = 0, r = 0, heat = 0, severity = 0, load = 0, voltage = 0;
  bool locked = false;
  X x;
  float randomUnit() {
    rng = 1664525U * rng + 1013904223U;
    return (float(rng >> 8) / 8388608.f) - 1.f;
  }
  X slope(const X& a, float drive, float fan) const {
    float di = (drive * voltage - r * a.i - 0.032f * a.w) / 0.010f;
    float dw = (0.032f * a.i - (drag + 0.026f * 0.026f / (load + 1)) * a.w) / 0.00024f;
    float dt = (r * a.i * a.i + 0.35f * drag * a.w * a.w + heat -
                (0.17f + 0.65f * fan) * (a.t - ambient)) /
               8.f;
    return X(a.i <= 0 && di < 0 ? 0 : di, locked ? 0 : dw, dt);
  }

 public:
  explicit Plant(uint32_t seed = 42, Scenario which = HEALTHY) : rng(seed), mode(which) {
    b0 = 0.00012f * (1 + 0.065f * randomUnit());
    r0 = 1.4f * (1 + 0.04f * randomUnit());
    ambient = 25 + 2 * randomUnit();
    x.t = ambient;
    supply = 12 + 0.4f * randomUnit();
  }
  void inject(Scenario which) { mode = which; }
  Sample sense(uint32_t tick) {
    float t = tick * 0.01f;
    severity = clip((t - 5) / 10, 0, 1);
    float a = t >= 5 ? 1.f : 0.f;
    drag = b0 * (1 + (mode == DRAG ? 1.7f * severity : 0));
    r = r0 * (1 + (mode == WINDING ? 0.65f * severity : 0));
    heat = (mode == HEAT ? 95 : mode == FAN_LOSS ? 24 : 0) * a;
    locked = mode == JAM && t >= 5;
    if (locked) x.w = 0;
    voltage = supply - (mode == BROWNOUT ? 4.f * a : 0.f);
    load = t < 3 ? 12 : t < 10 ? 5 : t < 16 ? 9 : 6;
    Sample s;
    s.seq = uint8_t(tick);
    s.rpm = clip(x.w * 60 / (2 * PI_F) + randomUnit() * 4, 0, 6000);
    s.temp = x.t + 0.08f * randomUnit() + (mode == BIAS ? 12 * severity : 0);
    s.fanRpm = fanSpeed;
    s.voltage = voltage + 0.02f * randomUnit();
    s.load = load;
    s.current = previousDuty * x.i + 0.012f * randomUnit();
    const float amplitude = 24 + (mode == IMBALANCE ? 140 * severity
                                  : mode == DRAG    ? 28 * severity
                                                    : 0);
    s.accel = amplitude * clip(x.w / 190, 0, 1.6f) * sinf(phase) + 10 * randomUnit();
    s.ok = !(mode == DISCONNECT && t >= 5);
    return s;
  }
  bool present(uint32_t tick) const { return !(mode == DROPOUT && tick >= 500 && tick < 525); }
  void advance(const Output& c) {
    previousDuty = c.duty;
    fanSpeed += (c.fan * 3200 - fanSpeed) * 0.06f;
    if (mode == FAN_LOSS && heat > 0) fanSpeed = 0;
    float fan = fanSpeed / 3200;
    for (int j = 0; j < 10; j++) {
      const float h = 0.001f;
      const X k1 = slope(x, c.duty, fan);
      const X k2 = slope(x + k1 * (h / 2), c.duty, fan);
      const X k3 = slope(x + k2 * (h / 2), c.duty, fan);
      const X k4 = slope(x + k3 * h, c.duty, fan);
      x = x + (k1 + k2 * 2 + k3 * 2 + k4) * (h / 6);
      if (x.i < 0) x.i = 0;
      if (x.w < 0) x.w = 0;
      phase += x.w * h;
      if (phase > 2 * PI_F) phase -= 2 * PI_F;
    }
  }
};
}  // namespace ecu
