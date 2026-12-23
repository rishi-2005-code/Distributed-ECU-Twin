#include "water_frame.hpp"
#include <cassert>
int main(){
  char line[100];
  for(unsigned i=0;i<90;++i) {
    water::Frame f={i*100,i,{500,500,500,500,500,1000},false};
    if (i>=30) {
      uint16_t mv= i>=60 ? 1500 : 1100;
      for (int k=0;k<5;++k) f.mv[k]=mv;
    }
    assert(!water::encode(f,line,10));
    if (!water::encode(f,line,sizeof line)) return 1;
    fputs(line,stdout);
  }
  return 0;
}
