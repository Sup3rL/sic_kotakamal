"""Logo: ikon Kotak Amal Cerdas dan logo tim besokkamis."""
Z, E = "#0E3B2E", "#C9A24A"


def ikon_kotak(warna=Z, emas=E) -> str:
    """Kotak amal dengan celah emas dan bintang, untuk header."""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40"><path d="M7 15 H33 V34 H7 Z" fill="{warna}"/>'
            f'<path d="M7 15 L12 8 H28 L33 15" fill="none" stroke="{warna}" stroke-width="2.4" stroke-linejoin="round"/>'
            f'<rect x="15" y="11.5" width="10" height="2.2" rx="1.1" fill="{emas}"/>'
            f'<path d="M20 20 l2.2 3.3 3.8.4 -2.9 2.6 .9 3.8 -4 -2 -4 2 .9 -3.8 -2.9 -2.6 3.8 -.4 Z" fill="{emas}"/></svg>')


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
