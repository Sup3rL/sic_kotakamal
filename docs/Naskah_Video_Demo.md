# Naskah Video Demo — Smart Kotak Amal (Team BesokKamis)

> **Arsip.** Naskah Stage 3. Nama produk (sekarang infaQu) dan angka di dalamnya belum diperbarui.

Target durasi **±6 menit** (syarat guideline 3–7 menit; segmen inference boleh diperpanjang). Urutan mengikuti poin wajib guideline. Kolom "Layar" adalah
yang direkam; kolom "Narasi" boleh dibaca bebas, tidak harus kata per kata.

## Persiapan sebelum merekam

- [ ] Laptop: `server.py` berjalan (Terminal 1) dan dashboard terbuka di `http://localhost:8501` (Terminal 2).
- [ ] Riwayat dashboard bersih: hentikan `server.py`, jalankan `scripts/reset_data.py`, lalu nyalakan lagi `server.py` supaya grafik dimulai dari awal.
- [ ] ESP32 utama dan ESP32-CAM menyala, LCD menampilkan status normal, kotak berdiri di meja.
- [ ] Siapkan uang kertas (mis. Rp10.000) untuk segmen donasi.
- [ ] Buka `ai/mpu6050/models/mpu6050_rf_evaluation.json` atau `docs/Laporan_Modeling_MPU6050.md` untuk segmen alur data (metrik model tidak tampil di dashboard).
- [ ] Rekam layar laptop (OBS/Kazam) dan kamera HP untuk kotak, lalu gabungkan. Pastikan **suara buzzer terdengar**.
- [ ] Jangan sampai layar menampilkan `secrets.h` atau password Wi-Fi.

## Naskah

| Waktu | Segmen (poin wajib) | Layar | Narasi |
|---|---|---|---|
| 0:00–0:30 | **Perkenalan tim & judul** | Slide/judul + wajah anggota | "Kami Team BesokKamis dari [kampus]: [nama 1–4]. Proyek kami Smart Kotak Amal, kotak amal masjid yang bisa mendeteksi gerakan mencurigakan dengan Machine Learning." |
| 0:30–1:10 | **Use-case** | Foto kotak amal masjid, lalu prototipe | "Kotak amal sering diangkat, diguncang, atau dirobohkan pencuri, dan pengurus baru tahu setelah kejadian. Sensor getar dengan ambang tetap sering alarm palsu. Kami melatih model Random Forest untuk membedakan empat kondisi: Normal, Diguncang, Diangkat, dan Terguling." |
| 1:10–2:00 | **Wiring hardware & sensor** | Close-up rangkaian + `docs/Skema_Rangkaian.png` | "Sensor utama MPU6050 di bus I2C sendiri, pin 19 dan 23. Buzzer di GPIO 4 dan LCD I2C sebagai output. Ada juga ESP32-CAM, sensor IR, VL53L0X, dan dua servo untuk pencatatan donasi. Servo mendapat daya dari adaptor 5V 3A terpisah." |
| 2:00–2:50 | **Alur data** | `docs/gambar/alur_sistem.png`, lalu confusion matrix di `docs/Laporan_Modeling_MPU6050.md` | "Kami merekam 12 sesi, 636 baris data bersih, 10 fitur per detik. Data dipisah per sesi supaya pengujian jujur. Akurasi 89,8%, F1 90%. Ini confusion matrix-nya. Saat live, ESP32 mengirim fitur tiap detik lewat HTTP ke laptop, model memprediksi, lalu hasilnya kembali ke ESP32 dan tampil di dashboard." |
| 2:50–4:30 | **Inference berjalan + output fisik** | Split screen: kotak (kamera HP) + kartu **Status kotak** dan grafik **Riwayat** di dashboard | Lakukan berurutan, tiap gerakan ±10 detik, sebut apa yang terlihat: (1) kotak diam → "prediksi Normal, buzzer diam"; (2) masukkan uang dan ketuk kotak → "tetap Normal, tidak ada alarm palsu"; (3) guncang → "Diguncang, buzzer beep cepat, LCD PERINGATAN"; (4) angkat → "Diangkat, pola buzzer berbeda"; (5) gulingkan → "Terguling, buzzer bunyi terus"; (6) tegakkan → "dua detik Normal, alarm mati". Tunjuk grafik gerakan 10 menit dan daftar aktivitas terakhir. |
| 4:30–5:15 | Donasi (fitur pendukung) | Masukkan uang → LCD → banner **Infak terkumpul** di dashboard | "Uang masuk terdeteksi IR, kamera memotret, model membaca nominal, LCD menampilkan terima kasih dan nominalnya, dashboard mencatat total." |
| 5:15–5:45 | **Penutup & kesimpulan** | Tim + kotak | "Model ML kami membedakan empat kondisi dengan akurasi 89,8%, menggerakkan buzzer dan LCD secara otomatis, dan bisa dipantau real-time lewat dashboard. Ke depan kami ingin menambah data dari operator lain dan notifikasi ke ponsel pengurus. Terima kasih." |

## Tips

- Rekam segmen 2:50–4:30 dalam satu take tanpa potongan, karena juri menilai "runtime sistem".
- Uji semua gerakan sekali sebelum merekam supaya tidak ada kejutan saat take utama.
- Pastikan isi video sinkron dengan laporan: angka akurasi, nama kelas, dan pin harus sama.
