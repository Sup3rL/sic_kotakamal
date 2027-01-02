"""Pindahkan data lama dari folder hasil/ di laptop ke Supabase (sekali saja, sebelum memakai server online).

Yang dipindah: riwayat infak (log.txt), isi kotak (total.json), aksi pengurus, riwayat pengosongan, foto ragu,
pengeluaran + kategori + foto bukti, dan hasil foto terakhir. Riwayat gerakan (mpu_log.txt) tidak dipindah:
dashboard hanya menampilkan 10 menit terakhir. Perangkat notifikasi juga tidak: tekan lagi "Aktifkan notifikasi"
di dashboard online.

Syarat: deploy/supabase.sql sudah dijalankan, dan .streamlit/secrets.toml berisi
    [supabase]
    url = "https://xxxx.supabase.co"
    kunci = "sb_secret_..."

Jalankan dari folder utama proyek:
    ai\\.venv\\Scripts\\python scripts\\pindah_ke_awan.py      # Windows
    ai/.venv/bin/python scripts/pindah_ke_awan.py          # Linux

Setelah selesai, hapus bagian [supabase] dari .streamlit/secrets.toml di laptop kalau server.py dan dashboard di
laptop mau kembali memakai folder hasil/ (selama [supabase] ada, keduanya membaca dan menulis ke Supabase).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import awan  # noqa: E402

HASIL = ROOT / "hasil"
POLA_LOG = re.compile(r"^(\S+ \S+) \| \S+ cam=(\S+) status=(\S+) total=Rp([\d.]+) n=(\d+)\s*(.*)$")


def baca_json(f: Path, bawaan):
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return bawaan


def sekaligus(tabel: str, rows: list[dict], per: int = 500) -> None:
    for i in range(0, len(rows), per):
        awan.tambah(tabel, rows[i:i + per])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--paksa", action="store_true", help="tetap jalan walau Supabase sudah berisi riwayat infak")
    args = ap.parse_args()

    if not awan.aktif():
        print("Supabase belum diatur. Tambahkan bagian [supabase] (url, kunci) di .streamlit/secrets.toml.")
        return 1
    try:
        k = awan.kotak("seq,terkumpul")
        sudah = awan.pilih("donasi", select="id", limit=1)
    except awan.GagalAwan as e:
        print(f"Tidak bisa membaca Supabase: {e}")
        print("Sudah menjalankan deploy/supabase.sql di SQL Editor? Alamat dan kunci di secrets.toml benar?")
        return 1
    if (sudah or k["seq"] or k["terkumpul"]) and not args.paksa:
        print("Supabase sudah berisi data. Dibatalkan supaya tidak tercatat dua kali.")
        print("Kalau memang mau menambah lagi: tambahkan --paksa")
        return 1

    # ---- riwayat infak
    donasi = []
    try:
        lines = (HASIL / "log.txt").read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        lines = []
    for line in lines:
        m = POLA_LOG.match(line.strip())
        if m:
            donasi.append({"waktu": m[1], "cam": m[2], "status": m[3], "nominal": int(m[4].replace(".", "")),
                           "jumlah_uang": int(m[5]), "deteksi": m[6], "baris": line.strip()})
    sekaligus("donasi", donasi)
    print(f"Riwayat infak      : {len(donasi)} baris")

    # ---- aksi pengurus
    aksi = []
    try:
        for line in (HASIL / "admin_log.txt").read_text(encoding="utf-8").splitlines():
            waktu, _, teks = line.partition(" | ")
            if teks:
                aksi.append({"waktu": waktu, "aksi": teks})
    except OSError:
        pass
    sekaligus("admin_log", aksi)
    print(f"Aksi pengurus      : {len(aksi)} baris")

    # ---- pengosongan
    kosong = [r for r in baca_json(HASIL / "pengosongan.json", []) if isinstance(r, dict)]
    sekaligus("pengosongan", [{k2: r.get(k2) for k2 in ("waktu", "tercatat", "dihitung", "selisih", "petugas",
                                                       "catatan")} | {"catatan": r.get("catatan") or ""}
                              for r in kosong])
    print(f"Pengosongan kotak  : {len(kosong)} kali")

    # ---- foto ragu
    ragu = 0
    for f in sorted((HASIL / "ragu").glob("*.json")) if (HASIL / "ragu").exists() else []:
        m = baca_json(f, None)
        if not isinstance(m, dict) or not m.get("nama"):
            continue
        foto = f.with_suffix(".jpg")
        if foto.is_file():
            awan.unggah(f"ragu/{m['nama']}.jpg", foto.read_bytes())
        awan.tambah("ragu", {k2: m.get(k2) for k2 in ("nama", "waktu", "cam", "tebakan", "items", "dicek",
                                                     "nominal_cek", "dicek_pada")}
                    | {"cam": m.get("cam") or "top", "items": m.get("items") or [], "dicek": bool(m.get("dicek")),
                       "tebakan": int(m.get("tebakan") or 0)},
                    on_conflict="nama", abaikan=True)
        ragu += 1
    print(f"Foto ragu          : {ragu}")

    # ---- pengeluaran, kategori, foto bukti
    keluar = baca_json(HASIL / "pengeluaran.json", None)
    if isinstance(keluar, list):
        awan.tulis_simpanan("pengeluaran", keluar)
    kategori = baca_json(HASIL / "kategori.json", None)
    if isinstance(kategori, list):
        awan.tulis_simpanan("kategori", kategori)
    ada_foto = []
    for f in sorted((HASIL / "bukti").glob("*.jpg")) if (HASIL / "bukti").exists() else []:
        awan.unggah(f"bukti/{f.name}", f.read_bytes())
        if not f.stem.endswith("_kecil"):
            ada_foto.append(f.stem)
    if ada_foto:
        awan.tulis_simpanan("bukti_foto", ada_foto)
    print(f"Pengeluaran        : {len(keluar) if isinstance(keluar, list) else 0} baris, "
          f"{len(kategori) if isinstance(kategori, list) else 0} kategori tambahan, {len(ada_foto)} foto bukti")

    # ---- isi kotak, reset terakhir, hasil foto terakhir
    total = baca_json(HASIL / "total.json", {})
    nilai = {"seq": int(total.get("seq", 0) or 0), "terkumpul": int(total.get("terkumpul", 0) or 0)}
    reset = baca_json(HASIL / "admin.json", {}).get("reset_terakhir")
    if reset:
        nilai["reset_terakhir"] = reset
    latest = baca_json(HASIL / "latest.json", None)
    if isinstance(latest, dict) and latest.get("foto"):
        p = Path(latest["foto"])
        cam, nama = p.parent.name, p.name
        asli, berkotak = ROOT / "photos" / cam / nama, HASIL / cam / nama
        if asli.is_file():
            awan.unggah(f"foto/{cam}/{nama}", asli.read_bytes())
            nilai["foto"] = f"foto/{cam}/{nama}"
        if berkotak.is_file():
            awan.unggah(f"hasil/{cam}/{nama}", berkotak.read_bytes())
        nilai["money"] = {**latest, "foto": f"foto/{cam}/{nama}"}
    awan.ubah("kotak", nilai, id="eq.1")
    print(f"Isi kotak          : Rp{nilai['terkumpul']:,}".replace(",", ".") + f" (hasil foto ke-{nilai['seq']})")
    print("\nSelesai. Buka dashboard online untuk memastikan angkanya sama dengan di laptop.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
