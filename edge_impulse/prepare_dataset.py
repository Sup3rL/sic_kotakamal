"""Siapkan dataset CSV siap-upload untuk Edge Impulse dari data_bersih/raw/.

Jalankan dari root repository:
    python edge_impulse/prepare_dataset.py

Setiap file output berisi satu segmen kontinu (tanpa jeda servo > 500 ms),
dengan kolom `timestamp,ax,ay,az,gx,gy,gz` dan timestamp dimulai dari 0 ms.
Nama file memakai pola `<Label>.<sesi>_<seg>.csv` agar Edge Impulse otomatis
mengenali label dari nama file. Pembagian train/test dipisah berdasarkan sesi.
"""
from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RAW_DIR = ROOT / "data_bersih" / "raw"
DEFAULT_OUT_DIR = Path(__file__).resolve().parent / "dataset"

LABELS = ["Normal", "Diguncang", "Diangkat", "Terguling"]
SENSOR_COLS = ["ax", "ay", "az", "gx", "gy", "gz"]
OUT_COLS = ["timestamp", *SENSOR_COLS]

# Sesi setengah isi dijadikan set testing (tidak bocor ke training).
TEST_SESSIONS = {"s02", "s05", "s08", "s11"}
MAX_GAP_MS = 500
MIN_SEGMENT_SAMPLES = 50  # minimal ~1 detik pada 50 Hz (cocok dengan window 1000 ms)


def split_continuous_segments(rows: list[dict[str, str]]) -> list[list[dict[str, str]]]:
    """Pecah baris satu sesi menjadi segmen kontinu berdasarkan lonjakan timestamp."""
    if not rows:
        return []
    segments: list[list[dict[str, str]]] = []
    current = [rows[0]]
    prev_t = int(float(rows[0]["timestamp"]))
    for row in rows[1:]:
        t = int(float(row["timestamp"]))
        if t < prev_t or (t - prev_t) > MAX_GAP_MS:
            segments.append(current)
            current = [row]
        else:
            current.append(row)
        prev_t = t
    segments.append(current)
    return [seg for seg in segments if len(seg) >= MIN_SEGMENT_SAMPLES]


def write_segment_csv(path: Path, segment: list[dict[str, str]]) -> None:
    t0 = int(float(segment[0]["timestamp"]))
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(OUT_COLS)
        for row in segment:
            rel_ms = int(float(row["timestamp"])) - t0
            writer.writerow([rel_ms, *(row[col] for col in SENSOR_COLS)])


def main() -> None:
    parser = argparse.ArgumentParser(description="Konversi data_bersih/raw/ ke format Edge Impulse.")
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW_DIR)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args()

    if not args.raw_dir.is_dir():
        raise SystemExit(f"Folder sumber tidak ditemukan: {args.raw_dir}")

    train_dir = args.out_dir / "training"
    test_dir = args.out_dir / "testing"
    train_dir.mkdir(parents=True, exist_ok=True)
    test_dir.mkdir(parents=True, exist_ok=True)

    # Bersihkan CSV lama agar sinkron dengan data_bersih/raw/ terbaru.
    for folder in (train_dir, test_dir):
        for old_file in folder.glob("*.csv"):
            old_file.unlink()

    summary: dict[str, dict[str, int]] = {
        "training": defaultdict(int),
        "testing": defaultdict(int),
    }
    file_counts = {"training": 0, "testing": 0}

    for label in LABELS:
        src = args.raw_dir / f"{label}.csv"
        if not src.is_file():
            raise SystemExit(f"File tidak ditemukan: {src}")

        by_session: dict[str, list[dict[str, str]]] = defaultdict(list)
        with src.open("r", newline="", encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                by_session[row["sesi"].strip()].append(row)

        for session, rows in sorted(by_session.items()):
            rows.sort(key=lambda r: int(float(r["timestamp"])))
            split_name = "testing" if session in TEST_SESSIONS else "training"
            target_dir = test_dir if split_name == "testing" else train_dir

            for idx, seg in enumerate(split_continuous_segments(rows), start=1):
                out_path = target_dir / f"{label}.{session}_{idx:02d}.csv"
                write_segment_csv(out_path, seg)
                summary[split_name][label] += len(seg)
                file_counts[split_name] += 1

    print(f"Dataset Edge Impulse dibuat di: {args.out_dir}")
    for split_name in ("training", "testing"):
        total_rows = sum(summary[split_name].values())
        per_label = ", ".join(f"{lb}={summary[split_name][lb]}" for lb in LABELS)
        print(f"  {split_name:<8}: {file_counts[split_name]:2d} file, {total_rows:5d} sampel ({per_label})")


if __name__ == "__main__":
    main()
