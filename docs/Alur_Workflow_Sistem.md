# Alur Workflow & Integrasi Sistem — infaQu

Dokumen ini menjelaskan alur kerja lengkap dari awal hingga akhir beserta bagaimana setiap file kode, model AI, server HTTP, dan perangkat keras ESP32 saling terintegrasi.

---

## 1. Peta File & Peran Masing-Masing

| Lapisan | File | Peran |
|---|---|---|
| **ESP32 Utama** | [firmware/esp32_main/esp32_main.ino](../firmware/esp32_main/esp32_main.ino) | Baca IR, MPU6050 (50 Hz), VL53L0X; kendali MOSFET LED, servo nampan, servo penutup lubang, buzzer alarm, LCD 16x2; hitung pulsa koin CH-926; kirim trigger kamera, koin, & fitur MPU via HTTP |
| **ESP32-CAM** | [firmware/esp32_cam/esp32_cam.ino](../firmware/esp32_cam/esp32_cam.ino) | Tunggu sinyal trigger `GPIO 13`, ambil foto JPEG VGA, kirim via `HTTP POST /capture?cam=top` |
| **Perekam Dataset** | [scripts/record.py](../scripts/record.py) | Rekam stream `[FEAT]` (1 Hz) dan `[RAW]` (50 Hz) dari `esp32_main.ino` lewat Serial USB ke `data/` |
| **Cleaning Dataset** | [scripts/clean_data.py](../scripts/clean_data.py) | Bersihkan data servo, transisi, format, & validasi label dari `data/` ke `data_bersih/` |
| **Training MPU** | [ai/mpu6050/train.py](../ai/mpu6050/train.py) | Latih & evaluasi Random Forest (`3-fold StratifiedGroupKFold` per sesi) → simpan `mpu6050_rf.joblib`, laporan JSON, & `mpu_model.h` |
| **Ekspor ke ESP32** | [ai/mpu6050/ekspor_esp32.py](../ai/mpu6050/ekspor_esp32.py) | Ubah model menjadi [mpu_model.h](../firmware/esp32_main/mpu_model.h), yang dijalankan `esp32_main.ino` |
| **Inferensi MPU** | [ai/mpu6050/predict.py](../ai/mpu6050/predict.py) | Muat `mpu6050_rf.joblib` dan jalankan prediksi 10 fitur gerakan |
| **Inferensi Uang** | [ai/money/predict.py](../ai/money/predict.py) | Class `MoneyDetector` memakai `onnxruntime` + OpenCV; `server.py` memakai `uang_kertas_kotak_v3.onnx` |
| **Server Pusat** | [server.py](../server.py) | Server HTTP port `8000`: satukan ESP32-CAM, ESP32 utama, kedua model AI, log/JSON hasil, dan dashboard web |
| **Dashboard** | [dashboard.py](../dashboard.py) | Dashboard Streamlit untuk pengurus, membaca data dari `server.py` |
| **Chatbot** | [asisten.py](../asisten.py) | Menjawab pertanyaan dari catatan kotak, di halaman Tanya dashboard pengurus ([ASISTEN.md](ASISTEN.md)) |

---

## 2. Diagram Alur Integrasi End-to-End

```mermaid
flowchart TD
    subgraph OFFLINE["1. Persiapan Model (Offline, sekali di awal / saat tambah data)"]
        R1["esp32_main.ino mode Serial (f / r)"] -->|"USB Serial 115200"| R2["scripts/record.py -> data/"]
        R2 --> R3["scripts/clean_data.py -> data_bersih/"]
        R3 --> R4["ai/mpu6050/train.py"]
        R4 --> M1["ai/mpu6050/models/mpu6050_rf.joblib"]
        M2["ai/money/models/uang_kertas_kotak_v3.onnx"]
    end

    subgraph LIVE_DONASI["2A. Alur Donasi (ESP32 Utama + CAM + Server)"]
        D1["IR FC-51 GPIO 5 deteksi uang"] --> D2["MOSFET LED GPIO 18 ON + tunggu tenang"]
        D2 --> D3["ESP32 Utama pulse GPIO 16 -> CAM GPIO 13"]
        D3 --> D4["esp32_cam.ino ambil JPEG -> POST /capture?cam=top"]
        D4 --> D5["server.py -> MoneyDetector (uang_kertas_kotak_v3.onnx)"]
        D5 --> D6["Simpan foto, hasil/, & update total.json"]
        D3 -->|"Setelah CAPTURE_MS 1 s"| D7["Servo Lubang GPIO 13 TUTUP"]
        D7 --> D8["Servo Nampan GPIO 17 NAIK (uang jatuh ke brankas)"]
        D8 --> D9["Nampan TURUN rata -> Servo Lubang BUKA + LED OFF + VL53L0X cek brankas"]
        D9 --> D10["ESP32 Utama GET /lcd -> LCD 16x2 tampilkan nominal & total"]
    end

    subgraph LIVE_MPU["2B. Alur Keamanan Gerakan MPU6050 (Real-time 1 Hz)"]
        S1["MPU6050 I2C 0x68 (50 Hz)"] --> S2["esp32_main.ino hitung 10 fitur per 1 detik (skip saat servo bergerak)"]
        S2 --> S3["FreeRTOS Queue -> POST /mpu/predict"]
        S3 --> S4["server.py -> predict_mpu_features (mpu6050_rf.joblib)"]
        S4 --> S5["Simpan mpu_log.txt & /dashboard.json -> balas JSON label + confidence"]
        S5 --> S6["esp32_main.ino konfirmasi 2 detik berturut-turut (conf >= 0.65)"]
        S6 --> S7["Buzzer GPIO 4 & LCD 16x2 bunyi/tampil sesuai kelas"]
    end

    subgraph LIVE_KOIN["2C. Alur Koin (tanpa kamera dan tanpa AI)"]
        K1["CH-926 mengenali koin"] -->|"pulsa GPIO 27"| K2["esp32_main.ino cocokkan jumlah pulsa (tabel COINS)"]
        K2 --> K3["POST /coin"]
        K3 --> K4["server.py tambah ke total.json"]
    end

    M1 -.-> S4
    M2 -.-> D5
    D6 -.-> D10
```

---

## 3. Tahap 1 — Pipeline Dataset & Model (Offline)

Tahap ini hanya dijalankan saat awal pembuatan model atau ketika menambah sesi rekaman baru:

1. **Rekam data sensor ([scripts/record.py](../scripts/record.py)):**  
   Script terhubung ke ESP32 utama lewat USB Serial (`115200` baud), mengirim perintah `f` dan `r`, lalu menyimpan:
   - 10 fitur per detik (`[FEAT]`) ke `data/<Label>.csv`
   - sampel mentah 50 Hz (`[RAW]`) ke `data/raw/<Label>.csv`
   - ringkasan sesi ke `data/logbook.csv`
2. **Pembersihan data ([scripts/clean_data.py](../scripts/clean_data.py)):**  
   Membaca `data/`, membuang baris ketika servo aktif (`+ 1 detik` sesudahnya), memotong `2 detik` awal & akhir sesi, memvalidasi label terhadap kemiringan/gerakan, lalu menulis hasil bersih ke `data_bersih/` dan `data_bersih/ringkasan_cleaning.csv`.
3. **Training & evaluasi ([ai/mpu6050/train.py](../ai/mpu6050/train.py)):**  
   Melatih `RandomForestClassifier` dari `data_bersih/<Label>.csv`, mengevaluasi dengan `3-fold StratifiedGroupKFold` berdasarkan `sesi` (anti-leakage), lalu menyimpan model final (`mpu6050_rf.joblib`) dan laporan metrik (`mpu6050_rf_evaluation.json`). Script juga membuat `firmware/esp32_main/mpu_model.h`, yang dijalankan ESP32 main.

---

## 4. Tahap 2 — Urutan Startup Sistem Live

1. **Laptop ([server.py](../server.py)):**
   - Memuat `hasil/total.json` (agar akumulasi nominal donasi sebelumnya tidak hilang).
   - Memuat model deteksi uang (`ai/money/models/uang_kertas_kotak_v3.onnx`, 7 kelas uang kertas) via `MoneyDetector`.
   - Memuat model gerakan (`ai/mpu6050/models/mpu6050_rf.joblib`) via `load_mpu_bundle()`.
   - Membuka server HTTP multithread (`ThreadingHTTPServer`) di port **`8000`**.
2. **ESP32 Utama ([firmware/esp32_main/esp32_main.ino](../firmware/esp32_main/esp32_main.ino)):**
   - Mematikan MOSFET LED (`GPIO 18`) dan Buzzer (`GPIO 4`) sebelum pin diset output.
   - Mengarahkan servo nampan (`GPIO 17`) ke `TRAY_FLAT` (`180°`) dan servo penutup lubang (`GPIO 13`) ke `SLOT_OPEN` (`0°`).
   - Memindai I2C: MPU6050 (`0x68`) di `SDA 19 / SCL 23`; VL53L0X uang (`0x30`), VL53L0X koin (`0x31`), dan LCD 16x2 (`0x27`/`0x3F`) di `SDA 21 / SCL 22`.
   - Menghubungkan Wi-Fi (setelan dari portal HP, atau `secrets.h`) di latar belakang dan menjalankan task FreeRTOS `mpuHttpWorker` (stack 8192 byte, antrean 2 item).
3. **ESP32-CAM ([firmware/esp32_cam/esp32_cam.ino](../firmware/esp32_cam/esp32_cam.ino)):**
   - Menginisialisasi sensor kamera (`FRAMESIZE_VGA` 640×480 JPEG), terhubung ke Wi-Fi yang sama, lalu menunggu pulsa `HIGH` di `GPIO 13`.

---

## 5. Tahap 3 — Siklus Kerja Live (Tiga Jalur Berjalan Paralel)

### A. Jalur Donasi Uang (`donationFlow()` + `serverTick()`)

| Langkah | Aktor / File | Aksi |
|---|---|---|
| 1. Deteksi masuk | `esp32_main.ino` (`PIN_IR = 5`) | Interrupt `FALLING` memicu `IDLE → COLLECTING`. MOSFET LED (`GPIO 18`) **ON** menerangi ruang baca, LCD tampilkan `Uang terdeteksi / Mohon tunggu...`. |
| 2. Tunggu stabil | `esp32_main.ino` | Reset timer setiap ada lewat IR baru. Lanjut jika sunyi `1900 ms` (`QUIET_MS + SETTLE_MS`) atau mencapai batas `8000 ms`. |
| 3. Trigger foto | `esp32_main.ino` → `esp32_cam.ino` | `esp32_main.ino` kirim pulsa `HIGH` 200 ms (`TRIGGER_MS`) di `GPIO 16` (`CAPTURING`), LCD tampilkan `Menghitung... / Mohon tunggu`. |
| 4. Capture & kirim | `esp32_cam.ino` → `server.py` | `GPIO 13` rising edge → tunggu `delay` exposure (default `150 ms`, bisa diubah lewat Serial) → buang 1 frame lama → ambil frame baru → **`POST /capture?cam=top`** (JPEG). |
| 5. Inferensi uang | `server.py` + `ai/money/predict.py` | Simpan foto asli (`photos/top/`), jalankan `MoneyDetector.predict()`, simpan foto beranotasi (`hasil/top/`), catat `hasil/log.txt` & `hasil/latest.json`. Jika `cam == "top"`, naikkan `seq` dan (bila `status == "ok"`) tambahkan `total` ke `terkumpul` di `hasil/total.json`. |
| 6. Tutup lubang & buang | `esp32_main.ino` | Setelah `CAPTURE_MS` (`1000 ms`), servo lubang (`GPIO 13`) **menutup** (`SLOT_CLOSE = 14°`). Setelah `400 ms` (`SLOT_MOVE_MS`), servo nampan (`GPIO 17`) **naik/miring** ke `TRAY_DUMP` (`90°`) selama `1000 ms` (`DUMPING`) agar uang turun ke brankas. `servoBusyUntil` diaktifkan agar getaran servo tidak diprediksi sebagai gangguan. |
| 7. Kembali & buka lubang | `esp32_main.ino` | Nampan kembali rata ke `TRAY_FLAT` (`180°`) selama `700 ms` (`RETURNING`), lalu servo lubang **terbuka kembali** (`SLOT_OPEN = 0°`), perpanjang `servoBusyUntil` `800 ms`, matikan MOSFET LED, dan ukur jarak brankas lewat VL53L0X. |
| 8. Tampil ke LCD | `esp32_main.ino` → `server.py` | Saat kembali `IDLE`, `serverTick()` polling **`GET /lcd`** tiap `700 ms` sampai `seq` berubah (timeout `15 s`). LCD tampilkan `Terima kasih! / Rp...` jika `ok`, atau `Terima kasih! / Semoga berkah` jika `ragu`/`kosong`/offline. |

### B. Jalur Keamanan Gerakan MPU6050 (`sampleMotion()` + `motionWindow()` + `mpuHttpWorker()` + `buzzerTick()`)

1. **Sampling 50 Hz:** `sampleMotion()` membaca accelerometer (`±4 g`) dan gyroscope (`±500 °/s`) setiap `20 ms`.
2. **Ekstraksi 10 fitur per detik:** `motionWindow()` merangkum 10 fitur (`mean_x/y/z`, `std_x/y/z`, `acc_max`, `acc_min`, `gyro_max`, `gyro_mean`). Jika sedang mode rekam Serial (`f`/`r`) atau servo sedang bergerak (`millis() < servoBusyUntil`), pengiriman ke server dilewati.
3. **Kirim asinkron ke server:** Fitur dimasukkan ke `mpuFeatureQueue` lalu dikirim oleh task FreeRTOS `mpuHttpWorker` melalui **`POST /mpu/predict`** sehingga tidak menghambat servo maupun sensor IR.
4. **Klasifikasi di laptop:** `server.py` memanggil `predict_mpu_features()` (`ai/mpu6050/predict.py`), memperbarui state `mpu_state`, `mpu_features`, `mpu_history` (600 prediksi terakhir beserta fitur, ±10 menit), menulis `hasil/mpu_log.txt`, dan membalas JSON `{"waktu", "label", "confidence"}`.
5. **Konfirmasi & respons aktuator di ESP32:**
   - `parseMpuResponse()` + `updateMpuAlarmFromPrediction()` membutuhkan **2 jendela berturut-turut** (`MPU_CONFIRM_COUNT = 2`) dengan `confidence >= 0.65` untuk mengaktifkan alarm, dan 2 kali `Normal` berturut-turut untuk mematikannya (plus timeout `10 s` jika server berhenti merespons).
   - `buzzerTick()` menggerakkan **Buzzer (`GPIO 4`)** tanpa blocking:
     - `Normal`: **OFF**
     - `Diguncang`: beep cepat (`200 ms` ON / `80 ms` OFF)
     - `Diangkat`: beep tegas berulang (`700 ms` ON / `200 ms` OFF)
     - `Terguling`: **bunyi terus**
   - `lcdTick()` menampilkan **`PERINGATAN! / Kotak <Kelas>`** saat kotak sedang `IDLE`.

### C. Jalur Koin (`onCoin()` + `coinHttpWorker()`)

1. Koin masuk lewat lubang sendiri. Modul CH-926 mengenalinya dan mengirim pulsa ke `GPIO 27`.
2. ESP32 mencocokkan jumlah pulsa: 1 = Rp100, 2 = Rp200, 5 atau 6 = Rp500, 10 = Rp1.000. Jumlah lain tidak masuk total.
3. LCD menampilkan nominalnya. Koin yang masuk dalam 5 detik dijumlahkan di layar.
4. `coinHttpWorker` mengirim `POST /coin`. Kalau Wi-Fi atau server mati, koin antre di ESP32 dan dikirim lagi nanti. Antrean hilang kalau ESP32 restart.

Koin tidak difoto dan tidak memakai AI.

---

## 6. Kontrak Endpoint HTTP (`server.py`, Port `8000`)

| Method & Path | Pemanggil | Fungsi |
|---|---|---|
| `POST /capture?cam=<nama>` | `esp32_cam.ino` | Terima JPEG, deteksi uang, simpan foto & log, update `total.json` |
| `POST /mpu/predict` | `esp32_main.ino` (`mpuHttpWorker`) | Terima JSON 10 fitur MPU, prediksi kelas gerakan, catat `mpu_log.txt` |
| `POST /coin` | `esp32_main.ino` (`coinHttpWorker`) | Terima koin CH-926 (`id`, `pulsa`, `nominal`), catat `log.txt`, update `total.json` |
| `GET /lcd` | `esp32_main.ino` (`fetchLcd`) | Kembalikan teks `seq;status;total;terkumpul` untuk LCD 16x2 |
| `GET /mpu/latest` | Browser / integrasi lain | Kembalikan JSON prediksi MPU terakhir (`waktu`, `label`, `confidence`) |
| `GET /dashboard.json` | Web UI `/` dan `dashboard.py` (tiap 1 detik) | Gabungan status MPU, 10 fitur terakhir, 15 riwayat, nominal uang, foto, & total terkumpul |
| `GET /mpu/history` | `dashboard.py` (Streamlit) | Riwayat hingga 600 prediksi MPU beserta 10 fitur, untuk grafik historis |
| `GET /donasi/history` | `dashboard.py`, `asisten.py` | Riwayat infak untuk grafik dan hitungan chatbot |
| `GET /ragu`, `GET /ragu/foto` | `dashboard.py` | Daftar dan foto uang yang belum yakin terbaca |
| `POST /admin/ragu/cek` | `dashboard.py` | Simpan nominal hasil cek pengurus, lalu tambahkan ke total |
| `GET /admin/state` | `dashboard.py` | Status pengaturan alarm |
| `POST /admin/buzzer/stop`, `POST /admin/buzzer/mute` | `dashboard.py` | Hentikan alarm yang berbunyi, atau matikan/nyalakan buzzer |
| `GET /latest.jpg` & `/latest.json` | Web UI / dashboard | Foto terakhir & hasil deteksi uang terakhir |
| `GET /` | Browser (`http://localhost:8000`) | Halaman monitor live AI Gerakan (MPU6050) + AI Nominal Uang |

---

## 7. Ringkasan Mapping Pin Hardware

| Komponen | Board | Pin | Catatan |
|---|---|---|---|
| Buzzer alarm (SFM-27) | ESP32 Utama | `GPIO 4` | Output digital (`BUZZER_ACTIVE_LOW = false`) |
| Sensor IR FC-51 | ESP32 Utama | `GPIO 5` | `INPUT_PULLUP`, interrupt `FALLING` |
| Servo penutup lubang | ESP32 Utama | `GPIO 13` | PWM 50 Hz (`SLOT_OPEN = 0`, `SLOT_CLOSE = 14`), catu daya 5V 3A |
| MPU6050 (`0x68`) | ESP32 Utama | `SDA 19 / SCL 23` | Bus I2C sendiri |
| VL53L0X uang (`0x30`), VL53L0X koin (`0x31`), LCD 16x2 (`0x27`/`0x3F`) | ESP32 Utama | `SDA 21 / SCL 22` | Satu bus I2C |
| XSHUT VL53L0X uang / koin | ESP32 Utama | `GPIO 26` / `GPIO 25` | Menyalakan kedua sensor satu per satu saat boot agar alamatnya bisa dibedakan |
| CH-926 COIN | ESP32 Utama | `GPIO 27` | `INPUT_PULLUP`, interrupt; daya 12V, common GND |
| Detektor listrik putus | ESP32 Utama | `GPIO 34` | ADC; rel 5V LM2596 #2 lewat pembagi 10k / (10k + 10k), 5V terbaca 3,3V |
| Trigger ke kamera | ESP32 Utama → CAM | `GPIO 16 → GPIO 13` | Wajib common GND |
| Servo nampan MG996R | ESP32 Utama | `GPIO 17` | PWM 50 Hz (`TRAY_FLAT = 180`, `TRAY_DUMP = 90`), catu daya 5V 3A |
| MOSFET LED ruang baca | ESP32 Utama | `GPIO 18` | `MOSFET_ACTIVE_LOW = false` |
| Kamera OV3660/OV2640 | ESP32-CAM | AI-Thinker pins | `FRAMESIZE_VGA`, `CAM_NAME = "top"` |
