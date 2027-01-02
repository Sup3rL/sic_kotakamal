"""Penyimpanan online (Supabase, paket Free) untuk server.py di Vercel dan dashboard di Streamlit Community Cloud.

Aktif hanya kalau alamat dan secret key Supabase diisi:
    - environment SUPABASE_URL + SUPABASE_KEY (Vercel), atau
    - .streamlit/secrets.toml / Secrets di Streamlit Cloud:
          [supabase]
          url = "https://xxxx.supabase.co"
          kunci = "sb_secret_..."
Tanpa itu semuanya tetap seperti biasa: data di folder hasil/ di laptop.

Isi database dan fungsinya ada di deploy/supabase.sql. Modul ini hanya memakai requests (sudah terpasang).

Dashboard tidak bertanya ke server.py di Vercel setiap detik (kuota Vercel 1 juta permintaan per bulan),
tetapi membaca Supabase langsung lewat satu permintaan sinkron() yang hanya membawa data baru. Hasilnya
dibentuk sama persis dengan jawaban server.py (jawab()), jadi tampilan dashboard tidak berubah.
"""
from __future__ import annotations

import os
import sys
import threading
import time
from collections import OrderedDict, deque
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
BUCKET = "kotak"
LCD_CAM = "top"
MPU_RIWAYAT = 600          # sama dengan deque mpu_history di server.py
LOG_RIWAYAT = 30           # sama dengan read_admin_log(limit=30)
RIWAYAT_RINGKAS = 15       # sama dengan HTML_HISTORY_ROWS di server.py
KOLOM_FITUR = ("mean_x", "mean_y", "mean_z", "std_x", "std_y", "std_z",
               "acc_max", "acc_min", "gyro_max", "gyro_mean")


class GagalAwan(requests.RequestException):
    """Supabase tidak bisa dihubungi atau menolak permintaan. Turunan RequestException, jadi dashboard yang sudah
    menangani "server.py tidak terhubung" otomatis menangani ini juga."""


# ------------------------------------------------------------------ zona waktu
def atur_zona() -> None:
    """Server online (Vercel, Streamlit Cloud) memakai jam UTC. Semua waktu di proyek ini jam lokal masjid (WIB),
    jadi zona proses diatur ke WIB. "WIB-7" = UTC+7 tanpa butuh data zona waktu. Bisa diubah lewat ZONA_WAKTU
    (mis. "WITA-8"). Di Windows (laptop) tidak diubah: jam laptop sudah jam lokal."""
    if os.name == "nt" or not hasattr(time, "tzset"):
        return
    zona = os.environ.get("ZONA_WAKTU", "WIB-7")
    if os.environ.get("TZ") != zona:
        os.environ["TZ"] = zona
        time.tzset()


# ------------------------------------------------------------------ pengaturan
_atur: tuple[str, str] | None = None


def _dari_secrets_toml() -> dict:
    f = HERE / ".streamlit" / "secrets.toml"
    try:
        import tomllib
        return tomllib.loads(f.read_text(encoding="utf-8")).get("supabase") or {}
    except (OSError, ValueError, ImportError):
        return {}


def _dari_streamlit() -> dict:
    if "streamlit" not in sys.modules:
        return {}
    try:
        import streamlit as st
        return dict(st.secrets.get("supabase", {}) or {})
    except Exception:          # tidak ada secrets.toml
        return {}


def pengaturan() -> tuple[str, str]:
    """(alamat, secret key) Supabase, atau ("", "") kalau belum diisi."""
    global _atur
    if _atur is None:
        url = os.environ.get("SUPABASE_URL", "").strip()
        kunci = (os.environ.get("SUPABASE_KEY") or os.environ.get("SUPABASE_SECRET_KEY")
                 or os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
        if not (url and kunci):
            d = _dari_streamlit() or _dari_secrets_toml()
            url, kunci = str(d.get("url", "")).strip(), str(d.get("kunci", "")).strip()
        _atur = (url.rstrip("/"), kunci) if url and kunci else ("", "")
    return _atur


def aktif() -> bool:
    return bool(pengaturan()[0])


# ------------------------------------------------------------------ permintaan ke Supabase
_sesi_lock = threading.Lock()
_sesi: requests.Session | None = None


def _klien() -> requests.Session:
    global _sesi
    with _sesi_lock:
        if _sesi is None:
            url, kunci = pengaturan()
            if not url:
                raise GagalAwan("Supabase belum diatur")
            s = requests.Session()
            # Kunci baru (sb_secret_...) dan kunci lama (service_role) sama-sama diterima di kedua header ini.
            s.headers.update({"apikey": kunci, "Authorization": f"Bearer {kunci}"})
            _sesi = s
        return _sesi


def _minta(metode: str, jalur: str, *, timeout: float = 8, **kw) -> requests.Response:
    try:
        r = _klien().request(metode, pengaturan()[0] + jalur, timeout=timeout, **kw)
    except requests.RequestException as e:
        raise GagalAwan(f"Supabase tidak terhubung: {type(e).__name__}") from e
    if r.status_code >= 400:
        raise GagalAwan(f"Supabase menolak {metode} {jalur.split('?')[0]} ({r.status_code}): {r.text[:200]}")
    return r


def rpc(fungsi: str, **args):
    """Panggil fungsi di deploy/supabase.sql."""
    r = _minta("POST", f"/rest/v1/rpc/{fungsi}", json=args)
    return r.json() if r.content else None


def pilih(tabel: str, **params) -> list:
    """GET tabel. params gaya PostgREST, mis. select="*", order="id.desc", limit=10, endpoint="eq.xxx"."""
    return _minta("GET", f"/rest/v1/{tabel}", params=params).json()


def tambah(tabel: str, baris, *, on_conflict: str | None = None, abaikan: bool = False) -> None:
    """INSERT. abaikan=True: baris yang kuncinya sudah ada dilewati; on_conflict tanpa abaikan = timpa."""
    prefer = ["return=minimal"]
    params = {}
    if on_conflict:
        params["on_conflict"] = on_conflict
        prefer.append("resolution=ignore-duplicates" if abaikan else "resolution=merge-duplicates")
    _minta("POST", f"/rest/v1/{tabel}", params=params, json=baris, headers={"Prefer": ",".join(prefer)})


def ubah(tabel: str, nilai: dict, **filter) -> None:
    """UPDATE tabel SET nilai WHERE filter (gaya PostgREST, mis. id="eq.1")."""
    _minta("PATCH", f"/rest/v1/{tabel}", params=filter, json=nilai, headers={"Prefer": "return=minimal"})


def hapus(tabel: str, **filter) -> None:
    _minta("DELETE", f"/rest/v1/{tabel}", params=filter, headers={"Prefer": "return=minimal"})


def kotak(kolom: str = "*") -> dict:
    """Baris tunggal tabel kotak."""
    rows = pilih("kotak", select=kolom, id="eq.1")
    if not rows:
        raise GagalAwan("tabel kotak kosong: jalankan deploy/supabase.sql di Supabase")
    return rows[0]


# ------------------------------------------------------------------ foto (Supabase Storage, bucket privat)
_foto_cache: OrderedDict[str, bytes] = OrderedDict()
_foto_lock = threading.Lock()
FOTO_CACHE_MAKS = 120


def unggah(jalur: str, data: bytes, tipe: str = "image/jpeg") -> None:
    _minta("POST", f"/storage/v1/object/{BUCKET}/{jalur}", data=data, timeout=20,
           headers={"Content-Type": tipe, "x-upsert": "true", "Cache-Control": "3600"})
    with _foto_lock:
        _foto_cache.pop(jalur, None)


def unduh(jalur: str, cache: bool = True) -> bytes | None:
    """Isi foto, atau None kalau tidak ada. Foto tidak pernah berubah setelah diunggah, jadi disimpan di memori
    (hemat kuota Supabase saat dashboard diperbarui berkali-kali)."""
    if not jalur:
        return None
    with _foto_lock:
        if cache and jalur in _foto_cache:
            _foto_cache.move_to_end(jalur)
            return _foto_cache[jalur]
    try:
        data = _minta("GET", f"/storage/v1/object/{BUCKET}/{jalur}", timeout=15).content
    except GagalAwan as e:
        if "(400)" in str(e) or "(404)" in str(e):       # Supabase menjawab 400/404 untuk foto yang tidak ada
            return None
        raise
    if cache:
        with _foto_lock:
            _foto_cache[jalur] = data
            while len(_foto_cache) > FOTO_CACHE_MAKS:
                _foto_cache.popitem(last=False)
    return data


def unduh_aman(jalur: str) -> bytes | None:
    """Seperti unduh(), tetapi None kalau Supabase sedang tidak terhubung (dashboard tetap tampil tanpa foto)."""
    try:
        return unduh(jalur)
    except GagalAwan:
        return None


def hapus_foto(*jalur: str) -> None:
    if not jalur:
        return
    _minta("DELETE", f"/storage/v1/object/{BUCKET}", json={"prefixes": list(jalur)})
    with _foto_lock:
        for j in jalur:
            _foto_cache.pop(j, None)


def jalur_berkotak(foto: str) -> str:
    """foto/top/x.jpg -> hasil/top/x.jpg (foto dengan kotak deteksi, sama dengan hasil/<cam>/ di laptop)."""
    p = Path(foto)
    return f"hasil/{p.parent.name}/{p.name}"


# ------------------------------------------------------------------ cermin data untuk dashboard
class _Cermin:
    """Salinan data di memori proses dashboard. sinkron() hanya mengambil baris yang lebih baru dari yang sudah
    ada, jadi tiap pembaruan kecil sekali walaupun riwayat infak sudah ribuan baris."""

    def __init__(self):
        self.lock = threading.Lock()
        self.waktu = 0.0
        self.kotak: dict = {}
        self.mpu: deque = deque(maxlen=MPU_RIWAYAT)      # lama -> baru
        self.donasi: list[dict] = []
        self.log: deque = deque(maxlen=LOG_RIWAYAT)      # lama -> baru
        self.pengosongan: list[dict] = []
        self.ragu: dict[str, dict] = {}
        self.simpanan: dict = {}
        self.batas = {"mpu": 0, "donasi": 0, "log": 0, "kosong": 0, "versi": 0}


_cermin = _Cermin()
_sinkron_lock = threading.Lock()


def sinkron(maks_umur: float = 1.5) -> _Cermin:
    """Perbarui cermin kalau sudah lebih tua dari maks_umur detik. Semua sesi dashboard di proses yang sama
    berbagi satu cermin, jadi banyak HP yang membuka dashboard tetap satu permintaan per maks_umur detik."""
    c = _cermin
    if time.monotonic() - c.waktu < maks_umur:
        return c
    with _sinkron_lock:
        if time.monotonic() - c.waktu < maks_umur:      # sudah diperbarui sesi lain selagi menunggu
            return c
        b = dict(c.batas)
        d = rpc("sinkron", p_mpu=b["mpu"], p_donasi=b["donasi"], p_log=b["log"], p_kosong=b["kosong"],
                p_versi=b["versi"], p_cam=LCD_CAM)
        with c.lock:
            c.kotak = d.get("kotak") or {}
            for m in d.get("mpu") or []:
                c.mpu.append(m)
                b["mpu"] = max(b["mpu"], int(m["id"]))
            for x in d.get("donasi") or []:
                c.donasi.append(x)
                b["donasi"] = max(b["donasi"], int(x["id"]))
            for x in d.get("log") or []:
                c.log.append(x)
                b["log"] = max(b["log"], int(x["id"]))
            for x in d.get("pengosongan") or []:
                c.pengosongan.append(x)
                b["kosong"] = max(b["kosong"], int(x["id"]))
            for x in d.get("ragu") or []:
                c.ragu[x["nama"]] = x
                b["versi"] = max(b["versi"], int(x["versi"]))
            for x in d.get("simpanan") or []:
                c.simpanan[x["kunci"]] = x["nilai"]
                b["versi"] = max(b["versi"], int(x["versi"]))
            c.batas = b
            c.waktu = time.monotonic()
    return c


def segarkan() -> None:
    """Pembaruan berikutnya langsung mengambil data baru (setelah dashboard mengubah sesuatu)."""
    _cermin.waktu = 0.0


# ------------------------------------------------------------------ jawaban berbentuk sama dengan server.py
def baris_mpu(m: dict) -> dict:
    """Baris mpu_log -> {"waktu", "label", "confidence", mean_x, ...} (bentuk /mpu/history server.py)."""
    fitur = m.get("fitur") or {}
    return {"waktu": m.get("waktu"), "label": m.get("label"), "confidence": m.get("confidence"),
            **{k: fitur[k] for k in KOLOM_FITUR if k in fitur}}


def admin_dari_kotak(k: dict) -> dict:
    """Bentuk admin_snapshot() server.py."""
    return {"buzzer_mati": bool(k.get("buzzer_mati")), "buzzer_mati_sejak": k.get("buzzer_mati_sejak"),
            "stop_terakhir": k.get("stop_terakhir"), "reset_terakhir": k.get("reset_terakhir"),
            "stop_pending": k.get("stop_pending_sejak") is not None}


def foto_dari_kotak(k: dict) -> dict | None:
    """Bentuk "photo" di /dashboard.json: label cam/nama.jpg, url /latest.jpg?<nama> (dilayani server.py)."""
    foto = k.get("foto")
    if not foto:
        return None
    p = Path(foto)
    return {"label": f"{p.parent.name}/{p.name}", "url": f"/latest.jpg?{p.stem}"}


def dashboard_json(k: dict, riwayat: list[dict]) -> dict:
    """Bentuk /dashboard.json server.py. riwayat = prediksi MPU terbaru di depan."""
    return {
        "mpu_enabled": True,        # label dihitung model di ESP32 (mpu_model.h)
        "mpu": k.get("mpu") or {"waktu": None, "label": None, "confidence": None},
        "mpu_features": k.get("fitur") or {},
        "mpu_history": riwayat[:RIWAYAT_RINGKAS],
        "terkumpul": int(k.get("terkumpul") or 0),
        "admin": admin_dari_kotak(k),
        "isi_brankas": k.get("isi_brankas") or {"persen": None, "waktu": None},
        "isi_koin": k.get("isi_koin") or {"persen": None, "waktu": None},
        "photo": foto_dari_kotak(k),
        "money": k.get("money"),
    }


def _tanpa(d: dict, *kunci) -> dict:
    return {k: v for k, v in d.items() if k not in kunci}


def jawab(path: str):
    """Jawaban GET server.py untuk path ini, dibaca dari cermin Supabase. KeyError kalau path tidak dikenal.
    GagalAwan kalau Supabase tidak bisa dihubungi (dashboard menampilkan "server tidak terhubung")."""
    c = sinkron()
    with c.lock:
        k = dict(c.kotak)
        if path == "/dashboard.json":
            return dashboard_json(k, [baris_mpu(m) for m in reversed(c.mpu)])
        if path == "/mpu/history":
            return [baris_mpu(m) for m in reversed(c.mpu)]
        if path == "/mpu/latest":
            return k.get("mpu") or {}
        if path == "/donasi/history":
            return [_tanpa(x, "id") for x in c.donasi]
        if path == "/pengosongan":
            return [_tanpa(x, "id") for x in c.pengosongan]
        if path == "/ragu":
            return [_tanpa(x, "versi") for x in sorted(c.ragu.values(), key=lambda r: r["nama"], reverse=True)]
        if path == "/admin/state":
            return {**admin_dari_kotak(k), "terkumpul": int(k.get("terkumpul") or 0),
                    "log": [{"waktu": x["waktu"], "aksi": x["aksi"]} for x in reversed(c.log)]}
    raise KeyError(path)


# ------------------------------------------------------------------ data dashboard (pengeluaran, kategori)
def baca_simpanan(kunci: str):
    """Nilai tersimpan, atau KeyError kalau belum pernah disimpan."""
    c = sinkron()
    with c.lock:
        if kunci not in c.simpanan:
            raise KeyError(kunci)
        return c.simpanan[kunci]


def tulis_simpanan(kunci: str, nilai) -> None:
    rpc("simpan_data", p_kunci=kunci, p_nilai=nilai)
    with _cermin.lock:
        _cermin.simpanan[kunci] = nilai
    segarkan()


def baca_json(path: Path):
    """Pengganti json.loads(path.read_text()) untuk file data dashboard (hasil/pengeluaran.json, kategori.json).
    Online: dari tabel simpanan dengan kunci nama file. Belum pernah disimpan -> FileNotFoundError, Supabase tidak
    terhubung -> OSError, sama seperti file yang tidak ada / tidak bisa dibaca."""
    import json
    if not aktif():
        return json.loads(Path(path).read_text(encoding="utf-8"))
    try:
        return baca_simpanan(Path(path).stem)
    except KeyError:
        raise FileNotFoundError(path) from None
    except GagalAwan as e:
        raise OSError(str(e)) from e
