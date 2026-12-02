# Smart Kotak Amal — Team BesokKamis

Proyek SIC Batch 8 Stage 3: kotak amal berbasis ESP32 dengan pencatatan donasi dan klasifikasi gerakan MPU6050.

## Struktur folder

```text
ai/
  money/                   Kode dan model deteksi uang
  mpu6050/                 Kode, model, dan laporan evaluasi gerakan
  requirements.txt         Dependency AI
  setup.bat                Setup environment AI di Windows
data/                      Dataset fitur dan sampel 50 Hz sebelum cleaning
data_bersih/               Dataset hasil cleaning + ringkasan cleaning
docs/                      Panduan penggunaan, dokumen dataset, dan guideline SIC
firmware/
  esp32_main/esp.ino        ESP32 utama: MPU6050, sensor, servo, Serial/HTTP
  esp32_cam/cam.ino         ESP32-CAM: capture dan kirim foto lewat HTTP
  tests/ir_test.ino         Uji sensor IR
photos/                    Foto kamera
scripts/                   Rekam, cleaning, dan utilitas CSV
server.py                  Server deteksi uang + klasifikasi MPU melalui HTTP
dashboard.py               Dashboard Streamlit (live dari server.py atau mode simulasi) + AI Assistant opsional
photo_receiver.py          Receiver foto lama tanpa deteksi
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
tidak perlu menjalankan prediksi melalui Serial. Pastikan firmware `firmware/esp32_main/esp.ino`
sudah diunggah dan alamat `SERVER` menunjuk ke IP laptop. Hasil muncul di terminal server dan
`http://localhost:8000/mpu/latest`. Prediksi belum mengendalikan aktuator ESP32.

## Dashboard Streamlit

```bash
python -m streamlit run dashboard.py
```

Pilih **Live (server.py)** untuk membaca prediksi dari `server.py` (`GET /dashboard.json`), atau **Simulasi**
untuk memutar ulang data sensor asli dari `data_bersih/` tanpa ESP32, server, MQTT, maupun internet.
Tab yang tersedia: Monitoring real-time, Histori, Donasi, Evaluasi Model, dan AI Assistant (Gemini/Ollama, opsional).

## Panduan

- Panduan menjalankan sistem: [docs/HOW_TO_USE.md](docs/HOW_TO_USE.md)
- Alur pengumpulan dan cleaning dataset: [dokumen DOCX](docs/Alur_Pengumpulan_dan_Cleaning_Dataset.docx)
- Guideline Study Case: [dokumen PDF](<docs/Study Case Guideline Stage 3 - SIC 8 + LLM (1).pdf>)

