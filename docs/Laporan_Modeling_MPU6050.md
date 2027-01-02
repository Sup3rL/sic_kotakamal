# Laporan Pemodelan & Evaluasi AI Gerakan MPU6050 (Scikit-learn)

Dokumen ini merangkum tahapan **Split → Train/Test → Modeling → Evaluation** untuk model deteksi gangguan/gerakan **infaQu (Team BesokKamis)**, melanjutkan dokumentasi pengumpulan dan pembersihan dataset pada [Alur_Pengumpulan_dan_Cleaning_Dataset.docx](Alur_Pengumpulan_dan_Cleaning_Dataset.docx).

- **Script training:** [ai/mpu6050/train.py](../ai/mpu6050/train.py)
- **Script inferensi:** [ai/mpu6050/predict.py](../ai/mpu6050/predict.py) & [server.py](../server.py)
- **Artefak model:** [ai/mpu6050/models/mpu6050_rf.joblib](../ai/mpu6050/models/mpu6050_rf.joblib)
- **Laporan JSON mentah:** [ai/mpu6050/models/mpu6050_rf_evaluation.json](../ai/mpu6050/models/mpu6050_rf_evaluation.json)
- **Versi C untuk ESP32:** [firmware/esp32_main/mpu_model.h](../firmware/esp32_main/mpu_model.h), dibuat oleh [ekspor_esp32.py](../ai/mpu6050/ekspor_esp32.py) (dipakai `esp32_main.ino`: model berjalan di ESP32)
- **Waktu pelatihan tercatat:** `2027-01-01T07:31:53Z` (`scikit-learn` v1.9.0)

> **Yang berubah dari model 28 November 2026:** jumlah pohon turun dari 500 menjadi 50 dan kedalamannya dibatasi 10, supaya model muat di ESP32. Ukuran file turun dari 5,6 MB menjadi 0,5 MB. Akurasinya hampir sama, dari 89,78% menjadi 89,62%. Datanya tidak berubah. Laporan Stage 3 (`.docx`/`.pdf`) dan gambar `gambar/mpu6050_*.png` masih memakai angka model lama.

---

## 1. Ringkasan Dataset Bersih

Data bersumber dari folder `data_bersih/` (`Normal.csv`, `Diguncang.csv`, `Diangkat.csv`, `Terguling.csv`) hasil pembersihan 12 sesi rekaman MPU6050 (masing-masing berdurasi 60 detik pada 50 Hz, dengan 3 variasi isi kotak: `kosong`, `setengah`, `penuh`).

| Kelas | Sesi | Baris Awal (`data/`) | Dibuang (Servo / Transisi) | Baris Bersih (`data_bersih/`) | Proporsi |
|---|---|---:|---:|---:|---:|
| `Normal` | `s01, s02, s03` | 181 | 41 servo + 12 transisi | **128** | 20,1% |
| `Diguncang` | `s04, s05, s06` | 181 | 12 transisi | **169** | 26,6% |
| `Diangkat` | `s07, s08, s09` | 182 | 12 transisi | **170** | 26,7% |
| `Terguling` | `s10, s11, s12` | 181 | 12 transisi | **169** | 26,6% |
| **Total** | **12 sesi** | **725** | **89** | **636** | **100,0%** |

> Jumlah 636 baris data bersih berlabel memenuhi syarat minimal Study Case Stage 3 (minimal 150 baris dan minimal 3 kelas).

### Fitur Input Model (10 Fitur per Detik)

Setiap baris meringkas jendela 1 detik (50 sampel @ 50 Hz, minimal 10 sampel valid) yang dihitung langsung di [firmware/esp32_main/esp32_main.ino](../firmware/esp32_main/esp32_main.ino):

| Fitur | Keterangan | Peran Fisik |
|---|---|---|
| `mean_x`, `mean_y`, `mean_z` | Rata-rata percepatan per sumbu ($g$) | Menunjukkan arah gravitasi (tegak vs miring/rebah) |
| `std_x`, `std_y`, `std_z` | Simpangan baku percepatan per sumbu ($g$) | Mengukur intensitas dan arah getaran |
| `acc_max`, `acc_min` | Magnitudo percepatan total maks & min ($g$) | Menangkap hentakan/benturan dan gerak jatuh/angkat |
| `gyro_max`, `gyro_mean` | Kecepatan putar total maks & rata-rata ($^\circ/\text{s}$) | Membedakan guncangan/putaran cepat dari gerak pelan |

Kolom metadata (`sesi`, `isi`) serta penanda `servo` dan `waktu` **tidak dipakai sebagai fitur model**.

### Contoh Baris Dataset Bersih (`data_bersih/*.csv`)

Contoh masing-masing 1 baris dari 4 kelas pada dataset hasil cleaning:

| `mean_x` | `mean_y` | `mean_z` | `std_x` | `std_y` | `std_z` | `acc_max` | `acc_min` | `gyro_max` | `gyro_mean` | `label` | `sesi` | `isi` |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|
| -0.08892 | 0.06540 | 1.03647 | 0.00255 | 0.00348 | 0.00329 | 1.05130 | 1.03677 | 2.120 | 1.861 | `Normal` | `s01` | `kosong` |
| -0.05239 | 0.00526 | 0.99976 | 0.25768 | 0.07782 | 0.19974 | 2.10056 | 0.47758 | 151.217 | 37.870 | `Diguncang` | `s04` | `kosong` |
| -0.18893 | -0.06492 | 1.02359 | 0.03512 | 0.10183 | 0.21451 | 1.40153 | 0.69955 | 36.765 | 25.664 | `Diangkat` | `s07` | `kosong` |
| -0.87163 | 0.20938 | -0.12045 | 0.39278 | 0.34357 | 0.19947 | 3.35938 | 0.11723 | 186.611 | 74.525 | `Terguling` | `s10` | `kosong` |

---

## 2. Strategi Split Data (Anti-Leakage per Sesi)

Karena baris data pada detik yang berdekatan dalam satu sesi rekaman saling berkorelasi tinggi, pemisahan acak standar (mis. 80:20 acak per baris) berisiko membocorkan pola sesi yang sama ke data latih dan uji.

Untuk mencegah kebocoran tersebut, evaluasi memakai **3-fold `StratifiedGroupKFold`** (`n_splits=3`, `shuffle=True`, `random_state=42`) dengan pengelompokan berdasarkan kolom `sesi`. Pada setiap fold, **2 sesi per kelas (~67%) menjadi data latih** dan **1 sesi per kelas (~33%) menjadi data uji**:

| Fold | Sesi Train (8 sesi) | Baris Train | Sesi Test (4 sesi) | Baris Test | Accuracy Fold |
|---|---|---:|---|---:|---:|
| Fold 1 | `s02, s03, s05, s06, s07, s08, s11, s12` | 425 (66,8%) | `s01, s04, s09, s10` | 211 (33,2%) | **92,89%** |
| Fold 2 | `s01, s02, s04, s05, s08, s09, s10, s11` | 423 (66,5%) | `s03, s06, s07, s12` | 213 (33,5%) | **82,16%** |
| Fold 3 | `s01, s03, s04, s06, s07, s09, s10, s12` | 424 (66,7%) | `s02, s05, s08, s11` | 212 (33,3%) | **93,87%** |

Setelah seluruh 636 baris memperoleh prediksi *out-of-fold* dari ketiga fold di atas, **model final** (`mpu6050_rf.joblib`) dilatih ulang menggunakan seluruh **636 baris** untuk dipakai pada inferensi live.

---

## 3. Konfigurasi Model

Algoritma yang digunakan adalah **`RandomForestClassifier`** dari `scikit-learn`:

| Parameter | Nilai | Alasan |
|---|---|---|
| `n_estimators` | `50` | Hasil hampir sama dengan 500 pohon, tetapi jauh lebih kecil |
| `max_depth` | `10` | Membatasi ukuran tiap pohon supaya model muat di flash ESP32 |
| `max_features` | `"sqrt"` | Standar Random Forest untuk variasi antar pohon |
| `class_weight` | `"balanced_subsample"` | Menyeimbangkan bobot kelas (`Normal` hanya 128 baris vs ~169 baris pada kelas lain) |
| `random_state` | `42` | Reproduktifitas eksperimen |
| `n_jobs` | `-1` | Memanfaatkan seluruh core CPU saat training |

---

## 4. Hasil Evaluasi Out-of-Fold

### Metrik Keseluruhan (636 Baris)

| Metrik | Skor |
|---|---:|
| **Accuracy** | **89,62%** (`0.8962`) |
| **Macro Precision** | **89,89%** (`0.8989`) |
| **Macro Recall** | **90,06%** (`0.9006`) |
| **Macro F1-Score** | **89,88%** (`0.8988`) |
| **Weighted F1-Score** | **89,57%** (`0.8957`) |

### Performa per Kelas

| Kelas | Precision | Recall | F1-Score | Support |
|---|---:|---:|---:|---:|
| `Normal` | 92,54% | 96,88% | 94,66% | 128 |
| `Diguncang` | 86,62% | 80,47% | 83,44% | 169 |
| `Diangkat` | 85,41% | 92,94% | 89,01% | 170 |
| `Terguling` | 95,00% | 89,94% | 92,40% | 169 |

### Confusion Matrix

Baris = label aktual, Kolom = label prediksi:

| Aktual \ Prediksi | `Normal` | `Diguncang` | `Diangkat` | `Terguling` | Total |
|---|---:|---:|---:|---:|---:|
| **`Normal`** | **124** | 1 | 3 | 0 | 128 |
| **`Diguncang`** | 4 | **136** | 21 | 8 | 169 |
| **`Diangkat`** | 4 | 8 | **158** | 0 | 170 |
| **`Terguling`** | 2 | 12 | 3 | **152** | 169 |

---

## 5. Analisis & Insight Hasil Model

1. **Deteksi kondisi aman (`Normal`) sangat kuat (F1 94,66%, Recall 96,88%):**  
   Dari 128 detik kondisi `Normal` (termasuk saat mengetuk meja, memasukkan uang, dan menggeser pelan), hanya 4 detik yang keliru dianggap gangguan (1 `Diguncang`, 3 `Diangkat`). Risiko *false alarm* saat pemakaian normal tergolong rendah.
2. **Deteksi `Terguling` memiliki presisi tertinggi (95,00%):**  
   Perubahan arah vektor gravitasi pada `mean_x`, `mean_y`, dan `mean_z` memisahkan kotak yang rebah/terbalik secara jelas dari posisi tegak.
3. **Kesalahan terbanyak terjadi antara `Diguncang` dan `Diangkat`:**  
   - `21` sampel `Diguncang` terprediksi sebagai `Diangkat` dan `8` sampel `Diangkat` terprediksi sebagai `Diguncang`. Secara fisik, mengangkat kotak dengan cepat juga menimbulkan guncangan/getaran akselerasi sebelum kembali stabil di udara, dan mengguncang kotak ke atas-bawah menyerupai awal gerakan mengangkat.
   - `12` sampel `Terguling` terprediksi sebagai `Diguncang`, umumnya terjadi pada detik transisi saat kotak sedang didorong/dijatuhkan sebelum benar-benar rebah.
   - Untuk skenario keamanan kotak amal, ketiga kelas non-`Normal` (`Diguncang`, `Diangkat`, `Terguling`) sama-sama merupakan **kondisi gangguan/peringatan**, sehingga tertukar di antara ketiganya tidak menghambat alarm. Jika digabung menjadi aman dan gangguan, 498 dari 508 detik gangguan (98,0%) tetap dikenali sebagai gangguan. Hitungan ini per detik dan belum memasukkan syarat keyakinan 0,65 serta dua kali berturut-turut.
4. **Variasi antar sesi terlihat pada Fold 2 (82,16% vs 92,89% dan 93,87%):**  
   Evaluasi berbasis sesi berhasil memperlihatkan perbedaan karakteristik gerak antar sesi rekaman (mis. `s03, s06, s07, s12`).

---

## 6. Penjelasan Logika Program

1. **Ekstraksi fitur di ESP32 ([firmware/esp32_main/esp32_main.ino](../firmware/esp32_main/esp32_main.ino)):**  
   Sensor MPU6050 dibaca setiap `20 ms` (`50 Hz`). Setiap `1.000 ms` (minimal 10 sampel valid), ESP32 menghitung 10 fitur statistik (`mean`, `std`, `acc_max/min`, `gyro_max/mean`) dan memasukkannya ke antrean FreeRTOS (`mpuFeatureQueue`) agar task background mengirimkannya melalui `HTTP POST /mpu/predict` tanpa mengganggu pembacaan sensor maupun aktuator donasi. Pengiriman dilewati sementara ketika servo sedang bergerak (`servoBusyUntil`).
2. **Pelatihan & evaluasi ([ai/mpu6050/train.py](../ai/mpu6050/train.py)):**  
   Script memuat 4 CSV bersih di `data_bersih/`, memvalidasi kelengkapan fitur, keabsahan label/sesi, serta duplikasi baris. Evaluasi dilakukan dengan 3-fold `StratifiedGroupKFold` berbasis `sesi` untuk menghitung metrik *out-of-fold*, lalu `RandomForestClassifier` dilatih ulang pada seluruh 636 baris dan disimpan sebagai bundle `.joblib` beserta `mpu6050_rf_evaluation.json`. Script juga membuat `mpu_model.h`, kecuali dijalankan dengan `--tanpa-header`.
3. **Inferensi server ([ai/mpu6050/predict.py](../ai/mpu6050/predict.py) & [server.py](../server.py)):**  
   Server memuat bundle `.joblib` saat startup. Setiap payload JSON 10 fitur yang masuk ke `POST /mpu/predict` diprediksi kelas dan probabilitasnya, dicatat ke `hasil/mpu_log.txt`, dan ditayangkan ke endpoint `/mpu/latest`, `/dashboard.json`, serta halaman web monitor di port `8000`.
4. **Ekspor ke ESP32 ([ai/mpu6050/ekspor_esp32.py](../ai/mpu6050/ekspor_esp32.py)):**  
   Script mengubah Random Forest menjadi tabel C (sekitar 85 KB) dengan fungsi `mpuPredict()`, tanpa library tambahan. `esp32_main.ino` **belum** memuat header ini, jadi prediksi live masih berjalan di laptop. Setelah dipasang, alarm bisa bekerja walaupun Wi-Fi atau server mati.

---

## 7. Keterbatasan & Kesesuaian dengan Guideline Stage 3

### Keterbatasan Model
- **Satu operator & lokasi terkontrol:** seluruh 12 sesi direkam oleh satu orang di satu tempat; model perlu diuji ulang dengan operator berbeda di kondisi kotak terpasang nyata.
- **Alarm tidak lagi bergantung pada server:** `esp32_main.ino` menjalankan `mpu_model.h` sendiri, jadi alarm tetap bekerja walaupun Wi-Fi atau `server.py` mati. Hasil tebakan ESP32 sama persis dengan model Python pada seluruh 636 baris data.
- **Penanganan getaran servo:** `esp32_main.ino` tidak menebak dan tidak mengirim fitur selama `millis() < servoBusyUntil`, agar getaran motor servo tidak memicu prediksi `Diguncang`.

### Checklist Kesesuaian Guideline Stage 3
- **Sudah sesuai pada tahap pemodelan:** dataset sensor real CSV berlabel (636 baris ≥ 150, 4 kelas ≥ 3), alur lengkap `Collect → Clean → Label → Split → Train/Test → Modeling → Evaluation`, algoritma `scikit-learn`, metrik **Accuracy**, **Precision**, **Recall/F1**, dan **Confusion Matrix**, contoh dataset, logika program, serta insight model.
- **Sudah diimplementasi di luar pemodelan:**
  1. **Respons aktuator fisik (Bagian D & F):** `esp32_main.ino` membaca respons `POST /mpu/predict`; kelas bukan `Normal` dengan confidence ≥ 0,65 dua kali berturut-turut membunyikan buzzer (GPIO 4) dan menampilkan `PERINGATAN!` di LCD.
  2. **Dashboard Streamlit (Bagian G):** `dashboard.py` menampilkan data sensor real-time, hasil prediksi, dan grafik historis. Evaluasi model tidak tampil di dashboard dan dibaca dari laporan ini.
- **Catatan saat Stage 3:**
  1. **Pengujian end-to-end & dokumen final (Bagian H):** menambahkan foto wiring/pengujian skenario, lalu menggabungkan laporan ini ke dokumen akhir **`.docx`** beserta video demo **`.mp4`** (3–7 menit).
