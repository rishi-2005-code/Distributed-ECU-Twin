// Each namespace holds a separate firmware image. Compile these in the same
// translation unit with mocked I/O to exercise the actual three loop functions.
#include "Arduino.h"
#include "driver/twai.h"
#include "control.hpp"
#include "plant.hpp"
#include "condition.hpp"
#define ROLE 1
namespace control_node {
#include "../firmware/src/main.cpp"
}
#undef ROLE
#define ROLE 4
namespace plant_node {
#include "../firmware/src/main.cpp"
}
#undef ROLE
#define ROLE 3
namespace gateway_node {
#include "../firmware/src/main.cpp"
}
#undef ROLE

int main(int argc, char** argv) {
  assert(argc >= 2 && argc <= 4);
  if (argc >= 3 && argc < 4) plant_node::seed = strtoul(argv[2], nullptr, 10);
  int index = ecu::scenario(argv[1]);
  assert(index >= 0);
  control_node::setup();
  plant_node::setup();
  gateway_node::setup();
  for (clockMs = 0; clockMs < 24010; clockMs++) {
    if (clockMs == 0) {
      if (argc == 4) {
        Serial.input.push_back(argv[2][0]);
        plant_node::loop();
        assert(plant_node::seed == 42U + uint32_t(argv[2][0] - 'A') * 345678901U);
        assert(argv[3][0] == "0123456789b"[index]);
      }
      Serial.input.push_back(argc == 4 ? argv[3][0] : "0123456789b"[index]);
    }
    plant_node::loop();
    auto bus = txQueue;
    txQueue.clear();
    rxQueue = bus;
    if (clockMs == 1) Serial.input.push_back('x');
    if (clockMs == 600) Serial.input.push_back('c');
    if (clockMs == 1150) Serial.input.push_back('a');
    control_node::loop();
    rxQueue = bus;
    rxQueue.insert(rxQueue.end(), txQueue.begin(), txQueue.end());
    gateway_node::loop();
    rxQueue = txQueue;
    txQueue.clear();
  }
  assert(plant_node::miss == 0 && plant_node::late == 0 && plant_node::tick == 2400);
  for (const auto& line : Serial.lines) puts(line.c_str());
}
