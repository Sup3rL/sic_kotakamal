/*
 * Kotak Amal Cerdas - controller (ESP32 DevKit V1) + LCD 16x2; Wi-Fi sends MPU features and reads money AI results
 *
 * Flow for every donation:
 *   1. IR sensor sees money falling in
 *   2. MOSFET turns the LED ON
 *   3. wait until nothing more falls in (QUIET_MS) and coins stop rolling (SETTLE_MS)
 *   4. pulse the trigger wire -> ESP32-CAM takes the photo
 *   5. wait CAPTURE_MS so the camera has grabbed the picture
 *   6. slot servo closes the top hole, tray servo tilts (money slides into the vault), then tray returns level and slot re-opens
 *   7. MOSFET turns the LED OFF
 *   8. VL53L0X measures how full the banknote storage is
 *   9. LCD shows "Terima kasih!" + the amount the AI read (from server.py GET /lcd)
 * Coins take their own path: the CH-926 acceptor recognises the coin, sends N pulses (COINS table) and the
 * coin drops straight into the coin storage. No photo, no tray. The amount goes to server.py (POST /coin)
 * and to the LCD. A second VL53L0X measures how full the coin storage is.
 * The LCD works without Wi-Fi too: then it shows the steps and "Terima kasih!" without an amount.
 * The MPU6050 is read the whole time (50 Hz) and summarised once per second. The Random Forest of
 * ai/mpu6050 runs ON this ESP32 (mpu_model.h, made by ai/mpu6050/ekspor_esp32.py), so the buzzer + LCD
 * react to the motion class (Normal / Diguncang / Diangkat / Terguling) even without Wi-Fi or server.
 * Each second the 10 features + the class go to server.py (POST /mpu/predict) for the dashboard and the
 * alarm notifications. The server reply carries a buzzer command from the dashboard's Panel Pengurus:
 * "stop" clears the current alarm (it rings again only if the box keeps moving), "mute" keeps the
 * buzzer silent while the dashboard has it switched off. The fullness (%) of both storages rides along
 * in the same POST.
 * All traffic to server.py runs in one background task over one connection that stays open: plain HTTP
 * to a laptop, or HTTPS to an online server (see wifi_setup.h). loop() never waits for the network. Type "f" to print those rows
 * as "[FEAT] {...}" and "r" for raw samples when recording the Stage 3 dataset.
 *
 * Board: "ESP32 Dev Module" (or "DOIT ESP32 DEVKIT V1"). NOT "AI Thinker ESP32-CAM".
 * Libraries (Library Manager): ESP32Servo, VL53L0X (by Pololu),
 *   LiquidCrystal I2C (by Frank de Brabander), WiFiManager (by tzapu). Wire, WiFi, HTTPClient are built in.
 *
 * Wiring:
 *   IR FC-51 OUT          -> GPIO 5    (VCC 3V3, GND)
 *   Buzzer SFM-27 (active)-> GPIO 4    (GPIO 4 gives 3.3V at most; full volume needs 12V through a transistor)
 *   Slot-cover servo      -> GPIO 13   (5V 3A rail, closes slot while tray lifts)
 *   MOSFET D4184 PWM/TRIG -> GPIO 18   (shared GND; LED power in on VIN+/VIN-, LED strip on OUT+/OUT-)
 *   Trigger to ESP32-CAM  -> GPIO 16 -> IO13 on the camera (plus a shared GND)
 *   Servo MG996R signal   -> GPIO 17   (servo power from the 5V 3A rail, NOT from the ESP32)
 *   MPU6050               -> SDA 19 / SCL 23 (3V3, GND). Its own I2C bus: with the LCD and both VL53L0X on
 *                           the same wires the bus was overloaded and the MPU stopped answering
 *   VL53L0X #1 banknotes  -> SDA 21 / SCL 22 (3V3, GND), XSHUT -> GPIO 26
 *   VL53L0X #2 coins      -> SDA 21 / SCL 22 (3V3, GND), XSHUT -> GPIO 25
 *                           (both XSHUT wires are required: both sensors start at address 0x29, so the
 *                           ESP32 wakes them one by one and gives each its own address)
 *   CH-926 COIN (pulse)   -> GPIO 27   (CH-926 switch on NO; power: its own 12V; its GND joined to the ESP32 GND)
 *   Mains detector        -> GPIO 34   (LM2596 #2 OUT+ 5V -> 10k -> GPIO 34 -> 10k -> 10k -> shared GND: 5V reads
 *                           as 3.3V. Never connect the 5V straight to the pin. The ESP32 itself runs from the UPS)
 *   LCD 16x2 + I2C backpack (PCF8574) -> SDA 21 / SCL 22 (with both VL53L0X), VCC 5V, GND
 *                           (address 0x27 or 0x3F is found automatically; turn the blue
 *                            potentiometer on the back if the screen is blank or shows only blocks)
 *
 * Serial Monitor 115200. Commands:
 *   s = self-check     c = run one full cycle now (as if money fell in)
 *   p = photo only     d = tilt the tray once        g = toggle slot servo (open/close)
 *   b = buzzer test    l = MOSFET/LED on/off          i = IR state
 *   v = both VL53 live on/off                        m = MPU live on/off
 *   f = [FEAT] rows (1/s, for scikit-learn)          r = [RAW] rows (50/s, for Edge Impulse)
 *   n = I2C wiring test: bus with both VL53 off, then only banknotes on, then only coins on
 *   k = coin test on/off: pulse details per coin + a tally; test coins are NOT sent to server.py
 *   t = LCD test (shows a fake "Rp10.000" thank-you screen)
 *   w = open the Wi-Fi setup page (or hold the BOOT button 3 s)      x = forget the saved Wi-Fi
 *   u = mains power state + measured 5V rail
 *   a number (e.g. 150) = move the tray servo there.
 * record.py turns f and r on by itself (close the Serial Monitor first). While f or r is on, LCD
 * polling and MPU inference are paused so dataset capture stays isolated from network work.
 */

#include <Wire.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <ESP32Servo.h>
#include <VL53L0X.h>
#include <LiquidCrystal_I2C.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <freertos/task.h>
#include <esp_system.h>

// ---------- Wi-Fi + AI server ----------
// Set from a phone (see wifi_setup.h); secrets.h only holds the first-boot values.
#define PORTAL_NAME   "KotakAmal-Utama"      // max 16 characters: also shown on the LCD
#define PORTAL_BUTTON 0                      // BOOT button on the DevKit: hold 3 s
#include "wifi_setup.h"
#include "mpu_model.h"                        // Random Forest of ai/mpu6050 (re-export after retraining)
// Enum types must be declared before Arduino generates function prototypes.
enum State { IDLE, COLLECTING, CAPTURING, CLOSING, DUMPING, RETURNING };
enum MpuAlarm { ALARM_NONE, ALARM_SHAKE, ALARM_LIFT, ALARM_TIP };
struct Coin { int pulses; long value; const char* name; };
struct CoinRec { int pulses; unsigned long wMin, wMax, gapMax; };   // one coin + its pulse timing (ms)
struct CoinEvent { uint32_t id; int pulses; long value; };
struct MpuFeatureRow {                       // one second of motion, sent to server.py by netTask()
  float f[MPU_N_FITUR];                      // same order as FEATURES in ai/mpu6050/train.py
  int8_t kelas;                              // index in MPU_KELAS, predicted on the ESP32
  float yakin;                               // confidence 0..1
};
const int VAULT_N = 3;                       // median of the last 3 readings
struct Vault {                               // one storage compartment with its own VL53L0X
  const char* name;
  uint8_t addr;                              // I2C address after vaultBegin()
  int xshut;                                 // GPIO on the sensor's XSHUT pin
  int emptyMm, fullMm;
  VL53L0X tof;
  bool ok = false;
  int lastMm = -1;                           // newest valid reading
  unsigned long lastMmAt = 0, lastPoll = 0;
  int buf[VAULT_N];
  int count = 0, pos = 0;
  int pct = -1;                              // -1 = not measured yet
  Vault(const char* n, uint8_t a, int x, int e, int f) : name(n), addr(a), xshut(x), emptyMm(e), fullMm(f) {}
};

// ---------- Pins ----------
const int PIN_BUZZER     = 4;
const int PIN_SLOT_SERVO = 13;
const int PIN_IR         = 5;
const int PIN_MOSFET     = 18;
const int PIN_TRIGGER    = 16;
const int PIN_SERVO      = 17;
const int PIN_COIN       = 27;               // CH-926 COIN (pulse) output
const int PIN_POWER      = 33;               // 5V rail of LM2596 #2 through a 10k / 20k divider (input-only pin)
const int PIN_SDA = 21, PIN_SCL = 22;        // I2C bus shared by both VL53L0X and the LCD (Wire)
const int PIN_MPU_SDA = 19, PIN_MPU_SCL = 23; // I2C bus of the MPU6050 alone (Wire1)
const int PIN_XSHUT_COIN = 25;               // XSHUT of the coin-storage VL53L0X
const int PIN_XSHUT_NOTE = 26;               // XSHUT of the banknote-storage VL53L0X

// The D4184 MOSFET module switches ON when its input is HIGH, so keep this false. Only if your LED is ON
// when it should be OFF (and the other way round), change this to true.
const bool MOSFET_ACTIVE_LOW = false;
// Set to true if your buzzer module turns ON when the pin is LOW.
const bool BUZZER_ACTIVE_LOW = false;

// ---------- Tuning ----------
const int TRAY_FLAT = 180;                  // calibrated on Uno's servo: tray level
const int TRAY_DUMP = 90;                   // calibrated: tray tipped (this servo turns the other way)
const int SLOT_OPEN  = 0;                   // calibrate: slot-cover servo open (accepting money)
const int SLOT_CLOSE = 14;                  // calibrate: slot-cover servo closed when tray lifts
const unsigned long QUIET_MS       = 1500;  // nothing fell past the IR for this long = donor is done
const unsigned long SETTLE_MS      = 400;   // extra time for a rolling coin to stop
const unsigned long MAX_COLLECT_MS = 8000;  // never wait longer than this before taking the photo
const unsigned long CAPTURE_MS     = 1000;  // time the camera needs after the trigger to grab the picture
const unsigned long SLOT_MOVE_MS   = 400;   // slot servo moves first, so both servos never start together
const unsigned long TRIGGER_MS     = 200;   // trigger pulse length (the camera polls the pin)
const unsigned long DUMP_HOLD_MS   = 1000;  // how long the tray stays tipped
const unsigned long RETURN_MS      = 700;   // time for the tray to get back level before the LED goes off
const int NOTE_EMPTY_MM = 230;              // calibrated: VL53L0X reading with an empty banknote storage
const int NOTE_FULL_MM  = 40;               // reading when the banknote storage is full
const int COIN_EMPTY_MM = 150;              // CALIBRATE (type v): reading with an empty coin storage
const int COIN_FULL_MM  = 40;               // CALIBRATE: reading when the coin storage is full

// Must match what the CH-926 was trained with (pulses per coin).
const Coin COINS[] = {
  { 1,  100,  "Rp100" },
  { 2,  200,  "Rp200" },
  { 5,  500,  "Rp500" },
  { 6,  500,  "Rp500 gold" },
  { 10, 1000, "Rp1.000" },
};
const bool COIN_ACTIVE_LOW = true;          // CH-926 switch on NO: line rests HIGH, each pulse pulls it LOW (NC = false)
const unsigned long COIN_PULSE_MIN_MS = 10; // shorter = electrical noise (servo), not a pulse
const unsigned long COIN_PULSE_MAX_MS = 250;// longer = wire fault or the CH-926 losing power
const unsigned long COIN_GAP_MS       = 300;// no new pulse for this long = that coin is complete
const unsigned long COIN_LCD_MS       = 5000;// coins within this time are added up on the LCD
const unsigned long COIN_TEST_IDLE_MS = 300000;// coin test (k) switches itself off after this long without a coin
const int POWER_LOST_MV = 3900;             // 5V rail below this = mains lost
const int POWER_OK_MV   = 4300;             // rail must rise above this to count as back (in between: no change)
const unsigned long POWER_LOST_MS  = 200;   // must stay low this long, so a servo dip is not a power cut
const unsigned long POWER_OK_MS    = 1000;  // must stay good this long before mains counts as back
const unsigned long POWER_READY_MS = 8000;  // then give the ESP32-CAM time to boot and join Wi-Fi
const float MPU_CONF_MIN = 0.65f;           // minimum AI confidence to trigger alarm
// The alarm looks at the last second of motion every FAST_CHECK_MS (the model still sees a full second,
// as in training), so the buzzer rings about half a second after the box starts moving.
const unsigned long FAST_CHECK_MS = 200;
const uint8_t MPU_CONFIRM_COUNT = 2;        // consecutive dangerous checks (0.4 s) before it rings
const uint8_t MPU_CLEAR_COUNT = 3;          // consecutive calm checks (0.6 s) before it goes quiet
const float TILT_ALARM_DEG = 25.0f;         // tilted this far from its normal position = alarm "Terguling" at once
const unsigned long TILT_HOLD_MS = 200;     // ...for at least this long (a knock does not count)
const float CALM_GYRO_DPS = 15.0f;          // last 0.4 s under this rotation and...
const float CALM_ACC_SD = 0.03f;            // ...this wobble (g) = the box is still, whatever the model says
const float SHAKE_GYRO_DPS = 80.0f;         // turning faster than this (a calm box stays under ~50) = "Diguncang" at once
const unsigned long ALARM_STALE_MS = 10000; // no motion reading this long (MPU lost, recording): alarm off
const unsigned long SERVER_STALE_MS = 15000;// no reply from server.py this long: dashboard "mute" no longer applies
// Online server (HTTPS, Vercel free plan: 1 million requests a month). Motion is sent every second only while
// the box is moving and MPU_SEND_AFTER_MS after; when calm, every MPU_SEND_CALM_MS (the dashboard still shows
// the box as connected). Local server.py over HTTP: every second, as before.
const unsigned long MPU_SEND_CALM_MS  = 5000;
const unsigned long MPU_SEND_AFTER_MS = 5000;
const unsigned long SERVER_STALE_HTTPS_MS = 30000;  // calm replies come every 5 s (+ a slow TLS request)
const unsigned long LCD_SYNC_MS = 10000, LCD_SYNC_HTTPS_MS = 30000;   // baseline of the AI result number

Servo tray, slotServo;
// Both sensors wake up at 0x29 and are moved to these addresses at boot.
Vault noteVault("uang", 0x30, PIN_XSHUT_NOTE, NOTE_EMPTY_MM, NOTE_FULL_MM);
Vault coinVault("koin", 0x31, PIN_XSHUT_COIN, COIN_EMPTY_MM, COIN_FULL_MM);
bool hasMpu = false;
bool vlLive = false, mpuLive = false, featSerial = false, rawSerial = false;
bool slotClosed = false;
bool powerLost = false;                     // mains gone: only the UPS side (ESP32, LCD, buzzer, MPU) is alive
bool powerSettling = false;                 // mains just came back: camera still booting
unsigned long powerBeepUntil = 0;
unsigned long servoBusyUntil = 0;
State state = IDLE;
bool waitResult = false;                     // waiting for the AI amount from server.py

// ---------- IR (interrupt, so a fast coin is never missed) ----------
volatile bool irHit = false;
volatile unsigned long irCount = 0;
void IRAM_ATTR onIr() { irHit = true; irCount++; }
bool takeIrHit() {
  noInterrupts(); bool h = irHit; irHit = false; interrupts();
  return h || digitalRead(PIN_IR) == LOW;
}

// ---------- CH-926 coin acceptor (interrupt) ----------
// Pulses are grouped per coin inside the interrupt, because loop() can stall for a second or so in an
// HTTP call: grouping there would merge two coins into one.
const uint8_t COIN_RING = 16;
volatile CoinRec coinRing[COIN_RING];
volatile uint8_t coinHead = 0, coinTail = 0;
volatile int coinPulses = 0;                 // pulses of the coin being received
volatile bool coinLow = false;               // inside a pulse right now
volatile unsigned long coinStart = 0, coinLastEnd = 0;
volatile unsigned long coinWMin = 0, coinWMax = 0, coinGapMax = 0;   // timing of the coin being received
volatile unsigned long coinShort = 0, coinLong = 0, coinBadWidth = 0; // ignored pulses, shown by the coin test
bool coinTest = false;                       // k: print details, send nothing to server.py

void IRAM_ATTR coinFlush() {
  uint8_t next = (coinHead + 1) % COIN_RING;
  if (next != coinTail) {
    coinRing[coinHead].pulses = coinPulses;
    coinRing[coinHead].wMin = coinWMin;
    coinRing[coinHead].wMax = coinWMax;
    coinRing[coinHead].gapMax = coinGapMax;
    coinHead = next;
  }
  coinPulses = 0;
}

void IRAM_ATTR onCoin() {
  unsigned long t = millis();
  bool active = (digitalRead(PIN_COIN) == LOW) == COIN_ACTIVE_LOW;
  if (active && !coinLow) {
    coinLow = true;
    coinStart = t;
  } else if (!active && coinLow) {
    coinLow = false;
    unsigned long width = t - coinStart;
    if (width < COIN_PULSE_MIN_MS) { coinShort = coinShort + 1; coinBadWidth = width; return; }
    if (width > COIN_PULSE_MAX_MS) { coinLong = coinLong + 1; coinBadWidth = width; return; }
    if (coinPulses > 0 && coinStart - coinLastEnd >= COIN_GAP_MS) coinFlush();   // previous coin was complete
    if (coinPulses == 0) {
      coinWMin = coinWMax = width;
      coinGapMax = 0;
    } else {
      if (width < coinWMin) coinWMin = width;
      if (width > coinWMax) coinWMax = width;
      if (coinStart - coinLastEnd > coinGapMax) coinGapMax = coinStart - coinLastEnd;
    }
    coinPulses = coinPulses + 1;
    coinLastEnd = t;
  }
}

bool takeCoin(CoinRec& c) {                  // next complete coin, or false if there is none
  bool got = false;
  noInterrupts();
  if (coinPulses > 0 && !coinLow && millis() - coinLastEnd >= COIN_GAP_MS) coinFlush();
  if (coinTail != coinHead) {
    c.pulses = coinRing[coinTail].pulses;
    c.wMin = coinRing[coinTail].wMin;
    c.wMax = coinRing[coinTail].wMax;
    c.gapMax = coinRing[coinTail].gapMax;
    coinTail = (coinTail + 1) % COIN_RING;
    got = true;
  }
  interrupts();
  return got;
}

// ---------- MOSFET ----------
bool mosfetOn = false;
void setMosfet(bool on) {
  mosfetOn = on;
  digitalWrite(PIN_MOSFET, (on ^ MOSFET_ACTIVE_LOW) ? HIGH : LOW);
  Serial.printf("[MOSFET] LED %s\n", on ? "ON" : "OFF");
}

// ---------- Slot-cover servo (PIN_SLOT_SERVO) ----------
void setSlotClosed(bool close) {
  slotClosed = close;
  int angle = close ? SLOT_CLOSE : SLOT_OPEN;
  slotServo.write(angle);
  Serial.printf("[SLOT]   %s (%d deg)\n", close ? "CLOSED" : "OPEN", angle);
}

// ---------- Buzzer & MPU AI alarm (PIN_BUZZER) ----------
portMUX_TYPE mpuMux = portMUX_INITIALIZER_UNLOCKED;
volatile MpuAlarm activeAlarm = ALARM_NONE;
volatile unsigned long lastMpuResponseMs = 0;
uint8_t alertStreak = 0, normalStreak = 0;
bool buzzerOn = false;
unsigned long buzzerTestUntil = 0;
volatile bool buzzerMuted = false;   // buzzer switched off on the dashboard (server reply "buzzer":"mute")
volatile unsigned long lastServerReplyMs = 0;   // last reply of server.py to an MPU row
volatile bool stopPending = false;   // dashboard said "stop": loop() resets the streaks

void setBuzzerRaw(bool on) {
  if (buzzerOn == on) return;
  buzzerOn = on;
  digitalWrite(PIN_BUZZER, (on ^ BUZZER_ACTIVE_LOW) ? HIGH : LOW);
}

const char* alarmName(MpuAlarm a) {
  switch (a) {
    case ALARM_SHAKE: return "Diguncang";
    case ALARM_LIFT:  return "Diangkat";
    case ALARM_TIP:   return "Terguling";
    default:          return "Normal";
  }
}

MpuAlarm getActiveAlarm() {
  portENTER_CRITICAL(&mpuMux);
  MpuAlarm a = activeAlarm;
  portEXIT_CRITICAL(&mpuMux);
  return a;
}

bool parseMpuResponse(const String& json, String& label, float& conf) {
  int kLabel = json.indexOf("\"label\"");
  if (kLabel < 0) return false;
  int colon = json.indexOf(':', kLabel + 7);
  int q1 = json.indexOf('"', colon + 1);
  int q2 = json.indexOf('"', q1 + 1);
  if (colon < 0 || q1 < 0 || q2 <= q1) return false;
  label = json.substring(q1 + 1, q2);

  conf = 0.0f;
  int kConf = json.indexOf("\"confidence\"");
  if (kConf >= 0) {
    int cColon = json.indexOf(':', kConf + 12);
    if (cColon >= 0) {
      int start = cColon + 1;
      while (start < (int)json.length() && json[start] == ' ') start++;
      int end = start;
      while (end < (int)json.length() && json[end] != ',' && json[end] != '}') end++;
      conf = json.substring(start, end).toFloat();
    }
  }
  return true;
}

// Reads "buzzer":"normal"|"mute"|"stop" from the server reply ("" if the field is missing).
String parseBuzzerCommand(const String& json) {
  int k = json.indexOf("\"buzzer\"");
  if (k < 0) return "";
  int colon = json.indexOf(':', k + 8);
  int q1 = json.indexOf('"', colon + 1);
  int q2 = json.indexOf('"', q1 + 1);
  if (colon < 0 || q1 < 0 || q2 <= q1) return "";
  return json.substring(q1 + 1, q2);
}

// Runs in the network task for every reply of server.py to an MPU row.
void applyBuzzerCommand(const String& cmd) {
  lastServerReplyMs = millis();
  if (cmd == "stop") {
    portENTER_CRITICAL(&mpuMux);
    activeAlarm = ALARM_NONE;   // silent at once
    portEXIT_CRITICAL(&mpuMux);
    stopPending = true;         // loop() resets the streaks: MPU_CONFIRM_COUNT new alerts before it rings again
    Serial.println("[BUZZER] alarm dihentikan dari dashboard");
  }
  bool mute = (cmd == "mute");
  if (mute != buzzerMuted) {
    buzzerMuted = mute;
    Serial.printf("[BUZZER] %s dari dashboard\n", mute ? "dimatikan" : "dinyalakan kembali");
  }
}

bool alarmJustStarted = false;              // set when the alarm goes on: that moment is sent to the server at once

// Runs in loop() every FAST_CHECK_MS with the ESP32's own verdict (mpuPredict, or the tilt check).
void updateMpuAlarmFromPrediction(const String& label, float conf, bool sure) {
  MpuAlarm mapped = ALARM_NONE;
  if (label == "Diguncang") mapped = ALARM_SHAKE;
  else if (label == "Diangkat") mapped = ALARM_LIFT;
  else if (label == "Terguling") mapped = ALARM_TIP;

  bool stop = stopPending;      // "stop" from the dashboard since the last window
  if (stop) {
    stopPending = false;
    alertStreak = 0;
    normalStreak = 0;
  }
  MpuAlarm nextAlarm = stop ? ALARM_NONE : getActiveAlarm();
  if (mapped == ALARM_NONE) {
    alertStreak = 0;
    if (normalStreak < 255) normalStreak++;
    if (normalStreak >= MPU_CLEAR_COUNT) nextAlarm = ALARM_NONE;
  } else if (conf >= MPU_CONF_MIN) {
    normalStreak = 0;
    if (alertStreak < 255) alertStreak++;
    if (sure && alertStreak < MPU_CONFIRM_COUNT) alertStreak = MPU_CONFIRM_COUNT;   // already held: ring now
    if (alertStreak >= MPU_CONFIRM_COUNT) nextAlarm = mapped;
  }

  unsigned long nowMs = millis();
  portENTER_CRITICAL(&mpuMux);
  lastMpuResponseMs = nowMs;
  bool started = activeAlarm == ALARM_NONE && nextAlarm != ALARM_NONE;
  if (nextAlarm != activeAlarm) {
    activeAlarm = nextAlarm;
  }
  portEXIT_CRITICAL(&mpuMux);
  if (started) alarmJustStarted = true;
}

void buzzerTick() {
  unsigned long nowMs = millis();
  if (nowMs < buzzerTestUntil) {
    setBuzzerRaw(true);
    return;
  }

  portENTER_CRITICAL(&mpuMux);
  bool stale = nowMs - lastMpuResponseMs > ALARM_STALE_MS;
  if (activeAlarm != ALARM_NONE && stale) {
    activeAlarm = ALARM_NONE;
  }
  if (nowMs - lastServerReplyMs > (serverIsHttps() ? SERVER_STALE_HTTPS_MS : SERVER_STALE_MS)) buzzerMuted = false;   // no server -> no dashboard control; never stay muted offline
  MpuAlarm a = activeAlarm;
  bool muted = buzzerMuted;
  portEXIT_CRITICAL(&mpuMux);

  if (muted) {                      // switched off on the dashboard: alarm still tracked (LCD), buzzer silent
    setBuzzerRaw(false);
    return;
  }

  if (a == ALARM_NONE && nowMs < powerBeepUntil) {   // mains just lost: three short beeps
    setBuzzerRaw((powerBeepUntil - nowMs) % 400 > 200);
    return;
  }

  switch (a) {
    case ALARM_SHAKE: setBuzzerRaw((nowMs % 280) < 200); break;  // beep cepat
    case ALARM_LIFT:  setBuzzerRaw((nowMs % 900) < 700); break;  // beep tegas berulang
    case ALARM_TIP:   setBuzzerRaw(true); break;                 // bunyi terus
    default:          setBuzzerRaw(false); break;
  }
}

// ---------- Camera trigger (one-way wire: the ESP32 cannot see whether the photo worked) ----------
void triggerCamera() {
  digitalWrite(PIN_TRIGGER, HIGH); delay(TRIGGER_MS); digitalWrite(PIN_TRIGGER, LOW);
  Serial.printf("[CAMERA] trigger sent on GPIO %d -> the camera takes a photo now "
                "(check the server.py window on the laptop)\n", PIN_TRIGGER);
}

// ---------- I2C helpers ----------
bool i2cPresentOn(TwoWire& bus, uint8_t addr) { bus.beginTransmission(addr); return bus.endTransmission() == 0; }
bool i2cPresent(uint8_t addr) { return i2cPresentOn(Wire, addr); }   // VL53L0X + LCD bus

// Restart the bus. A supply dip can leave a sensor halfway through a byte, holding SDA LOW; up to nine
// clock pulses let it finish. Returns false if a line is still held LOW.
bool i2cBusReset(TwoWire& bus, int sda, int scl) {
  bus.end();
  pinMode(sda, INPUT_PULLUP);
  digitalWrite(scl, HIGH);
  pinMode(scl, OUTPUT_OPEN_DRAIN | PULLUP);
  delayMicroseconds(10);
  for (int i = 0; i < 9 && digitalRead(sda) == LOW; i++) {
    digitalWrite(scl, LOW);  delayMicroseconds(10);
    digitalWrite(scl, HIGH); delayMicroseconds(10);
  }
  pinMode(scl, INPUT_PULLUP);
  delayMicroseconds(10);
  bool free = digitalRead(sda) == HIGH && digitalRead(scl) == HIGH;
  bus.begin(sda, scl);
  return free;
}

// ---------- VL53L0X x2 (banknote storage + coin storage) ----------
// The sensors run in continuous mode (a new reading every VL_PERIOD_MS). vaultTick() only picks up a
// reading when one is ready, so it never blocks the loop (MPU 50 Hz sampling stays smooth).
const int VL_PERIOD_MS = 100;

void vaultOff(const Vault& v) { pinMode(v.xshut, OUTPUT); digitalWrite(v.xshut, LOW); }
void vaultOn(const Vault& v)  { pinMode(v.xshut, INPUT); delay(20); }   // the sensor board pulls XSHUT high

// Call with this sensor off and no other sensor at 0x29.
bool vaultStart(Vault& v) {
  v.ok = false;
  v.lastMm = -1;
  v.tof = VL53L0X();                                     // library object back to 0x29
  vaultOn(v);
  v.tof.setTimeout(500);
  if (!v.tof.init()) { vaultOff(v); return false; }      // keep a failed sensor off the bus
  v.tof.setAddress(v.addr);
  v.tof.setTimeout(150);
  v.tof.startContinuous(VL_PERIOD_MS);
  int mm = v.tof.readRangeContinuousMillimeters();       // wait for the first reading (~0.1 s)
  if (!v.tof.timeoutOccurred() && mm < 2000) { v.lastMm = mm; v.lastMmAt = millis(); }
  return v.ok = true;
}

// Switch both sensors off (this also resets their address to 0x29), then wake them one at a time and
// give each its own address. Works the same after a power-up, a reset button press or a new upload.
void vaultBegin() {
  vaultOff(noteVault);
  vaultOff(coinVault);
  delay(20);
  vaultStart(noteVault);
  vaultStart(coinVault);
}

// Serial command n. A healthy idle bus has SDA and SCL both HIGH; a line that stays LOW is held down by
// a short, a swapped wire, or a module without power (it drags the bus down through its own chip).
bool i2cTestStep(const char* what) {
  Wire.end();
  pinMode(PIN_SDA, INPUT); pinMode(PIN_SCL, INPUT);
  delay(5);
  bool sda = digitalRead(PIN_SDA), scl = digitalRead(PIN_SCL);
  Wire.begin(PIN_SDA, PIN_SCL);
  Serial.printf("[I2C]    %s: SDA %s, SCL %s", what, sda ? "HIGH" : "LOW (STUCK)", scl ? "HIGH" : "LOW (STUCK)");
  if (sda && scl) {                          // scanning a stuck bus only gives slow timeouts
    Serial.print(", found:");
    for (uint8_t a = 0x08; a < 0x78; a++) if (i2cPresent(a)) Serial.printf(" 0x%02X", a);
  }
  Serial.println();
  return sda && scl;
}

void i2cTest() {
  Wire1.end();
  pinMode(PIN_MPU_SDA, INPUT); pinMode(PIN_MPU_SCL, INPUT);
  delay(5);
  bool mpuSda = digitalRead(PIN_MPU_SDA), mpuScl = digitalRead(PIN_MPU_SCL);
  Wire1.begin(PIN_MPU_SDA, PIN_MPU_SCL);
  Serial.printf("[I2C]    MPU bus (SDA %d, SCL %d): SDA %s, SCL %s, MPU 0x68 %s\n", PIN_MPU_SDA, PIN_MPU_SCL,
                mpuSda ? "HIGH" : "LOW (STUCK)", mpuScl ? "HIGH" : "LOW (STUCK)",
                mpuSda && mpuScl && i2cPresentOn(Wire1, 0x68) ? "found" : "NOT FOUND");
  vaultOff(noteVault);
  vaultOff(coinVault);
  delay(20);
  bool offOk = i2cTestStep("both VL53 OFF ");
  vaultOn(noteVault);
  bool noteOk = i2cTestStep("only VL uang ON");
  vaultOff(noteVault);
  vaultOn(coinVault);
  bool coinOk = i2cTestStep("only VL koin ON");
  Serial.println("[I2C]    expected: 0x27/0x3F LCD always; 0x29 only in the two steps with a VL53 ON");
  if (!offOk) Serial.println("[I2C]    bus stuck even with both VL53 off: check every VIN, GND, and SDA/SCL wire");
  else {
    if (!noteOk) Serial.println("[I2C]    bus stuck only when VL uang is on: that sensor board is probably faulty");
    if (!coinOk) Serial.println("[I2C]    bus stuck only when VL koin is on: that sensor board is probably faulty");
  }
  vaultBegin();                              // back to 0x30 (uang) and 0x31 (koin)
}

int readVaultMm(const Vault& v) {            // newest reading, or -1 if none in the last second
  if (!v.ok || v.lastMm < 0 || millis() - v.lastMmAt > 1000) return -1;
  return v.lastMm;
}

// Median of the last 3 readings (0.3 s): kills one odd spike (falling money) without adding lag.
int vaultMedianMm(Vault& v, int mm) {
  v.buf[v.pos] = mm; v.pos = (v.pos + 1) % VAULT_N;
  if (v.count < VAULT_N) v.count++;
  int s[VAULT_N];
  for (int i = 0; i < v.count; i++) s[i] = v.buf[i];
  for (int i = 1; i < v.count; i++) { int x = s[i], j = i - 1; while (j >= 0 && s[j] > x) { s[j + 1] = s[j]; j--; } s[j + 1] = x; }
  return s[v.count / 2];
}
int mmToPct(const Vault& v, int mm) { return constrain(map(mm, v.emptyMm, v.fullMm, 0, 100), 0, 100); }

void vaultTick(Vault& v) {
  if (!v.ok || millis() - v.lastPoll < 20) return;
  v.lastPoll = millis();
  if ((v.tof.readReg(VL53L0X::RESULT_INTERRUPT_STATUS) & 0x07) == 0) return;   // no new reading yet
  int mm = v.tof.readRangeContinuousMillimeters();                           // ready: returns at once
  if (v.tof.timeoutOccurred() || mm >= 2000) return;                         // 8190 = nothing in range
  v.lastMm = mm; v.lastMmAt = millis();
  int med = vaultMedianMm(v, mm);
  if (state == IDLE) v.pct = mmToPct(v, med);   // while the tray tilts, falling money fools the sensor
}

void reportVault(Vault& v) {
  int mm = readVaultMm(v);
  if (mm < 0) { Serial.printf("[VL53]   %s: no reading\n", v.name); return; }
  v.pct = mmToPct(v, mm);
  Serial.printf("[VL53]   %s: %d mm -> %d%% full%s\n", v.name, mm, v.pct, v.pct >= 90 ? "  <- WARNING: empty it" : "");
}

// ---------- MPU6050 (raw registers, no library needed) ----------
const uint8_t MPU = 0x68;
bool mpuBegin() {
  Wire1.beginTransmission(MPU); Wire1.write(0x6B); Wire1.write(0);   // wake up
  if (Wire1.endTransmission() != 0) return false;
  Wire1.beginTransmission(MPU); Wire1.write(0x1C); Wire1.write(0x08); Wire1.endTransmission();  // accel +-4 g
  Wire1.beginTransmission(MPU); Wire1.write(0x1B); Wire1.write(0x08); Wire1.endTransmission();  // gyro +-500 deg/s
  return true;
}
bool mpuRead(float& ax, float& ay, float& az, float& gx, float& gy, float& gz) {
  Wire1.beginTransmission(MPU); Wire1.write(0x3B);
  if (Wire1.endTransmission(false) != 0) return false;
  if (Wire1.requestFrom(MPU, (uint8_t)14) != 14) return false;
  int16_t r[7];
  for (int i = 0; i < 7; i++) r[i] = (Wire1.read() << 8) | Wire1.read();
  if (r[0] == 0 && r[1] == 0 && r[2] == 0) return false;        // asleep: it lost power and reset itself
  ax = r[0] / 8192.0; ay = r[1] / 8192.0; az = r[2] / 8192.0;   // g
  gx = r[4] / 65.5;   gy = r[5] / 65.5;   gz = r[6] / 65.5;     // deg/s
  return true;
}

// 50 Hz samples summarised into one row per second (same 10 features as FEATURES in ai/mpu6050/train.py)
struct Window {
  int n = 0;
  float sum[3] = {0, 0, 0}, sq[3] = {0, 0, 0};
  float accMax = 0, accMin = 99, gyroMax = 0, gyroSum = 0;
} win;
unsigned long lastSample = 0, lastWindow = 0;
int mpuFails = 0;                           // failed reads in a row

QueueHandle_t mpuFeatureQueue = nullptr;

// Hands one second of motion to the network task (dashboard + notifications on server.py).
void queueMpuFeatures(const float f[MPU_N_FITUR], int kelas, float yakin) {
  if (!mpuFeatureQueue || WiFi.status() != WL_CONNECTED) return;
  static unsigned long lastSent = 0, lastMoving = 0;
  unsigned long nowMs = millis();
  bool moving = strcmp(MPU_KELAS[kelas], "Normal") != 0;
  if (moving) lastMoving = nowMs;
  bool recent = lastMoving && nowMs - lastMoving <= MPU_SEND_AFTER_MS;
  if (serverIsHttps() && !moving && !recent && lastSent && nowMs - lastSent < MPU_SEND_CALM_MS) return;
  lastSent = nowMs;
  MpuFeatureRow row;
  for (int i = 0; i < MPU_N_FITUR; i++) row.f[i] = f[i];
  row.kelas = (int8_t)kelas;
  row.yakin = yakin;
  if (xQueueSend(mpuFeatureQueue, &row, 0) != pdTRUE) {
    // Keep the newest one-second window if a slow/unavailable server fills the tiny queue.
    MpuFeatureRow discarded;
    xQueueReceive(mpuFeatureQueue, &discarded, 0);
    xQueueSend(mpuFeatureQueue, &row, 0);
  }
}

// The last second of samples, for the alarm check every FAST_CHECK_MS.
const int RING_N = 50;
struct MotionSample { float a[3], mag, g; };
MotionSample ring[RING_N];
int ringHead = 0, ringCount = 0;
unsigned long lastFastCheck = 0;

// The model learned the box standing the way it stood while recording (data_bersih/Normal.csv).
// If the MPU now sits a few degrees differently, every reading is turned by the same amount so the
// model sees the box as in training (4 degrees off already dropped its "Normal" confidence from 95% to 67%).
const float TRAIN_UP[3] = {-0.0912f, 0.0619f, 0.9939f};   // mean_x/y/z of Normal, normalised
float alignR[3][3] = {{1, 0, 0}, {0, 1, 0}, {0, 0, 1}};

void setAlignment(const float up[3]) {      // rotation that turns up[] onto TRAIN_UP (Rodrigues)
  const float* t = TRAIN_UP;
  float v[3] = {up[1] * t[2] - up[2] * t[1], up[2] * t[0] - up[0] * t[2], up[0] * t[1] - up[1] * t[0]};
  float c = up[0] * t[0] + up[1] * t[1] + up[2] * t[2];
  float k = 1.0f / (1.0f + max(c, -0.99f));
  float vx[3][3] = {{0, -v[2], v[1]}, {v[2], 0, -v[0]}, {-v[1], v[0], 0}};
  for (int i = 0; i < 3; i++)
    for (int j = 0; j < 3; j++) {
      float sq = 0;
      for (int m = 0; m < 3; m++) sq += vx[i][m] * vx[m][j];
      alignR[i][j] = (i == j ? 1.0f : 0.0f) + vx[i][j] + sq * k;
    }
}

// The 10 features (same as FEATURES in ai/mpu6050/train.py) of the newest n samples in the ring.
// aligned = turned to the training position (for the model); raw for the tilt check.
void ringFeatures(int n, float f[MPU_N_FITUR], bool aligned) {
  float sum[3] = {0, 0, 0}, sq[3] = {0, 0, 0}, accMax = 0, accMin = 99, gyroMax = 0, gyroSum = 0;
  for (int k = 0; k < n; k++) {
    const MotionSample& m = ring[(ringHead - 1 - k + RING_N) % RING_N];
    float a[3] = {m.a[0], m.a[1], m.a[2]};
    if (aligned)
      for (int i = 0; i < 3; i++) a[i] = alignR[i][0] * m.a[0] + alignR[i][1] * m.a[1] + alignR[i][2] * m.a[2];
    for (int i = 0; i < 3; i++) { sum[i] += a[i]; sq[i] += a[i] * a[i]; }
    accMax = max(accMax, m.mag); accMin = min(accMin, m.mag);
    gyroMax = max(gyroMax, m.g); gyroSum += m.g;
  }
  for (int i = 0; i < 3; i++) {
    f[i] = sum[i] / n;
    f[3 + i] = sqrtf(max(0.0f, sq[i] / n - f[i] * f[i]));
  }
  f[6] = accMax; f[7] = accMin; f[8] = gyroMax; f[9] = gyroSum / n;
}

// Tilt from the box's normal position (learned while it stands still, so the way the MPU is mounted
// does not matter). A box that is tipped and held still is "Normal" to the model, but not to this check.
float tiltRef[3] = {0, 0, 1};
bool tiltRefOk = false;
unsigned long tiltSince = 0;
bool tilted = false;                         // tilted past TILT_ALARM_DEG since tiltSince
float tiltNow = 0;                           // degrees, for the "m" line

float tiltCheck(const float f[MPU_N_FITUR]) {
  float setengah[MPU_N_FITUR], cur[3];
  ringFeatures(min(ringCount, 10), setengah, false);   // last 0.2 s (TILT_HOLD_MS keeps a knock from counting)
  for (int i = 0; i < 3; i++) cur[i] = setengah[i];
  float len = sqrtf(cur[0] * cur[0] + cur[1] * cur[1] + cur[2] * cur[2]);
  if (len < 0.3f) return tiltNow;            // free fall / bad reading
  for (int i = 0; i < 3; i++) cur[i] /= len;
  bool calm = f[3] < 0.04f && f[4] < 0.04f && f[5] < 0.04f && f[8] < 20.0f;
  if (!tiltRefOk && calm) {
    for (int i = 0; i < 3; i++) tiltRef[i] = cur[i];
    tiltRefOk = true;
    setAlignment(tiltRef);
    Serial.println("[MPU]    normal position learned");
  }
  if (!tiltRefOk) return 0;
  float dot = constrain(cur[0] * tiltRef[0] + cur[1] * tiltRef[1] + cur[2] * tiltRef[2], -1.0f, 1.0f);
  float deg = acosf(dot) * 57.3f;
  if (calm && deg < 3.0f && getActiveAlarm() == ALARM_NONE) {   // follow tiny drift only, never a real tilt
    float r[3], l = 0;
    for (int i = 0; i < 3; i++) { r[i] = tiltRef[i] * 0.95f + cur[i] * 0.05f; l += r[i] * r[i]; }
    l = sqrtf(l);
    for (int i = 0; i < 3; i++) tiltRef[i] = r[i] / l;
    setAlignment(tiltRef);
  }
  return deg;
}

int kelasIndex(const char* nama) {
  for (int i = 0; i < MPU_N_KELAS; i++) if (strcmp(MPU_KELAS[i], nama) == 0) return i;
  return -1;
}

void queueMpuFeatures(const float f[MPU_N_FITUR], int kelas, float yakin);

// Every FAST_CHECK_MS: model on the last second + tilt check -> alarm. Runs in loop(), no network.
void fastMotionCheck() {
  unsigned long nowMs = millis();
  if (!hasMpu || nowMs - lastFastCheck < FAST_CHECK_MS || ringCount < 40) return;
  lastFastCheck = nowMs;
  if (nowMs < servoBusyUntil || featSerial || rawSerial) { tilted = false; return; }   // own servo / recording
  float f[MPU_N_FITUR], raw[MPU_N_FITUR];
  ringFeatures(ringCount, raw, false);
  tiltNow = tiltCheck(raw);
  ringFeatures(ringCount, f, true);
  float yakin = 0;
  int kelas = mpuPredict(f, &yakin);         // the Random Forest (about 1 ms)
  const char* label = MPU_KELAS[kelas];
  bool sure = false;
  float fast[MPU_N_FITUR], still[MPU_N_FITUR];
  ringFeatures(10, fast, false);                    // the last 0.2 s
  ringFeatures(20, still, false);                   // the last 0.4 s
  if (strcmp(label, "Normal") == 0 && fast[8] >= SHAKE_GYRO_DPS) { label = "Diguncang"; yakin = 1.0f; }
  if (tiltNow >= TILT_ALARM_DEG) {
    if (!tilted) { tilted = true; tiltSince = nowMs; }
    if (nowMs - tiltSince >= TILT_HOLD_MS) { label = "Terguling"; yakin = 1.0f; sure = true; }
  } else {
    tilted = false;
    // Upright and still now: the model's 1 s window may still hold the movement that just ended,
    // so it would ring (or keep ringing) after the box is already back. Trust the last 0.4 s.
    if (still[8] < CALM_GYRO_DPS && still[3] < CALM_ACC_SD && still[4] < CALM_ACC_SD && still[5] < CALM_ACC_SD) {
      label = "Normal";
    }
  }
  updateMpuAlarmFromPrediction(label, yakin, sure);
  if (alarmJustStarted) {                    // tell the server (dashboard, phones) right away
    alarmJustStarted = false;
    int k = kelasIndex(label);
    if (k >= 0) queueMpuFeatures(f, k, yakin);
  }
}

void sampleMotion() {
  if (!hasMpu || millis() - lastSample < 20) return;
  lastSample = millis();
  float ax, ay, az, gx, gy, gz;
  if (!mpuRead(ax, ay, az, gx, gy, gz)) { mpuFails++; return; }   // i2cWatch() restarts it
  mpuFails = 0;
  float a[3] = {ax, ay, az};
  for (int i = 0; i < 3; i++) { win.sum[i] += a[i]; win.sq[i] += a[i] * a[i]; }
  float mag = sqrtf(ax * ax + ay * ay + az * az);
  float g = sqrtf(gx * gx + gy * gy + gz * gz);
  win.accMax = max(win.accMax, mag); win.accMin = min(win.accMin, mag);
  win.gyroMax = max(win.gyroMax, g); win.gyroSum += g;
  win.n++;
  MotionSample& m = ring[ringHead];
  m.a[0] = ax; m.a[1] = ay; m.a[2] = az; m.mag = mag; m.g = g;
  ringHead = (ringHead + 1) % RING_N;
  if (ringCount < RING_N) ringCount++;
  // Raw 50 Hz samples for Edge Impulse (record.py saves them to data/raw/). Type "r" to toggle.
  if (rawSerial) {
    Serial.printf("[RAW] %lu,%.4f,%.4f,%.4f,%.2f,%.2f,%.2f,%d\n", lastSample, ax, ay, az, gx, gy, gz,
                  millis() < servoBusyUntil ? 1 : 0);
  }
}

void motionWindow() {
  if (!hasMpu || millis() - lastWindow < 1000 || win.n < 10) return;
  lastWindow = millis();
  const char* ax[3] = {"x", "y", "z"};
  float mean[3], sd[3];
  for (int i = 0; i < 3; i++) {
    mean[i] = win.sum[i] / win.n;
    sd[i] = sqrtf(max(0.0f, win.sq[i] / win.n - mean[i] * mean[i]));
  }
  bool servo = millis() < servoBusyUntil;   // our own servo shook the box: not real data
  int kelas = -1;
  float yakin = 0;
  if (!servo && !featSerial && !rawSerial) {
    float f[MPU_N_FITUR] = {mean[0], mean[1], mean[2], sd[0], sd[1], sd[2],
                            win.accMax, win.accMin, win.gyroMax, win.gyroSum / win.n};
    if (tiltRefOk && ringCount == RING_N) ringFeatures(RING_N, f, true);   // same second, turned like in training
    kelas = mpuPredict(f, &yakin);          // the Random Forest, on this ESP32 (about 1 ms)
    // The alarm itself is decided every FAST_CHECK_MS (fastMotionCheck). This once-per-second row goes to
    // the dashboard; while the alarm is on it carries the alarm, so the dashboard shows what the buzzer does.
    int kirim = kelas;
    float yakinKirim = yakin;
    MpuAlarm a = getActiveAlarm();
    if (a != ALARM_NONE && kelasIndex(alarmName(a)) >= 0) {
      kirim = kelasIndex(alarmName(a));
      if (kirim != kelas) yakinKirim = 1.0f;
    }
    queueMpuFeatures(f, kirim, yakinKirim);
  }
  if (featSerial) {
    Serial.printf("[FEAT] {\"mean_x\":%.5f,\"mean_y\":%.5f,\"mean_z\":%.5f,\"std_x\":%.5f,\"std_y\":%.5f,\"std_z\":%.5f,"
                  "\"acc_max\":%.5f,\"acc_min\":%.5f,\"gyro_max\":%.3f,\"gyro_mean\":%.3f,\"servo\":%s}\n",
                  mean[0], mean[1], mean[2], sd[0], sd[1], sd[2], win.accMax, win.accMin,
                  win.gyroMax, win.gyroSum / win.n, servo ? "true" : "false");
  }
  if (mpuLive) {
    float len = sqrtf(mean[0] * mean[0] + mean[1] * mean[1] + mean[2] * mean[2]);
    float tilt = acosf(constrain(mean[2] / max(len, 0.01f), -1.0f, 1.0f)) * 57.3f;
    Serial.printf("[MPU]    tilt %.0f deg (%.0f from normal), shake (acc max) %.2f g, rotation max %.0f deg/s%s"
                  " | AI: %s %.0f%% | alarm: %s\n",
                  tilt, tiltNow, win.accMax, win.gyroMax, servo ? " (servo moving)" : "",
                  kelas < 0 ? "-" : MPU_KELAS[kelas], yakin * 100, alarmName(getActiveAlarm()));
  }
  win = Window();
}

// ---------- LCD 16x2 (I2C) ----------
LiquidCrystal_I2C* lcd = nullptr;           // created in lcdBegin() once the I2C address is known
uint8_t lcdAddr = 0;
String lcdLine[2];
unsigned long lcdHoldUntil = 0;             // a message stays at least until then before the idle screen

String rupiah(long v) {                     // 150000 -> "Rp150.000"
  String s = String(v), out;
  int n = s.length();
  for (int i = 0; i < n; i++) {
    out += s[i];
    if (i < n - 1 && (n - i - 1) % 3 == 0) out += '.';
  }
  return "Rp" + out;
}

String lcdCenter(String t) {
  if (t.length() > 16) t = t.substring(0, 16);
  String pad;
  for (unsigned i = 0; i < (16 - t.length()) / 2; i++) pad += ' ';
  return pad + t;
}

void lcdPrint(int row, String text) {
  if (!lcd) return;
  if (text.length() > 16) text = text.substring(0, 16);
  if (text == lcdLine[row]) return;         // unchanged: don't rewrite (no flicker, no I2C traffic)
  lcdLine[row] = text;
  while (text.length() < 16) text += ' ';   // overwrite leftovers of the previous text
  lcd->setCursor(0, row);
  lcd->print(text);
}

void lcdShow(const String& l1, const String& l2, unsigned long holdMs) {
  lcdPrint(0, lcdCenter(l1));
  lcdPrint(1, lcdCenter(l2));
  lcdHoldUntil = millis() + holdMs;
}

void lcdBegin() {
  const uint8_t addrs[] = {0x27, 0x3F};     // the two usual PCF8574 / PCF8574A backpack addresses
  for (uint8_t a : addrs) if (i2cPresent(a)) { lcdAddr = a; break; }
  if (!lcdAddr) return;
  lcd = new LiquidCrystal_I2C(lcdAddr, 16, 2);
  lcd->init();
  lcd->backlight();
  lcdShow("Kotak Amal", "Cerdas", 1500);
}

// Put the LCD back in 4-bit mode and redraw: a supply dip leaves it blank or showing garbage.
// Much faster than lcd->init(), which waits more than a second.
unsigned long lcdRefreshAt = 0;             // 0 = nothing planned
void lcdRefresh() {
  lcdRefreshAt = 0;
  if (!lcd) return;
  lcd->command(0x33); delay(5);             // 0x33 0x33 0x32 works from any state the LCD may be in
  lcd->command(0x33); delay(1);
  lcd->command(0x32); delay(1);
  lcd->command(0x28);                       // 4-bit, 2 lines
  lcd->command(0x0C);                       // display on, no cursor
  lcd->command(0x06);                       // write left to right
  lcd->command(0x01); delay(2);             // clear
  lcd->backlight();
  for (int row = 0; row < 2; row++) {
    String text = lcdLine[row];
    lcdLine[row] = "";
    lcdPrint(row, text);
  }
}

// ---------- I2C recovery ----------
// A supply dip (UPS switching over) can reset the sensors or jam the bus while the ESP32 keeps running.
// Without this the box would send no motion data until somebody restarts it.
const int MPU_FAIL_MAX = 10;                       // this many failed reads in a row = sensor lost
const unsigned long MPU_RETRY_MS    = 3000;
const unsigned long VAULT_CHECK_MS  = 5000;        // are the VL53L0X still at their own address?
const unsigned long VAULT_RETRY_MS  = 30000;       // a sensor that stays missing: try again this often

// Call when a sensor is lost, BEFORE restarting anything: says why it went missing.
void i2cDiagnose() {
  bool sda = digitalRead(PIN_SDA), scl = digitalRead(PIN_SCL);
  bool mpuSda = digitalRead(PIN_MPU_SDA), mpuScl = digitalRead(PIN_MPU_SCL);
  Serial.printf("[I2C]    MPU bus: SDA %s, SCL %s | VL53+LCD bus: SDA %s, SCL %s | servo %s, buzzer %s, mains %s\n", mpuSda ? "HIGH" : "LOW", mpuScl ? "HIGH" : "LOW",
                sda ? "HIGH" : "LOW", scl ? "HIGH" : "LOW",
                millis() < servoBusyUntil ? "moving" : "still", buzzerOn ? "ON" : "off", powerLost ? "LOST" : "ok");
  if (!sda || !scl || !mpuSda || !mpuScl) {
    Serial.println("[I2C]    cause: bus held LOW (short, half-loose wire, or a module without power)");
    return;
  }
  bool mpuHere = i2cPresentOn(Wire1, MPU), mpuReset = false;
  if (mpuHere) {
    Wire1.beginTransmission(MPU); Wire1.write(0x6B);
    if (Wire1.endTransmission(false) == 0 && Wire1.requestFrom(MPU, (uint8_t)1) == 1) mpuReset = Wire1.read() & 0x40;
  }
  bool vlReset = i2cPresent(0x29);                 // back at the power-up address
  Serial.printf("[I2C]    MPU %s, VL uang %s, VL koin %s, LCD %s%s\n",
                !mpuHere ? "no answer" : mpuReset ? "was RESET" : "answers",
                i2cPresent(noteVault.addr) ? "answers" : "no answer", i2cPresent(coinVault.addr) ? "answers" : "no answer",
                lcdAddr && i2cPresent(lcdAddr) ? "answers" : "no answer", vlReset ? ", a VL53 was RESET (0x29)" : "");
  if (mpuReset || vlReset) Serial.println("[I2C]    cause: the sensor lost its 3V3/GND for a moment (supply dip or loose power wire)");
  else Serial.println("[I2C]    cause: no reset seen. A sensor with no answer = loose SDA/SCL/power wire; all answer = noise on the bus");
}

void i2cWatch() {
  static unsigned long lastMpuTry = 0, lastVaultCheck = 0, lastVaultTry = 0;
  unsigned long nowMs = millis();

  if (hasMpu && mpuFails >= MPU_FAIL_MAX) {
    hasMpu = false;
    lastMpuTry = nowMs - MPU_RETRY_MS;             // first attempt right away
    Serial.println("[MPU]    LOST (supply dip or loose wire?), restarting it");
    i2cDiagnose();
  }
  if (state != IDLE) return;                       // never delay a donation

  if (!hasMpu && nowMs - lastMpuTry >= MPU_RETRY_MS) {
    lastMpuTry = nowMs;
    bool busFree = i2cBusReset(Wire1, PIN_MPU_SDA, PIN_MPU_SCL);
    if (busFree && mpuBegin()) {
      hasMpu = true;
      mpuFails = 0;
      win = Window();                              // no half-old window
      ringCount = 0;
      lastWindow = lastSample = millis();
      lcdRefreshAt = millis() | 1;                 // the LCD shares the supply: redraw it too
      Serial.println("[MPU]    working again");
    }
  }

  if (featSerial || rawSerial || waitResult || nowMs - lastVaultCheck < VAULT_CHECK_MS) return;
  lastVaultCheck = nowMs;
  bool lost = false;
  for (Vault* v : {&noteVault, &coinVault}) {
    if (!v->ok || i2cPresent(v->addr) || i2cPresent(v->addr)) continue;   // ask twice: one miss is noise
    v->ok = false;
    lost = true;
    Serial.printf("[VL53]   %s: LOST, restarting it\n", v->name);
  }
  if (lost) i2cDiagnose();
  if ((noteVault.ok && coinVault.ok) || (!lost && nowMs - lastVaultTry < VAULT_RETRY_MS)) return;
  lastVaultTry = nowMs;
  if (!i2cBusReset(Wire, PIN_SDA, PIN_SCL)) return;
  // Only the failed ones: both off first, because each wakes up at 0x29.
  for (Vault* v : {&noteVault, &coinVault}) if (!v->ok) vaultOff(*v);
  delay(20);
  for (Vault* v : {&noteVault, &coinVault})
    if (!v->ok && vaultStart(*v)) Serial.printf("[VL53]   %s: working again\n", v->name);
}

void showThanks(const String& status, long total) {
  if (status == "ok" && total > 0) {        // AI is sure: show the amount
    lcdShow("Terima kasih!", rupiah(total), 6000);
    Serial.printf("[LCD]    Terima kasih! %s\n", rupiah(total).c_str());
  } else {                                  // "ragu"/"kosong"/no server: never show a wrong number
    lcdShow("Terima kasih!", "Semoga berkah", 4000);
    Serial.printf("[LCD]    Terima kasih! (no amount: %s)\n", status.length() ? status.c_str() : "no AI result");
  }
}

// ---------- Wi-Fi + AI result (server.py GET /lcd -> "seq;status;total;..."; the 4th field is not used here) ----------
// Camera upload + AI; after this just say thank you. An online server (HTTPS) needs longer: each
// board opens an encrypted connection and the free server may be slower than a laptop.
unsigned long resultTimeoutMs() { return serverIsHttps() ? 30000 : 15000; }
long lastSeq = -1;
unsigned long resultDeadline = 0, nextPoll = 0, nextSync = 0;
unsigned long cycleStartedAt = 0;             // start of the current donation (see serverTick)


// ---------- Coins: LCD + POST /coin ----------
// A coin stays in the queue until server.py confirms it, so coins inserted while Wi-Fi or the server is
// down are sent later (they are lost only if the ESP32 restarts first). The id lets the server ignore a
// repeat when it got the coin but its reply was lost.
QueueHandle_t coinQueue = nullptr;
uint32_t bootId = 0;


void coinBegin() {
  pinMode(PIN_COIN, INPUT_PULLUP);           // NO and NC alike: the CH-926 output only pulls to GND
  bootId = esp_random();
  coinQueue = xQueueCreate(64, sizeof(CoinEvent));   // sent by netTask()
  if (!coinQueue) Serial.println("[COIN]   gagal membuat antrean koin");
  attachInterrupt(digitalPinToInterrupt(PIN_COIN), onCoin, CHANGE);
}

// ---------- Network: one background task, one connection that stays open ----------
// Every request to server.py goes through netTask(), one after the other: the LCD result first (a donor
// is looking at the screen), then coins (money must never be lost), then the newest MPU row.
// They share ONE connection that stays open between requests. For HTTPS (online server) opening a
// connection costs the ESP32 1-3 s and about 40 KB of RAM, so it is done once and reused; a broken
// connection is simply opened again on the next request. loop() never waits for the network, so a
// slow server can not pause the 50 Hz MPU sampling, the servos or the LCD.
WiFiClient netPlain;                          // http://  (laptop)
WiFiClientSecure netTls;                      // https:// (online server)
HTTPClient netHttp;
bool netTlsReady = false;

void netClose() {
  netPlain.stop();
  netTls.stop();
}

// One request to server.py. body empty = GET. Returns the HTTP code (negative = no connection).
// server.py on a laptop (HTTP) closes the connection after every answer, so it is opened fresh each time;
// reusing it would make every second request fail (HTTP -1 / -5). The online server (HTTPS) keeps it open,
// which saves a slow handshake; if it closed an idle connection meanwhile, the request is sent once more.
int netRequestOnce(bool tls, const char* path, const String& body, String& reply) {
  WiFiClient& client = tls ? (WiFiClient&)netTls : netPlain;
  netHttp.setReuse(tls);
  netHttp.setConnectTimeout(tls ? 8000 : 1500);
  netHttp.setTimeout(tls ? 8000 : 2500);
  reply = "";
  if (!netHttp.begin(client, String(serverUrl) + path)) return -1;
  int code;
  if (body.length()) {
    netHttp.addHeader("Content-Type", "application/json");
    code = netHttp.POST(body);
  } else {
    code = netHttp.GET();
  }
  if (code > 0) reply = netHttp.getString();   // always read it all, so the connection can be reused
  netHttp.end();                               // keeps the connection open when reuse is on and allowed
  if (code <= 0) client.stop();                // broken: the next request opens a new one
  return code;
}

int netRequest(const char* path, const String& body, String& reply) {
  bool tls = serverIsHttps();
  if (tls && !netTlsReady) { serverTlsSetup(netTls); netTlsReady = true; }
  bool reused = tls && netTls.connected();
  int code = netRequestOnce(tls, path, body, reply);
  if (code <= 0 && reused) code = netRequestOnce(tls, path, body, reply);   // stale kept-open connection
  return code;
}

// LCD result (GET /lcd -> "seq;status;total;..."; the 4th field is not used here). loop() asks with
// lcdAsk() and picks the answer up with lcdTake(); it never waits.
portMUX_TYPE netMux = portMUX_INITIALIZER_UNLOCKED;
volatile bool lcdWanted = false, lcdDone = false;
unsigned long lcdAskedAt = 0;
struct LcdReply { bool ok; long seq, total; char status[12]; unsigned long askedAt; } lcdReply;

void lcdAsk() {                                // ignored while the previous question is still open
  portENTER_CRITICAL(&netMux);
  if (!lcdWanted && !lcdDone) {
    lcdWanted = true;
    lcdAskedAt = millis();
  }
  portEXIT_CRITICAL(&netMux);
}

bool lcdTake(bool& ok, long& seq, String& status, long& total, unsigned long& askedAt) {
  LcdReply r;
  portENTER_CRITICAL(&netMux);
  bool done = lcdDone;
  if (done) { r = lcdReply; lcdDone = false; }
  portEXIT_CRITICAL(&netMux);
  if (!done) return false;
  ok = r.ok; seq = r.seq; total = r.total; askedAt = r.askedAt;
  status = r.status;
  return true;
}

void lcdAnswer(bool ok, long seq, const String& status, long total) {   // netTask()
  LcdReply r = {ok, seq, total, "", 0};
  strlcpy(r.status, status.c_str(), sizeof(r.status));
  portENTER_CRITICAL(&netMux);
  r.askedAt = lcdAskedAt;
  lcdReply = r;
  lcdWanted = false;
  lcdDone = true;
  portEXIT_CRITICAL(&netMux);
}

void netFetchLcd() {
  String b;
  long seq = 0, total = 0;
  String status;
  bool ok = false;
  if (netRequest("/lcd", "", b) == 200) {
    int a = b.indexOf(';'), c = b.indexOf(';', a + 1), d = b.indexOf(';', c + 1);
    if (a > 0 && c > a && d > c) {
      seq = b.substring(0, a).toInt();
      status = b.substring(a + 1, c);
      total = b.substring(c + 1, d).toInt();
      ok = true;
    }
  }
  lcdAnswer(ok, seq, status, total);
}

// A coin stays in coinQueue until server.py confirms it (see coinBegin). Returns false if it must wait.
bool netSendCoin(const CoinEvent& e) {
  String body = "{\"id\":\"" + String(bootId, HEX) + "-" + String(e.id)
              + "\",\"pulsa\":" + String(e.pulses) + ",\"nominal\":" + String(e.value) + "}";
  String reply;
  int code = netRequest("/coin", body, reply);
  if (code == 200 || code == 400) {          // 400 = the server will never accept it: don't block the rest
    Serial.printf("[COIN]   #%lu %s\n", (unsigned long)e.id, code == 200 ? "saved by server.py" : "REJECTED by server.py");
    return true;
  }
  Serial.printf("[COIN]   #%lu not sent (HTTP %d), trying again\n", (unsigned long)e.id, code);
  return false;
}

void netSendMpu(const MpuFeatureRow& row) {
  static int lastCode = 200;
  static const char* const NAMA[MPU_N_FITUR] = {"mean_x", "mean_y", "mean_z", "std_x", "std_y", "std_z",
                                                "acc_max", "acc_min", "gyro_max", "gyro_mean"};
  String body = "{";
  for (int i = 0; i < MPU_N_FITUR; i++)
    body += "\"" + String(NAMA[i]) + "\":" + String(row.f[i], i >= 8 ? 3 : 5) + ",";
  body += "\"label\":\"" + String(MPU_KELAS[row.kelas]) + "\",\"confidence\":" + String(row.yakin, 3)
        + ",\"isi_brankas\":" + String(noteVault.pct)   // -1 = not measured yet
        + ",\"isi_koin\":" + String(coinVault.pct) + "}";
  String reply;
  int code = netRequest("/mpu/predict", body, reply);
  if (code == 200) applyBuzzerCommand(parseBuzzerCommand(reply));
  if (code != lastCode) {                      // only changes: no line every second
    if (code == 200) Serial.println("[NET]    server.py answers again");
    else Serial.printf("[NET]    server.py: HTTP %d on /mpu/predict (%s)%s\n", code, serverUrl,
                       code < 0 ? ", no connection: server address right? type w" : "");
    lastCode = code;
  }
}

void netTask(void* parameter) {
  String lastServer;
  unsigned long coinRetryAt = 0;
  for (;;) {
    bool online = WiFi.status() == WL_CONNECTED && serverUrl[0];
    if (!online) {
      netClose();
      if (lcdWanted) lcdAnswer(false, 0, "", 0);   // answer at once, so loop() is not left waiting
      vTaskDelay(pdMS_TO_TICKS(500));
      continue;
    }
    if (lastServer != serverUrl) {             // address changed on the phone page: new connection
      netClose();
      lastServer = serverUrl;
      Serial.printf("[NET]    server %s (%s)\n", serverUrl, serverIsHttps() ? "HTTPS" : "HTTP, same Wi-Fi");
    }
    if (lcdWanted) { netFetchLcd(); continue; }
    CoinEvent e;
    if ((long)(millis() - coinRetryAt) >= 0 && xQueuePeek(coinQueue, &e, 0) == pdTRUE) {
      if (netSendCoin(e)) xQueueReceive(coinQueue, &e, 0);
      else coinRetryAt = millis() + 3000;
      continue;
    }
    MpuFeatureRow row;                         // waits up to 100 ms, so this loop never spins
    if (xQueueReceive(mpuFeatureQueue, &row, pdMS_TO_TICKS(100)) == pdTRUE) netSendMpu(row);
  }
}

// After coinBegin() (needs coinQueue).
void netBegin() {
  mpuFeatureQueue = xQueueCreate(2, sizeof(MpuFeatureRow));
  // 16 KB stack: an HTTPS handshake needs more than plain HTTP
  // Core 0 (with the Wi-Fi stack): an HTTPS handshake takes the CPU for a moment, and loop() on core 1 (motion
  // sampling, AI, buzzer) must never wait for it.
  if (!mpuFeatureQueue || !coinQueue || xTaskCreatePinnedToCore(netTask, "net", 16384, nullptr, 1, nullptr, 0) != pdPASS) {
    Serial.println("[NET]    gagal menjalankan tugas jaringan: dashboard tidak menerima data (alarm tetap jalan)");
    if (mpuFeatureQueue) vQueueDelete(mpuFeatureQueue);
    mpuFeatureQueue = nullptr;
  }
}

// ---------- Coin test (k) ----------
const int COIN_KINDS = sizeof(COINS) / sizeof(COINS[0]);
unsigned long testCount[COIN_KINDS], testUnknown = 0, testLastCoin = 0;
unsigned long testShort = 0, testLong = 0;   // ignored-pulse counters when the test started

void coinTestStart() {
  for (unsigned long& n : testCount) n = 0;
  testUnknown = 0;
  testShort = coinShort; testLong = coinLong;
  testLastCoin = millis();
  coinTest = true;
  Serial.println("\n[COINTEST] ON: insert coins one by one. Nothing is sent to server.py. Type k to stop");
  for (const Coin& c : COINS) Serial.printf("[COINTEST]   expected: %2d pulses = %s\n", c.pulses, c.name);
  Serial.printf("[COINTEST] line on GPIO %d is %s\n", PIN_COIN,
                (digitalRead(PIN_COIN) == LOW) == COIN_ACTIVE_LOW ? "ACTIVE" : "idle (OK)");
}

void coinTestStop() {
  coinTest = false;
  unsigned long coins = testUnknown;
  long total = 0;
  Serial.println("[COINTEST] ===== RESULT: compare with what you inserted =====");
  for (int i = 0; i < COIN_KINDS; i++) {
    coins += testCount[i];
    total += (long)testCount[i] * COINS[i].value;
    Serial.printf("[COINTEST]   %-10s x %lu\n", COINS[i].name, testCount[i]);
  }
  Serial.printf("[COINTEST]   %-10s x %lu\n", "UNKNOWN", testUnknown);
  Serial.printf("[COINTEST]   %lu coins, Rp%ld, ignored pulses: %lu too short, %lu too long\n",
                coins, total, coinShort - testShort, coinLong - testLong);
  if (coins == 0) Serial.println("[COINTEST]   no coin seen: check the CH-926 12V, shared GND and COIN wire");
  Serial.println("[COINTEST] OFF: coins count as donations again");
}

void coinTestCoin(const CoinRec& c, const Coin* hit) {
  testLastCoin = millis();
  if (hit) testCount[hit - COINS]++; else testUnknown++;
  unsigned long coins = testUnknown;
  long total = 0;
  for (int i = 0; i < COIN_KINDS; i++) { coins += testCount[i]; total += (long)testCount[i] * COINS[i].value; }
  if (hit) Serial.printf("\n>>> COIN ACCEPTED: %s   (coin no. %lu, total so far Rp%ld)\n", hit->name, coins, total);
  else Serial.printf("\n>>> COIN UNKNOWN: %d pulses is not in COINS   (coin no. %lu, total so far Rp%ld)\n", c.pulses, coins, total);
  Serial.printf("    %d pulses, width %lu-%lu ms (allowed %lu-%lu), longest gap %lu ms (limit %lu)\n",
                c.pulses, c.wMin, c.wMax, COIN_PULSE_MIN_MS, COIN_PULSE_MAX_MS, c.gapMax, COIN_GAP_MS);
  if (state == IDLE && !waitResult) lcdShow("TES KOIN", hit ? hit->name : "Tidak dikenal", COIN_LCD_MS);
}

// Reports what the coin counter ignores: noise pulses and a line that stays active.
void coinTestTick() {
  static unsigned long seenShort = 0, seenLong = 0, lastPrint = 0, activeSince = 0;
  static bool stuckShown = false;
  if (!coinTest) {
    seenShort = coinShort; seenLong = coinLong;
    activeSince = 0; stuckShown = false;
    return;
  }
  unsigned long nowMs = millis();
  if ((coinShort != seenShort || coinLong != seenLong) && nowMs - lastPrint >= 500) {
    lastPrint = nowMs;
    unsigned long s = coinShort, l = coinLong;
    Serial.printf("[COINTEST] ignored %lu too-short and %lu too-long pulse(s), last one %lu ms\n",
                  s - seenShort, l - seenLong, coinBadWidth);
    seenShort = s; seenLong = l;
  }
  if ((digitalRead(PIN_COIN) == LOW) != COIN_ACTIVE_LOW) {
    if (stuckShown) Serial.println("[COINTEST] line is idle again (OK)");
    activeSince = 0; stuckShown = false;
  } else if (activeSince == 0) {
    activeSince = nowMs;
  } else if (!stuckShown && nowMs - activeSince >= 1000) {
    stuckShown = true;
    Serial.printf("[COINTEST] line STUCK ACTIVE: set the CH-926 switch to %s, check its 12V, shared GND and COIN wire\n",
                  COIN_ACTIVE_LOW ? "NO" : "NC");
  }
  if (nowMs - testLastCoin >= COIN_TEST_IDLE_MS) {
    Serial.println("[COINTEST] no coin for a while, stopping by itself");
    coinTestStop();
  }
}

void coinTick() {
  static uint32_t coinId = 0;
  static long shown = 0;                     // running total on the LCD
  static unsigned long shownUntil = 0;
  coinTestTick();
  CoinRec rec;
  if (!takeCoin(rec)) return;
  int n = rec.pulses;
  const Coin* hit = nullptr;
  for (const Coin& c : COINS) if (c.pulses == n) hit = &c;
  if (coinTest) { coinTestCoin(rec, hit); return; }
  if (hit) Serial.printf("[COIN]   %d pulses -> %s\n", n, hit->name);
  else Serial.printf("[COIN]   %d pulses -> UNKNOWN, not added to the total (see COINS)\n", n);

  CoinEvent e = {++coinId, n, hit ? hit->value : 0};     // value 0: server.py only notes it in the log
  if (!coinQueue || xQueueSend(coinQueue, &e, 0) != pdTRUE) Serial.println("[COIN]   queue full: coin NOT recorded");

  if ((long)(millis() - shownUntil) >= 0) shown = 0;
  shown += e.value;
  shownUntil = millis() + COIN_LCD_MS;
  if (state == IDLE && !waitResult)          // a banknote is being processed: leave its messages alone
    lcdShow("Terima kasih!", shown > 0 ? rupiah(shown) : String("Semoga berkah"), COIN_LCD_MS);
}

// ---------- Donation flow ----------
unsigned long stateAt = 0, lastActivity = 0;
void setState(State s) { state = s; stateAt = millis(); }

void startCycle(const char* why) {
  Serial.printf("[IR]     %s (IR passes so far: %lu)\n", why, irCount);
  setMosfet(true);                          // step 2: LED on
  lcdShow("Uang terdeteksi", "Mohon tunggu...", 0);
  lastActivity = millis();
  cycleStartedAt = millis();
  setState(COLLECTING);
}

// Closes the slot cover first; donationFlow() tilts the tray SLOT_MOVE_MS later.
void beginDump() {
  servoBusyUntil = millis() + SLOT_MOVE_MS + DUMP_HOLD_MS + RETURN_MS + 800;
  setSlotClosed(true);
  setState(CLOSING);
}

// ---------- Mains power detector (PIN_POWER) ----------
// Without mains the camera, LED, IR and both servos are dead, so donations pause until it is back.
int railMv() { return analogReadMilliVolts(PIN_POWER) * 3 / 2; }   // undo the 10k / 20k divider

void powerBegin() {
  powerLost = railMv() < POWER_LOST_MV;
}

void powerTick() {
  static unsigned long lastRead = 0, changeSince = 0, backAt = 0;
  static State cutDuring = IDLE;            // step that the power cut interrupted
  unsigned long nowMs = millis();
  if (nowMs - lastRead < 20) return;
  lastRead = nowMs;

  int mv = railMv();
  bool changing = powerLost ? mv > POWER_OK_MV : mv < POWER_LOST_MV;
  if (!changing) changeSince = 0;
  else if (changeSince == 0) changeSince = nowMs;
  else if (nowMs - changeSince >= (powerLost ? POWER_OK_MS : POWER_LOST_MS)) {
    changeSince = 0;
    powerLost = !powerLost;
    lcdRefreshAt = (nowMs + 1000) | 1;      // the switch-over may have garbled the LCD
    if (powerLost) {
      Serial.printf("[POWER]  MAINS LOST (rail %d mV): running on the battery, donations paused\n", mv);
      powerSettling = false;
      powerBeepUntil = nowMs + 1200;
      waitResult = false;                   // the camera is off: no result will come
      if (state != IDLE) {
        cutDuring = state;
        tray.write(TRAY_FLAT);              // where the servos go when their power returns
        setSlotClosed(false);
        setState(IDLE);
      }
      setMosfet(false);
      lcdShow("LISTRIK PUTUS", "Mode baterai", 0);
    } else {
      Serial.printf("[POWER]  mains is back (rail %d mV), waiting for the camera\n", mv);
      powerSettling = true;
      backAt = nowMs;
      servoBusyUntil = nowMs + 1500;        // the servos may jump when power returns
      lcdShow("Listrik kembali", "Mohon tunggu...", 0);
    }
  }

  if (powerSettling && nowMs - backAt >= POWER_READY_MS) {
    powerSettling = false;
    takeIrHit();                            // the IR sensor switching off/on is not money
    Serial.println("[POWER]  ready for donations again");
    State cut = cutDuring;
    cutDuring = IDLE;
    if (state != IDLE) return;
    // Money can still lie on the tray. Not photographed yet: redo the cycle. Otherwise only empty
    // the tray, so the same money is never counted twice.
    if (cut == COLLECTING) startCycle("continuing after the power cut");
    else if (cut != IDLE) beginDump();
  }
}

void donationFlow() {
  unsigned long dt = millis() - stateAt;
  switch (state) {
    case IDLE:
      if (powerLost || powerSettling) { takeIrHit(); break; }  // IR has no power: its signal means nothing
      if (millis() < servoBusyUntil) { takeIrHit(); break; }   // our own servo can trip the IR: not money
      if (takeIrHit() && dt > 500) startCycle("money detected");
      break;

    case COLLECTING:                        // step 3: wait until the donor is done
      if (takeIrHit()) lastActivity = millis();
      if (millis() - lastActivity >= QUIET_MS + SETTLE_MS || dt >= MAX_COLLECT_MS) {
        triggerCamera();                    // step 4: photo
        lcdShow("Menghitung...", "Mohon tunggu", 0);
        waitResult = WiFi.status() == WL_CONNECTED;   // step 9 waits for the AI only with Wi-Fi
        resultDeadline = millis() + resultTimeoutMs();
        setState(CAPTURING);
      }
      break;

    case CAPTURING:                         // step 5: give the camera time to grab the picture
      if (dt >= CAPTURE_MS) {
        beginDump();                        // step 6: close the slot, then tilt the tray
      }
      break;

    case CLOSING:                           // slot cover has moved: now tilt the tray
      if (dt >= SLOT_MOVE_MS) {
        Serial.printf("[SERVO]  tilting tray to %d deg\n", TRAY_DUMP);
        tray.write(TRAY_DUMP);
        setState(DUMPING);
      }
      break;

    case DUMPING:
      if (dt >= DUMP_HOLD_MS) {
        tray.write(TRAY_FLAT);
        Serial.printf("[SERVO]  tray back to %d deg (level)\n", TRAY_FLAT);
        setState(RETURNING);
      }
      break;

    case RETURNING:
      if (dt >= RETURN_MS) {
        setSlotClosed(false);               // re-open top slot once tray is level
        servoBusyUntil = millis() + 800;
        setMosfet(false);                    // step 7: LED off
        reportVault(noteVault);             // step 8: how full is the banknote storage
        takeIrHit();                        // ignore anything the tilt/slot itself caused
        if (!waitResult) showThanks("", 0); // no Wi-Fi: thank the donor right away
        Serial.println("---- ready for the next donation ----");
        setState(IDLE);
      }
      break;
  }
}

// Step 9: once the tray is back (IDLE), ask the server for the AI result. The network task fetches it
// (lcdAsk / lcdTake), so this never waits. The IR still counts by interrupt meanwhile.
void serverTick() {
  static bool wasConnected = false;
  bool conn = WiFi.status() == WL_CONNECTED;
  if (conn != wasConnected) {
    wasConnected = conn;
    nextSync = 0;
  }
  if (state != IDLE) return;

  // Recording a dataset (record.py turned f/r on): no LCD polling, so capture stays isolated.
  bool recording = featSerial || rawSerial;

  bool ok = false;
  long seq = 0, total = 0;
  String st;
  unsigned long askedAt = 0;
  bool got = lcdTake(ok, seq, st, total, askedAt) && ok;
  // An answer to a question asked before this donation started may already carry its result: if it
  // became the baseline, the new result would look old. Ask again instead.
  if (got && (long)(askedAt - cycleStartedAt) < 0) got = false;

  if (waitResult) {
    if (!recording && millis() >= nextPoll) {
      nextPoll = millis() + 700;
      lcdAsk();
    }
    if (got && seq != lastSeq) {
      bool known = lastSeq >= 0;            // without a baseline we can't tell old from new
      lastSeq = seq;
      if (known) {
        waitResult = false;
        Serial.printf("[AI]     status=%s total=%s\n", st.c_str(), rupiah(total).c_str());
        showThanks(st, total);
        return;
      }
    }
    if (millis() >= resultDeadline) {
      waitResult = false;
      Serial.println("[AI]     no result from server.py in time (is it running? server address right? type w)");
      showThanks("", 0);
    }
    return;
  }
  if (got) lastSeq = seq;                   // baseline, to tell new results from old
  if (conn && !recording && millis() >= nextSync) {   // every 10 s (30 s to an online server)
    nextSync = millis() + (serverIsHttps() ? LCD_SYNC_HTTPS_MS : LCD_SYNC_MS);
    lcdAsk();
  }
}

// Idle screen: welcome text; warns on alarm or full vault.
void lcdTick() {
  if (lcdRefreshAt && (long)(millis() - lcdRefreshAt) >= 0 && state == IDLE) lcdRefresh();
  if (!lcd || state != IDLE || waitResult || millis() < lcdHoldUntil) return;
  MpuAlarm alarm = getActiveAlarm();
  if (alarm != ALARM_NONE) { lcdShow("PERINGATAN!", "Kotak " + String(alarmName(alarm)), 0); return; }
  if (powerLost) { lcdShow("LISTRIK PUTUS", "Mode baterai", 0); return; }
  if (powerSettling) { lcdShow("Listrik kembali", "Mohon tunggu...", 0); return; }
  if (coinTest) { lcdShow("TES KOIN", "Masukkan koin", 0); return; }
  if (noteVault.pct >= 90) { lcdShow("KOTAK PENUH", "Hubungi pengurus", 0); return; }
  if (coinVault.pct >= 90) { lcdShow("KOIN PENUH", "Hubungi pengurus", 0); return; }
  if (portalNeedsAttention()) { lcdShow("Atur WiFi di HP", PORTAL_NAME, 0); return; }
  lcdShow("Kotak Amal", "Silakan berinfaq", 0);
}

// ---------- Self-check ----------
void reportPower() {                         // near 5V the ADC tops out, so "4700+" is a normal reading
  Serial.printf("[POWER]  pin %d, 5V rail about %d mV: %s\n", PIN_POWER, railMv(),
                powerLost ? "MAINS LOST, on battery  <- if the adapter is on, check the 10k divider and shared GND" : "mains OK");
}

void selfCheck(bool atBoot) {
  Serial.println("\n========== SELF-CHECK ==========");
  hasMpu = mpuBegin();                       // always wake it: it sleeps (reads 0) after losing power
  mpuFails = 0;
  Serial.printf("[MPU]    %s\n", hasMpu ? "OK (I2C 0x68)" : "MISSING: check SDA 19 / SCL 23 / 3V3 / GND");
  for (Vault* v : {&noteVault, &coinVault}) if (v->ok && !i2cPresent(v->addr)) v->ok = false;
  if (atBoot || !noteVault.ok || !coinVault.ok) vaultBegin();
  if (noteVault.ok) reportVault(noteVault);
  else Serial.printf("[VL53]   uang: MISSING. Check SDA 21 / SCL 22 / VIN / GND and XSHUT -> GPIO %d, then type n\n",
                     PIN_XSHUT_NOTE);
  if (coinVault.ok) reportVault(coinVault);
  else Serial.printf("[VL53]   koin: MISSING. Check SDA 21 / SCL 22 / VIN / GND and XSHUT -> GPIO %d, then type n\n",
                     PIN_XSHUT_COIN);
  Serial.printf("[COIN]   pin %d reads %s, coins waiting to be sent: %u\n", PIN_COIN,
                (digitalRead(PIN_COIN) == LOW) == COIN_ACTIVE_LOW
                  ? "ACTIVE  <- WARNING: should be idle. Check the CH-926 NO/NC switch (see COIN_ACTIVE_LOW), 12V, GND and wire" : "idle (OK)",
                coinQueue ? (unsigned)uxQueueMessagesWaiting(coinQueue) : 0u);
  reportPower();
  bool blocked = digitalRead(PIN_IR) == LOW;
  Serial.printf("[IR]     pin %d reads %s, passes counted: %lu%s\n", PIN_IR, blocked ? "BLOCKED" : "clear", irCount,
                blocked ? "  <- WARNING: blocked with nothing in the funnel? turn the IR potentiometer" : "");
  Serial.printf("[MOSFET] pin %d, LED is %s (active %s). Type l to test\n", PIN_MOSFET, mosfetOn ? "ON" : "OFF",
                MOSFET_ACTIVE_LOW ? "LOW" : "HIGH");
  Serial.printf("[BUZZER] pin %d, active %s, alarm = %s. Type b to test\n", PIN_BUZZER,
                BUZZER_ACTIVE_LOW ? "LOW" : "HIGH", alarmName(getActiveAlarm()));
  Serial.printf("[SERVO]  pin %d, level = %d deg, tilt = %d deg. Type d to test\n", PIN_SERVO, TRAY_FLAT, TRAY_DUMP);
  Serial.printf("[SLOT]   pin %d, open = %d deg, close = %d deg (%s). Type g to toggle\n", PIN_SLOT_SERVO,
                SLOT_OPEN, SLOT_CLOSE, slotClosed ? "CLOSED" : "OPEN");
  Serial.printf("[CAMERA] trigger pin %d -> CAM IO13. Type p, then look at the camera's Serial Monitor\n", PIN_TRIGGER);
  if (lcd) Serial.printf("[LCD]    OK (I2C 0x%02X). Type t to test\n", lcdAddr);
  else Serial.println("[LCD]    MISSING: nothing at I2C 0x27/0x3F. Check SDA 21 / SCL 22 / 5V / GND");
  if (portalActive()) Serial.printf("[WIFI]   setup page open: join \"%s\", then http://192.168.4.1\n", PORTAL_NAME);
  else if (WiFi.status() == WL_CONNECTED)
    Serial.printf("[WIFI]   OK, IP %s, server %s, last seq %ld\n", WiFi.localIP().toString().c_str(), serverUrl, lastSeq);
  else Serial.printf("[WIFI]   not connected yet (2.4 GHz only). Type w to set it from a phone\n");
  Serial.println("Commands: s n c p d g b l i u v m k f r t w x, or a number = tray servo angle");
  Serial.println("================================");
}

// ---------- Serial commands ----------
void serialCommands() {
  if (!Serial.available()) return;
  char c = Serial.peek();
  if (isDigit(c)) {                         // e.g. 150 -> move servo, to find TRAY_FLAT / TRAY_DUMP
    int a = constrain((int)Serial.parseInt(), 0, 180);
    tray.write(a);
    Serial.printf("[SERVO]  -> %d deg\n", a);
    return;
  }
  c = Serial.read();
  bool idle = state == IDLE;
  if (c == 's') selfCheck(false);
  if (c == 'n' && idle) i2cTest();
  if (c == 'c' && idle) startCycle("manual cycle (c)");
  if (c == 'p') triggerCamera();
  if (c == 'd' && idle) {                   // tilt the tray once (slot closes while tilting)
    beginDump();
  }
  if (c == 'g' && idle) {
    servoBusyUntil = millis() + 800;
    setSlotClosed(!slotClosed);
  }
  if (c == 'b') {
    buzzerTestUntil = millis() + 1000;
    Serial.println("[BUZZER] test beep (1000 ms)");
  }
  if (c == 'l' && idle) setMosfet(!mosfetOn);
  if (c == 'i') Serial.printf("[IR]     now %s, passes counted: %lu\n", digitalRead(PIN_IR) == LOW ? "BLOCKED" : "clear", irCount);
  if (c == 'u') reportPower();
  if (c == 'v') { vlLive = !vlLive; Serial.printf("[VL53]   live %s\n", vlLive ? "ON" : "OFF"); }
  if (c == 'm') { mpuLive = !mpuLive; Serial.printf("[MPU]    live %s\n", mpuLive ? "ON" : "OFF"); }
  if (c == 'f') { featSerial = !featSerial; Serial.printf("[FEAT] %s\n", featSerial ? "ON" : "OFF"); }
  if (c == 'r') { rawSerial = !rawSerial; Serial.printf("[RAW] %s\n", rawSerial ? "ON" : "OFF"); }
  if (c == 'k') { if (coinTest) coinTestStop(); else coinTestStart(); }
  if (c == 't') showThanks("ok", 10000);
  if (c == 'w') portalRequest();
  if (c == 'x' && idle) wifiForget();
}

void vaultLive() {
  static unsigned long last = 0;
  if (!vlLive || state != IDLE || millis() - last < 500) return;
  last = millis();
  for (Vault* v : {&noteVault, &coinVault}) {
    int mm = readVaultMm(*v);
    if (mm < 0) Serial.printf("[VL53]   live %s: no reading\n", v->name);
    else Serial.printf("[VL53]   live %s: %d mm -> %d%% (dashboard shows %d%%)\n", v->name, mm, mmToPct(*v, mm), v->pct);
  }
}

void setup() {
  Serial.begin(115200);
  delay(300);
  esp_reset_reason_t why = esp_reset_reason();
  Serial.printf("\n[BOOT]   reset reason %d%s\n", (int)why,
                why == ESP_RST_BROWNOUT ? "  <- BROWNOUT: supply voltage dropped (servo current?)" :
                (why == ESP_RST_PANIC || why == ESP_RST_INT_WDT || why == ESP_RST_TASK_WDT) ? "  <- CRASH/WATCHDOG" : "");
  // Set MOSFET & buzzer to OFF before making them outputs, so they don't trigger at boot
  digitalWrite(PIN_MOSFET, MOSFET_ACTIVE_LOW ? HIGH : LOW);
  pinMode(PIN_MOSFET, OUTPUT);
  digitalWrite(PIN_BUZZER, BUZZER_ACTIVE_LOW ? HIGH : LOW);
  pinMode(PIN_BUZZER, OUTPUT);
  gpio_set_drive_capability((gpio_num_t)PIN_BUZZER, GPIO_DRIVE_CAP_3);   // strongest output: less voltage sag, louder SFM-27
  pinMode(PIN_TRIGGER, OUTPUT); digitalWrite(PIN_TRIGGER, LOW);
  pinMode(PIN_IR, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(PIN_IR), onIr, FALLING);
  powerBegin();

  Wire.begin(PIN_SDA, PIN_SCL);
  Wire1.begin(PIN_MPU_SDA, PIN_MPU_SCL);
  tray.setPeriodHertz(50);
  tray.attach(PIN_SERVO, 500, 2400);
  tray.write(TRAY_FLAT);
  slotServo.setPeriodHertz(50);
  slotServo.attach(PIN_SLOT_SERVO, 500, 2400);
  setSlotClosed(false);
  lcdBegin();
  wifiSetupBegin();
  coinBegin();
  netBegin();

  Serial.println("\nKotak Amal Cerdas - motion AI on this ESP32, money AI on server.py (HTTP or HTTPS)");
  selfCheck(true);
  takeIrHit();                              // forget anything seen while booting
  stateAt = millis();
}

void loop() {
  powerTick();
  donationFlow();
  coinTick();
  wifiSetupTick(state == IDLE && !waitResult && !featSerial && !rawSerial);
  serialCommands();
  sampleMotion();
  fastMotionCheck();
  motionWindow();
  i2cWatch();
  vaultLive();
  vaultTick(noteVault);
  vaultTick(coinVault);
  serverTick();
  lcdTick();
  buzzerTick();
}
