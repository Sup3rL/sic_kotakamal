// Copy this file to secrets.h in the same folder and fill in your values.
// secrets.h is ignored by git: never commit Wi-Fi passwords to the public repo.
// Use the same values in firmware/esp32_main/secrets.h and firmware/esp32_cam/secrets.h.
#pragma once
#define SECRET_WIFI_SSID "nama-wifi"
#define SECRET_WIFI_PASS "password-wifi"
#define SECRET_SERVER    "http://192.168.1.10:8000"
// Password of the setup Wi-Fi that the box opens for a phone (min. 8 characters).
#define SECRET_PORTAL_PASS "ganti-password-ini"
