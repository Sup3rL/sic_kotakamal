/*
 * Contoh Inferensi Edge Impulse di ESP32 untuk MPU6050 (Opsi Kedua / On-Device)
 *
 * Prasyarat:
 *   1. Export project Edge Impulse sebagai "Arduino library" (.zip).
 *   2. Install di Arduino IDE: Sketch -> Include Library -> Add .ZIP Library...
 *   3. Ganti baris #include di bawah sesuai nama header library hasil export
 *      (cek di menu Sketch -> Include Library atau File -> Examples).
 *
 * Konfigurasi sensor HARUS sama persis dengan firmware/esp32_main/esp.ino
 * dan dataset di edge_impulse/dataset/:
 *   - I2C SDA = GPIO 21, SCL = GPIO 22, alamat MPU6050 = 0x68
 *   - Accelerometer +-4 g (dibagi 8192.0 -> satuan g)
 *   - Gyroscope +-500 deg/s (dibagi 65.5 -> satuan deg/s)
 *   - Sampling 50 Hz (interval 20 ms)
 */

#include <Wire.h>
// GANTI nama header di bawah sesuai nama project Edge Impulse Anda:
#include <kotak_amal_mpu6050_inferencing.h>

#if !defined(EI_CLASSIFIER_SENSOR) || EI_CLASSIFIER_RAW_SAMPLES_PER_FRAME != 6
#error "Model Edge Impulse harus memiliki 6 sumbu input (ax, ay, az, gx, gy, gz)."
#endif

// ---------- Pin Opsional Aktuator Alarm ----------
const int PIN_ALARM_LED = 13;  // ubah sesuai wiring (atau nonaktifkan jika hanya Serial)
const float CONF_THRESHOLD = 0.75f;

// ---------- MPU6050 (register mentah, sama seperti esp.ino) ----------
const uint8_t MPU_ADDR = 0x68;

bool mpuBegin() {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x6B);
  Wire.write(0);  // wake up
  if (Wire.endTransmission() != 0) return false;

  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x1C);
  Wire.write(0x08);  // accel +-4 g
  Wire.endTransmission();

  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x1B);
  Wire.write(0x08);  // gyro +-500 deg/s
  Wire.endTransmission();
  return true;
}

bool mpuRead(float& ax, float& ay, float& az, float& gx, float& gy, float& gz) {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x3B);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(MPU_ADDR, (uint8_t)14) != 14) return false;

  int16_t r[7];
  for (int i = 0; i < 7; i++) {
    r[i] = (Wire.read() << 8) | Wire.read();
  }
  ax = r[0] / 8192.0f;
  ay = r[1] / 8192.0f;
  az = r[2] / 8192.0f;
  gx = r[4] / 65.5f;
  gy = r[5] / 65.5f;
  gz = r[6] / 65.5f;
  return true;
}

float features[EI_CLASSIFIER_DSP_INPUT_FRAME_SIZE];
size_t featureIdx = 0;
unsigned long lastSampleMs = 0;

void setup() {
  Serial.begin(115200);
  delay(300);

  pinMode(PIN_ALARM_LED, OUTPUT);
  digitalWrite(PIN_ALARM_LED, LOW);

  Wire.begin(21, 22);
  if (!mpuBegin()) {
    Serial.println("[MPU] Tidak terdeteksi di I2C 0x68 (SDA 21 / SCL 22).");
    while (true) {
      delay(1000);
    }
  }

  Serial.printf("Edge Impulse siap. Frame size=%d, Freq=%.1f Hz\n",
                EI_CLASSIFIER_DSP_INPUT_FRAME_SIZE,
                (float)EI_CLASSIFIER_FREQUENCY);
}

void loop() {
  const unsigned long intervalMs = (unsigned long)(1000.0f / EI_CLASSIFIER_FREQUENCY);
  if (millis() - lastSampleMs < intervalMs) {
    return;
  }
  lastSampleMs = millis();

  float ax, ay, az, gx, gy, gz;
  if (!mpuRead(ax, ay, az, gx, gy, gz)) {
    return;
  }

  features[featureIdx++] = ax;
  features[featureIdx++] = ay;
  features[featureIdx++] = az;
  features[featureIdx++] = gx;
  features[featureIdx++] = gy;
  features[featureIdx++] = gz;

  if (featureIdx < EI_CLASSIFIER_DSP_INPUT_FRAME_SIZE) {
    return;
  }
  featureIdx = 0;

  signal_t signal;
  int err = numpy::signal_from_buffer(features, EI_CLASSIFIER_DSP_INPUT_FRAME_SIZE, &signal);
  if (err != 0) {
    Serial.printf("[EI] signal_from_buffer error: %d\n", err);
    return;
  }

  ei_impulse_result_t result = {0};
  EI_IMPULSE_ERROR res = run_classifier(&signal, &result, false);
  if (res != EI_IMPULSE_OK) {
    Serial.printf("[EI] run_classifier error: %d\n", res);
    return;
  }

  const char* bestLabel = "unknown";
  float bestScore = 0.0f;
  Serial.print("[EI] ");
  for (size_t i = 0; i < EI_CLASSIFIER_LABEL_COUNT; i++) {
    float val = result.classification[i].value;
    const char* lbl = result.classification[i].label;
    Serial.printf("%s=%.3f ", lbl, val);
    if (val > bestScore) {
      bestScore = val;
      bestLabel = lbl;
    }
  }
  Serial.printf("=> %s (%.1f%%)\n", bestLabel, bestScore * 100.0f);

  bool alert = (String(bestLabel) != "Normal") && (bestScore >= CONF_THRESHOLD);
  digitalWrite(PIN_ALARM_LED, alert ? HIGH : LOW);
}
