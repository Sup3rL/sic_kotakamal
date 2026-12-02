"""Load and run the MPU6050 classifier used by the HTTP server.

The normal live path is ESP32 main -> HTTP POST /mpu/predict -> server.py. No USB
Serial connection is needed for live inference. Optional local diagnostics:
    python ai/mpu6050/predict.py --json '{"mean_x":0,"mean_y":0,"mean_z":1,...}'
    python ai/mpu6050/predict.py --serial COM7  # standalone bench/debug mode only

Serial mode reads the one-row-per-second [FEAT] stream. The deployed HTTP path
prints predictions in server.py; predictions do not currently control actuators.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import joblib

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL = ROOT / "ai" / "mpu6050" / "models" / "mpu6050_rf.joblib"


def load_bundle(model_path: Path = DEFAULT_MODEL):
    bundle = joblib.load(model_path)
    if not isinstance(bundle, dict) or not {"model", "features", "classes"} <= bundle.keys():
        raise ValueError(f"Format model tidak dikenal: {model_path}")
    return bundle


def predict_features(features: dict, bundle=None, model_path: Path = DEFAULT_MODEL):
    """Return the predicted class and Random Forest vote confidence."""
    bundle = bundle or load_bundle(model_path)
    names = bundle["features"]
    try:
        row = [[float(features[name]) for name in names]]
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Input perlu memuat: {', '.join(names)}") from exc
    model = bundle["model"]
    label = str(model.predict(row)[0])
    probabilities = model.predict_proba(row)[0]
    classes = list(model.classes_)
    confidence = float(probabilities[classes.index(label)])
    return {"label": label, "confidence": confidence}


def parse_feature_line(line: str):
    prefix = "[FEAT] "
    if not line.startswith(prefix + "{"):
        return None
    try:
        value = json.loads(line[len(prefix):])
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def run_serial(port: str, baud: int, bundle):
    try:
        import serial
    except ImportError as exc:
        raise SystemExit("Mode Serial memerlukan pyserial: pip install pyserial") from exc

    try:
        connection = serial.Serial(port, baudrate=baud, timeout=1)
    except serial.SerialException as exc:
        raise SystemExit(f"Gagal membuka {port}: {exc}. Tutup Serial Monitor Arduino IDE.") from exc

    try:
        print(f"Terhubung ke {port}; mengaktifkan stream fitur MPU6050...")
        time.sleep(2)  # ESP32 sering restart ketika port USB Serial baru dibuka
        connection.reset_input_buffer()
        connection.write(b"f")
        deadline = time.monotonic() + 8
        stream_on = False
        while time.monotonic() < deadline:
            line = connection.readline().decode("utf-8", errors="ignore").strip()
            if line == "[FEAT] OFF":
                connection.write(b"f")
            elif line == "[FEAT] ON" or parse_feature_line(line) is not None:
                stream_on = True
                break
        if not stream_on:
            raise SystemExit("Stream [FEAT] tidak muncul; cek MPU6050 dan firmware/esp32_main/esp32_main.ino.")

        print("Prediksi aktif. Tekan Ctrl+C untuk berhenti.")
        while True:
            line = connection.readline().decode("utf-8", errors="ignore").strip()
            row = parse_feature_line(line)
            if row is None:
                continue
            result = predict_features(row, bundle=bundle)
            print(f"{result['label']:<10} confidence={result['confidence']:.3f}")
    except KeyboardInterrupt:
        print("\nPrediksi dihentikan.")
    finally:
        # The firmware toggles the stream; turn it off before releasing the COM port.
        try:
            connection.write(b"f")
        except Exception:
            pass
        connection.close()


def main():
    parser = argparse.ArgumentParser(description="Prediksi gerakan dari sensor MPU6050.")
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--serial", metavar="PORT", help="prediksi live, misalnya COM7")
    source.add_argument("--json", help="satu baris JSON fitur dari ESP32")
    parser.add_argument("--baud", type=int, default=115200)
    args = parser.parse_args()

    bundle = load_bundle(args.model)
    if args.serial:
        run_serial(args.serial, args.baud, bundle)
    else:
        print(json.dumps(predict_features(json.loads(args.json), bundle=bundle), ensure_ascii=False))


if __name__ == "__main__":
    main()
