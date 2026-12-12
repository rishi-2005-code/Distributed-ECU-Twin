#include "control.hpp"
#include "plant.hpp"
#include <stdlib.h>
using namespace ecu;

int main(int argc, char** argv) {
  const int mode = argc >= 2 ? scenario(argv[1]) : HEALTHY;
  uint32_t seed = argc >= 3 ? strtoul(argv[2], nullptr, 10) : 42;
  int seconds = argc >= 4 ? atoi(argv[3]) : 24;
  int target = argc >= 5 ? atoi(argv[4]) : 1800;
  if (mode < 0 || seconds < 1 || seconds > 300 || target < 1000 || target > 2400 || argc > 5) {
    fprintf(stderr, "sim SCENARIO SEED SECONDS[1..300] RPM[1000..2400]\n");
    return 2;
  }
  Controller ecu;
  Plant machine(seed, Scenario(mode));
  Pair rx;
  puts(HEADER);
  Output drive;
  for (int k = 0; k < seconds * 100; ++k) {
    const uint32_t now = k * PERIOD;
    const Sample raw = machine.sense(k);
    Sample s;
    bool ok = false;
    if (machine.present(k)) {
      rx.accept(motion(raw), now, s);
      ok = rx.accept(power(raw), now, s);
    }
    if (ok) {
      if (k == 50) ecu.arm(now);
      ecu.step(now, s, target);
    } else {
      ecu.check(now);
      s.seq = uint8_t(k);
    }
    if (!unpack(command(ecu.value()), drive)) return 3;
    char line[180];
    csv(line, sizeof(line), now, s, drive, ok);
    puts(line);
    machine.advance(drive);
  }
}
