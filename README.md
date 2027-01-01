# Smart Kotak Amal — Team BesokKamis

Proyek SIC Batch 8 Stage 3: kotak amal berbasis ESP32 yang membaca nominal uang dari foto ESP32-CAM
(YOLO26n/ONNX) dan mengklasifikasikan gerakan kotak dari MPU6050 (Random Forest: Normal, Diguncang, Diangkat,
Terguling). Semua inferensi berjalan di laptop lewat `server.py`; komunikasi memakai HTTP di Wi-Fi lokal.

## Alur sistem

```text
IR → ESP32 utama → trigger → ESP32-CAM → POST /capture → server.py (YOLO) → GET /lcd → LCD "Terima kasih! Rp…"
MPU6050 → ESP32 utama (10 fitur/detik) → POST /mpu/predict → server.py (Random Forest) → respons → buzzer + LCD
server.py → /dashboard.json, /mpu/history → dashboard.py (Streamlit)
```

## Struktur folder

```text
ai/
  money/                   Kode dan model deteksi uang
  mpu6050/                 Kode, model, dan laporan evaluasi gerakan
  requirements.txt         Dependency AI
  setup.bat                Setup environment AI di Windows
data/                      Dataset fitur dan sampel 50 Hz sebelum cleaning
data_bersih/               Dataset hasil cleaning + ringkasan cleaning
docs/                      Panduan, alur workflow, laporan modeling, dokumen dataset, guideline SIC
firmware/
  esp32_main/esp32_main.ino ESP32 utama: IR, servo, LED, 2x VL53L0X, CH-926 (koin), LCD, MPU6050, buzzer, HTTP
  esp32_cam/esp32_cam.ino   ESP32-CAM: capture dan kirim foto lewat HTTP
  */wifi_setup.h            Atur Wi-Fi + alamat server dari HP (WiFiManager); isi kedua salinan harus sama
  */secrets.example.h       Template Wi-Fi + alamat server; salin ke secrets.h (tidak di-commit)
photos/                    Foto kamera
scripts/                   record.py, clean_data.py, uji_skenario.py, uji_asisten.py, dan utilitas CSV
server.py                  Server deteksi uang + klasifikasi MPU melalui HTTP
dashboard.py               Dashboard Streamlit (data live dari server.py)
asisten.py                 Tanya jawab catatan kotak lewat Gemini, siap dipasang ke dashboard (docs/ASISTEN.md)
hasil/                     Output server (log, total, foto berkotak); dibuat otomatis, tidak di-commit
```

## Kerja dengan dataset MPU6050

Jalankan perintah dari root repository:

```bash
python scripts/record.py COM7 Diguncang s13 kosong --durasi 60
python scripts/clean_data.py
python ai/mpu6050/train.py
```

Model dilatih dari sepuluh fitur per detik di `data_bersih/<Label>.csv`. Evaluasi memisahkan data berdasarkan sesi agar baris dari rekaman yang sama tidak bocor ke data latih dan validasi. Model dan laporan evaluasi ada di `ai/mpu6050/models/`.

Untuk prediksi live, jalankan `server.py`. ESP32 main mengirim fitur MPU setiap detik lewat HTTP/Wi-Fi;
tidak perlu menjalankan prediksi melalui Serial. Pastikan firmware `firmware/esp32_main/esp32_main.ino`
sudah diunggah dan alamat `SERVER` menunjuk ke IP laptop. Hasil muncul di terminal server, dashboard, dan
`http://localhost:8000/mpu/latest`. Jika kelas bahaya muncul dengan confidence ≥ 0,65 dua detik berturut-turut,
ESP32 main membunyikan buzzer (GPIO 4) dan menampilkan `PERINGATAN!` di LCD.

Hasil evaluasi model gerakan (3-fold, dipisah per sesi, 636 baris): accuracy 89,8%, macro F1 90,0%.
Detail: [docs/Laporan_Modeling_MPU6050.md](docs/Laporan_Modeling_MPU6050.md). Model uang:
[docs/Laporan_Modeling_Uang_YOLO.md](docs/Laporan_Modeling_Uang_YOLO.md).

## Dashboard Streamlit

Jalankan `server.py` dulu, lalu:

```bash
ai\.venv\Scripts\python -m streamlit run dashboard.py      # Windows
ai/.venv/bin/python -m streamlit run dashboard.py          # Linux
```

Satu halaman untuk pengurus masjid:

- **Infak terkumpul** (sorotan utama) beserta infak hari ini, dana yang sudah dialokasikan, dan sisa saldo.
- **Status kotak** dari model MPU6050 (Aman / Kotak diguncang / diangkat / terguling) dengan bacaan sensor
  langsung: kemiringan, getaran, putaran.
- **Isi uang kertas** dan **isi koin** (dua sensor jarak VL53L0X).
- **Pengaturan Alarm**: saklar On/Off (Off saat kotak dipindah atau dibersihkan) dan tombol **Hentikan alarm**.
- **Cek infak yang belum terbaca** (panel lipat): foto yang nominalnya belum yakin terbaca model
  (status `ragu`, tidak masuk total).
  Pengurus melihat fotonya, mengisi nominal yang benar (0 = bukan uang), lalu **Simpan hasil cek**; nominal
  itu ditambahkan ke total infak. Foto disimpan di `hasil/ragu/`.
- **Pengeluaran & alokasi dana**: tabel yang bisa ditambah, diubah, dan dihapus (tanggal, peruntukan,
  kategori, nominal), lalu **Simpan perubahan**. Kategori baru bisa ditambahkan lewat **Kelola kategori**.
  Total pengeluaran tidak bisa melebihi infak terkumpul. Ringkasan di sebelahnya menampilkan total per
  kategori beserta peruntukannya. Data disimpan di `hasil/pengeluaran.json` dan `hasil/kategori.json`.
- **Riwayat**: grafik gerakan 10 menit terakhir atau infak 7 hari terakhir, plus daftar aktivitas terakhir.
- Bagian lipat: detail 10 fitur sensor, foto deteksi uang terakhir, pengaturan dashboard
  (interval refresh, alamat server).

### Reset semua data

Tidak ada tombol reset di dashboard. Untuk mengulang dari nol (total infak, riwayat infak, riwayat gerakan,
log alarm, foto ragu, pengeluaran), hentikan `server.py` dulu (Ctrl+C), lalu:

```bash
ai\.venv\Scripts\python scripts/reset_data.py          # Windows; ketik "reset" untuk konfirmasi
ai\.venv\Scripts\python scripts/reset_data.py --foto   # sekalian hapus foto di photos/
ai/.venv/bin/python scripts/reset_data.py              # Linux
```

Dataset, model, dan kategori pengeluaran buatan sendiri tidak ikut terhapus.

Data diambil lewat HTTP dari `server.py` (tanpa MQTT). Perintah pengurus dikirim ke `server.py` (`/admin/...`),
lalu diteruskan ke ESP32 utama lewat balasan `POST /mpu/predict` (field `"buzzer"`).
Foto masjid sendiri bisa dipakai sebagai banner: simpan sebagai `assets/masjid.jpg`.

## Panduan

- Panduan menjalankan sistem: [docs/HOW_TO_USE.md](docs/HOW_TO_USE.md)
- Chatbot "Tanya Kotak Amal": [panduan](docs/ASISTEN.md), [panduan pemasangan untuk AI coding](docs/chatbot.md)
- Draf laporan akhir SIC: [docs/Laporan_Akhir_Smart_Kotak_Amal.docx](docs/Laporan_Akhir_Smart_Kotak_Amal.docx) (bagian bertanda kuning diisi tim)
- Skema rangkaian: [docs/Skema_Rangkaian.png](docs/Skema_Rangkaian.png) · naskah video: [demo](docs/Naskah_Video_Demo.md), [dashboard](docs/Naskah_Video_Dashboard.md)
- Uji skenario bagian H: `scripts/uji_skenario.py` (lihat HOW_TO_USE bagian 7b)
- Alur kerja sistem end-to-end: [docs/Alur_Workflow_Sistem.md](docs/Alur_Workflow_Sistem.md)
- Alur pengumpulan dan cleaning dataset: [dokumen DOCX](docs/Alur_Pengumpulan_dan_Cleaning_Dataset.docx)
- Guideline Study Case: [dokumen PDF](<docs/Study Case Guideline Stage 3 - SIC 8 + LLM (1).pdf>)

