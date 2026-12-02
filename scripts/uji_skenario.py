"""Uji skenario end-to-end (guideline bagian H): gerakan kotak -> prediksi model -> buzzer/LCD -> dashboard.

Syarat: server.py berjalan, ESP32 utama menyala dan terhubung Wi-Fi (fitur MPU masuk ke /mpu/predict).
Jalankan dari root repository, satu skenario per perintah:

    ai/.venv/bin/python scripts/uji_skenario.py Normal --durasi 20
    ai/.venv/bin/python scripts/uji_skenario.py Diguncang --durasi 20
    ai/.venv/bin/python scripts/uji_skenario.py Diangkat --durasi 20 --catatan "diangkat 20 cm"
    ai/.venv/bin/python scripts/uji_skenario.py Terguling --durasi 20

Alur: tekan Enter, lakukan gerakan selama --durasi detik, lalu script mengambil prediksi di jendela itu dari
GET /mpu/history, menghitung persentase prediksi yang sesuai, confidence rata-rata, dan kapan alarm
seharusnya menyala (logika sama dengan firmware). Setelah itu script menanyakan pengamatan buzzer, LCD,
dan dashboard. Hasil ditambahkan ke docs/hasil_uji/uji_skenario.csv dan tabel Markdown
docs/hasil_uji/tabel_uji.md (siap disalin ke laporan).
"""
from __future__ import annotations

import argparse
import csv
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "docs" / "hasil_uji"
CSV_FILE = OUT_DIR / "uji_skenario.csv"
MD_FILE = OUT_DIR / "tabel_uji.md"
CLASSES = ["Normal", "Diguncang", "Diangkat", "Terguling"]
BUZZER = {"Normal": "mati", "Diguncang": "beep cepat", "Diangkat": "beep tegas berulang", "Terguling": "bunyi terus"}
CONF_MIN, CONFIRM = 0.65, 2  # sama dengan MPU_CONF_MIN dan MPU_CONFIRM_COUNT di esp32_main.ino
FIELDS = ["waktu", "skenario", "durasi_s", "n_prediksi", "sesuai_persen", "conf_rata", "distribusi",
          "alarm_model", "detik_sampai_alarm", "buzzer_sesuai", "lcd_sesuai", "dashboard_update", "catatan"]


def alarm_timeline(rows):
    """Kembalikan (alarm akhir, detik sejak awal saat alarm pertama menyala) memakai logika firmware."""
    alarm, alert, normal, first = "Normal", 0, 0, None
    t0 = rows[0]["t"] if rows else 0
    for r in rows:
        if r["label"] == "Normal":
            alert, normal = 0, normal + 1
            if normal >= CONFIRM:
                alarm = "Normal"
        elif r["confidence"] >= CONF_MIN:
            normal, alert = 0, alert + 1
            if alert >= CONFIRM:
                alarm = r["label"]
                if first is None:
                    first = r["t"] - t0
    return alarm, first


def ask(prompt: str) -> str:
    ans = input(f"{prompt} [y/n/-]: ").strip().lower()
    return {"y": "ya", "n": "tidak"}.get(ans, "-")


def write_markdown():
    with CSV_FILE.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    lines = [
        "| No | Skenario (input sensor) | Prediksi model | Sesuai | Conf. rata-rata | Alarm (detik) | Buzzer | LCD | Dashboard | Catatan |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(rows, 1):
        alarm = r["alarm_model"] + (f" ({r['detik_sampai_alarm']} s)" if r["detik_sampai_alarm"] else "")
        lines.append(f"| {i} | {r['skenario']} {r['durasi_s']} s | {r['distribusi']} | {r['sesuai_persen']}% | "
                     f"{r['conf_rata']} | {alarm} | {r['buzzer_sesuai']} | {r['lcd_sesuai']} | "
                     f"{r['dashboard_update']} | {r['catatan']} |")
    MD_FILE.write_text("# Hasil Uji Skenario (Bagian H)\n\nDibuat otomatis oleh `scripts/uji_skenario.py`.\n\n"
                       + "\n".join(lines) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description="Uji skenario gerakan kotak amal end-to-end.")
    ap.add_argument("skenario", choices=CLASSES)
    ap.add_argument("--durasi", type=int, default=20, help="lama gerakan dalam detik (default 20)")
    ap.add_argument("--server", default="http://localhost:8000")
    ap.add_argument("--catatan", default="")
    args = ap.parse_args()

    try:
        requests.get(f"{args.server}/mpu/history", timeout=2).raise_for_status()
    except requests.RequestException as e:
        sys.exit(f"server.py tidak bisa dihubungi di {args.server}: {e}")

    print(f"Skenario: {args.skenario}. Buzzer yang diharapkan: {BUZZER[args.skenario]}.")
    input(f"Siapkan kotak, tekan Enter, lalu lakukan gerakan '{args.skenario}' selama {args.durasi} detik...")
    start = datetime.now()
    for s in range(args.durasi, 0, -1):
        print(f"\r  merekam... {s:3d} detik lagi ", end="", flush=True)
        time.sleep(1)
    end = datetime.now()
    print("\r  selesai.                         ")
    time.sleep(1.5)  # beri waktu prediksi detik terakhir masuk

    hist = requests.get(f"{args.server}/mpu/history", timeout=3).json()
    rows = []
    for h in hist:
        t = datetime.fromisoformat(h["waktu"])
        if start <= t <= end:
            rows.append({"t": t.timestamp(), "label": h["label"], "confidence": float(h["confidence"])})
    rows.sort(key=lambda r: r["t"])
    if not rows:
        sys.exit("Tidak ada prediksi masuk selama pengujian. Cek ESP32 utama (Wi-Fi, SERVER di secrets.h).")

    count = Counter(r["label"] for r in rows)
    sesuai = 100 * count[args.skenario] / len(rows)
    conf = sum(r["confidence"] for r in rows) / len(rows)
    alarm, first = alarm_timeline(rows)
    distribusi = ", ".join(f"{k} {v}" for k, v in count.most_common())
    print(f"\n{len(rows)} prediksi | sesuai {sesuai:.0f}% | conf rata-rata {conf:.2f} | {distribusi}")
    print(f"Alarm menurut logika firmware: {alarm}" + (f" (menyala setelah {first:.0f} s)" if first is not None else ""))

    buzzer = ask(f"Buzzer sesuai harapan ({BUZZER[args.skenario]})?")
    lcd = ask("LCD sesuai (PERINGATAN! / Kotak <Kelas> untuk kelas bahaya, normal untuk Normal)?")
    dash = ask("Dashboard ikut berubah (prediksi + grafik bergerak)?")
    catatan = args.catatan or input("Catatan (boleh kosong): ").strip()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    new_file = not CSV_FILE.exists()
    with CSV_FILE.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            w.writeheader()
        w.writerow({
            "waktu": start.isoformat(timespec="seconds"), "skenario": args.skenario, "durasi_s": args.durasi,
            "n_prediksi": len(rows), "sesuai_persen": f"{sesuai:.0f}", "conf_rata": f"{conf:.2f}",
            "distribusi": distribusi, "alarm_model": alarm,
            "detik_sampai_alarm": "" if first is None else f"{first:.0f}",
            "buzzer_sesuai": buzzer, "lcd_sesuai": lcd, "dashboard_update": dash, "catatan": catatan,
        })
    write_markdown()
    print(f"Tersimpan: {CSV_FILE.relative_to(ROOT)} dan {MD_FILE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
