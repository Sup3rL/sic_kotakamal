# Konteks.md — infaQu (Team BesokKamis)

Ringkasan lengkap proyek untuk melanjutkan pekerjaan di Claude CLI. Baca file ini dulu, lalu `CLAUDE.md` (aturan kerja
repo) dan folder `docs/`. Diperbarui 1 Januari 2027 sesuai isi kode di repo.

---

## 1. Proyek ini apa

**infaQu**: kotak amal masjid berbasis ESP32 yang menghitung dan mencatat setiap donasi secara otomatis. Fungsi utamanya
menghitung uang; alarm gerakan adalah pendukung.

- **Nama:** infaQu dipilih 1 Januari 2027. Nama sebelumnya Smart Kotak Amal (Stage 3) dan Kotak Amal Cerdas. Dashboard,
  firmware, dan laporan Stage 3 masih memakai nama lama.

- **Masalah (isu sosial):** isi kotak amal dihitung manual oleh takmir/pengurus, lambat, rawan salah hitung, kurang
  transparan bagi jemaah, dan kotak amal sering dicuri/dibobol.
- **Solusi:**
  - Uang kertas dibaca nominalnya oleh AI.
  - Koin Rp100-Rp1.000 dikenali acceptor CH-926 lewat lubang koin sendiri.
  - Setiap donasi dicatat (waktu, nominal, confidence, foto bukti) dan tampil real-time di dashboard.
  - Kepenuhan brankas dipantau, dan ada deteksi gerakan mencurigakan.
- Kotak dipasang diam di masjid (tidak dipindah-pindah), ukuran 20 × 25 × 35 cm (L × P × T).

### Dipakai untuk dua keperluan
1. **SIC (Samsung Innovation Campus) Batch 8**, tema Isu Sosial, tim **BesokKamis** (4 orang).
   - Stage 3 (IoT + AI): batas Study Case 14 Desember 2026, sudah lewat.
   - **Stage 4 (sekarang):** video Pitch dan PCA, batas kirim **Senin, 11 Januari 2027, 23.59 WIB**.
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
| Pembaca nominal | **ESP32-CAM + YOLO26n (ONNX)**. Model aktif `uang_kertas_kotak_v3.onnx` (7 kelas uang kertas `k1000 … k100000`, fine-tune dengan foto kotak sendiri; koin tidak dibaca kamera). Hasil pada 413 foto kotak: 410 benar, sebelumnya 324. Ambang yakin 0,65; status per foto `ok` / `ragu` / `kosong`; total terkumpul hanya menjumlah status `ok`. foto `ragu` dicek pengurus di dashboard. Gemini tidak dipakai untuk membaca uang |
| Koin | Lubang koin sendiri dengan acceptor **CH-926**: jumlah pulsa menentukan nominal (tabel `COINS` di firmware), koin langsung jatuh ke tempat koin tanpa foto, dikirim lewat `POST /coin`. Pemilah koin mekanis tidak dibuat |
| Model keamanan | **Random Forest 4 kelas** (`Normal`, `Diguncang`, `Diangkat`, `Terguling`) dari 10 fitur MPU6050 per detik (window 50 sampel @50 Hz), 50 pohon dengan kedalaman maksimal 10. Versi C-nya (`mpu_model.h`) dijalankan langsung oleh `esp32_main.ino`. MPU6050 dan buzzer sudah terpasang |
| Respons aktuator | Kelas bahaya dengan confidence ≥ 0,65 dua kali berturut-turut → buzzer GPIO 4 (pola per kelas) + LCD `PERINGATAN! / Kotak <Kelas>`. Mati setelah 2× `Normal` atau server diam > 10 detik. Fitur dilewati saat servo bergerak |
| Kepenuhan | Dua VL53L0X: tempat uang kertas (kalibrasi: kosong 180 mm, penuh 40 mm) dan tempat koin (**belum dikalibrasi**); ≥ 90% → LCD `KOTAK PENUH` atau `KOIN PENUH / Hubungi pengurus` |
| Komunikasi | HTTP melalui Wi-Fi lokal: ESP32-CAM `POST /capture?cam=top`, ESP32 utama `POST /mpu/predict`, `POST /coin`, dan `GET /lcd`; dashboard `GET /dashboard.json`, `GET /mpu/history`. MQTT tidak dipakai |
| Server & inference | `server.py` (Python `http.server`, port 8000) menjalankan model uang (YOLO); bukan FastAPI. Model gerakan berjalan di ESP32 main (`mpu_model.h`), jadi alarm tetap bekerja walaupun server atau Wi-Fi mati. ESP32 bisa memakai server di laptop (HTTP) atau server online (HTTPS); alamatnya diisi dari HP |
| Penyimpanan | File di `hasil/` (tidak di-commit): `log.txt` (deteksi uang), `mpu_log.txt`, `latest.json`, `total.json`, foto berkotak; foto asli di `photos/`. Belum ada SQLite dan belum ada antrean offline di ESP32 |
| Dashboard | Streamlit `dashboard.py` untuk pengurus, data live dari `server.py` (refresh default 2 detik): infak, status kotak, isi brankas, kosongkan kotak, alarm + notifikasi Web Push, cek foto ragu, pengeluaran + bukti, laporan Excel, riwayat, chatbot. `dashboard_jamaah.py` untuk jemaah (hanya membaca). Mode Simulasi dan tab evaluasi model sudah dihapus (commit `8c1c08f`). Chatbot LLM ada di halaman Tanya |
| Chatbot | `asisten.py` ("Tanya infaQu"): Gemini 3.5 Flash-Lite memilih maksud dan periode pertanyaan, Python yang menghitung. Sudah dipasang di dashboard pengurus (halaman Tanya), belum diuji dengan Gemini asli. Kunci API hanya di `.streamlit/secrets.toml` |
| Kredensial | Wi-Fi dan alamat server bisa diatur dari HP lewat portal WiFiManager (`firmware/*/wifi_setup.h`); nilai awalnya di `firmware/*/secrets.h` (diabaikan git; template `secrets.example.h`). Password lama masih ada di riwayat git repo publik, jadi password hotspot sebaiknya diganti |

### Sudah dikonfirmasi tim (tidak perlu diubah)
- YOLO untuk deteksi uang dan inference di laptop (bukan Edge Impulse) dianggap sudah boleh.
- Biaya alat tambahan dianggap masih dalam batas.

---

## 4. Hardware dan pin (ESP32 DevKit V1, sesuai `firmware/esp32_main/esp32_main.ino`)

| Komponen | Pin / catatan |
|---|---|
| IR FC-51 (uang masuk) | GPIO 5, interrupt `FALLING` |
| Buzzer SFM-27 (aktif, 3–24V) | GPIO 4 |
| Servo nampan MG996R | GPIO 17 (daya dari rel 5V 3A, bukan dari ESP32) |
| Servo penutup celah | GPIO 13 |
| MOSFET D4184 → LED ruang baca | GPIO 18 |
| Trigger ke ESP32-CAM | GPIO 16 → IO13 CAM (GND disatukan) |
| MPU6050 (0x68) | Bus I2C sendiri: SDA 19, SCL 23 |
| VL53L0X uang (0x30), VL53L0X koin (0x31), LCD 16x2 I2C (0x27/0x3F) | Satu bus: SDA 21, SCL 22 |
| XSHUT VL53L0X uang / koin | GPIO 26 / GPIO 25 (kedua sensor dinyalakan satu per satu saat boot agar alamatnya bisa dibedakan) |
| CH-926 COIN (pulsa) | GPIO 27; daya CH-926 12V, GND disatukan |
| Detektor listrik putus | GPIO 34 (ADC): OUT+ LM2596 #2 (5V) → 10k → GPIO 34 → 10k → 10k → GND |
| ESP32-CAM | AI-Thinker, JPEG VGA 640×480, `CAM_NAME = "top"`; setelan kamera (brightness, exposure, flip, dll.) diubah lewat Serial dan disimpan di flash |
| Daya | Adaptor 12V 8A → tiga LM2596 (5V): #1 servo MG996R, #2 kamera/LED/IR/SG90, #3 input UPS 18650. UPS memberi daya ESP32 utama, LCD, dan buzzer. CH-926 langsung 12V |

Skema rangkaian: `docs/Skema_Rangkaian.svg` / `.png`.
Laptop: RTX 2050 (4 GB VRAM), RAM 24 GB.

---

## 5. Isi repo saat ini

```text
README.md, CLAUDE.md, Konteks.md
ai/
  README.md                      # ringkasan semua AI
  money/                         # deteksi uang dari foto: predict.py + models/*.onnx
  mpu6050/                       # train.py, predict.py, ekspor_esp32.py, models/*.joblib + laporan evaluasi
  requirements.txt, setup.bat    # dependency dan setup environment
data/                            # fitur dan sampel 50 Hz sebelum cleaning + logbook.csv
data_bersih/                     # fitur dan sampel 50 Hz setelah cleaning + ringkasan_cleaning.csv
docs/                            # HOW_TO_USE, alur workflow, laporan, skema rangkaian, naskah video, guideline SIC
firmware/esp32_main/esp32_main.ino  # ESP32 utama (+ secrets.example.h)
firmware/esp32_main/mpu_model.h     # model gerakan versi C, dijalankan ESP32 main (dibuat otomatis)
firmware/esp32_cam/esp32_cam.ino    # ESP32-CAM: foto saat trigger, HTTP POST ke server (+ secrets.example.h)
scripts/                         # record, clean_data, uji_skenario, uji_asisten, reset_data, hapus_sesi, hapus_kolom_orang
server.py                        # server HTTP: deteksi uang + klasifikasi MPU + endpoint dashboard
dashboard.py                     # dashboard Streamlit (live dari server.py)
asisten.py                       # chatbot tanya jawab catatan kotak (halaman Tanya di dashboard pengurus)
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
- [x] Model diperkecil menjadi 50 pohon (1 Januari 2027): accuracy 89,6%, macro F1 89,9%; confusion matrix tersimpan di ai/mpu6050/models/mpu6050_rf_evaluation.json
- [x] Inferensi MPU lewat HTTP/Wi-Fi sudah berjalan di perangkat (`hasil/mpu_log.txt` berisi ±10 ribu prediksi live sejak 30 Nov)
- [x] Hasil prediksi dikirim balik ke ESP32: buzzer dan LCD bereaksi
- [x] Dashboard Streamlit (`dashboard.py`): sensor real-time, prediksi, grafik historis, infak, pengeluaran, kontrol alarm (tanpa mode simulasi)
- [x] Model uang dilatih ulang dengan 413 foto kotak (v3): 78,5% menjadi 99,3% pada foto kotak
- [x] Koin CH-926 dan dua VL53L0X sudah ada di firmware dan dashboard
- [x] Wi-Fi dan alamat server bisa diatur dari HP (WiFiManager)
- [x] Chatbot `asisten.py` selesai dan lolos 17 uji tanpa internet
- [x] Model gerakan versi C untuk ESP32 (`mpu_model.h`) sudah dibuat
- [x] Kredensial Wi-Fi dipindah ke `secrets.h` (git-ignored)
- [x] Skema rangkaian (`docs/Skema_Rangkaian.*`), draf laporan .docx, naskah video, script uji skenario
- [ ] Jalankan `scripts/uji_skenario.py` di perangkat, isi tabel pengujian (bagian H) + foto/video bukti
- [ ] Video Pitch dan PCA Stage 4
- [ ] Pasang chatbot ke dashboard, lalu uji dengan Gemini asli (`scripts/uji_asisten.py --gemini`)
- [x] Pakai `mpu_model.h` di `esp32_main.ino` supaya alarm tetap bekerja tanpa server
- [x] Firmware bisa tersambung ke server online (HTTPS) tanpa flash ulang saat alamat berubah
- [ ] Kalibrasi VL53L0X tempat koin
- [ ] Uji model uang dengan lembar uang lain yang belum pernah difoto
- [ ] Ganti nama menjadi infaQu di dashboard, portal Wi-Fi, dan LCD
- [ ] (Opsional) Foto ulang saat ragu, antrean offline untuk foto

Jadwal: batas kirim video Stage 4 **Senin, 11 Januari 2027, 23.59 WIB**.

---

## 7. Pembeda dari penelitian lain (ringkas)

Dari 25 jurnal rancang bangun (lihat paket `agent_riset_kotak_amal/`): hampir semua kotak amal pintar memakai sensor warna
TCS3200/TCS34725 dengan ambang manual dan mengirim total saldo ke Telegram. Pembeda kita:
1. Ruang baca tertutup dengan jarak dan cahaya tetap (sensor warna turun dari 100% ke 28,57% bila jarak berubah 0,5 cm).
2. Uang dibaca saat diam di nampan, lalu dibuang servo; bisa difoto ulang.
3. Uang terlipat/lecek (tidak diuji di 25 alat lain).
4. Kamera + AI di kotak amal (alat sejenis hanya ada untuk UMKM/mesin penjual).
5. Kertas + koin dalam satu kotak (koin lewat acceptor CH-926 dengan lubang sendiri).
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
- Jangan menebak API Gemini; cek dokumentasi resmi.
- Jangan commit `.env`, `firmware/**/secrets.h`, dataset, model, atau API key.
- Pin firmware utama ada di firmware/esp32_main/esp32_main.ino; firmware kamera di firmware/esp32_cam/esp32_cam.ino.
- Utamakan yang selesai sebelum 11 Januari 2027.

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