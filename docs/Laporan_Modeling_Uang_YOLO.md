# Laporan Pemodelan & Evaluasi AI Deteksi Uang Rupiah (YOLO26n / ONNX)

Dokumen ini merangkum tahapan persiapan dataset, pelatihan, evaluasi internal, dan pengujian eksternal untuk model deteksi nominal uang **Smart Kotak Amal (Team BesokKamis)**, melengkapi [Laporan_Modeling_MPU6050.md](Laporan_Modeling_MPU6050.md).

- **Sumber proyek training:** `C:\Users\mutaq\Documents\code\SIC\ai` (`ai/yolo/train.py`, `eval_external.py`, `eval_koin.py`, `data_prep/`)
- **Kode inferensi aktif di repo ini:** [ai/money/predict.py](../ai/money/predict.py) & [server.py](../server.py)
- **Artefak model di repo ini:**
  - [ai/money/models/uang_v2.onnx](../ai/money/models/uang_v2.onnx) (default aktif, **12 kelas**)
  - [ai/money/models/uang_kertas_v2.onnx](../ai/money/models/uang_kertas_v2.onnx) (alternatif, **7 kelas uang kertas**)

---

## 1. Spesifikasi Model & Varian

Kedua model menggunakan arsitektur object detection **YOLO26n** (Ultralytics, input `640×640`), dilatih pada GPU RTX 2050, lalu diekspor ke format **ONNX** (`simplify=True`) agar dapat dijalankan ringan di CPU server melalui `onnxruntime` (~25 ms per gambar pada CPU i5-13500H).

| Model | Run Training | Jumlah Kelas | Daftar Kelas | Catatan Penggunaan |
|---|---|---:|---|---|
| **`uang_v2.onnx`** *(default)* | `runs/uang_yolo26n_v2` | 12 | `k1000`, `k2000`, `k5000`, `k10000`, `k20000`, `k50000`, `k100000`, `c100`, `c200`, `c500`, `c1000`, `lain` | Model utama di `MoneyDetector` (`predict.py` & `server.py`) |
| **`uang_kertas_v2.onnx`** | `runs/uang_kertas_v2` | 7 | `k1000`, `k2000`, `k5000`, `k10000`, `k20000`, `k50000`, `k100000` | *Fine-tune* dari `uang_v2.pt` + foto negatif koin & nampan kosong |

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

## 5. Hasil Uji Eksternal (Data yang Tidak Ikut Training)

Pengujian dilakukan menggunakan `eval_external.py` dan `eval_koin.py` dengan ambang confidence **`0,85`** pada dataset eksternal (sumber: `C:\Users\mutaq\Documents\code\SIC\ai\README.md`):

| Dataset Uji Eksternal | Metrik | `uang_v2` | `uang_kertas_v2` |
|---|---|---:|---:|
| `Rupiah-PCR` (700 foto uang kertas) | Top-1 accuracy | **86,7%** | **86,7%** |
| `deteksi-mata-uang-rupiah` (kertas) | mAP50 | **0,345** | **0,327** |
| `drawrs` (kertas) | mAP50 | **0,386** | **0,375** |
| `Koin emisi 2016` (630 foto) | Top-1 accuracy | **39,0%** | `–` |

---

## 6. Alur Keputusan Inferensi di Sistem Live ([predict.py](../ai/money/predict.py) & [server.py](../server.py))

1. Foto JPEG dari ESP32-CAM (`POST /capture?cam=top`) di-*letterbox* ke `640×640`.
2. Model ONNX dijalankan dengan ambang deteksi awal `conf = 0,25` dan NMS `iou_thr = 0,45`.
3. Setiap deteksi dinilai terhadap ambang yakin **`thr = 0,85`**:
   - **`status = "ok"`:** seluruh item memiliki `confidence >= 0,85` → nominal dijumlahkan, dicatat ke `hasil/total.json`, dan ditampilkan di LCD (`Terima kasih! / Rp...`).
   - **`status = "ragu"`:** ada item dengan `confidence < 0,85` → nominal tidak dijumlahkan agar tidak salah catat; LCD menampilkan `Terima kasih! / Semoga berkah`.
   - **`status = "kosong"`:** tidak ada uang terdeteksi.

---

## 7. Insight, Keterbatasan, & Catatan untuk Laporan

1. **Gap performa `val` vs eksternal:** skor `val` tinggi (`mAP50-95` `0,950`–`0,962`) karena `val` berasal dari distribusi dataset yang sama dengan `train`; pada dataset eksternal dengan sudut/pencahayaan berbeda, akurasi turun (`86,7%` top-1 di `Rupiah-PCR`, `0,345`–`0,386` mAP50 di `deteksi-mata-uang`/`drawrs`).
2. **Koin belum andal dibaca kamera:** pada uji koin eksternal top-1 hanya **39,0%** (Rp100 sering salah karena minimnya variasi fisik di dataset publik). Hal ini sejalan dengan rancangan pemilah koin mekanis pada [Konteks.md](../Konteks.md) atau opsi penggunaan `uang_kertas_v2.onnx` bila kamera khusus uang kertas.
3. **Evaluasi akhir perangkat:** angka evaluasi resmi untuk laporan akhir Study Case perlu dilengkapi dengan pengujian **foto langsung dari ESP32-CAM di dalam kotak amal** (nampan hitam doff + lampu LED).
