#pragma once
#include <stdint.h>
#include <stdio.h>
#include <stddef.h>

// Isolated from the drive roles. All raw counts use the 6 V recorder profile.
namespace rig {
enum Flag { IMU = 1, METER = 2, TEMP = 4, CLIP = 8, LATE = 16, ELECTRICAL = 32 };
struct Reading {
  uint32_t ms, seq;
  float speed;
  uint16_t mv, bus;
  int16_t axes[3], shunt;
  uint8_t flags;
};

inline uint16_t crc16(const char* p, size_t n) {
  uint16_t crc = 0xffff;
  while (n--) {
    crc ^= uint16_t(uint8_t(*p++)) << 8;
    for (int j = 0; j < 8; ++j) crc = uint16_t((crc << 1) ^ ((crc & 0x8000) ? 0x1021 : 0));
  }
  return crc;
}

// Encoder A falling edges only, three per armature revolution.
inline float rpm(uint32_t periodUs, uint32_t ageUs) {
  if (periodUs < 200 || periodUs > 250000 || ageUs > 250000) return 0;
  return 60.0e6f / (3.0f * 29.86f * periodUs);
}
inline unsigned status(const Reading& r) {
  unsigned flags = r.flags;
  for (int16_t a : r.axes)
    if (a > 32500 || a < -32500) flags |= CLIP;
  if (r.mv < 300 || r.mv > 1750) flags |= TEMP;
  if (r.bus > 5040 || r.shunt < -200 || r.shunt > 14400) flags |= ELECTRICAL;
  return flags;
}
inline bool encode(char* line, size_t size, const Reading& r) {
  constexpr double mg = 1000. / 16384.;
  const int n =
      snprintf(line, size, "%lu,%lu,%.2f,%.1f,%.2f,%.2f,%.2f,%.5f,%.6f,%u", (unsigned long)r.ms,
               (unsigned long)r.seq, r.speed, (r.mv - 500.) / 10., r.axes[0] * mg, r.axes[1] * mg,
               r.axes[2] * mg, r.bus * .00125, r.shunt * 2.5e-6 / .100, status(r));
  if (n < 0 || size_t(n) + 6 > size) return false;
  return snprintf(line + n, size - n, ",%04X", unsigned(crc16(line, n))) == 5;
}
}  // namespace rig
