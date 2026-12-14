#pragma once
// Arbitration for an isolated dual-ECU simulation. No actuator interface.
namespace shadow {
struct Pair {
  int tick, primary, standby;
};
struct Reply {
  int tick, owner, choice;
};
class Voter {
  int last = -1, missed = 0, matched = 0;
  bool backup = false, conflict = false;

 public:
  Reply observe(Pair p) {
    Reply hold{p.tick, 0, 0};
    if (p.tick <= last || p.tick < 0 || p.tick > 1000000 || p.primary < -1 || p.standby < -1 ||
        p.primary > 15 || p.standby > 15)
      return hold;
    if (p.tick != last + 1) {
      missed = matched = 0;
      conflict = true;
    }
    last = p.tick;
    bool a = p.primary >= 0, b = p.standby >= 0;
    missed = a ? 0 : (missed < 2 ? missed + 1 : 2);
    if (a && b && p.primary != p.standby) conflict = true;
    matched = (a && b && p.primary == p.standby) ? (matched < 3 ? matched + 1 : 3) : 0;
    if (matched >= 3) {
      backup = false;
      conflict = false;
    }
    if (conflict) return hold;
    if (missed >= 2 && b) backup = true;
    if (backup) return b ? Reply{p.tick, 2, p.standby} : hold;
    return a ? Reply{p.tick, 1, p.primary} : hold;
  }
};
}  // namespace shadow
