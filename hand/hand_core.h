#pragma once
#include "hand_config.h"
#include <math.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
namespace robomed_hand {
struct Joint {
  float angle=0, origin=0, target=0;
  uint32_t started=0, duration=0;
  bool enabled=false, moving=false;
};
class Controller {
 public:
  Joint joints[COUNT];
  const char* state="DISARMED";
  const char* reason="BOOT";
  uint16_t speed=DEFAULT_SPEED_DPS;
  uint32_t lastContact=0;
  bool hardwareReady=true;
  Controller() {
    for(int i=0;i<COUNT;++i) joints[i].angle=joints[i].origin=joints[i].target=CONFIG[i].home;
  }
  bool armed() const { return !strcmp(state,"ARMED"); }
  void freeze(const char* next,const char* why,bool release=false) {
    for(auto& j:joints) {
      j.origin=j.target=j.angle; j.moving=false;
      if(release) j.enabled=false;
    }
    state=next; reason=why;
  }
  void hardwareFault() { hardwareReady=false; freeze("FAULT","PWM",true); }
  void tick(uint32_t now) {
    if(armed() && uint32_t(now-lastContact)>=WATCHDOG_MS) {
      freeze("ESTOP","LINK_TIMEOUT"); return;
    }
    for(auto& j:joints) if(j.moving) {
      const uint32_t elapsed=now-j.started;
      if(elapsed>=j.duration) { j.angle=j.target; j.moving=false; }
      else {
        const float t=float(elapsed)/j.duration;
        j.angle=j.origin+(j.target-j.origin)*t*t*(3.0f-2.0f*t);
      }
    }
  }
  uint16_t pulse(int i) const {
    return uint16_t(lroundf(CONFIG[i].pulseMin+joints[i].angle*(CONFIG[i].pulseMax-CONFIG[i].pulseMin)/180.0f));
  }
  void command(const char* input,char* output,size_t capacity,uint32_t now) {
    tick(now); out_=output; cap_=capacity; used_=0;
    if(!capacity) return;
    output[0]=0;
    if(strlen(input)>=192) { put("ERR:LINE_TOO_LONG"); return; }
    char buffer[192]; strcpy(buffer,input);
    char* words[20]; int count=0; char* cursor=buffer;
    while(*cursor) {
      while(*cursor==' ' || *cursor=='\t' || *cursor=='\r') ++cursor;
      if(!*cursor) break;
      if(count==20) { put("ERR:FORMAT"); return; }
      words[count++]=cursor;
      while(*cursor && *cursor!=' ' && *cursor!='\t' && *cursor!='\r') {
        if(*cursor<32 || *cursor>126) { put("ERR:FORMAT"); return; }
        if(*cursor>='a' && *cursor<='z') *cursor-=32;
        ++cursor;
      }
      if(*cursor) *cursor++=0;
    }
    if(!count) return;
    int first=0;
    if(words[0][0]=='@') {
      long id=0;
      if(!number(words[0]+1,1,999999999,id)) { put("ERR:REQUEST_ID"); return; }
      put("@%ld ",id); first=1;
    }
    if(first==count) { put("ERR:FORMAT"); return; }
    char** a=words+first; int n=count-first;
    if(n==1 && !strcmp(a[0],"PING")) {
      lastContact=now; put("DEVICE:HAND;PROTO=2;FW=2.0.0"); return;
    }
    if(!strcmp(a[0],"HAND")) { ++a; --n; }
    if(!n) { put("ERR:FORMAT"); return; }
    if(n==1 && !strcmp(a[0],"HB")) { lastContact=now; put("OK:HB"); return; }
    if(n==1 && !strcmp(a[0],"STATUS")) { lastContact=now; status(); return; }
    if(n==1 && !strcmp(a[0],"HELP")) { put("OK:HELP ARM|STOP|ESTOP|DISARM|STATUS|HOME|SPEED|FRAME|SEED|R n angle|L n angle"); return; }
    if(n==1 && !strcmp(a[0],"ARM")) {
      if(!hardwareReady) { put("ERR:PWM_NOT_READY"); return; }
      state="ARMED"; reason="OPERATOR"; lastContact=now; put("OK:ARM"); return;
    }
    if(n==1 && (!strcmp(a[0],"STOP") || !strcmp(a[0],"ESTOP") || !strcmp(a[0],"DISARM"))) {
      bool release=!strcmp(a[0],"DISARM");
      freeze(release?"DISARMED":(!strcmp(a[0],"STOP")?"STOPPED":"ESTOP"),"OPERATOR",release);
      lastContact=now; put("OK:%s",a[0]); return;
    }
    long value=0;
    if(!strcmp(a[0],"SPEED")) {
      if(n!=2 || !number(a[1],5,90,value)) { put("ERR:FORMAT"); return; }
      speed=uint16_t(value); lastContact=now; put("OK:SPEED %u",speed); return;
    }
    const bool seed=!strcmp(a[0],"SEED");
    if(seed && strcmp(state,"DISARMED")) { put("ERR:DISARM_FIRST"); return; }
    if(!seed && !armed()) { put("ERR:NOT_ARMED"); return; }
    int target[COUNT]; bool selected[COUNT]={};
    for(int i=0;i<COUNT;++i) target[i]=int(lroundf(joints[i].target));
    long duration=1200;
    if((n==3 || n==4) && (!strcmp(a[0],"R") || !strcmp(a[0],"L"))) {
      long joint=0,angle=0;
      if(!number(a[1],1,6,joint) || !number(a[2],0,180,angle) || (n==4 && !number(a[3],20,60000,duration))) { put("ERR:FORMAT"); return; }
      int i=(a[0][0]=='L'?6:0)+int(joint)-1;
      target[i]=int(angle); selected[i]=true;
    } else if(!strcmp(a[0],"HOME") && (n==1 || n==2)) {
      if(n==2 && strcmp(a[1],"R") && strcmp(a[1],"L") && strcmp(a[1],"ALL")) { put("ERR:FORMAT"); return; }
      for(int i=0;i<COUNT;++i) {
        selected[i]=n==1 || !strcmp(a[1],"ALL") || a[1][0]==CONFIG[i].side;
        if(selected[i]) target[i]=CONFIG[i].home;
      }
    } else if((!strcmp(a[0],"FRAME") && n==14) || (seed && n==13)) {
      int offset=seed?1:2;
      if(!seed && !number(a[1],20,60000,duration)) { put("ERR:FORMAT"); return; }
      for(int i=0;i<COUNT;++i) {
        if(!number(a[i+offset],0,180,value)) { put("ERR:FORMAT"); return; }
        target[i]=int(value); selected[i]=true;
      }
    } else { put("ERR:FORMAT"); return; }
    for(int i=0;i<COUNT;++i) if(selected[i] && (target[i]<CONFIG[i].minimum || target[i]>CONFIG[i].maximum)) {
      put("ERR:RANGE %c%u %u %u",CONFIG[i].side,CONFIG[i].number,CONFIG[i].minimum,CONFIG[i].maximum); return;
    }
    if(seed) {
      for(int i=0;i<COUNT;++i) {
        joints[i].angle=joints[i].origin=joints[i].target=target[i];
        joints[i].enabled=joints[i].moving=false;
      }
      lastContact=now; put("OK:SEED"); return;
    }
    for(int i=0;i<COUNT;++i) if(selected[i]) {
      uint32_t minimum=uint32_t(ceilf(1500.0f*fabsf(target[i]-joints[i].angle)/speed));
      if(minimum>uint32_t(duration)) duration=minimum;
    }
    for(int i=0;i<COUNT;++i) if(selected[i]) {
      auto& j=joints[i]; j.origin=j.angle; j.target=target[i];
      j.started=now; j.duration=uint32_t(duration); j.enabled=true; j.moving=j.origin!=j.target;
    }
    lastContact=now; put("OK:MOVE duration_ms=%ld",duration);
  }
 private:
  char* out_=nullptr; size_t cap_=0,used_=0;
  void put(const char* format,...) {
    if(used_>=cap_) return;
    va_list args; va_start(args,format);
    int written=vsnprintf(out_+used_,cap_-used_,format,args); va_end(args);
    if(written>0) used_+=size_t(written)<cap_-used_?size_t(written):cap_-used_-1;
  }
  static bool number(const char* text,long low,long high,long& value) {
    size_t len=strlen(text); if(!len || len>9) return false;
    for(size_t i=0;i<len;++i) if(text[i]<'0' || text[i]>'9') return false;
    value=strtol(text,nullptr,10); return value>=low && value<=high;
  }
  void status() {
    put("STATUS:{\"protocol\":2,\"state\":\"%s\",\"reason\":\"%s\",\"speed_dps\":%u,\"watchdog_ms\":%lu,\"joints\":[",state,reason,speed,(unsigned long)WATCHDOG_MS);
    for(int i=0;i<COUNT;++i) {
      auto& c=CONFIG[i]; auto& j=joints[i];
      put("%s{\"id\":\"%c%u\",\"pin\":%u,\"angle\":%.1f,\"target\":%.1f,\"min\":%u,\"max\":%u,\"home\":%u,\"enabled\":%s,\"moving\":%s}",i?",":"",c.side,c.number,c.pin,double(j.angle),double(j.target),c.minimum,c.maximum,c.home,j.enabled?"true":"false",j.moving?"true":"false");
    }
    put("]}");
  }
};
}
