#pragma once
// Only enough of the Arduino API to drive the isolated firmware logic on a host.
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <cassert>
#include <cstdlib>
#include <deque>
#include <string>
#include <vector>
struct StreamFake {
  std::deque<char> input;
  std::vector<std::string> lines;
  void begin(int) {}
  int available() { return int(input.size()); }
  int read() {
    int c = input.front();
    input.pop_front();
    return c;
  }
  void println(const char* line) { lines.emplace_back(line); }
  void setTimeout(unsigned) {}
  size_t readBytesUntil(char terminator, char* out, size_t length) {
    size_t n=0;
    while (available() && n<length) {
      char c=char(read());
      if (c==terminator) break;
      out[n++]=c;
    }
    return n;
  }
  template <typename... Args>
#ifdef LINE_HIL
  void printf(const char* format, Args... args) { std::printf(format, args...); }
#else
  void printf(const char*, Args...) {}
#endif
};
static StreamFake Serial;
constexpr int INPUT_PULLUP = 2, LOW = 0;
static uint32_t clockMs;
inline uint32_t millis() { return clockMs; }
inline void pinMode(int, int) {}
inline int digitalRead(int) { return LOW; }
inline void ledcWrite(int, int) {}
inline void ledcSetup(int, int, int) {}
inline void ledcAttachPin(int, int) {}
inline void delay(int) {}
inline void vTaskDelay(int) {}
