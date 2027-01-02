# infaQu — Team BesokKamis

infaQu adalah kotak amal masjid yang menghitung dan mencatat uang sejak dimasukkan. Proyek ini dibuat untuk Samsung
Innovation Campus Batch 8. Di Stage 3 namanya masih Smart Kotak Amal, jadi laporan lama memakai nama itu.

- **Uang kertas** difoto ESP32-CAM, lalu nominalnya dibaca model YOLO26n.
- **Koin** dikenali modul CH-926 dari jumlah pulsa, tanpa kamera.
- **Gerakan kotak** dibaca sensor MPU6050 dan model Random Forest (Normal, Diguncang, Diangkat, Terguling) untuk
  menyalakan alarm.
- **Dashboard** menampilkan infak, pengeluaran, isi kotak, dan alarm untuk pengurus.

Model uang (YOLO) berjalan di `server.py`; model gerakan berjalan di ESP32 utama sendiri, jadi alarm tetap bekerja tanpa server. ESP32 terhubung ke `server.py` di laptop (HTTP, Wi-Fi lokal) atau ke server online (HTTPS).

## Alur sistem

```text
IR → ESP32 utama → trigger → ESP32-CAM → POST /capture → server.py (YOLO) → GET /lcd → LCD "Terima kasih! Rp…"
Koin → CH-926 → ESP32 utama (hitung pulsa) → POST /coin → server.py → total infak
MPU6050 → ESP32 utama (10 fitur/detik → Random Forest di ESP32) → buzzer + LCD; hasilnya → POST /mpu/predict → server.py
server.py → /dashboard.json, /mpu/history → dashboard.py (Streamlit)
Pertanyaan pengurus → asisten.py (Gemini memilih maksud) → Python menghitung dari catatan   [dashboard pengurus]
server.py (alarm menyala) → Web Push → semua perangkat pengurus berbunyi, walau dashboard ditutup
```

## Struktur folder

```text
ai/
  README.md                Ringkasan semua AI di proyek ini
  money/                   Kode dan model deteksi uang
  mpu6050/                 Training, prediksi, ekspor ke ESP32, model, dan hasil evaluasi gerakan
  requirements.txt         Dependency AI
  setup.bat                Setup environment AI di Windows
data/                      Dataset fitur dan sampel 50 Hz sebelum cleaning
data_bersih/               Dataset hasil cleaning + ringkasan cleaning
docs/                      Panduan, alur workflow, laporan modeling, dokumen dataset, guideline SIC
firmware/
  esp32_main/esp32_main.ino ESP32 utama: IR, servo, LED, 2x VL53L0X, CH-926 (koin), LCD, MPU6050, buzzer, HTTP
  esp32_main/mpu_model.h    Model gerakan versi C yang dijalankan ESP32 main (dibuat otomatis)
  esp32_cam/esp32_cam.ino   ESP32-CAM: capture dan kirim foto lewat HTTP
  */wifi_setup.h            Atur Wi-Fi + alamat server dari HP (WiFiManager); isi kedua salinan harus sama
  */secrets.example.h       Template Wi-Fi + alamat server; salin ke secrets.h (tidak di-commit)
photos/                    Foto kamera
scripts/                   record.py, clean_data.py, uji_skenario.py, uji_asisten.py, dan utilitas CSV
server.py                  Server deteksi uang + klasifikasi MPU melalui HTTP
dashboard.py               Dashboard pengurus (data live dari server.py), responsif di HP sampai monitor
dashboard_jamaah.py        Dashboard jemaah: laporan infak terbuka (saldo, pengeluaran, perkembangan infak)
tampilan/                  Gaya bersama kedua dashboard (gaya.py) + banner masjid, ilustrasi footer, logo
laporan_excel.py           Laporan kas infak .xlsx (tombol "Unduh laporan Excel" di dashboard)
bukti.py                   Bukti pengeluaran (foto nota/kwitansi/barang/serah terima di hasil/bukti/)
asisten.py                 Tanya jawab catatan kotak lewat Gemini, terpasang di dashboard pengurus (docs/ASISTEN.md)
static/                    Banner & footer (dibuat otomatis) + sw-alarm.js (service worker notifikasi alarm)
notif_web.py               Notifikasi alarm ke semua perangkat pengurus lewat Web Push (dipakai server.py)
kunci_pengurus.py          Login pengurus dashboard DKM + token perintah pengurus (scripts/atur_password.py)
awan.py                    Mode online: data di Supabase, bukan hasil/ (hanya aktif kalau Supabase diatur)
api/, vercel.json          Server online di Vercel (api/index.py menjalankan server.py)
deploy/supabase.sql        Isi database Supabase untuk mode online
requirements.txt           Paket dashboard untuk Streamlit Community Cloud
hasil/                     Output server (log, total, foto berkotak); dibuat otomatis, tidak di-commit
```

## Kerja dengan dataset MPU6050

Jalankan perintah dari root repository:

```bash
python scripts/record.py COM7 Diguncang s13 kosong --durasi 60
python scripts/clean_data.py
python ai/mpu6050/train.py
```

Model dilatih dari sepuluh fitur per detik di `data_bersih/<Label>.csv`. Evaluasi memisahkan data berdasarkan sesi agar baris dari rekaman yang sama tidak bocor ke data latih dan validasi. Model dan laporan evaluasi ada di `ai/mpu6050/models/`. `train.py` juga membuat `firmware/esp32_main/mpu_model.h`.

Model gerakan berjalan di ESP32 main sendiri (`mpu_model.h`), jadi alarm tetap bekerja tanpa Wi-Fi atau server.
Setiap detik ESP32 main mengirim fitur dan hasil tebakannya ke `server.py` untuk dashboard dan notifikasi. Pastikan
firmware `firmware/esp32_main/esp32_main.ino` sudah diunggah dan alamat server sudah diisi lewat halaman Wi-Fi di HP:
IP laptop (contoh `192.168.1.10`) atau alamat server online (contoh `nama-server.vercel.app`, otomatis memakai HTTPS).
Hasil muncul di terminal server, dashboard, dan `http://localhost:8000/mpu/latest`. Jika kelas bahaya muncul dengan confidence ≥ 0,65 dua detik berturut-turut,
ESP32 main membunyikan buzzer (GPIO 4) dan menampilkan `PERINGATAN!` di LCD.

Saat buzzer berbunyi, semua perangkat pengurus yang sudah menekan **Aktifkan notifikasi di perangkat ini**
(panel Alarm) ikut berbunyi lewat Web Push, walaupun dashboard diminimalkan atau browser ditutup. Murni website,
tanpa aplikasi lain. Syarat: dashboard dibuka lewat `https` (dashboard online) atau `localhost`; iPhone/iPad harus
menambahkan dashboard ke Layar Utama dulu. Kunci VAPID dibuat otomatis di `hasil/vapid.json` (tidak di-commit).

## Hasil uji model

| Model | Cara uji | Hasil | Laporan |
|---|---|---|---|
| Uang kertas, `uang_kertas_kotak_v3` | Validasi silang 4 kelompok, 413 foto dari kotak | 410 benar (99,3%); sebelum dilatih ulang 324 benar (78,5%) | [Model uang](docs/Laporan_Modeling_Uang_YOLO.md) |
| Gerakan, Random Forest 50 pohon | 3-fold dipisah per sesi, 636 baris | Akurasi 89,6%, macro F1 89,9% | [Model gerakan](docs/Laporan_Modeling_MPU6050.md) |

Foto untuk angka 99,3% diambil di kotak yang sama pada malam yang sama, jadi hasil untuk uang atau cahaya lain bisa lebih
rendah. Chatbot belum punya angka karena belum diuji dengan Gemini asli. Ringkasan AI: [ai/README.md](ai/README.md).

## Dashboard Streamlit

Sekali saja sebelum pertama kali: buat password pengurus. Dashboard DKM tidak bisa dibuka sebelum ini.

```bash
ai\.venv\Scripts\python scripts\atur_password.py    # Windows; Linux: ai/.venv/bin/python scripts/atur_password.py
```

Password diketik di terminal (tidak terlihat). Yang disimpan hanya hash-nya, di `.streamlit/secrets.toml` (tidak ikut
ter-commit). Jalankan lagi untuk mengganti password; semua HP yang diingat harus masuk lagi. Untuk Streamlit Cloud,
salin bagian `[pengurus]` dari file itu ke Settings > Secrets.

Jalankan `server.py` dulu, lalu:

```bash
ai\.venv\Scripts\python -m streamlit run dashboard.py      # Windows
ai/.venv/bin/python -m streamlit run dashboard.py          # Linux

# dashboard jemaah (bisa jalan bersamaan, beda port)
ai\.venv\Scripts\python -m streamlit run dashboard_jamaah.py --server.port 8502
```

Dashboard pengurus (`dashboard.py`):

- **Login pengurus**: satu password untuk semua pengurus. "Ingat perangkat ini" menyimpan login selama 30 hari; keluar
  lewat tombol **Keluar** di kanan atas (ada konfirmasi). Salah 5 kali, harus menunggu 5 menit. Perintah pengurus ke
  `server.py` (kosongkan kotak, hentikan alarm, cek foto) ikut dikunci token, jadi tidak bisa dipanggil langsung.
- **Sisa saldo infak** (sorotan utama) beserta total infak terkumpul, dana yang sudah dialokasikan, dan infak hari ini.
- **Status kotak** dari model MPU6050 (Aman / Kotak diguncang / diangkat / terguling) dengan bacaan sensor
  langsung: kemiringan, getaran, putaran.
- **Isi uang kertas** dan **isi koin** (dua sensor jarak VL53L0X), plus tombol **Kosongkan kotak** (lihat di bawah).
- **Pengaturan Alarm**: saklar On/Off (Off saat kotak dipindah atau dibersihkan), tombol **Hentikan alarm**, dan
  **Aktifkan notifikasi di perangkat ini** (Web Push). Selama alarm menyala, dashboard yang terbuka ikut berbunyi.
- **Cek infak yang belum terbaca** (panel lipat): foto yang nominalnya belum yakin terbaca model
  (status `ragu`, tidak masuk total).
  Pengurus melihat fotonya, mengisi nominal yang benar (0 = bukan uang), lalu **Simpan hasil cek**; nominal
  itu ditambahkan ke total infak. Foto disimpan di `hasil/ragu/`.
- **Pengeluaran & alokasi dana**: tabel yang bisa ditambah, diubah, dan dihapus (tanggal, peruntukan,
  kategori, nominal), lalu **Simpan perubahan**. Kategori baru bisa ditambahkan lewat **Kelola kategori**.
  Total pengeluaran tidak bisa melebihi infak terkumpul. Ringkasan di sebelahnya menampilkan total per
  kategori beserta peruntukannya. Data disimpan di `hasil/pengeluaran.json` dan `hasil/kategori.json`.
  Setiap pengeluaran bisa diberi **bukti** (nota, kwitansi, foto barang, foto serah terima) di `hasil/bukti/`, dan
  semua catatan bisa diunduh lewat **Unduh laporan Excel**.
- **Riwayat**: grafik gerakan 10 menit terakhir atau infak 7 hari terakhir, plus daftar aktivitas terakhir.
- **Detail teknis** (dropdown, hanya diperbarui saat dibuka): detail 10 fitur sensor, foto deteksi uang terakhir,
  pengaturan dashboard (interval refresh, default 2 detik; alamat server).
- **Tanya Kotak Amal**: tombol bulat di pojok kanan bawah (bisa digeser) membuka halaman chatbot `asisten.py`.

Dashboard jemaah (`dashboard_jamaah.py`) hanya membaca: saldo, buku kas beserta bukti pengeluaran, pembagian per
kategori, perkembangan infak, dan infak terbaru. Tanpa alarm, foto, sensor, atau pengaturan.

### Kosongkan kotak (sehari-hari)

Setelah isi kotak dikeluarkan, tekan **Kosongkan kotak** di panel "Isi kotak" pada dashboard. Isi nama petugas,
hasil hitung tangan (opsional), centang, lalu ketik kode yang muncul (mis. `KOSONGKAN 4821`). Catatan uang di
dalam kotak kembali ke Rp0 (LCD tidak terpengaruh, karena LCD hanya menampilkan nominal infak yang baru masuk), sedangkan total infak, saldo, dan riwayat tetap tersimpan
(`hasil/pengosongan.json`, ikut masuk laporan Excel).

### Reset semua data (hanya untuk membersihkan data uji coba)

Untuk menghapus SEMUA data dan mengulang dari nol (total infak, riwayat infak, riwayat gerakan, log alarm,
foto ragu, pengeluaran, riwayat pengosongan), hentikan `server.py` dulu (Ctrl+C), lalu:

```bash
ai\.venv\Scripts\python scripts/reset_data.py          # Windows; ketik "reset" untuk konfirmasi
ai\.venv\Scripts\python scripts/reset_data.py --foto   # sekalian hapus foto di photos/
ai/.venv/bin/python scripts/reset_data.py              # Linux
```

Dataset, model, dan kategori pengeluaran buatan sendiri tidak ikut terhapus.

Data diambil lewat HTTP dari `server.py` (tanpa MQTT). Perintah pengurus dikirim ke `server.py` (`/admin/...`),
lalu diteruskan ke ESP32 utama lewat balasan `POST /mpu/predict` (field `"buzzer"`).

## Panduan

- Deploy online gratis (Supabase + Vercel + Streamlit Community Cloud): [docs/Deploy.md](docs/Deploy.md)
- Panduan menjalankan sistem: [docs/HOW_TO_USE.md](docs/HOW_TO_USE.md)
- Ringkasan AI: [ai/README.md](ai/README.md)
- Chatbot "Tanya infaQu": [panduan](docs/ASISTEN.md), [panduan pemasangan untuk AI coding](docs/chatbot.md)
- Hasil model uang sebelum dan sesudah dilatih ulang: [docs/Confusion_Matrix_Uang.docx](docs/Confusion_Matrix_Uang.docx)
- Draf laporan akhir Stage 3 (nama dan angka lama): [docs/Laporan_Akhir_Smart_Kotak_Amal.docx](docs/Laporan_Akhir_Smart_Kotak_Amal.docx) (bagian bertanda kuning diisi tim)
- Skema rangkaian: [docs/Skema_Rangkaian.png](docs/Skema_Rangkaian.png) · naskah video Stage 3: [demo](docs/Naskah_Video_Demo.md), [dashboard](docs/Naskah_Video_Dashboard.md)
- Uji skenario bagian H: `scripts/uji_skenario.py` (lihat HOW_TO_USE bagian 7b)
- Alur kerja sistem end-to-end: [docs/Alur_Workflow_Sistem.md](docs/Alur_Workflow_Sistem.md)
- Alur pengumpulan dan cleaning dataset: [dokumen DOCX](docs/Alur_Pengumpulan_dan_Cleaning_Dataset.docx)
- Guideline Study Case: [dokumen PDF](<docs/Study Case Guideline Stage 3 - SIC 8 + LLM (1).pdf>)

