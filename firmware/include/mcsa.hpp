#pragma once
#include "mcsa_weights.hpp"
namespace currentnet {
template<typename Input, typename Output>
inline void layer(const Input* x, int width, int n, const int8_t* weights,
                  const int32_t* bias, int divisor, Output* out) {
  for (int k=0;k<n;k++) {
    int32_t a=bias[k];
    for (int i=0;i<width;i++) a+=x[i]*weights[i*n+k];
    if (divisor) {
      a=a<0?0:a/divisor;
      if(a>127)a=127;
    }
    out[k]=a;
  }
}
inline int predict(const int32_t* x,int32_t* logits) {
  for(int i=0;i<8;i++)if(x[i]<0||x[i]>127)return -1;
  // ReLU and saturation guarantee hidden activations in [0,127].
  int8_t a[16],b[8];
  layer(x,8,16,mcsa_W0,mcsa_B0,mcsa_D0,a);
  layer(a,16,8,mcsa_W1,mcsa_B1,mcsa_D1,b);
  layer(b,8,4,mcsa_W2,mcsa_B2,0,logits);
  int best=0;
  for(int i=1;i<4;i++)if(logits[i]>logits[best])best=i;
  return best;
}
}
