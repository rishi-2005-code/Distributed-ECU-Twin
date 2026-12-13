#pragma once
// The fast task owns all control state. The slower publisher consumes copies.
#include <esp_task_wdt.h>
#include "condition.hpp"
namespace runtime {
struct Health {
  uint32_t peakUs, stack, lost;
};
QueueHandle_t stats;
#if ROLE == 3
struct Record {
  uint32_t now;
  ecu::Sample sample;
  ecu::Output output;
  bool match;
};
QueueHandle_t records;
#endif
uint32_t drops = 0;
bool publish(const ecu::Frame& f, unsigned offset) {
  twai_message_t msg = {};
  msg.identifier = f.id + offset;
  msg.data_length_code = 8;
  memcpy(msg.data, f.d, 8);
  return twai_transmit(&msg, 0) == ESP_OK;
}
void publisher(void*) {
  uint8_t count = 0;
  Health h;
  unsigned lost = 0;
#if ROLE == 3
  ecu::Edge edge;
#endif
  for (;;) {
#if ROLE == 3
    Record record;
    if (xQueueReceive(records, &record, pdMS_TO_TICKS(5)) == pdTRUE) {
      char line[180];
      ecu::csv(line, sizeof(line), record.now, record.sample, record.output, record.match);
      Serial.println(line);
      ecu::Frame decision;
      if (!record.match)
        edge.reset();
      else if (edge.accept(record.now, record.sample, record.output, decision) &&
               !publish(decision, OFFSET))
        lost++;
    }
#else
    vTaskDelay(pdMS_TO_TICKS(20));
#endif
    if (xQueueReceive(stats, &h, 0) == pdTRUE) {
      auto beat = ecu::heartbeat(ROLE, count++, h.peakUs, h.stack, h.lost + lost);
      if (!publish(beat, OFFSET)) lost++;
    }
  }
}
void start(void (*cycle)()) {
  static auto tick = cycle;
  stats = xQueueCreate(1, sizeof(Health));
#if ROLE == 3
  records = xQueueCreate(32, sizeof(Record));
  if (!records) abort();
#endif
  if (!stats || esp_task_wdt_init(3, true) != ESP_OK) abort();
  if (xTaskCreatePinnedToCore(publisher, "ecu_publish", 6144, nullptr, 2, nullptr, 0) != pdPASS)
    abort();
  auto engine = [](void*) {
    if (esp_task_wdt_add(nullptr) != ESP_OK) abort();
    TickType_t anchor = xTaskGetTickCount();
    uint32_t peak = 0, stamp = millis(), late = 0;
    for (;;) {
      const uint32_t before = micros();
      tick();
      const uint32_t dt = micros() - before;
      if (dt > peak) peak = dt;
      if (millis() - stamp >= 1000) {
        Health h = {peak, uxTaskGetStackHighWaterMark(nullptr), drops + late};
        xQueueOverwrite(stats, &h);
        peak = 0;
        stamp = millis();
      }
      if (esp_task_wdt_reset() != ESP_OK) abort();
      if (xTaskGetTickCount() - anchor > 1) {
        anchor = xTaskGetTickCount();
        late++;
      }
      vTaskDelayUntil(&anchor, 1);
    }
  };
  if (xTaskCreatePinnedToCore(engine, "ecu_cycle", 6144, nullptr, 5, nullptr, 1) != pdPASS)
    abort();
}
}  // namespace runtime
