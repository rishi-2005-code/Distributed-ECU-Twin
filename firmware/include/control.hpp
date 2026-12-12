#pragma once
#include "bus.hpp"

namespace ecu {
class Controller {
  Output out;
  uint32_t last = 0;
  unsigned stable = 0, low = 0, stuck = 0;
  float integral = 0, reference = 0;
  bool seen = false, cooling = false;

 public:
  const Output& value() const { return out; }
  void trip(uint16_t bits) {
    out.state = TRIPPED;
    out.faults |= bits;
    out.target = 0;
    out.duty = 0;
    out.fan = 1;
    integral = 0;
    reference = 0;
    stable = 0;
  }
  bool check(uint32_t now) {
    if (seen && now - last >= EXPIRY && !(out.faults & STALE)) {
      trip(STALE);
      return true;
    }
    return false;
  }
  bool arm(uint32_t now) {
    if (out.state != IDLE || stable < 30 || now - last >= PERIOD * 2) return false;
    out.state = RUN;
    return true;
  }
  bool clear(uint32_t now) {
    if (out.state != TRIPPED || stable < 30 || now - last >= PERIOD * 2) return false;
    out = Output();
    low = stuck = 0;
    stable = 0;
    return true;
  }
  Output step(uint32_t now, const Sample& s, uint16_t goal = 1800) {
    check(now);
    if (!seen || now - last > 2 * PERIOD) stable = 0;
    seen = true;
    last = now;
    out.seq = s.seq;
    uint16_t fault = 0;
    if (!s.ok || !std::isfinite(s.temp) || !std::isfinite(s.current) ||
        !std::isfinite(s.voltage) || !std::isfinite(s.rpm) || !std::isfinite(s.accel) ||
        !std::isfinite(s.fanRpm) || !std::isfinite(s.load) || s.temp < -20 || s.temp > 140 ||
        s.rpm < 0 || s.voltage > 14.5f || s.current < -0.4f || s.load < 2 || s.load > 25)
      fault |= SENSOR;
    if (s.temp >= 70) fault |= HOT;
    if (s.current > 4) fault |= CURRENT;
    if (s.rpm > 2850) fault |= SPEED;
    if (s.voltage < 9) fault |= UNDERVOLT;
    if (out.fan >= 0.4f && s.fanRpm < 150) {
      if (low < 100) ++low;
    } else
      low = 0;
    if (low >= 100) fault |= FAN;
    if (out.duty > 0.40f && s.rpm < 100) {
      if (stuck < 30) ++stuck;
    } else
      stuck = 0;
    if (stuck >= 30) fault |= STALL;
    if (fault) trip(fault);
    if (!fault && s.temp < 50 && s.rpm < 90 && s.current < 0.4f) {
      if (stable < 30) ++stable;
    } else
      stable = 0;
    if (out.state == TRIPPED) return out;
    if (s.temp >= 40) cooling = true;
    if (s.temp <= 36) cooling = false;
    out.fan = cooling ? clip(0.4f + 0.03f * (s.temp - 40), 0.4f, 1.f) : 0;
    if (out.state != RUN) return out;
    // Per-cycle ramp, speed PI with feed-forward and conditional integration.
    const float dest = clip(goal, 0, 2400);
    reference += clip(dest - reference, -18, 18);
    out.target = uint16_t(reference / 10) * 10;
    const float err = reference - s.rpm;
    const float limit = clip(0.90f - 0.018f * (s.temp - 55), 0.55f, 0.90f);
    const float raw = reference * 0.00335f / s.voltage + 0.00024f * err + integral;
    if ((raw < limit || err < 0) && (raw > 0 || err > 0))
      integral = clip(integral + 0.000012f * err, -0.3f, 0.55f);
    out.duty = clip(raw, 0, limit);
    return out;
  }
};
}  // namespace ecu
