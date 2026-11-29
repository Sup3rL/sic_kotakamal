# Edge Impulse (Opsi Kedua — On-Device ESP32)

Folder ini berisi dataset **50 Hz** hasil konversi dari `data_bersih/raw/` yang sudah siap di-upload ke **Edge Impulse Studio**, beserta contoh sketch untuk menanamkan (*embed*) model hasil export ke ESP32.

> Catatan: Jalur utama proyek saat ini tetap menggunakan `scikit-learn` (`ai/mpu6050/` + `server.py`). Folder `edge_impulse/` disiapkan sebagai opsi kedua jika ingin menjalankan klasifikasi gerakan **langsung di ESP32** (*on-device*).

---

## 1. Isi Folder

```text
edge_impulse/
├── README.md                              # panduan ini
├── prepare_dataset.py                     # generator CSV dari data_bersih/raw/
├── dataset/
│   ├── training/                          # 2 sesi per kelas (kosong & penuh)
│   └── testing/                           # 1 sesi per kelas (setengah)
└── esp32_ei_infer_example/
    └── esp32_ei_infer_example.ino         # contoh sketch inferensi di ESP32
```

### Kenapa tidak upload `data_bersih/raw/*.csv` langsung?
`prepare_dataset.py` menyiapkan file agar langsung cocok dengan parser **Edge Impulse**:
1. Hanya menyisakan 7 kolom numerik: `timestamp,ax,ay,az,gx,gy,gz` (`timestamp` dimulai dari `0` ms per file).
2. Memecah sesi `Normal` di setiap celah potongan servo (~3,5 detik) agar tidak ada lonjakan waktu di dalam satu file time-series.
3. Memakai format nama file `<Label>.<sesi>_<seg>.csv` (mis. `Normal.s01_01.csv`) supaya Edge Impulse otomatis mengenali labelnya.
4. Memisahkan `training/` (`s01, s03, s04, s06, s07, s09, s10, s12`) dan `testing/` (`s02, s05, s08, s11`) berdasarkan sesi supaya tidak ada kebocoran data.

Jika nanti Anda merekam sesi baru dan menjalankan ulang `scripts/clean_data.py`, perbarui folder `dataset/` dengan:

```bash
python edge_impulse/prepare_dataset.py
```

---

## 2. Upload & Latih Model di Edge Impulse Studio

1. Buka [studio.edgeimpulse.com](https://studio.edgeimpulse.com) dan buat project baru (mis. `kotak_amal_mpu6050`).
2. Masuk ke **Data acquisition** → klik **Upload data**:
   - **Training set**: pilih semua file di `edge_impulse/dataset/training/`, pilih **Training**, dan pada Label pilih **Infer from filename**.
   - **Testing set**: pilih semua file di `edge_impulse/dataset/testing/`, pilih **Testing**, dan pada Label pilih **Infer from filename**.
3. Masuk ke **Impulse design → Create impulse**:
   - **Time series data**:
     - Window size: `1000` ms (1 detik — seluruh segmen di `dataset/` berdurasi ≥ 1,28 detik sehingga bisa dipakai semua).
     - Window increase: `500` ms (atau `1000` ms jika ingin tanpa tumpang tindih).
     - Frequency: `50` Hz.
   - **Processing block**: tambahkan **Spectral Analysis** (untuk sinyal accelerometer + gyroscope).
   - **Learning block**: tambahkan **Classification**.
   - Klik **Save Impulse**.
4. Buka **Spectral features** → klik **Save parameters** → **Generate features**.
5. Buka **Classifier** → klik **Start training**.
6. Buka **Model testing** → klik **Classify all** untuk mendapatkan **Accuracy**, **Precision/Recall/F1**, dan **Confusion Matrix** pada data `testing/`.

---

## 3. Cara Export & Embed ke ESP32 (Arduino IDE)

### Langkah A — Export dari Edge Impulse Studio
1. Buka menu **Deployment**.
2. Pilih **Arduino library** (di bagian *Build firmware / Library*).
3. (Disarankan) Aktifkan **EON Compiler** agar pemakaian RAM/Flash di ESP32 lebih kecil.
4. Klik **Build** lalu simpan file `.zip` yang terunduh.

### Langkah B — Pasang Library di Arduino IDE
1. Buka **Arduino IDE**.
2. Pilih menu **Sketch → Include Library → Add .ZIP Library...**
3. Pilih file `.zip` hasil export Edge Impulse tadi.
4. Cek nama header library-nya lewat **File → Examples** atau **Sketch → Include Library** (biasanya `<nama_project_inferencing.h>`).

### Langkah C — Uji Mandiri di ESP32
1. Buka [esp32_ei_infer_example/esp32_ei_infer_example.ino](esp32_ei_infer_example/esp32_ei_infer_example.ino).
2. Sesuaikan baris `#include <kotak_amal_mpu6050_inferencing.h>` dengan nama header library Anda.
3. Pilih board **ESP32 Dev Module** (atau **DOIT ESP32 DEVKIT V1**), pilih port COM, lalu **Upload**.
4. Buka **Serial Monitor (115200 baud)** dan coba diamkan, guncang, angkat, serta gulingkan kotak untuk melihat hasil klasifikasi live di ESP32.

---

## 4. Cara Menggabungkan ke `firmware/esp32_main/esp.ino`

Jika ingin memakai model Edge Impulse langsung di firmware utama ([firmware/esp32_main/esp.ino](../firmware/esp32_main/esp.ino)):

1. Tambahkan `#include <nama_project_inferencing.h>` di bagian atas `esp.ino`.
2. Di `sampleMotion()` (yang sudah berjalan di 50 Hz dengan skala `±4 g` dan `±500 deg/s` yang sama), simpan 6 nilai (`ax, ay, az, gx, gy, gz`) ke array `float eiBuffer[EI_CLASSIFIER_DSP_INPUT_FRAME_SIZE]`.
3. Saat buffer penuh (`EI_CLASSIFIER_DSP_INPUT_FRAME_SIZE`, sekitar 1 detik untuk window `1000 ms`):
   - **Lewati inferensi jika `millis() < servoBusyUntil`** agar getaran motor servo tidak salah terdeteksi sebagai `Diguncang`.
   - Jika aman, panggil `numpy::signal_from_buffer(...)` dan `run_classifier(&signal, &result, false)`.
4. Ambil kelas dengan probabilitas tertinggi; jika bukan `Normal` dan melewati ambang confidence (mis. `>= 0.75`), aktifkan aktuator (LED/buzzer) dan kirim event ke server/dashboard jika diperlukan.
