# Konteks.md — Smart Kotak Amal (Team BesokKamis)

Ringkasan lengkap proyek untuk melanjutkan pekerjaan di Claude CLI. Baca file ini dulu, lalu `CLAUDE.md` (aturan kerja
repo) dan folder `docs/`. Per 27 November 2026.

---

## 1. Proyek ini apa

**Smart Kotak Amal**: kotak amal masjid berbasis ESP32 yang menghitung dan mencatat setiap donasi secara otomatis.

- **Masalah (isu sosial):** isi kotak amal dihitung manual oleh takmir/pengurus, lambat, rawan salah hitung, kurang
  transparan bagi jamaah, dan kotak amal sering dicuri/dibobol.
- **Solusi:**
  - Uang kertas dibaca nominalnya oleh AI.
  - Koin Rp500/Rp1.000 dipilah mekanis berdasarkan ukuran.
  - Setiap donasi dicatat (waktu, nominal, confidence, foto bukti) dan tampil real-time di dashboard.
  - Kepenuhan brankas dipantau, dan ada deteksi gerakan mencurigakan.
- Kotak dipasang diam di masjid (tidak dipindah-pindah), ukuran 20 × 25 × 35 cm (L × P × T).

### Dipakai untuk dua keperluan
1. **Final project SIC (Samsung Innovation Campus) Batch 8, Stage 3 (IoT + AI)**, tema Isu Sosial, tim **BesokKamis** (4 orang).
   Deadline Study Case: **14 Desember 2026**. Yang dikumpulkan: kode, prototipe hardware, video demo 3–7 menit, laporan .docx.
2. **Tugas Metodologi Riset** (UTS sampai BAB 1, fokus IoT). Judul:
   *"Rancang Bangun Smart Kotak Amal Berbasis Internet of Things untuk Monitoring dan Penghitungan Otomatis Donasi Uang Rupiah
   Menggunakan ESP32"*. Paper rujukan utama: Anggraini, Zulkifli, Hakiem (2024), MATRIK 24(1), DOI 10.30812/matrik.v24i1.4209.

---

## 2. Syarat guideline Study Case Stage 3 (yang harus dipenuhi)

- Model AI berbasis ML, bukan rule-based. **Bagian E: wajib scikit-learn atau Edge Impulse (khusus vision/edge).**
  Halaman awal membolehkan "tool ML lain yang relevan" → status YOLO harus dikonfirmasi ke mentor.
- Minimal **3 kelas**; dataset real dari sensor, **minimal 150 baris, CSV berlabel**.
- Tahapan: collect, clean, label, split, train/test, evaluasi.
- Metrik: **accuracy, precision, recall/F1, confusion matrix**.
- Pipeline: sensor → kirim data (MQTT/HTTP/Serial) → prediksi → aktuator (LED/buzzer/relay/OLED) + dashboard.
- Dashboard: data sensor real-time, hasil prediksi, minimal 1 grafik historis, **bisa jalan tanpa MQTT (simulation mode)**.
- Kit: ESP32, sensor, aktuator, breadboard, jumper. Biaya alat tambahan maks. Rp1.000.000.
- LLM opsional; sistem inti harus tetap jalan tanpa LLM/internet; API key tidak boleh masuk kode/laporan.

---

## 3. Keputusan desain

### Sudah diputuskan
| Bagian | Keputusan |
|---|---|
| Badan kotak | Akrilik 3 mm (atau PVC foam), 200 × 250 × 350 mm. Ruang atas, ruang baca, brankas bawah, kompartemen elektronik di belakang |
| Ruang baca uang kertas | Uang jatuh dari celah atas (80 × 5 mm) ke **nampan hitam doff** (134 × 160 mm, bibir kiri/kanan/belakang). Kamera ±12 cm di atas, LED putih + kertas kalkir |
| Servo | **SG90** mengangkat **sisi belakang** nampan ±55° (engsel di depan) → uang meluncur ke brankas → nampan turun. Juga menggoyang nampan untuk foto ulang |
| Koin | Hanya **Rp500 (27,2 mm) dan Rp1.000 (24,1 mm)**, dipilah mekanis (koin lama yang mirip sudah ditarik BI, PBI 14/2023). Koin tidak difoto |
| Pemilah koin (dipilih sementara, belum diuji) | **Opsi A + corong C1**: celah koin 40 × 5 mm di panel depan, corong, rel turun ±25° dan **miring 15° ke dinding acuan**, celah persegi diukur dari dinding: **24,8 mm → Rp1.000** (mm 55–85), **28 mm → Rp500** (mm 103–137), ujung rel → lain. IR FC-51 di tiap saluran (3 buah). Opsi B (koin menggelinding berdiri, jendela di dinding) adalah cadangan |
| Kepenuhan | VL53L0X di langit-langit brankas, alert di 80% |
| Komunikasi saat ini | HTTP melalui Wi-Fi lokal: ESP32-CAM `POST /capture?cam=top`, ESP32 utama `POST /mpu/predict`, LCD `GET /lcd`; MQTT belum digunakan |
| Penyimpanan | SQLite di laptop (server satu-satunya penulis), tabel `donasi`, `alert`, `status`, `rekonsiliasi`; antrean offline di LittleFS ESP32 |
| Inference | Di **laptop** (FastAPI), bukan di ESP32 |

### Belum diputuskan (tanyakan ke pengguna sebelum mengubah banyak kode)
1. **Pembaca nominal uang kertas:**
   - (a) **ESP32-CAM + YOLO** (kode sekarang): YOLO26n, imgsz 640, 8 kelas `k1000 k2000 k5000 k10000 k20000 k50000 k100000 lain`,
     `fliplr=0`, ambang 0,85 → goyang + foto ulang → (Gemini Decision 1, belum diimplementasi) → `unknown`.
     Kelebihan: uang terlipat. Risiko: YOLO (Ultralytics) belum tentu diterima guideline.
   - (b) **Sensor warna TCS34725 + scikit-learn** (Random Forest dari fitur RGB/Clear selama uang lewat, + kelas `tidak_dikenal`).
     Kelebihan: persis syarat guideline (CSV, scikit-learn). Risiko: uang terlipat sulit, sensitif jarak.
2. **Model keamanan:** usulan mengganti Isolation Forest (2 kelas) dengan **Random Forest 4 kelas**
   (`aman`, `guncang`, `angkat`, `congkel`) dari MPU6050 (window 50 sampel @50 Hz → 24 fitur). Ini model scikit-learn
   yang memenuhi semua syarat wajib. MPU6050 dan buzzer **belum dibeli**.
3. Pertanyaan ke mentor (sudah disiapkan): YOLO diterima atau tidak; dua model dinilai atau cukup satu; dataset foto vs CSV;
   inference di laptop cukup atau wajib di ESP32; cakupan batas biaya.

---

## 4. Hardware dan pin (ESP32 DevKit WROOM)

| Komponen | Pin / catatan |
|---|---|
| IR FC-51 celah kertas 1 / 2 | GPIO34 / GPIO35 |
| IR FC-51 saluran koin Rp1.000 / Rp500 / lain | GPIO32 / GPIO33 / GPIO25 |
| Servo SG90 | GPIO26 |
| Buzzer (belum dibeli) | GPIO23 |
| LED hijau / merah | GPIO14 / GPIO13 |
| LED putih ruang baca | GPIO19 lewat MOSFET |
| Trigger ke ESP32-CAM | GPIO27 → GPIO13 CAM (GND disatukan) |
| OLED SSD1306 (0x3C) + MPU6050 (0x68, belum dibeli) | SDA 21, SCL 22 |
| VL53L0X (0x29) | Bus I2C kedua: SDA 16, SCL 17 |
| ESP32-CAM | AI-Thinker, kamera **OV3660** (vflip aktif), VGA 640×480, mode dataset di browser |
| Daya | Adaptor 5V 3A, kapasitor 470–1000 µF dekat servo |

Firmware utama mendeteksi MPU6050 melalui I2C saat boot.
Laptop: RTX 2050 (4 GB VRAM), RAM 24 GB.

---

## 5. Isi repo saat ini

```text
README.md, CLAUDE.md, Konteks.md
ai/
  money/                         # deteksi uang dari foto: predict.py + models/*.onnx
  mpu6050/                       # train.py, predict.py, models/*.joblib + laporan evaluasi
  requirements.txt, setup.bat    # dependency dan setup environment
data/                            # fitur dan sampel 50 Hz sebelum cleaning
data_bersih/                     # fitur dan sampel 50 Hz setelah cleaning
docs/                            # HOW_TO_USE, guideline SIC, dokumen alur dataset
firmware/esp32_main/esp.ino      # ESP32 utama
firmware/esp32_cam/cam.ino       # kamera dan HTTP POST foto
firmware/tests/ir_test.ino       # uji sensor IR
scripts/                         # record, cleaning, dan utilitas dataset
server.py, photo_receiver.py     # server deteksi uang + MPU dan receiver foto lama
photos/                          # foto hasil capture
```

Dataset scikit-learn menggunakan sepuluh fitur per detik dari data_bersih/<Label>.csv. Sampel 50 Hz berada di subfolder raw/. Model klasifikasi gerakan disimpan di ai/mpu6050/models/mpu6050_rf.joblib. ESP32 utama mengirim fitur per detik lewat HTTP ke server.py; inferensi dan hasil terbaru berada di laptop, belum mengendalikan aktuator.

---

## 6. Status pekerjaan

- [x] Rancangan alat, maket pemilah koin, dan dokumentasi desain
- [x] Firmware ESP32 utama dan ESP32-CAM tersedia di folder firmware
- [x] Data MPU6050 direkam: 725 baris fitur awal dan sampel sensor 50 Hz
- [x] Data dibersihkan ke data_bersih/: 636 baris fitur, empat kelas, 12 sesi
- [x] Model Random Forest scikit-learn dilatih dan dievaluasi dengan 3-fold split per sesi
- [x] Hasil evaluasi data bersih: accuracy 89,8%, macro F1 90,0%; confusion matrix tersimpan di ai/mpu6050/models/mpu6050_rf_evaluation.json
- [ ] Uji inferensi MPU melalui HTTP/Wi-Fi dengan ESP32 dan MPU6050 di perangkat
- [ ] Kirim hasil prediksi kembali ke ESP32 untuk respons aktuator
- [x] Dashboard Streamlit (`dashboard.py`): sensor real-time, prediksi, grafik historis, evaluasi model, simulation mode, AI Assistant LLM opsional
- [ ] Validasi tambahan dengan operator/sesi baru dan dokumentasikan skenario uji
- [ ] Laporan akhir .docx dan video demo 3-7 menit

Jadwal kelas SIC: 28 Nov Building Model - 29 Nov Evaluating - 5 Des ML + Sensor - 6 Des Visualization - 12 Des Edge AI - **14 Des deadline**.

---

## 7. Pembeda dari penelitian lain (ringkas)

Dari 25 jurnal rancang bangun (lihat paket `agent_riset_kotak_amal/`): hampir semua kotak amal pintar memakai sensor warna
TCS3200/TCS34725 dengan ambang manual dan mengirim total saldo ke Telegram. Pembeda kita:
1. Ruang baca tertutup dengan jarak dan cahaya tetap (sensor warna turun dari 100% ke 28,57% bila jarak berubah 0,5 cm).
2. Uang dibaca saat diam di nampan, lalu dibuang servo; bisa difoto ulang.
3. Uang terlipat/lecek (tidak diuji di 25 alat lain).
4. Kamera + AI di kotak amal (alat sejenis hanya ada untuk UMKM/mesin penjual).
5. Kertas + koin dalam satu kotak, pemilah koin beracuan dinding (memperbaiki koin tersangkut di Anggraini dkk., 2024).
6. Pencatatan per donasi dengan foto bukti. 7. Antrean offline.
Bukan pembeda: ESP32/IoT/Telegram, sensor kepenuhan, keamanan getar/RFID/GPS, arsitektur ESP32-CAM → komputer.
Perlu dicek full text: Hidayahtullah & Irawan (2025, kotak amal + pengenalan gambar) dan Fitra & Khair (2026, ESP32-CAM + CNN).
DOI tidak terdaftar: Gushardi & Faiza (2022), Hidayat dkk. (2026), Simorangkir & Gea (2025).

---

## 8. Dokumen dan artifact terkait (claude.ai, milik pengguna)

- Model 3D lengkap + simulasi: https://claude.ai/artifact/1enxFtaLRYgHddDUFEKvno
- Simulator pemilah koin: https://claude.ai/artifact/GRHycXkyPeG8MYc2XjRP7G
- Analisis kesesuaian guideline: https://claude.ai/artifact/95CvGyeokMrCo8Mji9BstW
- Rancangan alat (doc): https://claude.ai/artifact/MCRzmZfZxm66uS5PZnCJum
- Rancangan detail model AI (doc): https://claude.ai/artifact/3efW8EYyqdLLFoZyiaqj2S
Dokumen alur pengumpulan dan cleaning dataset: docs/Alur_Pengumpulan_dan_Cleaning_Dataset.docx. File lain: Word rancangan tim (`Smart_Kotak_Amal_Team_BesokKamis.docx`), tugas F.R.I.N + BAB 1
(`Tugas_FRIN_BAB1_Smart_Kotak_Amal.docx`), potongan board opsi A (`potongan_board_opsi_A.pdf`).

---

## 9. Cara kerja dengan pengguna

- Bahasa Indonesia yang natural; istilah teknis tetap bahasa Inggris (singkatan dijelaskan kepanjangannya).
- Pengguna sering mengubah desain. Sebelum mengubah banyak file, pastikan keputusan terbaru (bagian 3).
- Jangan menebak API Gemini Decision; cek dokumentasi resmi.
- Jangan commit `.env`, `firmware/**/config.h`, dataset, model, atau API key.
- Pin firmware utama ada di firmware/esp32_main/esp.ino; pin uji IR ada di firmware/tests/ir_test.ino.
- Utamakan yang selesai sebelum 14 Desember 2026.


ai/.venv/bin/python server.py