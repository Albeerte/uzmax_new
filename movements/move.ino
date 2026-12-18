// ============================================================
// RoboMed MOVE CONTROLLER v5 - ESP32 + TMC2209 + HC-SR04
// Hold-to-move dashboard control for 2 stepper motors.
//
// Dashboard protocol:
//   PING              -> DEVICE:MOVE
//   MOVE SPEED 60     -> speed 0..100
//   MOVE FWD          -> start moving forward
//   MOVE BACK         -> start moving backward
//   MOVE LEFT         -> pivot/turn left
//   MOVE RIGHT        -> pivot/turn right
//   MOVE PING         -> keepalive while button/key is held
//   MOVE STOP         -> stop when button/key is released
//   MOVE AUTO         -> forward creep, stop on obstacle/sensor fault
//   MOVE STATUS       -> STATUS:VERSION=5;...
//   MOVE ESTOP        -> immediate end of STEP pulses
//
// Also supports test commands:
//   left_fwd, left_back, right_fwd, right_back
//   robot_fwd, robot_back, spin_cw, spin_ccw, demo, stop
// ============================================================

#include <Arduino.h>

#define DEVICE_NAME "MOVE"

#define LEFT_STEP_PIN   18
#define LEFT_DIR_PIN    19
#define LEFT_EN_PIN     21

#define RIGHT_STEP_PIN  22
#define RIGHT_DIR_PIN   23
#define RIGHT_EN_PIN    25

#define DRIVER_ENABLE_LEVEL  LOW
#define DRIVER_DISABLE_LEVEL HIGH

// Speed is pulse delay in microseconds: lower = faster.
#define PULSE_SLOW          3000
#define PULSE_FAST           300
#define ACCEL_STEPS          250
#define DECEL_STEPS          120
#define SERIAL_CHECK_STEPS    10
#define KEEPALIVE_TIMEOUT_MS 350
#define RANGE_TRIG_PIN        32
#define RANGE_ECHO_PIN        34
#define RANGE_CYCLE_US     70000UL
#define RANGE_TIMEOUT_US   30000UL
#define RANGE_STALE_MS       250UL
#define AUTO_STOP_MM         500
#define AUTO_CLEAR_MM        600
#define AUTO_MAX_SPEED        25

// The current dashboard's forward button sends MOVE BACK. Keep that
// calibrated direction mapping for AUTO as well.
#define AUTO_USES_MOVE_BACK true

String queuedCommand = "";
volatile bool stopRequested = false;
bool hardStopRequested = false;
bool motorRunning = false;
bool autoMode = false;
bool fixedMoveActive = false;
int currentSpeed = 60;
unsigned long lastKeepAlive = 0;
const char* stopReason = "IDLE";

volatile bool echoWaiting = false;
volatile bool echoHigh = false;
volatile bool echoReady = false;
volatile uint32_t echoRiseUs = 0;
volatile uint32_t echoWidthUs = 0;
uint32_t rangeStartedUs = 0;
uint32_t lastRangeTriggerUs = 0;
uint32_t lastRangeMs = 0;
int frontDistanceMm = -1;
bool rangeValid = false;
uint8_t clearRangeSamples = 0;

void IRAM_ATTR rangeEchoChanged() {
  if (!echoWaiting) return;
  const uint32_t now = micros();
  if (digitalRead(RANGE_ECHO_PIN)) {
    echoRiseUs = now;
    echoHigh = true;
  } else if (echoHigh) {
    echoWidthUs = now - echoRiseUs;
    echoReady = true;
    echoWaiting = false;
    echoHigh = false;
  }
}

bool frontRangeFresh() {
  return rangeValid && (uint32_t)(millis() - lastRangeMs) <= RANGE_STALE_MS;
}

void updateRangeSensor() {
  const uint32_t now = micros();
  uint32_t width = 0;
  bool ready = false;
  noInterrupts();
  if (echoReady) {
    width = echoWidthUs;
    echoReady = false;
    ready = true;
  }
  interrupts();
  if (ready) {
    // HC-SR04 datasheet uses 340 m/s, giving 0.17 mm per microsecond.
    frontDistanceMm = (int)((width * 17UL + 50) / 100);
    rangeValid = width > 0 && width <= RANGE_TIMEOUT_US && frontDistanceMm >= 20 && frontDistanceMm <= 4000;
    lastRangeMs = millis();
    if (rangeValid && frontDistanceMm >= AUTO_CLEAR_MM) {
      if (clearRangeSamples < 3) clearRangeSamples++;
    } else {
      clearRangeSamples = 0;
    }
  }
  if (echoWaiting && (uint32_t)(now - rangeStartedUs) > RANGE_TIMEOUT_US) {
    noInterrupts();
    echoWaiting = false;
    echoHigh = false;
    interrupts();
    rangeValid = false;
    clearRangeSamples = 0;
  }
  if (!echoWaiting && (uint32_t)(now - lastRangeTriggerUs) >= RANGE_CYCLE_US) {
    noInterrupts();
    echoReady = false;
    echoHigh = false;
    echoWaiting = true;
    interrupts();
    rangeStartedUs = now;
    lastRangeTriggerUs = now;
    digitalWrite(RANGE_TRIG_PIN, HIGH);
    delayMicroseconds(10);
    digitalWrite(RANGE_TRIG_PIN, LOW);
  }
  if (autoMode && (!frontRangeFresh() || frontDistanceMm <= AUTO_STOP_MM)) {
    stopReason = frontRangeFresh() ? "OBSTACLE" : "SENSOR";
    hardStopRequested = true;
    stopRequested = true;
    queuedCommand = "";
  }
}

void printMoveStatus() {
  Serial.print("STATUS:VERSION=5;DISTANCE_MM=");
  Serial.print(frontRangeFresh() ? frontDistanceMm : -1);
  Serial.print(";VALID="); Serial.print(frontRangeFresh() ? 1 : 0);
  Serial.print(";READY="); Serial.print(frontRangeFresh() && clearRangeSamples >= 3 ? 1 : 0);
  Serial.print(";AUTO="); Serial.print(autoMode ? 1 : 0);
  Serial.print(";MOVING="); Serial.print(motorRunning ? 1 : 0);
  Serial.print(";SPEED="); Serial.print(currentSpeed);
  Serial.print(";STOP_MM="); Serial.print(AUTO_STOP_MM);
  Serial.print(";REASON="); Serial.println(stopReason);
}

bool readSerialCommand(String& command) {
  static char buffer[96];
  static size_t used = 0;
  static bool dropping = false;
  static uint32_t lastByteMs = 0;
  if (used && (uint32_t)(millis() - lastByteMs) > 100) {
    used = 0; dropping = true;
    if (motorRunning) { queuedCommand = ""; hardStopRequested = true; stopReason = "SERIAL"; }
  }
  while (Serial.available()) {
    const char ch = (char)Serial.read();
    lastByteMs = millis();
    if (ch == '\r') continue;
    if (ch == '\n') {
      if (dropping) { dropping = false; used = 0; continue; }
      buffer[used] = '\0';
      command = String(buffer);
      used = 0;
      return true;
    }
    if (dropping) continue;
    if (used >= sizeof(buffer) - 1) {
      used = 0; dropping = true;
      if (motorRunning) { queuedCommand = ""; hardStopRequested = true; stopReason = "SERIAL"; }
      continue;
    }
    buffer[used++] = ch;
  }
  return false;
}

int speedToPulseDelay(int speed) {
  speed = constrain(speed, 0, 100);
  return map(speed, 0, 100, PULSE_SLOW, PULSE_FAST);
}

float smoothStep(float t) {
  t = constrain(t, 0.0f, 1.0f);
  return t * t * (3.0f - 2.0f * t);
}

int rampDelay(int stepIndex, int targetDelay) {
  if (stepIndex >= ACCEL_STEPS) return targetDelay;
  float t = smoothStep((float)stepIndex / ACCEL_STEPS);
  return (int)(PULSE_SLOW - t * (PULSE_SLOW - targetDelay));
}

int stopDelay(int stepIndex, int startDelay) {
  if (stepIndex >= DECEL_STEPS) return PULSE_SLOW;
  float t = smoothStep((float)stepIndex / DECEL_STEPS);
  return (int)(startDelay + t * (PULSE_SLOW - startDelay));
}

void enableLeftDriver() {
  digitalWrite(LEFT_EN_PIN, DRIVER_ENABLE_LEVEL);
}

void disableLeftDriver() {
  digitalWrite(LEFT_EN_PIN, DRIVER_DISABLE_LEVEL);
}

void enableRightDriver() {
  digitalWrite(RIGHT_EN_PIN, DRIVER_ENABLE_LEVEL);
}

void disableRightDriver() {
  digitalWrite(RIGHT_EN_PIN, DRIVER_DISABLE_LEVEL);
}

void enableAllDrivers() {
  enableLeftDriver();
  enableRightDriver();
}

void disableAllDrivers() {
  disableLeftDriver();
  disableRightDriver();
}

void pulsePin(int stepPin, int delayUs) {
  digitalWrite(stepPin, HIGH);
  delayMicroseconds(delayUs);
  digitalWrite(stepPin, LOW);
  delayMicroseconds(delayUs);
}

void pulseBoth(int delayUs) {
  digitalWrite(RIGHT_STEP_PIN, HIGH);
  digitalWrite(LEFT_STEP_PIN, HIGH);
  delayMicroseconds(delayUs);
  digitalWrite(RIGHT_STEP_PIN, LOW);
  digitalWrite(LEFT_STEP_PIN, LOW);
  delayMicroseconds(delayUs);
}

void applyBothDirection(bool leftForward, bool rightForward) {
  // Direction mapping follows your corrected test code.
  digitalWrite(RIGHT_DIR_PIN, leftForward ? HIGH : LOW);
  digitalWrite(LEFT_DIR_PIN, rightForward ? HIGH : LOW);
}

void checkSerial() {
  updateRangeSensor();
  if (motorRunning && !fixedMoveActive && millis() - lastKeepAlive > KEEPALIVE_TIMEOUT_MS) {
    stopRequested = true;
    hardStopRequested = true;
    queuedCommand = "";
    stopReason = "WATCHDOG";
    return;
  }

  String incoming;
  if (!readSerialCommand(incoming)) return;
  incoming.trim();
  incoming.toUpperCase();
  if (incoming.length() == 0) return;

  if (incoming == "PING") {
    Serial.println("DEVICE:MOVE");
    return;
  }

  if (incoming == "MOVE PING") {
    lastKeepAlive = millis();
    return;
  }

  if (incoming == "MOVE STATUS") {
    printMoveStatus();
    return;
  }

  if (incoming == "MOVE ESTOP") {
    queuedCommand = "";
    stopRequested = true;
    hardStopRequested = true;
    stopReason = "ESTOP";
    return;
  }

  if (incoming.startsWith("MOVE SPEED ")) {
    currentSpeed = constrain(incoming.substring(11).toInt(), 0, 100);
    if (autoMode) currentSpeed = min(currentSpeed, AUTO_MAX_SPEED);
    if (currentSpeed == 0) {
      queuedCommand = "";
      stopRequested = true;
      hardStopRequested = true;
      stopReason = "SPEED_ZERO";
    }
    Serial.print("OK:SPEED ");
    Serial.println(currentSpeed);
    return;
  }

  if (incoming == "MOVE STOP" || incoming == "STOP") {
    queuedCommand = "";
    stopRequested = true;
    stopReason = "MANUAL";
    return;
  }

  queuedCommand = incoming;
  stopRequested = true;
}

void continuousBoth(bool leftForward, bool rightForward) {
  enableAllDrivers();
  applyBothDirection(leftForward, rightForward);

  motorRunning = true;
  stopRequested = false;
  hardStopRequested = false;
  lastKeepAlive = millis();

  int accelStep = 0;
  int decelStep = 0;
  int serialStep = 0;
  int currentDelay = PULSE_SLOW;
  bool decelerating = false;

  while (true) {
    updateRangeSensor();
    if (hardStopRequested) break;
    int targetDelay = speedToPulseDelay(currentSpeed);

    if (!decelerating) {
      currentDelay = rampDelay(accelStep++, targetDelay);
    }

    if (stopRequested) decelerating = true;

    if (decelerating) {
      currentDelay = stopDelay(decelStep++, currentDelay);
      if (decelStep >= DECEL_STEPS) break;
    }

    pulseBoth(currentDelay);

    if (++serialStep >= SERIAL_CHECK_STEPS) {
      serialStep = 0;
      checkSerial();
    }
  }

  motorRunning = false;
  autoMode = false;
  disableAllDrivers();
  Serial.println("OK:STOP");
}

void continuousSingle(int stepPin, int dirPin, int enPin, bool dir) {
  digitalWrite(enPin, DRIVER_ENABLE_LEVEL);
  digitalWrite(dirPin, dir ? HIGH : LOW);

  motorRunning = true;
  stopRequested = false;
  hardStopRequested = false;
  lastKeepAlive = millis();

  int accelStep = 0;
  int decelStep = 0;
  int serialStep = 0;
  int currentDelay = PULSE_SLOW;
  bool decelerating = false;

  while (true) {
    updateRangeSensor();
    if (hardStopRequested) break;
    int targetDelay = speedToPulseDelay(currentSpeed);

    if (!decelerating) {
      currentDelay = rampDelay(accelStep++, targetDelay);
    }

    if (stopRequested) decelerating = true;

    if (decelerating) {
      currentDelay = stopDelay(decelStep++, currentDelay);
      if (decelStep >= DECEL_STEPS) break;
    }

    pulsePin(stepPin, currentDelay);

    if (++serialStep >= SERIAL_CHECK_STEPS) {
      serialStep = 0;
      checkSerial();
    }
  }

  motorRunning = false;
  disableAllDrivers();
  Serial.println("OK:STOP");
}

void fixedSingle(int stepPin, int dirPin, int enPin, bool dir, int steps, int pulseDelay) {
  fixedMoveActive = true;
  motorRunning = true;
  stopRequested = false;
  hardStopRequested = false;
  digitalWrite(enPin, DRIVER_ENABLE_LEVEL);
  digitalWrite(dirPin, dir ? HIGH : LOW);
  for (int i = 0; i < steps; i++) {
    if (i % SERIAL_CHECK_STEPS == 0) checkSerial();
    if (stopRequested || hardStopRequested) break;
    pulsePin(stepPin, pulseDelay);
  }
  motorRunning = false;
  fixedMoveActive = false;
  disableAllDrivers();
}

void fixedBoth(bool leftForward, bool rightForward, int steps, int pulseDelay) {
  fixedMoveActive = true;
  motorRunning = true;
  stopRequested = false;
  hardStopRequested = false;
  enableAllDrivers();
  applyBothDirection(leftForward, rightForward);
  for (int i = 0; i < steps; i++) {
    if (i % SERIAL_CHECK_STEPS == 0) checkSerial();
    if (stopRequested || hardStopRequested) break;
    pulseBoth(pulseDelay);
  }
  motorRunning = false;
  fixedMoveActive = false;
  disableAllDrivers();
}

void runDemo() {
  Serial.println("DEMO:START");
  fixedSingle(RIGHT_STEP_PIN, RIGHT_DIR_PIN, RIGHT_EN_PIN, true, 1000, 700);
  if (stopRequested || hardStopRequested) return;
  delay(300);
  fixedSingle(RIGHT_STEP_PIN, RIGHT_DIR_PIN, RIGHT_EN_PIN, false, 1000, 700);
  if (stopRequested || hardStopRequested) return;
  delay(300);
  fixedSingle(LEFT_STEP_PIN, LEFT_DIR_PIN, LEFT_EN_PIN, false, 1000, 700);
  if (stopRequested || hardStopRequested) return;
  delay(300);
  fixedSingle(LEFT_STEP_PIN, LEFT_DIR_PIN, LEFT_EN_PIN, true, 1000, 700);
  if (stopRequested || hardStopRequested) return;
  delay(300);
  fixedBoth(true, false, 1400, 700);
  if (stopRequested || hardStopRequested) return;
  delay(300);
  fixedBoth(false, true, 1400, 700);
  if (stopRequested || hardStopRequested) return;
  delay(300);
  fixedBoth(true, true, 1400, 700);
  if (stopRequested || hardStopRequested) return;
  delay(300);
  fixedBoth(false, false, 1400, 700);
  Serial.println("DEMO:END");
}

String parseMoveDirection(String input) {
  if (input == "W" || input == "ROBOT_FWD") return "FWD";
  if (input == "S" || input == "ROBOT_BACK") return "BACK";
  if (input == "A") return "LEFT";
  if (input == "D") return "RIGHT";
  if (input == "SPIN_CW") return "CW";
  if (input == "SPIN_CCW") return "CCW";

  if (input.startsWith("MOVE ")) {
    String rest = input.substring(5);
    int firstSpace = rest.indexOf(' ');
    return firstSpace < 0 ? rest : rest.substring(0, firstSpace);
  }

  return "";
}

void handleCommand(String input) {
  input.trim();
  input.toUpperCase();
  if (input.length() == 0) return;

  if (input == "PING") {
    Serial.println("DEVICE:MOVE");
    return;
  }

  if (input == "MOVE PING") {
    lastKeepAlive = millis();
    return;
  }

  if (input == "MOVE STATUS") {
    printMoveStatus();
    return;
  }

  if (input == "MOVE AUTO") {
    if (currentSpeed <= 0) {
      Serial.println("ERR:ZERO_SPEED");
      return;
    }
    updateRangeSensor();
    if (!frontRangeFresh() || frontDistanceMm < AUTO_CLEAR_MM || clearRangeSamples < 3) {
      Serial.println("ERR:SENSOR_NOT_READY_OR_BLOCKED");
      return;
    }
    currentSpeed = constrain(currentSpeed, 1, AUTO_MAX_SPEED);
    autoMode = true;
    stopReason = "RUNNING";
    Serial.println("OK:AUTO");
    continuousBoth(AUTO_USES_MOVE_BACK, !AUTO_USES_MOVE_BACK);
    return;
  }

  if (input == "MOVE STOP" || input == "STOP" || input == "MOVE ESTOP") {
    queuedCommand = "";
    stopRequested = true;
    hardStopRequested = true;
    autoMode = false;
    stopReason = "MANUAL";
    motorRunning = false;
    disableAllDrivers();
    Serial.println("OK:STOP");
    return;
  }

  if (input.startsWith("MOVE SPEED ")) {
    currentSpeed = constrain(input.substring(11).toInt(), 0, 100);
    Serial.print("OK:SPEED ");
    Serial.println(currentSpeed);
    return;
  }

  if (input == "LEFT_FWD") {
    fixedSingle(RIGHT_STEP_PIN, RIGHT_DIR_PIN, RIGHT_EN_PIN, true, 1000, 700);
    Serial.println("OK:LEFT_FWD");
    return;
  }
  if (input == "LEFT_BACK") {
    fixedSingle(RIGHT_STEP_PIN, RIGHT_DIR_PIN, RIGHT_EN_PIN, false, 1000, 700);
    Serial.println("OK:LEFT_BACK");
    return;
  }
  if (input == "RIGHT_FWD") {
    fixedSingle(LEFT_STEP_PIN, LEFT_DIR_PIN, LEFT_EN_PIN, false, 1000, 700);
    Serial.println("OK:RIGHT_FWD");
    return;
  }
  if (input == "RIGHT_BACK") {
    fixedSingle(LEFT_STEP_PIN, LEFT_DIR_PIN, LEFT_EN_PIN, true, 1000, 700);
    Serial.println("OK:RIGHT_BACK");
    return;
  }
  if (input == "DEMO") {
    runDemo();
    return;
  }

  String direction = parseMoveDirection(input);
  if (direction.length() == 0) {
    Serial.println("ERR:UNKNOWN");
    return;
  }
  if (currentSpeed <= 0) {
    Serial.println("ERR:ZERO_SPEED");
    return;
  }

  stopRequested = false;
  hardStopRequested = false;
  stopReason = "RUNNING";
  lastKeepAlive = millis();

  if (direction == "FWD") {
    Serial.println("OK:MOVE_FWD");
    continuousBoth(false, true);
  } else if (direction == "BACK") {
    Serial.println("OK:MOVE_BACK");
    continuousBoth(true, false);
  } else if (direction == "LEFT") {
    Serial.println("OK:MOVE_LEFT");
    continuousSingle(RIGHT_STEP_PIN, RIGHT_DIR_PIN, RIGHT_EN_PIN, true);
  } else if (direction == "RIGHT") {
    Serial.println("OK:MOVE_RIGHT");
    continuousSingle(LEFT_STEP_PIN, LEFT_DIR_PIN, LEFT_EN_PIN, false);
  } else if (direction == "CW") {
    Serial.println("OK:MOVE_CW");
    continuousBoth(true, true);
  } else if (direction == "CCW") {
    Serial.println("OK:MOVE_CCW");
    continuousBoth(false, false);
  } else {
    Serial.println("ERR:UNKNOWN_DIR");
  }
}

void setup() {
  Serial.begin(115200);

  pinMode(LEFT_STEP_PIN, OUTPUT);
  pinMode(LEFT_DIR_PIN, OUTPUT);
  pinMode(LEFT_EN_PIN, OUTPUT);
  pinMode(RIGHT_STEP_PIN, OUTPUT);
  pinMode(RIGHT_DIR_PIN, OUTPUT);
  pinMode(RIGHT_EN_PIN, OUTPUT);
  pinMode(RANGE_TRIG_PIN, OUTPUT);
  digitalWrite(RANGE_TRIG_PIN, LOW);
  pinMode(RANGE_ECHO_PIN, INPUT);
  attachInterrupt(digitalPinToInterrupt(RANGE_ECHO_PIN), rangeEchoChanged, CHANGE);

  digitalWrite(LEFT_STEP_PIN, LOW);
  digitalWrite(LEFT_DIR_PIN, LOW);
  digitalWrite(RIGHT_STEP_PIN, LOW);
  digitalWrite(RIGHT_DIR_PIN, LOW);

  disableAllDrivers();
  Serial.println("DEVICE:MOVE");
  Serial.println("MOVE VERSION 5 READY TMC2209 HCSR04");
}

void loop() {
  updateRangeSensor();
  if (queuedCommand.length() > 0) {
    String next = queuedCommand;
    queuedCommand = "";
    handleCommand(next);
    return;
  }

  String command;
  if (!readSerialCommand(command)) return;
  command.trim();
  handleCommand(command);
}
