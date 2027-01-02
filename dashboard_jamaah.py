"""Dashboard jemaah Kotak Amal Cerdas: laporan infak terbuka yang bisa dibuka siapa saja dari HP.

Desain, tata letak, dan perilaku responsif sama dengan dashboard pengurus (gaya bersama di tampilan/gaya.py),
tetapi isinya hanya untuk jemaah:
    - saldo kas infak, total infak, yang sudah digunakan, infak hari ini
    - ke mana infak digunakan: buku kas pengeluaran (baca saja) dan pembagian per kategori
    - perkembangan infak: 7 hari, 30 hari, per bulan
    - infak terbaru (tanpa foto, tanpa nama)
Tidak ditampilkan: keamanan kotak, alarm, isi kotak, foto, sensor, kosongkan kotak, pengaturan, dan semua
tombol yang mengubah data. Halaman ini hanya MEMBACA data.

Jalankan dari root repository (server.py harus menyala lebih dulu):
    ai\\.venv\\Scripts\\python -m streamlit run dashboard_jamaah.py --server.port 8502      # Windows
    ai/.venv/bin/python -m streamlit run dashboard_jamaah.py --server.port 8502          # Linux
Alamat server bisa diatur lewat variabel lingkungan KOTAK_SERVER atau .streamlit/secrets.toml (server = "...").
"""
from __future__ import annotations

import html
import json
import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import altair as alt
import pandas as pd
import requests
import streamlit as st

import awan
import bukti

if awan.aktif():        # dashboard online (Streamlit Cloud): data dari Supabase, jam diatur ke WIB
    awan.atur_zona()

ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "hasil"
PENGELUARAN_FILE = OUT_DIR / "pengeluaran.json"
PENGOSONGAN_FILE = OUT_DIR / "pengosongan.json"

NAMA_KOTAK = "Kotak Amal Cerdas"           # samakan dengan dashboard.py
SERVER_DEFAULT = "http://127.0.0.1:8000"
DIHITUNG = ("ok", "manual", "koin")        # status di log.txt yang masuk total infak
JENIS = {"ok": "uang kertas", "koin": "koin", "manual": "nominal dicek pengurus"}
PERBARUI_S = 10                            # jemaah tidak perlu tiap detik

HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Ahad"]
BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus",
         "September", "Oktober", "November", "Desember"]

st.set_page_config(page_title=f"Laporan Infak {NAMA_KOTAK}", page_icon=":material/mosque:", layout="wide",
                   initial_sidebar_state="collapsed")

from tampilan import gaya  # noqa: E402
from tampilan.gaya import HIJAU, TEKS_PUDAR, WARNA_BELUM, WARNA_KATEGORI  # noqa: E402


@st.cache_data
def gambar() -> dict:
    return gaya.gambar()


G = gambar()
if hasattr(st, "html"):       # Streamlit baru membuang <style> di st.markdown
    st.html(gaya.css(G))
else:
    st.markdown(gaya.css(G), unsafe_allow_html=True)


# ---------------------------------------------------------------- data (hanya membaca)
def server_url() -> str:
    url = os.environ.get("KOTAK_SERVER", "")
    if not url:
        try:
            url = st.secrets.get("server", "")
        except Exception:          # tidak ada secrets.toml
            url = ""
    return (url or SERVER_DEFAULT).strip().rstrip("/").replace("://localhost", "://127.0.0.1")


def _get(path: str):
    if awan.aktif():      # dashboard online: dibaca langsung dari Supabase (hemat kuota server di Vercel)
        return awan.jawab(path)
    r = requests.get(f"{server_url()}{path}", timeout=2)
    r.raise_for_status()
    return r.json()


def _donasi_lokal() -> list[dict]:
    try:
        lines = (OUT_DIR / "log.txt").read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return []
    pat = re.compile(r"^(\S+ \S+) \| \S+ cam=top status=(\S+) total=Rp([\d.]+) n=(\d+)\s*(.*)$")
    return [{"waktu": m[1].replace(" ", "T"), "status": m[2], "nominal": int(m[3].replace(".", ""))}
            for m in (pat.match(x.strip()) for x in lines) if m]


def _pengosongan_lokal() -> list[dict]:
    try:
        rows = json.loads(PENGOSONGAN_FILE.read_text(encoding="utf-8"))
        return rows if isinstance(rows, list) else []
    except (OSError, ValueError):
        return []


def ambil() -> dict:
    """Isi kotak, riwayat infak, dan riwayat pengosongan dari server.py."""
    try:
        d = _get("/dashboard.json")
    except (requests.RequestException, ValueError):
        return {"terhubung": False}
    try:
        donasi = _get("/donasi/history")
    except (requests.RequestException, ValueError):
        donasi = _donasi_lokal()
    try:
        pengosongan = _get("/pengosongan")
    except (requests.RequestException, ValueError):
        pengosongan = _pengosongan_lokal()
    don = pd.DataFrame(donasi, columns=["waktu", "status", "nominal"])
    if not don.empty:
        don["waktu"] = pd.to_datetime(don["waktu"])
        don = don[don["status"].isin(DIHITUNG)].sort_values("waktu").reset_index(drop=True)
    reset = None
    try:
        reset = datetime.fromisoformat(str((d.get("admin") or {}).get("reset_terakhir")))
    except ValueError:
        pass
    dikeluarkan = sum(int(p["dihitung"] if p.get("dihitung") is not None else p.get("tercatat") or 0) for p in pengosongan)
    return {"terhubung": True, "isi": int(d.get("terkumpul", 0)), "dikeluarkan": dikeluarkan, "donasi": don,
            "sejak": reset, "waktu": datetime.now()}


def baca_pengeluaran() -> pd.DataFrame:
    try:
        rows = awan.baca_json(PENGELUARAN_FILE)
    except (OSError, ValueError):
        rows = []
    df = pd.DataFrame(rows, columns=bukti.KOLOM)
    df["tanggal"] = pd.to_datetime(df["tanggal"], errors="coerce").dt.date
    for k in ("id", "peruntukan", "kategori", "bukti_jenis", "alasan"):
        df[k] = df[k].fillna("").astype(str)
    df["bukti_privat"] = df["bukti_privat"].fillna(False).astype(bool)
    df["nominal"] = pd.to_numeric(df["nominal"], errors="coerce").fillna(0).astype(int)
    df = df[df["nominal"] > 0]
    return df.sort_values("tanggal", ascending=False, na_position="last").reset_index(drop=True)


# ---------------------------------------------------------------- tampilan
def format_rp(n) -> str:
    return f"Rp{int(n or 0):,}".replace(",", ".")


def tgl_pendek(d) -> str:
    if d is None or pd.isna(d):
        return "-"
    return f"{d.day} {BULAN[d.month - 1][:3]}"


def judul(teks: str, lead: str = ""):
    st.markdown(f'<h2 class="jd">{teks}</h2>' + (f'<p class="lead">{lead}</p>' if lead else ""), unsafe_allow_html=True)


def kepala(data: dict):
    kanan = (f'Laporan infak untuk jemaah, diperbarui <b>{data["waktu"]:%H.%M}</b>' if data["terhubung"]
             else "Laporan infak untuk jemaah")
    st.markdown(f'<div class="kepala"><div class="logo"><img src="{G["ikon"]}" alt="">{html.escape(NAMA_KOTAK)}</div>'
                f'<div class="live">{kanan}</div></div>', unsafe_allow_html=True)


def hero(data: dict, keluar: int):
    don = data["donasi"]
    hari_ini = don[don["waktu"].dt.date == date.today()] if not don.empty else don
    kali = len(hari_ini)
    total = data["isi"] + data["dikeluarkan"]
    saldo = total - keluar
    sejak = f" sejak {data['sejak'].day} {BULAN[data['sejak'].month - 1][:3]} {data['sejak'].year}" if data["sejak"] else ""
    angka = ("−" if saldo < 0 else "") + format_rp(abs(saldo)).replace("Rp", "")
    st.markdown(
        f'<div class="hero"><p class="ey">Saldo kas infak saat ini</p>'
        f'<div class="saldo num{" minus" if saldo < 0 else ""}{gaya.kelas_panjang(angka)}"><small>Rp</small>{angka}</div>'
        f'<div class="ledger"><div>Total infak terkumpul{sejak}<b class="num">{format_rp(total)}</b></div>'
        f'<div>Sudah digunakan<b class="num">{format_rp(keluar)}</b></div>'
        f'<div>Infak hari ini<b class="num">{format_rp(hari_ini["nominal"].sum() if kali else 0)}</b>'
        f'<span>{f"dari {kali} kali infak" if kali else "belum ada yang masuk"}</span></div></div>'
        f'<p class="terima">Terima kasih atas infak Bapak dan Ibu. Setiap uang yang masuk dan keluar dicatat di halaman ini.</p>'
        f'</div>', unsafe_allow_html=True)


def hero_putus():
    st.markdown('<div class="hero putus"><p class="ey">Laporan sedang tidak bisa dimuat</p>'
                '<p style="margin-top:.5rem">Kotak amal sedang tidak terhubung. Coba buka halaman ini lagi beberapa saat '
                'lagi. Laporan pengeluaran di bawah tetap bisa dilihat.</p></div>', unsafe_allow_html=True)


def bukti_html(r) -> str:
    """Bukti satu pengeluaran untuk jemaah: foto yang bisa dibuka, atau keterangan kenapa tidak ada."""
    st_ = bukti.status(r)
    if st_ == "ada":
        uri = bukti.data_uri(r.id)
        return (f'<details class="bukti"><summary>Lihat bukti: {html.escape(r.bukti_jenis.lower())}</summary>'
                f'<img src="{uri}" alt="Bukti {html.escape(r.peruntukan)}" loading="lazy"></details>')
    if st_ == "privat":
        return f'<div class="bukti-ket">{html.escape(r.bukti_jenis)} disimpan pengurus</div>'
    if st_ == "alasan":
        return f'<div class="bukti-ket">Tanpa bukti: {html.escape(r.alasan)}</div>'
    return '<div class="bukti-ket belum">Bukti belum diunggah pengurus</div>'


def tabel_kas(df: pd.DataFrame) -> str:
    baris = "".join(f'<tr><td class="tg">{tgl_pendek(r.tanggal)}</td><td>{html.escape(r.peruntukan)}'
                    f'<div class="kt">{html.escape(r.kategori or "Tanpa kategori")}</div>{bukti_html(r)}</td>'
                    f'<td class="rp num">{format_rp(r.nominal).replace("Rp", "")}</td></tr>' for r in df.itertuples())
    return f'<table class="tb"><tr><th>Tanggal</th><th>Peruntukan</th><th class="rp">Rupiah</th></tr>{baris}</table>'


def alokasi_html(df: pd.DataFrame, total: int) -> str:
    keluar = int(df["nominal"].sum()) if not df.empty else 0
    per = df.groupby("kategori")["nominal"].sum().sort_values(ascending=False) if not df.empty else pd.Series(dtype=int)
    seg = [(k or "Tanpa kategori", int(v), WARNA_KATEGORI[i % len(WARNA_KATEGORI)]) for i, (k, v) in enumerate(per.items())]
    sisa = max(total - keluar, 0)
    if sisa:
        seg.append(("Belum digunakan (saldo kas)", sisa, WARNA_BELUM))
    if not seg:
        return '<div class="alok"><div class="pj">Pembagian per kategori</div><p class="sub">Belum ada infak maupun pengeluaran.</p></div>'
    batang = "".join(f'<i style="flex:{v};background:{c}" title="{html.escape(k)}"></i>' for k, v, c in seg)
    legenda = "".join(f'<li><span class="sq" style="background:{c}"></span><span>{html.escape(k)}</span>'
                      f'<span class="num">{format_rp(v)}</span></li>' for k, v, c in seg)
    rasio = keluar / total if total else 0
    persen = "Kurang dari 1%" if 0 < rasio < .005 else f"{rasio:.0%}"
    return (f'<div class="alok"><div class="pj">Pembagian per kategori</div>'
            f'<div class="big num">{format_rp(keluar)} <span>dari {format_rp(total)}</span></div>'
            f'<p class="sub">{persen} dari total infak sudah digunakan untuk keperluan masjid.</p>'
            f'<div class="batang">{batang}</div><ul class="lg">{legenda}</ul></div>')


def _gaya_grafik(chart):
    return (chart.properties(height=280, background="transparent").configure_view(strokeWidth=0)
            .configure_axis(grid=False, labelColor=TEKS_PUDAR, titleColor=TEKS_PUDAR, domainColor="#C5D6CC",
                            labelFont="DM Sans", titleFont="DM Sans", labelFontSize=12))


def grafik_infak(don: pd.DataFrame, jenis: str):
    if jenis == "Per bulan":
        if don.empty:
            df = pd.DataFrame({"label": [], "nominal": []})
        else:
            g = don.groupby([don["waktu"].dt.year, don["waktu"].dt.month])["nominal"].sum().tail(12)
            df = pd.DataFrame({"label": [f"{BULAN[m - 1][:3]} {str(y)[2:]}" for y, m in g.index], "nominal": g.values})
    else:
        n = 7 if jenis.startswith("7") else 30
        awal = date.today() - timedelta(days=n - 1)
        hari = [awal + timedelta(days=i) for i in range(n)]
        per = don.groupby(don["waktu"].dt.date)["nominal"].sum() if not don.empty else pd.Series(dtype=float)
        label = [f"{HARI[h.weekday()][:3]} {h.day}" if n == 7 else f"{h.day}/{h.month}" for h in hari]
        df = pd.DataFrame({"label": label, "nominal": [int(per.get(h, 0)) for h in hari]})
    st.altair_chart(gaya.grafik_batang_rupiah(df, "label", "Waktu"), width="stretch")


def infak_terbaru(don: pd.DataFrame, batas: int = 8) -> str:
    if don.empty:
        return '<p class="sub">Belum ada infak masuk.</p>'
    hari_ini = date.today()
    baris = []
    for r in don.tail(batas).iloc[::-1].itertuples():
        w = pd.Timestamp(r.waktu).to_pydatetime()
        selisih = (hari_ini - w.date()).days
        kapan = "" if selisih == 0 else (", kemarin" if selisih == 1 else f", {w.day} {BULAN[w.month - 1][:3]}")
        baris.append(f'<li><span class="ft">{w:%H.%M}</span><span>Infak {format_rp(r.nominal)}</span>'
                     f'<span class="fs">{JENIS.get(r.status, "")}{kapan}</span></li>')
    return f'<ul class="feed">{"".join(baris)}</ul>'


# ---------------------------------------------------------------- halaman
def halaman():
    @st.fragment(run_every=PERBARUI_S)
    def atas():
        data = ambil()
        kepala(data if data["terhubung"] else {"terhubung": False})
        if data["terhubung"]:
            hero(data, int(baca_pengeluaran()["nominal"].sum()))
        else:
            hero_putus()

    atas()

    judul("Ke mana infak digunakan", "Setiap pengeluaran kas dicatat pengurus masjid dan bisa dilihat siapa saja.")

    @st.fragment(run_every=30)
    def keuangan():
        kas = baca_pengeluaran()
        data = ambil()
        total = (data["isi"] + data["dikeluarkan"]) if data["terhubung"] else int(kas["nominal"].sum())
        with st.container(key="baris_keu"):
            kiri, kanan = st.columns([1.6, 1], gap="large")
        with kiri, st.container(key="buku"):
            st.markdown('<div class="pj">Buku kas pengeluaran</div>', unsafe_allow_html=True)
            if kas.empty:
                st.markdown('<p class="sub" style="margin-top:.5rem">Belum ada pengeluaran. Semua infak masih tersimpan '
                            'sebagai saldo kas.</p>', unsafe_allow_html=True)
            else:
                tampil = 8
                st.markdown(tabel_kas(kas.head(tampil)), unsafe_allow_html=True)
                if len(kas) > tampil:
                    with st.expander(f"Lihat semua pengeluaran ({len(kas)})"):
                        st.markdown(tabel_kas(kas.iloc[tampil:]), unsafe_allow_html=True)
        with kanan:
            st.markdown(alokasi_html(kas, total), unsafe_allow_html=True)

    keuangan()

    judul("Perkembangan infak")

    @st.fragment(run_every=PERBARUI_S)
    def perkembangan():
        data = ambil()
        don = data["donasi"] if data["terhubung"] else pd.DataFrame(columns=["waktu", "status", "nominal"])
        with st.container(key="baris_riwayat"):
            kiri, kanan = st.columns([1.6, 1], gap="large")
        with kiri:
            jenis = st.segmented_control("Rentang", ["7 hari terakhir", "30 hari terakhir", "Per bulan"],
                                         default="7 hari terakhir", key="rentang", label_visibility="collapsed") \
                or "7 hari terakhir"
            grafik_infak(don, jenis)
            st.markdown('<p class="cap">Jumlah infak yang masuk, termasuk koin. rb = ribu, jt = juta, M = miliar, T = triliun. Ketuk batang untuk melihat '
                        'angka lengkapnya.</p>', unsafe_allow_html=True)
        with kanan:
            st.markdown('<div class="sj">Infak terbaru</div>' + infak_terbaru(don), unsafe_allow_html=True)

    perkembangan()

    st.markdown(f'<div class="kaki"><div class="adegan" role="img" aria-label="Ilustrasi jemaah berjalan ke masjid dan beramal"></div>'
                f'<div class="fi"><b>Kotak Amal Cerdas</b><span class="garis"></span>{G["besokkamis"]}</div></div>',
                unsafe_allow_html=True)


halaman()
