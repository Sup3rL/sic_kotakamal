/*
 * Wi-Fi setup from a phone (WiFiManager by tzapu). Shared by both boards: keep the copies in
 * firmware/esp32_main/ and firmware/esp32_cam/ identical.
 *
 * Which Wi-Fi + server is used:
 *   1. what was saved from the phone page (stays after a restart or a new flash)
 *   2. otherwise the values in secrets.h (optional: without that file the page opens at boot)
 *
 * Once a Wi-Fi is set, the board keeps retrying it (every WIFI_RETRY_MS). The setup page opens by itself
 * when there is no Wi-Fi set at all (at boot), or when the saved Wi-Fi was not reached since boot for
 * PORTAL_BOOT_MS (e.g. the box moved to another place): then a phone can pick the new Wi-Fi, no USB
 * cable needed. While the saved Wi-Fi still works, open the page with the button (ESP32 main: hold BOOT
 * 3 s) or the Serial command. The page closes after PORTAL_S seconds without a visitor and the saved
 * Wi-Fi is tried again (so after a power cut with a slow router the reconnect waits at most PORTAL_S).
 *
 * Server address (typed on the same page, no new flash needed when it changes):
 *   "192.168.1.10"           -> http://192.168.1.10:8000      server.py on a laptop in the same Wi-Fi
 *   "nama-server.vercel.app" -> https://nama-server.vercel.app online server (HTTPS, port 443)
 * HTTPS is encrypted. The server's certificate is checked only when secrets.h defines SECRET_SERVER_CA
 * (see secrets.example.h); without it the connection is still encrypted but the ESP32 trusts any server
 * at that address.
 *
 * Define PORTAL_NAME and PORTAL_BUTTON (-1 = none) before including this file.
 */
#pragma once
#include <WiFi.h>
#include <WiFiManager.h>
#include <WiFiClientSecure.h>
#include <Preferences.h>

#if __has_include("secrets.h")
#include "secrets.h"
#endif
#ifndef SECRET_WIFI_SSID
#define SECRET_WIFI_SSID ""
#endif
#ifndef SECRET_WIFI_PASS
#define SECRET_WIFI_PASS ""
#endif
#ifndef SECRET_SERVER
#define SECRET_SERVER ""
#endif
#ifndef SECRET_PORTAL_PASS
#define SECRET_PORTAL_PASS "kotakamal"       // public in the repo: set your own in secrets.h
#endif
static_assert(sizeof(SECRET_PORTAL_PASS) >= 9, "SECRET_PORTAL_PASS needs at least 8 characters");

const uint32_t WIFI_RETRY_MS      = 15000;   // try the known Wi-Fi again this often
const uint32_t PORTAL_BOOT_MS     = 60000;   // saved Wi-Fi not reached since boot: open the page after this long
const uint32_t PORTAL_S           = 120;     // page closes after this long without a visitor
const uint32_t PORTAL_HOLD_MS     = 3000;    // hold the button this long to open the page

const size_t SERVER_URL_MAX = 128;           // online addresses are longer than a laptop IP
char serverUrl[SERVER_URL_MAX] = SECRET_SERVER;   // e.g. http://192.168.1.10:8000 or https://nama.vercel.app
WiFiManager wm;
WiFiManagerParameter serverParam("server",
  "Alamat server: IP laptop (contoh 192.168.1.10) atau alamat online (contoh nama-server.vercel.app)", "",
  SERVER_URL_MAX - 1);
Preferences netPrefs;
bool netSaved = false;                       // true = use what the phone page saved, not secrets.h
bool netConnected = false, netEverConnected = false, netWantPortal = false;
uint32_t netOfflineSince = 0, netLastTry = 0;

bool portalActive() { return wm.getConfigPortalActive(); }
// The page was asked for, or the box was never online: worth telling people on the LCD.
bool portalNeedsAttention() { return portalActive() && (netWantPortal || !netEverConnected); }
bool wifiHasCredentials() { return netSaved ? wm.getWiFiIsSaved() : SECRET_WIFI_SSID[0] != 0; }

// A host in the local network: an IPv4 address, a name without a dot, or a .local name.
bool serverHostIsLocal(String host) {
  host.toLowerCase();
  if (host.endsWith(".local") || host.indexOf('.') < 0) return true;
  for (unsigned i = 0; i < host.length(); i++)
    if (!isDigit(host[i]) && host[i] != '.') return false;
  return true;
}

// "192.168.1.10"           -> "http://192.168.1.10:8000"   (laptop: plain HTTP, server.py port)
// "nama-server.vercel.app" -> "https://nama-server.vercel.app"
// "http://nama-server.vercel.app" -> "https://nama-server.vercel.app" (online servers only answer HTTPS;
//                              an online address WITH a port, e.g. http://1.2.3.4:8000, is kept as typed)
String normalizeServer(String s) {
  s.trim();
  while (s.endsWith("/")) s.remove(s.length() - 1);
  if (!s.length()) return s;
  int sep = s.indexOf("://");
  String scheme = sep < 0 ? "" : s.substring(0, sep);
  String rest = sep < 0 ? s : s.substring(sep + 3);
  scheme.toLowerCase();
  int slash = rest.indexOf('/');
  String hostPort = slash < 0 ? rest : rest.substring(0, slash);
  String path = slash < 0 ? "" : rest.substring(slash);
  int colon = hostPort.indexOf(':');
  String host = colon < 0 ? hostPort : hostPort.substring(0, colon);
  bool hasPort = colon >= 0;
  bool local = serverHostIsLocal(host);
  if (scheme != "http" && scheme != "https") scheme = local ? "http" : "https";
  if (scheme == "http" && !local && !hasPort) scheme = "https";
  if (scheme == "http" && local && !hasPort) hostPort += ":8000";
  return scheme + "://" + hostPort + path;
}

bool serverIsHttps() { return strncmp(serverUrl, "https://", 8) == 0; }

// Settings for an HTTPS connection to server.py (online server).
void serverTlsSetup(WiFiClientSecure& c) {
#ifdef SECRET_SERVER_CA
  c.setCACert(SECRET_SERVER_CA);             // checks that it really is our server
#else
  c.setInsecure();                           // encrypted, certificate not checked (see the top of this file)
#endif
  c.setHandshakeTimeout(12);                 // seconds; the ESP32 needs 1-3 s for a handshake
}

void onPortalSave() {
  String s = normalizeServer(serverParam.getValue());
  if (s.length() && s.length() < sizeof(serverUrl)) strlcpy(serverUrl, s.c_str(), sizeof(serverUrl));
  netPrefs.putString("server", serverUrl);
  netPrefs.putBool("saved", true);
  netSaved = true;
  Serial.printf("[WIFI]   saved from the phone page, server %s\n", serverUrl);
}

// Starts one attempt and returns at once: the box keeps working while Wi-Fi connects.
void wifiConnect() {
  netLastTry = millis();
  if (!wifiHasCredentials()) return;
  WiFi.persistent(true);
  WiFi.disconnect();
  if (netSaved) WiFi.begin();                // the Wi-Fi stored in flash by the phone page
  else WiFi.begin(SECRET_WIFI_SSID, SECRET_WIFI_PASS);
  Serial.println("[WIFI]   connecting in the background");
}

void wifiSetupBegin() {
  if (PORTAL_BUTTON >= 0) pinMode(PORTAL_BUTTON, INPUT_PULLUP);
  netPrefs.begin("net", false);
  netSaved = netPrefs.getBool("saved", false);
  if (netSaved) netPrefs.getString("server", serverUrl, sizeof(serverUrl));

  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(false);              // wifiSetupTick() retries; two retry loops would fight
  wm.setDebugOutput(false);                  // its log can print the Wi-Fi password
  wm.setConfigPortalBlocking(false);
  wm.setConfigPortalTimeout(PORTAL_S);
  wm.setConnectTimeout(10);
  wm.setSaveConnectTimeout(10);
  wm.setBreakAfterConfig(true);              // close after Save, also when only the server changed
  wm.setSaveParamsCallback(onPortalSave);
  wm.addParameter(&serverParam);
  std::vector<const char*> menu = {"wifi", "exit"};
  wm.setMenu(menu);
  wm.setTitle("Kotak Amal Cerdas");

  netOfflineSince = millis();
  wifiConnect();
}

void portalRequest() {
  netWantPortal = true;
  Serial.println("[WIFI]   setup page requested");
}

// Forget what the phone page saved and go back to secrets.h.
void wifiForget() {
  if (portalActive()) wm.stopConfigPortal();
  netPrefs.clear();
  netSaved = false;
  strlcpy(serverUrl, SECRET_SERVER, sizeof(serverUrl));
  WiFi.disconnect(false, true);
  netEverConnected = false;
  netOfflineSince = millis();
  Serial.println("[WIFI]   saved Wi-Fi and server deleted, back to secrets.h");
  wifiConnect();
}

// Call from loop(). idle = false postpones everything that can block (the page itself, and up to
// ~13 s after Save), so a donation or a dataset recording is never interrupted.
void wifiSetupTick(bool idle) {
  uint32_t now = millis();

  static uint32_t pressedAt = 0;
  if (PORTAL_BUTTON >= 0) {
    if (digitalRead(PORTAL_BUTTON) == HIGH) pressedAt = 0;
    else if (!pressedAt) pressedAt = now | 1;
    else if (now - pressedAt > PORTAL_HOLD_MS && !netWantPortal && !portalActive()) portalRequest();
  }

  bool conn = WiFi.status() == WL_CONNECTED;
  if (conn != netConnected) {
    netConnected = conn;
    if (conn) {
      netEverConnected = true;
      Serial.printf("[WIFI]   OK, IP %s, server %s\n", WiFi.localIP().toString().c_str(), serverUrl);
    } else {
      netOfflineSince = now;
      Serial.println("[WIFI]   disconnected");
      if (!portalActive()) wifiConnect();
    }
  }

  if (portalActive()) {
    if (!idle) return;
    wm.process();
    if (!portalActive()) {                   // saved, closed with Exit, or timed out
      Serial.println("[WIFI]   setup page closed");
      netWantPortal = false;
      netOfflineSince = millis();
      if (WiFi.status() != WL_CONNECTED) wifiConnect();
    }
    return;
  }

  bool open = netWantPortal;
  if (!conn && !open) {
    if (!wifiHasCredentials()) open = true;
    else open = !netEverConnected && now - netOfflineSince >= PORTAL_BOOT_MS;   // new place, no USB needed
  }
  if (open && idle) {
    serverParam.setValue(serverUrl, SERVER_URL_MAX - 1);
    wm.startConfigPortal(PORTAL_NAME, SECRET_PORTAL_PASS);
    Serial.printf("[WIFI]   setup page OPEN: join Wi-Fi \"%s\" on a phone, then open http://192.168.4.1\n", PORTAL_NAME);
    return;
  }
  if (!conn && now - netLastTry > WIFI_RETRY_MS) {
    if (wifiHasCredentials())
      Serial.printf("[WIFI]   FAILED (status %d). Check SSID/password; the hotspot must be 2.4 GHz.\n", (int)WiFi.status());
    wifiConnect();
  }
}
