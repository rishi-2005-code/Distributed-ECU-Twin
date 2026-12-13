#include "industrial.hpp"
#include <cassert>
#include <cstdio>
using namespace industrial;

int main() {
  const Snapshot a = {0, 1700000000u, 10, 1480, 47, 23, 12, 8, 4.5f, .9f, 650, 50, 20, 11, 15};
  uint8_t q[8] = {1,4,0,0,0,words,0,0}, out[replySize];
  uint16_t c = crc(q,6);
  q[6] = uint8_t(c);
  q[7] = uint8_t(c>>8);
  assert(!respond(q,7,1,a,out,replySize));
  assert(!respond(q,8,1,a,out,replySize-1));
  assert(!respond(q,8,2,a,out,replySize));
  assert(respond(q,8,1,a,out,replySize) == replySize);
  assert(crc(out,replySize)==0);
  q[1]=6;
  c = crc(q,6);
  q[6]=uint8_t(c);
  q[7]=uint8_t(c>>8);
  assert(!respond(q,8,1,a,out,replySize));
  for (uint8_t b:out) std::printf("%02x",int(b));
  std::puts("");
}
