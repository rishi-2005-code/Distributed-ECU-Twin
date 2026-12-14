// Host-only studies. All alternatives use the same one-minute plant integrator.
#include "line_model.hpp"
#include <array>
#include <random>
#include <string>
using namespace line_model;
namespace {
struct Case {
  int mask, start, duration, seed;
  double base;
  int fault(int t) const { return (t >= start && t < start + duration) ? mask : 0; }
};
void forecast(Case x, int policy, int asof, double spread) {
  State initial;
  for (int t = 0; t < asof; t++) advance(initial, t, x.fault(t), x.base, policy, x.seed);
  // Keep the observed state fixed in every alternative. Future inlet uncertainty
  // applies only after the observation cutoff. An unresolved fault persists.
  std::cout << initial.a.first_spill << " " << initial.wet << " " << initial.buffer << " "
            << initial.screen << "\n";
  for (int i = -20; i <= 20; ++i) {
    State s = initial;
    for (int t = asof; t < 1440; t++)
      advance(s, t, x.mask, x.base * (1 + spread * i / 20.), policy, x.seed);
    std::cout << s.a.first_spill << " " << s.a.spill << "\n";
  }
  // Recompute through end of day including recovery lag, even after clearing.
  int last = -1, first = -1, windows = 0;
  bool prior = false;
  for (int clear = asof; clear <= 1440; ++clear) {
    State s = initial;
    for (int t = asof; t < 1440 && s.a.first_spill < 0; t++)
      advance(s, t, t < clear ? x.mask : 0, x.base, policy, x.seed);
    bool good = s.a.first_spill < 0;
    if (good) {
      last = clear;
      if (!prior) windows++;
    } else if (first < 0)
      first = clear;
    prior = good;
  }
  std::cout << last << " " << first << " " << windows << "\n";
}
constexpr int N = 3 * 3 * 2 * 3 * 2 * 2;
using Table = std::array<std::array<double, 3>, N>;
int bucket(const State& s, int t, const Case& x) {
  int wet = (s.wet > 5) + (s.wet > 12), buf = (s.buffer > 3) + (s.buffer > 6);
  int load = (x.base > 8) + (x.base > 10);
  int left = (t < 600 ? 600 : 1320) - t;
  return ((((wet * 3 + buf) * 2 + (s.screen > 2)) * 3 + load) * 2 + (x.fault(t) != 0)) * 2 +
         (left <= 30);
}
bool peak(int t) { return (t >= 420 && t < 600) || (t >= 1020 && t < 1320); }
int best(const std::array<double, 3>& a) {
  return std::max_element(a.begin(), a.end()) - a.begin();
}
double loss(const State& a, const State& b) {
  return (b.a.cost - a.a.cost) + .8 * (b.a.starts - a.a.starts) + 1200 * (b.a.spill - a.a.spill) +
         6 * (b.wet + b.buffer + b.screen - a.wet - a.buffer - a.screen);
}
void block(State& s, int t, int policy, const Case& x) {
  for (int j = t; j < min(1440, t + 15); ++j) advance(s, j, x.fault(j), x.base, policy, x.seed);
}
Table train() {
  Table q{};
  std::mt19937 rng(410);
  for (int episode = 0; episode < 800; episode++) {
    Case x{(rng() % 5 == 0) ? 16 : 0, int(360 + rng() % 800), int(15 + rng() % 160),
           int(300 + rng() % 3500), 6 + (rng() % 630) / 100.};
    State s;
    for (int t = 0; t < 1440; t += 15) {
      if (!peak(t)) {
        block(s, t, 0, x);
        continue;
      }
      int k = bucket(s, t, x);
      int a = (rng() % 100 < (episode < 500 ? 30 : 10)) ? int(rng() % 3) : best(q[k]);
      State before = s;
      block(s, t, a, x);
      auto& next = q[bucket(s, t + 15, x)];
      double target = -loss(before, s) + (peak(t + 15) ? .94 * next[best(next)] : 0);
      q[k][a] += .07 * (target - q[k][a]);
    }
  }
  return q;
}
// Enumerate 27 sequences, execute just the first 15 minutes and replan.
// The current fault is assumed to persist throughout the prediction horizon.
int mpc(const State& s, int t, Case x) {
  x.mask = x.fault(t);
  x.start = t;
  x.duration = 45;
  double b = 1e100;
  int picked = 0;
  for (int i = 0; i < 27; i++) {
    State z = s;
    for (int j = 0, p = i; j < 3; j++, p /= 3) block(z, t + j * 15, p % 3, x);
    double value = loss(s, z) + .15 * z.wet * z.wet;
    if (value < b) {
      picked = i % 3;
      b = value;
    }
  }
  return picked;
}
void compare(Case x) {
  int policy[N] = {};
  for (auto& p : policy)
    if (!(std::cin >> p) || p < 0 || p > 2) throw std::runtime_error("Invalid Q policy");
  for (int mode = 0; mode < 5; ++mode) {
    State s;
    std::array<int, 3> used{};
    for (int t = 0; t < 1440; t += 15) {
      int a = 0;
      if (peak(t)) {
        a = mode < 3 ? mode : (mode == 3 ? policy[bucket(s, t, x)] : mpc(s, t, x));
        used[a]++;
      }
      block(s, t, a, x);
    }
    const auto& r = s.a;
    std::cout << r.cost << " " << r.kwh << " " << r.starts << " " << r.spill << " "
              << r.out - r.waste << " " << used[0] << " " << used[1] << " " << used[2] << "\n";
  }
}
// Each record exposes measured quantities only. Never export the fault mask
// or administrative disable bits as learning features.
void window(Case x, int policy) {
  State s;
  for (int t = 0; t < x.start + 68; t++) {
    auto r = advance(s, t, x.fault(t), x.base, policy, x.seed);
    if (t >= x.start - 8)
      std::cout << r.wet << " " << r.buffer << " " << r.screen << " " << r.inlet << " " << r.pump
                << " " << r.cut << " " << r.out << " " << r.kw << " " << r.quality << " "
                << r.levels << "\n";
  }
}
}  // namespace
int main(int argc, char** argv) {
  std::cout << std::setprecision(12);
  if (argc != 2) return 1;
  std::string cmd = argv[1];
  if (cmd == "train") {
    for (auto& q : train())
      std::cout << best(q) << " " << q[0] << " " << q[1] << " " << q[2] << "\n";
    return 0;
  }
  Case x;
  int policy;
  while (std::cin >> x.mask >> x.start >> x.duration >> x.base >> x.seed >> policy) {
    if (x.mask < 0 || x.mask > 4095 || x.start < 0 || x.start >= 1440 || x.duration < 1 ||
        x.duration > 1440 || x.seed < 0 || x.seed > 5000 || x.base < .1 || x.base > 35 ||
        policy < 0 || policy > 2)
      return 2;
    if (cmd == "risk") {
      int asof;
      double spread;
      if (!(std::cin >> asof >> spread) || asof < x.start || asof >= 1440 || spread < 0 ||
          spread > .5)
        return 3;
      forecast(x, policy, asof, spread);
    } else if (cmd == "sweep") {
      for (int span = 1; span <= x.duration; ++span) {
        auto r = run(x.mask, x.start, span, x.base, policy, x.seed, false);
        std::cout << span << " " << r.first_spill << " " << r.spill << "\n";
      }
    } else if (cmd == "compare")
      compare(x);
    else if (cmd == "window" && x.start >= 8 && x.start <= 1372)
      window(x, policy);
    else
      return 4;
  }
  return 0;
}
