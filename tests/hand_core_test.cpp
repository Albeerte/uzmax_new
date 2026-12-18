#include "../hand/hand_core.h"
#include <assert.h>
#include <iostream>
#include <string>
using namespace robomed_hand;
std::string send(Controller& c,const char* command,uint32_t now) {
  char reply[2304]; c.command(command,reply,sizeof(reply),now); return reply;
}
int main() {
  Controller c;
  for(auto& j:c.joints) assert(!j.enabled && !j.moving);
  assert(send(c,"@42 PING",0)=="@42 DEVICE:HAND;PROTO=2;FW=2.0.0");
  assert(send(c,"R 1 100",1)=="ERR:NOT_ARMED");
  assert(send(c,"HAND ARM",2)=="OK:ARM");
  for(auto& j:c.joints) assert(!j.enabled);
  assert(send(c,"R 1 135 1500",3).find("OK:MOVE")==0);
  assert(send(c,"R 2 120 2000",3).find("OK:MOVE")==0);
  send(c,"HAND HB",503); c.tick(1003);
  assert(c.joints[0].angle>90 && c.joints[0].angle<135);
  assert(c.joints[1].angle<180 && c.joints[1].angle>120);
  float before=c.joints[0].angle;
  assert(send(c,"@44 HAND STOP",1003)=="@44 OK:STOP");
  c.tick(1500); assert(c.joints[0].angle==before && !c.armed());
  assert(c.joints[0].enabled);  // Freeze holds pulses, does not drop support.
  assert(send(c,"R 1 130",1501)=="ERR:NOT_ARMED");
  assert(send(c,"HAND ARM",1502)=="OK:ARM");
  assert(send(c,"R 1 0",1503).find("ERR:RANGE")==0);
  assert(send(c,"R 1 nonsense",1504)=="ERR:FORMAT");
  assert(send(c,"R 1 95x",1505)=="ERR:FORMAT");
  assert(send(c,"R 1 999999999999999",1506)=="ERR:FORMAT");
  float original=c.joints[0].target;
  assert(send(c,"HAND FRAME 1000 100 180 90 0 0 0 100 0 90 0 180 999",1507)=="ERR:FORMAT");
  assert(c.joints[0].target==original);
  assert(send(c,"HAND FRAME 1000 100 180 90 0 0 0 100 0 90 0 180 100",1508).find("ERR:RANGE")==0);
  assert(c.joints[0].target==original);
  assert(send(c,"HAND FRAME 1000 100 175 95 5 5 5 95 5 85 5 175 85",1509).find("OK:MOVE")==0);
  for(auto& j:c.joints) assert(j.enabled);
  c.tick(2000);
  float halted=c.joints[0].angle;
  c.tick(3510); assert(!strcmp(c.state,"ESTOP") && !strcmp(c.reason,"LINK_TIMEOUT"));
  assert(c.joints[0].angle==halted);
  send(c,"HAND HB",3511); assert(!c.armed());  // Heartbeat never clears ESTOP.
  assert(send(c,"HAND DISARM",3512)=="OK:DISARM");
  for(auto& j:c.joints) assert(!j.enabled);
  assert(send(c,"HAND SEED 100 175 95 5 5 5 95 5 85 5 175 85",3513)=="OK:SEED");
  assert(c.joints[0].angle==100 && !c.joints[0].enabled);
  send(c,"HAND ARM",3514);
  assert(send(c,"HAND SEED 100 175 95 5 5 5 95 5 85 5 175 85",3515)=="ERR:DISARM_FIRST");
  send(c,"HAND HOME R",3516); assert(c.joints[6].target==95);
  std::string status=send(c,"@45 HAND STATUS",3517);
  assert(status.find("@45 STATUS:{\"protocol\":2")==0 && status.back()=='}');
  assert(status.find("\"id\":\"L6\"")!=std::string::npos);
  Controller rollover;
  send(rollover,"HAND ARM",UINT32_MAX-1000);
  send(rollover,"R 1 100",UINT32_MAX-999);
  rollover.tick(50); assert(rollover.armed());
  rollover.tick(1001); assert(!rollover.armed());
  Controller broken; broken.hardwareFault();
  assert(send(broken,"HAND ARM",0)=="ERR:PWM_NOT_READY");
  char small[5]; broken.command("HAND STATUS",small,sizeof(small),0); assert(small[4]==0);
  Controller speed;
  send(speed,"HAND ARM",0); send(speed,"HAND SPEED 5",1);
  auto result=send(speed,"R 1 180 20",2);
  assert(result=="OK:MOVE duration_ms=27000");
  std::cout<<"PASS: boot/ARM, 12 joint frame, strict parsing, atomic rejection, smooth simultaneous movement, STOP, watchdog latch, rollover, PWM fault, bounds, speed cap\n";
}
