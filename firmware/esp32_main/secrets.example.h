// Copy this file to secrets.h in the same folder and fill in your values.
// secrets.h is ignored by git: never commit Wi-Fi passwords to the public repo.
// Use the same values in firmware/esp32_main/secrets.h and firmware/esp32_cam/secrets.h.
#pragma once
#define SECRET_WIFI_SSID "nama-wifi"
#define SECRET_WIFI_PASS "password-wifi"
#define SECRET_SERVER    "http://192.168.1.10:8000"   // laptop; online: "https://nama-server.vercel.app"
// Password of the setup Wi-Fi that the box opens for a phone (min. 8 characters).
#define SECRET_PORTAL_PASS "ganti-password-ini"

// Optional, for an online (HTTPS) server: the root certificate of its host, so the ESP32 checks it is
// talking to the real server. Without this line the connection is encrypted but not checked.
// Get it in a browser: open the server address, click the padlock, export the TOP certificate of the
// chain (the root, e.g. "ISRG Root X1") as PEM, and paste it between the quotes, one line per row.
// #define SECRET_SERVER_CA \
//   "-----BEGIN CERTIFICATE-----\n" \
//   "MIIF...\n" \
//   "-----END CERTIFICATE-----\n"
