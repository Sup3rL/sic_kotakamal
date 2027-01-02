"""Login pengurus untuk dashboard DKM, dan token yang mengunci perintah pengurus di server.py.

Satu password untuk semua pengurus. Password TIDAK disimpan di kode (repo ini publik): yang disimpan hanya
hash-nya (PBKDF2-SHA256, pakai garam acak), di .streamlit/secrets.toml (sudah di .gitignore) atau environment.

    [pengurus]
    password_hash = "pbkdf2_sha256$240000$<garam>$<hash>"
    token = "<acak>"          # dikirim dashboard ke server.py di header X-Token-Pengurus

Buat / ganti password:  python scripts/atur_password.py
Environment (untuk hosting): PENGURUS_PASSWORD_HASH dan PENGURUS_TOKEN.

"Ingat HP ini" memakai tanda di cookie: waktu kedaluwarsa + HMAC dengan hash password sebagai kunci. Tanda
tidak berisi password, tidak bisa dipalsukan tanpa hash, dan semuanya batal sendiri begitu password diganti.
File ini tidak meng-import streamlit, jadi server.py juga bisa memakainya.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SECRETS_FILE = ROOT / ".streamlit" / "secrets.toml"
ITERASI = 240_000
HARI_INGAT = 30
HEADER_TOKEN = "X-Token-Pengurus"


def buat_hash(password: str) -> str:
    garam = secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(garam), ITERASI).hex()
    return f"pbkdf2_sha256${ITERASI}${garam}${h}"


def cek_password(password: str, disimpan: str | None) -> bool:
    try:
        jenis, iterasi, garam, h = (disimpan or "").split("$")
        if jenis != "pbkdf2_sha256":
            return False
        uji = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(garam), int(iterasi)).hex()
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(uji, h)


def _tanda_tangan(hash_: str, kedaluwarsa: int) -> str:
    return hmac.new(hash_.encode("utf-8"), f"pengurus|{kedaluwarsa}".encode(), hashlib.sha256).hexdigest()


def buat_tanda(hash_: str, hari: int = HARI_INGAT, sekarang: float | None = None) -> str:
    kedaluwarsa = int((time.time() if sekarang is None else sekarang) + hari * 86400)
    return f"{kedaluwarsa}.{_tanda_tangan(hash_, kedaluwarsa)}"


def cek_tanda(tanda: str | None, hash_: str | None, sekarang: float | None = None) -> bool:
    if not tanda or not hash_:
        return False
    try:
        kedaluwarsa, ttd = tanda.split(".", 1)
        kedaluwarsa = int(kedaluwarsa)
    except ValueError:
        return False
    if kedaluwarsa < (time.time() if sekarang is None else sekarang):
        return False
    return hmac.compare_digest(ttd, _tanda_tangan(hash_, kedaluwarsa))


_cache: dict = {"mtime": None, "isi": {}}


def _dari_file() -> dict:
    """Bagian [pengurus] dari .streamlit/secrets.toml, dibaca ulang kalau file-nya berubah."""
    try:
        mtime = SECRETS_FILE.stat().st_mtime
    except OSError:
        return {}
    if mtime != _cache["mtime"]:
        try:
            isi = tomllib.loads(SECRETS_FILE.read_text(encoding="utf-8-sig")).get("pengurus", {})
        except (OSError, tomllib.TOMLDecodeError):
            isi = {}
        _cache.update(mtime=mtime, isi=isi if isinstance(isi, dict) else {})
    return _cache["isi"]


def baca() -> dict:
    """{"password_hash": ..., "token": ...}; environment lebih dulu, lalu secrets.toml. Nilai kosong = None."""
    f = _dari_file()
    hasil = {"password_hash": os.environ.get("PENGURUS_PASSWORD_HASH") or f.get("password_hash"),
             "token": os.environ.get("PENGURUS_TOKEN") or f.get("token")}
    return {k: (str(v).strip() or None) if v else None for k, v in hasil.items()}


def token_server() -> str | None:
    return baca()["token"]


def token_cocok(dikirim: str | None, token: str | None) -> bool:
    return bool(token) and hmac.compare_digest((dikirim or "").encode(), token.encode())
