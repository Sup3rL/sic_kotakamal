"""Notifikasi alarm lewat Web Push: semua perangkat yang membuka dashboard pengurus (HP, tablet, laptop, PC) ikut
berbunyi saat buzzer kotak berbunyi, walaupun dashboard diminimalkan, browser ditutup, atau layar terkunci.

Alurnya murni website, tanpa aplikasi lain dan tanpa library tambahan:
1. Di dashboard pengurus, tiap perangkat menekan "Aktifkan notifikasi di perangkat ini" sekali. Browser memberi
   alamat push (endpoint) yang didaftarkan ke server.py lewat POST /push/daftar.
2. server.py memanggil PantauAlarm.catat() setiap prediksi MPU (1x per detik). Logikanya sama dengan firmware:
   kelas bahaya dengan keyakinan >= CONF_MIN selama CONFIRM_COUNT detik berturut-turut = alarm menyala.
3. Saat alarm menyala (dan setiap JEDA_ULANG_S detik selama masih menyala), server mengirim push KOSONG ke semua
   endpoint. Push kosong tidak perlu dienkripsi, cukup ditandatangani kunci VAPID (ES256, ditulis di bawah
   dengan Python murni).
4. Service worker di browser (static/sw-alarm.js) bangun, membaca GET /alarm/status, lalu menampilkan notifikasi
   berbunyi. Kotak kembali aman / alarm dihentikan -> notifikasi senyap. Buzzer dimatikan -> notifikasi senyap.

Kunci VAPID dibuat otomatis di hasil/vapid.json (hasil/ tidak di-commit). Untuk server online, isi environment
VAPID_PRIVATE_KEY (angka hex) supaya kuncinya tetap sama; kalau kunci berganti, tiap perangkat perlu
menekan tombol aktifkan lagi.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
OUT_DIR = HERE / "hasil"
VAPID_FILE = OUT_DIR / "vapid.json"
LANGGANAN_FILE = OUT_DIR / "langganan_push.json"

CONF_MIN = 0.65          # sama dengan MPU_CONF_MIN di firmware/esp32_main/esp32_main.ino
CONFIRM_COUNT = 2        # sama dengan MPU_CONFIRM_COUNT
JEDA_ULANG_S = 15        # selama alarm menyala, perangkat dibunyikan lagi tiap 15 detik
BAHAYA = ("Diguncang", "Diangkat", "Terguling")
KONTAK_VAPID = "mailto:besokkamis@example.com"   # wajib ada di VAPID; tidak dipakai untuk mengirim email

# ------------------------------------------------------------------ ECDSA P-256 (ES256), Python murni
_P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
_A = _P - 3
_N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
_G = (0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296,
      0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5)


def _tambah(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    (x1, y1), (x2, y2) = p1, p2
    if x1 == x2 and (y1 + y2) % _P == 0:
        return None
    if p1 == p2:
        m = (3 * x1 * x1 + _A) * pow(2 * y1, -1, _P) % _P
    else:
        m = (y2 - y1) * pow(x2 - x1, -1, _P) % _P
    x3 = (m * m - x1 - x2) % _P
    return x3, (m * (x1 - x3) - y1) % _P


def _kali(k, titik=_G):
    hasil = None
    while k:
        if k & 1:
            hasil = _tambah(hasil, titik)
        titik, k = _tambah(titik, titik), k >> 1
    return hasil


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _tanda_tangan(d: int, pesan: bytes) -> bytes:
    e = int.from_bytes(hashlib.sha256(pesan).digest(), "big")
    while True:
        k = secrets.randbelow(_N - 1) + 1
        r = _kali(k)[0] % _N
        s = pow(k, -1, _N) * (e + r * d) % _N
        if r and s:
            return r.to_bytes(32, "big") + s.to_bytes(32, "big")


class Vapid:
    """Pasangan kunci VAPID server. Kunci publik dibagikan ke browser saat berlangganan."""

    def __init__(self):
        d = os.environ.get("VAPID_PRIVATE_KEY", "").strip()
        if not d:
            try:
                d = json.loads(VAPID_FILE.read_text(encoding="utf-8"))["d"]
            except (OSError, ValueError, KeyError):
                d = f"{secrets.randbelow(_N - 1) + 1:064x}"
                OUT_DIR.mkdir(parents=True, exist_ok=True)
                VAPID_FILE.write_text(json.dumps({"d": d}), encoding="utf-8")
        self._d = int(d, 16)
        x, y = _kali(self._d)
        self.publik = _b64(b"\x04" + x.to_bytes(32, "big") + y.to_bytes(32, "big"))
        self._jwt: dict[str, tuple[float, str]] = {}

    def otorisasi(self, endpoint: str) -> str:
        """Header Authorization untuk satu layanan push (JWT berlaku 12 jam, disimpan 11 jam)."""
        u = urlparse(endpoint)
        aud = f"{u.scheme}://{u.netloc}"
        kadaluarsa, jwt = self._jwt.get(aud, (0, ""))
        if time.time() > kadaluarsa:
            kepala = _b64(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
            isi = _b64(json.dumps({"aud": aud, "exp": int(time.time()) + 12 * 3600, "sub": KONTAK_VAPID},
                                  separators=(",", ":")).encode())
            jwt = f"{kepala}.{isi}.{_b64(_tanda_tangan(self._d, f'{kepala}.{isi}'.encode()))}"
            self._jwt[aud] = (time.time() + 11 * 3600, jwt)
        return f"vapid t={jwt}, k={self.publik}"


# ------------------------------------------------------------------ daftar perangkat + pengiriman
class Langganan:
    def __init__(self):
        self._lock = threading.Lock()
        try:
            self._data = json.loads(LANGGANAN_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._data = []

    def _simpan(self):
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        tmp = LANGGANAN_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(LANGGANAN_FILE)

    def daftar(self, langganan: dict, perangkat: str = "") -> bool:
        ep = str((langganan or {}).get("endpoint") or "")
        if not ep.startswith("https://") or len(ep) > 1000:
            return False
        with self._lock:
            self._data = [x for x in self._data if x["endpoint"] != ep]
            self._data.append({"endpoint": ep, "perangkat": " ".join(str(perangkat).split())[:80],
                               "sejak": datetime.now().isoformat(timespec="seconds")})
            self._simpan()
        return True

    def hapus(self, endpoint: str) -> None:
        with self._lock:
            sebelum = len(self._data)
            self._data = [x for x in self._data if x["endpoint"] != endpoint]
            if len(self._data) != sebelum:
                self._simpan()

    def semua(self) -> list[str]:
        with self._lock:
            return [x["endpoint"] for x in self._data]


class WebPush:
    def __init__(self):
        self.vapid = Vapid()
        self.langganan = Langganan()

    def kirim_semua(self) -> None:
        """Push kosong ke semua perangkat (di thread sendiri, tidak menahan balasan ke ESP32)."""
        for ep in self.langganan.semua():
            threading.Thread(target=self._kirim, args=(ep,), daemon=True).start()

    def _kirim(self, endpoint: str) -> None:
        req = urllib.request.Request(endpoint, data=b"", method="POST", headers={
            "TTL": "60", "Urgency": "high", "Topic": "alarm-kotak",
            "Authorization": self.vapid.otorisasi(endpoint)})
        try:
            with urllib.request.urlopen(req, timeout=10):
                pass
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):          # perangkat sudah berhenti berlangganan
                self.langganan.hapus(endpoint)
            else:
                print(f"[PUSH] ditolak layanan push ({e.code}) untuk {urlparse(endpoint).netloc}")
        except (urllib.error.URLError, OSError) as e:
            print(f"[PUSH] gagal menghubungi {urlparse(endpoint).netloc}: {type(e).__name__}")


# ------------------------------------------------------------------ pemantau alarm
class PantauAlarm:
    """Meniru logika alarm firmware dari aliran prediksi MPU dan membangunkan perangkat pengurus."""

    def __init__(self, bangunkan=None, jam=time.monotonic):
        self._bangunkan = bangunkan or (lambda: None)
        self._jam = jam
        self._lock = threading.Lock()
        self.alarm, self._alert, self._normal = "Normal", 0, 0
        self._sejak, self._kejadian, self._bisu, self._terakhir = None, "aman", False, 0.0

    def status(self) -> dict:
        with self._lock:
            return {"alarm": self.alarm, "sejak": self._sejak, "kejadian": self._kejadian,
                    "buzzer_mati": self._bisu, "waktu": datetime.now().isoformat(timespec="seconds")}

    def catat(self, label: str, confidence: float, buzzer_mati: bool = False) -> None:
        with self._lock:
            lama = self.alarm
            self._bisu = buzzer_mati
            if label == "Normal":
                self._alert, self._normal = 0, self._normal + 1
                if self._normal >= CONFIRM_COUNT:
                    self.alarm = "Normal"
            elif label in BAHAYA and confidence >= CONF_MIN:
                self._normal, self._alert = 0, self._alert + 1
                if self._alert >= CONFIRM_COUNT:
                    self.alarm = label
            baru, sekarang, bangun = self.alarm, self._jam(), False
            if baru != "Normal" and baru != lama:
                if lama == "Normal":
                    self._sejak = datetime.now().isoformat(timespec="seconds")
                self._kejadian, bangun = "menyala", True
            elif baru != "Normal" and not buzzer_mati and sekarang - self._terakhir >= JEDA_ULANG_S:
                self._kejadian, bangun = "menyala", True
            elif baru == "Normal" and lama != "Normal":
                self._kejadian, self._sejak, bangun = "aman", None, True
            if bangun:
                self._terakhir = sekarang
        if bangun:
            self._bangunkan()

    def hentikan(self) -> None:
        """Pengurus menekan Hentikan alarm: hitungan diulang dari nol (sama dengan firmware)."""
        with self._lock:
            menyala = self.alarm != "Normal"
            self.alarm, self._alert, self._normal, self._sejak = "Normal", 0, 0, None
            if menyala:
                self._kejadian = "dihentikan"
        if menyala:
            self._bangunkan()
