#pragma once
#include "recorder_data.hpp"

namespace water {
struct Frame {
  uint32_t ms, seq;
  uint16_t mv[6];
  bool late;
};
inline bool encode(const Frame& f, char* buf, size_t capacity) {
  if(capacity < 72) return false;
  unsigned flags = f.late ? 64u : 0u;
  for (int i=0;i<6;++i)
    if (f.mv[i]<400 || f.mv[i]>2650) flags |= (1u<<i);
  int n=snprintf(buf,capacity,"P1,%lu,%lu,%u,%u,%u,%u,%u,%u,%u",
                 (unsigned long)f.ms,(unsigned long)f.seq,
                 f.mv[0],f.mv[1],f.mv[2],f.mv[3],f.mv[4],f.mv[5],flags);
  if(n<0 || size_t(n)+7>capacity) return false;
  return snprintf(buf+n,capacity-n,",%04X\n",unsigned(rig::crc16(buf,n)))==6;
}
}  // namespace water
