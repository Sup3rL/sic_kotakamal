# Konteks Kerja — infaQu

Nama produk sekarang **infaQu** (tulis persis seperti ini). Nama lama: Smart Kotak Amal, Kotak Amal Cerdas.

Baca [Konteks.md](Konteks.md) untuk desain dan status proyek, [README.md](README.md) untuk peta repository, dan [docs/HOW_TO_USE.md](docs/HOW_TO_USE.md) untuk penggunaan sistem.

## Peta kode dan data

- `firmware/esp32_main/esp32_main.ino`: ESP32 utama; mengirim fitur MPU6050 ke `server.py` melalui HTTP/Wi-Fi. Serial `[FEAT]`/`[RAW]` dipakai untuk perekaman dataset.
- `firmware/esp32_cam/esp32_cam.ino`: ESP32-CAM mengambil foto dan mengirimnya melalui HTTP ke `server.py`.
- `scripts/record.py`: rekam fitur per detik dan sampel 50 Hz ke `data/`.
- `scripts/clean_data.py`: baca `data/`, hasilkan `data_bersih/`.
- `ai/README.md`: ringkasan semua AI di proyek ini.
- `ai/money/`: detektor dan model ONNX uang. `server.py` memakai `uang_kertas_kotak_v3.onnx`.
- `ai/mpu6050/train.py`: latih dan evaluasi Random Forest dari `data_bersih/*.csv`, dengan split berdasarkan sesi. Sekaligus membuat `firmware/esp32_main/mpu_model.h`.
- `ai/mpu6050/ekspor_esp32.py`: ubah model `.joblib` menjadi `mpu_model.h`. `esp32_main.ino` memakai header ini: gerakan ditebak di ESP32, server hanya menerima hasilnya.
- `ai/mpu6050/predict.py`: loader dan fungsi inferensi MPU6050 yang dipakai endpoint HTTP server.
- `ai/mpu6050/models/`: model MPU6050 dan laporan evaluasi.
- `dashboard.py`: dashboard Streamlit pengurus; membaca data live dari `server.py` (`/dashboard.json`, `/mpu/history`).
- `dashboard_jamaah.py`: dashboard jemaah, hanya membaca (saldo, buku kas, bukti, perkembangan infak).
- `tampilan/`: gaya bersama kedua dashboard (palet, banner, footer, CSS). `static/`: banner/footer + `sw-alarm.js`.
- `notif_web.py`: notifikasi alarm Web Push ke semua perangkat pengurus (dipakai `server.py`).
- `asisten.py`: tanya jawab catatan kotak; Gemini hanya memilih intent dan periode, angka dihitung Python. Terpasang di dashboard pengurus (tombol bulat kanan bawah, halaman Tanya). Panduan: `docs/ASISTEN.md`, uji: `scripts/uji_asisten.py`.
- `scripts/uji_skenario.py`: uji skenario end-to-end bagian H, hasil ke `docs/hasil_uji/`.
- `firmware/*/wifi_setup.h`: portal Wi-Fi + alamat server dari HP (WiFiManager); kedua salinan harus identik.
- `firmware/*/secrets.h`: nilai awal Wi-Fi dan alamat server (git-ignored; template `secrets.example.h`).
- `server.py`: terima foto ESP32-CAM untuk deteksi uang dan fitur MPU dari ESP32 utama untuk klasifikasi gerakan.
- `awan.py`: mode online (Supabase). Aktif hanya kalau `[supabase]` / `SUPABASE_URL` diisi; `server.py` dan dashboard memakai jalur yang sama, tanpanya tetap folder `hasil/`. Server online = `api/index.py` di Vercel, skema database `deploy/supabase.sql`, panduan `docs/Deploy.md`. Fitur baru yang menyimpan data harus jalan di kedua mode.

## Aturan kerja

- Jalankan script dataset dari root repository. Path input/output default diarahkan ke root proyek.
- Model MPU6050 memakai sepuluh fitur numerik di `data_bersih/<Label>.csv`; kolom `sesi` dipakai untuk split, bukan sebagai input model.
- Jalur MPU6050 dan kamera menggunakan HTTP melalui Wi-Fi lokal. Serial USB hanya untuk flashing, debug, dan perekaman dataset; MQTT belum digunakan.
- Jika memindahkan file atau mengubah path, perbarui README dan panduan penggunaan yang terkait.
- Jangan memasukkan kredensial Wi-Fi atau rahasia lain ke laporan atau unggahan publik.

