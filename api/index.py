"""Pintu masuk Vercel. Semua alamat (/mpu/predict, /capture, /lcd, /push/..., /admin/...) dilayani server.py yang
sama dengan di laptop; data disimpan di Supabase (awan.py, deploy/supabase.sql). Panduan: docs/Deploy.md.

Vercel menjalankan `app` (WSGI) di file ini. `app` meneruskan tiap permintaan ke server.Handler apa adanya, jadi
tidak ada logika server yang ditulis dua kali.

Environment di Vercel (Settings > Environment Variables): SUPABASE_URL, SUPABASE_KEY, PENGURUS_TOKEN.
"""
import io
import socketserver
import sys
from pathlib import Path
from urllib.parse import parse_qsl, quote, urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import server  # noqa: E402

BUANG_HEADER = {"server", "date", "connection"}


class _Soket:
    """Pengganti soket: permintaan dibaca dari memori, balasan ditulis ke memori."""

    def __init__(self, permintaan: bytes):
        self._masuk = io.BytesIO(permintaan)
        self.keluar = io.BytesIO()

    def makefile(self, mode, *args, **kwargs):
        return self._masuk if "r" in mode else self.keluar

    def sendall(self, data):
        self.keluar.write(data)


class _Server:
    server_name, server_port = "vercel", 443


def _jalur(environ) -> str:
    """Alamat asli. vercel.json menambahkan ?__jalur=/alamat/asli; kalau Vercel memberi /api/index, dipulihkan."""
    path = environ.get("PATH_INFO") or "/"
    q = parse_qsl(environ.get("QUERY_STRING", ""), keep_blank_values=True)
    asli = next((v for k, v in q if k == "__jalur"), None)
    q = [(k, v) for k, v in q if k != "__jalur"]
    if asli is not None and path.startswith("/api"):
        path = "/" + asli.lstrip("/")
    return quote(path) + (f"?{urlencode(q)}" if q else "")


def app(environ, start_response):
    panjang = int(environ.get("CONTENT_LENGTH") or 0)
    isi = environ["wsgi.input"].read(panjang) if panjang > 0 else b""
    baris = [f"{environ.get('REQUEST_METHOD', 'GET')} {_jalur(environ)} HTTP/1.1"]
    for k, v in environ.items():
        if k.startswith("HTTP_") and k not in ("HTTP_CONTENT_LENGTH", "HTTP_CONTENT_TYPE"):
            baris.append(f"{k[5:].replace('_', '-').title()}: {v}")
    if environ.get("CONTENT_TYPE"):
        baris.append(f"Content-Type: {environ['CONTENT_TYPE']}")
    baris.append(f"Content-Length: {len(isi)}")
    soket = _Soket(("\r\n".join(baris) + "\r\n\r\n").encode("latin-1") + isi)
    ip = (environ.get("HTTP_X_FORWARDED_FOR") or environ.get("REMOTE_ADDR") or "0.0.0.0").split(",")[0].strip()
    server.Handler(soket, (ip, 0), _Server())

    kepala, _, badan = soket.keluar.getvalue().partition(b"\r\n\r\n")
    baris = kepala.decode("latin-1").split("\r\n")
    status = baris[0].split(" ", 1)[1] if " " in baris[0] else "500 Internal Server Error"
    header = []
    for b in baris[1:]:
        k, _, v = b.partition(":")
        if k and k.strip().lower() not in BUANG_HEADER:
            header.append((k.strip(), v.strip()))
    start_response(status, header)
    return [badan]


# socketserver menulis balasan lewat sendall() kalau wbufsize = 0 (bawaan StreamRequestHandler)
assert socketserver.StreamRequestHandler.wbufsize == 0
