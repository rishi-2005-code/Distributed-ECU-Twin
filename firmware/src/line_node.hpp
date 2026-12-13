#pragma once
#include <Arduino.h>
#include "process.hpp"

// An addressed HIL reply is an observation, never a physical motor command.
void setup() {
  Serial.begin(230400);
  Serial.setTimeout(100);
  Serial.println("ID process-hil-v1");
}
void loop() {
  if(!Serial.available()){delay(1);return;}
  char line[144]={};
  size_t n=Serial.readBytesUntil('\n',line,sizeof(line)-1);
  if(n==0||n==sizeof(line)-1)return;
  if(!strcmp(line,"ID")){Serial.println("ID process-hil-v1");return;}
  process::Input x{};
  int node;
  if(sscanf(line,"Q %d %d %d %d %d %d %d %d %d",&node,&x.minute,&x.levels,&x.buffer,
    &x.screen,&x.disabled,&x.previous,&x.peak,&x.policy)!=9 || node<0 || node>4 ||
    x.minute<0 || x.minute>=1440 || x.levels < -1 || x.levels>15 || x.disabled<0 || x.disabled>15 ||
    x.buffer<0 || x.buffer>100 || x.screen<0 || x.screen>100 || x.previous<0 || x.previous>15 ||
    x.peak<0||x.peak>1||x.policy<0||x.policy>2)return;
  auto v=process::decide(x);
  int mask=node ? 1<<(node-1) : 15;
  Serial.printf("R %d %d %d %d\n",node,x.minute,v.demand&mask,v.alarm);
}
