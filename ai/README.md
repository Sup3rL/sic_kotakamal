# AI Kotak Amal (lokal, untuk uji coba)

Deteksi nominal uang Rupiah dari foto. `server.py` memakai `money/models/uang_kertas_kotak_v1.onnx`
(7 kelas uang kertas k1000..k100000; koin tidak dibaca kamera). Default CLI/`MoneyDetector()` tanpa
argumen masih `uang_v2.onnx` (12 kelas: kertas, koin, lain). Implementasi memakai **onnxruntime** saja (tanpa
ultralytics/torch), jadi install cepat dan hemat RAM/disk — cocok untuk laptop server CPU.

## Isi folder

```
ai/
├── money/
│   ├── predict.py       # detektor uang: CLI + class MoneyDetector
│   └── models/          # model ONNX uang
├── mpu6050/
│   ├── train.py         # training/evaluasi Random Forest
│   ├── predict.py       # load dan prediksi model MPU
│   └── models/          # model dan laporan evaluasi MPU
├── requirements.txt    # dependency kedua model
└── setup.bat           # buat venv + install dependency (Windows)
```

## Setup (sekali saja, di Windows)

Klik dua kali `setup.bat`, atau dari cmd:

```bat
cd C:\Users\mutaq\Documents\code\SIC\sic_kotakamal\ai
setup.bat
```

## Pakai dari terminal

```bat
.venv\Scripts\python money\predict.py foto.jpg
.venv\Scripts\python money\predict.py folder_foto\ --save hasil\     :: simpan foto berkotak
.venv\Scripts\python money\predict.py ..\photos\top --save hasil\    :: foto asli dari ESP32-CAM
```

Contoh output:

```
foto.jpg  ->  status=ok  total=Rp10.000
   k10000  conf 0.95  yakin
```

- `status=ok`    semua confidence >= 0,85 → langsung catat
- `status=ragu`  ada yang < 0,85 → hasil belum yakin; fallback Gemini belum diimplementasikan
- `status=kosong`tidak ada uang terdeteksi

## Pakai dari kode lain (mis. server FastAPI)

```python
from ai.money.predict import MoneyDetector

det = MoneyDetector()                 # default: ai/money/models/uang_v2.onnx, CPU
hasil = det.predict(jpeg_bytes)       # path, bytes JPEG (ESP32-CAM), array BGR, atau PIL.Image
hasil["status"]   # "ok" | "ragu" | "kosong"
hasil["total"]    # total rupiah yang yakin
hasil["items"]    # [{"kelas","nominal","jenis","confidence","yakin","box":[x1,y1,x2,y2]}, ...]
hasil["result"]   # gambar BGR dengan kotak + label
```

## Otomatis: server.py (deteksi foto + klasifikasi MPU)

`server.py` di root menerima foto di port 8000 (`/capture?cam=`) dari
`firmware/esp32_cam/esp32_cam.ino`. ESP32-CAM mengirim foto untuk deteksi uang,
dan ESP32 main mengirim fitur MPU ke `POST /mpu/predict`. Hasil MPU terbaru tersedia di
`GET /mpu/latest`. Begitu foto masuk, langsung dideteksi:

- `photos/<cam>/<waktu>.jpg` — foto asli
- `hasil/<cam>/<waktu>.jpg`  — foto berkotak (label + confidence)
- `hasil/log.txt`           — ringkasan per deteksi (juga dicetak di terminal)
- `hasil/latest.json`       — hasil deteksi terakhir (untuk dashboard/browser)

Jalankan (dari folder `ai/`, pakai venv AI):

```bash
.venv/bin/python ../server.py            # Linux
.venv\Scripts\python ..\server.py        # Windows
```

Browser `http://localhost:8000` menampilkan foto + hasil terakhir. Matikan dengan Ctrl+C.
Hasil deteksi tidak disimpan sebagai file terpisah per foto selain yang di atas; kalau mau
dipakai untuk dashboard SQLite, `latest.json`/`log.txt` bisa dibaca.

## Catatan

- Ambang yakin bisa diubah: `--thr 0.85` (default) atau `--conf 0.25` (ambang deteksi awal).
- Foto asli dari kotak bisa menghasilkan `ragu` (LED, pantulan, uang terlipat). Status ini belum
  menjalankan fallback otomatis; nominalnya tidak dihitung sebagai hasil yakin.
- File ini versi ringan dari `code/ai/ai/yolo/predict.py` (yang pakai ultralytics). Hasil
  deteksi setara; tanpa ketergantungan torch.

## Klasifikasi gerakan MPU6050 (scikit-learn)

Model gerakan dilatih dari **data bersih per detik**: `../data_bersih/Normal.csv`,
`Diguncang.csv`, `Diangkat.csv`, dan `Terguling.csv`. Folder `data_bersih/raw/`
berisi sampel MPU6050 50 Hz hasil cleaning, tetapi tidak dipakai oleh model scikit-learn.

```bash
python ai/mpu6050/train.py
```

Script memeriksa fitur, label, sesi, nilai kosong, dan duplikasi. Evaluasi memakai
3-fold `StratifiedGroupKFold` berdasarkan `sesi`, supaya satu sesi tidak tersebar
antara data latih dan validasi. Hasil model Random Forest dan confusion matrix
disimpan di `ai/mpu6050/models/`. Inputnya sepuluh fitur sensor; metadata seperti label,
sesi, isi kotak, dan waktu bukan fitur model.

Untuk prediksi live, `server.py` memuat model ini bersama detektor uang. ESP32 main menghitung fitur
MPU6050 setiap detik dan mengirim JSON melalui Wi-Fi ke `POST /mpu/predict`. Hasil tampil di terminal
server, halaman `http://localhost:8000`, endpoint `GET /mpu/latest`, dan `hasil/mpu_log.txt`.
Tidak perlu membuka Serial Monitor untuk inferensi live. Firmware ESP32 main harus sudah berisi
pengiriman fitur HTTP; USB hanya digunakan untuk flashing firmware atau perekaman dataset.

`ai/mpu6050/predict.py` berisi fungsi pemuatan dan prediksi yang dipakai server, serta utilitas uji
Serial/JSON manual. ESP32 main membaca label dan confidence dari respons server untuk mengendalikan
buzzer dan peringatan LCD. Dashboard Streamlit (`dashboard.py` di root) membaca `/dashboard.json` dan `/mpu/history`.

