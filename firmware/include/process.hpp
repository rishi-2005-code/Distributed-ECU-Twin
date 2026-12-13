#pragma once
// Decision oracle for a simulated sewage line. No pin or network interface.
namespace process {
struct Input {
  int minute, levels, buffer, screen, disabled, previous, peak, policy;
};
struct Decision { int demand, alarm; };
enum Alarm { BadLevel = 1, NoPump = 2, NoCutter = 4, BufferFull = 8, ScreenFull = 16 };
inline int select(int available, int lead) {
  return available & lead ? lead : (available & -available);
}
inline Decision decide(Input x) {
  const int sw=x.levels;
  int alarm=0, demand=0;
  const bool alternate=(x.minute/360)%2;
  const int pumps=(~x.disabled)&3, cutters=(~x.disabled)&12;
  if (sw<0 || sw>15 || (sw & (sw+1))) alarm|=BadLevel;
  if (!pumps) alarm|=NoPump;
  if (!cutters) alarm|=NoCutter;
  if (x.buffer>=93) alarm|=BufferFull;
  if (x.screen>=90) alarm|=ScreenFull;
  const bool saving=x.peak && x.policy;
  const bool pumpRun=sw>=(saving?7:3) || ((x.previous&3) && sw>=1 && (!saving || sw>=3));
  if (!(alarm&(BadLevel|BufferFull)) && pumpRun) {
    demand|=select(pumps,alternate?2:1);
    if (sw==15 && x.buffer<80) demand|=pumps;
  }
  if (!(alarm&ScreenFull) && (x.buffer>=(saving && x.policy==2?65:23) ||
                             (x.buffer>4 && (x.previous&12)))) {
    demand|=select(cutters,alternate?8:4);
  }
  return {demand,alarm};
}
}  // namespace process
