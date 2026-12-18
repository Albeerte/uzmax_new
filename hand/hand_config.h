#pragma once
#include <stdint.h>
namespace robomed_hand {
constexpr uint8_t COUNT = 12;
constexpr uint32_t WATCHDOG_MS = 2000;
constexpr uint16_t DEFAULT_SPEED_DPS = 45;
struct Config {
  char side;
  uint8_t number, pin, home, minimum, maximum;
  uint16_t pulseMin, pulseMax;
};
// hands.ckt, classic ESP32 CH340. Both servo models are 180-degree variants.
// Retain the previous robot's calibrated limits and 600..2400 us envelope.
// Verify with unloaded linkage before normal use; physical position is unknown.
constexpr Config CONFIG[COUNT] = {
  {'R',1,13, 90,90,180,600,2400},
  {'R',2,12,180, 0,180,600,2400},
  {'R',3,14, 90,90,180,600,2400},
  {'R',4,27,  0, 0,180,600,2400},
  {'R',5,26,  0, 0,110,600,2400},
  {'R',6,25,  0, 0,110,600,2400},
  {'L',1,33,100, 0,100,600,2400},
  {'L',2,32,  0, 0, 90,600,2400},
  {'L',3,23, 90, 0, 90,600,2400},
  {'L',4,22,  0, 0,180,600,2400},
  {'L',5,21,180,60,180,600,2400},
  {'L',6,19, 90, 0, 90,600,2400},
};
}
