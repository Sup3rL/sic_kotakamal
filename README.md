# infaQu — Team BesokKamis

infaQu adalah kotak amal masjid yang menghitung dan mencatat uang sejak dimasukkan. Proyek ini dibuat untuk Samsung
Innovation Campus Batch 8. Di Stage 3 namanya masih Smart Kotak Amal, jadi laporan lama memakai nama itu.

- **Uang kertas** difoto ESP32-CAM, lalu nominalnya dibaca model YOLO26n.
- **Koin** dikenali modul CH-926 dari jumlah pulsa, tanpa kamera.
- **Gerakan kotak** dibaca sensor MPU6050 dan model Random Forest (Normal, Diguncang, Diangkat, Terguling) untuk
  menyalakan alarm.
- **Dashboard** menampilkan infak, pengeluaran, isi kotak, dan alarm untuk pengurus.

Kedua model berjalan di laptop lewat `server.py`. Komunikasinya memakai HTTP di Wi-Fi lokal.

## Alur sistem

```text
IR → ESP32 utama → trigger → ESP32-CAM → POST /capture → server.py (YOLO) → GET /lcd → LCD "Terima kasih! Rp…"
Koin → CH-926 → ESP32 utama (hitung pulsa) → POST /coin → server.py → total infak
MPU6050 → ESP32 utama (10 fitur/detik) → POST /mpu/predict → server.py (Random Forest) → respons → buzzer + LCD
server.py → /dashboard.json, /mpu/history → dashboard.py (Streamlit)
Pertanyaan pengurus → asisten.py (Gemini memilih maksud) → Python menghitung dari catatan   [belum dipasang di dashboard]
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
  esp32_main/mpu_model.h    Model gerakan versi C untuk ESP32 (dibuat otomatis, belum dipakai esp32_main.ino)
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

Model dilatih dari sepuluh fitur per detik di `data_bersih/<Label>.csv`. Evaluasi memisahkan data berdasarkan sesi agar baris dari rekaman yang sama tidak bocor ke data latih dan validasi. Model dan laporan evaluasi ada di `ai/mpu6050/models/`. `train.py` juga membuat `firmware/esp32_main/mpu_model.h`.

Untuk prediksi live, jalankan `server.py`. ESP32 main mengirim fitur MPU setiap detik lewat HTTP/Wi-Fi;
tidak perlu menjalankan prediksi melalui Serial. Pastikan firmware `firmware/esp32_main/esp32_main.ino`
sudah diunggah dan alamat `SERVER` menunjuk ke IP laptop. Hasil muncul di terminal server, dashboard, dan
`http://localhost:8000/mpu/latest`. Jika kelas bahaya muncul dengan confidence ≥ 0,65 dua detik berturut-turut,
ESP32 main membunyikan buzzer (GPIO 4) dan menampilkan `PERINGATAN!` di LCD.

## Hasil uji model

| Model | Cara uji | Hasil | Laporan |
|---|---|---|---|
| Uang kertas, `uang_kertas_kotak_v3` | Validasi silang 4 kelompok, 413 foto dari kotak | 410 benar (99,3%); sebelum dilatih ulang 324 benar (78,5%) | [Model uang](docs/Laporan_Modeling_Uang_YOLO.md) |
| Gerakan, Random Forest 50 pohon | 3-fold dipisah per sesi, 636 baris | Akurasi 89,6%, macro F1 89,9% | [Model gerakan](docs/Laporan_Modeling_MPU6050.md) |

Foto untuk angka 99,3% diambil di kotak yang sama pada malam yang sama, jadi hasil untuk uang atau cahaya lain bisa lebih
rendah. Chatbot belum punya angka karena belum diuji dengan Gemini asli. Ringkasan AI: [ai/README.md](ai/README.md).

## Dashboard Streamlit

Jalankan `server.py` dulu, lalu:

```bash
ai\.venv\Scripts\python -m streamlit run dashboard.py      # Windows
ai/.venv/bin/python -m streamlit run dashboard.py          # Linux
```

Satu halaman untuk pengurus masjid:

- **Sisa saldo infak** (sorotan utama) beserta total infak terkumpul, dana yang sudah dialokasikan, dan infak hari ini.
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
- Ringkasan AI: [ai/README.md](ai/README.md)
- Chatbot "Tanya infaQu": [panduan](docs/ASISTEN.md), [panduan pemasangan untuk AI coding](docs/chatbot.md)
- Hasil model uang sebelum dan sesudah dilatih ulang: [docs/Confusion_Matrix_Uang.docx](docs/Confusion_Matrix_Uang.docx)
- Draf laporan akhir Stage 3 (nama dan angka lama): [docs/Laporan_Akhir_Smart_Kotak_Amal.docx](docs/Laporan_Akhir_Smart_Kotak_Amal.docx) (bagian bertanda kuning diisi tim)
- Skema rangkaian: [docs/Skema_Rangkaian.png](docs/Skema_Rangkaian.png) · naskah video Stage 3: [demo](docs/Naskah_Video_Demo.md), [dashboard](docs/Naskah_Video_Dashboard.md)
- Uji skenario bagian H: `scripts/uji_skenario.py` (lihat HOW_TO_USE bagian 7b)
- Alur kerja sistem end-to-end: [docs/Alur_Workflow_Sistem.md](docs/Alur_Workflow_Sistem.md)
- Alur pengumpulan dan cleaning dataset: [dokumen DOCX](docs/Alur_Pengumpulan_dan_Cleaning_Dataset.docx)
- Guideline Study Case: [dokumen PDF](<docs/Study Case Guideline Stage 3 - SIC 8 + LLM (1).pdf>)

