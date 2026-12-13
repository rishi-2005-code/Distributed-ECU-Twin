#include "recorder_data.hpp"
#include <cassert>
#include <cmath>
#include <cstring>

int main(int argc, char** argv) {
  using namespace rig;
  Reading r = {};
  r.mv = 750;
  r.axes[2] = 16384;
  r.shunt = 1600;
  r.bus = 4800;
  r.speed = rpm(1488, 200);
  char line[160];
  if (argc == 2 && !strcmp(argv[1], "fixture")) {
    for (unsigned i = 0; i < 300; ++i) {
      r.seq = i;
      r.ms = i * 10;
      r.axes[0] = int16_t(232 * sin(2 * 3.14159265 * 0.08 * i));
      assert(encode(line, sizeof(line), r));
      puts(line);
    }
    return 0;
  }
  assert(crc16("123456789", 9) == 0x29b1);
  assert(fabs(r.speed - 450) < 1 && rpm(1488, 250001) == 0 && rpm(0, 0) == 0);
  assert(status(r) == 0 && encode(line, sizeof(line), r));
  assert(strstr(line, ",25.0,0.00,0.00,1000.00,6.00000,0.040000,0,"));
  assert(!encode(line, 12, r));
  r.flags = IMU | METER | LATE;
  r.axes[2] = -32768;
  r.mv = 0;
  r.bus = 5200;
  assert(status(r) == 63);
  r.bus = 4800;
  r.shunt = -201;
  assert(status(r) & ELECTRICAL);
  puts("Recorder checks passed");
}
