# Konteks.md — Smart Kotak Amal (Team BesokKamis)

Ringkasan lengkap proyek untuk melanjutkan pekerjaan di Claude CLI. Baca file ini dulu, lalu `CLAUDE.md` (aturan kerja
repo) dan folder `docs/`. Diperbarui 7 Desember 2026 sesuai isi kode di repo.

---

## 1. Proyek ini apa

**Smart Kotak Amal**: kotak amal masjid berbasis ESP32 yang menghitung dan mencatat setiap donasi secara otomatis.

- **Masalah (isu sosial):** isi kotak amal dihitung manual oleh takmir/pengurus, lambat, rawan salah hitung, kurang
  transparan bagi jamaah, dan kotak amal sering dicuri/dibobol.
- **Solusi:**
  - Uang kertas dibaca nominalnya oleh AI.
  - Koin Rp100-Rp1.000 dikenali acceptor CH-926 lewat lubang koin sendiri.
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

### Sudah diputuskan / sudah diimplementasi
| Bagian | Keadaan sekarang |
|---|---|
| Badan kotak | Akrilik 3 mm (atau PVC foam), 200 × 250 × 350 mm. Ruang atas, ruang baca, brankas bawah, kompartemen elektronik di belakang |
| Ruang baca | Uang jatuh dari celah atas ke **nampan hitam doff**, terdeteksi satu IR FC-51. LED putih lewat MOSFET D4184 menerangi ruang baca, ESP32-CAM di atas nampan mengambil satu foto per donasi |
| Servo | **MG996R** memiringkan nampan (`TRAY_FLAT` 180° → `TRAY_DUMP` 90°) agar uang turun ke brankas. **Servo kedua** menutup celah atas selama nampan miring. Foto ulang/goyang nampan **belum** diimplementasi |
| Pembaca nominal | **ESP32-CAM + YOLO26n (ONNX)**. Model aktif `uang_kertas_kotak_v3.onnx` (7 kelas uang kertas `k1000 … k100000`, fine-tune dengan foto kotak sendiri; koin tidak dibaca kamera). Ambang yakin 0,65; status per foto `ok` / `ragu` / `kosong`; total terkumpul hanya menjumlah status `ok`. Gemini Decision belum diimplementasi |
| Koin | Lubang koin sendiri dengan acceptor **CH-926**: jumlah pulsa menentukan nominal (tabel `COINS` di firmware), koin langsung jatuh ke tempat koin tanpa foto, dikirim lewat `POST /coin`. Pemilah koin mekanis tidak dibuat |
| Model keamanan | **Random Forest 4 kelas** (`Normal`, `Diguncang`, `Diangkat`, `Terguling`) dari 10 fitur MPU6050 per detik (window 50 sampel @50 Hz). MPU6050 dan buzzer sudah terpasang |
| Respons aktuator | Kelas bahaya dengan confidence ≥ 0,65 dua kali berturut-turut → buzzer GPIO 4 (pola per kelas) + LCD `PERINGATAN! / Kotak <Kelas>`. Mati setelah 2× `Normal` atau server diam > 10 detik. Fitur dilewati saat servo bergerak |
| Kepenuhan | Dua VL53L0X: tempat uang kertas (kalibrasi: kosong 180 mm, penuh 40 mm) dan tempat koin (**belum dikalibrasi**); ≥ 90% → LCD `KOTAK PENUH` atau `KOIN PENUH / Hubungi pengurus` |
| Komunikasi | HTTP melalui Wi-Fi lokal: ESP32-CAM `POST /capture?cam=top`, ESP32 utama `POST /mpu/predict`, `POST /coin`, dan `GET /lcd`; dashboard `GET /dashboard.json`, `GET /mpu/history`. MQTT tidak dipakai |
| Server & inference | `server.py` (Python `http.server`, port 8000) di **laptop** menjalankan kedua model; bukan FastAPI, bukan di ESP32 |
| Penyimpanan | File di `hasil/` (tidak di-commit): `log.txt` (deteksi uang), `mpu_log.txt`, `latest.json`, `total.json`, foto berkotak; foto asli di `photos/`. Belum ada SQLite dan belum ada antrean offline di ESP32 |
| Dashboard | Streamlit `dashboard.py`: satu halaman untuk pengurus, data live dari `server.py` (refresh 1 detik): infak, status kotak, isi brankas, alarm, cek foto ragu, pengeluaran, riwayat. Mode Simulasi dan tab evaluasi model sudah dihapus (commit `8c1c08f`). Tidak memakai LLM (bagian I guideline opsional, tidak diambil) |
| Kredensial | Wi-Fi dan alamat server bisa diatur dari HP lewat portal WiFiManager (`firmware/*/wifi_setup.h`); nilai awalnya di `firmware/*/secrets.h` (diabaikan git; template `secrets.example.h`). Password lama masih ada di riwayat git repo publik, jadi password hotspot sebaiknya diganti |

### Sudah dikonfirmasi tim (tidak perlu diubah)
- YOLO untuk deteksi uang dan inference di laptop (bukan Edge Impulse) dianggap sudah boleh.
- Biaya alat tambahan dianggap masih dalam batas.

---

## 4. Hardware dan pin (ESP32 DevKit V1, sesuai `firmware/esp32_main/esp32_main.ino`)

| Komponen | Pin / catatan |
|---|---|
| IR FC-51 (uang masuk) | GPIO 5, interrupt `FALLING` |
| Buzzer | GPIO 4 |
| Servo nampan MG996R | GPIO 17 (daya dari rel 5V 3A, bukan dari ESP32) |
| Servo penutup celah | GPIO 13 |
| MOSFET D4184 → LED ruang baca | GPIO 18 |
| Trigger ke ESP32-CAM | GPIO 16 → IO13 CAM (GND disatukan) |
| MPU6050 (0x68), VL53L0X uang (0x30), VL53L0X koin (0x31), LCD 16x2 I2C (0x27/0x3F) | Satu bus: SDA 21, SCL 22 |
| XSHUT VL53L0X uang / koin | GPIO 26 / GPIO 25 (kedua sensor dinyalakan satu per satu saat boot agar alamatnya bisa dibedakan) |
| CH-926 COIN (pulsa) | GPIO 27; daya CH-926 12V, GND disatukan |
| ESP32-CAM | AI-Thinker, JPEG VGA 640×480, `CAM_NAME = "top"`; setelan kamera (brightness, exposure, flip, dll.) diubah lewat Serial dan disimpan di flash |
| Daya | Adaptor 5V 3A |

Skema rangkaian: `docs/Skema_Rangkaian.svg` / `.png`.
Laptop: RTX 2050 (4 GB VRAM), RAM 24 GB.

---

## 5. Isi repo saat ini

```text
README.md, CLAUDE.md, Konteks.md
ai/
  money/                         # deteksi uang dari foto: predict.py + models/*.onnx
  mpu6050/                       # train.py, predict.py, models/*.joblib + laporan evaluasi
  requirements.txt, setup.bat    # dependency dan setup environment
data/                            # fitur dan sampel 50 Hz sebelum cleaning + logbook.csv
data_bersih/                     # fitur dan sampel 50 Hz setelah cleaning + ringkasan_cleaning.csv
docs/                            # HOW_TO_USE, alur workflow, laporan, skema rangkaian, naskah video, guideline SIC
firmware/esp32_main/esp32_main.ino  # ESP32 utama (+ secrets.example.h)
firmware/esp32_cam/esp32_cam.ino    # ESP32-CAM: foto saat trigger, HTTP POST ke server (+ secrets.example.h)
scripts/                         # record, clean_data, uji_skenario, reset_data, hapus_sesi, hapus_kolom_orang
server.py                        # server HTTP: deteksi uang + klasifikasi MPU + endpoint dashboard
dashboard.py                     # dashboard Streamlit (live dari server.py)
photos/                          # foto hasil capture
```

Dataset scikit-learn memakai sepuluh fitur per detik dari `data_bersih/<Label>.csv`; sampel 50 Hz di subfolder `raw/`.
Model gerakan: `ai/mpu6050/models/mpu6050_rf.joblib`. ESP32 utama mengirim fitur per detik lewat HTTP ke `server.py`,
membaca respons prediksi, lalu mengendalikan buzzer dan LCD.

---

## 6. Status pekerjaan

- [x] Rancangan alat, maket pemilah koin, dan dokumentasi desain
- [x] Firmware ESP32 utama (IR, servo nampan + penutup celah, LED, VL53L0X, LCD, MPU6050, buzzer) dan ESP32-CAM
- [x] Model deteksi uang YOLO26n diekspor ke ONNX dan berjalan di `server.py` (laporan: `docs/Laporan_Modeling_Uang_YOLO.md`)
- [x] Data MPU6050 direkam: 725 baris fitur awal dan sampel sensor 50 Hz
- [x] Data dibersihkan ke data_bersih/: 636 baris fitur, empat kelas, 12 sesi
- [x] Model Random Forest scikit-learn dilatih dan dievaluasi dengan 3-fold split per sesi
- [x] Hasil evaluasi data bersih: accuracy 89,8%, macro F1 90,0%; confusion matrix tersimpan di ai/mpu6050/models/mpu6050_rf_evaluation.json
- [x] Inferensi MPU lewat HTTP/Wi-Fi sudah berjalan di perangkat (`hasil/mpu_log.txt` berisi ±10 ribu prediksi live sejak 30 Nov)
- [x] Hasil prediksi dikirim balik ke ESP32: buzzer dan LCD bereaksi
- [x] Dashboard Streamlit (`dashboard.py`): sensor real-time, prediksi, grafik historis, infak, pengeluaran, kontrol alarm (tanpa LLM, tanpa mode simulasi)
- [x] Kredensial Wi-Fi dipindah ke `secrets.h` (git-ignored)
- [x] Skema rangkaian (`docs/Skema_Rangkaian.*`), draf laporan .docx, naskah video, script uji skenario
- [ ] Jalankan `scripts/uji_skenario.py` di perangkat, isi tabel pengujian (bagian H) + foto/video bukti
- [ ] Lengkapi laporan (nama anggota, kampus, pembagian peran, foto wiring, screenshot) lalu rekam video demo 3-7 menit
- [ ] (Opsional) Pemilah koin mekanis, foto ulang saat ragu, antrean offline

Jadwal kelas SIC: 28 Nov Building Model - 29 Nov Evaluating - 5 Des ML + Sensor - 6 Des Visualization - 12 Des Edge AI - **14 Des deadline**.

---

## 7. Pembeda dari penelitian lain (ringkas)

Dari 25 jurnal rancang bangun (lihat paket `agent_riset_kotak_amal/`): hampir semua kotak amal pintar memakai sensor warna
TCS3200/TCS34725 dengan ambang manual dan mengirim total saldo ke Telegram. Pembeda kita:
1. Ruang baca tertutup dengan jarak dan cahaya tetap (sensor warna turun dari 100% ke 28,57% bila jarak berubah 0,5 cm).
2. Uang dibaca saat diam di nampan, lalu dibuang servo; bisa difoto ulang.
3. Uang terlipat/lecek (tidak diuji di 25 alat lain).
4. Kamera + AI di kotak amal (alat sejenis hanya ada untuk UMKM/mesin penjual).
5. Kertas + koin dalam satu kotak (rencana: pemilah koin beracuan dinding untuk memperbaiki koin tersangkut di Anggraini dkk., 2024; belum dibuat).
6. Pencatatan per donasi dengan foto bukti. 7. Deteksi gerakan mencurigakan berbasis ML (bukan ambang getar). 8. Antrean offline (rencana, belum dibuat).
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
- Jangan commit `.env`, `firmware/**/secrets.h`, dataset, model, atau API key.
- Pin firmware utama ada di firmware/esp32_main/esp32_main.ino; firmware kamera di firmware/esp32_cam/esp32_cam.ino.
- Utamakan yang selesai sebelum 14 Desember 2026.

#linux
cd ai && .venv/bin/python ../server.py
ai/.venv/bin/streamlit run dashboard.py


#windows
ai\.venv\Scripts\python server.py
ai\.venv\Scripts\python -m streamlit run dashboard.py

#Kalau mau reset dashboard (Windows)
ai\.venv\Scripts\python scripts/reset_data.py
konfirmasi reset dengan ketik 'reset'

# Kalau mau reset dashboard (Linux)
ai/.venv/bin/python scripts/reset_data.py
# konfirmasi reset dengan ketik 'reset'