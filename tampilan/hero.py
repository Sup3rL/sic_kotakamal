"""Ilustrasi masjid malam untuk banner atas (lebih detail dari footer)."""
import math, random
Z, E, L = "#0E3B2E", "#C9A24A", "#EEF5F0"
B0, B1, B2, RIM = "#0A2E23", "#0D3A2C", "#11463A", "#2E7559"
NYALA, NYALA2 = "#F6DC94", "#E3B95E"

def _lancip(x1, x2, yb, ys, ya):
    """Lengkung lancip (pointed arch) dari x1..x2, kaki di yb, mulai melengkung di ys, puncak ya."""
    w, cx = x2 - x1, (x1 + x2) / 2
    return (f"M{x1},{yb} V{ys} C{x1},{ys - w*.32} {cx - w*.16},{ya + w*.12} {cx},{ya} "
            f"C{cx + w*.16},{ya + w*.12} {x2},{ys - w*.32} {x2},{ys} V{yb} Z")

def _kubah(cx, yb, w, h):
    return (f"M{cx-w/2},{yb} C{cx-w/2},{yb-h*.62} {cx-w*.15},{yb-h*.78} {cx},{yb-h} "
            f"C{cx+w*.15},{yb-h*.78} {cx+w/2},{yb-h*.62} {cx+w/2},{yb} Z")

def _gerigi(x1, x2, y, w=7, h=6, gap=5, warna=B1):
    o, x = "", x1
    while x + w <= x2 + .1:
        o += f'<path d="M{x},{y} V{y-h+2} L{x+w/2},{y-h-1} L{x+w},{y-h+2} V{y} Z" fill="{warna}"/>'
        x += w + gap
    return o

def _bulan(cx, cy, r, latar):
    return sabit(cx, cy, r)

def sabit(cx, cy, r, warna="#C9A24A", miring=-20):
    """Bulan sabit asli (satu bentuk, bagian dalamnya transparan), terbuka ke kanan atas."""
    import math
    a = 0.32 * r
    b = math.sqrt(r * r - a * a)
    r2 = 1.12 * r
    return (f'<path transform="rotate({miring} {cx} {cy})" d="M{cx + a:.2f},{cy - b:.2f} A{r:.2f},{r:.2f} 0 1 0 {cx + a:.2f},{cy + b:.2f} '
            f'A{r2:.2f},{r2:.2f} 0 0 1 {cx + a:.2f},{cy - b:.2f} Z" fill="{warna}"/>')


def _kurma(x, base, h, arah, seed):
    rnd = random.Random(seed)
    top = (x + arah*8, base - h)
    o, kiri, kanan = "", [], []
    for i in range(19):
        t = i / 18
        px = (1-t)**2*(x-3) + 2*(1-t)*t*(x+arah*12) + t*t*top[0]
        py = (1-t)**2*base + 2*(1-t)*t*(base-h*.55) + t*t*top[1]
        w = 5.6 - 2.2*t
        kiri.append(f"{px-w:.1f},{py:.1f}"); kanan.append(f"{px+w:.1f},{py:.1f}")
        if i % 2 and i < 18:
            o += f'<path d="M{px-w:.1f},{py-1:.1f} Q{px:.1f},{py+2:.1f} {px+w:.1f},{py-1:.1f}" stroke="{RIM}" stroke-width=".9" opacity=".55" fill="none"/>'
    o = f'<path d="M{" L".join(kiri)} L{" L".join(reversed(kanan))} Z" fill="{B0}"/>' + o
    for a in (-170, -146, -120, -94, -68, -42, -16, 10, 196, 162):
        r = math.radians(a); pj = 54 + rnd.uniform(-6, 6)
        uj = (top[0] + pj*math.cos(r), top[1] + pj*math.sin(r)*.55 + 24)
        kd = (top[0] + pj*.55*math.cos(r), top[1] + pj*.55*math.sin(r) - 11)
        o += f'<path d="M{top[0]:.1f},{top[1]:.1f} Q{kd[0]:.1f},{kd[1]:.1f} {uj[0]:.1f},{uj[1]:.1f}" stroke="{B0}" stroke-width="2.2" fill="none" stroke-linecap="round"/>'
        for j in range(3, 18):
            t = j / 18
            qx = (1-t)**2*top[0] + 2*(1-t)*t*kd[0] + t*t*uj[0]; qy = (1-t)**2*top[1] + 2*(1-t)*t*kd[1] + t*t*uj[1]
            t2 = min(t + .03, 1)
            ax = (1-t2)**2*top[0] + 2*(1-t2)*t2*kd[0] + t2*t2*uj[0]; ay = (1-t2)**2*top[1] + 2*(1-t2)*t2*kd[1] + t2*t2*uj[1]
            ang = math.atan2(ay-qy, ax-qx); pan = 14*math.sin(math.pi*min(t*1.15, 1)) + 3
            for s in (-1, 1):
                aa = ang + s*.9 + .35
                o += f'<path d="M{qx:.1f},{qy:.1f} L{qx+pan*math.cos(aa):.1f},{qy+pan*math.sin(aa)+pan*.35:.1f}" stroke="{B0}" stroke-width="1.5" stroke-linecap="round"/>'
    return o

def _menara(x, yb, top, lebar=22):
    w = lebar / 2
    o = f'<rect x="{x-w-4}" y="{yb-18}" width="{2*w+8}" height="18" fill="{B0}"/>'
    o += f'<rect x="{x-w}" y="{top}" width="{2*w}" height="{yb-18-top}" fill="url(#hMenara)"/>'
    for yy in range(int(top) + 26, int(yb) - 24, 30):
        o += f'<rect x="{x-w}" y="{yy}" width="{2*w}" height="1.6" fill="{B0}"/>'
    for yy in (top + 52, top + 112, top + 172):
        if yy < yb - 40:
            o += f'<path d="M{x-2.6},{yy+12} V{yy+4} a2.6,2.6 0 0 1 5.2,0 V{yy+12} Z" fill="{NYALA}"/>'
    for by in (top + 34, top + 96):
        o += f'<path d="M{x-w-9},{by} H{x+w+9} L{x+w+4},{by+7} H{x-w-4} Z" fill="{B0}"/>'
        o += f'<rect x="{x-w-9}" y="{by-9}" width="{2*w+18}" height="1.6" fill="{B0}"/>'
        for j in range(7):
            o += f'<rect x="{x-w-8+j*(2*w+16)/6:.1f}" y="{by-8}" width="1.2" height="8" fill="{B0}"/>'
        o += f'<ellipse cx="{x}" cy="{by-4}" rx="{w+14}" ry="9" fill="url(#hSinar)" opacity=".8"/>'
        for j in range(5):
            o += f'<circle cx="{x-w-4+j*(2*w+8)/4:.1f}" cy="{by-3}" r="1.5" fill="{NYALA}"/>'
    o += f'<rect x="{x-w-3}" y="{top-6}" width="{2*w+6}" height="6" fill="{B0}"/>'
    o += f'<path d="{_kubah(x, top-6, 2*w+6, 46)}" fill="url(#hKubah)"/>'
    o += f'<line x1="{x}" y1="{top-52}" x2="{x}" y2="{top-64}" stroke="{E}" stroke-width="1.8"/><circle cx="{x}" cy="{top-66}" r="3.2" fill="{E}"/>'
    return o

def svg_hero(lebar=1200, tinggi=340):
    G = 324
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {lebar} {tinggi}" preserveAspectRatio="xMaxYMax slice">',
         f'''<defs>
<linearGradient id="hLangit" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{Z}"/><stop offset="1" stop-color="#175440"/></linearGradient>
<radialGradient id="hCahaya" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#F3D88E" stop-opacity=".42"/><stop offset=".5" stop-color="#F3D88E" stop-opacity=".12"/><stop offset="1" stop-color="#F3D88E" stop-opacity="0"/></radialGradient>
<radialGradient id="hSinar"><stop offset="0" stop-color="#FFE3A0" stop-opacity=".7"/><stop offset="1" stop-color="#FFE3A0" stop-opacity="0"/></radialGradient>
<radialGradient id="hPelataran" cx=".5" cy="0" r=".9"><stop offset="0" stop-color="#F3D88E" stop-opacity=".42"/><stop offset="1" stop-color="#F3D88E" stop-opacity="0"/></radialGradient>
<linearGradient id="hKubah" x1="0" x2="1" y1="0" y2=".3"><stop offset="0" stop-color="#2D7559"/><stop offset=".38" stop-color="{B2}"/><stop offset="1" stop-color="{B0}"/></linearGradient>
<linearGradient id="hMenara" x1="0" x2="1"><stop offset="0" stop-color="#1E5B46"/><stop offset=".45" stop-color="{B1}"/><stop offset="1" stop-color="{B0}"/></linearGradient>
<linearGradient id="hDinding" x1="0" x2="1"><stop offset="0" stop-color="#134A3A"/><stop offset="1" stop-color="{B1}"/></linearGradient>
<linearGradient id="hKaca" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{NYALA2}"/><stop offset="1" stop-color="{NYALA}"/></linearGradient>
<pattern id="hBata" width="16" height="9" patternUnits="userSpaceOnUse"><path d="M0,8.5 H16 M8,0 V8.5" stroke="{B0}" stroke-width=".7" opacity=".55" fill="none"/></pattern>
<pattern id="hKisi" width="8" height="8" patternUnits="userSpaceOnUse"><path d="M4,0 L8,4 L4,8 L0,4 Z" fill="none" stroke="{E}" stroke-width=".6" opacity=".55"/></pattern>
<pattern id="hBintang" width="56" height="56" patternUnits="userSpaceOnUse"><g fill="none" stroke="{E}" stroke-width="1" opacity=".2"><rect x="16" y="16" width="24" height="24"/><rect x="16" y="16" width="24" height="24" transform="rotate(45 28 28)"/><path d="M0,28 H8 M48,28 H56 M28,0 V8 M28,48 V56"/></g></pattern>
<linearGradient id="hPudar" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity=".9"/><stop offset=".55" stop-color="#fff" stop-opacity=".3"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
<mask id="hMask"><rect width="{lebar}" height="{tinggi}" fill="url(#hPudar)"/></mask>
<filter id="hButir" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency=".9" numOctaves="2" seed="4" result="n"/><feColorMatrix in="n" type="saturate" values="0" result="g"/><feComposite in="SourceGraphic" in2="g" operator="arithmetic" k1="0" k2="1" k3=".13" k4="-.065" result="c"/><feComposite in="c" in2="SourceAlpha" operator="in"/></filter>
</defs>''',
         f'<rect width="{lebar}" height="{tinggi}" fill="url(#hLangit)"/>',
         f'<rect width="{lebar}" height="{tinggi}" fill="url(#hBintang)" mask="url(#hMask)"/>']
    rnd = random.Random(11)
    o.append("".join(f'<circle cx="{rnd.uniform(620, 1190):.0f}" cy="{rnd.uniform(12, 120):.0f}" r="{rnd.choice((.8, 1, 1.3)):.1f}" fill="#F3E2B0" opacity="{rnd.uniform(.35, .8):.2f}"/>' for _ in range(26)))
    o.append(f'<circle cx="880" cy="160" r="230" fill="url(#hCahaya)"/>')
    # kota di kejauhan
    jauh = ""
    for x, w, h in [(560, 40, 46), (604, 52, 30), (1110, 44, 40), (1158, 50, 28), (520, 34, 24)]:
        jauh += f'<rect x="{x}" y="{G-h}" width="{w}" height="{h}" fill="#154C3A"/>'
        jauh += f'<rect x="{x+w*.3:.0f}" y="{G-h*.7:.0f}" width="5" height="6" fill="{NYALA}" opacity=".55"/>'
    o.append(jauh + f'<path d="M0,{G-14} C240,{G-30} 460,{G-10} 700,{G-22} S1040,{G-12} {lebar},{G-24} V{tinggi} H0 Z" fill="#164C3A" opacity=".75"/>')
    m = ['<g filter="url(#hButir)">']
    m.append(_kurma(566, G, 150, 1, 3) + _kurma(1180, G, 138, -1, 5))
    m.append(_menara(668, G, 92) + _menara(1092, G, 92))
    # kubah utama (di belakang portal)
    cx = 880
    m.append(f'<rect x="788" y="166" width="184" height="30" fill="{B1}"/>')
    for i in range(-6, 7):
        m.append(f'<path d="M{cx+i*13-3},192 V182 a3,3 0 0 1 6,0 V192 Z" fill="{NYALA}" opacity=".9"/>')
    m.append(f'<rect x="782" y="162" width="196" height="4" fill="{E}" opacity=".85"/>')
    m.append(f'<path d="{_kubah(cx, 162, 184, 124)}" fill="url(#hKubah)"/>')
    for t in (-.72, -.48, -.24, 0, .24, .48, .72):
        x0 = cx + t*92
        m.append(f'<path d="M{x0:.1f},162 C{cx+t*96:.1f},{162-124*.6:.1f} {cx+t*26:.1f},{162-124*.8:.1f} {cx},{40}" stroke="{E}" stroke-width=".9" opacity=".35" fill="none"/>')
    m.append(f'<path d="M{cx-66},150 C{cx-72},110 {cx-40},80 {cx-14},54" stroke="#5FA487" stroke-width="3" opacity=".45" fill="none" stroke-linecap="round"/>')
    m.append(f'<line x1="{cx}" y1="38" x2="{cx}" y2="18" stroke="{E}" stroke-width="2.6"/><circle cx="{cx}" cy="28" r="3" fill="{E}"/>{_bulan(cx, 10, 7, Z)}')
    # kubah kecil di atas sayap
    for sx in (774, 986):
        m.append(f'<rect x="{sx-36}" y="208" width="72" height="8" fill="{B0}"/><path d="{_kubah(sx, 208, 64, 54)}" fill="url(#hKubah)"/>')
        m.append(f'<path d="M{sx-20},202 C{sx-22},186 {sx-12},174 {sx-4},166" stroke="#5FA487" stroke-width="2" opacity=".4" fill="none"/>')
        m.append(f'<line x1="{sx}" y1="154" x2="{sx}" y2="146" stroke="{E}" stroke-width="1.5"/><circle cx="{sx}" cy="144" r="2.2" fill="{E}"/>')
    # sayap dengan arkade lancip bercahaya
    for x1, x2 in ((704, 842), (918, 1056)):
        m.append(f'<rect x="{x1}" y="216" width="{x2-x1}" height="{G-216}" fill="url(#hDinding)"/><rect x="{x1}" y="216" width="{x2-x1}" height="{G-216}" fill="url(#hBata)"/>')
        m.append(_gerigi(x1, x2, 216, warna=B1))
        m.append(f'<rect x="{x1-3}" y="214" width="{x2-x1+6}" height="5" fill="{B0}"/>')
        n, lw = 4, (x2 - x1) / 4
        for k in range(n):
            ax1, ax2 = x1 + k*lw + 7, x1 + (k+1)*lw - 7
            m.append(f'<path d="{_lancip(ax1-2, ax2+2, G-6, 262, 238)}" fill="{B0}"/>')
            m.append(f'<path d="{_lancip(ax1, ax2, G-6, 264, 242)}" fill="url(#hKaca)"/>')
            m.append(f'<path d="{_lancip(ax1, ax2, G-6, 264, 242)}" fill="url(#hKisi)" opacity=".7"/>')
            m.append(f'<rect x="{ax1}" y="{G-30}" width="{ax2-ax1}" height="2" fill="{B0}" opacity=".6"/>')
        m.append(f'<rect x="{x1}" y="{G-6}" width="{x2-x1}" height="6" fill="{B0}"/>')
    # portal iwan di tengah
    px1, px2, ptop = 836, 924, 150
    m.append(f'<rect x="{px1}" y="{ptop}" width="{px2-px1}" height="{G-ptop}" fill="url(#hDinding)"/><rect x="{px1}" y="{ptop}" width="{px2-px1}" height="{G-ptop}" fill="url(#hBata)"/>')
    m.append(_gerigi(px1, px2, ptop, w=8, h=7, gap=4, warna=B1) + f'<rect x="{px1-4}" y="{ptop-2}" width="{px2-px1+8}" height="6" fill="{B0}"/>')
    m.append(f'<rect x="{px1+7}" y="{ptop+12}" width="{px2-px1-14}" height="{G-ptop-12}" fill="none" stroke="{E}" stroke-width="1.6" opacity=".85"/>')
    m.append(f'<rect x="{px1+7}" y="{ptop+12}" width="{px2-px1-14}" height="14" fill="url(#hKisi)"/>')
    m.append(f'<path d="{_lancip(px1+14, px2-14, G, 216, 172)}" fill="{B0}"/>')
    m.append(f'<path d="{_lancip(px1+18, px2-18, G, 218, 178)}" fill="url(#hKaca)"/>')
    m.append(f'<path d="{_lancip(px1+18, px2-18, 246, 218, 178)}" fill="url(#hKisi)"/>')
    m.append(f'<path d="{_lancip(px1+26, px2-26, G, 268, 250)}" fill="#FFF0C4"/>')
    m.append(f'<line x1="{cx}" y1="252" x2="{cx}" y2="{G}" stroke="{NYALA2}" stroke-width="1.4"/>')
    m.append(f'<path d="{_lancip(px1+14, px2-14, G, 216, 172)}" fill="none" stroke="{E}" stroke-width="1.4"/>')
    # tangga + cahaya di pelataran
    m.append(f'<rect x="690" y="{G-2}" width="380" height="4" fill="{B0}"/>')
    m.append('</g>')
    o += m
    o.append(f'<ellipse cx="{cx}" cy="{G+4}" rx="170" ry="26" fill="url(#hPelataran)"/>')
    o.append(f'<rect x="0" y="{G+2}" width="{lebar}" height="{tinggi-G}" fill="#08241B"/>')
    o.append(f'<path d="M{cx-34},{G+2} H{cx+34} L{cx+60},{tinggi} H{cx-60} Z" fill="#F3D88E" opacity=".12"/>')
    o.append('</svg>')
    return "".join(o)

