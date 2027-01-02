/*
 * Kotak Amal Cerdas - ESP32-CAM (AI-Thinker) capture node
 *
 * The box uses ONE camera: "top" (straight down at the landing tray). server.py only counts
 * CAM_NAME "top"; a second camera ("side", about 45 degrees) would need its own CAM_NAME.
 *
 * Job: when the main ESP32 pulls the shared TRIGGER line HIGH, take one JPEG of the
 * landing tray and POST it to the AI server: POST /capture?cam=<CAM_NAME>
 * The server is a laptop in the same Wi-Fi (http://...:8000) or an online server (https://...); the
 * address is set from a phone, see wifi_setup.h.
 * Collect mode vs normal mode is chosen on the server (COLLECT=1), not here.
 *
 * Board: "AI Thinker ESP32-CAM", PSRAM enabled.
 * Flash with the ESP32-CAM-MB board. If upload fails, hold IO0 (the MB's
 * "IO0" button), tap RST, then upload.
 *
 * Serial Monitor 115200. Commands (changes apply at once and survive a restart):
 *   c = take + send a photo    show = all settings    help = list    reset = back to defaults
 *   <name> <value>, e.g. "brightness 1", "exposure 300", "flip 1"
 *   wifi = open the Wi-Fi setup page    wifireset = forget the saved Wi-Fi
 * Library (Library Manager): WiFiManager (by tzapu).
 */

#include "esp_camera.h"
#include <WiFi.h>
#include <HTTPClient.h>
#include <Preferences.h>

// ---------- Wi-Fi + AI server ----------
// Set from a phone (see wifi_setup.h); secrets.h only holds the first-boot values.
#define PORTAL_NAME   "KotakAmal-Kamera"
#define PORTAL_BUTTON -1                     // IO0 is the camera clock here: use the "wifi" command
#include "wifi_setup.h"
const char* CAM_NAME  = "top";     // "top" on the camera above the tray, "side" on the angled one

// ---------- Camera settings: the defaults; change them live over Serial ----------
// A value set over Serial is stored in flash and wins over the default here until "reset".
struct CamSetting { const char* name; int value; int lo; int hi; const char* help; };
enum { BRIGHTNESS, CONTRAST, SATURATION, AUTOEXP, LEVEL, EXPOSURE, AUTOGAIN, GAIN, WB, QUALITY, FLIP, MIRROR, FLASH, SETTLE, N_SETTINGS };
CamSetting cfg[N_SETTINGS] = {   // same order as the enum above
  {"brightness",  -1, -2,    2, "darker .. brighter"},
  {"contrast",    0, -2,    2, "flat .. strong"},
  {"saturation",  2, -2,    2, "pale .. vivid colours"},
  {"autoexp",     0,  0,    1, "1 = automatic exposure"},
  {"level",       -1, -2,    2, "exposure bias while autoexp is 1"},
  {"exposure",  90,  0, 1200, "manual exposure; setting it turns autoexp off"},
  {"autogain",    1,  0,    1, "1 = automatic gain"},
  {"gain",        0,  0,   30, "manual gain (high = noisy); setting it turns autogain off"},
  {"wb",          0,  0,    4, "white balance: 0 auto 1 sunny 2 cloudy 3 office 4 home"},
  {"quality",    12, 10,   40, "JPEG: lower = sharper, bigger file"},
  {"flip",        0,  0,    1, "upside down"},
  {"mirror",      0,  0,    1, "left-right"},
  {"flash",       0,  0,    1, "on-board flash LED during the photo (causes glare)"},
  {"delay",     150,  0,  500, "ms before the photo (the slot closes ~1.2 s after the trigger)"},
};
int cfgDefault[N_SETTINGS];
Preferences prefs;

// ---------- Pins ----------
const int PIN_TRIGGER = 13;   // from main ESP32 GPIO 16 (plus a shared GND)
const int PIN_LIGHT   = 4;    // on-board flash LED; or a MOSFET for the LED strip

// AI-Thinker camera pins
#define PWDN_GPIO_NUM 32
#define RESET_GPIO_NUM -1
#define XCLK_GPIO_NUM 0
#define SIOD_GPIO_NUM 26
#define SIOC_GPIO_NUM 27
#define Y9_GPIO_NUM 35
#define Y8_GPIO_NUM 34
#define Y7_GPIO_NUM 39
#define Y6_GPIO_NUM 36
#define Y5_GPIO_NUM 21
#define Y4_GPIO_NUM 19
#define Y3_GPIO_NUM 18
#define Y2_GPIO_NUM 5
#define VSYNC_GPIO_NUM 25
#define HREF_GPIO_NUM 23
#define PCLK_GPIO_NUM 22

bool lastTrigger = LOW;

bool applySetting(int i) {
  sensor_t* s = esp_camera_sensor_get();
  if (!s) return false;
  int v = cfg[i].value;
  switch (i) {
    case BRIGHTNESS: return s->set_brightness(s, v) == 0;
    case CONTRAST:   return s->set_contrast(s, v) == 0;
    case SATURATION: return s->set_saturation(s, v) == 0;
    case AUTOEXP:    return s->set_exposure_ctrl(s, v) == 0;
    case LEVEL:      return s->set_ae_level(s, v) == 0;
    case EXPOSURE:   return cfg[AUTOEXP].value || s->set_aec_value(s, v) == 0;
    case AUTOGAIN:   return s->set_gain_ctrl(s, v) == 0;
    case GAIN:       return cfg[AUTOGAIN].value || s->set_agc_gain(s, v) == 0;
    case WB:         return s->set_wb_mode(s, v) == 0;
    case QUALITY:    return s->set_quality(s, v) == 0;
    case FLIP:       return s->set_vflip(s, v) == 0;
    case MIRROR:     return s->set_hmirror(s, v) == 0;
    default:         return true;            // flash and delay are read when a photo is taken
  }
}

void applyAll() {
  for (int i = 0; i < N_SETTINGS; i++)
    if (!applySetting(i)) Serial.printf("[CAM] could not apply %s\n", cfg[i].name);
}

void loadSettings() {                        // call once, before initCamera()
  prefs.begin("cam", false);
  for (int i = 0; i < N_SETTINGS; i++) {
    cfgDefault[i] = cfg[i].value;
    cfg[i].value = constrain((int)prefs.getInt(cfg[i].name, cfg[i].value), cfg[i].lo, cfg[i].hi);
  }
}

void showSettings(bool withHelp) {
  Serial.println("---- camera settings (* = changed) ----");
  for (int i = 0; i < N_SETTINGS; i++)
    Serial.printf("%c %-10s %5d   (%d..%d)  %s\n", cfg[i].value != cfgDefault[i] ? '*' : ' ',
                  cfg[i].name, cfg[i].value, cfg[i].lo, cfg[i].hi, withHelp ? cfg[i].help : "");
  if (withHelp) Serial.println("Type <name> <value>, e.g. brightness 1. Also: c = photo, show, help, reset, wifi, wifireset");
}

void setSetting(int i, int v) {
  cfg[i].value = v;
  bool ok = applySetting(i);
  bool saved = prefs.putInt(cfg[i].name, v) > 0;
  Serial.printf("[CAM] %s = %d%s%s\n", cfg[i].name, v, ok ? "" : "  <- camera REJECTED it", saved ? "" : "  <- NOT saved");
}

bool initCamera() {
  camera_config_t c = {};
  c.ledc_channel = LEDC_CHANNEL_0;
  c.ledc_timer = LEDC_TIMER_0;
  c.pin_d0 = Y2_GPIO_NUM; c.pin_d1 = Y3_GPIO_NUM; c.pin_d2 = Y4_GPIO_NUM; c.pin_d3 = Y5_GPIO_NUM;
  c.pin_d4 = Y6_GPIO_NUM; c.pin_d5 = Y7_GPIO_NUM; c.pin_d6 = Y8_GPIO_NUM; c.pin_d7 = Y9_GPIO_NUM;
  c.pin_xclk = XCLK_GPIO_NUM; c.pin_pclk = PCLK_GPIO_NUM;
  c.pin_vsync = VSYNC_GPIO_NUM; c.pin_href = HREF_GPIO_NUM;
  c.pin_sccb_sda = SIOD_GPIO_NUM; c.pin_sccb_scl = SIOC_GPIO_NUM;
  c.pin_pwdn = PWDN_GPIO_NUM; c.pin_reset = RESET_GPIO_NUM;
  c.xclk_freq_hz = 20000000;
  c.pixel_format = PIXFORMAT_JPEG;
  c.frame_size = FRAMESIZE_VGA;      // 640x480, matches the detector input size
  c.jpeg_quality = 12;               // 10-15 is a good balance
  c.fb_count = 1;                    // 1 buffer: no "cam_hal: FB-OVF" spam, photo is always fresh
  c.fb_location = psramFound() ? CAMERA_FB_IN_PSRAM : CAMERA_FB_IN_DRAM;
  c.grab_mode = CAMERA_GRAB_LATEST;
  if (esp_camera_init(&c) != ESP_OK) return false;

  sensor_t* s = esp_camera_sensor_get();
  s->set_whitebal(s, 1);
  applyAll();
  return true;
}

void captureAndSend() {
  Serial.println("Taking photo...");
  if (cfg[FLASH].value) digitalWrite(PIN_LIGHT, HIGH);
  delay(cfg[SETTLE].value);  // let exposure settle under the light (main ESP32 turns the LEDs on)

  // Throw away one frame: the buffer may hold an image from before the note landed.
  camera_fb_t* fb = esp_camera_fb_get();
  if (fb) esp_camera_fb_return(fb);
  fb = esp_camera_fb_get();

  if (cfg[FLASH].value) digitalWrite(PIN_LIGHT, LOW);
  if (!fb) { Serial.println("Capture failed"); return; }

  if (WiFi.status() != WL_CONNECTED) {
    Serial.printf("Photo OK (%u bytes) but NO Wi-Fi, so it was not sent.\n", fb->len);
    esp_camera_fb_return(fb);
    return;
  }
  String url = String(serverUrl) + "/capture?cam=" + CAM_NAME;
  bool tls = serverIsHttps();               // online server: encrypted upload (see wifi_setup.h)
  Serial.printf("Photo OK (%u bytes). Sending to %s ... (can take up to %d s)\n", fb->len, url.c_str(), tls ? 20 : 10);
  WiFiClient plain;
  WiFiClientSecure secure;
  if (tls) serverTlsSetup(secure);
  HTTPClient http;
  http.setConnectTimeout(tls ? 10000 : 5000);
  http.setTimeout(tls ? 15000 : 8000);
  if (!http.begin(tls ? (WiFiClient&)secure : plain, url)) {
    Serial.printf("Server address not valid: %s (type wifi to change it)\n", serverUrl);
    esp_camera_fb_return(fb);
    return;
  }
  http.addHeader("Content-Type", "image/jpeg");
  int code = http.POST(fb->buf, fb->len);
  Serial.printf("POST %s -> %d, %u bytes: %s\n", url.c_str(), code, fb->len, http.getString().c_str());
  http.end();
  esp_camera_fb_return(fb);
}

void runCommand(String line) {
  line.trim();
  line.toLowerCase();
  line.replace('=', ' ');
  if (!line.length()) return;
  if (line == "c") { captureAndSend(); return; }
  if (line == "wifi") { portalRequest(); return; }
  if (line == "wifireset") { wifiForget(); return; }
  if (line == "show") { showSettings(false); return; }
  if (line == "help" || line == "?") { showSettings(true); return; }
  if (line == "reset") {
    prefs.clear();
    for (int i = 0; i < N_SETTINGS; i++) cfg[i].value = cfgDefault[i];
    applyAll();
    Serial.println("[CAM] settings are back to the defaults");
    return;
  }
  int sp = line.indexOf(' ');
  String name = sp < 0 ? line : line.substring(0, sp);
  String arg = sp < 0 ? "" : line.substring(sp + 1);
  arg.trim();
  for (int i = 0; i < N_SETTINGS; i++) {
    if (name != cfg[i].name) continue;
    if (!arg.length()) { Serial.printf("[CAM] %s = %d (%d..%d) %s\n", cfg[i].name, cfg[i].value, cfg[i].lo, cfg[i].hi, cfg[i].help); return; }
    char* end;
    long v = strtol(arg.c_str(), &end, 10);
    if (*end || v < cfg[i].lo || v > cfg[i].hi) {
      Serial.printf("[CAM] %s must be a whole number %d..%d\n", cfg[i].name, cfg[i].lo, cfg[i].hi);
      return;
    }
    if (i == EXPOSURE && cfg[AUTOEXP].value) setSetting(AUTOEXP, 0);
    if (i == GAIN && cfg[AUTOGAIN].value) setSetting(AUTOGAIN, 0);
    setSetting(i, v);
    if (i == AUTOEXP && !v) applySetting(EXPOSURE);   // back to manual: use the stored manual value
    if (i == AUTOGAIN && !v) applySetting(GAIN);
    return;
  }
  Serial.printf("[CAM] unknown command \"%s\". Type help\n", line.c_str());
}

// A command ends at Enter, or 300 ms after the last character ("No Line Ending" in Serial Monitor).
void serialTick() {
  static String line;
  static uint32_t lastChar = 0;
  while (Serial.available()) {
    char ch = Serial.read();
    lastChar = millis();
    if (ch == '\n' || ch == '\r') { String l = line; line = ""; runCommand(l); }
    else if (line.length() < 40) line += ch;
  }
  if (line.length() && millis() - lastChar > 300) { String l = line; line = ""; runCommand(l); }
}

void setup() {
  Serial.begin(115200);
  loadSettings();
  pinMode(PIN_TRIGGER, INPUT_PULLDOWN);
  pinMode(PIN_LIGHT, OUTPUT);
  digitalWrite(PIN_LIGHT, LOW);
  if (!initCamera()) {
    Serial.println("Camera init failed: check the ribbon cable and the 5V supply. Restarting.");
    delay(2000);
    ESP.restart();
  }
  wifiSetupBegin();
  Serial.printf("Ready: camera \"%s\". Type help for the camera settings\n", CAM_NAME);
}

void loop() {
  wifiSetupTick(digitalRead(PIN_TRIGGER) == LOW);

  bool trig = digitalRead(PIN_TRIGGER);
  if (trig == HIGH && lastTrigger == LOW) {   // rising edge only
    Serial.println("[TRIGGER] received on GPIO 13");
    captureAndSend();
  }
  lastTrigger = trig;

  serialTick();
  delay(10);
}
