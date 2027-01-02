"""Gaya bersama dashboard pengurus (dashboard.py) dan dashboard jemaah (dashboard_jamaah.py):
palet, gambar, dan CSS. Ubah di sini, kedua dashboard ikut berubah."""
import base64
import hashlib
from pathlib import Path

from .footer import svg_footer
from .hero import svg_hero
from .logo import ikon_kotak, logo_besokkamis

# Palet: zamrud (banner, tombol utama), hijau daun, mint pucat (latar), emas kubah (aksen)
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
WARNA_KATEGORI = ["#0E3B2E", "#1F7A55", "#4F9A77", "#8DBFA5", "#B9D8C6", "#6F8C7E", "#A3B8AD", "#D4E4DA"]
WARNA_BELUM = "#E7D9B4"
FONT_JUDUL = "'Lora', Georgia, serif"
FONT_TEKS = "'DM Sans', 'Segoe UI', system-ui, sans-serif"


def _uri(svg: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


def _file_statis(nama: str, svg: str) -> str:
    """Gambar besar (banner masjid, ilustrasi footer) disajikan sebagai file biasa dari folder static/ supaya
    browser cukup mengunduhnya sekali lalu menyimpannya. Kalau ditanam langsung di CSS (data URI), ±440 KB ikut
    terkirim ulang setiap kali tombol ditekan. Tampilan sama persis. Cadangan: data URI seperti sebelumnya."""
    try:
        import streamlit as st
        if not st.get_option("server.enableStaticServing"):
            return _uri(svg)
        data = svg.encode()
        STATIC_DIR.mkdir(exist_ok=True)
        f = STATIC_DIR / nama
        if not f.exists() or f.read_bytes() != data:
            f.write_bytes(data)
        return f"app/static/{nama}?v={hashlib.md5(data).hexdigest()[:10]}"
    except Exception:
        return _uri(svg)


def gambar() -> dict:
    """Semua gambar tetap (dibuat sekali): banner masjid malam, ilustrasi footer, pola girih, logo."""
    pola = f"""<svg xmlns="http://www.w3.org/2000/svg" width="120" height="120" viewBox="0 0 120 120">
<g fill="none" stroke="{HIJAU}" stroke-width="1.2" opacity=".13"><rect x="38" y="38" width="44" height="44"/>
<rect x="38" y="38" width="44" height="44" transform="rotate(45 60 60)"/>
<path d="M60,29 V0 M60,91 V120 M29,60 H0 M91,60 H120 M38,38 L22,22 M82,38 L98,22 M38,82 L22,98 M82,82 L98,98"/>
<rect x="-9" y="-9" width="18" height="18" transform="rotate(45 0 0)"/><rect x="111" y="-9" width="18" height="18" transform="rotate(45 120 0)"/>
<rect x="-9" y="111" width="18" height="18" transform="rotate(45 0 120)"/><rect x="111" y="111" width="18" height="18" transform="rotate(45 120 120)"/></g>
<g fill="{EMAS}" opacity=".22"><circle cx="60" cy="60" r="3.2"/><circle cx="0" cy="0" r="2.2"/><circle cx="120" cy="0" r="2.2"/>
<circle cx="0" cy="120" r="2.2"/><circle cx="120" cy="120" r="2.2"/></g></svg>"""
    pola_gelap = pola.replace(f'stroke="{HIJAU}"', 'stroke="#5FA383"').replace('opacity=".13"', 'opacity=".12"')
    return {"hero": _file_statis("hero.svg", svg_hero()), "footer": _file_statis("footer.svg", svg_footer()), "pola": _uri(pola),
            "pola_gelap": _uri(pola_gelap), "ikon": _uri(ikon_kotak()), "ikon_terang": _uri(ikon_kotak(warna="#F1E7CC", emas="#0E3B2E", gelap="#2F6B52")), "besokkamis": logo_besokkamis()}


def kotak_isi(pct: int | None, warna: str) -> str:
    """Ilustrasi kotak amal yang terisi sesuai persen (gambar <img> supaya aman di dalam markdown)."""
    tinggi = 104 * (pct or 0) / 100
    garis = "".join(f'<line x1="14" x2="24" y1="{144 - 104 * k / 4}" y2="{144 - 104 * k / 4}" stroke="{ZAMRUD}" '
                    f'stroke-width="2" opacity=".35"/>' for k in (1, 2, 3))
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 150"><defs><clipPath id="c"><path d="M14 40 H106 V144 H14 Z"/></clipPath></defs>'
           f'<path d="M14 40 H106 V144 H14 Z" fill="#fff" stroke="{ZAMRUD}" stroke-width="4"/>'
           f'<rect x="14" y="{144 - tinggi}" width="92" height="{tinggi}" fill="{warna}" clip-path="url(#c)"/>'
           f'<path d="M14 40 L30 18 H90 L106 40" fill="none" stroke="{ZAMRUD}" stroke-width="4" stroke-linejoin="round"/>'
           f'<rect x="44" y="27" width="32" height="6" rx="3" fill="{EMAS}"/>{garis}</svg>')
    return f'<img class="ilus-isi" src="{_uri(svg)}" alt="">'


def kotak_miring(deg: float, warna: str) -> str:
    """Kotak kecil yang ikut miring sesuai kemiringan terbaca sensor."""
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-40 -40 80 80"><circle r="36" fill="none" stroke="rgba(14,59,46,.18)" stroke-dasharray="3 4"/>'
           f'<line x1="-38" y1="0" x2="38" y2="0" stroke="rgba(14,59,46,.18)"/>'
           f'<g transform="rotate({max(-90, min(90, deg)):.0f})"><rect x="-17" y="-12" width="34" height="28" fill="{warna}"/>'
           f'<path d="M-17 -12 L-11 -20 H11 L17 -12" fill="none" stroke="{warna}" stroke-width="2.5"/>'
           f'<rect x="-6" y="-17.5" width="12" height="2.4" fill="{EMAS}"/></g></svg>')
    return f'<img class="ilus-miring" src="{_uri(svg)}" alt="">'


def bintang8(warna: str = EMAS) -> str:
    """Bintang segi delapan (dua persegi bertumpuk), ornamen kecil untuk judul."""
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-12 -12 24 24"><g fill="{warna}">'
           f'<rect x="-7.5" y="-7.5" width="15" height="15"/><rect x="-7.5" y="-7.5" width="15" height="15" transform="rotate(45)"/></g>'
           f'</svg>')
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def css(G: dict) -> str:
    """CSS seluruh halaman. G = hasil gambar()."""
    return f"""
<style>
  @import url('https://fonts.googleapis.com/css2?family=DM+Sans:opsz,wght@9..40,400;9..40,500;9..40,600;9..40,700&family=Lora:wght@400;500;600&display=swap');
  :root {{ --zamrud: {ZAMRUD}; --hijau-tua: {HIJAU_TUA}; --hijau: {HIJAU}; --teks: {TEKS}; --pudar: {TEKS_PUDAR};
           --emas: {EMAS}; --garis: rgba(14,59,46,.14); --tepi: clamp(1rem, 4vw, 2.5rem); }}
  .stApp {{ background: url('{G["pola"]}') repeat, {LATAR}; }}
  [data-testid="stMain"], .stApp {{ overflow-x: hidden; }}
  header[data-testid="stHeader"], [data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"],
  [data-testid="collapsedControl"], [data-testid="stToolbar"], [data-testid="stDecoration"] {{ display: none !important; }}
  .stApp, .stApp p, .stApp li, .stApp label, .stApp button, .stApp input, .stApp textarea, .stApp td, .stApp th,
  [data-testid="stMarkdownContainer"], [data-testid="stCaptionContainer"] {{ font-family: {FONT_TEKS} !important; }}
  /* lebar isi: laptop ±1240 px, monitor PC melebar mengikuti layar (1920 -> ±1730 px, 2560 -> ±2240 px) */
  .block-container {{ padding: .4rem var(--tepi) 0 !important; max-width: clamp(1240px, 90vw, 2240px); }}
  [data-stale="true"] {{ opacity: 1 !important; transition: none !important; }}   /* jangan pudar tiap refresh */
  .num {{ font-variant-numeric: tabular-nums; }}
  [data-testid="stCaptionContainer"] {{ color: var(--pudar); }}

  /* kepala halaman */
  .kepala {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: .4rem 1.5rem;
             padding: .7rem 0 .9rem; border-bottom: 1px solid var(--garis); }}
  .logo {{ display: flex; align-items: center; gap: .7rem; font-family: {FONT_JUDUL}; font-size: 1.3rem; font-weight: 600;
           color: var(--zamrud); }}
  .logo img {{ width: 34px; height: 34px; }}
  .live {{ font-size: .9rem; color: var(--pudar); }}
  .live b {{ color: var(--hijau); font-weight: 600; }} .live b.putus {{ color: {MERAH}; }}

  /* banner saldo */
  .hero {{ margin-top: 1.4rem; border-radius: 20px; color: #fff; padding: clamp(1.4rem, 4vw, 2.6rem) clamp(1.3rem, 4vw, 2.9rem);
           min-height: clamp(300px, 21vw, 400px); display: flex; flex-direction: column; justify-content: center;
           background: linear-gradient(90deg, {ZAMRUD} 0%, {ZAMRUD} 40%, rgba(14,59,46,.55) 58%, rgba(14,59,46,0) 75%),
                       url('{G["hero"]}') right bottom / auto 100% no-repeat, {ZAMRUD}; }}
  .hero .ey {{ color: #BFD6C9; font-size: .98rem; margin: 0; }}
  .hero .saldo {{ font-family: {FONT_JUDUL}; font-weight: 500; font-size: clamp(2.6rem, 7.5vw, 5.6rem); line-height: 1.05;
                  margin: .25rem 0 0; letter-spacing: -.02em; overflow-wrap: anywhere; }}
  .hero .saldo small {{ font-size: .4em; color: #E2C57E; vertical-align: 1em; margin-right: .3rem; letter-spacing: 0; }}
  .hero .saldo.minus {{ color: #F3B4A8; }}
  .hero .saldo.panjang {{ font-size: clamp(2rem, 5.6vw, 4.4rem); }}
  .hero .saldo.sangat-panjang {{ font-size: clamp(1.6rem, 4.6vw, 3.6rem); }}
  .hero .ledger b, .alok .big {{ overflow-wrap: anywhere; }}
  .hero .ledger {{ display: flex; flex-wrap: wrap; gap: 1rem clamp(1.4rem, 4vw, 3rem); margin-top: 1.6rem; padding-top: 1.1rem;
                   border-top: 1px solid rgba(226,197,126,.3); max-width: 620px; font-size: .88rem; color: #BFD6C9; }}
  .hero .ledger b {{ display: block; font-family: {FONT_JUDUL}; font-weight: 500; font-size: 1.45rem; color: #fff; margin-top: .1rem; }}
  .hero .ledger span {{ display: block; font-size: .8rem; color: #9FBDAE; }}
  .hero.putus .ey {{ color: #F3D88E; }} .hero.putus p {{ max-width: 52ch; color: #CFE3D7; }}
  @media (max-width: 1200px) and (min-width: 901px) {{
    .hero .ledger {{ max-width: 50%; }}
    .hero {{ background: linear-gradient(90deg, {ZAMRUD} 0%, {ZAMRUD} 44%, rgba(14,59,46,.6) 60%, rgba(14,59,46,0) 78%),
                         url('{G["hero"]}') right bottom / auto 100% no-repeat, {ZAMRUD}; }}
  }}
  /* HP dan tablet tegak: tulisan di atas, gambar masjid punya ruang sendiri di bawah (tidak tertimpa) */
  @media (max-width: 900px) {{
    .hero {{ --gb: clamp(170px, 44vw, 300px); min-height: 0; justify-content: flex-start; padding-bottom: var(--gb);
             background: linear-gradient(180deg, {ZAMRUD} 0%, {ZAMRUD} calc(100% - var(--gb)), rgba(14,59,46,0) calc(100% - var(--gb) * .45)),
                         url('{G["hero"]}') 74% bottom / auto var(--gb) no-repeat, {ZAMRUD}; }}
  }}

  /* halaman login pengurus (dashboard.py halaman_masuk): satu panel, kiri banner masjid, kanan formulir.
     Di HP dan tablet tegak banner pindah ke atas formulir. Tidak ada yang saling menumpuk. */
  .st-key-masuk_panel {{ max-width: 1060px; width: 100%; margin: clamp(1.2rem, 3vw, 2.2rem) auto 0; background: #fff;
                         border: 1px solid var(--garis); border-radius: 22px; overflow: hidden;
                         box-shadow: 0 18px 40px -28px rgba(14,59,46,.5); }}
  .st-key-masuk_panel [data-testid="stHorizontalBlock"] {{ gap: 0 !important; align-items: stretch; flex-wrap: nowrap; }}
  .st-key-masuk_panel [data-testid="stColumn"] {{ display: flex; flex-direction: column; }}
  .st-key-masuk_sisi {{ flex: 1; gap: 0; min-height: 100%; }}
  .st-key-masuk_panel [data-testid="stColumn"] > [data-testid="stVerticalBlock"],
  .st-key-masuk_panel [data-testid="stColumn"] > [data-testid="stVerticalBlock"] > [data-testid="stLayoutWrapper"] {{ flex: 1 1 auto; }}
  .masuk-sisi {{ --gb: clamp(190px, 46%, 300px); height: 100%; min-height: 460px; box-sizing: border-box; color: #fff;
                 padding: clamp(1.5rem, 3.4vw, 2.6rem) clamp(1.4rem, 3.4vw, 2.6rem) var(--gb);
                 background: linear-gradient(180deg, {ZAMRUD} 0%, {ZAMRUD} calc(100% - var(--gb)),
                             rgba(14,59,46,0) calc(100% - var(--gb) * .45)),
                             url('{G["hero"]}') 78% bottom / auto var(--gb) no-repeat, {ZAMRUD}; }}
  .masuk-sisi .ey {{ color: #BFD6C9; font-size: .98rem; margin: 0; }}
  .masuk-judul {{ font-family: {FONT_JUDUL}; font-weight: 500; color: #fff; font-size: clamp(1.8rem, 3.2vw, 2.6rem);
                  line-height: 1.12; margin: .35rem 0 .7rem; max-width: 15ch; }}
  .masuk-sisi p:not(.ey) {{ color: #CFE3D7; max-width: 40ch; margin: 0; }}
  .st-key-kotak_masuk {{ flex: 1; justify-content: center; padding: clamp(1.5rem, 4vw, 3rem) clamp(1.3rem, 4vw, 3.2rem); }}
  .st-key-kotak_masuk > div {{ width: 100%; max-width: 380px; margin: 0 auto; }}
  [data-testid="stLayoutWrapper"]:has(> .st-key-kotak_masuk), [data-testid="stLayoutWrapper"]:has(> .st-key-masuk_sisi) {{ flex: 1 1 auto; }}   /* formulir di tengah tinggi panel */
  .masuk-h {{ font-family: {FONT_JUDUL}; font-weight: 600; color: {TEKS}; font-size: clamp(1.6rem, 2.6vw, 2rem); line-height: 1.15; }}
  .masuk-kepala .masuk-ket {{ margin: .35rem 0 1rem; }}
  .st-key-kotak_masuk [data-testid="stForm"] {{ border: 0; padding: 0; }}
  .st-key-kotak_masuk button[kind="primaryFormSubmit"] {{ min-height: 2.9rem; }}
  @media (max-width: 900px) {{
    .st-key-masuk_panel [data-testid="stHorizontalBlock"] {{ flex-direction: column; }}
    .st-key-masuk_panel [data-testid="stColumn"] {{ width: 100% !important; flex: 1 1 auto !important; min-width: 0; }}
    .masuk-sisi {{ --gb: clamp(150px, 38vw, 230px); min-height: 0; }}
    .masuk-judul {{ max-width: 20ch; }}
    .st-key-kotak_masuk {{ padding-top: 1.9rem; padding-bottom: 2rem; }}
  }}
  /* Halaman login: latar gelap supaya perhatian ke kotak login, kotak besar tepat di tengah layar.
     Ilustrasi footer tidak dipakai di sini, hanya baris nama di bawah. */
  .stApp:has(.st-key-hal_masuk) {{ background: url('{G["pola_gelap"]}') repeat, #0A2A21; }}
  .st-key-hal_masuk {{ min-height: calc(100dvh - .4rem); gap: 0; }}
  .st-key-hal_masuk > [data-testid="stLayoutWrapper"]:has(> .st-key-masuk_panel) {{ margin-block: auto; padding: clamp(1.2rem, 4vh, 2.5rem) 0; }}
  .st-key-hal_masuk .kepala {{ border-bottom-color: rgba(235,221,180,.14); }}
  .st-key-hal_masuk .logo {{ color: #F1E7CC; }}
  .st-key-hal_masuk .live {{ color: #A9C5B6; }}
  .st-key-hal_masuk .st-key-masuk_panel {{ max-width: 1180px; margin: 0 auto; border: 0; border-radius: 26px;
                                           box-shadow: 0 40px 90px -30px rgba(0,0,0,.75), 0 0 0 1px rgba(235,221,180,.08); }}
  .st-key-hal_masuk .masuk-sisi {{ min-height: clamp(480px, 62vh, 620px); --gb: clamp(210px, 48%, 340px); }}
  .st-key-hal_masuk .masuk-judul {{ font-size: clamp(2rem, 3.6vw, 3rem); }}
  .st-key-hal_masuk .st-key-kotak_masuk > div {{ max-width: 420px; }}
  .st-key-hal_masuk .masuk-h {{ font-size: clamp(1.9rem, 3vw, 2.4rem); }}
  .st-key-hal_masuk .kaki {{ margin-top: 0; }}
  .st-key-hal_masuk .kaki .adegan {{ display: none; }}
  .st-key-hal_masuk .kaki .fi {{ background: transparent; border-top: 1px solid rgba(235,221,180,.12); padding: .9rem var(--tepi) 1.1rem; }}
  @media (max-width: 900px) {{
    .st-key-hal_masuk .masuk-sisi {{ min-height: 0; --gb: clamp(150px, 40vw, 240px); }}
  }}
  @media (max-width: 600px) {{   /* HP: banner diringkas supaya tombol Masuk terlihat tanpa menggulir */
    .st-key-hal_masuk .masuk-sisi {{ --gb: 118px; padding-top: 1.2rem; }}
    .st-key-hal_masuk .masuk-judul {{ font-size: 1.6rem; margin-bottom: .4rem; }}
    .st-key-hal_masuk .masuk-h {{ font-size: 1.6rem; }}
    .st-key-hal_masuk .st-key-kotak_masuk {{ padding-top: 1.3rem; padding-bottom: 1.5rem; }}
    .st-key-hal_masuk > [data-testid="stLayoutWrapper"]:has(> .st-key-masuk_panel) {{ padding: .9rem 0; }}
  }}
  .masuk-galat {{ color: {MERAH}; font-size: .92rem; margin: .5rem 0 0; }}
  .masuk-ket {{ color: var(--pudar); font-size: .92rem; margin: 0 0 .4rem; }}


  /* judul bagian */
  .jd {{ font-family: {FONT_JUDUL} !important; font-weight: 600 !important; font-size: clamp(1.55rem, 3.4vw, 1.95rem) !important;
         color: var(--zamrud) !important; margin: clamp(2rem, 6vw, 3.6rem) 0 .2rem !important; padding: 0 !important; line-height: 1.2 !important; }}
  .lead {{ color: var(--pudar); margin: 0 0 .6rem; max-width: 66ch; }}
  .st-key-kepala_keamanan, .st-key-kepala_keuangan {{ gap: 0; }}

  /* panel putih */
  [class*="st-key-panel"] {{ background: #fff; border: 1px solid var(--garis); border-radius: 16px;
                              padding: clamp(1rem, 2.4vw, 1.4rem) clamp(1rem, 2.6vw, 1.5rem); height: 100%; }}
  .pj {{ font-family: {FONT_JUDUL}; font-size: 1.2rem; font-weight: 600; color: var(--zamrud); margin: 0; }}
  .sub {{ color: var(--pudar); font-size: .86rem; margin: .1rem 0 0; }}

  /* status keamanan */
  .status {{ display: grid; grid-template-columns: auto 1fr; gap: clamp(1rem, 3vw, 1.7rem); align-items: center;
             border-radius: 18px; padding: clamp(1.1rem, 3vw, 1.6rem) clamp(1.1rem, 3vw, 1.9rem); border: 1.5px solid; }}
  .status.aman {{ background: #E3F1E8; border-color: #9CCBB0; }} .status.aman .big {{ color: var(--hijau); }}
  .status.bahaya {{ background: #F8E7E2; border-color: #E2AB9C; }} .status.bahaya .big {{ color: {MERAH}; }}
  .status.tunggu {{ background: #EEF2EF; border-color: #CAD5CF; }} .status.tunggu .big {{ color: var(--pudar); }}
  .status .big {{ font-family: {FONT_JUDUL}; font-size: clamp(1.9rem, 5vw, 2.9rem); font-weight: 600; line-height: 1.05; }}
  .status .kal {{ font-size: 1.05rem; color: var(--hijau-tua); margin-top: .35rem; max-width: 56ch; }}
  .ilus-miring {{ width: clamp(64px, 12vw, 92px); display: block; }}
  .conf {{ display: flex; flex-wrap: wrap; align-items: center; gap: .4rem .8rem; margin-top: .8rem; font-size: .9rem; color: var(--hijau-tua); }}
  .conf .t {{ width: min(220px, 50vw); height: 6px; background: rgba(31,122,85,.18); border-radius: 3px; }}
  .conf .t i {{ display: block; height: 100%; border-radius: 3px; }}
  @media (max-width: 480px) {{ .status {{ grid-template-columns: 1fr; }} }}

  .sens {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .9rem 1.1rem; margin-top: .9rem; }}
  .sens b {{ display: block; font-family: {FONT_JUDUL}; font-size: clamp(1.4rem, 3vw, 1.75rem); font-weight: 500; color: var(--teks); }}
  .sens span {{ font-size: .85rem; color: var(--pudar); }}
  .isi-baris {{ display: flex; flex-wrap: wrap; gap: .4rem 1rem; margin-top: .6rem; }}
  .isi {{ display: flex; gap: .7rem; align-items: center; flex: 1 1 150px; }}
  .ilus-isi {{ width: 70px; height: auto; flex: none; }}
  .isi .p {{ font-family: {FONT_JUDUL}; font-size: 1.9rem; font-weight: 600; color: var(--teks); line-height: 1; }}
  .isi .s {{ font-weight: 600; font-size: .86rem; margin-top: .25rem; white-space: nowrap; }}
  .tercatat {{ margin-top: .9rem; padding-top: .8rem; border-top: 1px solid var(--garis); font-size: .88rem; color: var(--pudar); }}
  .tercatat b {{ color: var(--teks); font-weight: 600; }}

  /* kotak "infak belum terbaca" */
  .st-key-kotak_ragu {{ background: url('{G["pola_gelap"]}') repeat, {HIJAU_TUA}; border-radius: 18px;
                        padding: clamp(1.1rem, 3vw, 1.6rem) clamp(1.1rem, 3vw, 1.8rem); margin-top: 1.1rem; color: #fff; }}
  .st-key-kotak_ragu h3 {{ font-family: {FONT_JUDUL} !important; font-weight: 500 !important; font-size: clamp(1.25rem, 3vw, 1.55rem) !important;
                           color: #fff !important; margin: 0 !important; padding: 0 !important; }}
  .st-key-kotak_ragu h3 em {{ font-style: normal; color: #E2C57E; }}
  .st-key-kotak_ragu p, .st-key-kotak_ragu [data-testid="stCaptionContainer"], .st-key-kotak_ragu label {{ color: #CFE3D7 !important; }}
  .st-key-kotak_ragu [data-testid="stImage"] img {{ border-radius: 10px; border: 2px solid rgba(226,197,126,.55); }}
  .st-key-kotak_ragu [class*="st-key-kartu_ragu"] {{ background: rgba(255,255,255,.06); border: 1px solid rgba(226,197,126,.3);
                                                     border-radius: 14px; padding: .8rem; }}
  .st-key-kotak_ragu button[kind="primary"], .st-key-kotak_ragu button[kind="primaryFormSubmit"] {{
      background: #E2C57E !important; border-color: #E2C57E !important; color: {ZAMRUD} !important; }}
  .st-key-kotak_ragu button[kind="secondary"] {{ background: transparent !important; color: #E2C57E !important;
                                                border-color: rgba(226,197,126,.6) !important; }}
  .st-key-kotak_ragu input {{ color: {TEKS} !important; }}

  /* tombol */
  .stApp button[kind="primary"], .stApp button[kind="primaryFormSubmit"] {{ background: {ZAMRUD}; border-color: {ZAMRUD};
      border-radius: 10px; font-weight: 600; }}
  .stApp button[kind="primary"]:hover, .stApp button[kind="primaryFormSubmit"]:hover {{ background: {HIJAU_TUA}; border-color: {HIJAU_TUA}; }}
  .stApp button[kind="secondary"], .stApp [data-testid="stDownloadButton"] button, .stApp [data-testid="stPopover"] button {{
      border-radius: 10px; font-weight: 600; color: {HIJAU_TUA}; border-color: rgba(14,59,46,.25); background: #fff; }}
  .st-key-btn_kosongkan {{ margin-top: .9rem; }}
  .st-key-btn_kosongkan button {{ background: #F3F8F5 !important; border: 1px solid #D3E3DA !important; min-height: 2.6rem; }}
  .st-key-btn_kosongkan button:hover {{ background: #E8F2EC !important; border-color: {HIJAU} !important; }}
  .st-key-btn_kosongkan button p, .st-key-btn_kosongkan button span {{ color: {HIJAU_TUA} !important; }}
  .st-key-konfirmasi_kosong button {{ background: {MERAH} !important; border-color: {MERAH} !important; color: #fff !important; }}
  .st-key-konfirmasi_kosong button:disabled {{ background: #E3C6BF !important; border-color: #E3C6BF !important; }}
  .kode {{ display: inline-block; font-weight: 700; letter-spacing: .12em; background: #F4ECD6; color: {ZAMRUD};
           border: 1px dashed {EMAS}; border-radius: 8px; padding: .15rem .6rem; font-variant-numeric: tabular-nums; }}
  .peringatan {{ background: #FBEFEC; border-left: 3px solid {MERAH}; border-radius: 8px; padding: .7rem .9rem;
                 color: #6E2A1E; font-size: .92rem; margin-bottom: .6rem; }}

  /* keuangan */
  .st-key-buku {{ background: #fff; border-radius: 6px 6px 16px 16px; border-top: 4px solid {ZAMRUD};
                  box-shadow: 0 0 0 1px rgba(14,59,46,.1); padding: clamp(.9rem, 2.4vw, 1.3rem); }}
  .alok .big {{ font-family: {FONT_JUDUL}; font-size: clamp(1.7rem, 4vw, 2.25rem); font-weight: 500; color: var(--teks); }}
  .alok .big span {{ font-family: {FONT_TEKS}; font-size: .95rem; color: var(--pudar); }}
  .batang {{ display: flex; height: 16px; border-radius: 4px; overflow: hidden; gap: 2px; margin: 1rem 0 1.1rem; background: #F2F6F3; }}
  .batang i {{ display: block; min-width: 3px; }}
  ul.lg {{ list-style: none; padding: 0; margin: 0; }}
  ul.lg li {{ display: grid; grid-template-columns: 14px minmax(0, 1fr) auto; gap: .6rem; align-items: center; padding: .5rem 0;
              font-size: .92rem; border-top: 1px solid rgba(14,59,46,.08); margin: 0; }}
  ul.lg li span:nth-child(2) {{ overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
  .sq {{ width: 10px; height: 10px; border-radius: 2px; }}
  .lg .terbaru {{ grid-column: 2 / span 2; font-size: .8rem; color: var(--pudar); margin-top: -.3rem; white-space: nowrap;
                  overflow: hidden; text-overflow: ellipsis; }}

  /* riwayat */
  .leg {{ display: flex; flex-wrap: wrap; gap: .4rem 1.1rem; font-size: .86rem; color: var(--pudar); margin: .2rem 0 .3rem; }}
  .leg i {{ display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: .4rem; vertical-align: -1px; }}
  .cap {{ font-size: .86rem; color: var(--pudar); margin: .2rem 0 0; max-width: 70ch; }}
  .sj {{ font-family: {FONT_JUDUL}; font-size: 1.2rem; font-weight: 600; color: var(--zamrud); margin: .2rem 0 .3rem; }}
  ul.feed {{ list-style: none; padding: 0; margin: 0; }}
  ul.feed li {{ display: grid; grid-template-columns: 3.3rem minmax(0, 1fr); column-gap: .6rem; padding: .65rem 0; margin: 0;
                border-top: 1px solid rgba(14,59,46,.1); font-size: .92rem; }}
  ul.feed .ft {{ color: var(--pudar); grid-row: span 2; font-variant-numeric: tabular-nums; }}
  ul.feed .fs {{ grid-column: 2; font-size: .82rem; color: var(--pudar); }}
  ul.feed .bahaya {{ color: {MERAH}; font-weight: 600; }} ul.feed .emas {{ color: #8A6A22; font-weight: 600; }}

  /* detail teknis */
  table.ft2 {{ width: 100%; border-collapse: collapse; font-size: .9rem; margin-top: .6rem; }}
  table.ft2 td {{ padding: .35rem 0; border: none; border-top: 1px solid rgba(14,59,46,.08); }}
  table.ft2 td.num {{ text-align: right; font-family: {FONT_JUDUL}; }}
  [class*="st-key-panel"] [data-testid="stImage"] img {{ border-radius: 10px; }}

  /* baris berkolom: di tablet 3 kolom jadi 2 + 1, di HP semua bertumpuk */
  @media (max-width: 1080px) {{
    .st-key-baris3 [data-testid="stHorizontalBlock"], .st-key-baris_tek [data-testid="stHorizontalBlock"] {{ flex-wrap: wrap; }}
    .st-key-baris3 [data-testid="stColumn"], .st-key-baris_tek [data-testid="stColumn"] {{
        flex: 1 1 calc(50% - 1rem) !important; min-width: calc(50% - 1rem) !important; }}
  }}
  @media (max-width: 900px) {{
    .st-key-baris_keu [data-testid="stHorizontalBlock"], .st-key-baris_riwayat [data-testid="stHorizontalBlock"] {{ flex-wrap: wrap; }}
    .st-key-baris_keu [data-testid="stColumn"], .st-key-baris_riwayat [data-testid="stColumn"] {{
        flex: 1 1 100% !important; min-width: 100% !important; }}
  }}
  @media (max-width: 640px) {{
    .st-key-baris3 [data-testid="stColumn"], .st-key-baris_tek [data-testid="stColumn"] {{ flex: 1 1 100% !important; min-width: 100% !important; }}
  }}

  /* footer selebar layar */
  .kaki {{ position: relative; width: 100vw; left: 50%; margin-left: -50vw; margin-top: clamp(3rem, 8vw, 6rem); }}
  .kaki .adegan {{ height: clamp(190px, 24vw, 360px); background: url('{G["footer"]}') center bottom / cover no-repeat; }}
  .kaki .fi {{ background: url('{G["pola_gelap"]}') repeat, {ZAMRUD}; display: flex; flex-wrap: wrap; justify-content: center;
               align-items: center; gap: .8rem 1.4rem; padding: 1.6rem var(--tepi) 2rem; margin-top: -1px; }}
  .peringatan p {{ margin: 0 0 .5rem !important; }} .peringatan p:last-child {{ margin-bottom: 0 !important; }}
  .kaki .fi b {{ color: #EBDDB4; font-family: {FONT_JUDUL}; font-size: 1.2rem; font-weight: 600; }}
  .kaki .garis {{ width: 1px; height: 24px; background: rgba(201,162,74,.45); }}
  .bk {{ display: inline-flex; align-items: center; gap: .55rem; }} .bk svg {{ display: block; }}
  .bk-kata {{ font-family: {FONT_TEKS}; font-weight: 600; font-size: 1rem; color: #DCE8E0; letter-spacing: -.01em; }}
  [data-testid="stMainBlockContainer"] > div > [data-testid="stVerticalBlock"] > div:last-child {{ margin-bottom: 0; }}
  .st-key-kotak_ragu button p {{ color: inherit !important; }}
  .stApp button[kind="primary"]:disabled, .stApp button[kind="primaryFormSubmit"]:disabled {{
      background: #D5E2DA !important; border-color: #D5E2DA !important; color: #6E8479 !important; }}
  /* panel dalam satu baris sama tinggi */
  .st-key-baris3 [data-testid="stLayoutWrapper"]:has(> [class*="st-key-panel"]),
  .st-key-baris_tek [data-testid="stLayoutWrapper"]:has(> [class*="st-key-panel"]) {{ flex: 1 1 auto; display: flex; flex-direction: column; }}
  .st-key-baris3 [class*="st-key-panel"], .st-key-baris_tek [class*="st-key-panel"] {{ flex: 1 1 auto; }}
  .st-key-panel_isi .st-key-btn_kosongkan {{ margin-top: auto; }}
  .st-key-detail_teknis {{ margin-top: clamp(1.6rem, 4vw, 2.6rem); }}
  .st-key-detail_teknis [data-testid="stExpander"] details {{ background: #fff; border: 1px solid var(--garis) !important;
      border-radius: 16px !important; }}
  .st-key-detail_teknis [data-testid="stExpander"] summary {{ padding: 1rem clamp(1rem, 3vw, 1.5rem); }}
  .st-key-detail_teknis [data-testid="stExpander"] summary {{ background: transparent !important; border-radius: 16px; }}
  .st-key-detail_teknis [data-testid="stExpander"] summary p {{ font-family: {FONT_JUDUL} !important; font-size: 1.3rem !important;
      font-weight: 600 !important; color: var(--zamrud) !important; }}
  .st-key-detail_teknis [data-testid="stExpander"] summary [data-testid="stExpanderIcon"] {{ color: {HIJAU} !important; }}
  .st-key-detail_teknis [data-testid="stExpander"] summary:hover p {{ color: {HIJAU} !important; }}
  .st-key-detail_teknis [data-testid="stExpanderDetails"] {{ padding: 0 clamp(1rem, 3vw, 1.5rem) 1.3rem; }}
  .st-key-detail_teknis .dt-sub {{ margin: 0 0 1rem !important; }}
  .st-key-baris3 {{ margin-top: clamp(.9rem, 2vw, 1.25rem); }}   /* jarak kartu status keamanan dengan tiga panel di bawahnya */
  /* foto deteksi terakhir: foto kiri, ringkasan kanan; di HP dan tablet tegak bertumpuk */
  .st-key-baris_foto [data-testid="stHorizontalBlock"] {{ align-items: start; }}
  .st-key-baris_foto {{ padding-top: 1.1rem; }}
  .st-key-baris_foto img {{ border-radius: 12px; }}
  .foto-ringkas .fr-l {{ color: var(--pudar); font-size: .86rem; margin: 0; }}
  .foto-ringkas .fr-v {{ color: var(--teks); font-weight: 600; margin: .1rem 0 .9rem; }}
  .foto-ringkas .fr-besar {{ font-family: {FONT_JUDUL}; color: var(--zamrud); font-size: clamp(1.8rem, 3vw, 2.3rem);
                             font-weight: 600; line-height: 1.1; margin: .15rem 0 .9rem; }}
  .foto-ringkas .fr-catatan {{ color: var(--pudar); font-size: .88rem; margin: -.5rem 0 .9rem; }}
  .fr-daftar {{ list-style: none; margin: 0; padding: 0; border-top: 1px solid var(--garis); }}
  .fr-daftar li {{ margin: 0 !important; padding-left: 0 !important; display: grid; grid-template-columns: 1fr auto; gap: .1rem 1rem; padding: .6rem 0;
                   border-bottom: 1px solid var(--garis); }}
  .fr-daftar li span {{ color: var(--pudar); font-size: .9rem; }}
  .fr-daftar li b {{ text-align: right; color: var(--teks); }}
  .fr-daftar li i {{ grid-column: 1 / -1; font-style: normal; color: var(--pudar); font-size: .82rem; }}
  .fr-daftar li.kosong {{ display: block; color: var(--pudar); font-size: .9rem; }}
  @media (max-width: 760px) {{
    .st-key-baris_foto [data-testid="stHorizontalBlock"] {{ flex-direction: column; gap: 1rem !important; }}
    .st-key-baris_foto [data-testid="stColumn"] {{ width: 100% !important; flex: 1 1 auto !important; min-width: 0; }}
  }}

  /* tombol Keluar: pojok kanan atas, warna merah (aksi yang mengakhiri sesi), selalu minta konfirmasi */
  .st-key-hal_utama {{ position: relative; }}
  .st-key-hal_utama > [data-testid="stLayoutWrapper"]:has(> .st-key-btn_keluar_wadah) {{
      position: absolute; top: .55rem; right: 0; z-index: 5; width: auto; }}
  .st-key-hal_utama .kepala {{ padding-right: 7.2rem; }}
  .st-key-btn_keluar button {{ background: #fff !important; border: 1px solid #E2AB9C !important; color: {MERAH} !important;
                               min-height: 2.3rem; padding: .25rem .85rem; border-radius: 10px; }}
  .st-key-btn_keluar button p, .st-key-btn_keluar button span {{ color: {MERAH} !important; }}
  .st-key-btn_keluar button:hover {{ background: #FBEFEC !important; border-color: {MERAH} !important; }}
  .st-key-konfirmasi_keluar button {{ background: {MERAH} !important; border-color: {MERAH} !important; color: #fff !important; }}
  .st-key-konfirmasi_keluar button p, .st-key-konfirmasi_keluar button span {{ color: #fff !important; }}
  .keluar-ket {{ color: var(--teks); margin: 0 0 1rem; }}
  @media (max-width: 480px) {{   /* HP kecil: tombol cukup ikon, nama kotak tetap utuh */
    .st-key-btn_keluar button {{ padding: .25rem .6rem; }}
    .st-key-btn_keluar button [data-testid="stMarkdownContainer"] {{ display: none; }}
    .st-key-hal_utama .kepala {{ padding-right: 3.4rem; }}
  }}
  [data-testid="stButtonGroup"] > div {{ flex-wrap: wrap; }}
  .st-key-ragu_foto [data-testid="stImage"] img {{ max-width: 230px; aspect-ratio: 4 / 3; object-fit: cover; }}
  @media (max-width: 900px) {{
    .st-key-ragu_kepala [data-testid="stHorizontalBlock"] {{ flex-wrap: wrap; }}
    .st-key-ragu_kepala [data-testid="stColumn"] {{ flex: 1 1 100% !important; min-width: 100% !important; }}
  }}
  @media (max-width: 640px) {{
    .st-key-ragu_foto [data-testid="stHorizontalBlock"] {{ flex-wrap: wrap; flex-direction: row; gap: .8rem; }}
    .st-key-ragu_foto [data-testid="stColumn"] {{ flex: 1 1 calc(50% - .4rem) !important; min-width: calc(50% - .4rem) !important; }}
    .st-key-ragu_foto [data-testid="stImage"] img {{ max-height: 130px; object-fit: cover; }}
    .st-key-ragu_foto [data-testid="stColumn"]:empty, .st-key-ragu_foto [data-testid="stColumn"]:not(:has(img)) {{ display: none; }}
  }}
  /* dashboard jemaah: buku kas baca-saja */
  table.tb {{ width: 100%; border-collapse: collapse; margin-top: .4rem; }}
  table.tb th {{ text-align: left; font-weight: 500; color: var(--pudar); font-size: .84rem; padding: .5rem .2rem .5rem 0;
                 border: none; border-bottom: 1px solid rgba(14,59,46,.12); background: none; }}
  table.tb td {{ padding: .75rem .2rem .75rem 0; border: none; border-top: 1px solid rgba(14,59,46,.08); vertical-align: top;
                 font-size: .95rem; color: var(--teks); }}
  table.tb tr:first-child td {{ border-top: none; }}
  table.tb td.rp, table.tb th.rp {{ text-align: right; padding-right: 0; white-space: nowrap; }}
  table.tb td.rp {{ font-family: {FONT_JUDUL}; font-size: 1.05rem; }}
  table.tb td.tg {{ color: var(--pudar); white-space: nowrap; width: 5.5rem; }}
  table.tb .kt {{ font-size: .82rem; color: var(--pudar); margin-top: .1rem; }}
  .terima {{ color: #E2C57E; font-size: .95rem; margin: 1.4rem 0 0; max-width: 52ch; }}
  @media (max-width: 480px) {{ table.tb td.tg {{ width: 4.2rem; font-size: .85rem; }} }}
  .ingat-bukti {{ background: #F6EFD9; border-left: 3px solid {EMAS}; border-radius: 8px; padding: .6rem .85rem;
                  color: #5E4A17; font-size: .88rem; margin: .5rem 0 .3rem; }}
  .ingat-bukti b {{ color: #4A3A10; }}
  /* bukti di dashboard jemaah */
  .bukti {{ margin-top: .3rem; font-size: .82rem; }}
  .bukti summary {{ cursor: pointer; color: var(--hijau); font-weight: 600; list-style: none; display: inline-flex; gap: .3rem; }}
  .bukti summary::-webkit-details-marker {{ display: none; }}
  .bukti summary::before {{ content: "▸"; }} .bukti[open] summary::before {{ content: "▾"; }}
  .bukti img {{ display: block; width: min(100%, 360px); border-radius: 10px; margin-top: .5rem; border: 1px solid var(--garis); }}
  .bukti-ket {{ margin-top: .3rem; font-size: .82rem; color: var(--pudar); }}
  .bukti-ket.belum {{ color: #8A6A22; }}
  .st-key-panel_bukti_isi {{ border-top: 1px solid var(--garis); padding-top: .8rem; }}
  /* Tanya Kotak Amal: tombol melayang + halaman obrolan */
  .st-key-fab_tanya {{ position: fixed !important; right: clamp(14px, 3vw, 32px); bottom: clamp(14px, 3vw, 32px);
                       z-index: 1000; width: auto !important; gap: 0 !important; touch-action: none; user-select: none; }}
  .st-key-fab_tanya.lepas {{ transition: left .25s ease, top .25s ease, transform .2s ease; }}
  .st-key-fab_tanya:not(.diseret) {{ transition: transform .2s ease; }}
  .st-key-fab_tanya [data-testid="stHtml"], .st-key-fab_tanya .stHtml {{ display: none; }}
  .st-key-fab_tanya button {{ width: 58px; height: 58px; min-height: 58px; border-radius: 50% !important; padding: 0 !important;
      background: {EMAS} !important; border: 3px solid #FFFDF7 !important; cursor: grab;
      box-shadow: 0 6px 18px rgba(14,59,46,.28), 0 0 0 1px rgba(14,59,46,.12); }}
  .st-key-fab_tanya button:hover {{ background: #D4B064 !important; }}
  .st-key-fab_tanya.diseret button {{ cursor: grabbing; transform: scale(1.06); box-shadow: 0 12px 28px rgba(14,59,46,.35); }}
  .st-key-fab_tanya button p, .st-key-fab_tanya button span {{ color: {ZAMRUD} !important; font-size: 1.6rem !important; }}
  @media (max-width: 640px) {{
    .st-key-fab_tanya button {{ width: 52px; height: 52px; min-height: 52px; }}
    .st-key-fab_tanya button p, .st-key-fab_tanya button span {{ font-size: 1.4rem !important; }}
  }}
  /* Tanya Kotak Amal: halaman obrolan polos tanpa pola, seperti aplikasi pesan */
  .stApp:has(.st-key-hal_tanya) {{ background: {LATAR}; }}
  .st-key-tanya_halaman {{ max-width: 760px; margin: 0 auto; padding: clamp(.4rem, 2vw, 1rem) 0 1rem; }}
  .st-key-btn_kembali button {{ background: #fff !important; border: 1px solid #CFE0D6 !important; border-radius: 12px !important;
      min-height: 44px; padding: .5rem 1rem .5rem .8rem !important; box-shadow: 0 1px 2px rgba(14,59,46,.06); }}
  .st-key-btn_kembali button:hover {{ background: #F1F7F3 !important; border-color: {HIJAU} !important; }}
  .st-key-btn_kembali button p, .st-key-btn_kembali button span {{ color: {ZAMRUD} !important; font-weight: 600; font-size: .95rem; }}
  .stApp h1.tanya-judul {{ font-family: {FONT_JUDUL} !important; font-size: clamp(1.6rem, 3.6vw, 2.1rem) !important; font-weight: 600 !important;
      color: var(--zamrud) !important; margin: 1.1rem 0 0 !important; padding: 0 !important; line-height: 1.2 !important; }}
  .tanya-sub {{ color: var(--pudar); font-size: .95rem; margin: .3rem 0 0 !important; }}
  .obrolan {{ display: flex; flex-direction: column; gap: .9rem; padding: 1.4rem 0 1rem; margin-top: 1rem; border-top: 1px solid var(--garis); }}
  .cb {{ display: flex; align-items: flex-end; gap: .55rem; }} .cb.saya {{ justify-content: flex-end; }}
  .cb-av {{ width: 32px; height: 32px; border-radius: 50%; flex: none; background: {ZAMRUD}; padding: 1px; }}
  .cb-isi {{ max-width: min(82%, 540px); padding: .7rem .95rem; line-height: 1.55; font-size: .97rem; overflow-wrap: anywhere; }}
  .cb.saya .cb-isi {{ background: {ZAMRUD}; color: #fff; border-radius: 18px 18px 6px 18px; }}
  .cb.kotak .cb-isi {{ background: #fff; color: var(--teks); border-radius: 18px 18px 18px 6px;
                       box-shadow: 0 1px 2px rgba(14,59,46,.08); }}
  .cb.kotak.gagal .cb-isi {{ background: #FBF4E4; color: #5E4A17; box-shadow: none; }}
  .cb-periode {{ margin-top: .45rem; font-size: .8rem; color: var(--pudar); }}
  .cb.gagal .cb-periode {{ color: #8A6A22; }}
  .st-key-tanya_cepat {{ flex-wrap: wrap; gap: .5rem !important; margin-left: calc(32px + .55rem); }}
  .st-key-tanya_cepat button {{ border-radius: 999px !important; min-height: 2.3rem; padding: .35rem .95rem !important;
      background: transparent !important; border: 1px solid rgba(31,122,85,.5) !important; }}
  .st-key-tanya_cepat button:hover {{ background: #fff !important; border-color: {HIJAU} !important; }}
  .st-key-tanya_cepat button p {{ font-weight: 500; font-size: .88rem; color: {HIJAU_TUA} !important; white-space: nowrap; }}
  .tanya-privasi {{ font-size: .8rem !important; color: #7A8C83 !important; margin: 1rem 0 0 !important; line-height: 1.5; }}
  @media (max-width: 640px) {{ .st-key-tanya_cepat {{ margin-left: 0; }} .cb-isi {{ max-width: 86%; }} }}
  /* saat tombol kembali ditekan, halaman obrolan langsung disembunyikan sampai dashboard siap */
  body.pindah-halaman [data-stale="true"], body.pindah-halaman [data-testid="stBottom"] {{ display: none !important; }}
  .st-key-tanya_halaman [data-testid="stHtml"], .st-key-tanya_halaman .stHtml {{ display: none; }}
  /* sisa halaman lama yang belum dibuang Streamlit tidak pernah ikut tampil bersama halaman baru */
  .stApp:has(.st-key-hal_utama) .st-key-hal_tanya, .stApp:has(.st-key-hal_utama) [data-testid="stBottom"],
  .stApp:has(.st-key-hal_tanya) .st-key-hal_utama {{ display: none !important; }}
  [data-testid="stChatInput"] {{ max-width: 780px; margin: 0 auto; }}
  [data-testid="stChatInput"] > div {{ border: 1px solid rgba(31,122,85,.45) !important; border-radius: 14px !important; background: #FFFFFF !important; }}
  [data-testid="stChatInput"] > div:focus-within {{ border-color: {HIJAU} !important; box-shadow: 0 0 0 3px rgba(31,122,85,.15); }}
  [data-testid="stChatInputSubmitButton"] {{ background: {ZAMRUD} !important; color: #E2C57E !important; border-radius: 10px !important; }}
  [data-testid="stBottomBlockContainer"], [data-testid="stBottom"] > div {{ background: {LATAR} !important; }}
  .penanda-alarm {{ display: none; }}
  /* tombol notifikasi alarm per perangkat (panel Alarm): sama dengan tombol sekunder lain */
  .notif-perangkat {{ margin-top: .9rem; padding-top: .9rem; border-top: 1px solid var(--garis); }}
  .tombol-notif {{ width: 100%; min-height: 2.5rem; padding: .45rem .9rem; border-radius: 10px; cursor: pointer;
      font-family: {FONT_TEKS}; font-weight: 600; font-size: .92rem; line-height: 1.3;
      color: {HIJAU_TUA}; background: #fff; border: 1px solid rgba(14,59,46,.25); }}
  .tombol-notif:hover {{ border-color: {HIJAU}; color: {HIJAU}; }}
  .tombol-notif:focus-visible {{ outline: 2px solid {HIJAU}; outline-offset: 2px; }}
  .tombol-notif:disabled {{ cursor: default; color: #6E8479; background: #F2F6F4; border-color: #D5E2DA; }}
  .tombol-notif.aktif {{ color: {TEKS_PUDAR}; }}
  .notif-ket {{ font-size: .84rem !important; color: var(--pudar) !important; margin: .45rem 0 0 !important; line-height: 1.45; }}
</style>
"""


# ---------------------------------------------------------------- grafik batang rupiah (dipakai kedua dashboard)
# Sumbu Y ditulis ringkas dalam bahasa Indonesia: 500, 20 rb, 1,5 jt, 2 M (miliar), 3 T (triliun). Tidak ada batas atas:
# skala menyesuaikan angka terbesar.
SUMBU_RINGKAS = ("datum.value >= 1e12 ? replace(format(datum.value / 1e12, '.2~f'), '.', ',') + ' T' : "
                 "datum.value >= 1e9 ? replace(format(datum.value / 1e9, '.2~f'), '.', ',') + ' M' : "
                 "datum.value >= 1e6 ? replace(format(datum.value / 1e6, '.2~f'), '.', ',') + ' jt' : "
                 "datum.value >= 1e3 ? replace(format(datum.value / 1e3, '.1~f'), '.', ',') + ' rb' : format(datum.value, 'd')")


def rupiah_ringkas(n: float) -> str:
    """71500 -> '71,5 rb', 1250000 -> '1,25 jt', 2300000000 -> '2,3 M', 0 -> ''."""
    n = int(n or 0)
    if n <= 0:
        return ""
    for batas, akhiran, digit in ((1e12, " T", 2), (1e9, " M", 2), (1e6, " jt", 2), (1e3, " rb", 1)):
        if n >= batas:
            teks = f"{n / batas:,.{digit}f}".rstrip("0").rstrip(".")      # 12,000.5 (format Inggris)
            return teks.replace(",", "_").replace(".", ",").replace("_", ".") + akhiran   # -> 12.000,5
    return str(n)


def grafik_batang_rupiah(df, x: str, judul_x: str, tinggi: int = 280):
    """Grafik batang jumlah rupiah. Angka ringkas di atas batang (kalau batangnya tidak terlalu banyak),
    sumbu Y ringkas, tooltip rupiah lengkap (Rp1.250.000)."""
    import altair as alt
    df = df.copy()
    df["rupiah"] = [f"Rp{int(v):,}".replace(",", ".") for v in df["nominal"]]
    df["singkat"] = [rupiah_ringkas(v) for v in df["nominal"]]
    puncak = float(df["nominal"].max() or 0) if len(df) else 0
    skala = alt.Scale(domain=[0, puncak * 1.18 if puncak else 1], nice=True)
    dasar = alt.Chart(df).encode(x=alt.X(f"{x}:N", sort=list(df[x]), title=None,
                                         axis=alt.Axis(labelAngle=0, labelOverlap="greedy")))
    batang = dasar.mark_bar(color=HIJAU, cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
        y=alt.Y("nominal:Q", title=None, scale=skala, axis=alt.Axis(labelExpr=SUMBU_RINGKAS, tickCount=5)),
        tooltip=[alt.Tooltip(f"{x}:N", title=judul_x), alt.Tooltip("rupiah:N", title="Jumlah")])
    chart = batang
    if len(df) <= 12:
        chart = batang + dasar.mark_text(dy=-8, fontSize=12, font="DM Sans", color=TEKS, fontWeight=500).encode(
            y=alt.Y("nominal:Q", scale=skala), text="singkat:N")
    return (chart.properties(height=tinggi, background="transparent").configure_view(strokeWidth=0)
            .configure_axis(grid=False, labelColor=TEKS_PUDAR, titleColor=TEKS_PUDAR, domainColor="#C5D6CC",
                            labelFont="DM Sans", titleFont="DM Sans", labelFontSize=12))


def kelas_panjang(angka: str) -> str:
    """Kelas CSS untuk angka saldo yang panjang (ratusan juta ke atas) supaya mengecil, tidak terpotong."""
    return " sangat-panjang" if len(angka) >= 15 else (" panjang" if len(angka) >= 11 else "")
