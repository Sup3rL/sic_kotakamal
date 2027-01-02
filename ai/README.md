# AI di infaQu

infaQu memakai dua model yang dilatih sendiri dan satu chatbot tambahan. Diperbarui 1 Januari 2027.

| Bagian | Tugas | Model | Jalan di | Hasil uji |
|---|---|---|---|---|
| Pembaca uang (`money/`) | Membaca nominal uang kertas dari foto | YOLO26n, `uang_kertas_kotak_v3.onnx` | Laptop (`server.py`) | 410 dari 413 foto benar (99,3%), lihat catatan di bawah |
| Deteksi gerakan (`mpu6050/`) | Membedakan Normal, Diguncang, Diangkat, Terguling | Random Forest, 50 pohon | Laptop (`server.py`) | Akurasi 89,6%, macro F1 89,9% |
| Chatbot (`../asisten.py`) | Menjawab pertanyaan pengurus dari catatan kotak | Gemini 3.5 Flash-Lite, tidak dilatih sendiri | Internet | Belum diuji dengan Gemini asli |

Koin **tidak** dibaca oleh AI. Nominalnya ditentukan modul CH-926 dari jumlah pulsa.

Angka 99,3% berasal dari foto di kotak yang sama pada malam yang sama. Untuk uang yang lebih lusuh atau cahaya yang
berbeda, hasilnya bisa lebih rendah. Penjelasannya ada di
[laporan model uang](../docs/Laporan_Modeling_Uang_YOLO.md) bagian 6.

## Isi folder

```text
ai/
├── money/
│   ├── predict.py        # detektor uang: CLI + class MoneyDetector (onnxruntime, tanpa torch)
│   └── models/           # lima model ONNX, lihat tabel di bawah
├── mpu6050/
│   ├── train.py          # latih dan uji Random Forest, lalu buat header ESP32
│   ├── predict.py        # muat model dan prediksi, dipakai server.py
│   ├── ekspor_esp32.py   # ubah model .joblib menjadi firmware/esp32_main/mpu_model.h
│   └── models/           # mpu6050_rf.joblib + mpu6050_rf_evaluation.json
├── requirements.txt      # dependency kedua model dan dashboard
└── setup.bat             # buat venv + pasang dependency (Windows)
```

## Setup (sekali saja)

Windows: klik dua kali `setup.bat`. Linux:

```bash
cd ai
python -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Semua perintah di bawah dijalankan dari **root repository**. Di Linux, ganti `ai\.venv\Scripts\python` menjadi
`ai/.venv/bin/python`.

## 1. Pembaca uang (YOLO26n)

| Model | Kelas | Keterangan |
|---|---:|---|
| `uang_kertas_kotak_v3.onnx` | 7 | **Dipakai `server.py`.** Dilatih ulang dengan 413 foto dari kotak (30-31 Desember 2026) |
| `uang_kertas_kotak_v2.onnx` | 7 | Cadangan, model sebelum v3 |
| `uang_kertas_kotak_v1.onnx` | 7 | Percobaan pertama dengan foto kotak sendiri |
| `uang_kertas_v2.onnx` | 7 | Hanya dataset publik, belum mengenal foto kotak |
| `uang_v2.onnx` | 12 | Kertas + koin, dataset publik. Masih menjadi bawaan `predict.py` kalau `--model` tidak diisi |

Tujuh kelasnya adalah `k1000`, `k2000`, `k5000`, `k10000`, `k20000`, `k50000`, dan `k100000`.

### Coba dari terminal

Isi `--model` supaya yang diuji sama dengan model yang dipakai alat:

```bat
ai\.venv\Scripts\python ai\money\predict.py foto.jpg --model ai\money\models\uang_kertas_kotak_v3.onnx
ai\.venv\Scripts\python ai\money\predict.py photos\top --save hasil_manual --model ai\money\models\uang_kertas_kotak_v3.onnx
```

Contoh output:

```text
foto.jpg  ->  status=ok  total=Rp10.000
   k10000  conf 0.95  yakin
```

| Status | Arti | Yang dilakukan sistem |
|---|---|---|
| `ok` | Semua uang terbaca dengan keyakinan minimal 0,65 | Nominal langsung masuk total |
| `ragu` | Ada yang di bawah 0,65 | Tidak masuk total. Fotonya muncul di dashboard untuk dicek pengurus |
| `kosong` | Tidak ada uang terdeteksi | Tidak ada yang dicatat |

Ambangnya bisa diubah dengan `--thr 0.65` (keyakinan) dan `--conf 0.25` (ambang deteksi awal).

### Pakai dari kode lain

```python
from ai.money.predict import MoneyDetector

det = MoneyDetector("ai/money/models/uang_kertas_kotak_v3.onnx")
hasil = det.predict(jpeg_bytes)   # path, bytes JPEG, array BGR, atau PIL.Image
hasil["status"]   # "ok" | "ragu" | "kosong"
hasil["total"]    # total rupiah yang yakin
hasil["items"]    # [{"kelas","nominal","jenis","confidence","yakin","box":[x1,y1,x2,y2]}, ...]
hasil["result"]   # gambar BGR dengan kotak + label
```

## 2. Deteksi gerakan (Random Forest)

ESP32 utama meringkas data MPU6050 menjadi sepuluh fitur setiap detik, lalu mengirimnya ke `POST /mpu/predict`.
Alarm baru berbunyi kalau kelas selain Normal muncul dua kali berturut-turut dengan keyakinan minimal 0,65.

Latih ulang dari `data_bersih/<Label>.csv`:

```bat
ai\.venv\Scripts\python ai\mpu6050\train.py
```

Perintah itu memperbarui tiga file: `mpu6050_rf.joblib` (dipakai server), `mpu6050_rf_evaluation.json` (hasil uji), dan
`firmware/esp32_main/mpu_model.h`. Pengujian memakai 3-fold `StratifiedGroupKFold` per sesi, jadi satu sesi rekaman
tidak pernah ada di data latih dan data uji sekaligus. File 50 Hz di `data_bersih/raw/` tidak dipakai model ini.

| Pilihan `train.py` | Kegunaan |
|---|---|
| `--pohon 500 --kedalaman 0` | Model besar yang lama, hanya untuk server |
| `--tanpa-header` | Jangan membuat `mpu_model.h` |

### Versi ESP32

`mpu_model.h` berisi model yang sama dalam bahasa C (sekitar 85 KB) supaya ESP32 bisa menebak gerakan tanpa server.
Header dibuat otomatis oleh `train.py`, atau dengan perintah ini:

```bat
ai\.venv\Scripts\python ai\mpu6050\ekspor_esp32.py
```

`esp32_main.ino` memuat `mpu_model.h` dan menebak gerakan sendiri setiap detik, jadi buzzer tetap berbunyi walaupun
Wi-Fi atau `server.py` mati. Hasilnya tetap dikirim ke `server.py` untuk dashboard dan notifikasi. Setelah model dilatih
ulang, buat ulang header ini lalu unggah ulang firmware ESP32 main.

## 3. Chatbot

`asisten.py` membantu pengurus bertanya dengan bahasa sehari-hari, misalnya "minggu lalu dapat berapa?". Gemini hanya
memilih maksud pertanyaan dan periodenya. Angkanya dihitung Python dari catatan kotak. Yang dikirim ke Gemini hanya teks
pertanyaan, bukan data infak atau foto.

Chatbot sudah dipasang di dashboard pengurus: tombol bulat di pojok kanan bawah membuka halaman Tanya. Cara memakainya ada di [ASISTEN.md](../docs/ASISTEN.md) dan
[chatbot.md](../docs/chatbot.md).

## Menjalankan semuanya

```bat
ai\.venv\Scripts\python server.py
```

`server.py` memuat model uang dan model gerakan, lalu menerima foto dan fitur sensor di port 8000. Hasilnya disimpan di
`hasil/`. Panduan lengkap: [HOW_TO_USE.md](../docs/HOW_TO_USE.md).

## Laporan lengkap

- [Model uang](../docs/Laporan_Modeling_Uang_YOLO.md): dataset, training, dan hasil v1 sampai v3
- [Model gerakan](../docs/Laporan_Modeling_MPU6050.md): dataset, split per sesi, dan confusion matrix
