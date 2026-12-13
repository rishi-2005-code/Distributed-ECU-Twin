#pragma once
#include <stddef.h>
#include <stdint.h>
#include <string.h>

// A portable read-only Modbus RTU endpoint. Call only for a complete RTU frame.
// The application must latch the snapshot before passing it to respond().
namespace industrial {
enum { words = 30, replySize = 5 + 2 * words };
struct Snapshot {
  uint16_t flags;  // any nonzero value pauses condition inference
  uint32_t epoch;
  float seconds, rpm, tempC, ambientC, vibrationMg, amps, kW, pf, hours, loadPct, flowM3h, headM;
  uint16_t present; // optional values: hours=1, load=2, flow=4, head=8
};
inline uint16_t crc(const uint8_t* p, size_t n) {
  uint16_t c = 0xffff;
  for (size_t i = 0; i < n; ++i) {
    c ^= p[i];
    for (int j = 0; j < 8; ++j) c = (c & 1) ? (c >> 1) ^ 0xa001 : c >> 1;
  }
  return c;
}
inline void put32(uint8_t* out, uint32_t x) {
  for (int i = 0; i < 4; ++i) out[i] = uint8_t(x >> (24 - 8 * i));
}
inline size_t respond(const uint8_t* q, size_t n, uint8_t id, const Snapshot& a,
                      uint8_t* out, size_t capacity) {
  static_assert(sizeof(float) == 4, "Requires binary32");
  if (!q || !out || n != 8 || id < 1 || id > 247 || q[0] != id || q[1] != 4 ||
      q[2] || q[3] || q[4] || q[5] != words || crc(q,8) != 0 || capacity < replySize ||
      (a.present & ~15)) return 0;
  out[0] = id;
  out[1] = 4;
  out[2] = 2 * words;
  put32(out + 3, (uint32_t(0xec01) << 16) | a.flags);
  put32(out + 7, a.epoch);
  const float readings[] = {a.seconds, a.rpm, a.tempC, a.ambientC, a.vibrationMg, a.amps,
                            a.kW, a.pf, a.hours, a.loadPct, a.flowM3h, a.headM};
  for (int i = 0; i < 12; ++i) {
    uint32_t bits;
    memcpy(&bits, readings + i, 4);
    if (i >= 8 && !(a.present & (1u << (i - 8)))) bits = 0;
    put32(out + 11 + 4 * i, bits);
  }
  put32(out + 59, uint32_t(a.present) << 16);
  uint16_t c = crc(out,replySize - 2);
  out[replySize - 2] = uint8_t(c);
  out[replySize - 1] = uint8_t(c >> 8);
  return replySize;
}
}  // namespace industrial
