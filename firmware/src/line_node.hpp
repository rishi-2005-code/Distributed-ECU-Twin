#pragma once
#include <Arduino.h>
#include "process.hpp"
#include "mcsa.hpp"
#include "redundancy.hpp"
#ifndef ARDUINO
#include <chrono>
#endif
template<typename... Args>
static void lineReply(const char *fmt, Args... args) {
#ifdef ARDUINO_ARCH_STM32
  char buffer[144];
  int n = snprintf(buffer, sizeof(buffer), fmt, args...);
  if (n>0 && n < int(sizeof(buffer))) Serial.print(buffer);
#else
  Serial.printf(fmt, args...);
#endif
}
static uint32_t benchMicros() {
#ifdef ARDUINO
  return micros();
#else
  using namespace std::chrono;
  return uint32_t(duration_cast<microseconds>(steady_clock::now().time_since_epoch()).count());
#endif
}
static void measureNet() {
  int32_t x[8], logits[4];
  uint32_t sum = 0;
  const uint32_t start = benchMicros();
  for (int k=0;k<2048;++k) {
    for (int i=0;i<8;++i) x[i]=(k*17+i*23+(k>>4)*i)&127;
    int best=currentnet::predict(x,logits);
    sum = sum*33u+uint32_t(logits[best])+uint32_t(best);
  }
  const uint32_t elapsed=benchMicros()-start;
#ifdef ARDUINO_ARCH_STM32
  const char *target="STM32H7";
#elif defined(ARDUINO_ARCH_ESP32)
  const char *target="ESP32";
#else
  const char *target="Host";
#endif
  lineReply("B %s 2048 %lu %lu 24\n",target,(unsigned long)elapsed,(unsigned long)sum);
}
static shadow::Voter voter;
#ifdef ARDUINO_ARCH_ESP32
#include <esp_task_wdt.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <freertos/task.h>
static QueueHandle_t requests = nullptr, replies = nullptr;
static bool ready = false;
static void supervisorTask(void*) {
  if (esp_task_wdt_add(nullptr) != ESP_OK) abort();
  shadow::Pair sample;
  for (;;) {
    if (esp_task_wdt_reset() != ESP_OK) abort();
    if (xQueueReceive(requests, &sample, pdMS_TO_TICKS(250)) == pdTRUE) {
      if (sample.tick == -2) voter = shadow::Voter{};
      shadow::Reply reply = voter.observe(sample);
      xQueueOverwrite(replies, &reply);
    }
  }
}
#endif
static void supervise(shadow::Pair sample) {
#ifdef ARDUINO_ARCH_ESP32
  shadow::Reply answer{};
  if (!ready || xQueueSend(requests, &sample, 0) != pdTRUE ||
      xQueueReceive(replies, &answer, pdMS_TO_TICKS(100)) != pdTRUE ||
      answer.tick != sample.tick) {
    ready = false;
    Serial.println("ERR queue");
    return;
  }
#else
  if (sample.tick == -2) voter = shadow::Voter{};
  auto answer = voter.observe(sample);
#endif
  lineReply("V %d %d %d\n", answer.tick, answer.owner, answer.choice);
}

// An addressed HIL reply is an observation, never a physical motor command.
void setup() {
  Serial.begin(230400);
#ifdef ARDUINO_ARCH_ESP32
  // The supervisor and serial worker must both progress, even when the host is idle.
  if (esp_task_wdt_init(4, true) != ESP_OK || esp_task_wdt_add(nullptr) != ESP_OK) abort();
  requests = xQueueCreate(1, sizeof(shadow::Pair));
  replies = xQueueCreate(1, sizeof(shadow::Reply));
  ready = requests && replies &&
          xTaskCreate(supervisorTask, "shadow", 3072, nullptr, 2, nullptr) == pdPASS;
  if (!ready) abort();
#endif
  Serial.setTimeout(100);
  Serial.println("ID process-hil-v1");
}
void loop() {
#ifdef ARDUINO_ARCH_ESP32
  if (esp_task_wdt_reset() != ESP_OK) abort();
#endif
  if (!Serial.available()) {
    delay(1);
    return;
  }
  char line[144] = {};
  size_t n = Serial.readBytesUntil('\n', line, sizeof(line) - 1);
  if (n == 0 || n == sizeof(line) - 1) return;
  if (!strcmp(line, "BENCH")) {
    measureNet();
    return;
  }
  if (!strcmp(line, "ID")) {
    Serial.println("ID process-hil-v1");
    return;
  }
  if (!strcmp(line, "RESET-VOTER")) {
    supervise({-2, -1, -1});
    return;
  }
  if (line[0] == 'H') {
    shadow::Pair p{};
    if (sscanf(line, "H %d %d %d", &p.tick, &p.primary, &p.standby) == 3 && p.tick >= 0)
      supervise(p);
    return;
  }
  if (line[0] == 'M') {
    int values[8];
    if (sscanf(line, "M %d %d %d %d %d %d %d %d", values, values + 1, values + 2, values + 3,
               values + 4, values + 5, values + 6, values + 7) != 8)
      return;
    int32_t features[8], logits[4];
    for (int i = 0; i < 8; i++) features[i] = values[i];
    int label = currentnet::predict(features, logits);
    if (label >= 0)
      lineReply("N %d %ld %ld %ld %ld\n", label, (long)logits[0], (long)logits[1],
                    (long)logits[2], (long)logits[3]);
    return;
  }
  process::Input x{};
  int node;
  if (sscanf(line, "Q %d %d %d %d %d %d %d %d %d", &node, &x.minute, &x.levels, &x.buffer,
             &x.screen, &x.disabled, &x.previous, &x.peak, &x.policy) != 9 ||
      node < 0 || node > 4 || x.minute < 0 || x.minute >= 1440 || x.levels < -1 ||
      x.levels > 15 || x.disabled < 0 || x.disabled > 15 || x.buffer < 0 || x.buffer > 100 ||
      x.screen < 0 || x.screen > 100 || x.previous < 0 || x.previous > 15 || x.peak < 0 ||
      x.peak > 1 || x.policy < 0 || x.policy > 2)
    return;
  auto v = process::decide(x);
  int mask = node ? 1 << (node - 1) : 15;
  lineReply("R %d %d %d %d\n", node, x.minute, v.demand & mask, v.alarm);
}
