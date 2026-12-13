// Exercise the same line_hil role and its ASCII parser without a physical device.
#define LINE_HIL
#include "../firmware/src/main.cpp"
#include <iostream>

static void flushLines() {
  for (const auto& line : Serial.lines) std::puts(line.c_str());
  Serial.lines.clear();
}

int main() {
  setup();
  flushLines();
  std::string packet;
  while (std::getline(std::cin, packet)) {
    Serial.input.insert(Serial.input.end(), packet.begin(), packet.end());
    Serial.input.push_back('\n');
    while (Serial.available()) loop();
    flushLines();
  }
}
