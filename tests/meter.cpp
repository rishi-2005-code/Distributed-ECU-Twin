#define ROLE 5
#define VARIABLE_LOAD
#include "../firmware/src/sensors.hpp"
#include "control.hpp"
int main() {
  sensors::begin();
  Wire.values[0][0xfe] = Wire.values[1][0xfe] = 0x5449;
  Wire.values[0][2] = 9600;
  Wire.values[0][1] = 4000;
  auto s = sensors::measure(1);
  assert(s.ok && s.load == 8 && s.voltage == 12 && s.current == 1);
  Wire.values[1][2] = 2400;
  Wire.values[1][1] = 2000;
  s = sensors::measure(2);
  assert(s.ok && s.seq == 2 && s.load == 6);
  Wire.values[1][1] = 0;
  assert(!sensors::measure(3).ok);
  Wire.values[1][1] = 100;
  assert(!sensors::measure(4).ok);
  Wire.missing = true;
  s = sensors::measure(5);
  assert(!s.ok);
  ecu::Controller unit;
  auto o = unit.step(50, s);
  assert((o.faults & ecu::SENSOR) && o.duty == 0);
  puts("Metered load passed startup, ratio, range and missing sensor checks");
}
