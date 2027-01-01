"""Ubah model Random Forest MPU6050 (joblib) menjadi header C untuk ESP32, tanpa library tambahan.

    python ai/mpu6050/ekspor_esp32.py                      # pakai model default
    python ai/mpu6050/ekspor_esp32.py --model ... --out ...

Hasilnya firmware/esp32_main/mpu_model.h berisi:
    MPU_N_FITUR, MPU_N_KELAS, MPU_KELAS[]      urutan fitur dan nama kelas
    int mpuPredict(const float f[10], float* yakin)
        f     = 10 fitur satu detik, urutan sama dengan FEATURES di train.py
        yakin = rata-rata peluang kelas pemenang dari semua pohon (sama dengan predict_proba)
        kembali indeks kelas di MPU_KELAS
Perhitungannya sama persis dengan scikit-learn: setiap pohon memberi peluang kelas di daunnya,
lalu dirata-rata. Ambang dibulatkan ke float32 ke bawah supaya perbandingan x <= ambang di ESP32
(float 32-bit) memberi cabang yang sama dengan scikit-learn.
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL = ROOT / "ai" / "mpu6050" / "models" / "mpu6050_rf.joblib"
DEFAULT_OUT = ROOT / "firmware" / "esp32_main" / "mpu_model.h"


def _ambang_float32(t: float) -> np.float32:
    """float32 terbesar yang <= t. Untuk x float32: x <= hasil  <=>  x <= t (float64)."""
    t32 = np.float32(t)
    if float(t32) > t:
        t32 = np.nextafter(t32, np.float32(-np.inf))
    return t32


def _f(x: float) -> str:
    s = np.format_float_positional(np.float32(x), unique=True, trim="-")   # presisi float32 penuh
    return (s if any(c in s for c in ".e") else s + ".0") + "f"


def ekspor(bundle: dict) -> tuple[str, dict]:
    model = bundle["model"]
    fitur = list(bundle["features"])
    kelas = [str(k) for k in model.classes_]
    n_kelas = len(kelas)
    feat, thr, kiri, kanan, daun = [], [], [], [], []
    akar = []
    for est in model.estimators_:
        t = est.tree_
        awal = len(feat)
        akar.append(awal)
        for i in range(t.node_count):
            if t.children_left[i] == -1:                      # daun
                v = t.value[i][0].astype(float)
                p = v / v.sum() if v.sum() > 0 else np.full(n_kelas, 1 / n_kelas)
                feat.append(-1)
                thr.append(0.0)
                kiri.append(len(daun) // n_kelas)             # indeks baris di tabel daun
                kanan.append(0)
                daun.extend(p.tolist())
            else:
                feat.append(int(t.feature[i]))
                thr.append(float(_ambang_float32(t.threshold[i])))
                kiri.append(awal + int(t.children_left[i]))
                kanan.append(awal + int(t.children_right[i]))
    n_simpul, n_daun = len(feat), len(daun) // n_kelas
    tipe_idx = "uint16_t" if max(n_simpul, n_daun) < 65535 else "uint32_t"
    baris = lambda xs, per=12: ",\n  ".join(", ".join(xs[i:i + per]) for i in range(0, len(xs), per))
    ukuran = n_simpul * (1 + 4 + 2 * (2 if tipe_idx == "uint16_t" else 4)) + n_daun * n_kelas * 4 + len(akar) * 4
    h = f"""// Dibuat otomatis oleh ai/mpu6050/ekspor_esp32.py pada {datetime.now():%Y-%m-%d %H:%M}. Jangan diedit manual.
// Model : {bundle.get('model_name', 'mpu6050_random_forest')}, {len(model.estimators_)} pohon, kedalaman maks {model.max_depth or 'bebas'}
// Data  : {bundle.get('training_rows', '?')} baris latih. Ukuran tabel ±{ukuran / 1024:.1f} KB (disimpan di flash).
#pragma once
#include <stdint.h>

#define MPU_N_FITUR {len(fitur)}
#define MPU_N_KELAS {n_kelas}
#define MPU_N_POHON {len(akar)}

// Urutan fitur: {", ".join(fitur)}
static const char* const MPU_KELAS[MPU_N_KELAS] = {{{", ".join(f'"{k}"' for k in kelas)}}};

static const uint32_t MPU_AKAR[MPU_N_POHON] = {{
  {baris([str(a) for a in akar])}
}};
static const int8_t MPU_FITUR[{n_simpul}] = {{
  {baris([str(x) for x in feat], 24)}
}};
static const float MPU_AMBANG[{n_simpul}] = {{
  {baris([_f(x) for x in thr], 8)}
}};
static const {tipe_idx} MPU_KIRI[{n_simpul}] = {{
  {baris([str(x) for x in kiri], 16)}
}};
static const {tipe_idx} MPU_KANAN[{n_simpul}] = {{
  {baris([str(x) for x in kanan], 16)}
}};
static const float MPU_DAUN[{n_daun}][MPU_N_KELAS] = {{
  {baris(["{" + ", ".join(_f(x) for x in daun[i:i + n_kelas]) + "}" for i in range(0, len(daun), n_kelas)], 4)}
}};

// Kembalikan indeks kelas (lihat MPU_KELAS); *yakin = peluang kelas itu (0..1).
static inline int mpuPredict(const float f[MPU_N_FITUR], float* yakin) {{
  float total[MPU_N_KELAS] = {{0}};
  for (int p = 0; p < MPU_N_POHON; p++) {{
    uint32_t i = MPU_AKAR[p];
    while (MPU_FITUR[i] >= 0) i = (f[MPU_FITUR[i]] <= MPU_AMBANG[i]) ? MPU_KIRI[i] : MPU_KANAN[i];
    const float* d = MPU_DAUN[MPU_KIRI[i]];
    for (int k = 0; k < MPU_N_KELAS; k++) total[k] += d[k];
  }}
  int terbaik = 0;
  for (int k = 1; k < MPU_N_KELAS; k++) if (total[k] > total[terbaik]) terbaik = k;
  if (yakin) *yakin = total[terbaik] / MPU_N_POHON;
  return terbaik;
}}
"""
    return h, {"pohon": len(akar), "simpul": n_simpul, "daun": n_daun, "kb": ukuran / 1024, "kelas": kelas}


def main():
    ap = argparse.ArgumentParser(description="Ekspor model MPU6050 ke header C untuk ESP32.")
    ap.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    a = ap.parse_args()
    h, info = ekspor(joblib.load(a.model))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(h, encoding="utf-8")
    print(f"Header ESP32: {a.out} ({info['pohon']} pohon, {info['simpul']} simpul, ±{info['kb']:.1f} KB tabel)")


if __name__ == "__main__":
    main()
