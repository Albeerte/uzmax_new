// RoboMed HAND v2: 12 native PWM channels, USB UART. No Servo library needed.
#include <Arduino.h>
#include "hand_core.h"
#if !defined(CONFIG_IDF_TARGET_ESP32)
#error "Use the classic ESP32 CH340/WROOM board from hands.ckt, not S3/C3."
#endif
robomed_hand::Controller controller;
char receiveLine[192];
size_t receiveLength=0;
bool overflowed=false;
uint16_t lastPulse[robomed_hand::COUNT]={};
uint32_t lastOutput=0;
void setup() {
  Serial.setTxBufferSize(4096);
  Serial.begin(115200);
  bool ready=true;
  for(int i=0;i<robomed_hand::COUNT;++i) {
    int pin=robomed_hand::CONFIG[i].pin;
    if(!ledcAttachChannel(pin,50,16,i)) ready=false;
    ledcWrite(pin,0);  // No pulses at boot. ARM alone also emits no pulses.
  }
  if(!ready) controller.hardwareFault();
  Serial.println("DEVICE:HAND;PROTO=2;FW=2.0.0");
}
void loop() {
  controller.tick(millis());
  for(int budget=0;budget<64 && Serial.available();++budget) {
    char byte=char(Serial.read());
    if(byte=='\n') {
      if(overflowed) Serial.println("ERR:LINE_TOO_LONG");
      else if(receiveLength) {
        receiveLine[receiveLength]=0;
        char reply[2304];
        controller.command(receiveLine,reply,sizeof(reply),millis());
        if(reply[0]) Serial.println(reply);
      }
      receiveLength=0; overflowed=false;
    } else if(byte=='\0') overflowed=true;
    else if(!overflowed) {
      if(receiveLength<sizeof(receiveLine)-1) receiveLine[receiveLength++]=byte;
      else overflowed=true;
    }
  }
  uint32_t now=millis();
  if(uint32_t(now-lastOutput)>=20) {
    lastOutput=now;
    for(int i=0;i<robomed_hand::COUNT;++i) {
      uint16_t pulse=controller.joints[i].enabled?controller.pulse(i):0;
      if(pulse==lastPulse[i]) continue;
      uint32_t duty=(uint32_t(pulse)*65535UL+10000UL)/20000UL;
      if(!ledcWrite(robomed_hand::CONFIG[i].pin,duty)) controller.hardwareFault();
      lastPulse[i]=pulse;
    }
  }
  delay(1);
}
