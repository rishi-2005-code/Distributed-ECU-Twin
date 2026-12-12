#pragma once
struct twai_message_t {
  uint32_t identifier;
  uint8_t data_length_code, data[8];
  bool extd, rtr;
};
struct twai_general_config_t {
  int rx_queue_len;
};
using twai_timing_config_t = int;
using twai_filter_config_t = int;
#define TWAI_GENERAL_CONFIG_DEFAULT(tx, rx, mode) \
  {                                               \
  }
#define TWAI_TIMING_CONFIG_500KBITS() 0
#define TWAI_FILTER_CONFIG_ACCEPT_ALL() 0
constexpr int ESP_OK = 0;
inline int twai_driver_install(twai_general_config_t*, int*, int*) { return 0; }
inline int twai_start() { return 0; }
static std::deque<twai_message_t> rxQueue, txQueue;
static inline int twai_receive(twai_message_t* msg, int) {
  if (rxQueue.empty()) return 1;
  *msg = rxQueue.front();
  rxQueue.pop_front();
  return 0;
}
static inline int twai_transmit(twai_message_t* msg, int) {
  txQueue.push_back(*msg);
  return 0;
}
