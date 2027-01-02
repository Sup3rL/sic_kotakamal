"""Versi bertekstur: masjid, pohon kurma, lampu taman, rumah, pohon bulat."""
import math, random
Z, E, L = "#0E3B2E", "#C9A24A", "#EEF5F0"
M, TERANG, GELAP, GARIS = "#1E5A45", "#2B6E55", "#164A38", "#123F30"
KACA, KACA2 = "#EFCF7E", "#E0B75C"

DEFS = f'''
<linearGradient id="gKubah" x1="0" x2="1"><stop offset="0" stop-color="#2F7A5E"/><stop offset=".45" stop-color="{M}"/><stop offset="1" stop-color="{GELAP}"/></linearGradient>
<linearGradient id="gMenara" x1="0" x2="1"><stop offset="0" stop-color="#2A7159"/><stop offset=".5" stop-color="{M}"/><stop offset="1" stop-color="{GELAP}"/></linearGradient>
<linearGradient id="gBadan" x1="0" x2="1"><stop offset="0" stop-color="#236450"/><stop offset="1" stop-color="#1A5240"/></linearGradient>
<linearGradient id="gBatang" x1="0" x2="1"><stop offset="0" stop-color="#2A6B53"/><stop offset="1" stop-color="{GELAP}"/></linearGradient>
<radialGradient id="gSinar"><stop offset="0" stop-color="#FFE7A6" stop-opacity=".75"/><stop offset=".4" stop-color="#F3D88E" stop-opacity=".28"/><stop offset="1" stop-color="#F3D88E" stop-opacity="0"/></radialGradient>
<radialGradient id="gJendela" cx=".5" cy=".75" r=".8"><stop offset="0" stop-color="#FFE3A0"/><stop offset="1" stop-color="{KACA2}"/></radialGradient>
<pattern id="pBata" width="14" height="8" patternUnits="userSpaceOnUse"><path d="M0,7.6 H14 M7,0 V7.6" stroke="{GARIS}" stroke-width=".6" opacity=".45" fill="none"/></pattern>
<filter id="butir" x="0" y="0" width="100%" height="100%">
  <feTurbulence type="fractalNoise" baseFrequency=".85" numOctaves="2" seed="7" result="n"/>
  <feColorMatrix in="n" type="saturate" values="0" result="g"/>
  <feComposite in="SourceGraphic" in2="g" operator="arithmetic" k1="0" k2="1" k3=".16" k4="-.08" result="c"/>
  <feComposite in="c" in2="SourceAlpha" operator="in"/>
</filter>'''

def _jendela(x, y_bawah, w, h, pintu=False):
    """Jendela/pintu lengkung: bingkai gelap, kaca bercahaya, kusen silang."""
    r = w / 2
    bingkai = 2.2 if pintu else 1.6
    o = (f'<path d="M{x-r-bingkai},{y_bawah} V{y_bawah-h+r} A{r+bingkai},{r+bingkai} 0 0 1 {x+r+bingkai},{y_bawah-h+r} V{y_bawah} Z" fill="{GARIS}"/>'
         f'<path d="M{x-r},{y_bawah} V{y_bawah-h+r} A{r},{r} 0 0 1 {x+r},{y_bawah-h+r} V{y_bawah} Z" fill="url(#gJendela)"/>')
    if pintu:
        o += f'<line x1="{x}" y1="{y_bawah-h+r*0.6}" x2="{x}" y2="{y_bawah}" stroke="{GARIS}" stroke-width="1.4"/>'
        o += f'<circle cx="{x-2.6}" cy="{y_bawah-h*0.42}" r=".9" fill="{GARIS}"/><circle cx="{x+2.6}" cy="{y_bawah-h*0.42}" r=".9" fill="{GARIS}"/>'
    else:
        o += (f'<line x1="{x}" y1="{y_bawah-h+2}" x2="{x}" y2="{y_bawah}" stroke="{GARIS}" stroke-width=".9"/>'
              f'<line x1="{x-r}" y1="{y_bawah-h*0.45}" x2="{x+r}" y2="{y_bawah-h*0.45}" stroke="{GARIS}" stroke-width=".9"/>')
    return o

def masjid(cx, base, s):
    k = lambda v: v * s
    o = '<g>'
    # badan: dinding batu + list atap bergerigi + pilaster
    bx1, bx2, atas = cx - k(130), cx + k(130), base - k(80)
    o += f'<rect x="{bx1}" y="{atas}" width="{bx2-bx1}" height="{k(80)}" fill="url(#gBadan)"/>'
    o += f'<rect x="{bx1}" y="{atas}" width="{bx2-bx1}" height="{k(80)}" fill="url(#pBata)"/>'
    for px in (-130, -81, -43, 43, 81, 130 - 7):
        o += f'<rect x="{cx+k(px)}" y="{atas+k(6)}" width="{k(7)}" height="{k(74)}" fill="{TERANG}" opacity=".55"/>'
    o += f'<rect x="{bx1-k(4)}" y="{atas-k(2)}" width="{bx2-bx1+k(8)}" height="{k(7)}" fill="{GELAP}"/>'
    x = bx1 - k(4)
    while x < bx2 + k(4) - k(6):
        o += f'<rect x="{x}" y="{atas-k(6)}" width="{k(6)}" height="{k(5)}" fill="{GELAP}"/>'
        x += k(11)
    o += f'<rect x="{bx1}" y="{base-k(6)}" width="{bx2-bx1}" height="{k(6)}" fill="{GELAP}"/>'
    # kubah utama: gradasi + rusuk + drum berjendela kecil
    dx, dtop = k(78), base - k(196)
    drum_y = base - k(96)
    o += f'<rect x="{cx-k(84)}" y="{drum_y}" width="{k(168)}" height="{k(18)}" fill="{M}"/>'
    for i in range(-5, 6):
        wx = cx + i * k(14)
        o += f'<path d="M{wx-k(3)},{drum_y+k(15)} V{drum_y+k(7)} a{k(3)},{k(3)} 0 0 1 {k(6)},0 V{drum_y+k(15)} Z" fill="{KACA}" opacity=".85"/>'
    o += f'<rect x="{cx-k(88)}" y="{drum_y-k(3)}" width="{k(176)}" height="{k(4)}" fill="{E}" opacity=".8"/>'
    kubah = (f'M{cx-dx},{drum_y-k(1)} C{cx-dx},{base-k(150)} {cx-k(32)},{base-k(158)} {cx},{dtop} '
             f'C{cx+k(32)},{base-k(158)} {cx+dx},{base-k(150)} {cx+dx},{drum_y-k(1)} Z')
    o += f'<path d="{kubah}" fill="url(#gKubah)"/>'
    for t in (-0.66, -0.33, 0, 0.33, 0.66):
        x0 = cx + t * dx
        o += f'<path d="M{x0},{drum_y-k(1)} C{cx+t*dx*1.05},{base-k(150)} {cx+t*k(22)},{base-k(165)} {cx},{dtop+k(2)}" stroke="{GARIS}" stroke-width="{k(1)}" opacity=".35" fill="none"/>'
    o += f'<path d="M{cx-dx*0.72},{drum_y-k(8)} C{cx-dx*0.78},{base-k(140)} {cx-k(36)},{base-k(160)} {cx-k(10)},{dtop+k(14)}" stroke="#4A9276" stroke-width="{k(2.2)}" opacity=".5" fill="none" stroke-linecap="round"/>'
    # kubah kecil samping
    for side in (-1, 1):
        sx = cx + side * k(108)
        o += f'<rect x="{sx-k(29)}" y="{atas-k(8)}" width="{k(58)}" height="{k(8)}" fill="{GELAP}"/>'
        o += (f'<path d="M{sx-k(26)},{atas-k(8)} C{sx-k(26)},{base-k(110)} {sx-k(8)},{base-k(116)} {sx},{base-k(128)} '
              f'C{sx+k(8)},{base-k(116)} {sx+k(26)},{base-k(110)} {sx+k(26)},{atas-k(8)} Z" fill="url(#gKubah)"/>')
        o += f'<path d="M{sx},{base-k(128)} V{base-k(136)}" stroke="{E}" stroke-width="{k(1.6)}"/><circle cx="{sx}" cy="{base-k(137.5)}" r="{k(2)}" fill="{E}"/>'
    # menara: gradasi, cincin, balkon berpagar, jendela celah, atap kerucut
    for side in (-1, 1):
        mx = cx + side * k(168)
        w = k(9)
        o += f'<rect x="{mx-w-k(3)}" y="{base-k(14)}" width="{2*w+k(6)}" height="{k(14)}" fill="{GELAP}"/>'
        o += f'<rect x="{mx-w}" y="{base-k(208)}" width="{2*w}" height="{k(196)}" fill="url(#gMenara)"/>'
        for yy in (40, 80, 120, 180):
            o += f'<rect x="{mx-w}" y="{base-k(yy)}" width="{2*w}" height="{k(2.2)}" fill="{GARIS}" opacity=".55"/>'
        for yy in (62, 102, 172):
            o += f'<path d="M{mx-k(2.2)},{base-k(yy)} V{base-k(yy+8)} a{k(2.2)},{k(2.2)} 0 0 1 {k(4.4)},0 V{base-k(yy)} Z" fill="{KACA}"/>'
        by = base - k(150)
        o += f'<path d="M{mx-k(16)},{by} H{mx+k(16)} L{mx+k(12)},{by+k(6)} H{mx-k(12)} Z" fill="{GELAP}"/>'
        o += f'<rect x="{mx-k(16)}" y="{by-k(8)}" width="{k(32)}" height="{k(1.6)}" fill="{GELAP}"/>'
        for j in range(9):
            o += f'<rect x="{mx-k(15)+j*k(3.6)}" y="{by-k(7)}" width="{k(1.1)}" height="{k(7)}" fill="{GELAP}"/>'
        o += f'<rect x="{mx-w-k(2)}" y="{base-k(212)}" width="{2*w+k(4)}" height="{k(5)}" fill="{GELAP}"/>'
        o += f'<path d="M{mx-w-k(2)},{base-k(212)} L{mx},{base-k(250)} L{mx+w+k(2)},{base-k(212)} Z" fill="url(#gKubah)"/>'
        o += f'<path d="M{mx},{base-k(250)} V{base-k(258)}" stroke="{E}" stroke-width="{k(1.4)}"/><circle cx="{mx}" cy="{base-k(259.5)}" r="{k(1.8)}" fill="{E}"/>'
    # jendela & pintu
    for dxw in (-100, -62, 62, 100):
        o += _jendela(cx + k(dxw), base - k(6), k(18), k(40))
    o += _jendela(cx, base - k(6), k(30), k(54), pintu=True)
    o += f'<path d="M{cx-k(24)},{base-k(60)} h{k(48)}" stroke="{E}" stroke-width="{k(1.4)}" opacity=".8"/>'
    # bulan sabit di puncak
    o += f'<line x1="{cx}" y1="{dtop}" x2="{cx}" y2="{dtop-k(18)}" stroke="{E}" stroke-width="{k(2.6)}"/><circle cx="{cx}" cy="{dtop-k(8)}" r="{k(3)}" fill="{E}"/>'
    o += sabit(cx, dtop - k(26), k(6.5))
    return o + '</g>'

def _bez(p0, p1, p2, t):
    return ((1-t)**2*p0[0] + 2*(1-t)*t*p1[0] + t*t*p2[0], (1-t)**2*p0[1] + 2*(1-t)*t*p1[1] + t*t*p2[1])

def kurma(x, base, h, arah=1, seed=1):
    rnd = random.Random(seed)
    top = (x + arah * 6, base - h)
    p0, p1 = (x - 4, base), (x + arah * 10, base - h * 0.55)
    o = ''
    # batang: meruncing, gradasi, cincin pelepah
    kiri, kanan = [], []
    for i in range(21):
        t = i / 20
        px, py = _bez(p0, p1, top, t)
        w = 6.2 - 2.4 * t
        kiri.append(f'{px-w:.1f},{py:.1f}'); kanan.append(f'{px+w:.1f},{py:.1f}')
    o += f'<path d="M{" L".join(kiri)} L{" L".join(reversed(kanan))} Z" fill="url(#gBatang)"/>'
    t = 0.04
    while t < 0.97:
        px, py = _bez(p0, p1, top, t); w = 6.2 - 2.4 * t
        o += f'<path d="M{px-w:.1f},{py-1.6:.1f} Q{px:.1f},{py+1.8:.1f} {px+w:.1f},{py-1.6:.1f}" stroke="{GARIS}" stroke-width="1" opacity=".55" fill="none"/>'
        t += 0.055
    # buah kurma menggantung
    for dx, dy in ((-7, 6), (-3, 9), (1, 7), (5, 10), (-5, 12), (2, 13), (8, 7)):
        o += f'<circle cx="{top[0]+dx}" cy="{top[1]+dy+4}" r="2.4" fill="#A8763A"/>'
    # pelepah: tulang daun + anak daun
    sudut = [-172, -148, -122, -96, -70, -44, -18, 8, 196, 160]
    for idx, a in enumerate(sudut):
        r = math.radians(a)
        pj = 58 + rnd.uniform(-6, 6)
        ujung = (top[0] + pj * math.cos(r), top[1] + pj * math.sin(r) * 0.55 + 26)
        kend = (top[0] + pj * 0.55 * math.cos(r), top[1] + pj * 0.55 * math.sin(r) - 12)
        warna = M if idx % 2 == 0 else GELAP
        o += f'<path d="M{top[0]:.1f},{top[1]:.1f} Q{kend[0]:.1f},{kend[1]:.1f} {ujung[0]:.1f},{ujung[1]:.1f}" stroke="{warna}" stroke-width="2.2" fill="none" stroke-linecap="round"/>'
        d = []
        for j in range(3, 19):
            tt = j / 19
            qx, qy = _bez(top, kend, ujung, tt)
            ax, ay = _bez(top, kend, ujung, min(tt + 0.02, 1))
            ang = math.atan2(ay - qy, ax - qx)
            pan = 15 * math.sin(math.pi * min(tt * 1.15, 1)) + 3
            for sisi in (-1, 1):
                aa = ang + sisi * 0.9 + 0.35   # sedikit terkulai
                ex, ey = qx + pan * math.cos(aa), qy + pan * math.sin(aa) + pan * 0.35
                d.append(f'M{qx:.0f} {qy:.0f}L{ex:.0f} {ey:.0f}')
        o += f'<path d="{"".join(d)}" stroke="{warna}" stroke-width="1.5" stroke-linecap="round"/>'
    return o

def lampu_taman(x, base, h=132):
    y = base - h
    o = f'<circle cx="{x}" cy="{y-16}" r="42" fill="url(#gSinar)"/>'
    o += (f'<path d="M{x-11},{base} V{base-5} H{x+11} V{base} Z" fill="{Z}"/><path d="M{x-8},{base-5} L{x-5},{base-18} H{x+5} L{x+8},{base-5} Z" fill="{Z}"/>'
          f'<rect x="{x-2.6}" y="{y}" width="5.2" height="{h-18}" fill="{Z}"/><rect x="{x-0.6}" y="{y+4}" width="1.2" height="{h-26}" fill="#2B6B55" opacity=".8"/>')
    for yy in (base - 22, base - h * 0.55, y + 6):
        o += f'<rect x="{x-4.6}" y="{yy}" width="9.2" height="3.2" rx="1" fill="{Z}"/>'
    # lentera: dasar, kaca 3 panel, atap, kepala
    o += f'<path d="M{x-10},{y} H{x+10} L{x+12},{y-4} H{x-12} Z" fill="{Z}"/>'
    o += f'<path d="M{x-10},{y-4} H{x+10} L{x+12.5},{y-27} H{x-12.5} Z" fill="{KACA}"/>'
    o += f'<ellipse cx="{x}" cy="{y-12}" rx="4" ry="6" fill="#FFF3CF"/>'
    o += (f'<path d="M{x-10},{y-4} L{x-12.5},{y-27} M{x+10},{y-4} L{x+12.5},{y-27} M{x-3.5},{y-4} L{x-4.2},{y-27} M{x+3.5},{y-4} L{x+4.2},{y-27} M{x-11.4},{y-16} H{x+11.4}" '
          f'stroke="{Z}" stroke-width="1.3" fill="none"/>')
    o += f'<path d="M{x-15},{y-27} H{x+15} L{x+5},{y-37} H{x-5} Z" fill="{Z}"/><rect x="{x-3}" y="{y-41}" width="6" height="4" fill="{Z}"/><circle cx="{x}" cy="{y-43.5}" r="2.6" fill="{Z}"/>'
    return o

def rumah(x, base, w, h, atap, warna, seed=0):
    rnd = random.Random(seed)
    o = f'<path d="M{x},{base} V{base-h} L{x+w/2},{base-h-atap} L{x+w},{base-h} V{base} Z" fill="{warna}"/>'
    o += f'<path d="M{x-3},{base-h+1} L{x+w/2},{base-h-atap-2} L{x+w+3},{base-h+1}" stroke="#B3CCBD" stroke-width="3" fill="none"/>'
    n = max(1, int(w // 30))
    for i in range(n):
        wx = x + (i + 0.5) * w / n - 4
        nyala = rnd.random() < 0.6
        o += f'<rect x="{wx}" y="{base-h*0.62}" width="8" height="10" fill="{"#F0D58F" if nyala else "#B3CCBD"}" opacity="{.9 if nyala else 1}"/>'
    return o

def pohon_bulat(x, base, r, warna, seed=0):
    rnd = random.Random(seed)
    o = f'<path d="M{x-2.5},{base} L{x-1.5},{base-r*1.2} H{x+1.5} L{x+2.5},{base} Z" fill="#93B6A2"/>'
    for _ in range(9):
        a = rnd.uniform(0, math.tau); d = rnd.uniform(0, r * .55)
        o += f'<circle cx="{x+d*math.cos(a):.1f}" cy="{base-r*1.55+d*math.sin(a)*.8:.1f}" r="{r*rnd.uniform(.45,.7):.1f}" fill="{warna}"/>'
    for _ in range(5):
        a = rnd.uniform(math.pi*1.1, math.pi*1.7); d = rnd.uniform(r*.2, r*.6)
        o += f'<circle cx="{x+d*math.cos(a):.1f}" cy="{base-r*1.55+d*math.sin(a):.1f}" r="{r*.28:.1f}" fill="#BCD6C6"/>'
    return o

def semak(x, base, w, seed=0):
    rnd = random.Random(seed); o = ''
    for i in range(int(w // 9)):
        cx = x + i * 9 + rnd.uniform(-2, 2); r = rnd.uniform(6, 10)
        o += f'<circle cx="{cx:.1f}" cy="{base-r*0.6:.1f}" r="{r:.1f}" fill="{M if i%2 else GELAP}"/>'
    return o


def sabit(cx, cy, r, warna="#C9A24A", miring=-20):
    """Bulan sabit asli (satu bentuk, bagian dalamnya transparan), terbuka ke kanan atas."""
    import math
    a = 0.32 * r
    b = math.sqrt(r * r - a * a)
    r2 = 1.12 * r
    return (f'<path transform="rotate({miring} {cx} {cy})" d="M{cx + a:.2f},{cy - b:.2f} A{r:.2f},{r:.2f} 0 1 0 {cx + a:.2f},{cy + b:.2f} '
            f'A{r2:.2f},{r2:.2f} 0 0 1 {cx + a:.2f},{cy - b:.2f} Z" fill="{warna}"/>')
