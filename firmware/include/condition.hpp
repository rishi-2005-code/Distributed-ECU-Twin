#pragma once
#include "bus.hpp"
#include "tree.hpp"
namespace ecu {
constexpr uint16_t EDGE_ID = 0x118, BEAT_ID = 0x180;
inline uint8_t checksum(const Frame& f) {
  uint8_t c = 0xff;
  for (unsigned k = 0; k < 7; k++) {
    c ^= f.d[k];
    for (int b = 0; b < 8; b++) c = (c & 128) ? (c << 1) ^ 0x1d : c << 1;
  }
  return c ^ 0xff;
}

inline Frame heartbeat(unsigned role, uint8_t counter, uint32_t peakUs, unsigned stack,
                       uint32_t lost) {
  Frame f(BEAT_ID + role, counter);
  f.d[1] = 2;
  f.put(2, peakUs > 65535 ? 65535 : peakUs);
  f.put(4, stack > 65535 ? 65535 : stack);
  f.d[6] = lost > 255 ? 255 : lost;
  f.d[7] = checksum(f);
  return f;
}

// Read-only, bench-local ISO-TP single frames. Never dispatch writes or resets.
inline bool diagnostic(const Frame& request, const Output& o, Frame& reply) {
  if (request.id != 0x700 || request.d[0] != 3 || request.d[1] != 0x22 || request.d[2] != 0xf1)
    return false;
  uint8_t did = request.d[3];
  if (did != 0xa0 && did != 0xa1) return false;
  reply = Frame(0x708, 5);
  reply.d[1] = 0x62;
  reply.d[2] = 0xf1;
  reply.d[3] = did;
  const uint16_t value = did == 0xa0 ? o.faults : 0x0200;
  reply.d[4] = value >> 8;
  reply.d[5] = value & 255;
  return true;
}

class Edge {
  struct Entry {
    float r, b, accel;
  };
  Entry ring[100]{};
  unsigned n = 0, pos = 0, hop = 0;
  uint32_t last = 0;
  uint8_t prev = 0;
  float load = 0;
  static int8_t q(float x) { return int8_t(lroundf(clip(x, -127, 127))); }

 public:
  void reset() { n = pos = hop = 0; }
  bool accept(uint32_t now, const Sample& s, const Output& o, Frame& frame) {
    if (!s.ok || o.state != RUN || o.faults || o.seq != s.seq || s.rpm < 1000 || s.rpm > 2300 ||
        o.duty < .25f || s.current < .3f * o.duty || fabsf(o.target - s.rpm) > 45 || s.load < 2 ||
        s.load > 25) {
      reset();
      return false;
    }
    if (n && (uint8_t(s.seq - prev) != 1 || now - last < 4 || now - last > 16 ||
              fabsf(s.load - load) > .05f))
      reset();
    prev = s.seq;
    last = now;
    load = s.load;
    const float w = s.rpm * PI_F / 30, i = s.current / o.duty;
    ring[pos] = {(o.duty * s.voltage - .032f * w) / i,
                 .032f * i / w - .026f * .026f / (1 + s.load), s.accel};
    pos = (pos + 1) % 100;
    if (n < 100) n++;
    if (++hop < 50 || n != 100) return false;
    hop = 0;
    float r = 0, b = 0, x = 0, xx = 0;
    for (const Entry& e : ring) {
      r += e.r;
      b += e.b;
      x += e.accel;
      xx += e.accel * e.accel;
    }
    const float rms = sqrtf(fmaxf(0, xx / 100 - x * x / 10000));
    int8_t v[3] = {q((r / 100 - 1.4f) * 90), q(b * 4000 - 48), q(rms - 18)};
    frame = Frame(EDGE_ID, s.seq);
    frame.d[1] = classify(v);
    for (unsigned j = 0; j < 3; ++j) frame.d[2 + j] = uint8_t(v[j]);
    frame.put(5, uint16_t(lroundf(rms)));
    frame.d[7] = checksum(frame);
    return true;
  }
};
}  // namespace ecu
