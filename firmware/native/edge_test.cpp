#include "condition.hpp"
#include "control.hpp"
#include "plant.hpp"
#include <cassert>
using namespace ecu;
int main() {
  Frame req(0x700, 3), reply;
  req.d[1] = 0x22;
  req.d[2] = 0xf1;
  req.d[3] = 0xa0;
  Output out;
  out.faults = HOT | STOP;
  assert(diagnostic(req, out, reply) && reply.id == 0x708 && reply.d[4] == 1 && reply.d[5] == 4);
  req.d[1] = 0x2e;
  assert(!diagnostic(req, out, reply));
  Frame h = heartbeat(1, 255, 70000, 1200, 400);
  assert(h.d[6] == 255 && h.get(2) == 65535 && checksum(h) == h.d[7]);
  h.d[3] ^= 1;
  assert(checksum(h) != h.d[7]);
  int decisions = 0;
  for (unsigned c = 0; c < 4; c++) {
    for (unsigned seed = 0; seed < 6; seed++) {
      Edge e;
      Plant p(987234566 + seed * 79984932, Scenario(c));
      Controller controller;
      Output drive;
      unsigned hits = 0;
      for (unsigned k = 0; k < 2400; k++) {
        Sample s, m = p.sense(k);
        assert(unpack(motion(m), power(m), s));
        if (k == 50) assert(controller.arm(500));
        auto value = controller.step(10 * k, s, 1450 + seed * 120);
        assert(unpack(command(value), drive));
        Frame f;
        if (e.accept(10 * k, s, drive, f)) {
          assert(f.id == EDGE_ID && f.d[7] == checksum(f));
          if (k >= 1700) {
            assert(f.d[1] == c);
            hits++;
            decisions++;
          }
        }
        p.advance(drive);
      }
      if (c == DRAG && seed == 5) {
        assert(drive.duty >= .899f && hits == 0);
      } else
        assert(hits > 5);
    }
  }
  printf("Edge classifier passed %d final-window decisions across 24 synthetic runs\n",
         decisions);
}
