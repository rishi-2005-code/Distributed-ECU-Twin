#include <iostream>
#include "mcsa.hpp"
int main(){
  int32_t x[8],out[4];
  while(std::cin>>x[0]){
    for(int i=1;i<8;i++) if(!(std::cin>>x[i]))return 1;
    int k=currentnet::predict(x,out);
    if(k<0)return 2;
    std::cout<<k;
    for(auto n:out)std::cout<<' '<<n;
    std::cout<<'\n';
  }
}
