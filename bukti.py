"""Bukti pengeluaran: foto nota, kwitansi, barang/hasil pekerjaan, atau serah terima.

Dipakai dashboard.py (pengurus mengunggah), dashboard_jamaah.py (jemaah melihat), dan laporan_excel.py.
Setiap baris di hasil/pengeluaran.json punya kolom tambahan:
    id            kunci tetap baris (foto disimpan dengan nama ini)
    bukti_jenis   salah satu JENIS_BUKTI, atau "" kalau belum/tidak ada
    bukti_privat  True = foto hanya untuk pengurus (mis. kwitansi berisi nama dan nomor HP penerima)
    alasan        diisi kalau memang tidak ada bukti (ditampilkan ke jemaah)
Foto disimpan di hasil/bukti/<id>.jpg (maks 1600 px) dan <id>_kecil.jpg (maks 720 px, untuk ditampilkan).
Dashboard online (Supabase diatur, lihat awan.py): foto di Supabase Storage bukti/<id>.jpg, daftar id yang punya foto
di tabel simpanan (kunci "bukti_foto").
"""
from __future__ import annotations

import base64
import io
import uuid
from pathlib import Path

BUKTI_DIR = Path(__file__).resolve().parent / "hasil" / "bukti"
JENIS_BUKTI = ["Nota / struk", "Kwitansi / tanda terima", "Foto barang / hasil pekerjaan", "Foto serah terima"]
TIDAK_ADA = "Tidak ada bukti"
KOLOM = ["id", "tanggal", "peruntukan", "kategori", "nominal", "bukti_jenis", "bukti_privat", "alasan"]


def id_baru() -> str:
    return uuid.uuid4().hex[:12]


def file_foto(id_: str, kecil: bool = False) -> Path:
    return BUKTI_DIR / f"{id_}{'_kecil' if kecil else ''}.jpg"


def _awan():
    import awan
    return awan if awan.aktif() else None


def _punya_foto_awan(a) -> list[str]:
    try:
        return list(a.baca_simpanan("bukti_foto"))
    except KeyError:
        return []


def ada_foto(id_: str) -> bool:
    a = _awan()
    if a:
        return bool(id_) and id_ in _punya_foto_awan(a)
    return bool(id_) and file_foto(id_).is_file()


def gambar(id_: str, kecil: bool = True):
    """Untuk st.image: jalur file di laptop, isi foto (bytes) di dashboard online."""
    a = _awan()
    if a:
        return a.unduh_aman(f"bukti/{id_}{'_kecil' if kecil else ''}.jpg")
    return str(file_foto(id_, kecil))


def simpan_foto(id_: str, data: bytes) -> None:
    """Putar sesuai EXIF (foto HP), kecilkan, simpan sebagai JPEG. ValueError kalau bukan gambar."""
    from PIL import Image, ImageOps
    try:
        im = Image.open(io.BytesIO(data))
        im = ImageOps.exif_transpose(im).convert("RGB")
    except Exception as e:  # noqa: BLE001 - file rusak / bukan gambar
        raise ValueError("File bukan gambar yang bisa dibaca. Coba foto JPG atau PNG.") from e
    besar = im.copy()
    besar.thumbnail((1600, 1600))
    kecil = im.copy()
    kecil.thumbnail((720, 720))
    a = _awan()
    if a:
        for ukuran, gbr, mutu in (("", besar, 80), ("_kecil", kecil, 72)):
            buf = io.BytesIO()
            gbr.save(buf, "JPEG", quality=mutu, optimize=True)
            a.unggah(f"bukti/{id_}{ukuran}.jpg", buf.getvalue())
        daftar = _punya_foto_awan(a)
        if id_ not in daftar:
            a.tulis_simpanan("bukti_foto", daftar + [id_])
        return
    BUKTI_DIR.mkdir(parents=True, exist_ok=True)
    besar.save(file_foto(id_), "JPEG", quality=80, optimize=True)
    kecil.save(file_foto(id_, kecil=True), "JPEG", quality=72, optimize=True)


def hapus_foto(id_: str) -> None:
    a = _awan()
    if a:
        daftar = _punya_foto_awan(a)
        if id_ and id_ in daftar:
            a.hapus_foto(f"bukti/{id_}.jpg", f"bukti/{id_}_kecil.jpg")
            a.tulis_simpanan("bukti_foto", [x for x in daftar if x != id_])
        return
    for kecil in (False, True):
        try:
            file_foto(id_, kecil).unlink()
        except (FileNotFoundError, OSError):
            pass


def data_uri(id_: str) -> str | None:
    a = _awan()
    if a:
        if not ada_foto(id_):
            return None
        data = a.unduh_aman(f"bukti/{id_}_kecil.jpg") or a.unduh_aman(f"bukti/{id_}.jpg")
        return "data:image/jpeg;base64," + base64.b64encode(data).decode() if data else None
    f = file_foto(id_, kecil=True)
    if not f.is_file():
        f = file_foto(id_)
    if not f.is_file():
        return None
    return "data:image/jpeg;base64," + base64.b64encode(f.read_bytes()).decode()


def status(row) -> str:
    """'ada', 'privat', 'alasan', atau 'belum'. row: dict atau namedtuple dengan kolom KOLOM."""
    get = row.get if isinstance(row, dict) else (lambda k, d=None: getattr(row, k, d))
    jenis, id_ = (get("bukti_jenis") or ""), (get("id") or "")
    if jenis and ada_foto(id_):
        return "privat" if get("bukti_privat") else "ada"
    if str(get("alasan") or "").strip():
        return "alasan"
    return "belum"


def teks(row) -> str:
    """Keterangan singkat untuk tabel pengurus dan Excel."""
    get = row.get if isinstance(row, dict) else (lambda k, d=None: getattr(row, k, d))
    s = status(row)
    if s == "ada":
        return get("bukti_jenis")
    if s == "privat":
        return f"{get('bukti_jenis')} (hanya pengurus)"
    if s == "alasan":
        return f"Tanpa bukti: {str(get('alasan')).strip()}"
    return "Belum ada bukti"


SINGKAT = {"Nota / struk": "Nota", "Kwitansi / tanda terima": "Kwitansi", "Foto barang / hasil pekerjaan": "Foto barang",
           "Foto serah terima": "Serah terima"}


def singkat(row) -> str:
    """Keterangan pendek untuk kolom tabel pengurus."""
    get = row.get if isinstance(row, dict) else (lambda k, d=None: getattr(row, k, d))
    s = status(row)
    if s in ("ada", "privat"):
        return SINGKAT.get(get("bukti_jenis"), get("bukti_jenis")) + (" (privat)" if s == "privat" else "")
    return {"alasan": "Tanpa bukti", "belum": "Belum ada"}[s]
