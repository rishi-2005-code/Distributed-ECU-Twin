#if defined(PUMP_RIG)
#include "pump_rig.hpp"
#elif defined(LINE_HIL)
#include "line_node.hpp"
#elif defined(BENCH_RECORDER)
#include "recorder.hpp"
#else
// Classic ESP32-WROOM-32. Compile exactly one role per board.
#include <Arduino.h>
#include <driver/twai.h>
#include "control.hpp"
#include "plant.hpp"
#include "condition.hpp"
#if ROLE == 2 || ROLE == 5
#include "sensors.hpp"
#endif
using namespace ecu;
#if defined(BENCH_DRIVE) || ROLE == 2 || ROLE == 5
constexpr uint16_t OFFSET = 0x20;  // separate bench signals from virtual plant IDs
#else
constexpr uint16_t OFFSET = 0;
#endif
#if defined(ARDUINO_ARCH_ESP32)
#include "runtime.hpp"
#endif
void runCycle();
namespace {
#if ROLE != 3
uint32_t failures = 0;
bool sendFrame(const Frame& f) {
  twai_message_t msg = {};
  msg.identifier = f.id + OFFSET;
  msg.data_length_code = 8;
  memcpy(msg.data, f.d, 8);
  if (twai_transmit(&msg, 0) == ESP_OK) return true;
  ++failures;
#ifdef ARDUINO_ARCH_ESP32
  ++runtime::drops;
#endif
  return false;
}
#endif

#if ROLE == 1
Controller unit;
Pair pairs;
constexpr int PERMIT = 32;
bool enabled() {
#ifdef BENCH_DRIVE
  return digitalRead(PERMIT) == LOW;
#else
  return true;
#endif
}
void output(uint16_t id) {
  const Output& o = unit.value();
  ledcWrite(0, lroundf(o.duty * 1023));
  ledcWrite(1, lroundf(o.fan * 1023));
  if (!sendFrame(command(o, id))) {
    unit.trip(STALE);
    ledcWrite(0, 0);
    ledcWrite(1, 1023);
  }
}
void receive(const Frame& f, uint32_t now) {
  Sample s;
  Frame reply;
  if (diagnostic(f, unit.value(), reply)) {
    sendFrame(reply);
    return;
  }
  if (pairs.accept(f, now, s)) {
    if (unit.value().state == RUN && !enabled()) unit.trip(STOP);
    unit.step(now, s);
    output(COMMAND);
  }
}
void service(uint32_t now) {
  if (unit.value().state == RUN && !enabled()) {
    unit.trip(STOP);
    output(STATUS_FRAME);
  }
  if (unit.check(now)) output(STATUS_FRAME);
  if (Serial.available()) {
    int c = Serial.read();
    if (c == 'x') {
      unit.trip(STOP);
      output(STATUS_FRAME);
    }
    if (c == 'c') unit.clear(now);
    if (c == 'a' && enabled()) unit.arm(now);
    if (c == '?') {
#ifdef BENCH_DRIVE
      Serial.println("ID drive");
#else
      Serial.println("ID controller");
#endif
    }
  }
}
#elif ROLE == 2
uint32_t start = 0;
uint8_t sequence = 0;
void receive(const Frame&, uint32_t) {}
void service(uint32_t now) {
  if (now - start < PERIOD) return;
  start += PERIOD;
  Sample s = sensors::measure(sequence++);
  if (now - start >= PERIOD) {
    s.ok = false;
    start = now;
  }
  sendFrame(motion(s));
}
#elif ROLE == 5
void receive(const Frame& f, uint32_t) {
  if (f.id == MOTION) sendFrame(power(sensors::measure(f.d[0])));
}
void service(uint32_t) {}
#elif ROLE == 3
Pair pairs;
Sample pending;
bool have = false;
uint32_t arrived = 0, lastLine = 0;
void receive(const Frame& f, uint32_t now) {
  Sample s;
  if (pairs.accept(f, now, s)) {
    pending = s;
    have = true;
    arrived = now;
  }
  Output o;
  if (!unpack(f, o)) return;
  bool match = f.id == COMMAND && have && o.seq == pending.seq && now - arrived < PERIOD;

  if (lastLine == now) return;
  lastLine = now;
  Sample missing;
  missing.seq = o.seq;
#ifdef ARDUINO_ARCH_ESP32
  runtime::Record record{now, match ? pending : missing, o, match};
  if (xQueueSend(runtime::records, &record, 0) != pdTRUE) runtime::drops++;
#else
  char line[180];
  csv(line, sizeof(line), now, match ? pending : missing, o, match);
  Serial.println(line);
#endif
  if (match) have = false;
}
void service(uint32_t) {
  if (Serial.available() && Serial.read() == '?')
    Serial.println(OFFSET ? "ID bench_gateway" : "ID gateway");
}
#elif ROLE == 4
Plant plant;
uint32_t seed = 42;
uint8_t busSeq = 0;  // survives scenario resets to preserve receiver ordering
uint32_t epoch = 0, tick = 0, late = 0, miss = 0;
Output nextDrive;
bool received = false;
void receive(const Frame& f, uint32_t) {
  Output o;
  if (!unpack(f, o)) return;
  if (f.id == STATUS_FRAME && o.state == TRIPPED) {
    nextDrive = o;
    return;
  }
  if (f.id == COMMAND && tick > 0 && o.seq == uint8_t(busSeq - 1)) {
    nextDrive = o;
    received = true;
  }
}
void service(uint32_t now) {
  if (Serial.available()) {
    const char ch = Serial.read();
    if (ch == '?') Serial.println("ID plant");
    if (ch >= 'A' && ch <= 'L') seed = 42U + uint32_t(ch - 'A') * 345678901U;
    if (ch == '!')
      Serial.printf("TIMING %lu %lu %lu %lu\n", (unsigned long)tick, (unsigned long)late,
                    (unsigned long)miss, (unsigned long)failures);
    const int n = (ch == 'b' ? 10 : ch - '0');
    if ((ch >= '0' && ch <= '9') || ch == 'b') {
      plant = Plant(seed, Scenario(n));
      epoch = now;
      tick = late = miss = failures = 0;
      nextDrive = Output();
      received = false;
    }
  }
  if (now - epoch < PERIOD) return;
  if (now - epoch >= PERIOD * 2) {
    ++late;
    epoch = now;
  } else
    epoch += PERIOD;
  if (tick) {
    if (!received && plant.present(tick - 1)) {
      ++miss;
      nextDrive = Output();
    }
    plant.advance(nextDrive);
  }
  received = false;
  Sample s = plant.sense(tick);
  s.seq = busSeq++;
  if (plant.present(tick)) {
    sendFrame(motion(s));
    sendFrame(power(s));
  }
  tick++;
}
#else
#error Unsupported role
#endif
}  // namespace

void setup() {
  Serial.begin(115200);
#if ROLE == 1
  pinMode(PERMIT, INPUT_PULLUP);
  ledcSetup(0, 18000, 10);
  ledcSetup(1, 18000, 10);
  ledcAttachPin(25, 0);
  ledcAttachPin(26, 1);
  ledcWrite(0, 0);
  ledcWrite(1, 0);
#elif ROLE == 2 || ROLE == 5
  sensors::begin();
#elif ROLE == 3
  Serial.println(HEADER);
#endif
  twai_general_config_t cfg =
      TWAI_GENERAL_CONFIG_DEFAULT(GPIO_NUM_17, GPIO_NUM_16, TWAI_MODE_NORMAL);
  twai_timing_config_t timing = TWAI_TIMING_CONFIG_500KBITS();
  twai_filter_config_t filter = TWAI_FILTER_CONFIG_ACCEPT_ALL();
  cfg.rx_queue_len = 24;
  if (twai_driver_install(&cfg, &timing, &filter) != ESP_OK || twai_start() != ESP_OK) {
    Serial.println("CAN initialization failed");
    for (;;) delay(500);
  }
#if ROLE == 2
  start = millis();
#elif ROLE == 4
  epoch = millis();
#endif
#ifdef ARDUINO_ARCH_ESP32
  runtime::start(runCycle);
#endif
}

void runCycle() {
  // Bound the receive batch so
  // a busy CAN bus cannot indefinitely postpone the software timeout check.
#if ROLE == 1
  static uint32_t last = millis();
  if (unit.value().state == RUN && millis() - last >= PERIOD * 2) {
    unit.trip(TIMING);
    output(STATUS_FRAME);
  }
  last = millis();
#endif
  service(millis());
  twai_message_t msg;
  for (int i = 0; i < 12 && twai_receive(&msg, 0) == ESP_OK; i++) {
    if (msg.extd || msg.rtr || msg.data_length_code != 8 || msg.identifier < MOTION + OFFSET)
      continue;
    Frame f(msg.identifier - OFFSET);
    memcpy(f.d, msg.data, 8);
    receive(f, millis());
  }
}
void loop() {
#ifdef ARDUINO_ARCH_ESP32
  delay(1000);
#else
  runCycle();
  vTaskDelay(1);
#endif
}
#endif
