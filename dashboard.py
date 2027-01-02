"""Dashboard pengurus Kotak Amal Cerdas (SIC Batch 8, tim besokkamis).

Satu halaman untuk pengurus masjid:
    - data sensor real-time : kemiringan, getaran, putaran dari MPU6050 (10 fitur lengkap di "Detail sensor")
    - hasil prediksi model  : status kotak Normal / Diguncang / Diangkat / Terguling + keyakinan
    - grafik historis       : gerakan 10 menit terakhir, infak 7 hari terakhir
    - tanpa MQTT            : data diambil lewat HTTP dari server.py
Ditambah: saldo kas infak (sorotan utama), foto yang nominalnya belum terbaca untuk dicek manual, isi kotak,
kosongkan kotak (dengan konfirmasi ketik kode), pengaturan alarm, buku kas pengeluaran, unduh laporan Excel,
dan aktivitas terakhir. Tampilan menyesuaikan lebar layar: HP, HP lipat, tablet, laptop, dan monitor lebar.
Dashboard ini hanya terbuka setelah login pengurus (kunci_pengurus.py; password dibuat dengan
scripts/atur_password.py). Dashboard jemaah tetap terbuka untuk umum.

Menghapus SEMUA data uji coba tetap lewat terminal: python scripts/reset_data.py

Jalankan dari root repository (server.py harus menyala lebih dulu):
    ai\\.venv\\Scripts\\python -m streamlit run dashboard.py      # Windows
    ai/.venv/bin/python -m streamlit run dashboard.py          # Linux
"""
from __future__ import annotations

import base64
import html
import json
import math
import re
import secrets
from datetime import date, datetime, timedelta
from pathlib import Path

import altair as alt
import pandas as pd
import requests
import streamlit as st

import asisten
import awan
import bukti
import kunci_pengurus
from laporan_excel import buat_laporan

if awan.aktif():        # dashboard online (Streamlit Cloud): data dari Supabase, jam diatur ke WIB
    awan.atur_zona()

ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "hasil"
PENGELUARAN_FILE = OUT_DIR / "pengeluaran.json"
KATEGORI_FILE = OUT_DIR / "kategori.json"      # kategori tambahan buatan pengurus
RAGU_DIR = OUT_DIR / "ragu"                     # foto yang nominalnya ragu (ditulis server.py)
PENGOSONGAN_FILE = OUT_DIR / "pengosongan.json"  # riwayat pengosongan kotak (ditulis server.py)

# ---------------------------------------------------------------- pengaturan
NAMA_KOTAK = "InfaQu"                      # nama proyek; tampil di kepala halaman, judul tab, laporan Excel
SERVER_DEFAULT = "http://127.0.0.1:8000"   # bukan "localhost": di Windows itu dicoba lewat IPv6 dulu (±2 detik)
try:   # dashboard online: alamat server.py di Vercel dari Secrets (server = "https://....vercel.app")
    SERVER_DEFAULT = str(st.secrets.get("server", "") or SERVER_DEFAULT).strip().rstrip("/")
except Exception:      # tidak ada secrets.toml
    pass

KATEGORI = ["Operasional masjid", "Listrik & air", "Kebersihan", "Kegiatan & kajian", "Santunan & sosial",
            "Perbaikan & pembangunan"]
DIHITUNG = ("ok", "manual", "koin")   # status di log.txt yang masuk total: foto yakin, dicek manual, koin CH-926

FEATURES = ["mean_x", "mean_y", "mean_z", "std_x", "std_y", "std_z",
            "acc_max", "acc_min", "gyro_max", "gyro_mean"]
FEATURE_UNITS = {k: "g" for k in FEATURES[:8]} | {"gyro_max": "°/s", "gyro_mean": "°/s"}
CLASSES = ["Normal", "Diguncang", "Diangkat", "Terguling"]

# Sama dengan firmware/esp32_main/esp32_main.ino (MPU_CONF_MIN, MPU_CONFIRM_COUNT, ALARM_STALE_MS, buzzerTick)
CONF_MIN = 0.65
CONFIRM_COUNT = 2
STALE_S = 10
BUZZER_PATTERN = {"Diguncang": "beep cepat", "Diangkat": "beep berulang", "Terguling": "bunyi terus"}

from tampilan.gaya import (EMAS, FONT_JUDUL, FONT_TEKS, HIJAU, HIJAU_TUA, KUNING, LATAR, MERAH,  # noqa: E402
                           TEKS, TEKS_PUDAR, WARNA_BELUM, WARNA_KATEGORI, ZAMRUD, kotak_isi, kotak_miring)
from tampilan import gaya  # noqa: E402
CLASS_COLORS = {"Normal": HIJAU, "Diguncang": "#C8901F", "Diangkat": "#C2602F", "Terguling": MERAH}

HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Ahad"]
BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus",
         "September", "Oktober", "November", "Desember"]

st.set_page_config(page_title=NAMA_KOTAK, page_icon=":material/mosque:", layout="wide",
                   initial_sidebar_state="collapsed")


def pasang_css(css: str) -> None:
    """Sisipkan CSS ke halaman. Streamlit versi baru membuang <style> di st.markdown, jadi pakai st.html
    (CSS dari st.html berlaku untuk seluruh halaman dan tidak memakan tempat). Versi lama: st.markdown."""
    if hasattr(st, "html"):
        st.html(css)
    else:
        st.markdown(css, unsafe_allow_html=True)


# ---------------------------------------------------------------- gambar & gaya (tampilan/gaya.py)
@st.cache_data
def gambar() -> dict:
    # Isi fungsi ini ikut menentukan cache: kalau gaya.gambar() menambah gambar baru, ubah juga baris di bawah supaya
    # Streamlit Cloud tidak memakai cache lama (ikon_terang dipakai halaman login).
    g = gaya.gambar()
    return g | {"bintang": gaya.bintang8(), "ikon_terang": g.get("ikon_terang", g["ikon"])}


G = gambar()
pasang_css(gaya.css(G))

# ---------------------------------------------------------------- utilitas
def format_rp(n) -> str:
    return f"Rp{int(n or 0):,}".replace(",", ".")


def tanggal_id(d: date) -> str:
    return f"{HARI[d.weekday()]}, {d.day} {BULAN[d.month - 1]} {d.year}"


def ke_waktu(x):
    if not x:
        return None
    try:
        return datetime.fromisoformat(str(x))
    except ValueError:
        return None


def hitung_alarm(mpu: pd.DataFrame, stop_terakhir=None) -> str:
    """Tiru logika alarm firmware: kelas bahaya dengan confidence >= CONF_MIN sebanyak CONFIRM_COUNT kali
    berturut-turut menyalakan alarm, CONFIRM_COUNT kali Normal mematikannya. Perintah "hentikan alarm"
    mengulang hitungan dari awal. Data lebih tua dari STALE_S detik dianggap tidak ada alarm."""
    if mpu.empty:
        return "Normal"
    data = mpu
    stop = ke_waktu(stop_terakhir)
    if stop is not None:
        data = data[data["waktu"] > stop]
    if data.empty or (datetime.now() - data["waktu"].iloc[-1].to_pydatetime()).total_seconds() > STALE_S:
        return "Normal"
    alarm, alert, normal = "Normal", 0, 0
    for label, conf in zip(data["label"], data["confidence"]):
        if label == "Normal":
            alert, normal = 0, normal + 1
            if normal >= CONFIRM_COUNT:
                alarm = "Normal"
        elif conf >= CONF_MIN:
            normal, alert = 0, alert + 1
            if alert >= CONFIRM_COUNT:
                alarm = label
    return alarm


def daftar_kejadian(mpu: pd.DataFrame, log_aksi: list[dict]) -> pd.DataFrame:
    """Prediksi bahaya (keyakinan >= CONF_MIN) yang berurutan digabung jadi satu kejadian, apa pun labelnya,
    sama seperti firmware menghitung alarm. Nama kejadian = label yang paling sering di kelompok itu.
    Kelompok yang lebih pendek dari CONFIRM_COUNT tidak memicu alarm, jadi tidak dicatat."""
    rows, cur = [], None
    for r in (mpu.itertuples() if not mpu.empty else []):
        if r.label != "Normal" and r.confidence < CONF_MIN:
            continue                      # firmware juga melewati prediksi bahaya yang ragu-ragu
        bahaya = r.label != "Normal"
        if bahaya and cur and (r.waktu - cur["selesai"]).total_seconds() <= STALE_S:
            cur["selesai"], cur["conf"] = r.waktu, max(cur["conf"], r.confidence)
            cur["label"].append(r.label)
        else:
            if cur and len(cur["label"]) >= CONFIRM_COUNT:
                rows.append(cur)
            cur = {"mulai": r.waktu, "selesai": r.waktu, "label": [r.label], "conf": r.confidence} if bahaya else None
    if cur and len(cur["label"]) >= CONFIRM_COUNT:
        rows.append(cur)
    out = [{"waktu": k["mulai"], "kejadian": f"Kotak {max(set(k['label']), key=k['label'].count).lower()}",
            "keterangan": f"{len(k['label'])} detik, keyakinan model hingga {k['conf'] * 100:.0f}%"} for k in rows]
    for a in log_aksi:
        w = ke_waktu(a.get("waktu"))
        if w:
            out.append({"waktu": w, "kejadian": "Aksi pengurus", "keterangan": a.get("aksi", "")})
    if not out:
        return pd.DataFrame(columns=["waktu", "kejadian", "keterangan"])
    return pd.DataFrame(out).sort_values("waktu", ascending=False).reset_index(drop=True)


# ---------------------------------------------------------------- pengeluaran (hasil/pengeluaran.json)
def _tulis_json(path: Path, data) -> None:
    if awan.aktif():                                 # dashboard online: disimpan di Supabase
        awan.tulis_simpanan(path.stem, data)
        return
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)                                # tulis-lalu-ganti: file tidak setengah jadi kalau terputus


def baca_kategori_tambahan() -> list[str]:
    try:
        data = awan.baca_json(KATEGORI_FILE)
    except (OSError, ValueError):
        return []
    return [str(k).strip() for k in data if isinstance(k, str) and str(k).strip()]


def daftar_kategori(df: pd.DataFrame | None = None) -> list[str]:
    """Kategori bawaan + buatan pengurus + yang masih dipakai di data (supaya data lama tidak hilang)."""
    semua = KATEGORI + baca_kategori_tambahan()
    if df is not None:
        semua += [k for k in df["kategori"] if isinstance(k, str) and k]
    hasil, lihat = [], set()
    for k in semua:
        if k.lower() not in lihat:
            lihat.add(k.lower())
            hasil.append(k)
    return hasil


def tambah_kategori(nama: str) -> str | None:
    """Mengembalikan pesan kesalahan, atau None kalau berhasil."""
    nama = " ".join(nama.split())
    if not nama:
        return "Nama kategori masih kosong."
    if len(nama) > 40:
        return "Nama kategori maksimal 40 huruf."
    if nama.lower() in {k.lower() for k in daftar_kategori()}:
        return f"Kategori \"{nama}\" sudah ada."
    _tulis_json(KATEGORI_FILE, baca_kategori_tambahan() + [nama])
    return None


def hapus_kategori(nama: str) -> None:
    _tulis_json(KATEGORI_FILE, [k for k in baca_kategori_tambahan() if k != nama])


def baca_pengeluaran() -> pd.DataFrame:
    """Pengeluaran + data bukti. Baris lama tanpa id diberi id tetap (disimpan sekali) supaya fotonya bisa dikaitkan."""
    try:
        rows = awan.baca_json(PENGELUARAN_FILE)
    except (OSError, ValueError):
        rows = []
    if any(not r.get("id") for r in rows):
        for r in rows:
            r["id"] = r.get("id") or bukti.id_baru()
        _tulis_json(PENGELUARAN_FILE, rows)
    df = pd.DataFrame(rows, columns=bukti.KOLOM)
    df["tanggal"] = pd.to_datetime(df["tanggal"], errors="coerce").dt.date
    for k in ("id", "peruntukan", "kategori", "bukti_jenis", "alasan"):
        df[k] = df[k].fillna("").astype(str)
    df["bukti_privat"] = df["bukti_privat"].fillna(False).astype(bool)
    df["nominal"] = pd.to_numeric(df["nominal"], errors="coerce").fillna(0).astype(int)
    df["bukti_status"] = [bukti.singkat(r) for r in df.to_dict("records")]      # kolom tabel (pendek)
    df["bukti_teks"] = [bukti.teks(r) for r in df.to_dict("records")]           # Excel (lengkap)
    return df.sort_values("tanggal", ascending=False, na_position="last").reset_index(drop=True)


def total_baru(df: pd.DataFrame) -> int:
    """Total nominal tabel yang sedang diedit (baris kosong dihitung 0)."""
    return int(pd.to_numeric(df["nominal"], errors="coerce").fillna(0).clip(lower=0).sum()) if len(df) else 0


def simpan_pengeluaran(df: pd.DataFrame, batas: int | None = None, total_lama: int = 0) -> list[str]:
    """Validasi lalu simpan. Mengembalikan daftar kesalahan; kosong berarti tersimpan.
    batas = infak terkumpul. Total pengeluaran tidak boleh melebihinya (kecuali perubahan yang justru
    mengurangi total, mis. menghapus baris, supaya data lama tetap bisa dirapikan)."""
    salah, rows = [], []
    kategori_sah = {k.lower(): k for k in daftar_kategori()}
    tersimpan = {r["id"]: r for r in _baca_json_pengeluaran() if r.get("id")}
    for i, r in enumerate(df.itertuples(index=False), start=1):
        peruntukan = "" if pd.isna(r.peruntukan) else str(r.peruntukan).strip()
        if not peruntukan and (pd.isna(r.nominal) or not r.nominal):
            continue                                 # baris baru yang belum diisi: abaikan (tanggal terisi otomatis)
        kategori = "" if not isinstance(r.kategori, str) else kategori_sah.get(r.kategori.strip().lower(), "")
        if pd.isna(r.tanggal):
            salah.append(f"Baris {i}: tanggal belum diisi.")
        if not peruntukan:
            salah.append(f"Baris {i}: peruntukan belum diisi.")
        if not kategori:
            salah.append(f"Baris {i}: kategori belum dipilih.")
        if pd.isna(r.nominal) or int(r.nominal) <= 0:
            salah.append(f"Baris {i}: nominal harus lebih dari Rp0.")
        if not salah:
            lama = tersimpan.get(str(getattr(r, "id", "") or ""), {})
            rows.append({"id": lama.get("id") or bukti.id_baru(),
                         "tanggal": pd.Timestamp(r.tanggal).date().isoformat(), "peruntukan": peruntukan,
                         "kategori": kategori, "nominal": int(r.nominal),
                         "bukti_jenis": lama.get("bukti_jenis", ""), "bukti_privat": bool(lama.get("bukti_privat", False)),
                         "alasan": lama.get("alasan", "")})
    if salah:
        return salah
    total = sum(r["nominal"] for r in rows)
    if batas is not None and total > batas and total > total_lama:
        return [pesan_melebihi(total, batas)]
    _tulis_json(PENGELUARAN_FILE, rows)
    for id_ in set(tersimpan) - {r["id"] for r in rows}:      # baris dihapus: fotonya ikut dihapus
        bukti.hapus_foto(id_)
    return []


def _baca_json_pengeluaran() -> list[dict]:
    try:
        rows = awan.baca_json(PENGELUARAN_FILE)
        return rows if isinstance(rows, list) else []
    except (OSError, ValueError):
        return []


def simpan_bukti(id_: str, jenis: str, foto: bytes | None, privat: bool, alasan: str) -> str | None:
    """Simpan bukti satu pengeluaran. jenis = salah satu bukti.JENIS_BUKTI atau bukti.TIDAK_ADA.
    Mengembalikan pesan kesalahan, atau None kalau berhasil."""
    rows = _baca_json_pengeluaran()
    row = next((r for r in rows if r.get("id") == id_), None)
    if row is None:
        return "Pengeluaran ini tidak ditemukan. Simpan dulu perubahan di tabel, lalu coba lagi."
    if jenis == bukti.TIDAK_ADA:
        alasan = " ".join(alasan.split())[:120]
        if not alasan:
            return "Tulis alasan kenapa tidak ada bukti. Alasan ini bisa dilihat jemaah."
        bukti.hapus_foto(id_)
        row.update(bukti_jenis="", bukti_privat=False, alasan=alasan)
    else:
        if foto is None and not bukti.ada_foto(id_):
            return "Pilih foto buktinya dulu."
        if foto is not None:
            try:
                bukti.simpan_foto(id_, foto)
            except ValueError as e:
                return str(e)
        row.update(bukti_jenis=jenis, bukti_privat=bool(privat), alasan="")
    _tulis_json(PENGELUARAN_FILE, rows)
    return None


def hapus_bukti(id_: str) -> None:
    rows = _baca_json_pengeluaran()
    for r in rows:
        if r.get("id") == id_:
            r.update(bukti_jenis="", bukti_privat=False, alasan="")
    bukti.hapus_foto(id_)
    _tulis_json(PENGELUARAN_FILE, rows)


def pesan_melebihi(total: int, batas: int) -> str:
    if batas <= 0:
        return "Belum ada infak terkumpul, jadi pengeluaran belum bisa dicatat."
    return (f"Total pengeluaran {format_rp(total)} melebihi infak terkumpul {format_rp(batas)} "
            f"(lebih {format_rp(total - batas)}). Kurangi nominal atau hapus pengeluaran lain.")


# ---------------------------------------------------------------- data dari server.py
def _hdr() -> dict:
    """Token pengurus untuk server.py (perintah pengurus ditolak tanpa token ini)."""
    token = pengaturan_pengurus()["token"]
    return {kunci_pengurus.HEADER_TOKEN: token} if token else {}


def _get(server: str, path: str):
    if awan.aktif():      # dashboard online: dibaca langsung dari Supabase (hemat kuota server di Vercel)
        return awan.jawab(path)
    r = requests.get(f"{server}{path}", timeout=1.5, headers=_hdr())
    r.raise_for_status()
    return r.json()


def _post(server: str, path: str) -> dict:
    r = requests.post(f"{server}{path}", timeout=8 if awan.aktif() else 3, headers=_hdr())
    r.raise_for_status()
    awan.segarkan()       # online: tampilan berikutnya langsung membaca hasil perintah ini
    return r.json()


def _donasi_lokal() -> list[dict]:
    """Cadangan untuk server.py versi lama tanpa GET /donasi/history: baca hasil/log.txt langsung."""
    try:
        lines = (OUT_DIR / "log.txt").read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return []
    pat = re.compile(r"^(\S+ \S+) \| \S+ cam=top status=(\S+) total=Rp([\d.]+) n=(\d+)\s*(.*)$")
    return [{"waktu": m[1].replace(" ", "T"), "status": m[2], "nominal": int(m[3].replace(".", "")),
             "jumlah_uang": int(m[4]), "deteksi": m[5]}
            for m in (pat.match(x.strip()) for x in lines) if m]


def snapshot_live(server: str, bagian: str = "semua") -> dict:
    """bagian="status": 1 permintaan (dashboard.json sudah memuat 15 prediksi terakhir).
    "beranda": + riwayat donasi. "riwayat"/"semua": + riwayat gerakan 10 menit dan log aksi pengurus."""
    try:
        d = _get(server, "/dashboard.json")
    except (requests.RequestException, ValueError) as e:
        return {"terhubung": False, "error": str(e)}
    mpu = d.get("mpu_history", [])
    if bagian in ("riwayat", "semua"):
        try:
            mpu = _get(server, "/mpu/history")
        except (requests.RequestException, ValueError):
            pass
    donasi = []
    if bagian in ("beranda", "riwayat", "semua"):
        try:
            donasi = _get(server, "/donasi/history")
        except (requests.RequestException, ValueError):
            donasi = _donasi_lokal()
    log = []
    if bagian in ("riwayat", "semua"):
        try:
            log = _get(server, "/admin/state").get("log", [])
        except (requests.RequestException, ValueError):
            log = []
    foto = None
    money = d.get("money")
    if money and money.get("foto") and awan.aktif():       # online: foto berkotak dari Supabase Storage
        foto = awan.unduh_aman(awan.jalur_berkotak(money["foto"])) or awan.unduh_aman(money["foto"])
    elif money and money.get("foto"):
        p = Path(money["foto"])
        boxed = OUT_DIR / p.parent.name / p.name
        foto = str(boxed) if boxed.is_file() else None
    if foto is None and d.get("photo"):
        foto = f"{server}{d['photo']['url']}"
    return {
        "terhubung": True, "error": None,
        "terkumpul": d.get("terkumpul", 0),
        "admin": d.get("admin") or {},
        "isi_brankas": (d.get("isi_brankas") or {}).get("persen"),
        "isi_koin": (d.get("isi_koin") or {}).get("persen"),
        "money": money, "foto": foto,
        "mpu": mpu, "donasi": donasi, "log": log,
        "pengosongan": baca_pengosongan(server) if bagian in ("beranda", "semua") else [],
        "model_aktif": d.get("mpu_enabled", True),
    }

def baca_pengosongan(server: str | None = None) -> list[dict]:
    """Riwayat pengosongan kotak dari server.py; kalau server mati, dari hasil/pengosongan.json."""
    try:
        rows = _get(server or server_url(), "/pengosongan")
        if isinstance(rows, list):
            return rows
    except (requests.RequestException, ValueError):
        pass
    try:
        rows = json.loads(PENGOSONGAN_FILE.read_text(encoding="utf-8"))
        return rows if isinstance(rows, list) else []
    except (OSError, ValueError):
        return []


def sudah_dikeluarkan(pengosongan: list[dict]) -> int:
    """Jumlah uang yang sudah dikeluarkan dari kotak. Kalau pengurus mengisi hasil hitung tangan, angka itu
    yang dipakai (uang sebenarnya); kalau tidak, isi yang tercatat sistem."""
    return sum(int(p["dihitung"] if p.get("dihitung") is not None else p.get("tercatat") or 0) for p in pengosongan)


def infak_terkumpul() -> int:
    """TOTAL infak sejak awal = uang yang sudah dikeluarkan dari kotak + isi kotak sekarang.
    Isi kotak dari server.py; kalau server mati, dari hasil/total.json yang ditulis server."""
    isi = None
    try:
        isi = int(_get(server_url(), "/admin/state").get("terkumpul", 0))
    except (requests.RequestException, ValueError, TypeError):
        try:
            isi = int(json.loads((OUT_DIR / "total.json").read_text(encoding="utf-8")).get("terkumpul", 0))
        except (OSError, ValueError, TypeError):
            isi = 0
    return isi + sudah_dikeluarkan(baca_pengosongan())


def kosongkan_kotak(petugas: str, dihitung: int | None, catatan: str) -> str | None:
    """Kirim "isi kotak sudah dikeluarkan" ke server.py. Mengembalikan pesan kesalahan, atau None kalau berhasil."""
    params = {"petugas": petugas, "catatan": catatan}
    if dihitung is not None:
        params["dihitung"] = int(dihitung)
    try:
        r = requests.post(f"{server_url()}/admin/kosongkan", params=params, timeout=8 if awan.aktif() else 4,
                          headers=_hdr())
        awan.segarkan()
    except requests.RequestException:
        return "server.py tidak terhubung. Nyalakan server dulu, lalu coba lagi."
    if not r.ok:
        try:
            return f"Gagal: {r.json().get('error')}"
        except ValueError:
            return f"Gagal (kode {r.status_code})."
    return None


def ambil_ragu() -> list[dict]:
    """Foto yang nominalnya ragu, terbaru di atas. Dari server.py, cadangannya folder hasil/ragu."""
    try:
        rows = _get(server_url(), "/ragu")
        if isinstance(rows, list):
            return rows
    except (requests.RequestException, ValueError):
        pass
    rows = []
    for f in sorted(RAGU_DIR.glob("*.json"), reverse=True) if RAGU_DIR.exists() else []:
        try:
            rows.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return rows


def cek_ragu(nama: str, nominal: int) -> str | None:
    """Kirim hasil cek manual ke server.py. Mengembalikan pesan kesalahan, atau None kalau berhasil."""
    try:
        r = requests.post(f"{server_url()}/admin/ragu/cek", params={"nama": nama, "nominal": int(nominal)},
                          timeout=8 if awan.aktif() else 3, headers=_hdr())
        awan.segarkan()
    except requests.RequestException:
        return "server.py tidak terhubung. Nyalakan server dulu, lalu simpan lagi."
    if r.status_code == 409:
        return "Foto ini sudah dicek sebelumnya."
    if not r.ok:
        try:
            return f"Gagal menyimpan: {r.json().get('pesan') or r.json().get('error')}"
        except ValueError:
            return f"Gagal menyimpan (kode {r.status_code})."
    return None


def server_url() -> str:
    url = (st.session_state.get("server") or SERVER_DEFAULT).strip().rstrip("/")
    return url.replace("://localhost", "://127.0.0.1")


def ambil(bagian: str = "semua") -> dict:
    snap = snapshot_live(server_url(), bagian)
    if not snap["terhubung"]:
        return snap
    mpu = pd.DataFrame(snap["mpu"])
    if not mpu.empty:
        mpu["waktu"] = pd.to_datetime(mpu["waktu"])
        mpu = mpu.sort_values("waktu").reset_index(drop=True)
    don = pd.DataFrame(snap["donasi"], columns=["waktu", "status", "nominal", "jumlah_uang", "deteksi"])
    if not don.empty:
        don["waktu"] = pd.to_datetime(don["waktu"])
        don = don.sort_values("waktu").reset_index(drop=True)
    snap["mpu"], snap["donasi"] = mpu, don
    return snap


def aksi(nama: str, **kw) -> bool:
    """Kirim perintah pengurus ke server.py: hentikan alarm, alarm on/off."""
    path = {"stop": "/admin/buzzer/stop",
            "buzzer_mati": f"/admin/buzzer/mute?on={1 if kw.get('on') else 0}"}[nama]
    try:
        _post(server_url(), path)
        return True
    except (requests.RequestException, ValueError) as e:
        st.error(f"Perintah tidak terkirim ke server.py: {e}")
        return False


def tick() -> int:
    return 1   # tampilan diperbarui tiap detik (data dibaca ulang paling cepat tiap 1,5 detik, lihat awan.sinkron)


# ---------------------------------------------------------------- bagian halaman
def kemiringan(r) -> float:
    n = (r["mean_x"] ** 2 + r["mean_y"] ** 2 + r["mean_z"] ** 2) ** 0.5
    return 0.0 if not n else math.degrees(math.acos(max(-1.0, min(1.0, r["mean_z"] / n))))


def _gaya_grafik(chart):
    return (chart.properties(height=280, background="transparent").configure_view(strokeWidth=0)
            .configure_axis(grid=False, labelColor=TEKS_PUDAR, titleColor=TEKS_PUDAR, domainColor="#C5D6CC",
                            labelFont="DM Sans", titleFont="DM Sans", labelFontSize=12, titleFontWeight="normal"))


def _grafik_batang(df: pd.DataFrame, x: str, judul_x: str):
    return gaya.grafik_batang_rupiah(df, x, judul_x)


def umpan_aktivitas(snap: dict, batas: int = 8) -> list[dict]:
    """Satu umpan: infak masuk, kejadian mencurigakan, aksi pengurus. Terbaru di atas.
    gaya: "" biasa, "bahaya" (merah), "emas" (perlu dicek)."""
    item = []
    don = snap["donasi"]
    # foto ragu yang sudah dicek pengurus tidak lagi ditampilkan sebagai "belum terbaca"
    dicek = {w.replace(microsecond=0) for w in (ke_waktu(r.get("waktu")) for r in snap.get("ragu", []) if r.get("dicek")) if w}
    for r in (don.tail(30).itertuples() if not don.empty else []):
        if r.status == "ragu" and pd.Timestamp(r.waktu).to_pydatetime().replace(microsecond=0) in dicek:
            continue
        sub = {"ok": "uang kertas", "koin": "koin", "manual": "nominal dicek manual"}.get(r.status)
        if sub:
            item.append({"waktu": r.waktu, "gaya": "", "teks": f"Infak {format_rp(r.nominal)} masuk", "sub": sub})
        elif r.status == "ragu":
            item.append({"waktu": r.waktu, "gaya": "emas", "teks": "Infak masuk, nominal belum terbaca",
                         "sub": "perlu dicek pengurus"})
    for k in daftar_kejadian(snap["mpu"], snap.get("log", [])).itertuples():
        if k.kejadian == "Aksi pengurus":
            item.append({"waktu": k.waktu, "gaya": "", "teks": k.keterangan, "sub": "aksi pengurus"})
        else:
            item.append({"waktu": k.waktu, "gaya": "bahaya", "teks": k.kejadian, "sub": k.keterangan})
    item.sort(key=lambda x: pd.Timestamp(x["waktu"]), reverse=True)
    return item[:batas]


def _umur_data(mpu: pd.DataFrame) -> float | None:
    return None if mpu.empty else (datetime.now() - mpu["waktu"].iloc[-1].to_pydatetime()).total_seconds()


def kepala(snap: dict):
    if not snap["terhubung"]:
        live = '<b class="putus">Server tidak terhubung</b>'
    else:
        umur = _umur_data(snap["mpu"])
        if umur is None or umur > STALE_S:
            live = "Server tersambung, <b class=\"putus\">kotak belum mengirim data</b>"
        else:
            live = f'Kotak <b>tersambung</b>, data {"baru saja" if umur < 2 else f"{umur:.0f} detik lalu"}'
    st.markdown(f'<div class="kepala"><div class="logo"><img src="{G["ikon"]}" alt="">{html.escape(NAMA_KOTAK)}</div>'
                f'<div class="live">{live}</div></div>', unsafe_allow_html=True)


def hero_uang(snap: dict):
    """Sorotan utama: saldo kas infak (total infak dikurangi pengeluaran). Di bawahnya: total infak sejak awal,
    yang sudah dialokasikan, dan infak hari ini."""
    don = snap["donasi"]
    ok = don[don["status"].isin(DIHITUNG)] if not don.empty else don
    hari_ini = ok[ok["waktu"].dt.date == date.today()] if not ok.empty else ok
    reset = ke_waktu(snap["admin"].get("reset_terakhir"))
    sejak = f" sejak {reset.day} {BULAN[reset.month - 1][:3]} {reset.year}" if reset else ""
    total = int(snap["terkumpul"]) + sudah_dikeluarkan(snap.get("pengosongan", []))
    keluar = int(baca_pengeluaran()["nominal"].sum())
    saldo = total - keluar
    angka = ("−" if saldo < 0 else "") + format_rp(abs(saldo)).replace("Rp", "")
    kali = len(hari_ini)
    st.markdown(
        f'<div class="hero"><p class="ey">Saldo kas infak saat ini</p>'
        f'<div class="saldo num{" minus" if saldo < 0 else ""}{gaya.kelas_panjang(angka)}"><small>Rp</small>{angka}</div>'
        f'<div class="ledger"><div>Total infak{sejak}<b class="num">{format_rp(total)}</b></div>'
        f'<div>Sudah dialokasikan<b class="num">{format_rp(keluar)}</b></div>'
        f'<div>Infak hari ini<b class="num">{format_rp(hari_ini["nominal"].sum() if kali else 0)}</b>'
        f'<span>{f"dari {kali} kali memasukkan uang" if kali else "belum ada yang masuk"}</span></div></div></div>',
        unsafe_allow_html=True)


def hero_putus(snap: dict):
    st.markdown(f'<div class="hero putus"><p class="ey">Server tidak terhubung</p>'
                f'<p style="margin-top:.5rem">Jalankan server.py, lalu halaman ini tersambung sendiri. '
                f'({html.escape(str(snap.get("error", ""))[:90])})</p></div>', unsafe_allow_html=True)


def panel_status(snap: dict):
    admin, mpu = snap["admin"], snap["mpu"]
    umur = _umur_data(mpu)
    deg, conf, alarm = 0.0, None, "Normal"
    if umur is None or umur > STALE_S:
        kelas, judul, warna = "tunggu", "Menunggu data sensor", "#8A9B92"
        kal = ("Server belum menerima data dari kotak. Cek WiFi kotak dan alamat server di secrets.h."
               if umur is None else f"Data terakhir {umur:.0f} detik lalu. Cek WiFi kotak.")
    else:
        alarm = hitung_alarm(mpu, admin.get("stop_terakhir"))
        last = mpu.iloc[-1]
        deg, conf = kemiringan(last), float(last["confidence"])
        if alarm != "Normal":
            kelas, judul, warna = "bahaya", f"Kotak {alarm.lower()}!", MERAH
            kal = ("Alarm sedang dimatikan, buzzer tidak berbunyi. Periksa kotak sekarang." if admin.get("buzzer_mati")
                   else f"Buzzer berbunyi ({BUZZER_PATTERN[alarm]}). Periksa kotak sekarang, lalu hentikan alarm di bawah.")
        else:
            kelas, judul, warna = "aman", "Kotak aman", HIJAU
            kal = (f"Model membaca gerakan {last['label'].lower()}. Alarm berbunyi kalau kotak diguncang, diangkat, "
                   f"atau terguling selama {CONFIRM_COUNT} detik berturut-turut.")
    bar = ""
    if conf is not None:
        bar = (f'<div class="conf"><span>Keyakinan model</span><span class="t"><i style="width:{conf * 100:.0f}%;'
               f'background:{warna}"></i></span><b class="num">{conf:.0%}</b></div>')
    # penanda tak terlihat: dibaca SKRIP_BUNYI_ALARM supaya HP pengurus ikut berbunyi selama buzzer kotak berbunyi
    penanda = (f'<span class="penanda-alarm" data-alarm="{alarm if kelas == "bahaya" else "Normal"}" '
               f'data-bisu="{1 if admin.get("buzzer_mati") else 0}"></span>')
    st.markdown(f'<div class="status {kelas}"><div>{kotak_miring(deg, ZAMRUD if kelas != "bahaya" else MERAH)}</div>'
                f'<div><div class="big">{judul}</div><div class="kal">{kal}</div>{bar}</div></div>{penanda}',
                unsafe_allow_html=True)


def panel_sensor(snap: dict):
    mpu = snap["mpu"]
    if mpu.empty:
        isi = '<p class="sub" style="margin-top:.8rem">Belum ada data dari sensor gerak.</p>'
    else:
        r, umur = mpu.iloc[-1], _umur_data(mpu)
        getar = f"{max(r['std_x'], r['std_y'], r['std_z']):.3f}".replace(".", ",")
        baru = "baru saja" if umur < 2 else (f"{umur:.0f} dtk" if umur < 120 else f"{umur / 60:.0f} mnt")
        isi = (f'<div class="sens num"><div><b>{kemiringan(r):.0f}°</b><span>kemiringan</span></div>'
               f'<div><b>{getar} g</b><span>getaran</span></div>'
               f'<div><b>{r["gyro_max"]:.0f}°/s</b><span>putaran</span></div>'
               f'<div><b>{baru}</b><span>sejak data terakhir</span></div></div>')
    st.markdown(f'<div class="pj">Bacaan sensor</div><p class="sub">Diperbarui setiap detik</p>{isi}', unsafe_allow_html=True)


def _isi(nama: str, pct: int | None) -> str:
    if pct is None:
        warna, p, s = "#C9D6CE", "–", "belum terukur"
    else:
        warna = MERAH if pct >= 90 else ("#C8901F" if pct >= 70 else HIJAU)
        p = f"{pct}%"
        s = "penuh, segera kosongkan" if pct >= 90 else ("hampir penuh" if pct >= 70 else "masih lega")
    return (f'<div class="isi">{kotak_isi(pct, warna)}<div><div class="p num">{p}</div>'
            f'<div class="s" style="color:{warna if pct is not None else TEKS_PUDAR}">{s}</div><div class="sub">{nama}</div></div></div>')


def panel_isi(snap: dict):
    terakhir = (snap.get("pengosongan") or [])[-1:]
    kapan = ""
    if terakhir:
        w = ke_waktu(terakhir[0].get("waktu"))
        kapan = f" sejak dikosongkan {w.day} {BULAN[w.month - 1][:3]}, {w:%H.%M}" if w else ""
    st.markdown(f'<div class="pj">Isi kotak</div><p class="sub">Diukur sensor jarak di dalam kotak</p>'
                f'<div class="isi-baris">{_isi("uang kertas", snap.get("isi_brankas"))}{_isi("koin", snap.get("isi_koin"))}</div>'
                f'<div class="tercatat">Uang di dalam kotak{kapan}: <b class="num">{format_rp(snap["terkumpul"])}</b></div>',
                unsafe_allow_html=True)


@st.dialog("Kosongkan kotak amal", width="medium")
def dialog_kosongkan():
    """Pengurus mengeluarkan seluruh isi kotak. Perlu dua konfirmasi: centang dan ketik kode acak."""
    kode = st.session_state.setdefault("kode_kosong", f"KOSONGKAN {secrets.randbelow(9000) + 1000}")
    snap = ambil(bagian="status")
    if not snap["terhubung"]:
        st.error("server.py tidak terhubung, jadi kotak belum bisa dikosongkan. Nyalakan server dulu.")
        return
    isi = int(snap["terkumpul"])
    st.markdown(f'<div class="peringatan"><p>Pakai ini setelah uang di dalam kotak dikeluarkan. Yang berubah hanya '
                f'angka <b>Uang di dalam kotak</b>: dari <b>{format_rp(isi)}</b> kembali ke <b>Rp0</b>, supaya dashboard '
                f'menghitung isi kotak dari awal lagi.</p><p>Semua data lain tetap tersimpan: catatan setiap infak, total '
                f'infak, saldo kas, grafik, foto, dan buku kas. Angka {format_rp(isi)} ini juga dicatat di riwayat '
                f'pengosongan dan laporan Excel.</p></div>', unsafe_allow_html=True)
    petugas = st.text_input("Nama petugas yang mengosongkan", max_chars=40, placeholder="mis. Pak Ahmad")
    dihitung = st.number_input("Hasil hitung tangan (Rp), boleh dikosongkan", min_value=0, max_value=1_000_000_000,
                               value=None, step=1000, placeholder=f"mis. {isi:,}".replace(",", "."),
                               help="Kalau diisi, angka ini yang dipakai sebagai infak sebenarnya. Selisihnya tercatat.")
    if dihitung is not None and dihitung != isi:
        st.caption(f"Selisih dengan catatan sistem: {'+' if dihitung > isi else '−'}{format_rp(abs(dihitung - isi))}.")
    catatan = st.text_input("Catatan (opsional)", max_chars=120, placeholder="mis. disetor ke bendahara")
    sudah = st.checkbox("Seluruh isi kotak sudah saya keluarkan")
    st.markdown(f'Untuk melanjutkan, ketik <span class="kode">{kode}</span> di bawah.', unsafe_allow_html=True)
    ketik = st.text_input("Ketik kode", placeholder=kode, label_visibility="collapsed")
    cocok = " ".join(ketik.upper().split()) == kode
    if ketik and not cocok:
        st.caption("Kode belum sama. Perhatikan angkanya.")
    siap = bool(petugas.strip()) and sudah and cocok
    a, b = st.columns(2)
    if a.button("Batal", width="stretch"):
        st.session_state.pop("kode_kosong", None)
        st.rerun()
    with b.container(key="konfirmasi_kosong"):
        if st.button("Kosongkan sekarang", disabled=not siap, width="stretch",
                     help=None if siap else "Isi nama petugas, centang, dan ketik kode dulu."):
            salah = kosongkan_kotak(petugas.strip(), dihitung, catatan.strip())
            if salah:
                st.error(salah)
            else:
                st.session_state.pop("kode_kosong", None)
                st.session_state["toast"] = (f"Kotak dikosongkan oleh {' '.join(petugas.split())}. "
                                             f"{format_rp(dihitung if dihitung is not None else isi)} tercatat di riwayat.")
                st.rerun()


def _foto_ragu(r: dict):
    if awan.aktif():                   # online: foto dari Supabase Storage (bytes untuk st.image)
        return awan.unduh_aman(f"ragu/{r['nama']}.jpg") or f"{server_url()}/ragu/foto?nama={r['nama']}"
    lokal = RAGU_DIR / f"{r['nama']}.jpg"
    return str(lokal) if lokal.is_file() else f"{server_url()}/ragu/foto?nama={r['nama']}"


def _waktu_pendek(w: datetime | None) -> str:
    if not w:
        return ""
    selisih = (date.today() - w.date()).days
    hari = "Hari ini" if selisih == 0 else ("Kemarin" if selisih == 1 else f"{w.day} {BULAN[w.month - 1][:3]}")
    return f"{hari}, {w:%H.%M}"


@st.fragment(run_every=10)
def kotak_ragu():
    """Kotak tersendiri untuk infak yang nominalnya belum yakin terbaca kamera. Hanya muncul kalau ada."""
    belum = [r for r in ambil_ragu() if not r.get("dicek")]
    if not belum:
        st.session_state["buka_ragu"] = False
        return
    buka = st.session_state.get("buka_ragu", False)
    with st.container(key="kotak_ragu"):
        with st.container(key="ragu_kepala"):
            kiri, kanan = st.columns([3, 1.1], vertical_alignment="center")
        kiri.markdown(f'<h3><em>{len(belum)} infak</em> belum terbaca nominalnya</h3>'
                      f'<p style="margin:.35rem 0 0;max-width:62ch">Kamera belum yakin membaca uangnya, jadi infak ini belum '
                      f'masuk ke saldo. Lihat fotonya, lalu isi nominal yang benar. Isi 0 kalau ternyata bukan uang.</p>',
                      unsafe_allow_html=True)
        kanan.button("Tutup" if buka else "Periksa dan isi nominal", type="secondary" if buka else "primary",
                     width="stretch", on_click=lambda: st.session_state.update(buka_ragu=not buka))
        tampil = belum[:6]
        with st.container(key="ragu_foto" if not buka else "ragu_kartu"):
            kolom = st.columns(3 if buka else 6, gap="medium")   # thumbnail kecil; di HP jadi 2 per baris
        for i, r in enumerate(tampil):
            with kolom[i % len(kolom)]:
                w = ke_waktu(r.get("waktu"))
                if not buka:
                    st.image(_foto_ragu(r), width="stretch")
                    st.caption(_waktu_pendek(w))
                    continue
                with st.container(key=f"kartu_ragu_{r['nama']}"):
                    st.image(_foto_ragu(r), width="stretch")
                    tebak = ", ".join(f"{it['kelas']} {it['confidence']:.0%}" for it in r.get("items", [])) or "tidak ada"
                    st.caption(f"{_waktu_pendek(w)}. Tebakan model: {tebak}")
                    with st.form(f"cek_{r['nama']}", border=False):
                        nominal = st.number_input("Nominal hasil cek (Rp)", min_value=0, max_value=100_000_000, step=1000,
                                                  value=int(r.get("tebakan") or 0), key=f"nom_{r['nama']}")
                        if st.form_submit_button("Simpan", type="primary", width="stretch"):
                            salah = cek_ragu(r["nama"], nominal)
                            if salah:
                                st.error(salah)
                            else:
                                st.session_state["toast"] = (f"Tersimpan. {format_rp(nominal)} masuk ke total infak."
                                                             if nominal else "Tersimpan sebagai bukan uang.")
                                st.rerun()
        if len(belum) > len(tampil):
            st.caption(f"Masih ada {len(belum) - len(tampil)} foto lain. Foto berikutnya muncul setelah yang ini dicek.")


def _baris(df: pd.DataFrame) -> list[tuple]:
    """Isi tabel dalam bentuk yang bisa dibandingkan (5000 dan 5000.0 dianggap sama)."""
    return [(str(r.tanggal), "" if pd.isna(r.peruntukan) else str(r.peruntukan).strip(), str(r.kategori),
             0 if pd.isna(r.nominal) else int(r.nominal)) for r in df.itertuples(index=False)]


def kelola_kategori(ada_perubahan: bool, dipakai: set[str]):
    """Isi popover "Kelola kategori": tambah kategori baru, hapus kategori buatan sendiri yang tidak dipakai."""
    if ada_perubahan:
        st.caption("Simpan dulu perubahan di tabel, baru tambah atau hapus kategori.")
    with st.form("form_kategori", clear_on_submit=True, border=False):
        nama = st.text_input("Kategori baru", max_chars=40, placeholder="mis. Renovasi tempat wudhu",
                             disabled=ada_perubahan)
        if st.form_submit_button("Tambah kategori", disabled=ada_perubahan, width="stretch"):
            salah = tambah_kategori(nama)
            if salah:
                st.error(salah)
            else:
                st.session_state["versi_pengeluaran"] = st.session_state.get("versi_pengeluaran", 0) + 1
                st.toast(f"Kategori \"{' '.join(nama.split())}\" ditambahkan.")
                st.rerun(scope="fragment")
    tambahan = baca_kategori_tambahan()
    if tambahan:
        st.caption("Kategori buatan sendiri. Kategori yang masih dipakai tidak bisa dihapus.")
        for i, k in enumerate(tambahan):
            a, b = st.columns([3, 1], vertical_alignment="center")
            a.markdown(f"{html.escape(k)}")
            if b.button("Hapus", key=f"hapus_kat_{i}", disabled=ada_perubahan or k in dipakai,
                        help="Masih dipakai di tabel" if k in dipakai else None):
                hapus_kategori(k)
                st.session_state["versi_pengeluaran"] = st.session_state.get("versi_pengeluaran", 0) + 1
                st.rerun(scope="fragment")


def kelola_bukti(df: pd.DataFrame, ada_perubahan: bool):
    """Unggah, ganti, atau hapus bukti satu pengeluaran; atau tulis alasan kalau memang tidak ada bukti."""
    if df.empty:
        st.caption("Belum ada pengeluaran.")
        return
    if ada_perubahan:
        st.caption("Simpan dulu perubahan di tabel, baru tambah bukti.")
        return
    rows = df.to_dict("records")
    rows.sort(key=lambda r: bukti.status(r) != "belum")          # yang belum punya bukti di atas
    label = {r["id"]: f"{r['tanggal']:%d/%m} {r['peruntukan']} ({format_rp(r['nominal'])}), {bukti.teks(r).lower()}"
             if pd.notna(r["tanggal"]) else r["peruntukan"] for r in rows}
    pilih = st.selectbox("Pilih pengeluaran", [r["id"] for r in rows], format_func=lambda i: label.get(i, i), key="bukti_pilih")
    r = next(x for x in rows if x["id"] == pilih)
    versi = st.session_state.get("versi_bukti", 0)
    kiri, kanan = st.columns([1, 1.5], gap="medium")
    with kiri:
        if bukti.ada_foto(r["id"]):
            st.image(bukti.gambar(r["id"], kecil=True), width="stretch")
        st.caption(f"Sekarang: {bukti.teks(r)}")
    with kanan:
        pilihan = bukti.JENIS_BUKTI + [bukti.TIDAK_ADA]
        awal = pilihan.index(r["bukti_jenis"]) if r["bukti_jenis"] in pilihan else (len(pilihan) - 1 if r["alasan"] else 0)
        jenis = st.radio("Jenis bukti", pilihan, index=awal, key=f"bj_{r['id']}_{versi}")
        foto, privat, alasan = None, False, ""
        if jenis == bukti.TIDAK_ADA:
            alasan = st.text_input("Alasan tidak ada bukti (dilihat jemaah)", value=r["alasan"], max_chars=120,
                                   placeholder="mis. ongkos parkir, tidak ada nota", key=f"ba_{r['id']}_{versi}")
        else:
            berkas = st.file_uploader("Foto bukti" + (" (kosongkan kalau tidak diganti)" if bukti.ada_foto(r["id"]) else ""),
                                      type=["jpg", "jpeg", "png", "webp"], key=f"bf_{r['id']}_{versi}",
                                      help="Di HP, tombol ini bisa langsung membuka kamera.")
            foto = berkas.getvalue() if berkas else None
            st.caption("Foto serah terima cukup tangan dan amplop atau barangnya, tanpa wajah.")
            privat = st.checkbox("Hanya untuk pengurus", value=bool(r["bukti_privat"]), key=f"bp_{r['id']}_{versi}",
                                 help="Centang kalau foto memuat data pribadi, mis. kwitansi berisi nama atau nomor HP "
                                      "penerima. Jemaah hanya melihat tulisan \"disimpan pengurus\".")
        a, b = st.columns(2)
        if a.button("Simpan bukti", type="primary", width="stretch", key=f"bs_{r['id']}"):
            salah = simpan_bukti(r["id"], jenis, foto, privat, alasan)
            if salah:
                st.error(salah)
            else:
                st.session_state["versi_bukti"] = versi + 1
                st.session_state["versi_pengeluaran"] = st.session_state.get("versi_pengeluaran", 0) + 1
                st.toast("Bukti tersimpan. Jemaah sudah bisa melihatnya." if jenis != bukti.TIDAK_ADA and not privat
                         else "Tersimpan.")
                st.rerun(scope="fragment")
        if bukti.status(r) != "belum" and b.button("Hapus bukti", width="stretch", key=f"bh_{r['id']}"):
            hapus_bukti(r["id"])
            st.session_state["versi_bukti"] = versi + 1
            st.session_state["versi_pengeluaran"] = st.session_state.get("versi_pengeluaran", 0) + 1
            st.rerun(scope="fragment")


def alokasi_html(df: pd.DataFrame, total: int) -> str:
    """Ke mana infak digunakan: batang bertumpuk per kategori + sisa yang belum dialokasikan."""
    df = df[df["nominal"] > 0]
    keluar = int(df["nominal"].sum()) if not df.empty else 0
    per = df.groupby("kategori")["nominal"].sum().sort_values(ascending=False) if not df.empty else pd.Series(dtype=int)
    seg = [(k or "Tanpa kategori", int(v), WARNA_KATEGORI[i % len(WARNA_KATEGORI)],
            df[df["kategori"] == k]["peruntukan"].iloc[0] if (df["kategori"] == k).any() else "")
           for i, (k, v) in enumerate(per.items())]
    sisa = max(total - keluar, 0)
    if sisa:
        seg.append(("Belum dialokasikan", sisa, WARNA_BELUM, ""))
    batang = "".join(f'<i style="flex:{v};background:{c}" title="{html.escape(k)}"></i>' for k, v, c, _ in seg)
    legenda = "".join(
        f'<li><span class="sq" style="background:{c}"></span><span>{html.escape(k)}</span><span class="num">{format_rp(v)}</span>'
        f'{f"<span class=terbaru>terbaru: {html.escape(t)}</span>" if t else ""}</li>' for k, v, c, t in seg)
    if not seg:
        return ('<div class="alok"><div class="pj">Ke mana infak digunakan</div>'
                '<p class="sub" style="margin-top:.6rem">Belum ada infak maupun pengeluaran.</p></div>')
    return (f'<div class="alok"><div class="pj">Ke mana infak digunakan</div>'
            f'<div class="big num">{format_rp(keluar)} <span>dari {format_rp(total)}</span></div>'
            f'<div class="batang">{batang}</div><ul class="lg">{legenda}</ul></div>')


@st.fragment
def bagian_keuangan():
    """Buku kas pengeluaran (tambah, ubah, hapus) + ringkasan alokasi + unduh laporan Excel.
    Total pengeluaran tidak boleh melebihi total infak."""
    tersimpan = baca_pengeluaran()
    terkumpul = infak_terkumpul()
    total_lama = int(tersimpan["nominal"].sum())
    versi = st.session_state.get("versi_pengeluaran", 0)
    with st.container(key="baris_keu"):
        kiri, kanan = st.columns([1.6, 1], gap="large")
    with kiri, st.container(key="buku"):
        st.markdown('<div class="pj">Buku kas pengeluaran</div>', unsafe_allow_html=True)
        belum = sum(bukti.status(r) == "belum" for r in tersimpan.to_dict("records"))
        if belum:
            st.markdown(f'<div class="ingat-bukti"><b>{belum} pengeluaran belum punya bukti.</b> Jemaah melihatnya sebagai '
                        f'"bukti belum diunggah". Nyalakan "Kelola bukti pengeluaran" di bawah tabel untuk mengunggah '
                        f'foto nota, kwitansi, barang, atau serah terima.</div>', unsafe_allow_html=True)
        if terkumpul <= 0 and tersimpan.empty:
            st.caption("Belum ada infak terkumpul, jadi pengeluaran belum bisa dicatat. Tabel bisa diisi setelah ada infak masuk.")
        else:
            st.caption("Klik sel untuk mengubah. Tambah baris di bawah tabel, atau centang baris lalu tekan ikon tempat "
                       "sampah untuk menghapus. Perubahan baru tercatat setelah disimpan.")
        hasil = st.data_editor(
            tersimpan, key=f"editor_pengeluaran_{versi}", hide_index=True, width="stretch",
            num_rows="fixed" if terkumpul <= 0 and tersimpan.empty else "dynamic",
            column_order=["tanggal", "peruntukan", "kategori", "nominal", "bukti_status"],
            disabled=["bukti_status", "bukti_teks"],
            column_config={
                "tanggal": st.column_config.DateColumn("Tanggal", format="DD/MM/YYYY", default=date.today(), width=100),
                "peruntukan": st.column_config.TextColumn("Peruntukan", max_chars=80),
                "kategori": st.column_config.SelectboxColumn("Kategori", options=daftar_kategori(tersimpan), width=165),
                "nominal": st.column_config.NumberColumn("Rupiah", min_value=0, step=1000, format="localized", width=105),
                "bukti_status": st.column_config.TextColumn("Bukti", width=135,
                                                            help="Tambah atau ganti bukti lewat \"Kelola bukti pengeluaran\" di bawah tabel."),
            })
        berubah = _baris(hasil) != _baris(tersimpan)
        total = total_baru(hasil)
        melebihi = total > terkumpul and total > total_lama
        if melebihi:
            st.error(pesan_melebihi(total, terkumpul), icon=":material/block:")
        a, b, c = st.columns([1.15, 1, 1.15], vertical_alignment="center")
        if a.button("Simpan perubahan", type="primary", disabled=not berubah or melebihi, width="stretch"):
            salah = simpan_pengeluaran(hasil, terkumpul, total_lama)
            if salah:
                st.error(" ".join(salah))
            else:
                st.session_state["versi_pengeluaran"] = versi + 1
                st.toast("Pengeluaran tersimpan.")
                st.rerun(scope="fragment")
        with b.popover("Kelola kategori", width="stretch"):
            kelola_kategori(berubah, set(tersimpan["kategori"]))
        c.download_button("Unduh laporan Excel", data=laporan_excel_bytes(), width="stretch", on_click="ignore",
                          file_name=f"Laporan kas infak {date.today():%Y-%m-%d}.xlsx", icon=":material/download:",
                          mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                          help="Ringkasan, infak masuk, infak harian, pengeluaran, dan riwayat pengosongan kotak.")
        if melebihi:
            st.caption("Tidak bisa disimpan: melebihi total infak.")
        elif berubah:
            st.caption("Ada perubahan yang belum disimpan.")
        # sakelar, bukan expander: panel tetap terbuka setelah menyimpan satu bukti
        if st.toggle("Kelola bukti pengeluaran", key="buka_bukti",
                     help="Unggah foto nota, kwitansi, barang, atau serah terima; atau tulis alasan kalau tidak ada bukti."):
            with st.container(key="panel_bukti_isi"):
                kelola_bukti(tersimpan, berubah)
    with kanan:
        st.markdown(alokasi_html(tersimpan, terkumpul), unsafe_allow_html=True)


def laporan_excel_bytes() -> bytes:
    """Kumpulkan data terbaru lalu buat file Excel (lihat laporan_excel.py)."""
    snap = ambil(bagian="beranda")
    if snap["terhubung"]:
        don, isi, pengosongan = snap["donasi"], int(snap["terkumpul"]), snap["pengosongan"]
        sejak = ke_waktu(snap["admin"].get("reset_terakhir"))
    else:
        don = pd.DataFrame(_donasi_lokal(), columns=["waktu", "status", "nominal", "jumlah_uang", "deteksi"])
        if not don.empty:
            don["waktu"] = pd.to_datetime(don["waktu"])
        isi, pengosongan, sejak = 0, baca_pengosongan(), None
    infak = don[["waktu", "status", "nominal"]] if not don.empty else pd.DataFrame(columns=["waktu", "status", "nominal"])
    return buat_laporan(infak, baca_pengeluaran(), pengosongan, nama=NAMA_KOTAK, sejak=sejak, isi_kotak=isi)


def judul(teks: str, lead: str = ""):
    st.markdown(f'<h2 class="jd">{teks}</h2>' + (f'<p class="lead">{lead}</p>' if lead else ""), unsafe_allow_html=True)


def _kunci_gemini() -> tuple[str | None, str]:
    """Kunci dari environment atau .streamlit/secrets.toml (asisten.baca_pengaturan), lalu st.secrets
    (Streamlit Community Cloud). Kunci tidak pernah ditampilkan atau dicatat."""
    kunci, model = asisten.baca_pengaturan()
    if not kunci:
        try:
            kunci = (str(st.secrets.get("GEMINI_API_KEY", "")).strip() or None)
            model = str(st.secrets.get("GEMINI_MODEL", model)).strip() or model
        except Exception:        # tidak ada secrets sama sekali
            pass
    return kunci, model


TANYA_SAMBUTAN = ("Assalamu'alaikum. Mau tahu apa soal infak? Pilih pertanyaan cepat di bawah, atau tulis sendiri "
                  "dengan bahasa sehari-hari, misalnya \"minggu lalu dapat berapa?\".")


def _buka_tanya():
    st.session_state["halaman"] = "tanya"
    st.query_params["hal"] = "tanya"


def _tutup_tanya():
    st.session_state["halaman"] = "utama"
    st.query_params.pop("hal", None)


def _catat_tanya(pertanyaan: str, hasil: dict):
    obrolan = st.session_state.setdefault("obrolan", [])
    obrolan.append({"tanya": pertanyaan, "hasil": hasil})
    del obrolan[:-20]                      # simpan 20 tanya-jawab terakhir saja


# Tombol bisa digeser (mouse atau sentuh). Saat dilepas menempel ke tepi kiri/kanan terdekat, posisinya diingat
# browser (localStorage), dan otomatis naik kalau menutupi bar footer. Klik biasa tetap membuka halaman Tanya.
SKRIP_GESER_TANYA = """<script>
(function () {
  const KUNCI = "kotakAmal.posisiTanya", TEPI = 14, AMBANG = 6;
  const baca = () => { try { return JSON.parse(localStorage.getItem(KUNCI)); } catch (e) { return null; } };
  const simpan = (p) => { try { localStorage.setItem(KUNCI, JSON.stringify(p)); } catch (e) {} };
  function taruh(el, p) {
    if (!p) return;
    const h = el.offsetHeight || 60, w = el.offsetWidth || 60;
    const top = Math.min(Math.max(TEPI, p.y * innerHeight), innerHeight - h - TEPI);
    el.style.top = top + "px"; el.style.bottom = "auto";
    el.style.left = p.sisi === "kiri" ? TEPI + "px" : (innerWidth - w - TEPI) + "px"; el.style.right = "auto";
  }
  function hindariFooter(el) {
    const bar = document.querySelector(".kaki .fi");
    const t = getComputedStyle(el).transform, geserSekarang = (t && t !== "none") ? new DOMMatrix(t).m42 : 0;
    const f = el.getBoundingClientRect(), bawahAsli = f.bottom - geserSekarang;
    let geser = 0;
    if (bar) {
      const b = bar.getBoundingClientRect();
      if (b.top < innerHeight && bawahAsli > b.top - 10) geser = -(bawahAsli - b.top + 14);
    }
    const baru = geser ? "translateY(" + Math.round(geser) + "px)" : "";
    if (el.style.transform !== baru) el.style.transform = baru;
  }
  function pasang(el) {
    if (el.dataset.geser) return;
    el.dataset.geser = "1";
    taruh(el, baca());
    let awal = null, diseret = false, tahanKlik = false;
    el.addEventListener("pointerdown", (e) => {
      const r = el.getBoundingClientRect();
      awal = { x: e.clientX, y: e.clientY, l: r.left, t: r.top, id: e.pointerId }; diseret = false;
    });
    addEventListener("pointermove", (e) => {
      if (!awal) return;
      const dx = e.clientX - awal.x, dy = e.clientY - awal.y;
      if (!diseret && Math.hypot(dx, dy) < AMBANG) return;
      diseret = true; el.classList.add("diseret"); el.classList.remove("lepas"); el.style.transform = "";
      el.style.left = Math.min(Math.max(0, awal.l + dx), innerWidth - el.offsetWidth) + "px";
      el.style.top = Math.min(Math.max(0, awal.t + dy), innerHeight - el.offsetHeight) + "px";
      el.style.right = "auto"; el.style.bottom = "auto";
    });
    const selesai = () => {
      if (!awal) return;
      awal = null;
      if (!diseret) return;
      el.classList.remove("diseret"); el.classList.add("lepas");
      const r = el.getBoundingClientRect();
      const p = { sisi: (r.left + r.width / 2) < innerWidth / 2 ? "kiri" : "kanan", y: r.top / innerHeight };
      simpan(p); taruh(el, p); tahanKlik = true;
      setTimeout(() => { tahanKlik = false; }, 80);   // hanya menahan klik yang ikut terpicu oleh lepasnya seretan
      setTimeout(() => hindariFooter(el), 280);
    };
    addEventListener("pointerup", selesai);
    addEventListener("pointercancel", selesai);
    el.addEventListener("click", (e) => { if (tahanKlik) { e.stopPropagation(); e.preventDefault(); tahanKlik = false; } }, true);
  }
  function cari() {
    const el = document.querySelector(".st-key-fab_tanya");
    if (el) { pasang(el); hindariFooter(el); }
  }
  if (!window.__geserTanya) {
    window.__geserTanya = true;
    new MutationObserver(cari).observe(document.body, { childList: true, subtree: true });
    document.addEventListener("scroll", cari, true);
    addEventListener("resize", () => { const el = document.querySelector(".st-key-fab_tanya"); if (el) { taruh(el, baca()); hindariFooter(el); } });
  }
  cari();
})();
</script>"""


def tombol_tanya_melayang():
    """Tombol bulat emas di pojok kanan bawah dashboard: membuka halaman Tanya Kotak Amal. Bisa digeser."""
    with st.container(key="fab_tanya"):
        st.button(":material/forum:", key="btn_fab_tanya", on_click=_buka_tanya, help="Tanya InfaQu (bisa digeser)")
        try:
            st.html(SKRIP_GESER_TANYA, unsafe_allow_javascript=True)
        except TypeError:        # Streamlit lama tanpa unsafe_allow_javascript: tombol tetap jalan, hanya tidak bisa digeser
            pass
        pasang_skrip_pindah()
        try:
            st.html(SKRIP_BUNYI_ALARM, unsafe_allow_javascript=True)
        except TypeError:
            pass


SKRIP_PINDAH_HALAMAN = """<script>
(function () {
  // Saat pindah antara dashboard dan halaman Tanya, Streamlit membiarkan elemen halaman lama tampil (ditandai
  // data-stale) sampai diganti. Selama perpindahan, elemen basi itu disembunyikan lewat kelas pada elemen body.
  if (window.__pindahHalaman) return;
  window.__pindahHalaman = true;
  let mulai = 0;
  const keAtas = () => {
    const wadah = document.querySelector('[data-testid="stMain"]');
    if (wadah) wadah.scrollTo({ top: 0, behavior: "instant" });
    window.scrollTo({ top: 0, behavior: "instant" });
  };
  const selesaiKah = () => {
    if (!document.body.classList.contains("pindah-halaman")) return;
    keAtas();
    const lama = Date.now() - mulai;
    if ((lama > 200 && !document.querySelector('[data-stale="true"]')) || lama > 5000)
      document.body.classList.remove("pindah-halaman");
  };
  document.addEventListener("click", (e) => {
    if (e.target.closest(".st-key-btn_kembali button, .st-key-fab_tanya button")) {
      mulai = Date.now(); document.body.classList.add("pindah-halaman");
      setTimeout(selesaiKah, 5100);
    }
  }, true);
  new MutationObserver(selesaiKah).observe(document.body, { childList: true, subtree: true, attributes: true,
                                                            attributeFilter: ["data-stale"] });
})();
</script>"""


SKRIP_BUNYI_ALARM = """<script>
(function () {
  // Selama buzzer kotak berbunyi (panel status merah), HP pengurus ikut berbunyi dan bergetar dengan pola yang
  // sama dengan buzzer. Browser baru mengizinkan suara setelah halaman disentuh sekali, jadi suara disiapkan
  // pada sentuhan/klik pertama. Kalau buzzer dimatikan dari dashboard, HP juga diam.
  if (window.__bunyiAlarm) return;
  window.__bunyiAlarm = true;
  let ctx = null, timer = null, aktif = "Normal";
  const siapkan = () => {
    try {
      ctx = ctx || new (window.AudioContext || window.webkitAudioContext)();
      if (ctx.state === "suspended") ctx.resume();
    } catch (e) {}
  };
  ["pointerdown", "keydown", "touchstart"].forEach((ev) => addEventListener(ev, siapkan, { capture: true, passive: true }));
  const bip = (mulai, lama) => {
    const o = ctx.createOscillator(), g = ctx.createGain();
    o.type = "square"; o.frequency.value = 2300;
    g.gain.setValueAtTime(0.0001, mulai);
    g.gain.exponentialRampToValueAtTime(0.2, mulai + 0.01);
    g.gain.setValueAtTime(0.2, mulai + lama - 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, mulai + lama);
    o.connect(g); g.connect(ctx.destination); o.start(mulai); o.stop(mulai + lama + 0.03);
  };
  const POLA = { Diguncang: [[0, 0.1], [0.18, 0.1], [0.36, 0.1], [0.54, 0.1], [0.72, 0.1]],
                 Diangkat: [[0, 0.3], [0.55, 0.3]], Terguling: [[0, 1.3]] };
  const GETAR = { Diguncang: [100, 80, 100, 80, 100], Diangkat: [300, 250, 300], Terguling: [1300] };
  const putar = () => {
    if (navigator.vibrate) { try { navigator.vibrate(GETAR[aktif] || 0); } catch (e) {} }
    if (!ctx || ctx.state !== "running") return;
    const t = ctx.currentTime + 0.02;
    (POLA[aktif] || []).forEach(([d, l]) => bip(t + d, l));
  };
  const cek = () => {
    const el = document.querySelector(".penanda-alarm");
    const baru = el && el.dataset.bisu !== "1" ? el.dataset.alarm : "Normal";
    if (baru === aktif) return;
    aktif = baru; clearInterval(timer); timer = null;
    if (aktif !== "Normal") { putar(); timer = setInterval(putar, 1500); }
    else if (navigator.vibrate) { try { navigator.vibrate(0); } catch (e) {} }
  };
  new MutationObserver(cek).observe(document.body, { childList: true, subtree: true, attributes: true,
                                                    attributeFilter: ["data-alarm", "data-bisu"] });
  cek();
})();
</script>"""


# Tombol "Aktifkan notifikasi di perangkat ini" (panel Alarm). Harus tombol HTML biasa, bukan st.button: browser
# hanya mau meminta izin notifikasi tepat saat pengguna menekan tombol. Alur lengkap ada di notif_web.py.
HTML_NOTIF_PERANGKAT = """<div class="notif-perangkat" data-server="__SERVER__">
<button type="button" class="tombol-notif">Aktifkan notifikasi di perangkat ini</button>
<p class="notif-ket">Perangkat ini ikut berbunyi saat alarm menyala, walaupun dashboard diminimalkan atau browser ditutup.</p>
</div>
<script>
(function () {
  const KET_AWAL = "Perangkat ini ikut berbunyi saat alarm menyala, walaupun dashboard diminimalkan atau browser ditutup.";
  const keBytes = (b64) => {
    const s = atob((b64 + "===".slice((b64.length + 3) % 4)).replace(/-/g, "+").replace(/_/g, "/"));
    return Uint8Array.from(s, (c) => c.charCodeAt(0));
  };
  const samaKunci = (a, b) => a && b && a.byteLength === b.byteLength && new Uint8Array(a).every((v, i) => v === b[i]);
  const namaPerangkat = () => {
    const u = navigator.userAgent;
    const os = /Android/.test(u) ? "Android" : /iPhone|iPad/.test(u) ? "iPhone/iPad" : /Windows/.test(u) ? "Windows"
             : /Mac/.test(u) ? "Mac" : /Linux/.test(u) ? "Linux" : "Perangkat";
    const br = /Edg[/]/.test(u) ? "Edge" : /Firefox[/]/.test(u) ? "Firefox" : /Chrome[/]/.test(u) ? "Chrome"
             : /Safari[/]/.test(u) ? "Safari" : "Browser";
    return os + ", " + br;
  };
  function pasang(kotak) {
    if (kotak.dataset.siap) return;
    kotak.dataset.siap = "1";
    const server = kotak.dataset.server.replace(/[/]+$/, "");
    const tombol = kotak.querySelector(".tombol-notif"), ket = kotak.querySelector(".notif-ket");
    const tampil = (teks, ketTeks, aktif, mati) => {
      tombol.textContent = teks; ket.textContent = ketTeks;
      tombol.classList.toggle("aktif", !!aktif); tombol.disabled = !!mati;
    };
    const iOS = /iPhone|iPad/.test(navigator.userAgent);
    if (!window.isSecureContext || !("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
      return tampil("Notifikasi belum bisa di perangkat ini", iOS
        ? "Di iPhone/iPad, tambahkan dashboard ke Layar Utama (Bagikan, Tambah ke Layar Utama), lalu buka dari ikon itu."
        : "Notifikasi alarm butuh dashboard yang dibuka lewat alamat https (dashboard online) atau localhost.", false, true);
    }
    const urlSW = "app/static/sw-alarm.js?server=" + encodeURIComponent(server)
                + "&dashboard=" + encodeURIComponent(location.origin + location.pathname);
    // navigator.serviceWorker.ready tidak bisa dipakai: service worker ini di folder static/, bukan pengendali
    // halaman dashboard. Tunggu service worker-nya aktif langsung (maks. 15 detik).
    const aktifSW = (reg) => new Promise((ok, gagal) => {
      if (reg.active) return ok(reg);
      const w = reg.installing || reg.waiting;
      const batas = setTimeout(() => gagal(new Error("service worker tidak aktif")), 15000);
      w.addEventListener("statechange", () => {
        if (w.state === "activated") { clearTimeout(batas); ok(reg); }
        if (w.state === "redundant") { clearTimeout(batas); gagal(new Error("service worker gagal dipasang")); }
      });
    });
    const daftarkan = async (langganan) => {
      const r = await fetch(server + "/push/daftar", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ langganan: langganan.toJSON(), perangkat: namaPerangkat() }) });
      if (!r.ok) throw new Error("server");
    };
    const aktifkan = async (minta) => {
      if (Notification.permission === "denied") {
        return tampil("Aktifkan notifikasi di perangkat ini", "Notifikasi diblokir browser. Izinkan lewat ikon gembok "
          + "di kolom alamat, lalu tekan tombol ini lagi.");
      }
      if (Notification.permission !== "granted") {
        if (!minta) return tampil("Aktifkan notifikasi di perangkat ini", KET_AWAL);
        if ((await Notification.requestPermission()) !== "granted") {
          return tampil("Aktifkan notifikasi di perangkat ini", "Izin notifikasi belum diberikan. Tekan tombol ini lagi "
            + "lalu pilih Izinkan.");
        }
      }
      tampil("Mengaktifkan...", KET_AWAL, false, true);
      let kunci;
      try {
        kunci = keBytes((await (await fetch(server + "/push/kunci", { cache: "no-store" })).json()).kunci);
      } catch (e) {
        return tampil("Aktifkan notifikasi di perangkat ini", "Server kotak tidak terhubung. Nyalakan server.py, lalu coba lagi.");
      }
      try {
        const reg = await navigator.serviceWorker.register(urlSW, { scope: "app/static/" });
        await aktifSW(reg);
        let langganan = await reg.pushManager.getSubscription();
        if (langganan && !samaKunci(langganan.options.applicationServerKey, kunci)) {
          await langganan.unsubscribe(); langganan = null;
        }
        langganan = langganan || await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: kunci });
        await daftarkan(langganan);
        tampil("Matikan notifikasi di perangkat ini", "Notifikasi alarm aktif. Perangkat ini berbunyi saat buzzer kotak "
          + "berbunyi, walaupun dashboard ditutup.", true);
      } catch (e) {
        tampil("Aktifkan notifikasi di perangkat ini", "Gagal mengaktifkan notifikasi (" + (e && e.message || e)
          + "). Coba lagi, atau pakai Chrome/Edge/Firefox versi terbaru.");
      }
    };
    const matikan = async () => {
      tampil("Mematikan...", "", true, true);
      try {
        const reg = await navigator.serviceWorker.getRegistration("app/static/");
        const langganan = reg && await reg.pushManager.getSubscription();
        if (langganan) {
          fetch(server + "/push/hapus", { method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ endpoint: langganan.endpoint }) }).catch(() => {});
          await langganan.unsubscribe();
        }
      } catch (e) {}
      tampil("Aktifkan notifikasi di perangkat ini", "Notifikasi alarm dimatikan di perangkat ini.");
    };
    tombol.addEventListener("click", () => (tombol.classList.contains("aktif") ? matikan() : aktifkan(true)));
    aktifkan(false);    // sudah pernah diizinkan: pastikan tetap terdaftar di server, tanpa bertanya lagi
  }
  document.querySelectorAll(".notif-perangkat").forEach(pasang);
})();
</script>"""


def tombol_notif_perangkat():
    try:
        st.html(HTML_NOTIF_PERANGKAT.replace("__SERVER__", html.escape(server_url(), quote=True)),
                unsafe_allow_javascript=True)
    except TypeError:        # Streamlit lama: tombol tidak tersedia, alarm di dashboard tetap jalan
        pass


def pasang_skrip_pindah():
    try:
        st.html(SKRIP_PINDAH_HALAMAN, unsafe_allow_javascript=True)
    except TypeError:        # Streamlit lama: perpindahan tetap jalan, hanya tanpa penyembunyian sisa halaman
        pass


def _gelembung_kotak(isi: str, periode: str = "", gagal: bool = False) -> str:
    bawah = f'<div class="cb-periode">{html.escape(periode)}</div>' if periode else ""
    return (f'<div class="cb kotak{" gagal" if gagal else ""}"><img class="cb-av" src="{G["ikon"]}" alt="">'
            f'<div class="cb-isi">{html.escape(isi)}{bawah}</div></div>')


def halaman_tanya():
    """Halaman obrolan "Tanya Kotak Amal" (asisten.py). Gemini hanya memilih maksud + periode; angka dihitung
    asisten.py dari catatan. Hanya membaca. Tombol cepat jalan tanpa internet dan tanpa kunci."""
    with st.container(key="hal_tanya"):
        with st.container(key="tanya_halaman"):
            st.button("Kembali ke dashboard", icon=":material/arrow_back:", key="btn_kembali", on_click=_tutup_tanya)
            pasang_skrip_pindah()
            st.markdown('<h1 class="tanya-judul">Tanya InfaQu</h1>'
                        '<p class="tanya-sub">Jawaban dihitung dari catatan infak dan pengeluaran yang tersimpan di kotak.</p>',
                        unsafe_allow_html=True)
            baris = [_gelembung_kotak(TANYA_SAMBUTAN)]
            for item in st.session_state.get("obrolan", []):
                h = item["hasil"]
                baris.append(f'<div class="cb saya"><div class="cb-isi">{html.escape(item["tanya"])}</div></div>')
                baris.append(_gelembung_kotak(h["jawaban"], f'Periode: {h["rentang"]}' if h["rentang"] else "", not h["ok"]))
            st.markdown(f'<div class="obrolan">{"".join(baris)}</div>', unsafe_allow_html=True)
            with st.container(key="tanya_cepat", horizontal=True, gap="small"):
                for tulisan, intent, periode in asisten.TOMBOL_CEPAT:
                    if st.button(tulisan, key=f"cepat_{intent}", width="content"):
                        _catat_tanya(tulisan, asisten.jawab(intent, periode, asisten.ambil_data(server_url())))
                        st.rerun()
            st.markdown('<p class="tanya-privasi">Pertanyaan yang diketik dibaca oleh Gemini (Google), jadi jangan menulis '
                        'nama atau data pribadi. Tombol pertanyaan cepat tidak memakai internet.</p>', unsafe_allow_html=True)
    pertanyaan = st.chat_input("Tulis pertanyaan di sini", max_chars=asisten.MAKS_HURUF, key="chat_tanya")
    if pertanyaan:
        with st.spinner("Membaca pertanyaan..."):
            kunci, model = _kunci_gemini()
            hasil = asisten.tanya(pertanyaan, asisten.ambil_data(server_url()), kunci, model)
        _catat_tanya(" ".join(pertanyaan.split()), hasil)
        st.rerun()


# ---------------------------------------------------------------- login pengurus (kunci_pengurus.py)
COOKIE_PENGURUS = "kotakamal_pengurus"
BATAS_SALAH = 5            # salah password sebanyak ini ...
JEDA_KUNCI_S = 300         # ... lalu harus menunggu 5 menit


def pengaturan_pengurus() -> dict:
    """Hash password + token: environment / .streamlit/secrets.toml, lalu st.secrets (Streamlit Cloud)."""
    atur = kunci_pengurus.baca()
    if not all(atur.values()):
        try:
            cloud = st.secrets.get("pengurus", {}) or {}
            for k in atur:
                atur[k] = atur[k] or (str(cloud.get(k, "")).strip() or None)
        except Exception:        # tidak ada secrets sama sekali
            pass
    return atur


@st.cache_resource
def _percobaan() -> dict:
    """Salah password per alamat IP, dibagi semua sesi: membuka tab baru tidak mengulang hitungan."""
    return {}


def _alamat() -> str:
    try:
        return st.context.ip_address or "lokal"
    except Exception:
        return "lokal"


def _skrip_cookie(isi: str | None) -> None:
    """Tulis (isi) atau hapus (None) cookie "ingat perangkat ini". Isinya tanda tangan, bukan password."""
    if isi:
        perintah = (f'document.cookie = "{COOKIE_PENGURUS}={isi}; Max-Age={kunci_pengurus.HARI_INGAT * 86400}; '
                    'Path=/; SameSite=Strict" + (location.protocol === "https:" ? "; Secure" : "");')
    else:
        perintah = f'document.cookie = "{COOKIE_PENGURUS}=; Max-Age=0; Path=/; SameSite=Strict";'
    try:
        st.html(f"<script>{perintah}</script>", unsafe_allow_javascript=True)
    except TypeError:            # Streamlit lama: login tetap jalan, hanya tidak diingat
        pass


def sudah_masuk() -> bool:
    if st.session_state.get("pengurus_masuk"):
        return True
    if st.session_state.get("pengurus_keluar"):       # baru saja keluar: cookie lama di sesi ini diabaikan
        return False
    hash_ = pengaturan_pengurus()["password_hash"]
    try:
        tanda = st.context.cookies.get(COOKIE_PENGURUS)
    except Exception:
        tanda = None
    if kunci_pengurus.cek_tanda(tanda, hash_):
        st.session_state["pengurus_masuk"] = True
        return True
    return False


def _coba_masuk() -> None:
    """on_click tombol Masuk: hasilnya disimpan di session_state, ditampilkan di halaman_masuk()."""
    catatan = _percobaan()
    ip, sekarang = _alamat(), datetime.now().timestamp()
    salah, sampai = catatan.get(ip, (0, 0.0))
    if sampai > sekarang:
        return
    pw = st.session_state.get("masuk_password", "")
    if not pw:
        st.session_state["masuk_galat"] = "Tulis password dulu."
        return
    hash_ = pengaturan_pengurus()["password_hash"]
    st.session_state["masuk_password"] = ""
    if kunci_pengurus.cek_password(pw, hash_):
        catatan.pop(ip, None)
        st.session_state.update(pengurus_masuk=True, pengurus_keluar=False, masuk_galat="")
        if st.session_state.get("masuk_ingat", True):
            st.session_state["pengurus_cookie_baru"] = kunci_pengurus.buat_tanda(hash_)
        return
    salah += 1
    if salah >= BATAS_SALAH:
        catatan[ip] = (0, sekarang + JEDA_KUNCI_S)
        st.session_state["masuk_galat"] = ""
    else:
        catatan[ip] = (salah, 0.0)
        st.session_state["masuk_galat"] = f"Password salah. Sisa {BATAS_SALAH - salah} kali percobaan."


def keluar() -> None:
    st.session_state.update(pengurus_masuk=False, pengurus_keluar=True, pengurus_hapus_cookie=True,
                            halaman="utama")


@st.dialog("Keluar dari dashboard?", width="small")
def dialog_keluar():
    st.markdown('<p class="keluar-ket">Untuk membuka dashboard lagi di perangkat ini, password pengurus harus '
                'dimasukkan ulang.</p>', unsafe_allow_html=True)
    a, b = st.columns(2)
    if a.button("Batal", width="stretch", key="keluar_batal"):
        st.rerun()
    with b.container(key="konfirmasi_keluar"):
        if st.button("Ya, keluar", width="stretch", key="keluar_ya", icon=":material/logout:"):
            keluar()
            st.rerun()


def halaman_masuk() -> None:
    if st.session_state.pop("pengurus_hapus_cookie", False):
        _skrip_cookie(None)
    with st.container(key="hal_masuk"):
        st.markdown(f'<div class="kepala"><div class="logo"><img src="{G["ikon_terang"]}" alt="">{html.escape(NAMA_KOTAK)}</div>'
                    f'<div class="live">Khusus pengurus masjid</div></div>', unsafe_allow_html=True)
        hash_ = pengaturan_pengurus()["password_hash"]
        with st.container(key="masuk_panel"):
            sisi, isi = st.columns([1.05, 1], gap=None)
        with sisi, st.container(key="masuk_sisi"):
            st.markdown('<div class="masuk-sisi"><p class="ey">Dashboard pengurus</p>'
                        '<div class="masuk-judul">Kelola kotak amal masjid dari satu tempat</div>'
                        '<p>Pantau keamanan kotak, isi kotak, dan buku kas infak.</p></div>', unsafe_allow_html=True)
        with isi, st.container(key="kotak_masuk"):
            if not hash_:
                st.markdown('<div class="masuk-kepala"><div class="masuk-h">Login pengurus belum diatur</div>'
                            '<p class="masuk-ket">Buat password sekali di laptop, lalu nyalakan ulang dashboard. '
                            'Sampai saat itu dashboard ini tidak bisa dibuka.</p></div>', unsafe_allow_html=True)
                st.markdown('<p class="masuk-ket">Jalankan dari folder proyek:</p>', unsafe_allow_html=True)
                st.code(r"ai\.venv\Scripts\python scripts\atur_password.py", language=None)
                st.markdown('<p class="masuk-ket">Di Streamlit Cloud: isi bagian <b>[pengurus]</b> di Settings &gt; '
                            'Secrets.</p>', unsafe_allow_html=True)
            else:
                st.markdown('<div class="masuk-kepala"><div class="masuk-h">Masuk</div>'
                            '<p class="masuk-ket">Khusus pengurus masjid. Pakai password yang dibagikan DKM.</p></div>',
                            unsafe_allow_html=True)
                with st.form("form_masuk", border=False, enter_to_submit=True):
                    sisa = _percobaan().get(_alamat(), (0, 0.0))[1] - datetime.now().timestamp()
                    st.text_input("Password pengurus", type="password", key="masuk_password",
                                  autocomplete="current-password", disabled=sisa > 0)
                    st.checkbox("Ingat perangkat ini selama 30 hari", value=True, key="masuk_ingat",
                                help="Selama 30 hari tidak perlu memasukkan password lagi di perangkat ini.")
                    st.form_submit_button("Masuk", type="primary", width="stretch", on_click=_coba_masuk,
                                          icon=":material/login:", disabled=sisa > 0)
                    if sisa > 0:
                        st.markdown(f'<p class="masuk-galat">Terlalu banyak percobaan. Coba lagi dalam '
                                    f'{max(1, math.ceil(sisa / 60))} menit.</p>', unsafe_allow_html=True)
                    elif st.session_state.get("masuk_galat"):
                        st.markdown(f'<p class="masuk-galat">{html.escape(st.session_state["masuk_galat"])}</p>',
                                    unsafe_allow_html=True)
        st.markdown(f'<div class="kaki"><div class="adegan" role="img" aria-label="Ilustrasi jemaah berjalan ke masjid dan beramal"></div>'
                    f'<div class="fi"><b>{NAMA_KOTAK}</b><span class="garis"></span>{G["besokkamis"]}</div></div>',
                    unsafe_allow_html=True)


def halaman_utama():
    """Tiap halaman dibungkus wadah ber-key sendiri di posisi yang sama. Saat pindah halaman, Streamlit mengganti
    seluruh wadah lama sekaligus, jadi sisa gelembung chat / panel tidak tertinggal beberapa milidetik."""
    if not sudah_masuk():
        halaman_masuk()
        return
    if "pengurus_cookie_baru" in st.session_state:        # baru login dengan "Ingat perangkat ini"
        _skrip_cookie(st.session_state.pop("pengurus_cookie_baru"))
    if st.session_state.get("halaman", st.query_params.get("hal", "utama")) == "tanya":
        halaman_tanya()
        return
    with st.container(key="hal_utama"):
        isi_dashboard()


def isi_dashboard():
    # Pengaturan ada di dalam Detail teknis yang tidak dirender saat tertutup. Menulis ulang nilainya di sini
    # mencegah Streamlit menghapusnya, jadi alamat server dan jeda pembaruan tetap tersimpan.
    for k in ("server",):
        if k in st.session_state:
            st.session_state[k] = st.session_state[k]
    if "toast" in st.session_state:
        st.toast(st.session_state.pop("toast"), icon=":material/check_circle:")
    with st.container(key="btn_keluar_wadah"):     # pojok kanan atas (gaya.py), di luar fragment
        if st.button("Keluar", key="btn_keluar", icon=":material/logout:", help="Keluar dari dashboard di perangkat ini"):
            dialog_keluar()

    # Jadwal pembaruan dibuat hemat supaya ringan di HP murah: status keamanan tetap mengikuti pengaturan
    # (default 1 detik), bagian lain yang jarang berubah diperbarui lebih jarang. Tampilan tidak berubah.
    @st.fragment(run_every=max(tick(), 3))
    def atas():
        snap = ambil(bagian="beranda")
        kepala(snap)
        if snap["terhubung"]:
            hero_uang(snap)
        else:
            hero_putus(snap)

    atas()
    tombol_tanya_melayang()
    kotak_ragu()

    # ------------------------------------------------ keamanan
    judul("Keamanan kotak", "Sensor gerak membaca kotak setiap detik, lalu model AI menentukan kotak sedang normal, "
                            "diguncang, diangkat, atau terguling.")

    @st.fragment(run_every=tick())
    def status():
        snap = ambil(bagian="status")
        if snap["terhubung"]:
            panel_status(snap)

    status()
    with st.container(key="baris3"):
        a, b, c = st.columns([1.1, 1.05, 1], gap="medium")
    with a, st.container(key="panel_sensor"):
        @st.fragment(run_every=max(tick(), 2))
        def sensor():
            snap = ambil(bagian="status")
            panel_sensor(snap if snap["terhubung"] else {"mpu": pd.DataFrame()})
        sensor()
    with b, st.container(key="panel_isi"):
        @st.fragment(run_every=max(tick(), 5))
        def isi():
            snap = ambil(bagian="beranda")
            if snap["terhubung"]:
                panel_isi(snap)
            else:
                st.markdown('<div class="pj">Isi kotak</div><p class="sub">Menunggu server.py</p>', unsafe_allow_html=True)
        isi()
        # tombol di luar fragment otomatis: dialog tetap terbuka walau panel di atas diperbarui tiap detik
        with st.container(key="btn_kosongkan"):
            if st.button("Kosongkan kotak", icon=":material/restart_alt:", width="stretch",
                         help="Setelah uang dikeluarkan: angka Uang di dalam kotak kembali ke Rp0. Data lain tetap."):
                st.session_state.pop("kode_kosong", None)
                dialog_kosongkan()
    with c, st.container(key="panel_alarm"):
        @st.fragment
        def alarm():
            snap = ambil(bagian="status")
            mati = not snap["terhubung"]
            admin = snap.get("admin", {}) if not mati else {}
            st.markdown('<div class="pj">Alarm</div>', unsafe_allow_html=True)
            nyala = not admin.get("buzzer_mati")
            baru = st.toggle("Bunyikan buzzer saat kotak digerakkan", value=nyala, disabled=mati, key=f"alarm_{nyala}")
            if baru != nyala and aksi("buzzer_mati", on=not baru):
                st.rerun()
            if st.button("Hentikan alarm", type="primary", disabled=mati, width="stretch",
                         help="Buzzer berhenti sekarang. Berbunyi lagi kalau kotak masih digerakkan."):
                if aksi("stop"):
                    st.toast("Perintah terkirim. Buzzer berhenti dalam sekitar 1 detik.")
            if not nyala:
                sejak = ke_waktu(admin.get("buzzer_mati_sejak"))
                st.caption(f"Buzzer mati{' sejak ' + f'{sejak:%H.%M}' if sejak else ''}. Kejadian tetap dicatat. "
                           f"Nyalakan lagi setelah selesai.")
            else:
                st.caption("Matikan sementara saat kotak dipindah atau dibersihkan. Kejadian tetap dicatat.")
            tombol_notif_perangkat()
        alarm()

    # ------------------------------------------------ keuangan
    judul("Keuangan", "Catat setiap pengeluaran kas. Total pengeluaran tidak bisa melebihi total infak yang terkumpul.")
    bagian_keuangan()

    # ------------------------------------------------ riwayat
    judul("Riwayat")

    @st.fragment(run_every=max(tick(), 10))
    def riwayat():
        snap = ambil(bagian="riwayat")
        if not snap["terhubung"]:
            st.caption("Menunggu server.py.")
            return
        snap["ragu"] = ambil_ragu()
        mpu, don = snap["mpu"], snap["donasi"]
        with st.container(key="baris_riwayat"):
            kiri, kanan = st.columns([1.6, 1], gap="large")
        with kiri:
            jenis = st.segmented_control("Grafik", ["Gerakan 10 menit terakhir", "Infak 7 hari terakhir"],
                                         default="Gerakan 10 menit terakhir", key="jenis_grafik",
                                         label_visibility="collapsed") or "Gerakan 10 menit terakhir"
            if jenis.startswith("Gerakan"):
                if mpu.empty:
                    st.caption("Belum ada data gerakan.")
                else:
                    view = mpu[mpu["waktu"] >= mpu["waktu"].iloc[-1] - pd.Timedelta(minutes=10)]
                    warna = alt.Color("label:N", scale=alt.Scale(domain=CLASSES, range=[CLASS_COLORS[c] for c in CLASSES]),
                                      legend=None)
                    garis = alt.Chart(view).mark_line(color="#9FBFAE", strokeWidth=1.5).encode(
                        x=alt.X("waktu:T", title=None, axis=alt.Axis(format="%H.%M", tickCount=5)),
                        y=alt.Y("gyro_max:Q", title="putaran (°/s)"))
                    titik = alt.Chart(view).mark_circle(size=36, opacity=.95).encode(
                        x="waktu:T", y="gyro_max:Q", color=warna,
                        tooltip=[alt.Tooltip("waktu:T", format="%H.%M.%S", title="Waktu"),
                                 alt.Tooltip("label:N", title="Tebakan model"),
                                 alt.Tooltip("confidence:Q", format=".0%", title="Keyakinan")])
                    st.altair_chart(_gaya_grafik(garis + titik), width="stretch")
                    st.markdown('<div class="leg">' + "".join(f'<span><i style="background:{CLASS_COLORS[c]}"></i>{c}</span>'
                                                              for c in CLASSES) + '</div>'
                                '<p class="cap">Setiap titik adalah satu detik. Tinggi garis menunjukkan seberapa kencang kotak '
                                'berputar (derajat per detik), dan warna titik adalah tebakan model AI pada detik itu.</p>',
                                unsafe_allow_html=True)
            else:
                ok = don[don["status"].isin(DIHITUNG)] if not don.empty else don
                awal = date.today() - timedelta(days=6)
                hari = [awal + timedelta(days=i) for i in range(7)]
                per = ok.groupby(ok["waktu"].dt.date)["nominal"].sum() if not ok.empty else pd.Series(dtype=float)
                df = pd.DataFrame({"hari": [f"{HARI[h.weekday()][:3]} {h.day}" for h in hari],
                                   "nominal": [int(per.get(h, 0)) for h in hari]})
                st.altair_chart(_grafik_batang(df, "hari", "Hari"), width="stretch")
                st.markdown('<p class="cap">Jumlah infak yang masuk setiap hari, termasuk koin dan nominal yang dicek manual. '
                            'Arahkan kursor (atau ketuk) batang untuk melihat angkanya.</p>', unsafe_allow_html=True)
        with kanan:
            item = umpan_aktivitas(snap)
            baris = "".join(f'<li><span class="ft">{pd.Timestamp(x["waktu"]):%H.%M}</span>'
                            f'<span class="{x["gaya"]}">{html.escape(x["teks"])}</span>'
                            f'<span class="fs">{html.escape(x["sub"])}</span></li>' for x in item)
            st.markdown('<div class="sj">Aktivitas terakhir</div>' + (f'<ul class="feed">{baris}</ul>' if item else
                        '<p class="sub">Belum ada aktivitas.</p>'), unsafe_allow_html=True)

    riwayat()

    # ------------------------------------------------ foto deteksi terakhir
    with st.container(key="detail_teknis"), st.expander("Foto deteksi terakhir", icon=":material/photo_camera:",
                                                         key="buka_teknis", on_change="rerun"):
        if st.session_state.get("buka_teknis"):     # tertutup = tidak ada yang diperbarui di HP
            detail_teknis()

    st.markdown(f'<div class="kaki"><div class="adegan" role="img" aria-label="Ilustrasi jemaah berjalan ke masjid dan beramal"></div>'
                f'<div class="fi"><b>{NAMA_KOTAK}</b><span class="garis"></span>{G["besokkamis"]}</div></div>',
                unsafe_allow_html=True)


STATUS_FOTO = {"ok": "Terbaca", "ragu": "Belum yakin terbaca", "kosong": "Tidak ada uang", "error": "Gagal dibaca"}


def detail_teknis():
    """Foto terakhir dari kamera kotak: foto berkotak di kiri, hasil bacaan model di kanan."""
    @st.fragment(run_every=max(tick(), 5))
    def foto_terakhir():
        snap = ambil(bagian="status")
        money = (snap.get("money") or {}) if snap["terhubung"] else {}
        if not snap.get("foto"):
            st.markdown('<p class="sub">Belum ada foto dari kamera kotak.</p>', unsafe_allow_html=True)
            return
        items = money.get("items", [])
        w = ke_waktu(money.get("waktu"))
        status = money.get("status")
        hasil, label, nilai, catatan = STATUS_FOTO.get(status, "-"), "Nominal terbaca", format_rp(money.get("total", 0)), ""
        if status == "ragu":
            # foto yang sama ada di panel "infak belum terbaca nominalnya"; kalau pengurus sudah mengeceknya, pakai hasil cek
            nama = Path(str(money.get("foto", ""))).stem
            cek = next((r for r in ambil_ragu() if r.get("nama") == nama), None)
            if cek and cek.get("dicek"):
                hasil, label = "Sudah dicek pengurus", "Nominal hasil cek"
                nilai = format_rp(cek.get("nominal_cek") or 0) if cek.get("nominal_cek") else "Bukan uang"
            else:
                label, nilai = "Masuk saldo", "Belum"
                catatan = "Isi nominalnya di bagian \"infak belum terbaca nominalnya\" di atas."
        with st.container(key="baris_foto"):
            kiri, kanan = st.columns([1.2, 1], gap="large")
        with kiri:
            st.image(snap["foto"], width="stretch")
        rincian = "".join(f'<li><span>{html.escape(str(it["kelas"]))}</span><b class="num">'
                          f'{format_rp(it.get("nominal", 0))}</b><i>keyakinan {it["confidence"]:.0%}'
                          f'{"" if it.get("yakin", True) else ", belum yakin"}</i></li>'
                          for it in items) or '<li class="kosong">Tidak ada uang yang terbaca di foto ini.</li>'
        kanan.markdown(f'<div class="foto-ringkas"><p class="fr-l">Waktu foto</p><p class="fr-v">'
                       f'{html.escape(_waktu_pendek(w)) if w else "-"}</p>'
                       f'<p class="fr-l">Hasil</p><p class="fr-v">{html.escape(hasil)}</p>'
                       f'<p class="fr-l">{label}</p><div class="fr-besar num">{html.escape(nilai)}</div>'
                       + (f'<p class="fr-catatan">{html.escape(catatan)}</p>' if catatan else "")
                       + f'<ul class="fr-daftar">{rincian}</ul></div>', unsafe_allow_html=True)
    foto_terakhir()


halaman_utama()
