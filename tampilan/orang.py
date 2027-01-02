"""Siluet orang, koordinat tinggi 100 (kaki di y=100), menghadap kanan."""
FG = "#0E3B2E"; E = "#C9A24A"

def _kepala_peci(cx=2.0, cy=9.0):
    # kepala agak lonjong + hidung kecil + peci
    return (f'<path d="M{cx-5.2},{cy+1} C{cx-5.6},{cy-5} {cx-2},{cy-6.6} {cx+1.5},{cy-6.4} C{cx+5},{cy-6.2} {cx+6.2},{cy-3} {cx+6},{cy} '
            f'L{cx+7.2},{cy+2.2} L{cx+6},{cy+3} C{cx+5.6},{cy+5.6} {cx+3},{cy+7} {cx},{cy+6.8} C{cx-3.4},{cy+6.4} {cx-5},{cy+4} {cx-5.2},{cy+1} Z"/>'
            f'<path d="M{cx-5.4},{cy-3.2} L{cx-5},{cy-8.4} C{cx-2},{cy-9.4} {cx+3},{cy-9.4} {cx+6},{cy-8.2} L{cx+6.2},{cy-3.4} C{cx+2},{cy-4.6} {cx-2},{cy-4.6} {cx-5.4},{cy-3.2} Z"/>')

def pria_jalan(langkah=1.0):
    """Baju koko sampai pinggul, sarung, satu lengan berayun ke belakang, satu ke depan."""
    L = langkah
    badan = ('<path d="M-0.8,14.5 L4.6,14.5 L5,18.2 C8.6,19 10.2,21.6 10.4,26 C10.8,34 10.6,44 11,55 C11,56.2 10,56.6 9,56.6 L-6.8,56.6 C-7.8,56.6 -8.4,56 -8.2,55 C-7.8,44 -8,34 -7.4,26 C-7,21.4 -4.6,18.8 -1,18.2 Z"/>')
    sarung = (f'<path d="M-6.2,50 L9.2,50 C{10+2*L},{64} {11+4*L},{80} {12+5*L},{94} '
              f'L{-7-5*L},94 C{-7-3*L},{80} {-6.8-1*L},{64} -6.2,50 Z"/>')
    kaki = (f'<path d="M{-8-5*L},93 L{-2-4*L},93 L{-1.5-4*L},97 C{-2-4*L},99 {-6-4*L},99.6 {-10-5*L},98.4 C{-11-5*L},97 {-10-5*L},95 {-8-5*L},93 Z"/>'
            f'<path d="M{7+4*L},93 L{12+5*L},93 C{14+5*L},95 {18+5*L},97 {18.5+5*L},99 L{18.5+5*L},100 L{7.5+4*L},100 Z"/>')
    # lengan dekat berayun ke belakang (bentuk terisi, meruncing ke tangan)
    lengan_b = (f'<path d="M-5,20.5 C-1.6,18.8 3.4,20.4 3.2,24.6 C{2-2*L},{33} {-0.5-3*L},{41} {-2-4*L},{47} '
                f'C{-2.2-4*L},{50.6} {-7.6-4*L},{51.4} {-7.8-4*L},{48} C{-7.6-3*L},{40} {-7.6-1*L},{31} -5,20.5 Z"/>')
    lengan_d = ''
    return _kepala_peci() + badan + sarung + kaki + lengan_b + lengan_d

def pria_beramal():
    """Berdiri tegak menghadap kanan, lengan depan terulur ke depan-bawah memegang lembaran uang."""
    badan = ('<path d="M-0.8,14.5 L4.6,14.5 L5,18.2 C8.6,19 10.2,21.6 10.4,26 C10.8,34 10.6,44 11,55 C11,56.2 10,56.6 9,56.6 L-6.8,56.6 C-7.8,56.6 -8.4,56 -8.2,55 C-7.8,44 -8,34 -7.4,26 C-7,21.4 -4.6,18.8 -1,18.2 Z"/>')
    sarung = '<path d="M-6.2,50 L9.2,50 C9.8,66 10,80 10.2,94 L-6.6,94 C-6.8,80 -6.8,66 -6.2,50 Z"/>'
    kaki = ('<path d="M-6,93 L1,93 L1.3,100 L-6.5,100 Z"/><path d="M3,93 L10,93 C12,95 15,97 15.5,99 L15.5,100 L3,100 Z"/>')
    lengan_b = ('<path d="M-5,20.5 C-1.6,18.8 3.4,20.4 3.2,24.6 C2.6,33 2,41 1.6,47.5 C1.4,51 -4,51.4 -4.2,48 '
                'C-4.6,40 -7.4,31 -5,20.5 Z"/>')
    lengan_d = ('<path d="M4.4,20 C8.4,19.6 10.6,22 10.4,25.4 C12.6,29.6 15.6,32.6 20,34.6 C22.8,35.8 22,40.2 19,39.6 '
                'C13.6,38.2 8.6,34.6 5.4,29 Z"/>')
    uang = f'<path d="M19.6,33.4 L26.6,32 L27.4,36.4 L20.4,37.8 Z" fill="{E}"/>'
    return _kepala_peci() + badan + sarung + kaki + lengan_b + lengan_d + uang

def wanita_jalan(langkah=1.0):
    """Khimar panjang sampai siku, gamis mengembang sedikit saat melangkah."""
    L = langkah
    khimar = ('<path d="M-5,11 C-5.6,4.4 -2,1.4 2,1.4 C6.4,1.4 8.8,4.4 8.4,8.6 L9.4,10.6 L8.2,11.6 C8,13 7.6,14 8.2,15.4 '
              'C10.5,19 12.4,26 12.8,34 C13,38 11.6,41 9.5,42 L-7.5,42 C-9.2,36 -9.2,26 -7.4,19 C-6.4,16 -5,14.5 -4.5,12 Z"/>')
    gamis = (f'<path d="M-7.6,40 L10,40 C{11+2*L},58 {13+4*L},76 {14+5.5*L},96 '
             f'L{-9-5*L},96 C{-9-3*L},76 {-8.6-1*L},58 -7.6,40 Z"/>')
    kaki = (f'<path d="M{-9-5*L},95 L{-3-4*L},95 C{-3.5-4*L},98.5 {-7-4*L},99.6 {-11-5*L},98.6 Z"/>'
            f'<path d="M{8+4*L},95 L{13.5+5.5*L},95 C{15.5+5.5*L},96.5 {18+5.5*L},98 {18.4+5.5*L},100 L{8.4+4*L},100 Z"/>')
    tangan = f'<path d="M9.5,38 C11.5,39.5 12,42.5 10.4,44 C9,45 7.2,43.6 7.6,41.6 Z"/>'
    return khimar + gamis + kaki + tangan

def anak_jalan(langkah=1.0):
    """Anak (tinggi ~62), berpeci, koko dan celana panjang; tangan belakang terangkat digandeng."""
    L = langkah
    o = '<g transform="translate(0 38) scale(0.62)">' + _kepala_peci(2, 11)
    o += ('<path d="M-0.8,17 L4.6,17 L5,20.6 C8.8,21.4 10.6,24 10.8,28.6 C11.2,37 11,46 11.4,56 '
          'C11.4,57 10.4,57.6 9.4,57.6 L-7,57.6 C-8,57.6 -8.6,57 -8.4,56 C-8,46 -8.2,37 -7.6,28.6 C-7.2,24 -4.8,21.2 -1,20.6 Z"/>')
    o += (f'<path d="M-6.4,55 L2.6,55 C{1-2*L},70 {-2-4*L},84 {-3.6-6*L},95 L{-10.4-6*L},95 C{-9-5*L},82 {-7.6-3*L},68 -6.4,55 Z"/>'
          f'<path d="M0.4,55 L9.6,55 C{10.4+2*L},68 {12+4*L},82 {13.2+6*L},95 L{6.4+6*L},95 C{5+5*L},84 {3+3*L},70 0.4,55 Z"/>')
    o += (f'<path d="M{-10.6-6*L},94 L{-3.4-6*L},94 C{-3.4-6*L},97.6 {-7-6*L},99.8 {-12.4-6*L},98.8 C{-13.4-6*L},97.6 {-12.4-6*L},95.4 {-10.6-6*L},94 Z"/>'
          f'<path d="M{6.2+6*L},94 L{13+6*L},94 C{15+6*L},95.8 {18+6*L},97.4 {18.4+6*L},100 L{6.2+6*L},100 Z"/>')
    o += ('<path d="M-5.6,23 C-2,21 2.4,23.6 1.2,27.6 C-2,31.6 -8,32.6 -14.4,30.6 C-17.8,29.6 -16.6,24.8 -13.2,25.4 '
          'C-10.2,26 -7.8,25.2 -5.6,23 Z"/>')
    o += '</g>'
    return o

def g(x, base, tinggi, isi, arah=1):
    s = tinggi / 100
    return f'<g transform="translate({x} {base}) scale({arah*s:.4f} {s:.4f}) translate(0 -100)" fill="{FG}">{isi}</g>'
