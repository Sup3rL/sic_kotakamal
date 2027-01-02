"""Ilustrasi footer: masjid menjelang maghrib, jemaah berjalan ke masjid dan beramal."""
from . import orang as O
from . import tekstur as T

Z, E, L = "#0E3B2E", "#C9A24A", "#EEF5F0"
JAUH, JAUH2 = "#A9C8B6", "#C9DDD0"


def _kotak_amal(x, base, k=0.56):
    isi = (f'<rect x="{x-4}" y="{base-52}" width="8" height="52" fill="{Z}"/><rect x="{x-14}" y="{base-4}" width="28" height="4" fill="{Z}"/>'
           f'<rect x="{x-20}" y="{base-86}" width="40" height="36" rx="2" fill="{Z}"/><rect x="{x-9}" y="{base-84}" width="18" height="3" rx="1.5" fill="{E}"/>'
           f'<path d="M{x},{base-76} l3,4.5 5.2,.6 -4,3.6 1.2,5.2 -5.4,-2.7 -5.4,2.7 1.2,-5.2 -4,-3.6 5.2,-.6 Z" fill="{E}"/>')
    return f'<g transform="translate({x} {base}) scale({k}) translate({-x} {-base})">{isi}</g>'


def _pagar(x1, x2, base):
    o = f'<rect x="{x1}" y="{base-34}" width="{x2-x1}" height="4" fill="{Z}"/><rect x="{x1}" y="{base-14}" width="{x2-x1}" height="3" fill="{Z}"/>'
    x = x1
    while x <= x2:
        o += f'<rect x="{x-2.5}" y="{base-40}" width="5" height="40" fill="{Z}"/><path d="M{x-4},{base-40} L{x},{base-47} L{x+4},{base-40} Z" fill="{Z}"/>'
        x += 22
    return o


def svg_footer() -> str:
    W, H, G = 1600, 380, 360
    PL = G - 22
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" preserveAspectRatio="xMidYMax slice">',
         '<defs>' + T.DEFS + '<radialGradient id="senja" cx=".5" cy="1" r=".75"><stop offset="0" stop-color="#F3D88E" stop-opacity=".55"/>'
         '<stop offset=".55" stop-color="#F3D88E" stop-opacity=".12"/><stop offset="1" stop-color="#F3D88E" stop-opacity="0"/></radialGradient></defs>',
         f'<ellipse cx="800" cy="{G}" rx="760" ry="300" fill="url(#senja)"/>',
         
         '<g fill="#D9B660" opacity=".7"><circle cx="300" cy="60" r="1.8"/><circle cx="420" cy="38" r="1.4"/><circle cx="1110" cy="48" r="1.6"/>'
         '<circle cx="1380" cy="110" r="1.4"/><circle cx="180" cy="120" r="1.2"/></g>']
    for x, w, h, a in [(40, 70, 40, 22), (120, 90, 52, 26), (230, 60, 34, 18), (300, 80, 46, 24), (1180, 80, 44, 22),
                       (1270, 96, 56, 28), (1380, 64, 36, 18), (1450, 90, 48, 24), (1540, 70, 40, 20)]:
        o.append(T.rumah(x, G - 20, w, h, a, JAUH2, seed=x))
    for x, r in [(200, 26), (390, 30), (1230, 28), (1500, 24)]:
        o.append(T.pohon_bulat(x, G - 20, r, JAUH, seed=x))
    o.append(f'<rect x="0" y="{G-22}" width="{W}" height="30" fill="{JAUH}"/>')
    o.append(f'<rect x="560" y="{PL}" width="480" height="22" fill="#2F6B55"/><rect x="548" y="{PL+8}" width="504" height="14" fill="#3B7A62"/>'
             f'<rect x="560" y="{PL}" width="480" height="1.5" fill="#4C8C72"/><rect x="548" y="{PL+8}" width="504" height="1.5" fill="#5A9A80"/>'
             f'<rect x="536" y="{PL+15}" width="528" height="7" fill="#468469"/>')
    o.append(f'<path d="M770,{PL} H830 L846,{G} H754 Z" fill="#CFE2D6"/>')
    o.append('<g filter="url(#butir)">' + T.masjid(800, PL, 1.05) + '</g>')
    o.append('<g filter="url(#butir)">' + T.kurma(362, G - 8, 118, -1, 2) + T.kurma(290, G - 8, 165, 1, 1)
             + T.kurma(1238, G - 8, 118, 1, 3) + T.kurma(1310, G - 8, 165, -1, 4) + '</g>')
    o.append(f'<path d="M754,{G} H846 L900,{H} H700 Z" fill="#D7E7DC"/>')
    o.append(_pagar(150, 500, G) + _pagar(1100, 1450, G))
    o.append(T.semak(200, G, 90, 1) + T.semak(1330, G, 90, 2))
    o.append(T.lampu_taman(500, G, 132) + T.lampu_taman(1100, G, 132) + T.lampu_taman(140, G, 116) + T.lampu_taman(1460, G, 116))
    t = 72
    o.append(_kotak_amal(1034, G))
    o.append(O.g(1012, G, t, O.pria_beramal()))                  # jemaah memasukkan uang ke kotak amal
    o.append(O.g(528, G, t * .97, O.wanita_jalan(.8)))           # ibu berjilbab menuju masjid
    o.append(O.g(566, G, t, O.pria_jalan(.9)))                   # ayah
    o.append(O.g(590, G, t, O.anak_jalan(.9)))                   # menggandeng anaknya
    o.append(O.g(1172, G, t * .98, O.pria_jalan(.7), arah=-1))   # jemaah datang dari kanan
    o.append(O.g(430, G, t * .95, O.pria_jalan(.6)))             # jemaah lain dari kiri
    o.append(f'<rect x="0" y="{G}" width="{W}" height="{H-G}" fill="{Z}"/></svg>')
    return "".join(o)
