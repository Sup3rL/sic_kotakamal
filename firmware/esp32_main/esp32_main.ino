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
 *   8. VL53L0X measures how full the vault is
 *   9. LCD shows "Terima kasih!" + the amount the AI read (from server.py GET /lcd)
 * The LCD works without Wi-Fi too: then it shows the steps and "Terima kasih!" without an amount.
 * The MPU6050 is read the whole time (50 Hz) and summarised once per second. The 10 features are
 * posted over Wi-Fi to server.py for Random Forest inference, and the buzzer + LCD react to the
 * predicted motion class (Normal / Diguncang / Diangkat / Terguling). The server reply also carries
 * a buzzer command from the dashboard's Panel Pengurus: "stop" clears the current alarm (it rings
 * again only if the box keeps moving), "mute" keeps the buzzer silent while the dashboard has it
 * switched off. The vault fullness (%) rides along in the same POST. Type "f" to print those rows
 * as "[FEAT] {...}" and "r" for raw samples when recording the Stage 3 dataset.
 *
 * Board: "ESP32 Dev Module" (or "DOIT ESP32 DEVKIT V1"). NOT "AI Thinker ESP32-CAM".
 * Libraries (Library Manager): ESP32Servo, VL53L0X (by Pololu),
 *   LiquidCrystal I2C (by Frank de Brabander). Wire, WiFi, HTTPClient are built in.
 *
 * Wiring:
 *   IR FC-51 OUT          -> GPIO 5    (VCC 3V3, GND)
 *   Buzzer                -> GPIO 4    (VCC, GND)
 *   Slot-cover servo      -> GPIO 13   (5V 3A rail, closes slot while tray lifts)
 *   MOSFET D4184 PWM/TRIG -> GPIO 18   (shared GND; LED power in on VIN+/VIN-, LED strip on OUT+/OUT-)
 *   Trigger to ESP32-CAM  -> GPIO 16 -> IO13 on the camera (plus a shared GND)
 *   Servo MG996R signal   -> GPIO 17   (servo power from the 5V 3A rail, NOT from the ESP32)
 *   MPU6050 + VL53L0X     -> SDA 21 / SCL 22 (3V3, GND)
 *   LCD 16x2 + I2C backpack (PCF8574) -> same SDA 21 / SCL 22, VCC 5V, GND
 *                           (address 0x27 or 0x3F is found automatically; turn the blue
 *                            potentiometer on the back if the screen is blank or shows only blocks)
 *
 * Serial Monitor 115200. Commands:
 *   s = self-check     c = run one full cycle now (as if money fell in)
 *   p = photo only     d = tilt the tray once        g = toggle slot servo (open/close)
 *   b = buzzer test    l = MOSFET/LED on/off          i = IR state
 *   v = VL53 live on/off                             m = MPU live on/off
 *   f = [FEAT] rows (1/s, for scikit-learn)          r = [RAW] rows (50/s, for Edge Impulse)
 *   t = LCD test (shows a fake "Rp10.000" thank-you screen)
 *   a number (e.g. 150) = move the tray servo there.
 * record.py turns f and r on by itself (close the Serial Monitor first). While f or r is on, HTTP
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
// Values live in secrets.h (not committed). Copy secrets.example.h to secrets.h and fill it in.
// Leave WIFI_SSID empty ("") to run without Wi-Fi. SERVER = laptop running server.py, port 8000
// (laptop IP: `ip -4 -br addr` on Linux, `ipconfig` on Windows).
#include "secrets.h"
const char* WIFI_SSID = SECRET_WIFI_SSID;
const char* WIFI_PASS = SECRET_WIFI_PASS;
const char* SERVER    = SECRET_SERVER;
// Enum types must be declared before Arduino generates function prototypes.
enum State { IDLE, COLLECTING, CAPTURING, CLOSING, DUMPING, RETURNING };
enum MpuAlarm { ALARM_NONE, ALARM_SHAKE, ALARM_LIFT, ALARM_TIP };

// ---------- Pins ----------
const int PIN_BUZZER     = 4;
const int PIN_SLOT_SERVO = 13;
const int PIN_IR         = 5;
const int PIN_MOSFET     = 18;
const int PIN_TRIGGER    = 16;
const int PIN_SERVO      = 17;

// The D4184 MOSFET module switches ON when its input is HIGH, so keep this false. Only if your LED is ON
// when it should be OFF (and the other way round), change this to true.
const bool MOSFET_ACTIVE_LOW = false;
// Set to true if your buzzer module turns ON when the pin is LOW.
const bool BUZZER_ACTIVE_LOW = false;

// ---------- Tuning ----------
const int TRAY_FLAT = 180;                  // calibrated on Uno's servo: tray level
const int TRAY_DUMP = 90;                   // calibrated: tray tipped (this servo turns the other way)
const int SLOT_OPEN  = 23;                   // calibrate: slot-cover servo open (accepting money)
const int SLOT_CLOSE = 0;                  // calibrate: slot-cover servo closed when tray lifts
const unsigned long QUIET_MS       = 1500;  // nothing fell past the IR for this long = donor is done
const unsigned long SETTLE_MS      = 400;   // extra time for a rolling coin to stop
const unsigned long MAX_COLLECT_MS = 8000;  // never wait longer than this before taking the photo
const unsigned long CAPTURE_MS     = 1000;  // time the camera needs after the trigger to grab the picture
const unsigned long SLOT_MOVE_MS   = 400;   // slot servo moves first, so both servos never start together
const unsigned long TRIGGER_MS     = 200;   // trigger pulse length (the camera polls the pin)
const unsigned long DUMP_HOLD_MS   = 1000;  // how long the tray stays tipped
const unsigned long RETURN_MS      = 700;   // time for the tray to get back level before the LED goes off
const int VAULT_EMPTY_MM = 180;             // calibrated: VL53L0X reading with an empty vault
const int VAULT_FULL_MM  = 40;              // reading when the vault is full
const float MPU_CONF_MIN = 0.65f;           // minimum AI confidence to trigger alarm
const uint8_t MPU_CONFIRM_COUNT = 2;        // consecutive windows needed to confirm/clear alarm
const unsigned long ALARM_STALE_MS = 10000; // silence alarm if server stops responding

Servo tray, slotServo;
VL53L0X tof;
bool hasTof = false, hasMpu = false;
bool vlLive = false, mpuLive = false, featSerial = false, rawSerial = false;
bool slotClosed = false;
int fullnessPct = -1;
unsigned long servoBusyUntil = 0;
State state = IDLE;

// ---------- IR (interrupt, so a fast coin is never missed) ----------
volatile bool irHit = false;
volatile unsigned long irCount = 0;
void IRAM_ATTR onIr() { irHit = true; irCount++; }
bool takeIrHit() {
  noInterrupts(); bool h = irHit; irHit = false; interrupts();
  return h || digitalRead(PIN_IR) == LOW;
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

// Runs after updateMpuAlarmFromPrediction() for the same reply.
void applyBuzzerCommand(const String& cmd) {
  if (cmd == "stop") {
    alertStreak = 0;            // needs MPU_CONFIRM_COUNT new alerts before it rings again
    normalStreak = 0;
    portENTER_CRITICAL(&mpuMux);
    activeAlarm = ALARM_NONE;
    portEXIT_CRITICAL(&mpuMux);
    Serial.println("[BUZZER] alarm dihentikan dari dashboard");
  }
  bool mute = (cmd == "mute");
  if (mute != buzzerMuted) {
    buzzerMuted = mute;
    Serial.printf("[BUZZER] %s dari dashboard\n", mute ? "dimatikan" : "dinyalakan kembali");
  }
}

void updateMpuAlarmFromPrediction(const String& label, float conf) {
  MpuAlarm mapped = ALARM_NONE;
  if (label == "Diguncang") mapped = ALARM_SHAKE;
  else if (label == "Diangkat") mapped = ALARM_LIFT;
  else if (label == "Terguling") mapped = ALARM_TIP;

  MpuAlarm nextAlarm = getActiveAlarm();
  if (mapped == ALARM_NONE) {
    alertStreak = 0;
    if (normalStreak < 255) normalStreak++;
    if (normalStreak >= MPU_CONFIRM_COUNT) nextAlarm = ALARM_NONE;
  } else if (conf >= MPU_CONF_MIN) {
    normalStreak = 0;
    if (alertStreak < 255) alertStreak++;
    if (alertStreak >= MPU_CONFIRM_COUNT) nextAlarm = mapped;
  }

  unsigned long nowMs = millis();
  portENTER_CRITICAL(&mpuMux);
  lastMpuResponseMs = nowMs;
  if (nextAlarm != activeAlarm) {
    activeAlarm = nextAlarm;
  }
  portEXIT_CRITICAL(&mpuMux);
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
  if (stale) buzzerMuted = false;   // no server -> no dashboard control; never stay muted offline
  MpuAlarm a = activeAlarm;
  bool muted = buzzerMuted;
  portEXIT_CRITICAL(&mpuMux);

  if (muted) {                      // switched off on the dashboard: alarm still tracked (LCD), buzzer silent
    setBuzzerRaw(false);
    return;
  }

  switch (a) {
    case ALARM_SHAKE: setBuzzerRaw((nowMs % 240) < 120); break;  // beep cepat
    case ALARM_LIFT:  setBuzzerRaw((nowMs % 550) < 350); break;  // beep tegas berulang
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
bool i2cPresent(uint8_t addr) { Wire.beginTransmission(addr); return Wire.endTransmission() == 0; }

// ---------- VL53L0X ----------
// The sensor runs in continuous mode (a new reading every VL_PERIOD_MS). vaultTick() only picks up a
// reading when one is ready, so it never blocks the loop (MPU 50 Hz sampling stays smooth).
const int VL_PERIOD_MS = 100;
int lastMm = -1;                             // newest valid reading
unsigned long lastMmAt = 0;

void tofStart() {                            // call right after a successful tof.init()
  tof.setTimeout(100);
  tof.startContinuous(VL_PERIOD_MS);
}

int readVaultMm() {                          // newest reading, or -1 if none in the last second
  if (!hasTof || lastMm < 0 || millis() - lastMmAt > 1000) return -1;
  return lastMm;
}

// Median of the last 3 readings (0.3 s): kills one odd spike (a falling note) without adding lag.
const int VAULT_N = 3;
int vaultBuf[VAULT_N];
int vaultCount = 0, vaultPos = 0;
int vaultMedianMm(int mm) {
  vaultBuf[vaultPos] = mm; vaultPos = (vaultPos + 1) % VAULT_N;
  if (vaultCount < VAULT_N) vaultCount++;
  int s[VAULT_N];
  for (int i = 0; i < vaultCount; i++) s[i] = vaultBuf[i];
  for (int i = 1; i < vaultCount; i++) { int v = s[i], j = i - 1; while (j >= 0 && s[j] > v) { s[j + 1] = s[j]; j--; } s[j + 1] = v; }
  return s[vaultCount / 2];
}
int mmToPct(int mm) { return constrain(map(mm, VAULT_EMPTY_MM, VAULT_FULL_MM, 0, 100), 0, 100); }

void vaultTick() {
  static unsigned long lastPoll = 0;
  if (!hasTof || millis() - lastPoll < 20) return;
  lastPoll = millis();
  if ((tof.readReg(VL53L0X::RESULT_INTERRUPT_STATUS) & 0x07) == 0) return;   // no new reading yet
  int mm = tof.readRangeContinuousMillimeters();                           // ready: returns at once
  if (tof.timeoutOccurred() || mm >= 2000) return;                         // 8190 = nothing in range
  lastMm = mm; lastMmAt = millis();
  int med = vaultMedianMm(mm);
  if (state == IDLE) fullnessPct = mmToPct(med);   // while the tray tilts, falling money fools the sensor
}

void reportVault() {
  int mm = readVaultMm();
  if (mm < 0) { Serial.println("[VL53]   no reading"); return; }
  fullnessPct = mmToPct(mm);
  Serial.printf("[VL53]   %d mm -> vault %d%% full%s\n", mm, fullnessPct, fullnessPct >= 90 ? "  <- WARNING: empty the vault" : "");
}

// ---------- MPU6050 (raw registers, no library needed) ----------
const uint8_t MPU = 0x68;
bool mpuBegin() {
  Wire.beginTransmission(MPU); Wire.write(0x6B); Wire.write(0);   // wake up
  if (Wire.endTransmission() != 0) return false;
  Wire.beginTransmission(MPU); Wire.write(0x1C); Wire.write(0x08); Wire.endTransmission();  // accel +-4 g
  Wire.beginTransmission(MPU); Wire.write(0x1B); Wire.write(0x08); Wire.endTransmission();  // gyro +-500 deg/s
  return true;
}
bool mpuRead(float& ax, float& ay, float& az, float& gx, float& gy, float& gz) {
  Wire.beginTransmission(MPU); Wire.write(0x3B);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(MPU, (uint8_t)14) != 14) return false;
  int16_t r[7];
  for (int i = 0; i < 7; i++) r[i] = (Wire.read() << 8) | Wire.read();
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

struct MpuFeatureRow {
  float mean[3];
  float sd[3];
  float accMax, accMin, gyroMax, gyroMean;
};
QueueHandle_t mpuFeatureQueue = nullptr;

void queueMpuFeatures(const float mean[3], const float sd[3], bool servo) {
  if (!mpuFeatureQueue || !WIFI_SSID[0] || WiFi.status() != WL_CONNECTED || servo || featSerial || rawSerial) return;
  MpuFeatureRow row = {{mean[0], mean[1], mean[2]}, {sd[0], sd[1], sd[2]},
                       win.accMax, win.accMin, win.gyroMax, win.gyroSum / win.n};
  if (xQueueSend(mpuFeatureQueue, &row, 0) != pdTRUE) {
    // Keep the newest one-second window if a slow/unavailable server fills the tiny queue.
    MpuFeatureRow discarded;
    xQueueReceive(mpuFeatureQueue, &discarded, 0);
    xQueueSend(mpuFeatureQueue, &row, 0);
  }
}

void sampleMotion() {
  if (!hasMpu || millis() - lastSample < 20) return;
  lastSample = millis();
  float ax, ay, az, gx, gy, gz;
  if (!mpuRead(ax, ay, az, gx, gy, gz)) return;
  float a[3] = {ax, ay, az};
  for (int i = 0; i < 3; i++) { win.sum[i] += a[i]; win.sq[i] += a[i] * a[i]; }
  float mag = sqrtf(ax * ax + ay * ay + az * az);
  float g = sqrtf(gx * gx + gy * gy + gz * gz);
  win.accMax = max(win.accMax, mag); win.accMin = min(win.accMin, mag);
  win.gyroMax = max(win.gyroMax, g); win.gyroSum += g;
  win.n++;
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
  queueMpuFeatures(mean, sd, servo);
  if (featSerial) {
    Serial.printf("[FEAT] {\"mean_x\":%.5f,\"mean_y\":%.5f,\"mean_z\":%.5f,\"std_x\":%.5f,\"std_y\":%.5f,\"std_z\":%.5f,"
                  "\"acc_max\":%.5f,\"acc_min\":%.5f,\"gyro_max\":%.3f,\"gyro_mean\":%.3f,\"servo\":%s}\n",
                  mean[0], mean[1], mean[2], sd[0], sd[1], sd[2], win.accMax, win.accMin,
                  win.gyroMax, win.gyroSum / win.n, servo ? "true" : "false");
  }
  if (mpuLive) {
    float len = sqrtf(mean[0] * mean[0] + mean[1] * mean[1] + mean[2] * mean[2]);
    float tilt = acosf(constrain(mean[2] / max(len, 0.01f), -1.0f, 1.0f)) * 57.3f;
    Serial.printf("[MPU]    tilt %.0f deg, shake (acc max) %.2f g, rotation max %.0f deg/s%s\n",
                  tilt, win.accMax, win.gyroMax, servo ? " (servo moving)" : "");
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
const unsigned long RESULT_TIMEOUT_MS = 15000;  // camera upload + AI; after this just say thank you
long lastSeq = -1;
bool waitResult = false;
unsigned long resultDeadline = 0, nextPoll = 0, nextSync = 0;

void wifiBegin() {
  if (!WIFI_SSID[0]) return;
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASS);         // does not wait: the box works while Wi-Fi connects
  Serial.printf("[WIFI]   connecting to \"%s\" in the background\n", WIFI_SSID);
}

bool fetchLcd(long& seq, String& status, long& total) {
  if (WiFi.status() != WL_CONNECTED) return false;
  HTTPClient http;
  http.setConnectTimeout(700);
  http.setTimeout(1000);
  http.begin(String(SERVER) + "/lcd");
  bool ok = false;
  if (http.GET() == 200) {
    String b = http.getString();
    int a = b.indexOf(';'), c = b.indexOf(';', a + 1), d = b.indexOf(';', c + 1);
    if (a > 0 && c > a && d > c) {
      seq = b.substring(0, a).toInt();
      status = b.substring(a + 1, c);
      total = b.substring(c + 1, d).toInt();
      ok = true;
    }
  }
  http.end();
  return ok;
}

void mpuHttpWorker(void* parameter) {
  MpuFeatureRow row;
  for (;;) {
    if (xQueueReceive(mpuFeatureQueue, &row, portMAX_DELAY) != pdTRUE) continue;
    if (WiFi.status() != WL_CONNECTED) continue;

    String body = "{\"mean_x\":" + String(row.mean[0], 5)
                + ",\"mean_y\":" + String(row.mean[1], 5)
                + ",\"mean_z\":" + String(row.mean[2], 5)
                + ",\"std_x\":" + String(row.sd[0], 5)
                + ",\"std_y\":" + String(row.sd[1], 5)
                + ",\"std_z\":" + String(row.sd[2], 5)
                + ",\"acc_max\":" + String(row.accMax, 5)
                + ",\"acc_min\":" + String(row.accMin, 5)
                + ",\"gyro_max\":" + String(row.gyroMax, 3)
                + ",\"gyro_mean\":" + String(row.gyroMean, 3)
                + ",\"isi_brankas\":" + String(fullnessPct) + "}";   // -1 = not measured yet

    HTTPClient http;
    http.setConnectTimeout(700);
    http.setTimeout(1500);
    http.begin(String(SERVER) + "/mpu/predict");
    http.addHeader("Content-Type", "application/json");
    int code = http.POST(body);
    if (code == 200) {
      String result = http.getString();
      Serial.printf("[AI MPU] %s\n", result.c_str());
      String label;
      float conf = 0.0f;
      if (parseMpuResponse(result, label, conf)) {
        updateMpuAlarmFromPrediction(label, conf);
        applyBuzzerCommand(parseBuzzerCommand(result));
      }
    } else {
      Serial.printf("[AI MPU] HTTP %d\n", code);
    }
    http.end();
  }
}

void startMpuHttpWorker() {
  if (!WIFI_SSID[0]) return;
  mpuFeatureQueue = xQueueCreate(2, sizeof(MpuFeatureRow));
  if (!mpuFeatureQueue) {
    Serial.println("[AI MPU] gagal membuat antrean HTTP");
    return;
  }
  BaseType_t started = xTaskCreate(mpuHttpWorker, "mpuHttp", 8192, nullptr, 1, nullptr);
  if (started != pdPASS) {
    vQueueDelete(mpuFeatureQueue);
    mpuFeatureQueue = nullptr;
    Serial.println("[AI MPU] gagal menjalankan worker HTTP");
  }
}

// ---------- Donation flow ----------
unsigned long stateAt = 0, lastActivity = 0;
void setState(State s) { state = s; stateAt = millis(); }

void startCycle(const char* why) {
  Serial.printf("[IR]     %s (IR passes so far: %lu)\n", why, irCount);
  setMosfet(true);                          // step 2: LED on
  lcdShow("Uang terdeteksi", "Mohon tunggu...", 0);
  lastActivity = millis();
  setState(COLLECTING);
}

// Closes the slot cover first; donationFlow() tilts the tray SLOT_MOVE_MS later.
void beginDump() {
  servoBusyUntil = millis() + SLOT_MOVE_MS + DUMP_HOLD_MS + RETURN_MS + 800;
  setSlotClosed(true);
  setState(CLOSING);
}

void donationFlow() {
  unsigned long dt = millis() - stateAt;
  switch (state) {
    case IDLE:
      if (millis() < servoBusyUntil) { takeIrHit(); break; }   // our own servo can trip the IR: not money
      if (takeIrHit() && dt > 500) startCycle("money detected");
      break;

    case COLLECTING:                        // step 3: wait until the donor is done
      if (takeIrHit()) lastActivity = millis();
      if (millis() - lastActivity >= QUIET_MS + SETTLE_MS || dt >= MAX_COLLECT_MS) {
        triggerCamera();                    // step 4: photo
        lcdShow("Menghitung...", "Mohon tunggu", 0);
        waitResult = WiFi.status() == WL_CONNECTED;   // step 9 waits for the AI only with Wi-Fi
        resultDeadline = millis() + RESULT_TIMEOUT_MS;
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
        reportVault();                      // step 8: how full is the vault
        takeIrHit();                        // ignore anything the tilt/slot itself caused
        if (!waitResult) showThanks("", 0); // no Wi-Fi: thank the donor right away
        Serial.println("---- ready for the next donation ----");
        setState(IDLE);
      }
      break;
  }
}

// Step 9: once the tray is back (IDLE), ask the server for the AI result. Only while IDLE, so the
// short HTTP call never delays the servo. The IR still counts by interrupt meanwhile.
void serverTick() {
  static bool wasConnected = false;
  bool conn = WiFi.status() == WL_CONNECTED;
  if (conn != wasConnected) {
    wasConnected = conn;
    if (conn) Serial.printf("[WIFI]   OK, IP %s, server %s\n", WiFi.localIP().toString().c_str(), SERVER);
    else if (WIFI_SSID[0]) Serial.println("[WIFI]   disconnected (LCD shows no amounts until it is back)");
    nextSync = 0;
  }
  if (state != IDLE) return;

  // Recording a dataset (record.py turned f/r on): no LCD HTTP polling; a blocking call here would
  // pause the 50 Hz MPU sampling. MPU inference normally uses its own background HTTP worker.
  bool recording = featSerial || rawSerial;

  long seq, total;
  String st;
  if (waitResult) {
    if (!recording && millis() >= nextPoll) {
      nextPoll = millis() + 700;
      if (fetchLcd(seq, st, total) && seq != lastSeq) {
        bool known = lastSeq >= 0;          // without a baseline we can't tell old from new
        lastSeq = seq;
        if (known) {
          waitResult = false;
          Serial.printf("[AI]     status=%s total=%s\n", st.c_str(), rupiah(total).c_str());
          showThanks(st, total);
          return;
        }
      }
    }
    if (millis() >= resultDeadline) {
      waitResult = false;
      Serial.println("[AI]     no result from server.py in time (is it running? IP right in cam.ino?)");
      showThanks("", 0);
    }
    return;
  }
  if (conn && !recording && millis() >= nextSync) {   // every 10 s: baseline seq, to tell new results from old
    nextSync = millis() + 10000;
    if (fetchLcd(seq, st, total)) lastSeq = seq;
  }
}

// Idle screen: welcome text; warns on alarm or full vault.
void lcdTick() {
  if (!lcd || state != IDLE || waitResult || millis() < lcdHoldUntil) return;
  MpuAlarm alarm = getActiveAlarm();
  if (alarm != ALARM_NONE) { lcdShow("PERINGATAN!", "Kotak " + String(alarmName(alarm)), 0); return; }
  if (fullnessPct >= 90) { lcdShow("KOTAK PENUH", "Hubungi pengurus", 0); return; }
  lcdShow("Kotak Amal", "Silakan berinfaq", 0);
}

// ---------- Self-check ----------
void selfCheck(bool atBoot) {
  Serial.println("\n========== SELF-CHECK ==========");
  hasMpu = i2cPresent(MPU) ? (atBoot ? mpuBegin() : true) : false;
  Serial.printf("[MPU]    %s\n", hasMpu ? "OK (I2C 0x68)" : "MISSING: check SDA 21 / SCL 22 / 3V3 / GND");
  if (!i2cPresent(0x29)) {
    hasTof = false;
    Serial.println("[VL53]   MISSING: nothing at I2C 0x29. Check SDA 21 / SCL 22 / VIN / GND");
  } else {
    if (atBoot || !hasTof) {
      tof.setTimeout(500);
      hasTof = tof.init();
      if (hasTof) {
        tofStart();
        int mm = tof.readRangeContinuousMillimeters();   // wait for the first reading (~0.1 s)
        if (!tof.timeoutOccurred() && mm < 2000) { lastMm = mm; lastMmAt = millis(); }
      }
    }
    if (!hasTof) Serial.println("[VL53]   ERROR: found at 0x29 but init failed. Power it off and on");
    else reportVault();
  }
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
  if (!WIFI_SSID[0]) Serial.println("[WIFI]   off (WIFI_SSID empty): LCD shows no amounts");
  else if (WiFi.status() == WL_CONNECTED)
    Serial.printf("[WIFI]   OK, IP %s, server %s, last seq %ld\n", WiFi.localIP().toString().c_str(), SERVER, lastSeq);
  else Serial.printf("[WIFI]   not connected yet to \"%s\" (2.4 GHz only)\n", WIFI_SSID);
  Serial.println("Commands: s c p d g b l i v m f r t, or a number = tray servo angle");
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
    buzzerTestUntil = millis() + 250;
    Serial.println("[BUZZER] test beep (250 ms)");
  }
  if (c == 'l' && idle) setMosfet(!mosfetOn);
  if (c == 'i') Serial.printf("[IR]     now %s, passes counted: %lu\n", digitalRead(PIN_IR) == LOW ? "BLOCKED" : "clear", irCount);
  if (c == 'v') { vlLive = !vlLive; Serial.printf("[VL53]   live %s\n", vlLive ? "ON" : "OFF"); }
  if (c == 'm') { mpuLive = !mpuLive; Serial.printf("[MPU]    live %s\n", mpuLive ? "ON" : "OFF"); }
  if (c == 'f') { featSerial = !featSerial; Serial.printf("[FEAT] %s\n", featSerial ? "ON" : "OFF"); }
  if (c == 'r') { rawSerial = !rawSerial; Serial.printf("[RAW] %s\n", rawSerial ? "ON" : "OFF"); }
  if (c == 't') showThanks("ok", 10000);
}

void vaultLive() {
  static unsigned long last = 0;
  if (!vlLive || state != IDLE || millis() - last < 500) return;
  last = millis();
  int mm = readVaultMm();
  if (mm < 0) Serial.println("[VL53]   live: no reading");
  else Serial.printf("[VL53]   live: %d mm -> %d%% (dashboard shows %d%%)\n", mm, mmToPct(mm), fullnessPct);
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
  pinMode(PIN_TRIGGER, OUTPUT); digitalWrite(PIN_TRIGGER, LOW);
  pinMode(PIN_IR, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(PIN_IR), onIr, FALLING);

  Wire.begin(21, 22);
  tray.setPeriodHertz(50);
  tray.attach(PIN_SERVO, 500, 2400);
  tray.write(TRAY_FLAT);
  slotServo.setPeriodHertz(50);
  slotServo.attach(PIN_SLOT_SERVO, 500, 2400);
  setSlotClosed(false);
  lcdBegin();
  wifiBegin();
  startMpuHttpWorker();

  Serial.println("\nKotak Amal Cerdas - HTTP AI (money photo + MPU features -> server.py)");
  selfCheck(true);
  takeIrHit();                              // forget anything seen while booting
  stateAt = millis();
}

void loop() {
  donationFlow();
  serialCommands();
  sampleMotion();
  motionWindow();
  vaultLive();
  vaultTick();
  serverTick();
  lcdTick();
  buzzerTick();
}
