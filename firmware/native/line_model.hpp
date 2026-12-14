#pragma once
#include "process.hpp"
#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <stdexcept>

using std::max;
using std::min;
namespace line_model {
struct Totals {
  double inlet = 0, out = 0, spill = 0, kwh = 0, cost = 0, waste = 0, error = 0;
  int first_spill = -1;
  int starts = 0, active = 0, alarms = 0, standby = 0;
};
int pct(double v, double cap) { return int(v / cap * 100 + .5); }
void check(bool b) {
  if (!b) throw std::runtime_error("line invariant failed");
}

struct State {
  double wet = 8, buffer = 2, screen = 1;
  int prev = 0;
  Totals a;
};
struct Observation {
  double wet, buffer, screen, inlet, pump, cut, out, kw, quality, spill;
  int levels, demand, alarm;
};
inline Observation advance(State& s, int t, int f, double base, int policy, int seed,
                           bool trace = false) {
  double &wet = s.wet, &buffer = s.buffer, &screen = s.screen;
  int& prev = s.prev;
  Totals& a = s.a;
  int peak = (t >= 420 && t < 600) || (t >= 1020 && t < 1320);
  double inflow =
      base * (1 + .24 * std::sin((t + seed) * .009) + .16 * std::sin((t + seed) * .037));
  if (f & 32) inflow *= 2.1;
  wet += inflow / 60;
  a.inlet += inflow / 60;
  double spill = max(0., wet - 20);
  wet -= spill;
  a.spill += spill;
  int sw = (wet >= 2) + 2 * (wet >= 6) + 4 * (wet >= 13) + 8 * (wet >= 18);
  if (f & 64) sw = 5;
  if (f & 128) sw = -1;
  int off = (f & 15) | ((f & 256) ? 15 : 0);
  process::Input x{t, sw, pct(buffer, 8), pct(screen, 4), off, prev, peak, policy};
  auto v = process::decide(x);
  int d = v.demand;
  check(!(d & off) && (d & 12) != 12 && (sw > 0 || !(d & 3)));
  check(!(v.alarm & (process::BadLevel | process::BufferFull)) || !(d & 3));
  check(!(v.alarm & process::ScreenFull) || !(d & 12));
  // Identical nominal 5 hp motors at illustrative duty points, no drive output.
  double speed = (f & 512) ? .58 : 1.;
  double pumps = ((d & 1) ? 1. : 0.) + ((d & 2) ? 1. : 0.);
  double q = min(min(wet, 8 - buffer), pumps * 14.0 * speed / 60);
  wet -= q;
  buffer += q;
  double cut = min(min(buffer, 4 - screen), ((d & 12) ? 16. : 0) * ((f & 1024) ? .55 : 1.) / 60);
  buffer -= cut;
  screen += cut;
  double sent = min(screen, (f & 16 || f & 256) ? 0. : 17. / 60);
  screen -= sent;
  a.out += sent;
  double quality = (f & 2048) ? .78 : .995;
  a.waste += sent * (1 - quality);
  double kw = 3.5 * pumps + ((d & 12) ? 3.1 : 0) + (sent > 0 ? .48 : 0);
  double bill = kw / 60 * (peak ? 12.0 : 6.0);
  a.cost += bill;
  a.kwh += kw / 60;
  a.starts += __builtin_popcount(unsigned(d & ~prev));
  a.active += sent > 0;
  a.alarms += v.alarm != 0;
  bool takeover = ((off & 3) && (d & 3)) || ((off & 12) && (d & 12));
  a.standby += takeover;
  double balance = 11 + a.inlet - a.out - a.spill - wet - buffer - screen;
  a.error = max(a.error, std::abs(balance));
  check(wet >= 0 && wet <= 20 && buffer >= 0 && buffer <= 8 && screen >= 0 && screen <= 4 &&
        a.error < 1e-7);
  int events = (f ? 1 : 0) | (takeover ? 2 : 0) | (spill > 0 ? 4 : 0) | (sent == 0 ? 8 : 0);
  if (trace)
    std::cout << t << ',' << sw << ',' << x.buffer << ',' << x.screen << ',' << off << ',' << prev
              << ',' << peak << ',' << policy << ',' << d << ',' << v.alarm << ',' << wet << ','
              << buffer << ',' << screen << ',' << inflow << ',' << q * 60 << ',' << cut * 60
              << ',' << sent * 60 << ',' << spill << ',' << kw << ',' << bill << ',' << quality
              << ',' << events << '\n';

  if (spill > 0 && a.first_spill < 0) a.first_spill = t;
  prev = d;
  return {wet, buffer,  screen, inflow, q * 60, cut * 60, sent * 60,
          kw,  quality, spill,  sw,     d,      v.alarm};
}
Totals run(int fault, int first, int span, double base, int policy, int seed, bool trace) {
  // m3 at start, one minute integration. A screen conveyor drains the last stage.
  State state;
  if (trace)
    std::cout
        << "minute,levels,buffer_pct,screen_pct,disabled,previous,peak,policy,demand,alarm,wet,"
           "buffer,screen,in_m3h,pump_m3h,cut_m3h,out_m3h,spill_m3,kw,inr,quality,events\n";
  for (int t = 0; t < 1440; t++) {
    int f = (t >= first && t < first + span) ? fault : 0;

    advance(state, t, f, base, policy, seed, trace);
  }
  return state.a;
}
}  // namespace line_model
