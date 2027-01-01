"""Dashboard pengurus Kotak Amal Cerdas (SIC Batch 8 Stage 3).

Satu halaman untuk pengurus masjid, memenuhi guideline bagian G:
    - data sensor real-time : kemiringan, getaran, putaran dari MPU6050 (10 fitur lengkap di "Detail sensor")
    - hasil prediksi model  : status kotak Normal / Diguncang / Diangkat / Terguling + keyakinan
    - grafik historis       : gerakan 10 menit terakhir, infak 7 hari terakhir
    - tanpa MQTT            : data diambil lewat HTTP dari server.py
Ditambah: total infak dan saldo (sorotan utama), isi kotak amal, pengaturan alarm (on/off, hentikan
alarm), foto yang nominalnya ragu untuk dicek manual, pengeluaran / alokasi dana (tambah, ubah, hapus,
kategori sendiri, tidak boleh melebihi infak terkumpul), dan aktivitas terakhir.
Reset semua data dilakukan dari terminal: python scripts/reset_data.py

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
from datetime import date, datetime, timedelta
from pathlib import Path

import altair as alt
import pandas as pd
import requests
import streamlit as st

ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "hasil"
PENGELUARAN_FILE = OUT_DIR / "pengeluaran.json"
KATEGORI_FILE = OUT_DIR / "kategori.json"      # kategori tambahan buatan pengurus
RAGU_DIR = OUT_DIR / "ragu"                     # foto yang nominalnya ragu (ditulis server.py)

# ---------------------------------------------------------------- pengaturan
NAMA_KOTAK = "Kotak Amal Cerdas"           # ganti dengan nama masjid, mis. "Kotak Amal Masjid Al-Ikhlas"
SERVER_DEFAULT = "http://127.0.0.1:8000"   # bukan "localhost": di Windows itu dicoba lewat IPv6 dulu (±2 detik)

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

# Palet: zamrud malam (banner), hijau daun (aksi), mint pucat (latar), emas kubah (ilustrasi)
ZAMRUD = "#0E3B2E"
HIJAU_TUA = "#174D3B"
HIJAU = "#1F7A55"
LATAR = "#EEF5F0"
EMAS = "#C9A24A"
TEKS = "#10241B"
TEKS_PUDAR = "#52665C"
MERAH = "#B3412F"
KUNING = "#8F6410"
CLASS_COLORS = {"Normal": HIJAU, "Diguncang": "#C8901F", "Diangkat": "#C2602F", "Terguling": MERAH}
# Reem Kufi: Latin bergaya kufi (angka & judul). Readex Pro: teks. Keduanya dirancang bersama aksara Arab.
FONT_JUDUL = "'Reem Kufi', 'Segoe UI', sans-serif"
FONT_TEKS = "'Readex Pro', 'Segoe UI', system-ui, sans-serif"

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


# ---------------------------------------------------------------- gambar latar
def _data_uri(svg: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def _ilustrasi_masjid() -> str:
    """Ilustrasi masjid (gambar sendiri, SVG) untuk banner. Kubah, dua menara, jendela berlampu,
    pola bintang delapan, dan cahaya hangat di belakang kubah."""
    jendela = "".join(
        f'<path d="M{x},318 V272 a14,14 0 0 1 28,0 V318 Z" fill="#E9C873" opacity=".9"/>'
        for x in (772, 820, 964, 1012))
    def menara(x):
        return (f'<rect x="{x}" y="120" width="24" height="215" fill="#0A2A20"/>'
                f'<rect x="{x - 6}" y="170" width="36" height="9" rx="2" fill="#0A2A20"/>'
                f'<rect x="{x - 6}" y="235" width="36" height="9" rx="2" fill="#0A2A20"/>'
                f'<rect x="{x + 8}" y="190" width="8" height="18" rx="4" fill="#E9C873" opacity=".85"/>'
                f'<path d="M{x - 2},120 L{x + 12},78 L{x + 26},120 Z" fill="#0A2A20"/>'
                f'<line x1="{x + 12}" y1="78" x2="{x + 12}" y2="62" stroke="{EMAS}" stroke-width="2"/>'
                f'<circle cx="{x + 12}" cy="57" r="5" fill="{EMAS}"/><circle cx="{x + 14.5}" cy="55.5" r="4.2" fill="#123F31"/>')
    def kubah_kecil(cx, y, w):
        return (f'<path d="M{cx - w / 2},{y} C{cx - w / 2},{y - w * .55} {cx - w * .12},{y - w * .62} {cx},{y - w * .82} '
                f'C{cx + w * .12},{y - w * .62} {cx + w / 2},{y - w * .55} {cx + w / 2},{y} Z" fill="#0C3125"/>')
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 340" preserveAspectRatio="xMaxYMax slice">
<defs>
 <linearGradient id="langit" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{ZAMRUD}"/><stop offset="1" stop-color="#1A5A44"/></linearGradient>
 <radialGradient id="cahaya" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#F3D88E" stop-opacity=".45"/><stop offset="1" stop-color="#F3D88E" stop-opacity="0"/></radialGradient>
 <pattern id="bintang" width="56" height="56" patternUnits="userSpaceOnUse">
  <g fill="none" stroke="{EMAS}" stroke-width="1" opacity=".22">
   <rect x="16" y="16" width="24" height="24"/><rect x="16" y="16" width="24" height="24" transform="rotate(45 28 28)"/>
   <path d="M0,28 H8 M48,28 H56 M28,0 V8 M28,48 V56"/></g></pattern>
 <linearGradient id="pudar" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity=".9"/><stop offset=".55" stop-color="#fff" stop-opacity=".35"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
 <mask id="m"><rect width="1200" height="340" fill="url(#pudar)"/></mask>
</defs>
<rect width="1200" height="340" fill="url(#langit)"/>
<rect width="1200" height="340" fill="url(#bintang)" mask="url(#m)"/>
<circle cx="892" cy="170" r="210" fill="url(#cahaya)"/>
<path d="M0,300 C220,270 420,292 640,276 S1000,282 1200,268 V340 H0 Z" fill="#164C3A" opacity=".7"/>
{kubah_kecil(700, 236, 96)}<rect x="650" y="236" width="100" height="99" fill="#0C3125"/>
{kubah_kecil(1084, 236, 96)}<rect x="1034" y="236" width="100" height="99" fill="#0C3125"/>
<rect x="742" y="214" width="300" height="121" fill="#0E3A2C"/>
<rect x="796" y="186" width="192" height="30" fill="#0C3125"/>
<path d="M786,188 C786,120 850,104 892,58 C934,104 998,120 998,188 Z" fill="#0F3F30"/>
<path d="M812,188 C812,140 858,122 892,86" fill="none" stroke="{EMAS}" stroke-opacity=".35" stroke-width="2"/>
<line x1="892" y1="58" x2="892" y2="34" stroke="{EMAS}" stroke-width="2.5"/>
<circle cx="892" cy="27" r="8" fill="{EMAS}"/><circle cx="895.5" cy="25" r="6.8" fill="{ZAMRUD}"/>
{jendela}
<path d="M872,335 V268 a20,20 0 0 1 40,0 V335 Z" fill="#E9C873"/>
{menara(612)}{menara(1150)}
<rect y="332" width="1200" height="8" fill="#08241B"/>
</svg>"""
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


@st.cache_data
def latar_halaman() -> str:
    """Latar seluruh halaman: pola girih bintang delapan yang samar + siluet deretan kubah dan menara
    di bawah layar (tidak ikut ter-scroll)."""
    # ubin 96x96: bintang delapan di tengah, garis jalinan ke tepi, bintang kecil di sudut
    pola = f"""<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96" viewBox="0 0 96 96">
<g fill="none" stroke="{HIJAU}" stroke-width="1.1" opacity=".10">
 <rect x="30" y="30" width="36" height="36"/><rect x="30" y="30" width="36" height="36" transform="rotate(45 48 48)"/>
 <circle cx="48" cy="48" r="8"/>
 <path d="M48,22.5 L48,0 M48,73.5 L48,96 M22.5,48 L0,48 M73.5,48 L96,48"/>
 <path d="M30,30 L18,18 M66,30 L78,18 M30,66 L18,78 M66,66 L78,78"/>
 <path d="M0,10 L10,0 M86,0 L96,10 M0,86 L10,96 M96,86 L86,96"/>
 <rect x="-7" y="-7" width="14" height="14" transform="rotate(45 0 0)"/><rect x="89" y="-7" width="14" height="14" transform="rotate(45 96 0)"/>
 <rect x="-7" y="89" width="14" height="14" transform="rotate(45 0 96)"/><rect x="89" y="89" width="14" height="14" transform="rotate(45 96 96)"/>
</g></svg>"""

    def kubah(cx, base, w, h):
        return (f'<path d="M{cx - w / 2},{base} C{cx - w / 2},{base - h * .62} {cx - w * .14},{base - h * .74} {cx},{base - h} '
                f'C{cx + w * .14},{base - h * .74} {cx + w / 2},{base - h * .62} {cx + w / 2},{base} Z"/>'
                f'<rect x="{cx - 1.2}" y="{base - h - 14}" width="2.4" height="14"/>'
                f'<circle cx="{cx}" cy="{base - h - 18}" r="4"/>')

    def menara(x, top, w=16):
        return (f'<rect x="{x}" y="{top}" width="{w}" height="{240 - top}"/>'
                f'<rect x="{x - 4}" y="{top + 30}" width="{w + 8}" height="6" rx="2"/>'
                f'<path d="M{x - 1},{top} L{x + w / 2},{top - 30} L{x + w + 1},{top} Z"/>'
                f'<rect x="{x + w / 2 - 1}" y="{top - 44}" width="2" height="14"/>')

    # tiga masjid di kejauhan (lebih pucat) dan dua di depan, di kanvas lebar 1600x240
    jauh = (kubah(260, 200, 120, 90) + '<rect x="190" y="200" width="140" height="40"/>' + menara(176, 120, 12) + menara(336, 120, 12)
            + kubah(820, 196, 150, 110) + '<rect x="730" y="196" width="180" height="44"/>' + menara(712, 96, 13) + menara(918, 96, 13)
            + kubah(1380, 202, 110, 84) + '<rect x="1316" y="202" width="128" height="38"/>' + menara(1452, 126, 12))
    dekat = (kubah(520, 210, 170, 120) + kubah(445, 214, 70, 50) + kubah(595, 214, 70, 50)
             + '<rect x="400" y="210" width="240" height="30"/>' + menara(384, 88) + menara(640, 88)
             + kubah(1110, 212, 140, 104) + '<rect x="1030" y="212" width="160" height="28"/>' + menara(1012, 110) + menara(1194, 110))
    siluet = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 240" preserveAspectRatio="xMidYMax meet">
<g fill="#D3E6DA">{jauh}</g><g fill="#C3DCCC">{dekat}</g>
<path d="M0,226 C300,214 520,232 800,222 S1300,214 1600,224 V240 H0 Z" fill="#C3DCCC"/></svg>"""
    return (f"url('{_data_uri(siluet)}') center bottom / 100% auto no-repeat fixed, "
            f"url('{_data_uri(pola)}') repeat, {LATAR}")


@st.cache_data
def latar_banner() -> str:
    """Foto sendiri di assets/masjid.jpg (opsional) dengan lapisan hijau; kalau tidak ada, ilustrasi SVG."""
    foto = ROOT / "assets" / "masjid.jpg"
    if foto.is_file():
        data = base64.b64encode(foto.read_bytes()).decode()
        return (f"linear-gradient(90deg, rgba(14,59,46,.94) 0%, rgba(14,59,46,.78) 45%, rgba(14,59,46,.25) 100%), "
                f"url('data:image/jpeg;base64,{data}') center/cover no-repeat")
    return (f"linear-gradient(90deg, {ZAMRUD} 0%, {ZAMRUD} 34%, rgba(14,59,46,.55) 52%, rgba(14,59,46,0) 70%), "
            f"url('{_ilustrasi_masjid()}') right bottom/auto 100% no-repeat, {ZAMRUD}")


pasang_css(f"""
<style>
  @import url('https://fonts.googleapis.com/css2?family=Reem+Kufi:wght@400;500;600;700&family=Readex+Pro:wght@300;400;500;600&display=swap');
  .stApp {{ background: {latar_halaman()}; }}
  header[data-testid="stHeader"], [data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"],
  [data-testid="collapsedControl"] {{ display: none !important; }}
  .stApp p, .stApp li, .stApp label, .stApp button, .stApp input, .stApp td, .stApp th,
  .stApp h1, .stApp h2, .stApp h3, .stApp h4,
  [data-testid="stMetricLabel"], [data-testid="stMarkdownContainer"] {{ font-family: {FONT_TEKS} !important; }}
  .block-container {{ padding-top: 1.6rem; padding-bottom: 9rem; max-width: 1200px; }}
  h3 {{ font-family: {FONT_JUDUL} !important; color: {HIJAU_TUA}; font-weight: 600 !important;
        font-size: 1.25rem !important; padding-top: .1rem !important; }}
  [data-stale="true"] {{ opacity: 1 !important; transition: none !important; }}   /* jangan pudar tiap refresh */

  /* sorotan utama: uang terkumpul */
  .hero {{ border-radius: 20px; padding: 1.5rem 2rem 1.6rem; color: #fff; min-height: 230px;
           display: flex; flex-direction: column; justify-content: space-between; }}
  .hero .nama {{ font-family: {FONT_JUDUL}; font-size: 1.15rem; color: #EBDDB4; letter-spacing: .01em; }}
  .hero .tgl {{ color: #B9D4C6; font-size: .85rem; }}
  .hero .label {{ color: #CFE3D7; font-size: 1rem; margin-top: 1.3rem; }}
  .hero .total {{ font-family: {FONT_JUDUL}; font-weight: 600; font-size: 4.6rem; line-height: 1; margin: .1rem 0 .45rem; }}
  .hero .total small {{ font-size: .5em; font-weight: 500; margin-right: .12em; color: #EBDDB4; }}
  .hero .ket {{ color: #CFE3D7; font-size: .92rem; }}
  .hero .ket b {{ color: #fff; font-weight: 500; }}
  .hero .cek {{ color: #F3D88E; }}
  @media (max-width: 760px) {{ .hero .total {{ font-size: 3rem; }} .hero {{ padding: 1.2rem; }} }}

  /* kartu pendukung */
  .kartu {{ background: rgba(255,255,255,.72); border: 1px solid rgba(31,122,85,.18); border-radius: 16px;
            padding: 1rem 1.2rem; margin-bottom: .6rem; }}
  .kartu .k {{ color: {TEKS_PUDAR}; font-size: .85rem; }}
  .kartu .v {{ font-family: {FONT_JUDUL}; font-weight: 600; font-size: 1.9rem; line-height: 1.1; margin: .1rem 0 .2rem; }}
  .kartu .s {{ color: {TEKS_PUDAR}; font-size: .84rem; line-height: 1.45; }}
  .titik {{ display: inline-block; width: .6em; height: .6em; border-radius: 50%; margin-right: .4em;
            vertical-align: .15em; }}
  .bacaan {{ display: flex; gap: 1.3rem; margin-top: .7rem; padding-top: .6rem; border-top: 1px solid rgba(31,122,85,.15); }}
  .bacaan .n {{ font-size: 1rem; font-weight: 500; color: {TEKS}; font-variant-numeric: tabular-nums; }}
  .bacaan .l {{ font-size: .74rem; color: {TEKS_PUDAR}; }}
  .isi {{ display: flex; gap: 1rem; align-items: center; }}
  .tabung {{ width: 44px; height: 92px; border: 2px solid {HIJAU_TUA}; border-radius: 8px; position: relative;
             overflow: hidden; background: #fff; flex: none; }}
  .tabung::before {{ content: ""; position: absolute; top: 7px; left: 11px; right: 11px; height: 3px;
                     border-radius: 2px; background: {HIJAU_TUA}; z-index: 1; }}
  .tabung > div {{ position: absolute; left: 0; right: 0; bottom: 0; }}
  .kategori {{ list-style: none; padding: 0; margin: .8rem 0 0; border-top: 1px solid rgba(31,122,85,.15); }}
  .kategori li {{ padding: .45rem 0 0; }}
  .kategori .nm {{ display: flex; justify-content: space-between; font-size: .84rem; color: {TEKS}; }}
  .kategori .nm span:last-child {{ font-variant-numeric: tabular-nums; color: {TEKS_PUDAR}; }}
  .kategori .bar {{ height: 5px; background: rgba(31,122,85,.12); border-radius: 3px; margin-top: .25rem; }}
  .kategori .bar > div {{ height: 100%; background: {HIJAU}; border-radius: 3px; }}
  .kategori .rinci {{ display: flex; justify-content: space-between; gap: .8rem; font-size: .78rem;
                      color: {TEKS_PUDAR}; padding: .2rem 0 0 .7rem; line-height: 1.35; }}
  .kategori .rinci span:first-child {{ overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
  .kategori .rinci span:last-child {{ flex: none; font-variant-numeric: tabular-nums; }}
  .kategori .rinci.lain {{ font-style: italic; }}
  .kategori li + li {{ margin-top: .35rem; }}
  .kosong-ragu {{ color: {TEKS_PUDAR}; font-size: .9rem; padding: .9rem 1.1rem; border-radius: 12px;
                  border: 1px dashed rgba(31,122,85,.3); background: rgba(255,255,255,.5); }}
  .hero .minus, .hero .total.minus {{ color: #F3B4A8; }}
  .judul-kartu {{ font-family: {FONT_JUDUL}; font-weight: 600; font-size: 1.05rem; color: {HIJAU_TUA}; }}

  .umpan {{ list-style: none; padding: 0; margin: .2rem 0 0; }}
  .umpan li {{ display: grid; grid-template-columns: 3rem 12px 1fr; gap: .55rem; align-items: baseline;
               padding: .5rem 0; border-bottom: 1px solid rgba(31,122,85,.14); }}
  .umpan li:last-child {{ border-bottom: none; }}
  .umpan .w {{ color: {TEKS_PUDAR}; font-size: .84rem; font-variant-numeric: tabular-nums; }}
  .umpan .d {{ width: 9px; height: 9px; border-radius: 50%; display: inline-block; }}
  .umpan .t {{ color: {TEKS}; font-size: .9rem; line-height: 1.35; }}
  .umpan .t span {{ color: {TEKS_PUDAR}; font-size: .8rem; }}

  div[data-testid="stMetricValue"] {{ font-family: {FONT_JUDUL} !important; font-weight: 600; color: {HIJAU_TUA}; }}
</style>
""")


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
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)                                # tulis-lalu-ganti: file tidak setengah jadi kalau terputus


def baca_kategori_tambahan() -> list[str]:
    try:
        data = json.loads(KATEGORI_FILE.read_text(encoding="utf-8"))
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
    try:
        rows = json.loads(PENGELUARAN_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        rows = []
    df = pd.DataFrame(rows, columns=["tanggal", "peruntukan", "kategori", "nominal"])
    df["tanggal"] = pd.to_datetime(df["tanggal"], errors="coerce").dt.date
    df["peruntukan"] = df["peruntukan"].fillna("").astype(str)
    df["kategori"] = df["kategori"].fillna("").astype(str)
    df["nominal"] = pd.to_numeric(df["nominal"], errors="coerce").fillna(0).astype(int)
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
            rows.append({"tanggal": pd.Timestamp(r.tanggal).date().isoformat(), "peruntukan": peruntukan,
                         "kategori": kategori, "nominal": int(r.nominal)})
    if salah:
        return salah
    total = sum(r["nominal"] for r in rows)
    if batas is not None and total > batas and total > total_lama:
        return [pesan_melebihi(total, batas)]
    _tulis_json(PENGELUARAN_FILE, rows)
    return []


def pesan_melebihi(total: int, batas: int) -> str:
    if batas <= 0:
        return "Belum ada infak terkumpul, jadi pengeluaran belum bisa dicatat."
    return (f"Total pengeluaran {format_rp(total)} melebihi infak terkumpul {format_rp(batas)} "
            f"(lebih {format_rp(total - batas)}). Kurangi nominal atau hapus pengeluaran lain.")


# ---------------------------------------------------------------- data dari server.py
def _get(server: str, path: str):
    r = requests.get(f"{server}{path}", timeout=1.5)
    r.raise_for_status()
    return r.json()


def _post(server: str, path: str) -> dict:
    r = requests.post(f"{server}{path}", timeout=3)
    r.raise_for_status()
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
    if money and money.get("foto"):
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
        "model_aktif": d.get("mpu_enabled", True),
    }

def infak_terkumpul() -> int:
    """Total infak dari server.py; kalau server mati, dari hasil/total.json yang ditulis server."""
    try:
        return int(_get(server_url(), "/admin/state").get("terkumpul", 0))
    except (requests.RequestException, ValueError, TypeError):
        pass
    try:
        return int(json.loads((OUT_DIR / "total.json").read_text(encoding="utf-8")).get("terkumpul", 0))
    except (OSError, ValueError, TypeError):
        return 0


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
        r = requests.post(f"{server_url()}/admin/ragu/cek", params={"nama": nama, "nominal": int(nominal)}, timeout=3)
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
    return int(st.session_state.get("refresh", 1))


# ---------------------------------------------------------------- bagian halaman
def kemiringan(r) -> float:
    n = (r["mean_x"] ** 2 + r["mean_y"] ** 2 + r["mean_z"] ** 2) ** 0.5
    return 0.0 if not n else math.degrees(math.acos(max(-1.0, min(1.0, r["mean_z"] / n))))


def _grafik_batang(df: pd.DataFrame, x: str, judul_x: str):
    urut = list(df[x])
    return alt.Chart(df).mark_bar(color=HIJAU, cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
        x=alt.X(f"{x}:N", sort=urut, title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y("nominal:Q", title=None, axis=alt.Axis(format="~s")),
        tooltip=[alt.Tooltip(f"{x}:N", title=judul_x), alt.Tooltip("nominal:Q", title="Rupiah", format=",")],
    ).properties(height=270, background="transparent").configure_view(strokeWidth=0).configure_axis(
        grid=False, labelColor=TEKS_PUDAR, domainColor="#C5D6CC", labelFont="Readex Pro")


def umpan_aktivitas(snap: dict, batas: int = 8) -> list[dict]:
    """Satu umpan: infak masuk, kejadian mencurigakan, aksi pengurus. Terbaru di atas."""
    item = []
    don = snap["donasi"]
    # foto ragu yang sudah dicek pengurus tidak lagi ditampilkan sebagai "belum terbaca"
    dicek = {w.replace(microsecond=0) for w in (ke_waktu(r.get("waktu")) for r in snap.get("ragu", []) if r.get("dicek")) if w}
    for r in (don.tail(30).itertuples() if not don.empty else []):
        if r.status == "ragu" and pd.Timestamp(r.waktu).to_pydatetime().replace(microsecond=0) in dicek:
            continue
        if r.status == "ok":
            item.append({"waktu": r.waktu, "warna": HIJAU, "teks": f"Infak masuk {format_rp(r.nominal)}", "sub": ""})
        elif r.status == "koin":
            item.append({"waktu": r.waktu, "warna": HIJAU, "teks": f"Infak masuk {format_rp(r.nominal)}", "sub": "koin"})
        elif r.status == "manual":
            item.append({"waktu": r.waktu, "warna": HIJAU, "teks": f"Infak masuk {format_rp(r.nominal)}",
                         "sub": "nominal dicek manual"})
        elif r.status == "ragu":
            item.append({"waktu": r.waktu, "warna": KUNING, "teks": "Infak masuk, nominal belum terbaca",
                         "sub": "cek fotonya di panel atas"})
    for k in daftar_kejadian(snap["mpu"], snap.get("log", [])).itertuples():
        if k.kejadian == "Aksi pengurus":
            item.append({"waktu": k.waktu, "warna": TEKS_PUDAR, "teks": k.keterangan, "sub": ""})
        else:
            label = k.kejadian.replace("Kotak ", "")
            item.append({"waktu": k.waktu, "warna": CLASS_COLORS.get(label.capitalize(), MERAH),
                         "teks": k.kejadian, "sub": k.keterangan})
    item.sort(key=lambda x: pd.Timestamp(x["waktu"]), reverse=True)
    return item[:batas]


def hero_uang(snap: dict, ragu: int = 0):
    """Sorotan utama: sisa saldo infak (total infak dikurangi pengeluaran), di atas ilustrasi masjid.
    Baris kecil: total infak terkumpul, yang sudah dialokasikan, dan infak hari ini. ragu = foto belum dicek."""
    don = snap["donasi"]
    ok = don[don["status"].isin(DIHITUNG)] if not don.empty else don
    hari_ini = ok[ok["waktu"].dt.date == date.today()] if not ok.empty else ok
    reset = ke_waktu(snap["admin"].get("reset_terakhir"))
    sejak = f" sejak {reset.day} {BULAN[reset.month - 1]} {reset.year}" if reset else ""
    jumlah = int(hari_ini["nominal"].sum()) if not hari_ini.empty else 0
    cek = (f' <span class="cek">{ragu} infak belum terbaca, cek fotonya di bawah.</span>' if ragu else "")
    terkumpul = int(snap["terkumpul"])
    keluar = int(baca_pengeluaran()["nominal"].sum())
    saldo = terkumpul - keluar
    angka = ("-" if saldo < 0 else "") + format_rp(abs(saldo)).replace("Rp", "")
    alokasi = (f', sudah dialokasikan <b>{format_rp(keluar)}</b>.' if keluar
               else ', belum ada yang dialokasikan.')
    st.markdown(
        f'<div class="hero" style="background:{latar_banner()}">'
        f'<div><div class="nama">{html.escape(NAMA_KOTAK)}</div><div class="tgl">{tanggal_id(date.today())}</div></div>'
        f'<div><div class="label">Sisa saldo infak</div>'
        f'<div class="total{" minus" if saldo < 0 else ""}"><small>Rp</small>{angka}</div>'
        f'<div class="ket">Total infak terkumpul{sejak} <b>{format_rp(terkumpul)}</b>{alokasi}<br>'
        f'Hari ini <b>{format_rp(jumlah)}</b> dari {len(hari_ini)} kali infak.{cek}</div></div></div>',
        unsafe_allow_html=True)


def kartu_status(snap: dict):
    admin, mpu = snap["admin"], snap["mpu"]
    umur = (datetime.now() - mpu["waktu"].iloc[-1].to_pydatetime()).total_seconds() if not mpu.empty else None
    if mpu.empty or umur > STALE_S:
        warna, judul = "#9AABA2", "Menunggu data sensor"
        s = ("Server belum menerima data dari kotak. Cek WiFi dan alamat server di secrets.h."
             if umur is None else f"Data terakhir {umur:.0f} detik lalu. Cek WiFi kotak.")
    else:
        alarm = hitung_alarm(mpu, admin.get("stop_terakhir"))
        last = mpu.iloc[-1]
        if alarm != "Normal":
            warna, judul = MERAH, f"Kotak {alarm.lower()}"
            s = ("Alarm sedang off, buzzer tidak berbunyi." if admin.get("buzzer_mati")
                 else f"Buzzer berbunyi ({BUZZER_PATTERN[alarm]}).") + f" Keyakinan model {last['confidence']:.0%}."
        else:
            warna, judul = HIJAU, "Aman"
            s = f"Model membaca {last['label']}, keyakinan {last['confidence']:.0%}."
    bacaan = ""
    if not mpu.empty:
        r = mpu.iloc[-1]
        getar = max(r["std_x"], r["std_y"], r["std_z"]) if "std_x" in r else float("nan")
        bacaan = (f'<div class="bacaan"><div><div class="n">{kemiringan(r):.0f}°</div><div class="l">kemiringan</div></div>'
                  f'<div><div class="n">{getar:.3f} g</div><div class="l">getaran</div></div>'
                  f'<div><div class="n">{r["gyro_max"]:.0f}°/s</div><div class="l">putaran</div></div>'
                  f'<div><div class="n">{"baru saja" if umur < 2 else f"{umur:.0f} dtk"}</div>'
                  f'<div class="l">data terakhir</div></div></div>')
    st.markdown(f'<div class="kartu"><div class="k">Status kotak</div>'
                f'<div class="v" style="color:{warna}"><span class="titik" style="background:{warna}"></span>{judul}</div>'
                f'<div class="s">{s}</div>{bacaan}</div>', unsafe_allow_html=True)


def _tabung_isi(nama: str, isi: int | None) -> str:
    if isi is None:
        tabung, v, ket = "", "–", "belum diukur sensor jarak"
    else:
        warna = MERAH if isi >= 90 else (EMAS if isi >= 70 else HIJAU)
        tabung = f'<div style="height:{isi}%;background:{warna}"></div>'
        v = f"{isi}%"
        ket = "penuh, segera kosongkan" if isi >= 90 else ("hampir penuh" if isi >= 70 else "masih lega")
    return (f'<div class="isi" style="flex:1 1 150px"><div class="tabung">{tabung}</div><div>'
            f'<div class="k">{nama}</div><div class="v" style="color:{HIJAU_TUA}">{v}</div>'
            f'<div class="s">{ket}</div></div></div>')


def kartu_isi(snap: dict):
    st.markdown('<div class="kartu"><div style="display:flex;flex-wrap:wrap;gap:1rem">'
                f'{_tabung_isi("Isi uang kertas", snap.get("isi_brankas"))}{_tabung_isi("Isi koin", snap.get("isi_koin"))}'
                '</div></div>', unsafe_allow_html=True)


def ringkasan_kategori(df: pd.DataFrame, per_kategori: int = 3) -> str:
    """Per kategori: total, batang perbandingan, lalu peruntukan terbaru beserta nominalnya."""
    df = df[df["nominal"] > 0]
    if df.empty:
        return ""
    per = df.groupby("kategori")["nominal"].sum().sort_values(ascending=False)
    puncak = per.max()
    blok = []
    for k, v in per.items():
        isi = df[df["kategori"] == k]               # sudah terurut dari tanggal terbaru
        rinci = "".join(f'<div class="rinci"><span>{html.escape(r.peruntukan)}</span>'
                        f'<span>{format_rp(r.nominal)}</span></div>'
                        for r in isi.head(per_kategori).itertuples())
        sisa = len(isi) - per_kategori
        if sisa > 0:
            rinci += f'<div class="rinci lain">dan {sisa} pengeluaran lain</div>'
        blok.append(f'<li><div class="nm"><span>{html.escape(k or "Tanpa kategori")}</span>'
                    f'<span>{format_rp(v)}</span></div>'
                    f'<div class="bar"><div style="width:{v / puncak * 100:.0f}%"></div></div>{rinci}</li>')
    return f'<ul class="kategori">{"".join(blok)}</ul>'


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


@st.fragment
def bagian_pengeluaran():
    """Tabel pengeluaran yang bisa ditambah, diubah, dan dihapus, plus ringkasan per kategori.
    Total pengeluaran tidak boleh melebihi infak terkumpul."""
    tersimpan = baca_pengeluaran()
    terkumpul = infak_terkumpul()
    total_lama = int(tersimpan["nominal"].sum())
    versi = st.session_state.get("versi_pengeluaran", 0)
    kiri, kanan = st.columns([1.75, 1], gap="large")
    with kiri:
        st.markdown("### Pengeluaran & alokasi dana")
        if terkumpul <= 0 and tersimpan.empty:
            st.info("Belum ada infak terkumpul, jadi pengeluaran belum bisa dicatat. "
                    "Tabel bisa diisi setelah ada infak masuk.", icon=":material/info:")
        else:
            st.caption("Klik sel untuk mengubah. Tambah baris di bawah tabel, atau centang baris lalu tekan ikon "
                       "tempat sampah untuk menghapus. Perubahan baru tercatat setelah disimpan.")
        hasil = st.data_editor(
            tersimpan, key=f"editor_pengeluaran_{versi}", hide_index=True, width="stretch",
            num_rows="fixed" if terkumpul <= 0 and tersimpan.empty else "dynamic",
            column_order=["tanggal", "peruntukan", "kategori", "nominal"],
            column_config={
                "tanggal": st.column_config.DateColumn("Tanggal", format="DD/MM/YYYY", default=date.today(),
                                                       width=105),
                "peruntukan": st.column_config.TextColumn("Peruntukan", max_chars=80, width="large"),
                "kategori": st.column_config.SelectboxColumn("Kategori", options=daftar_kategori(tersimpan),
                                                             width=200),
                "nominal": st.column_config.NumberColumn("Nominal (Rp)", min_value=0, step=1000,
                                                         format="localized", width=120),
            })
        berubah = _baris(hasil) != _baris(tersimpan)
        total = total_baru(hasil)
        melebihi = total > terkumpul and total > total_lama
        if melebihi:
            st.error(pesan_melebihi(total, terkumpul), icon=":material/block:")
        a, b, c = st.columns([1, 1.45, 0.85], vertical_alignment="center")
        if a.button("Simpan perubahan", type="primary", disabled=not berubah or melebihi, width="stretch"):
            salah = simpan_pengeluaran(hasil, terkumpul, total_lama)
            if salah:
                st.error(" ".join(salah))
                st.toast("Pengeluaran tidak tersimpan.", icon=":material/error:")
            else:
                st.session_state["versi_pengeluaran"] = versi + 1
                st.toast("Pengeluaran tersimpan.")
                st.rerun(scope="fragment")
        if melebihi:
            b.caption("Tidak bisa disimpan: melebihi infak terkumpul.")
        else:
            b.caption("Ada perubahan yang belum disimpan." if berubah else "Semua perubahan sudah tersimpan.")
        with c.popover("Kelola kategori", width="stretch"):
            kelola_kategori(berubah, set(tersimpan["kategori"]))
    with kanan:
        st.markdown("### Ringkasan")
        hari_ini = date.today()
        bulan_ini = [pd.notna(d) and d.year == hari_ini.year and d.month == hari_ini.month for d in tersimpan["tanggal"]]
        bulan = tersimpan.loc[pd.Series(bulan_ini, index=tersimpan.index, dtype=bool)]
        sisa = terkumpul - total_lama
        st.markdown(f'<div class="kartu"><div class="k">Total dialokasikan</div>'
                    f'<div class="v" style="color:{HIJAU_TUA}">{format_rp(total_lama)}</div>'
                    f'<div class="s">{len(tersimpan)} catatan pengeluaran. Bulan {BULAN[hari_ini.month - 1]}: '
                    f'{format_rp(bulan["nominal"].sum())}.<br>Masih bisa dialokasikan '
                    f'<b>{format_rp(max(sisa, 0))}</b> dari infak {format_rp(terkumpul)}.</div>'
                    f'{ringkasan_kategori(tersimpan)}</div>',
                    unsafe_allow_html=True)


def _foto_ragu(r: dict) -> str:
    lokal = RAGU_DIR / f"{r['nama']}.jpg"
    return str(lokal) if lokal.is_file() else f"{server_url()}/ragu/foto?nama={r['nama']}"


@st.fragment(run_every=10)
def bagian_ragu():
    """Isi panel "Cek infak yang belum terbaca": foto yang nominalnya tidak yakin terbaca model.
    Pengurus melihat fotonya lalu mengisi nominal asli."""
    semua = ambil_ragu()
    belum = [r for r in semua if not r.get("dicek")]
    sudah = [r for r in semua if r.get("dicek")]
    ket, pilih = st.columns([2.4, 1], vertical_alignment="center")
    ket.caption("Nominal di foto ini belum yakin terbaca, jadi belum masuk total infak. Lihat fotonya, "
                "isi nominal yang benar, lalu simpan. Isi 0 kalau ternyata bukan uang.")
    tab = pilih.segmented_control("Tampilkan", ["Belum dicek", "Sudah dicek"], default="Belum dicek",
                                  key="tab_ragu", label_visibility="collapsed") or "Belum dicek"
    if tab == "Sudah dicek":
        if not sudah:
            st.caption("Belum ada foto yang dicek.")
            return
        tabel = pd.DataFrame([{
            "foto": f"{ke_waktu(r['waktu']):%d/%m %H.%M}" if ke_waktu(r.get("waktu")) else "-",
            "hasil cek": format_rp(r["nominal_cek"]) if r.get("nominal_cek") else "Bukan uang",
            "dicek pada": f"{ke_waktu(r['dicek_pada']):%d/%m %H.%M}" if ke_waktu(r.get("dicek_pada")) else "-",
        } for r in sudah])
        st.dataframe(tabel, hide_index=True, width="stretch")
        return
    if not belum:
        st.markdown('<div class="kosong-ragu">Semua infak sudah terbaca. Tidak ada foto yang perlu dicek.</div>',
                    unsafe_allow_html=True)
        return
    tampil, per_baris = belum[:6], 3
    for mulai in range(0, len(tampil), per_baris):
        kolom = st.columns(per_baris, gap="medium")
        for r, kol in zip(tampil[mulai:mulai + per_baris], kolom):
            with kol.container(border=True):
                st.image(_foto_ragu(r), width="stretch")
                w = ke_waktu(r.get("waktu"))
                tebak = ", ".join(f"{it['kelas']} {it['confidence']:.0%}" for it in r.get("items", [])) or "tidak ada"
                st.caption(f"{tanggal_id(w.date()) + ', ' + f'{w:%H.%M}' if w else ''}<br>"
                           f"Tebakan model: {tebak}", unsafe_allow_html=True)
                with st.form(f"cek_{r['nama']}", border=False):
                    nominal = st.number_input("Nominal hasil cek (Rp)", min_value=0, max_value=100_000_000,
                                              step=1000, value=int(r.get("tebakan") or 0), key=f"nom_{r['nama']}")
                    if st.form_submit_button("Simpan hasil cek", type="primary", width="stretch"):
                        salah = cek_ragu(r["nama"], nominal)
                        if salah:
                            st.error(salah)
                        else:
                            st.toast(f"Tersimpan. {format_rp(nominal)} ditambahkan ke total infak." if nominal
                                     else "Tersimpan sebagai bukan uang.")
                            st.rerun()
    if len(belum) > len(tampil):
        st.caption(f"Masih ada {len(belum) - len(tampil)} foto lain. Foto berikutnya muncul setelah yang di atas dicek.")


def halaman_utama():
    @st.fragment(run_every=tick())
    def bagian_uang():
        snap = ambil(bagian="beranda")
        if snap["terhubung"]:
            hero_uang(snap, sum(1 for r in ambil_ragu() if not r.get("dicek")))
            return
        st.markdown(f'<div class="hero" style="background:{latar_banner()}">'
                    f'<div><div class="nama">{html.escape(NAMA_KOTAK)}</div>'
                    f'<div class="tgl">{tanggal_id(date.today())}</div></div>'
                    f'<div><div class="label">Server tidak terhubung</div>'
                    f'<div class="ket">Jalankan server.py, lalu halaman ini tersambung sendiri. '
                    f'Alamat server bisa diubah di "Pengaturan dashboard" di bawah. '
                    f'({html.escape(str(snap["error"])[:90])})</div></div></div>', unsafe_allow_html=True)

    @st.fragment(run_every=tick())
    def bagian_status():
        snap = ambil(bagian="status")
        if snap["terhubung"]:
            kartu_status(snap)

    @st.fragment(run_every=tick())
    def bagian_isi():
        snap = ambil(bagian="status")
        if snap["terhubung"]:
            kartu_isi(snap)

    @st.fragment
    def pengaturan_alarm():
        snap = ambil(bagian="status")
        mati = not snap["terhubung"]
        admin = snap.get("admin", {}) if not mati else {}
        with st.container(border=True):
            st.markdown('<div class="judul-kartu">Pengaturan Alarm</div>', unsafe_allow_html=True)
            nyala = not admin.get("buzzer_mati")
            baru = st.toggle("On" if nyala else "Off", value=nyala, disabled=mati, key=f"alarm_{nyala}",
                             help="Off saat kotak akan dipindah atau dibersihkan. Kejadian tetap dicatat.")
            if baru != nyala and aksi("buzzer_mati", on=not baru):
                st.rerun()
            if not nyala:
                sejak = ke_waktu(admin.get("buzzer_mati_sejak"))
                st.caption(f"Off{' sejak ' + f'{sejak:%H.%M}' if sejak else ''}: buzzer tidak berbunyi, "
                           f"kejadian tetap dicatat. Kembalikan ke On setelah selesai.")
            if st.button("Hentikan alarm", type="primary", disabled=mati, width="stretch",
                         help="Buzzer berhenti sekarang. Berbunyi lagi kalau kotak masih digerakkan."):
                if aksi("stop"):
                    st.toast("Perintah terkirim. Buzzer berhenti dalam sekitar 1 detik.")

    bagian_uang()
    st.write("")
    a, b, c = st.columns([1.5, 1, 1.05], gap="medium")
    with a:
        bagian_status()
    with b:
        bagian_isi()
    with c:
        pengaturan_alarm()

    # judul panel sengaja tetap (tanpa angka): kalau judul berubah, panel yang sedang dibuka ikut tertutup.
    # Jumlah foto yang menunggu ditampilkan di banner atas.
    with st.expander("Cek infak yang belum terbaca", icon=":material/photo_library:"):
        bagian_ragu()

    st.write("")
    bagian_pengeluaran()

    @st.fragment(run_every=max(tick(), 3))
    def riwayat():
        snap = ambil(bagian="riwayat")
        if not snap["terhubung"]:
            return
        snap["ragu"] = ambil_ragu()
        mpu, don = snap["mpu"], snap["donasi"]
        st.write("")
        kiri, kanan = st.columns([1.75, 1], gap="large")
        with kiri:
            judul, pilih = st.columns([1, 1.3], vertical_alignment="center")
            judul.markdown("### Riwayat")
            jenis = pilih.segmented_control("Grafik", ["Gerakan 10 menit", "Infak 7 hari"], default="Gerakan 10 menit",
                                            key="jenis_grafik", label_visibility="collapsed") or "Gerakan 10 menit"
            if jenis == "Gerakan 10 menit":
                if mpu.empty:
                    st.caption("Belum ada data gerakan.")
                else:
                    view = mpu[mpu["waktu"] >= mpu["waktu"].iloc[-1] - pd.Timedelta(minutes=10)]
                    warna = alt.Color("label:N", title=None, scale=alt.Scale(
                        domain=CLASSES, range=[CLASS_COLORS[c] for c in CLASSES]), legend=alt.Legend(orient="top"))
                    garis = alt.Chart(view).mark_line(color="#9FBFAE", strokeWidth=1.4).encode(
                        x=alt.X("waktu:T", title=None, axis=alt.Axis(format="%H.%M")),
                        y=alt.Y("gyro_max:Q", title="putaran (°/s)"))
                    titik = alt.Chart(view).mark_circle(size=34, opacity=.95).encode(
                        x="waktu:T", y="gyro_max:Q", color=warna,
                        tooltip=[alt.Tooltip("waktu:T", format="%H.%M.%S", title="Waktu"),
                                 alt.Tooltip("label:N", title="Prediksi"),
                                 alt.Tooltip("confidence:Q", format=".0%", title="Keyakinan")])
                    st.altair_chart((garis + titik).properties(height=270, background="transparent")
                                    .configure_view(strokeWidth=0)
                                    .configure_axis(grid=False, labelColor=TEKS_PUDAR, titleColor=TEKS_PUDAR,
                                                    domainColor="#C5D6CC", labelFont="Readex Pro", titleFont="Readex Pro")
                                    .configure_legend(labelFont="Readex Pro", labelColor=TEKS_PUDAR),
                                    width="stretch")
            else:
                ok = don[don["status"].isin(DIHITUNG)] if not don.empty else don
                awal = date.today() - timedelta(days=6)
                hari = [awal + timedelta(days=i) for i in range(7)]
                per = ok.groupby(ok["waktu"].dt.date)["nominal"].sum() if not ok.empty else pd.Series(dtype=float)
                df = pd.DataFrame({"hari": [f"{HARI[h.weekday()][:3]} {h.day}" for h in hari],
                                   "nominal": [int(per.get(h, 0)) for h in hari]})
                st.altair_chart(_grafik_batang(df, "hari", "Hari"), width="stretch")
        with kanan:
            st.markdown("### Aktivitas terakhir")
            item = umpan_aktivitas(snap)
            if not item:
                st.caption("Belum ada aktivitas.")
            else:
                baris = "".join(
                    f'<li><span class="w">{pd.Timestamp(x["waktu"]):%H.%M}</span>'
                    f'<span class="d" style="background:{x["warna"]}"></span>'
                    f'<span class="t">{html.escape(x["teks"])}'
                    f'{"<br><span>" + html.escape(x["sub"]) + "</span>" if x["sub"] else ""}</span></li>'
                    for x in item)
                st.markdown(f'<ul class="umpan">{baris}</ul>', unsafe_allow_html=True)

    riwayat()

    @st.fragment(run_every=max(tick(), 3))
    def detail_sensor():
        snap = ambil(bagian="status")
        mpu = snap["mpu"] if snap["terhubung"] else pd.DataFrame()
        if mpu.empty:
            st.caption("Belum ada data.")
            return
        last = mpu.iloc[-1]
        st.dataframe(pd.DataFrame({"fitur": FEATURES,
                                   "nilai": [f"{last.get(k, float('nan')):.3f} {FEATURE_UNITS[k]}" for k in FEATURES]}),
                     hide_index=True, width="stretch")
        st.caption(f"Alarm menyala bila kelas bahaya dengan keyakinan ≥ {CONF_MIN:.0%} muncul "
                   f"{CONFIRM_COUNT} detik berturut-turut, sama dengan firmware.")

    @st.fragment(run_every=max(tick(), 5))
    def foto_terakhir():
        snap = ambil(bagian="status")
        if snap["terhubung"] and snap.get("foto"):
            st.image(snap["foto"])
            for it in (snap.get("money") or {}).get("items", []):
                st.caption(f"{it['kelas']}: {format_rp(it.get('nominal', 0))}, keyakinan {it['confidence']:.0%}")
        else:
            st.caption("Belum ada foto.")

    st.write("")
    x, y, z = st.columns(3)
    with x.expander("Detail sensor"):
        detail_sensor()
    with y.expander("Foto deteksi terakhir"):
        foto_terakhir()
    with z.expander("Pengaturan dashboard"):          # di luar fragment: perubahan memuat ulang seluruh halaman
        st.select_slider("Perbarui tiap (detik)", options=[1, 2, 3, 5, 10], value=1, key="refresh")
        st.text_input("Alamat server.py", SERVER_DEFAULT, key="server",
                      help="Isi dengan alamat yang ditampilkan server.py saat dijalankan.")
        #st.caption("Banner bisa memakai foto masjid sendiri: simpan sebagai assets/masjid.jpg lalu muat ulang halaman.")


halaman_utama()