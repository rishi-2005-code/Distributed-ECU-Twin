// Measurement-only DevKitC v4 carrier. Externally isolated, conditioned DC inputs.
#include <Arduino.h>
#include "water_frame.hpp"

namespace {
constexpr uint8_t channels[] = {36,39,34,35,32,33};
uint32_t due, sequence;
}
void setup() {
  Serial.begin(230400);
  for (auto pin:channels) {
    pinMode(pin,INPUT);
    analogSetPinAttenuation(pin, ADC_11db);
  }
  due=millis();
}
void loop() {
  uint32_t now=millis();
  if(int32_t(now-due)<0) {delay(1);return;}
  water::Frame sample={now,sequence++,{},now-due>10};
  due=sample.late ? now+100 : due+100;
  for(int i=0;i<6;++i) {
    uint32_t sum=0;
    analogReadMilliVolts(channels[i]);  // discard after mux change
    for(int j=0;j<8;++j) sum+=analogReadMilliVolts(channels[i]);
    sample.mv[i]=uint16_t((sum+4)/8);
  }
  char buf[100];
  if(water::encode(sample,buf,sizeof buf)) Serial.print(buf);
}
