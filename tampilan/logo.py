"""Logo: ikon Kotak Amal Cerdas dan logo tim besokkamis."""
Z, E = "#0E3B2E", "#C9A24A"


def _bulir(x: float, y: float, sudut: float, terang: str, gelap: str) -> str:
    """Satu bulir padi (bentuk almond) dua warna: sisi kiri terang, sisi kanan gelap."""
    h, w = 2.8, 1.3
    kiri = f"M0 {-h} C{-w} {-h * .4} {-w} {h * .4} 0 {h} Z"
    kanan = f"M0 {-h} C{w} {-h * .4} {w} {h * .4} 0 {h} Z"
    return (f'<g transform="translate({x} {y}) rotate({sudut})"><path d="{kiri}" fill="{terang}"/>'
            f'<path d="{kanan}" fill="{gelap}"/></g>')


def _bulir(x, y, sudut, emas, gelap, panjang=5.0, lebar=2.6) -> str:
    """Satu bulir padi lancip: pangkal di (x, y), menghadap ke atas lalu diputar. Sisi kanan lebih gelap."""
    t, w = panjang, lebar / 2
    return (f'<g transform="translate({x} {y}) rotate({sudut})">'
            f'<path d="M0 0 Q{-w * 1.35:.2f} {-t * .5:.2f} 0 {-t} Z" fill="{emas}"/>'
            f'<path d="M0 0 Q{w * 1.35:.2f} {-t * .5:.2f} 0 {-t} Z" fill="{gelap}"/></g>')


def ikon_kotak(warna=Z, emas=E, gelap="#A9822F") -> str:
    """Kotak amal dengan celah emas dan setangkai padi (3 pasang bulir + 1 di pucuk), untuk header."""
    bulir = _bulir(20, 20.2, 0, emas, gelap, 5.2)
    for y in (22.6, 25.4, 28.2):
        bulir += _bulir(20, y, -46, emas, gelap) + _bulir(20, y, 46, emas, gelap)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40"><path d="M7 15 H33 V34 H7 Z" fill="{warna}"/>'
            f'<path d="M7 15 L12 8 H28 L33 15" fill="none" stroke="{warna}" stroke-width="2.4" stroke-linejoin="round"/>'
            f'<rect x="15" y="11.5" width="10" height="2.2" rx="1.1" fill="{emas}"/>'
            f'<path d="M20 32.4 V20.6" stroke="{gelap}" stroke-width=".9" stroke-linecap="round"/>{bulir}</svg>')


def tanda_besokkamis(emas=E, latar=Z, ukuran=26) -> str:
    """Halaman kalender (besok) yang memuat bulan sabit (malam Jumat, setelah Kamis)."""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" width="{ukuran}" height="{ukuran}" aria-hidden="true">'
            f'<rect x="3.5" y="6" width="25" height="23" rx="5" fill="none" stroke="{emas}" stroke-width="2.2"/>'
            f'<path d="M3.5,12.5 H28.5" stroke="{emas}" stroke-width="2.2"/>'
            f'<rect x="9" y="2.5" width="2.6" height="7" rx="1.3" fill="{emas}"/><rect x="20.4" y="2.5" width="2.6" height="7" rx="1.3" fill="{emas}"/>'
            f'<circle cx="16" cy="20.6" r="5.6" fill="{emas}"/><circle cx="18.6" cy="19" r="4.9" fill="{latar}"/>'
            f'<circle cx="21.6" cy="23.4" r="1.1" fill="{emas}"/></svg>')


def logo_besokkamis() -> str:
    return f'<span class="bk">{tanda_besokkamis()}<span class="bk-kata">besokkamis</span></span>'
