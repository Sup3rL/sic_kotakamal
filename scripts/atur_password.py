"""Buat atau ganti password pengurus untuk dashboard DKM.

Password diketik di terminal (tidak terlihat) dan yang disimpan hanya hash-nya, di bagian [pengurus]
.streamlit/secrets.toml. File itu sudah di .gitignore. Isi lain di file itu (misalnya kunci Gemini) tidak diubah.
Token untuk server.py dibuat sekali lalu dipakai terus; --token-baru membuat yang baru.

Jalankan dari root repository:
    ai\\.venv\\Scripts\\python scripts\\atur_password.py     # Windows
    ai/.venv/bin/python scripts/atur_password.py          # Linux

Setelah itu nyalakan ulang server.py dan dashboard. Semua HP yang "diingat" harus masuk lagi.
"""
from __future__ import annotations

import argparse
import getpass
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kunci_pengurus  # noqa: E402

PANJANG_MIN = 8


def tulis_bagian(teks: str, hash_: str, token: str) -> str:
    """Ganti (atau tambahkan di akhir) bagian [pengurus]; baris lain tetap."""
    keluar, lewati = [], False
    for baris in teks.splitlines():
        kepala = baris.strip()
        if kepala.startswith("[") and kepala.endswith("]"):
            lewati = kepala == "[pengurus]"
        if not lewati:
            keluar.append(baris)
    while keluar and not keluar[-1].strip():
        keluar.pop()
    bagian = ["", "[pengurus]",
              "# Dibuat scripts/atur_password.py. Hanya hash password yang disimpan, bukan password-nya.",
              f'password_hash = "{hash_}"',
              f'token = "{token}"']
    return "\n".join(keluar + bagian).lstrip("\n") + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--token-baru", action="store_true", help="buat token server.py yang baru")
    args = ap.parse_args()

    while True:
        pw = getpass.getpass("Password pengurus baru (tidak terlihat saat diketik): ")
        if len(pw) < PANJANG_MIN:
            print(f"Minimal {PANJANG_MIN} karakter. Coba lagi.")
            continue
        if getpass.getpass("Ketik sekali lagi: ") != pw:
            print("Tidak sama. Coba lagi.")
            continue
        break

    f = kunci_pengurus.SECRETS_FILE
    f.parent.mkdir(parents=True, exist_ok=True)
    lama = f.read_text(encoding="utf-8-sig") if f.exists() else ""
    token = (None if args.token_baru else kunci_pengurus.baca()["token"]) or secrets.token_urlsafe(32)
    f.write_text(tulis_bagian(lama, kunci_pengurus.buat_hash(pw), token), encoding="utf-8")
    print(f"Tersimpan di {f.relative_to(kunci_pengurus.ROOT)}.")
    print("Nyalakan ulang server.py dan dashboard. HP yang sebelumnya diingat harus masuk lagi.")
    print("Untuk Streamlit Cloud: salin bagian [pengurus] dari file itu ke Settings > Secrets aplikasinya.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
