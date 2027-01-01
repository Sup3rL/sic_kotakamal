"""Train and evaluate the MPU6050 motion model using the cleaned feature CSVs.

Run from the repository root:
    python ai/mpu6050/train.py                           # 50 pohon, kedalaman 10 (muat di ESP32)
    python ai/mpu6050/train.py --pohon 500 --kedalaman 0 # model besar lama (hanya untuk server)

Selain model .joblib (dipakai server.py), script ini juga membuat firmware/esp32_main/mpu_model.h
supaya ESP32 bisa menebak gerakan sendiri tanpa server (lihat ekspor_esp32.py).

Only data_bersih/<Label>.csv is used. The data_bersih/raw files are 50 Hz
sensor samples and are intentionally not used by this feature-based model.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import joblib
import sklearn
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.model_selection import StratifiedGroupKFold

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA = ROOT / "data_bersih"
DEFAULT_MODEL = ROOT / "ai" / "mpu6050" / "models" / "mpu6050_rf.joblib"
DEFAULT_REPORT = ROOT / "ai" / "mpu6050" / "models" / "mpu6050_rf_evaluation.json"

LABELS = ["Normal", "Diguncang", "Diangkat", "Terguling"]
FEATURES = [
    "mean_x", "mean_y", "mean_z",
    "std_x", "std_y", "std_z",
    "acc_max", "acc_min", "gyro_max", "gyro_mean",
]


def load_dataset(data_dir: Path):
    X: list[list[float]] = []
    y: list[str] = []
    groups: list[str] = []
    rows_per_class: dict[str, int] = {}
    seen: set[tuple[str, ...]] = set()

    for expected_label in LABELS:
        path = data_dir / f"{expected_label}.csv"
        if not path.is_file():
            raise FileNotFoundError(f"CSV dataset bersih tidak ditemukan: {path}")
        count = 0
        with path.open("r", newline="", encoding="utf-8-sig") as stream:
            reader = csv.DictReader(stream)
            required = set(FEATURES + ["label", "sesi"])
            missing = required.difference(reader.fieldnames or [])
            if missing:
                raise ValueError(f"Kolom {sorted(missing)} tidak ada di {path}")
            for line_number, row in enumerate(reader, start=2):
                if row["label"] != expected_label:
                    raise ValueError(
                        f"Label {row['label']!r} tidak cocok dengan {path.name}:{line_number}"
                    )
                session = (row["sesi"] or "").strip()
                if not session:
                    raise ValueError(f"Sesi kosong di {path.name}:{line_number}")
                try:
                    values = [float(row[name]) for name in FEATURES]
                except (TypeError, ValueError) as exc:
                    raise ValueError(
                        f"Fitur kosong/bukan angka di {path.name}:{line_number}"
                    ) from exc
                if not all(math.isfinite(value) for value in values):
                    raise ValueError(f"Nilai non-finite di {path.name}:{line_number}")

                key = (expected_label, *(format(value, ".12g") for value in values))
                if key in seen:
                    raise ValueError(
                        f"Baris fitur duplikat terdeteksi di {path.name}:{line_number}; "
                        "jalankan ulang scripts/clean_data.py lalu periksa ringkasan cleaning."
                    )
                seen.add(key)
                X.append(values)
                y.append(expected_label)
                groups.append(session)
                count += 1
        rows_per_class[expected_label] = count

    for label in LABELS:
        sessions = {session for session, target in zip(groups, y) if target == label}
        if len(sessions) < 3:
            raise ValueError(
                f"Kelas {label} hanya memiliki {len(sessions)} sesi; perlu sedikitnya 3 "
                "untuk evaluasi 3-fold berdasarkan sesi."
            )
    return X, y, groups, rows_per_class


def make_model(pohon: int = 50, kedalaman: int | None = 10):
    """50 pohon x kedalaman 10: akurasi hampir sama dengan 500 pohon (selisih <0,5 poin pada data ini)
    tetapi sekitar 10x lebih kecil, jadi muat di flash ESP32."""
    return RandomForestClassifier(
        n_estimators=pohon,
        max_depth=kedalaman,
        max_features="sqrt",
        class_weight="balanced_subsample",
        random_state=42,
        n_jobs=-1,
    )


def main():
    parser = argparse.ArgumentParser(description="Latih model gerakan MPU6050 dari data bersih.")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--model-out", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--report-out", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--pohon", type=int, default=50, help="jumlah pohon (default 50)")
    parser.add_argument("--kedalaman", type=int, default=10, help="kedalaman maks pohon, 0 = bebas (default 10)")
    parser.add_argument("--header-out", type=Path, default=ROOT / "firmware" / "esp32_main" / "mpu_model.h",
                        help="header C untuk ESP32")
    parser.add_argument("--tanpa-header", action="store_true", help="jangan buat header ESP32")
    args = parser.parse_args()
    kedalaman = args.kedalaman or None

    X, y, groups, rows_per_class = load_dataset(args.data_dir)
    splitter = StratifiedGroupKFold(n_splits=3, shuffle=True, random_state=42)
    oof_predictions = [""] * len(y)
    folds = []

    for fold, (train_idx, test_idx) in enumerate(splitter.split(X, y, groups), start=1):
        model = make_model(args.pohon, kedalaman)
        X_train = [X[i] for i in train_idx]
        y_train = [y[i] for i in train_idx]
        X_test = [X[i] for i in test_idx]
        y_test = [y[i] for i in test_idx]
        model.fit(X_train, y_train)
        predictions = model.predict(X_test)
        for index, prediction in zip(test_idx, predictions):
            oof_predictions[index] = str(prediction)
        folds.append({
            "fold": fold,
            "train_sessions": sorted({groups[i] for i in train_idx}),
            "test_sessions": sorted({groups[i] for i in test_idx}),
            "accuracy": float(accuracy_score(y_test, predictions)),
            "test_rows": len(test_idx),
        })

    if any(not prediction for prediction in oof_predictions):
        raise RuntimeError("Sebagian baris tidak memperoleh prediksi validasi.")
    matrix = confusion_matrix(y, oof_predictions, labels=LABELS)
    class_report = classification_report(
        y, oof_predictions, labels=LABELS, output_dict=True, zero_division=0
    )
    oof_metrics = {
        "accuracy": float(accuracy_score(y, oof_predictions)),
        "macro_precision": class_report["macro avg"]["precision"],
        "macro_recall": class_report["macro avg"]["recall"],
        "macro_f1": class_report["macro avg"]["f1-score"],
        "weighted_f1": class_report["weighted avg"]["f1-score"],
        "classification_report": class_report,
        "confusion_matrix_labels_order": LABELS,
        "confusion_matrix": matrix.tolist(),
    }
    created_at = datetime.now(timezone.utc).isoformat()
    report = {
        "model": "RandomForestClassifier",
        "n_estimators": args.pohon,
        "max_depth": kedalaman,
        "dataset": str(args.data_dir.resolve()),
        "validation": "3-fold StratifiedGroupKFold grouped by recording session",
        "features": FEATURES,
        "classes": LABELS,
        "rows": len(y),
        "rows_per_class": rows_per_class,
        "unique_sessions": sorted(set(groups)),
        "folds": folds,
        "out_of_fold": oof_metrics,
        "data_limitations": (
            "All sessions were recorded by one person in a controlled setting; "
            "evaluation estimates performance on unseen sessions from that recorder."
        ),
        "created_at_utc": created_at,
        "scikit_learn_version": sklearn.__version__,
    }

    # Final deployable model uses every cleaned row after grouped CV evaluation.
    final_model = make_model(args.pohon, kedalaman)
    final_model.fit(X, y)
    bundle = {
        "model": final_model,
        "features": FEATURES,
        "classes": LABELS,
        "model_name": "mpu6050_random_forest_cleaned",
        "dataset": "data_bersih/<Label>.csv",
        "trained_at_utc": created_at,
        "scikit_learn_version": sklearn.__version__,
        "validation": report["validation"],
        "training_rows": len(y),
        "rows_per_class": rows_per_class,
    }

    args.model_out.parent.mkdir(parents=True, exist_ok=True)
    args.report_out.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, args.model_out)
    args.report_out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"Sumber: {args.data_dir}")
    print(f"Dataset: {len(y)} baris, {len(set(groups))} sesi, {len(LABELS)} kelas")
    print(f"Baris per kelas: {rows_per_class}")
    print("Evaluasi out-of-fold berdasarkan sesi:")
    print(f"  accuracy       : {oof_metrics['accuracy']:.3f}")
    print(f"  macro precision: {oof_metrics['macro_precision']:.3f}")
    print(f"  macro recall   : {oof_metrics['macro_recall']:.3f}")
    print(f"  macro F1       : {oof_metrics['macro_f1']:.3f}")
    print("Confusion matrix (aktual per baris, prediksi per kolom; urutan kelas: "
          + ", ".join(LABELS) + "):")
    for row in matrix.tolist():
        print("  " + " ".join(f"{value:4d}" for value in row))
    print(f"Model siap pakai: {args.model_out}")
    print(f"Laporan evaluasi: {args.report_out}")
    if not args.tanpa_header:
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from ekspor_esp32 import ekspor
        header, info = ekspor(bundle)
        args.header_out.parent.mkdir(parents=True, exist_ok=True)
        args.header_out.write_text(header, encoding="utf-8")
        print(f"Header ESP32    : {args.header_out} ({info['pohon']} pohon, ±{info['kb']:.1f} KB tabel)")


if __name__ == "__main__":
    main()
