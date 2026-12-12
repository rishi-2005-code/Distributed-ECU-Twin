#include "control.hpp"
#include "plant.hpp"
#include <cassert>
#include <limits>
using namespace ecu;

void fill(Controller& c, uint32_t t = 0) {
  Sample s;
  for (int k = 0; k < 30; k++) c.step(t + k * 10, s);
}

void packets() {
  Sample s, d;
  s.seq = 255;
  s.temp = -5.31f;
  s.current = -.123f;
  s.accel = -2000;
  s.fanRpm = 1300;
  s.voltage = 11.25f;
  s.load = 4.5f;
  Frame m = motion(s), p = power(s);
  assert(m.d[0] == 255 && m.get(3) == uint16_t(-531));
  assert(unpack(m, p, d) && d.current == s.current && d.accel == s.accel &&
         d.voltage == s.voltage);
  assert(d.temp == s.temp && d.fanRpm == s.fanRpm && d.load == s.load);
  Pair rx;
  assert(!rx.accept(p, 100, d));
  assert(rx.accept(m, 101, d));
  assert(!rx.accept(p, 102, d));
  assert(!rx.accept(m, 102, d));
  s.seq = 0;
  assert(!rx.accept(motion(s), 109, d));
  assert(rx.accept(power(s), 110, d));
  assert(!rx.accept(m, 115, d));
  assert(!rx.accept(p, 115, d));
  s.seq = 1;
  assert(!rx.accept(motion(s), 120, d));
  assert(!rx.accept(power(s), 131, d));
  assert(!unpack(motion(s), p, d));
  s.ok = false;
  assert(unpack(motion(s), power(s), d) && !d.ok);
  Output out, decoded;
  out.seq = 37;
  out.duty = .381f;
  out.fan = .45f;
  out.state = RUN;
  out.target = 1650;
  Frame f = command(out);
  assert(unpack(f, decoded) && decoded.duty == out.duty && decoded.fan == out.fan &&
         decoded.target == 1650);
  f.d[1] = TRIPPED;
  assert(!unpack(f, decoded));
  f = command(out);
  f.put(2, 1001);
  assert(!unpack(f, decoded));
  f = command(out);
  f.d[4] = 101;
  assert(!unpack(f, decoded));
  f = command(out);
  f.put(5, STOP);
  assert(!unpack(f, decoded));
}

void latching() {
  Controller c;
  Sample s;
  assert(!c.arm(0));
  fill(c);
  assert(c.arm(300));
  assert(c.step(300, s).duty > 0);
  assert(!c.check(349));
  assert(c.check(350));
  assert(c.value().faults == STALE);
  assert(c.value().duty == 0 && c.value().fan == 1);
  assert(!c.clear(350));
  fill(c, 360);
  assert(!c.arm(660));
  assert(c.clear(660));
  assert(!c.arm(660));
  fill(c, 670);
  assert(c.arm(970));
  s.current = 5;
  s.rpm = 3300;
  s.temp = 72;
  s.voltage = 8;
  auto o = c.step(970, s);
  assert(o.faults == (CURRENT | SPEED | HOT | UNDERVOLT) && o.duty == 0);
  s.temp = std::numeric_limits<float>::quiet_NaN();
  assert(c.step(980, s).faults & SENSOR);
  c.trip(STOP);
  assert(c.value().faults & STOP);
  Controller wrap;
  fill(wrap, UINT32_MAX - 299);
  assert(wrap.arm(0));
  assert(wrap.check(40));
}

void thermal() {
  Controller c;
  Sample s;
  s.temp = 40;
  assert(c.step(0, s).fan == .4f);
  s.temp = 38;
  assert(c.step(10, s).fan == .4f);
  s.temp = 36;
  assert(c.step(20, s).fan == 0);
  s.temp = 45;
  for (int i = 0; i < 100; i++) assert(!c.step(30 + 10 * i, s).faults);
  assert(c.step(1030, s).faults == FAN);
}

void stress() {
  for (int mode = 0; mode < N_CASES; mode++) {
    for (int repeat = 0; repeat < 3; repeat++) {
      Plant p(546737U + repeat * 539892789U, Scenario(mode));
      Controller ctrl;
      Output command;
      for (int k = 0; k < 2500; k++) {
        Sample s = p.sense(k);
        if (k == 50) assert(ctrl.arm(500));
        if (p.present(k))
          ctrl.step(10 * k, s);
        else
          ctrl.check(10 * k);
        command = ctrl.value();
        assert(command.fan >= 0 && command.fan <= 1 && command.duty >= 0 && command.duty <= .9f);
        assert(command.state == RUN || command.duty == 0);
        assert(std::isfinite(s.current) && std::isfinite(s.temp) && std::isfinite(s.rpm));
        p.advance(command);
      }
      if (mode == HEALTHY) assert(command.state == RUN);
    }
  }
}
int main() {
  packets();
  latching();
  thermal();
  stress();
  puts(
      "PASS: CAN codec, ordering, wraparound, interlocks, hysteresis and 82,500 closed-loop "
      "ticks");
}
