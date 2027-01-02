"""
Hapus SEMUA data kotak amal (untuk membersihkan data uji coba sebelum kotak dipakai sungguhan).

Untuk pengosongan kotak sehari-hari TIDAK perlu script ini: pakai tombol "Kosongkan kotak" di dashboard.
Tombol itu menyimpan riwayat, sedangkan script ini menghapus semuanya.

    python scripts/reset_data.py            # minta konfirmasi dulu
    python scripts/reset_data.py --ya       # tanpa konfirmasi
    python scripts/reset_data.py --foto     # sekalian hapus foto mentah di photos/

Yang dihapus dari folder hasil/:
    total.json         total infak terkumpul (kembali ke Rp0)
    log.txt            riwayat deteksi uang (grafik & daftar infak di dashboard)
    latest.json        hasil deteksi uang terakhir
    mpu_log.txt        riwayat prediksi gerakan
    admin_log.txt      riwayat aksi pengurus (hentikan alarm, alarm on/off)
    pengeluaran.json   daftar pengeluaran / alokasi dana
    pengosongan.json   riwayat pengosongan kotak
    <kamera>/*.jpg     foto berkotak hasil deteksi
    ragu/              foto yang nominalnya ragu beserta hasil cek manual pengurus
    bukti/             foto bukti pengeluaran (nota, kwitansi, serah terima)
Kategori pengeluaran buatan pengurus (kategori.json) tetap disimpan.
Lalu hasil/admin.json ditulis ulang dengan waktu reset, supaya dashboard menampilkan
"Infak terkumpul sejak <waktu reset>".

Foto mentah di photos/ TIDAK dihapus kecuali pakai --foto (folder itu juga berisi foto dataset YOLO).
server.py harus dimatikan dulu: server menyimpan total di memori dan akan menulis ulang angka lama.
"""
import argparse
import json
import shutil
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HASIL = ROOT / "hasil"
PHOTOS = ROOT / "photos"
FILE_DATA = ["total.json", "log.txt", "latest.json", "mpu_log.txt", "admin_log.txt", "pengeluaran.json",
             "pengosongan.json"]


def server_menyala() -> bool:
    """Ada yang menjawab di port 8000 (apa pun jawabannya) = server.py dianggap masih menyala."""
    try:
        urllib.request.urlopen("http://127.0.0.1:8000/dashboard.json", timeout=1)
        return True
    except urllib.error.HTTPError:
        return True
    except OSError:
        return False


def main():
    p = argparse.ArgumentParser(description="Reset semua data kotak amal ke awal")
    p.add_argument("--ya", action="store_true", help="langsung reset tanpa konfirmasi")
    p.add_argument("--foto", action="store_true", help="hapus juga foto mentah di photos/")
    a = p.parse_args()

    if server_menyala():
        sys.exit("server.py masih menyala. Matikan dulu (Ctrl+C di terminalnya), lalu jalankan perintah ini lagi.")

    hapus = [HASIL / f for f in FILE_DATA if (HASIL / f).exists()]
    folder_ragu = HASIL / "ragu"
    n_ragu = len(list(folder_ragu.glob("*.json"))) if folder_ragu.is_dir() else 0
    folder_foto = [d for d in HASIL.iterdir() if d.is_dir() and d != folder_ragu] if HASIL.exists() else []
    if a.foto and PHOTOS.exists():
        folder_foto += [d for d in PHOTOS.iterdir() if d.is_dir()]
    n_foto = sum(len(list(d.glob("*.jpg"))) for d in folder_foto)

    total = "Rp0"
    try:
        total = f"Rp{json.loads((HASIL / 'total.json').read_text(encoding='utf-8')).get('terkumpul', 0):,}".replace(",", ".")
    except (OSError, ValueError):
        pass

    print("Akan dihapus:")
    for f in hapus:
        print(f"  {f.relative_to(ROOT)}")
    for d in folder_foto:
        print(f"  {d.relative_to(ROOT)}/*.jpg")
    if folder_ragu.is_dir():
        print(f"  {folder_ragu.relative_to(ROOT)}/  ({n_ragu} foto ragu)")
    print(f"Total infak saat ini {total} akan kembali ke Rp0. Jumlah foto yang dihapus: {n_foto + n_ragu}.")
    if not a.foto:
        print("Foto mentah di photos/ tidak disentuh (pakai --foto kalau ingin ikut dihapus).")
    if not hapus and not n_foto and not folder_ragu.is_dir():
        print("\nTidak ada data yang perlu direset.")

    if not a.ya:
        jawab = input("\nKetik  reset  untuk melanjutkan: ").strip().lower()
        if jawab != "reset":
            sys.exit("Dibatalkan, tidak ada yang dihapus.")

    for f in hapus:
        f.unlink()
    if folder_ragu.is_dir():
        shutil.rmtree(folder_ragu)
    for d in folder_foto:
        for jpg in d.glob("*.jpg"):
            jpg.unlink()
        if d.parent == HASIL and not any(d.iterdir()):
            shutil.rmtree(d)
    HASIL.mkdir(exist_ok=True)
    waktu = datetime.now().isoformat(timespec="seconds")
    (HASIL / "admin.json").write_text(json.dumps({"reset_terakhir": waktu}), encoding="utf-8")
    print(f"\nSelesai. Semua data direset pada {waktu.replace('T', ' ')}. Jalankan server.py lagi.")


if __name__ == "__main__":
    main()
