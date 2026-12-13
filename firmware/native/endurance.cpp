#include "control.hpp"
#include "plant.hpp"
#include "condition.hpp"
#include <cstdlib>
using namespace ecu;
int main(int argc, char** argv) {
  if (argc != 2) return 2;
  unsigned long ticks = strtoul(argv[1], nullptr, 10);
  if (ticks < 360 || ticks > 60480000) return 2;
  Controller c;
  Plant p;
  Edge model;
  Pair rx;
  Output drive;
  Frame result;
  unsigned estimates = 0;
  float worst = 0;
  for (unsigned k = 0; k < ticks; ++k) {
    uint32_t now = 0xfffff830U + k * PERIOD;  // Exercise millisecond rollover after 2 s.
    Sample s, raw = p.sense(k);
    rx.accept(motion(raw), now, s);
    if (!rx.accept(power(raw), now, s)) return 3;
    if (k == 50 && !c.arm(now)) return 4;
    c.step(now, s);
    if (!unpack(command(c.value()), drive) || drive.faults || (k >= 50 && drive.state != RUN))
      return 5;
    if (k > 3000) worst = fmaxf(worst, fabsf(s.rpm - 1800));
    if (model.accept(now, s, drive, result)) {
      if (checksum(result) != result.d[7]) return 6;
      estimates++;
    }
    p.advance(drive);
  }
  printf(
      "{\"mode\":\"accelerated native "
      "simulation\",\"ticks\":%lu,\"hours\":%.4f,\"edge_windows\":%u,\"peak_error_after_30s_"
      "rpm\":%.1f}\n",
      ticks, ticks / 360000., estimates, worst);
  return worst > 35 || (ticks > 3000 && !estimates) ? 7 : 0;
}
