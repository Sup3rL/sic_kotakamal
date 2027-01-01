# Laporan Pemodelan & Evaluasi AI Deteksi Uang Rupiah (YOLO26n / ONNX)

Dokumen ini merangkum tahapan persiapan dataset, pelatihan, evaluasi internal, dan pengujian eksternal untuk model deteksi nominal uang **infaQu (Team BesokKamis)**, melengkapi [Laporan_Modeling_MPU6050.md](Laporan_Modeling_MPU6050.md). Diperbarui 1 Januari 2027.

**Ringkasan:** alat sekarang memakai `uang_kertas_kotak_v3.onnx`, yang dilatih ulang dengan foto dari dalam kotak. Pada 413 foto kotak, hasilnya naik dari 324 benar (78,5%) menjadi 410 benar (99,3%). Batas dari angka ini dijelaskan di bagian 6.

- **Sumber proyek training:** `C:\Users\mutaq\Documents\code\SIC\ai` (`ai/yolo/train.py`, `eval_external.py`, `eval_koin.py`, `eval_primer.py`, `train_primer.py`, `data_prep/`)
- **Kode inferensi aktif di repo ini:** [ai/money/predict.py](../ai/money/predict.py) & [server.py](../server.py)
- **Artefak model di repo ini:**
  - [uang_kertas_kotak_v3.onnx](../ai/money/models/uang_kertas_kotak_v3.onnx) (**dipakai `server.py`**, 7 kelas uang kertas)
  - [uang_kertas_kotak_v2.onnx](../ai/money/models/uang_kertas_kotak_v2.onnx) (cadangan) dan [uang_kertas_kotak_v1.onnx](../ai/money/models/uang_kertas_kotak_v1.onnx) (percobaan pertama)
  - [uang_kertas_v2.onnx](../ai/money/models/uang_kertas_v2.onnx) dan [uang_v2.onnx](../ai/money/models/uang_v2.onnx) (hanya dataset publik)

---

## 1. Spesifikasi Model & Varian

Semua model menggunakan arsitektur object detection **YOLO26n** (Ultralytics, input `640×640`), dilatih pada GPU RTX 2050, lalu diekspor ke format **ONNX** (`simplify=True`) agar dapat dijalankan ringan di CPU server melalui `onnxruntime` (~25 ms per gambar pada CPU i5-13500H).

| Model | Run Training | Jumlah Kelas | Daftar Kelas | Catatan Penggunaan |
|---|---|---:|---|---|
| **`uang_v2.onnx`** | `runs/uang_yolo26n_v2` | 12 | `k1000`, `k2000`, `k5000`, `k10000`, `k20000`, `k50000`, `k100000`, `c100`, `c200`, `c500`, `c1000`, `lain` | Model dasar. Masih bawaan CLI `predict.py`, tidak dipakai `server.py` |
| **`uang_kertas_v2.onnx`** | `runs/uang_kertas_v2` | 7 | `k1000`, `k2000`, `k5000`, `k10000`, `k20000`, `k50000`, `k100000` | *Fine-tune* dari `uang_v2.pt` + foto negatif koin & nampan kosong |
| **`uang_kertas_kotak_v1.onnx`** | `runs/uang_kertas_kotak_v1` | 7 | sama | *Fine-tune* dari `uang_kertas_v2` + foto kotak sendiri |
| **`uang_kertas_kotak_v2.onnx`** | `runs/uang_kertas_kotak_v2` | 7 | sama | *Fine-tune* dari `uang_kertas_v2` + foto kotak yang lebih banyak |
| **`uang_kertas_kotak_v3.onnx`** *(dipakai alat)* | `runs/uang_primer_all` | 7 | sama | *Fine-tune* dari `uang_kertas_kotak_v2` + 413 foto baru dari kotak |

Urutannya: `uang_v2` → `uang_kertas_v2` → `uang_kertas_kotak_v2` → `uang_kertas_kotak_v3`. Koin dikeluarkan dari tugas kamera karena sudah dikenali modul CH-926 dari jumlah pulsa.

---

## 2. Dataset & Strategi Split

### Sumber Dataset Publik
Dataset digabung melalui `ai/yolo/data_prep/merge_dataset.py` (untuk `merged_v2`) dan `make_kertas.py` (untuk `merged_kertas`):
1. **Training & Validation (digabung):** `rupiah-banknotes-dataset` (autolabel via `autolabel_rbd.py`, foto bertanda `cek` dilewati), `roboflow_kertas_koin` (tiap 2 frame video), `roboflow_koin`, `idr-coins`, `uang-2016-2022` (split `train` & `valid`), `Rupiah-Detector` (split `train` & `valid`), serta data sintetis nampan hitam doff/mengkilap + pantulan LED (`synth_black.py`).
2. **Pembersihan label:** bounding box "bagian uang" yang `>= 85%` luasnya berada di dalam box berkelas sama yang lebih besar dibuang (`drop_part_boxes`).
3. **Pencegahan kebocoran data (*anti-leakage*):** frame video dan foto berurutan dipecah menggunakan **block split** (`block_split`), sehingga frame yang berdekatan masuk ke split yang sama (`train` atau `val`). Split `test` dari `uang-2016-2022` dan `Rupiah-Detector` dipisahkan khusus untuk uji eksternal.

### Jumlah Gambar & Distribusi Label

#### A. Dataset `merged_v2` (untuk `uang_v2`)
- **Total gambar:** **16.232 gambar** — Train: **13.466** (83,0%) | Val: **2.766** (17,0%).
- **Total bounding box instance:** Train **18.560** | Val **3.275** (kelas `lain` tidak memiliki instance berlabel pada split ini).

| Kelas | `k1000` | `k2000` | `k5000` | `k10000` | `k20000` | `k50000` | `k100000` | `c100` | `c200` | `c500` | `c1000` | Total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Train** | 1.593 | 1.744 | 1.734 | 1.598 | 1.625 | 1.938 | 1.715 | 1.650 | 1.516 | 2.009 | 1.438 | **18.560** |
| **Val** | 328 | 296 | 334 | 331 | 348 | 333 | 370 | 169 | 161 | 362 | 243 | **3.275** |

#### B. Dataset `merged_kertas` (untuk `uang_kertas_v2`)
- **Total gambar:** **12.513 gambar** — Train: **10.254** (81,9%, termasuk **1.037** foto negatif koin/nampan kosong) | Val: **2.259** (18,1%, termasuk **213** foto negatif).
- **Total bounding box uang kertas:** Train **11.947** | Val **2.340** (`k1000`–`k100000` identik dengan tabel di atas).

#### C. Dataset foto kotak (untuk `uang_kertas_kotak_v1` sampai `v3`)

Foto kotak diambil dengan ESP32-CAM di dalam kotak, lalu dicampur dengan sebagian foto lama supaya model tidak lupa dengan yang sudah dipelajari. Foto kotak di data latih digandakan dan diubah sedikit setiap kali dipakai (augmentasi), jadi jumlah berkas di bawah lebih besar daripada jumlah foto aslinya.

| Dataset | Dipakai untuk | Berkas train | Berkas val | Foto kotak khusus uji |
|---|---|---:|---:|---:|
| `kotak_ft` | `uang_kertas_kotak_v1` | 2.360 | 500 | 13 |
| `kotak_ft2` | `uang_kertas_kotak_v2` | 3.140 | 500 | 105 |
| `primer_all` | `uang_kertas_kotak_v3` | 2.922 | 100 | memakai validasi silang, lihat bagian 6 |

Foto baru untuk v3 berjumlah **413** (30-31 Desember 2026): Rp1.000 63, Rp2.000 50, Rp5.000 50, Rp10.000 39, Rp20.000 50, Rp50.000 50, Rp100.000 106, dan kotak kosong 5. Ada 13 foto yang isinya tidak cocok dengan nama foldernya, jadi labelnya dikoreksi menurut isi foto: 12 foto di folder Rp10.000 ternyata Rp1.000, dan 1 foto di folder Rp100.000 ternyata kosong.

---

## 3. Konfigurasi Training & Augmentasi

| Parameter | `uang_v2` (`uang_yolo26n_v2`) | `uang_kertas_v2` (`uang_kertas_v2`) |
|---|---|---|
| **Bobot awal** | Pretrained `yolo26n` (dilanjutkan hingga 50 epoch) | Fine-tune dari `uang_v2.pt` |
| **Epoch / Patience** | `50` / `12` | `25` / `25` |
| **Batch / ImgSize** | `16` / `640×640` | `16` / `640×640` |
| **Optimizer / `lr0`** | `MuSGD` / `0.01` (`warmup_epochs=3.0`) | `SGD` / `0.002` (`warmup_epochs=0.5`) |
| **Augmentasi orientasi** | **`fliplr=0.0`, `flipud=0.0`** *(nominal tidak dibalik cermin)*, `degrees=10`, `translate=0.1`, `scale=0.5` | Sama |
| **Augmentasi pencahayaan** | `hsv_h=0.015`, `hsv_s=0.6`, `hsv_v=0.5` *(variasi LED/pantulan)*, `mosaic=1.0`, `close_mosaic=10` | Sama |

Model foto kotak memakai pengaturan augmentasi yang sama, dengan perbedaan berikut:

| Parameter | `uang_kertas_kotak_v1` | `uang_kertas_kotak_v2` | `uang_kertas_kotak_v3` |
|---|---|---|---|
| **Bobot awal** | `uang_kertas_v2` | `uang_kertas_v2` | `uang_kertas_kotak_v2` |
| **Epoch** | 30 | 25 | 12 (bobot epoch terakhir) |
| **Optimizer / `lr0`** | `SGD` / `0.002` | `SGD` / `0.002` | `SGD` / `0.002`, `close_mosaic=4` |

---

## 4. Hasil Training & Evaluasi Internal (`val`)

### Metrik Epoch Akhir & Puncak (`results.csv`)

| Model | Epoch | Precision | Recall | mAP50 | mAP50-95 (akhir / puncak) |
|---|---:|---:|---:|---:|---:|
| **`uang_v2`** | 50 | **95,94%** | **95,75%** | **97,83%** | **94,82%** / **94,93%** *(ep. 41; README: 0,950)* |
| **`uang_kertas_v2`** | 25 | **98,66%** | **97,52%** | **99,08%** | **96,13%** / **96,16%** *(ep. 24; README: 0,962)* |

### Ringkasan Confusion Matrix `uang_v2` (`runs/uang_yolo26n_v2_val/confusion_matrix*.png`)

- **Uang kertas (`k1000`–`k100000`):** akurasi per kelas sangat tinggi (`0,98`–`1,00`), yaitu `k1000` **98%** (320/328), `k2000` **98%** (289/296), `k5000` **99%** (330/334), `k10000` **100%** (330/331), `k20000` **98%** (340/348), `k50000` **100%** (333/333), dan `k100000` **99%** (366/370).
- **Koin (`c100`–`c1000`):** akurasi diagonal lebih rendah dan saling tertukar sesama koin: `c100` **88%** (148/169; 15 terprediksi `c500`), `c200` **90%** (145/161; 9 `c500`, 6 `c100`), `c500` **95%** (344/362), `c1000` **95%** (232/243; 8 `c500`).
- **False positive dari latar (`background`):** paling tinggi pada kelas koin (`c500`: 510, `c1000`: 574), diikuti uang kertas (`k1000`: 335, `k50000`: 296, `k5000`: 283).

> Grafik kurva F1/PR/P/R dan gambar confusion matrix tersimpan di `C:\Users\mutaq\Documents\code\SIC\ai\runs\uang_yolo26n_v2_val\` dan `runs\uang_kertas_v2\`.

---

## 5. Hasil Uji Eksternal Model Dataset Publik

Pengujian dilakukan menggunakan `eval_external.py` dan `eval_koin.py` dengan ambang confidence **`0,85`**, yaitu ambang yang dipakai waktu itu. Sekarang alat memakai `0,65`. Model v3 belum diuji pada dataset di tabel ini (sumber: `C:\Users\mutaq\Documents\code\SIC\ai\README.md`):

| Dataset Uji Eksternal | Metrik | `uang_v2` | `uang_kertas_v2` |
|---|---|---:|---:|
| `Rupiah-PCR` (700 foto uang kertas) | Top-1 accuracy | **86,7%** | **86,7%** |
| `deteksi-mata-uang-rupiah` (kertas) | mAP50 | **0,345** | **0,327** |
| `drawrs` (kertas) | mAP50 | **0,386** | **0,375** |
| `Koin emisi 2016` (630 foto) | Top-1 accuracy | **39,0%** | `–` |

---

## 6. Hasil pada Foto Kotak Sendiri (v2 dibanding v3)

Uji ini memakai 413 foto dari ESP32-CAM di dalam kotak, dengan uang terlipat seperti yang biasa dimasukkan orang. "Sebelum" adalah `uang_kertas_kotak_v2`, "sesudah" adalah hasil latihan ulang.

### Cara menguji

Foto yang sudah dipelajari tidak boleh dipakai untuk menilai model yang sama. Karena itu, 413 foto dibagi menjadi 4 kelompok. Model belajar dari 3 kelompok, lalu diuji dengan 1 kelompok yang belum dilihat, dan diulang sampai semua foto mendapat giliran (validasi silang). Tiap nominal dipotong per blok waktu, supaya foto yang berurutan dan mirip tidak terbagi ke data latih dan data uji.

### Hasil

| Uang | Sebelum (v2) | Sesudah (validasi silang) |
|---|---:|---:|
| Rp1.000 | 42 dari 63 (67%) | 62 dari 63 (98%) |
| Rp2.000 | 50 dari 50 (100%) | 50 dari 50 (100%) |
| Rp5.000 | 47 dari 50 (94%) | 50 dari 50 (100%) |
| Rp10.000 | 39 dari 39 (100%) | 38 dari 39 (97%) |
| Rp20.000 | 36 dari 50 (72%) | 50 dari 50 (100%) |
| Rp50.000 | 50 dari 50 (100%) | 50 dari 50 (100%) |
| Rp100.000 | 55 dari 106 (52%) | 105 dari 106 (99%) |
| Kosong | 5 dari 5 (100%) | 5 dari 5 (100%) |
| **Total** | **324 dari 413 (78,5%)** | **410 dari 413 (99,3%)** |

![Confusion matrix sebelum dilatih ulang](gambar/uang_confusion_matrix_sebelum.png)

![Confusion matrix sesudah dilatih ulang](gambar/uang_confusion_matrix_sesudah.png)

- Sebelum dilatih ulang, Rp100.000 paling sering salah, dan Rp20.000 dikira Rp2.000 sebanyak 14 kali.
- Tiga foto yang masih salah: Rp1.000 dikira Rp20.000, Rp10.000 dikira Rp100.000, dan Rp100.000 dikira Rp50.000.
- Dengan ambang 0,65, uang yang dicatat dengan nominal salah turun dari **76 foto menjadi 4 foto**. Empat foto itu adalah tiga kesalahan di atas dan satu foto Rp100.000 yang terhitung dua lembar.

### Batas dari angka 99,3%

- Semua foto berasal dari kotak yang sama pada malam yang sama, dan lembar uangnya kemungkinan banyak yang sama. Pembagian per blok waktu mengurangi kebocoran data, tetapi tidak menghilangkannya.
- Angka ini berasal dari 4 model uji. Model final v3 dilatih dengan cara yang sama memakai semua foto, jadi tidak punya foto uji sendiri dari kumpulan ini.
- Pada 105 foto lama dari awal Desember, v3 benar **91** foto dan v2 benar **94** foto. Untuk foto lama hasilnya sedikit turun, terutama Rp50.000 yang dikira Rp5.000.

Langkah yang paling berguna berikutnya adalah menguji dengan lembar uang lain yang belum pernah difoto. Versi lebih lengkap ada di [Confusion_Matrix_Uang.docx](Confusion_Matrix_Uang.docx).

---

## 7. Alur Keputusan Inferensi di Sistem Live ([predict.py](../ai/money/predict.py) & [server.py](../server.py))

1. Foto JPEG dari ESP32-CAM (`POST /capture?cam=top`) di-*letterbox* ke `640×640`.
2. Model ONNX dijalankan dengan ambang deteksi awal `conf = 0,25` dan NMS `iou_thr = 0,45`.
3. Setiap deteksi dinilai terhadap ambang yakin **`thr = 0,65`**:
   - **`status = "ok"`:** seluruh item memiliki `confidence >= 0,65` → nominal dijumlahkan, dicatat ke `hasil/total.json`, dan ditampilkan di LCD (`Terima kasih! / Rp...`).
   - **`status = "ragu"`:** ada item dengan `confidence < 0,65` → nominal tidak dijumlahkan; LCD menampilkan `Terima kasih! / Semoga berkah`. Fotonya masuk ke panel **Cek infak yang belum terbaca** di dashboard, lalu pengurus mengisi nominalnya.
   - **`status = "kosong"`:** tidak ada uang terdeteksi.

---

## 8. Insight & Keterbatasan

1. **Skor `val` belum menggambarkan hasil di kotak.** Skor `val` tinggi (`mAP50-95` `0,950`–`0,962`) karena `val` berasal dari distribusi dataset yang sama dengan `train`; pada dataset eksternal dengan sudut/pencahayaan berbeda, akurasi turun (`86,7%` top-1 di `Rupiah-PCR`, `0,345`–`0,386` mAP50 di `deteksi-mata-uang`/`drawrs`).
2. **Foto dari kotak sendiri paling berpengaruh.** Model v2 sudah memakai foto kotak, tetapi masih salah pada 89 dari 413 foto baru, terutama Rp100.000. Setelah foto baru ikut dilatih, kesalahannya tinggal 3.
3. **Koin tidak dibaca kamera.** Pada uji koin eksternal, top-1 hanya **39,0%**. Karena itu, koin masuk lewat lubang sendiri dan dikenali modul CH-926.
4. **Model masih perlu diuji lebih luas.** Uang lusuh, cahaya berbeda, dan kotak lain belum diuji. Status `ragu` menahan sebagian kesalahan, tetapi model tetap bisa yakin pada jawaban yang salah.
