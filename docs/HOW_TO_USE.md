# Panduan Penggunaan — infaQu

Dokumen ini menjelaskan cara menjalankan infaQu: pembacaan uang dari kamera, pencatatan koin, deteksi gerakan, dan
dashboard. Penjelasan AI-nya ada di [ai/README.md](../ai/README.md). Nama Wi-Fi portal dan tulisan di LCD masih memakai
"Kotak Amal" karena firmware belum diganti. Instruksi tersedia untuk **Linux (Arch)** dan **Windows**.

---

## 1. Gambaran alur

```
Deteksi uang:
ESP32-CAM foto → POST http://<ip-laptop>:8000/capture?cam=top
   → server.py → model uang kertas (uang_kertas_kotak_v3.onnx) → simpan hasil foto dan log

Klasifikasi MPU6050:
MPU6050 → ESP32 main → HTTP POST /mpu/predict lewat Wi-Fi
   → server.py → model gerakan (mpu6050_rf.joblib) → terminal, browser, dan hasil/mpu_log.txt

Koin (tanpa AI):
CH-926 → jumlah pulsa → ESP32 main → HTTP POST /coin → server.py → total infak
```

Kedua model berjalan di proses `server.py` yang sama. ESP32-CAM mengirim foto uang dan ESP32 main
mengirim fitur MPU lewat HTTP. Hasil prediksi MPU tampil di terminal server, halaman browser, dan
dibaca kembali oleh `esp32_main.ino` untuk mengendalikan **buzzer alarm (`GPIO 4`)** serta peringatan di **LCD 16x2**.

---

## 2. Struktur folder

```
sic_kotakamal/
├── firmware/
│   ├── esp32_cam/esp32_cam.ino          # firmware ESP32-CAM (kirim foto ke server)
│   ├── esp32_main/esp32_main.ino  # firmware ESP32 main (sensor, servo, trigger, buzzer, LCD)
│   └── esp32_main/mpu_model.h     # model gerakan versi C, dibuat train.py, dijalankan ESP32 main
├── data/                          # dataset MPU6050 mentah & fitur sebelum cleaning
├── data_bersih/                   # dataset hasil cleaning (untuk train.py)
├── scripts/                       # perekaman, cleaning, dan utilitas dataset
├── docs/                          # panduan, alur data, laporan, dan guideline
├── server.py          # server AI: terima foto + deteksi otomatis
├── dashboard.py       # dashboard Streamlit (data live dari server.py)
├── asisten.py         # tanya jawab catatan kotak lewat Gemini, halaman Tanya di dashboard pengurus (lihat ASISTEN.md)
├── ai/
│   ├── money/
│   │   ├── predict.py  # deteksi uang dari foto
│   │   └── models/     # uang_kertas_kotak_v3.onnx (dipakai server.py), uang_kertas_kotak_v2.onnx (cadangan), uang_kertas_kotak_v1.onnx, uang_kertas_v2.onnx, uang_v2.onnx (12 kelas, default CLI)
│   ├── mpu6050/        # train.py, predict.py, ekspor_esp32.py, models/*.joblib + laporan evaluasi
│   ├── requirements.txt
│   ├── setup.bat       # setup sekali (Windows)
│   └── README.md       # dokumentasi teknis ai/
├── photos/            # foto asli dari kamera (photos/<cam>/<waktu>.jpg)
├── hasil/             # output AI (dibuat otomatis)
└── .gitignore
```

---

## 3. Prasyarat

- Python 3.12+ (untuk membuat venv)
- ESP32-CAM (AI-Thinker), sudah terisi `firmware/esp32_cam/esp32_cam.ino`
- ESP32 main dengan `firmware/esp32_main/esp32_main.ino` yang mengirim fitur MPU melalui HTTP
- Laptop dan kedua ESP32 terhubung ke **jaringan Wi-Fi yang sama** (2.4 GHz)

---

## 4. Setup (sekali saja)

### Linux (Arch)

```bash
cd path/ke/sic_kotakamal/ai
python -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Jika muncul error `libGL.so.1` saat import `cv2`:

```bash
sudo pacman -S libglvnd mesa
```

### Windows

```bash
cd C:\Users\mutaq\Documents\code\SIC\sic_kotakamal\ai
setup.bat
```

---

## 5. Atur Wi-Fi dan IP server di firmware

1. Cek IP laptop di jaringan yang dipakai ESP32:
   - **Arch:** `ip addr` → IP di interface Wi-Fi/Ethernet
   - **Windows:** `ipconfig` → **Wireless LAN adapter Wi-Fi → IPv4 Address**
2. Pasang library **WiFiManager** (tzapu) lewat Library Manager Arduino IDE.
3. Nilai awal Wi-Fi dan alamat server disimpan di `secrets.h`, **bukan** di file `.ino`, supaya password tidak
   ikut ter-upload ke GitHub (file ini diabaikan git). Di **masing-masing** folder
   `firmware/esp32_cam/` dan `firmware/esp32_main/`, salin `secrets.example.h` menjadi `secrets.h`,
   lalu isi dengan nilai yang sama:

   ```cpp
   #define SECRET_WIFI_SSID "nama-wifi"
   #define SECRET_WIFI_PASS "password-wifi"
   #define SECRET_SERVER    "http://<IP_LAPTOP>:8000"
   #define SECRET_PORTAL_PASS "password-portal"   // minimal 8 karakter
   ```

4. Flash ulang `firmware/esp32_cam/esp32_cam.ino` ke ESP32-CAM (Board: "AI Thinker ESP32-CAM", PSRAM enabled).
   Jika upload gagal: tahan **IO0**, tap **RST**, lepas IO0, lalu upload lagi.
5. Flash `firmware/esp32_main/esp32_main.ino` ke ESP32 utama.

### Ganti Wi-Fi atau IP server dari HP (tanpa flash ulang)

IP laptop bisa berubah jika ganti jaringan/restart. Atur ulang **kedua** ESP lewat HP, satu per satu:

| Perangkat | Nama Wi-Fi portal | Cara membuka portal secara manual |
|---|---|---|
| ESP32 utama | `KotakAmal-Utama` | tahan tombol **BOOT** 3 detik, atau ketik `w` di Serial Monitor |
| ESP32-CAM | `KotakAmal-Kamera` | ketik `wifi` di Serial Monitor |

1. Portal terbuka sendiri jika Wi-Fi belum pernah diatur. Kalau sudah diatur, ESP32 utama hanya mencoba
   tersambung lagi tiap 15 detik, jadi buka portalnya secara manual. ESP32-CAM tidak punya tombol, jadi portalnya
   juga terbuka sendiri jika 5 menit setelah menyala belum pernah tersambung.
2. Di HP, sambungkan ke Wi-Fi portal. Password-nya `SECRET_PORTAL_PASS` (tanpa diisi: `kotakamal`).
3. Buka `http://192.168.4.1` jika halamannya tidak muncul sendiri, lalu pilih **Configure WiFi**.
4. Pilih Wi-Fi (2.4 GHz), isi password dan alamat server. IP saja cukup, mis. `192.168.1.10`. Jika hanya
   alamat server yang berubah, kosongkan SSID dan password. Tekan **Save**.

- Portal menutup sendiri setelah 2 menit tidak dipakai, lalu ESP mencoba Wi-Fi tersimpan lagi.
- Setelan dari HP **mengalahkan** `secrets.h`, juga setelah flash ulang. Untuk kembali memakai
  `secrets.h`: ketik `x` (ESP32 utama) atau `wifireset` (ESP32-CAM).
- Password bawaan `kotakamal` tertulis di repo publik. Ganti sebelum kotak dipasang di tempat umum.

---

## 6. Jalankan server AI

### Linux (Arch)

```bash
cd path/ke/sic_kotakamal/ai
.venv/bin/python ../server.py
```

### Windows

```bash
cd C:\Users\mutaq\Documents\code\SIC\sic_kotakamal\ai
.venv\Scripts\python ..\server.py
```

Biarkan terminal ini terbuka. Server memuat model uang dan model MPU sekaligus, lalu siap menerima
foto di port **8000** serta fitur MPU di `POST /mpu/predict`.

---

## 7. Prediksi MPU6050 melalui HTTP

Model gerakan ikut di-flash ke ESP32 main sebagai `mpu_model.h` (versi C dari `mpu6050_rf.joblib`). Firmware menghitung
sepuluh fitur dari MPU6050 setiap detik dan menebak gerakannya sendiri, jadi alarm tetap bekerja walaupun Wi-Fi atau
`server.py` mati. Fitur dan hasil tebakan tetap dikirim ke `POST /mpu/predict` untuk dashboard dan notifikasi
pengurus. Alamat server diisi lewat halaman Wi-Fi di HP: IP laptop, atau alamat server online (otomatis HTTPS). Tidak perlu membuka Serial Monitor atau menjalankan script MPU
terpisah. Saat operasi normal tidak perlu USB; USB hanya dipakai untuk flashing firmware atau
perekaman dataset secara terpisah.

Prediksi terbaru dapat dilihat di dashboard Streamlit (bagian 7a), halaman `http://localhost:8000`, atau sebagai JSON di
`http://localhost:8000/mpu/latest` (riwayat ±10 menit beserta fitur: `/mpu/history`). Riwayat prediksi tersimpan di `hasil/mpu_log.txt`.

ESP32 main juga membaca respons JSON dari `POST /mpu/predict` untuk menggerakkan aktuator keamanan:
- Jika prediksi bukan `Normal` dengan `confidence >= 0,65` muncul **2 detik berturut-turut**, **buzzer (`GPIO 4`)** berbunyi sesuai kelas (`Diguncang`: beep cepat, `Diangkat`: beep tegas berulang, `Terguling`: bunyi terus) dan LCD menampilkan `PERINGATAN! / Kotak <Kelas>`.
- Alarm mati kembali setelah `Normal` 2 detik berturut-turut (atau jika server tidak merespons >10 detik).
- Selama servo nampan/penutup lubang bergerak, pengiriman fitur MPU dilewati sementara agar getaran servo tidak memicu alarm palsu.

Jika firmware ESP32 main yang terpasang belum mengirim fitur MPU lewat HTTP, unggah ulang
`firmware/esp32_main/esp32_main.ino`. ESP32-CAM tidak perlu di-flash ulang untuk jalur MPU.

## 7a. Dashboard Streamlit

Jalankan dari root repository di terminal kedua (server.py harus sudah berjalan):

```bash
ai/.venv/bin/streamlit run dashboard.py        # Linux
ai\.venv\Scripts\streamlit run dashboard.py     # Windows
```

Browser terbuka di `http://localhost:8501`. Jika venv dibuat sebelum Streamlit masuk requirements,
jalankan ulang `pip install -r ai/requirements.txt`.

Dashboard membaca `GET /dashboard.json`, `GET /mpu/history`, `GET /donasi/history`, `GET /admin/state`,
dan `GET /ragu` dari server, diperbarui tiap 1 detik. Alamat server dan interval refresh diubah di panel
lipat **Pengaturan dashboard** (default `http://127.0.0.1:8000`). Data sensor hanya muncul jika ESP32 utama
menyala dan mengirim fitur ke `POST /mpu/predict`. Komunikasi memakai HTTP, jadi dashboard berjalan tanpa MQTT.

Dashboard berupa **satu halaman** untuk pengurus (tidak ada tab dan tidak ada mode simulasi):

| Bagian | Isi |
|---|---|
| Banner infak | Sisa saldo infak (angka besar), total infak terkumpul, dana teralokasi, infak hari ini |
| Status kotak | Prediksi model MPU6050 (Aman / diguncang / diangkat / terguling) + confidence, kemiringan, getaran, putaran |
| Isi uang kertas / isi koin | Persentase kepenuhan tiap tempat, masing-masing dari satu VL53L0X |
| Pengaturan Alarm | Saklar On/Off buzzer dan tombol **Hentikan alarm** (`/admin/buzzer/mute`, `/admin/buzzer/stop`) |
| Cek infak yang belum terbaca | Foto berstatus `ragu`; pengurus mengisi nominal lalu **Simpan hasil cek** |
| Pengeluaran & alokasi dana | Tabel pengeluaran + kategori, disimpan di `hasil/pengeluaran.json` dan `hasil/kategori.json` |
| Riwayat | Grafik gerakan 10 menit terakhir / infak 7 hari terakhir + aktivitas terakhir |
| Detail teknis (dropdown) | Detail 10 fitur sensor, foto deteksi terakhir, pengaturan dashboard |

Metrik evaluasi model (accuracy, precision, recall, F1, confusion matrix) tidak lagi tampil di dashboard;
lihat `ai/mpu6050/models/mpu6050_rf_evaluation.json` dan [Laporan_Modeling_MPU6050.md](Laporan_Modeling_MPU6050.md).

Dashboard berjalan di jaringan lokal tanpa internet. Chatbot `asisten.py` ada di halaman Tanya dashboard pengurus
(tombol bulat kanan bawah). Chatbot juga bisa dicoba lewat terminal, dengan `server.py` menyala. Pertanyaan bebas membutuhkan internet dan kunci Gemini, sedangkan perintah
`--cepat` tidak:

```powershell
ai\.venv\Scripts\python asisten.py --cepat ringkasan minggu_ini
ai\.venv\Scripts\python asisten.py "minggu lalu dapat berapa?"
```

Cara mengisi kunci dan memasangnya ada di [ASISTEN.md](ASISTEN.md).

## 7b. Uji skenario end-to-end (bagian H guideline)

Dengan `server.py` berjalan dan ESP32 utama terhubung, jalankan satu perintah per skenario dari root repo:

```bash
ai/.venv/bin/python scripts/uji_skenario.py Normal --durasi 20
ai/.venv/bin/python scripts/uji_skenario.py Diguncang --durasi 20
ai/.venv/bin/python scripts/uji_skenario.py Diangkat --durasi 20
ai/.venv/bin/python scripts/uji_skenario.py Terguling --durasi 20
```

Tekan Enter, lakukan gerakan selama durasi, lalu jawab pertanyaan pengamatan buzzer/LCD/dashboard.
Script menghitung persentase prediksi yang sesuai, confidence rata-rata, dan kapan alarm seharusnya menyala,
lalu menulis `docs/hasil_uji/uji_skenario.csv` dan `docs/hasil_uji/tabel_uji.md` untuk Bab 9 laporan.

### Opsional: Rekam dataset baru & latih ulang (lewat USB/COM)

Untuk operasi normal/prediksi live **tidak perlu kabel USB atau port COM** (cukup Wi-Fi). Perintah di bawah ini **hanya** jika ingin merekam sesi dataset baru (tutup Serial Monitor Arduino IDE dulu), membersihkan data, lalu melatih ulang model dari root proyek memakai venv AI:

#### Linux (Arch)

```bash
ai/.venv/bin/python scripts/record.py /dev/ttyUSB0 Diguncang s13 kosong --durasi 60
ai/.venv/bin/python scripts/clean_data.py
ai/.venv/bin/python ai/mpu6050/train.py
```

#### Windows

```powershell
ai\.venv\Scripts\python scripts\record.py COM7 Diguncang s13 kosong --durasi 60
ai\.venv\Scripts\python scripts\clean_data.py
ai\.venv\Scripts\python ai\mpu6050\train.py
```

Perintah `train.py` memperbarui `ai/mpu6050/models/mpu6050_rf.joblib` dan laporan evaluasi
`ai/mpu6050/models/mpu6050_rf_evaluation.json` dari `data_bersih/`. Script juga membuat ulang
`firmware/esp32_main/mpu_model.h`. Jalankan ulang `server.py` supaya model baru dipakai.

- `--pohon 500 --kedalaman 0`: melatih model besar yang lama, hanya untuk server.
- `--tanpa-header`: tidak membuat `mpu_model.h`.

---

## 8. Uji coba

1. Pastikan server sudah jalan (lihat log: `Server jalan. ...`).
2. Masukkan uang ke kotak (atau trigger manual / kirim `c` lewat Serial Monitor kamera).
3. ESP32-CAM mengambil foto dan mengirimnya → server langsung mendeteksi.
4. Perhatikan terminal server, akan tampil per baris, contoh:

   ```
   14:36:53 cam=top status=ok total=Rp100.000 n=1 k100000@0.92
   ```

5. Buka browser `http://localhost:8000` → menampilkan dashboard **AI Gerakan (MPU6050)** (kelas,
   confidence, 10 fitur terakhir, riwayat 15 prediksi) dan **AI Nominal Uang (Kamera)** + foto
   terakhir (live update tiap 1 detik via `/dashboard.json`).

### Mengatur kamera (kecerahan, eksposur, dll.)

Buka Serial Monitor ESP32-CAM (115200 baud). Perubahan langsung berlaku dan tersimpan walau kamera dimatikan.

| Perintah | Fungsi |
|---|---|
| `help` / `show` | daftar pengaturan dengan/tanpa penjelasan |
| `c` | ambil dan kirim foto |
| `reset` | kembali ke nilai bawaan |
| `brightness`, `contrast`, `saturation`, `level` + `-2..2` | kecerahan, kontras, warna, bias eksposur otomatis |
| `exposure 0..1200`, `gain 0..30` | eksposur/gain manual (mode otomatis ikut mati) |
| `autoexp 1`, `autogain 1` | kembali ke otomatis |
| `wb 0..4` | 0 otomatis, 1 cerah, 2 mendung, 3 kantor, 4 rumah |
| `quality 10..40` | kualitas JPEG (kecil = lebih tajam, file lebih besar) |
| `flip 0/1`, `mirror 0/1`, `flash 0/1` | balik vertikal, cermin, lampu flash |
| `delay 0..500` | jeda (ms) sebelum foto |

---

## 9. Lokasi hasil

| File/Folder | Isi |
|---|---|
| `photos/<cam>/<waktu>.jpg` | foto asli dari kamera |
| `hasil/<cam>/<waktu>.jpg` | foto berkotak (label kelas + confidence) |
| `hasil/log.txt` | ringkasan semua deteksi uang (satu baris per foto) |
| `hasil/latest.json` | hasil deteksi uang terakhir (untuk dashboard/aplikasi lain) |
| `hasil/total.json` | akumulasi nominal `ok` dan `seq` untuk endpoint `GET /lcd` |
| `hasil/mpu_log.txt` | riwayat prediksi gerakan MPU6050 dari `POST /mpu/predict` |

---

## 10. LCD 16x2 di ESP32 main

- Wiring: LCD + backpack I2C → SDA 21 / SCL 22 (satu jalur dengan kedua VL53L0X), VCC 5V, GND.
- MPU6050 memakai bus I2C sendiri: SDA 19 / SCL 23, VCC 3V3, GND. Jangan digabung ke GPIO 21/22: dengan LCD dan dua
  VL53L0X di jalur yang sama, MPU6050 berhenti menjawab.
  Alamat 0x27/0x3F dideteksi otomatis. Layar kosong/kotak-kotak → putar potensiometer biru di belakang.
- Library: **LiquidCrystal I2C** (Frank de Brabander).
- `Atur WiFi di HP / KotakAmal-Utama` muncul saat portal Wi-Fi terbuka (lihat bagian 5).
- Isi kedua `firmware/*/secrets.h` dengan `SECRET_WIFI_SSID`, `SECRET_WIFI_PASS`, `SECRET_SERVER` yang sama.
- Alur layar: `Kotak Amal / Silakan berinfaq` → `Uang terdeteksi` →
  `Menghitung...` → `Terima kasih! / Rp10.000` (status `ok`) atau `Terima kasih! / Semoga berkah`
  (status `ragu`/`kosong`/server mati — nominal tidak ditampilkan supaya tidak salah).
- Saat nampan (`GPIO 17`) naik membuang uang ke brankas, servo penutup lubang (`GPIO 13`) otomatis menutup lubang pemasukan lalu membukanya lagi setelah nampan rata kembali.
- Tempat uang kertas ≥ 90%: `KOTAK PENUH / Hubungi pengurus`; tempat koin ≥ 90%: `KOIN PENUH / Hubungi pengurus`. Saat alarm MPU aktif di posisi idle: `PERINGATAN! / Kotak <Kelas>`.
- Server menyediakan `GET /lcd` → `seq;status;total;terkumpul`. Total tersimpan di `hasil/total.json`
  (hapus file ini untuk reset ke Rp0). Hanya kamera `top` yang dihitung.
- Uji LCD tanpa uang: ketik `t` di Serial Monitor ESP32 main (115200 baud).
- Perintah Serial Monitor lain di `esp32_main.ino` untuk cek/kalibrasi hardware:
  - `s` — self-check (MPU6050, VL53L0X, IR, LCD, Wi-Fi)
  - `n` — uji kabel I2C: bus MPU6050 dulu, lalu bus VL53L0X + LCD dengan kedua VL53L0X mati, lalu menyala satu per satu
  - `c` — jalankan satu siklus donasi lengkap
  - `p` — kirim trigger foto ke ESP32-CAM
  - `d` / `g` — miringkan nampan servo sekali / toggle servo penutup lubang (GPIO 13)
  - `b` / `l` — uji buzzer (GPIO 4) / nyala-matikan MOSFET LED
  - `i` / `v` / `m` — cek IR / toggle live kedua VL53L0X / toggle live MPU6050
  - `u` — status listrik dan perkiraan tegangan rel 5V (GPIO 34)
  - `k` — mulai/akhiri uji koin CH-926 (lihat bagian Koin di bawah)
  - angka (mis. `150`) — gerakkan servo nampan (`GPIO 17`) ke sudut tertentu
  - `w` / `x` — buka portal Wi-Fi / hapus Wi-Fi yang tersimpan dari HP
  - `f` / `r` — toggle stream `[FEAT]` / `[RAW]` (dipakai otomatis oleh `scripts/record.py`)

### Deteksi listrik putus (GPIO 34)

```
LM2596 #2 OUT+ (5V) ── R1 10k ──┬── GPIO 34
                                └── R2 10k ── R3 10k ── GND (disatukan)
```

- Dengan rel 5V, GPIO 34 menerima sekitar 3,3V. Jangan sambungkan 5V langsung ke pin ini, dan R2/R3 wajib terpasang.
- Listrik putus: buzzer berbunyi tiga kali, LCD `LISTRIK PUTUS / Mode baterai`, dan donasi uang kertas dijeda karena
  kamera, LED, IR, dan servo tidak mendapat daya.
- Listrik kembali: LCD `Listrik kembali / Mohon tunggu...` sekitar 8 detik (kamera menyala dulu), lalu siklus yang
  terpotong dilanjutkan. Kalau foto sudah sempat dipicu, nampan hanya dikosongkan supaya uang tidak terhitung dua kali.
- ESP32 yang hanya hidup dari USB (adaptor mati) juga terbaca sebagai listrik putus.
- Kalau tegangan sempat turun saat UPS berpindah ke baterai, MPU6050, VL53L0X, dan LCD dipulihkan otomatis tanpa
  restart. Serial Monitor menampilkan `LOST` lalu `working again`. Kalau yang muncul `[BOOT] ... BROWNOUT`, ESP32-nya
  ikut mati: pasang kapasitor 1000–2200 µF di output 5V UPS dekat ESP32, atau ganti modul UPS.
- Alarm gerakan masih memerlukan Wi-Fi dan `server.py`. Kalau router atau laptop ikut mati, alarm gerakan tidak bekerja.

### Koin (CH-926) dan dua VL53L0X

| Kabel | Ke |
|---|---|
| VL53L0X uang kertas: VIN, GND, SDA, SCL | 3V3, GND, GPIO 21, GPIO 22 |
| VL53L0X uang kertas: **XSHUT** | **GPIO 26** (wajib) |
| VL53L0X koin: VIN, GND, SDA, SCL | 3V3, GND, GPIO 21, GPIO 22 |
| VL53L0X koin: **XSHUT** | **GPIO 25** (wajib, karena alamat awal kedua sensor sama-sama `0x29`) |
| CH-926: DC12V, GND | adaptor 12V; GND-nya disatukan dengan GND ESP32 |
| CH-926: COIN | GPIO 27 (saklar CH-926 di posisi NO; kalau dipindah ke NC, ubah `COIN_ACTIVE_LOW` jadi `false`) |

- Sebelum menyambung COIN ke ESP32, ukur tegangannya terhadap GND saat CH-926 menyala. Lebih dari 3,3 V: jangan
  disambung langsung, pakai optocoupler atau level shifter.
- Koin dikenali dari jumlah pulsa; tabel `COINS` di `esp32_main.ino` harus sama dengan hasil training CH-926.
  Setiap koin tercetak di Serial Monitor, mis. `[COIN]   5 pulses -> Rp500`.
- Koin dikirim ke `POST /coin` dan langsung masuk total. Saat Wi-Fi/server mati, koin antre di ESP32 (hilang kalau
  ESP32 restart). Pulsa yang tidak ada di tabel tidak masuk total, hanya dicatat di aktivitas terakhir.
- Uji modul koin: ketik `k`, masukkan koin satu per satu, lalu ketik `k` lagi untuk rekap jumlah per nominal.
  Tiap koin menampilkan jumlah pulsa, lebar pulsa, dan jeda terpanjang; pulsa yang diabaikan dan kabel yang macet
  aktif juga dilaporkan. Selama mode ini koin **tidak** dikirim ke server dan tidak masuk total. Mode mati sendiri
  setelah 5 menit tanpa koin.
- Kalibrasi tempat koin: ketik `v`, baca jarak saat kosong dan saat penuh, isi `COIN_EMPTY_MM` / `COIN_FULL_MM`.

---

## 11. Deteksi manual tanpa server (CLI)

Jika hanya ingin menguji foto yang sudah ada (tanpa ESP32-CAM):

### Linux (Arch)

```bash
ai/.venv/bin/python ai/money/predict.py photos/top --save hasil_manual --model ai/money/models/uang_kertas_kotak_v3.onnx
ai/.venv/bin/python ai/money/predict.py foto.jpg --model ai/money/models/uang_kertas_kotak_v3.onnx
```

### Windows

```powershell
ai\.venv\Scripts\python ai\money\predict.py photos\top --save hasil_manual --model ai\money\models\uang_kertas_kotak_v3.onnx
ai\.venv\Scripts\python ai\money\predict.py foto.jpg --model ai\money\models\uang_kertas_kotak_v3.onnx
```

Isi `--model` seperti di atas supaya sama dengan model yang dipakai `server.py`. Tanpa `--model`, script memakai
`uang_v2.onnx` yang lama.

Arti output:

```
foto.jpg  ->  status=ok  total=Rp10.000
   k10000  conf 0.95  yakin
```

- `status=ok`     semua confidence ≥ 0,65 → langsung catat
- `status=ragu`   ada yang < 0,65; tidak masuk total dan perlu dicek pengurus di dashboard
- `status=kosong` tidak ada uang terdeteksi

Ambang yakin bisa diubah: `--thr 0.80` (default 0.65).

---

## 12. Troubleshooting

| Masalah | Solusi |
|---|---|
| Server tidak menyala, "GAGAL memuat AI" | Jalankan dari folder `ai/` memakai venv AI, pastikan `.venv/bin/python` |
| Error `libGL.so.1` | `sudo pacman -S libglvnd mesa` (Arch) |
| ESP32-CAM tidak mengirim (foto tidak muncul) | Cek alamat server dan Wi-Fi kamera di Serial Monitor; atur ulang lewat portal `KotakAmal-Kamera` (bagian 5) |
| POST gagal / connection refused | Server `server.py` belum jalan — mulai dulu, baru masukkan uang |
| Port 8000 tidak bisa diakses dari ESP32 | Izinkan port di firewall (`ufw allow 8000` / `firewalld`) |
| Foto tersimpan tapi status selalu `ragu` | Periksa pencahayaan, pantulan, dan posisi uang. Isi nominalnya di panel **Cek infak yang belum terbaca**. |
| Tidak ada baris `[MPU]` di terminal server | Pastikan ESP32 main tersambung ke Wi-Fi yang sama, alamat server benar (bagian 5), dan model `mpu6050_rf.joblib` berhasil dimuat |

---

## 13. Catatan WSL (jika server jalan di dalam WSL)

ESP32-CAM mengirim ke IP **Windows**, bukan IP WSL. Jika server jalan di WSL, teruskan port:

```bat
netsh interface portproxy add v4tov4 listenport=8000 listenaddress=0.0.0.0 connectport=8000 connectaddress=<IP_WSL>
```

Cek IP WSL dengan `ip -4 addr`.
