"""Laporan kas infak Kotak Amal Cerdas dalam bentuk Excel (.xlsx) yang rapi dan siap cetak.

Dipakai tombol "Unduh laporan Excel" di dashboard. Isi:
    Ringkasan           angka utama (dengan rumus ke lembar lain), pengeluaran per kategori, infak per bulan
    Infak masuk         setiap uang yang masuk: tanggal, jam, jenis (uang kertas / koin / dicek manual), nominal
    Infak harian        jumlah per hari
    Pengeluaran         catatan pengeluaran / alokasi dana
    Pengosongan kotak   kapan kotak dikosongkan, isi tercatat vs hasil hitung tangan, petugas
Semua total memakai rumus Excel, jadi tetap benar kalau pengurus menambah baris sendiri.
"""
from __future__ import annotations

import io
from datetime import date, datetime

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

ZAMRUD, HIJAU_TUA, HIJAU, MINT, MINT2, EMAS, PUDAR = "0E3B2E", "174D3B", "1F7A55", "EEF5F0", "F6FAF7", "C9A24A", "52665C"
GARIS = "D3E3D9"
BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober",
         "November", "Desember"]
JENIS = {"ok": "Uang kertas", "koin": "Koin", "manual": "Dicek manual"}

RP = '"Rp"#,##0;[Red]-"Rp"#,##0;"Rp"0'
TGL = '[$-421]d mmm yyyy'      # [$-421] = bahasa Indonesia: "1 Jan 2027", "23 Des 2026", apa pun bahasa Windows-nya
JAM = 'hh.mm'
F_JUDUL = Font(name="Georgia", size=18, bold=True, color=ZAMRUD)
F_SUB = Font(name="Calibri", size=10.5, color=PUDAR)
F_KOP = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
F_ISI = Font(name="Calibri", size=11, color="10241B")
F_PUDAR = Font(name="Calibri", size=10, italic=True, color=PUDAR)
F_TOTAL = Font(name="Calibri", size=11, bold=True, color=ZAMRUD)
F_BAGIAN = Font(name="Georgia", size=13, bold=True, color=HIJAU_TUA)
ISI_KOP = PatternFill("solid", fgColor=ZAMRUD)
ISI_BELANG = PatternFill("solid", fgColor=MINT2)
ISI_TOTAL = PatternFill("solid", fgColor=MINT)
ISI_EMAS = PatternFill("solid", fgColor="F4ECD6")
TIPIS = Side(style="thin", color=GARIS)
EMAS_TEBAL = Side(style="medium", color=EMAS)
ZAMRUD_TEBAL = Side(style="medium", color=ZAMRUD)


def _tanggal_id(d: date) -> str:
    return f"{d.day} {BULAN[d.month - 1]} {d.year}"


def _kop_lembar(ws: Worksheet, judul: str, sub: str, lebar: int) -> int:
    """Judul + keterangan + garis emas. Mengembalikan baris pertama untuk tabel."""
    ws.sheet_view.showGridLines = False
    ws["A1"] = judul
    ws["A1"].font = F_JUDUL
    ws.row_dimensions[1].height = 30
    ws["A2"] = sub
    ws["A2"].font = F_SUB
    for c in range(1, lebar + 1):
        ws.cell(row=3, column=c).border = Border(bottom=EMAS_TEBAL)
    ws.row_dimensions[3].height = 6
    return 5


def _tabel(ws: Worksheet, baris_awal: int, kolom: list[tuple[str, float, str | None]], data: list[list],
           total: dict[int, str] | None = None, label_total: str = "Total", kosong: str = "Belum ada data.") -> int:
    """Tulis tabel berkop. kolom = (judul, lebar, format angka). total = {indeks kolom: 'sum'}.
    Mengembalikan baris terakhir yang dipakai."""
    r0 = baris_awal
    for j, (judul, lebar, _) in enumerate(kolom, start=1):
        c = ws.cell(row=r0, column=j, value=judul)
        c.font, c.fill = F_KOP, ISI_KOP
        c.alignment = Alignment(horizontal="right" if kolom[j - 1][2] == RP else "left", vertical="center",
                                indent=1)
        ws.column_dimensions[get_column_letter(j)].width = lebar
    ws.row_dimensions[r0].height = 24
    if not data:
        c = ws.cell(row=r0 + 1, column=1, value=kosong)
        c.font = F_PUDAR
        ws.merge_cells(start_row=r0 + 1, start_column=1, end_row=r0 + 1, end_column=len(kolom))
        return r0 + 1
    for i, baris in enumerate(data, start=1):
        r = r0 + i
        dilipat = False
        for j, nilai in enumerate(baris, start=1):
            c = ws.cell(row=r, column=j, value=nilai)
            fmt = kolom[j - 1][2]
            c.font = F_ISI
            c.border = Border(bottom=TIPIS)
            lipat = fmt is None and isinstance(nilai, str) and len(nilai) > kolom[j - 1][1] * 1.1
            dilipat = dilipat or lipat
            c.alignment = Alignment(horizontal="right" if fmt == RP else "left", vertical="center", indent=1,
                                    wrap_text=lipat)
            if fmt:
                c.number_format = fmt
            if i % 2 == 0:
                c.fill = ISI_BELANG
        ws.row_dimensions[r].height = 32 if dilipat else 20     # teks panjang dilipat jadi 2 baris, tidak bertumpuk
    akhir = r0 + len(data)
    ws.auto_filter.ref = f"A{r0}:{get_column_letter(len(kolom))}{akhir}"
    if total:
        r = akhir + 1
        for j in range(1, len(kolom) + 1):
            c = ws.cell(row=r, column=j)
            c.fill, c.font = ISI_TOTAL, F_TOTAL
            c.border = Border(top=ZAMRUD_TEBAL, bottom=TIPIS)
            c.alignment = Alignment(horizontal="right" if kolom[j - 1][2] == RP else "left", vertical="center",
                                    indent=1)
        ws.cell(row=r, column=1, value=label_total)
        for j, jenis in total.items():
            huruf = get_column_letter(j)
            c = ws.cell(row=r, column=j)
            c.value = f"=SUM({huruf}{r0 + 1}:{huruf}{akhir})" if jenis == "sum" else f"=COUNTA({huruf}{r0 + 1}:{huruf}{akhir})"
            c.number_format = (kolom[j - 1][2] or "0") if jenis == "sum" else "0"    # kolom jumlah kali tetap angka, bukan Rp
        ws.row_dimensions[r].height = 24
        return r
    return akhir


def _cetak(ws: Worksheet, baris_kop: int, lanskap: bool = False) -> None:
    ws.print_title_rows = f"{baris_kop}:{baris_kop}"
    ws.page_setup.orientation = "landscape" if lanskap else "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_options.horizontalCentered = True
    ws.page_margins.left = ws.page_margins.right = 0.5
    ws.page_margins.top, ws.page_margins.bottom = 0.6, 0.7
    ws.oddFooter.left.text = "Kotak Amal Cerdas"
    ws.oddFooter.right.text = "Halaman &P dari &N"
    ws.oddFooter.left.size = ws.oddFooter.right.size = 9


def buat_laporan(infak: pd.DataFrame, pengeluaran: pd.DataFrame, pengosongan: list[dict], *,
                 nama: str = "Kotak Amal Cerdas", sejak: datetime | None = None,
                 isi_kotak: int = 0) -> bytes:
    """infak: kolom waktu (datetime), status (ok/koin/manual), nominal. pengeluaran: tanggal, peruntukan,
    kategori, nominal. pengosongan: daftar dict dari server (waktu, tercatat, dihitung, selisih, petugas, catatan).
    isi_kotak: isi tercatat yang belum dikosongkan."""
    sekarang = datetime.now()
    periode = f"Sejak {_tanggal_id(sejak.date())}" if sejak else "Seluruh data"
    sub = f"{nama}  |  {periode} sampai {_tanggal_id(sekarang.date())}  |  Diunduh {sekarang:%d/%m/%Y %H.%M}"
    infak = infak[infak["status"].isin(JENIS)].sort_values("waktu") if not infak.empty else infak
    wb = Workbook()

    # ------------------------------------------------------------ Infak masuk
    ws_in = wb.active
    ws_in.title = "Infak masuk"
    r = _kop_lembar(ws_in, "Infak masuk", sub, 5)
    data = [[x.waktu.to_pydatetime().date(), x.waktu.to_pydatetime().time().replace(microsecond=0),
             JENIS[x.status], int(x.nominal), ""] for x in infak.itertuples()] if not infak.empty else []
    akhir_in = _tabel(ws_in, r, [("Tanggal", 16, TGL), ("Jam", 9, JAM), ("Jenis", 16, None), ("Nominal", 16, RP),
                                 ("Keterangan", 30, None)], data, {4: "sum"}, kosong="Belum ada infak masuk.")
    ws_in.freeze_panes = f"A{r + 1}"
    _cetak(ws_in, r)
    ref_infak = f"'Infak masuk'!D{akhir_in}" if data else "0"

    # ------------------------------------------------------------ Infak harian
    ws_h = wb.create_sheet("Infak harian")
    r = _kop_lembar(ws_h, "Infak harian", sub, 4)
    harian = []
    if not infak.empty:
        g = infak.groupby(infak["waktu"].dt.date)["nominal"].agg(["count", "sum"])
        harian = [[d, f"{['Senin','Selasa','Rabu','Kamis','Jumat','Sabtu','Ahad'][d.weekday()]}", int(n), int(s)]
                  for d, (n, s) in g.iterrows()]
    _tabel(ws_h, r, [("Tanggal", 16, TGL), ("Hari", 12, None), ("Kali infak", 13, "0"), ("Jumlah", 18, RP)],
           harian, {3: "sum", 4: "sum"}, kosong="Belum ada infak masuk.")
    ws_h.freeze_panes = f"A{r + 1}"
    _cetak(ws_h, r)

    # ------------------------------------------------------------ Pengeluaran
    ws_k = wb.create_sheet("Pengeluaran")
    r = _kop_lembar(ws_k, "Pengeluaran dan alokasi dana", sub, 5)
    kel = pengeluaran.sort_values("tanggal") if not pengeluaran.empty else pengeluaran
    ada_bukti = "bukti_teks" in kel.columns
    data_k = [[x.tanggal, x.peruntukan, x.kategori, int(x.nominal)] + ([x.bukti_teks] if ada_bukti else [])
              for x in kel.itertuples()] if not kel.empty else []
    kolom_k = [("Tanggal", 16, TGL), ("Peruntukan", 40, None), ("Kategori", 24, None), ("Nominal", 16, RP)]
    if ada_bukti:
        kolom_k.append(("Bukti", 42, None))
    akhir_k = _tabel(ws_k, r, kolom_k, data_k, {4: "sum"}, kosong="Belum ada pengeluaran.")
    ws_k.freeze_panes = f"A{r + 1}"
    _cetak(ws_k, r, lanskap=True)
    ref_keluar = f"Pengeluaran!D{akhir_k}" if data_k else "0"

    # ------------------------------------------------------------ Pengosongan kotak
    ws_p = wb.create_sheet("Pengosongan kotak")
    r = _kop_lembar(ws_p, "Pengosongan kotak", sub, 7)
    data_p = []
    for x in pengosongan:
        w = datetime.fromisoformat(x["waktu"])
        dihitung = x.get("dihitung")
        data_p.append([w.date(), w.time(), x.get("petugas", ""), int(x.get("tercatat") or 0),
                       "" if dihitung is None else int(dihitung),
                       0 if dihitung is None else int(dihitung) - int(x.get("tercatat") or 0), x.get("catatan", "")])
    akhir_p = _tabel(ws_p, r, [("Tanggal", 15, TGL), ("Jam", 9, JAM), ("Petugas", 20, None),
                               ("Tercatat sistem", 17, RP), ("Dihitung tangan", 17, RP), ("Selisih", 14, RP),
                               ("Catatan", 30, None)], data_p, {4: "sum", 5: "sum", 6: "sum"},
                     kosong="Kotak belum pernah dikosongkan lewat dashboard.")
    ws_p.freeze_panes = f"A{r + 1}"
    catat = akhir_p + 2
    ws_p.cell(row=catat, column=1, value="Selisih = hasil hitung tangan dikurangi isi yang tercatat sistem. "
              "Kalau hitung tangan diisi, angka itu yang dipakai sebagai infak sebenarnya.").font = F_PUDAR
    _cetak(ws_p, r, lanskap=True)
    ref_selisih = f"'Pengosongan kotak'!F{akhir_p}" if data_p else "0"

    # ------------------------------------------------------------ Ringkasan (lembar pertama)
    ws = wb.create_sheet("Ringkasan", 0)
    _kop_lembar(ws, f"Laporan kas infak {nama}", sub, 4)
    ws.column_dimensions["A"].width = 38
    ws.column_dimensions["B"].width = 20
    ws.column_dimensions["C"].width = 4
    ws.column_dimensions["D"].width = 30
    angka = [("Total infak masuk", f"={ref_infak}", "dari lembar Infak masuk"),
             ("Koreksi hitung tangan", f"={ref_selisih}", "selisih saat kotak dikosongkan"),
             ("Total infak", "=B5+B6", None),
             ("Sudah dialokasikan", f"={ref_keluar}", "dari lembar Pengeluaran"),
             ("Saldo kas infak", "=B7-B8", None),
             ("Isi kotak yang belum dikosongkan", isi_kotak, "masih di dalam kotak")]
    for i, (label, nilai, ket) in enumerate(angka):
        rr = 5 + i
        a, b, d = ws.cell(row=rr, column=1, value=label), ws.cell(row=rr, column=2, value=nilai), ws.cell(row=rr, column=4, value=ket)
        a.font, b.font, d.font = F_ISI, F_ISI, F_PUDAR
        a.alignment = Alignment(indent=1, vertical="center")
        b.alignment = Alignment(horizontal="right", vertical="center", indent=1)
        b.number_format = RP
        for c in (a, b):
            c.border = Border(bottom=TIPIS)
        ws.row_dimensions[rr].height = 22
        if label in ("Total infak", "Saldo kas infak"):
            for c in (a, b):
                c.font = Font(name="Calibri", size=12, bold=True, color=ZAMRUD)
                c.fill = ISI_EMAS if label == "Saldo kas infak" else ISI_TOTAL
                c.border = Border(top=ZAMRUD_TEBAL if label == "Saldo kas infak" else TIPIS, bottom=TIPIS)
            ws.row_dimensions[rr].height = 26

    rr = 13
    ws.cell(row=rr, column=1, value="Pengeluaran per kategori").font = F_BAGIAN
    per_kat = []
    if not pengeluaran.empty:
        g = pengeluaran[pengeluaran["nominal"] > 0].groupby("kategori")["nominal"].sum().sort_values(ascending=False)
        per_kat = [[k or "Tanpa kategori", int(v)] for k, v in g.items()]
    akhir_kat = _tabel(ws, rr + 1, [("Kategori", 38, None), ("Jumlah", 20, RP)], per_kat, {2: "sum"},
                       kosong="Belum ada pengeluaran.")
    ws.auto_filter.ref = None

    rr = akhir_kat + 3
    ws.cell(row=rr, column=1, value="Infak per bulan").font = F_BAGIAN
    per_bulan = []
    if not infak.empty:
        g = infak.groupby([infak["waktu"].dt.year, infak["waktu"].dt.month])["nominal"].agg(["count", "sum"])
        per_bulan = [[f"{BULAN[m - 1]} {y}", int(s)] for (y, m), (n, s) in g.iterrows()]
    _tabel(ws, rr + 1, [("Bulan", 38, None), ("Jumlah", 20, RP)], per_bulan, {2: "sum"}, kosong="Belum ada infak masuk.")
    ws.auto_filter.ref = None
    ws.column_dimensions["A"].width = 38
    ws.column_dimensions["B"].width = 20
    _cetak(ws, 5)
    ws.print_title_rows = None

    for lembar in wb.worksheets:
        lembar.sheet_properties.tabColor = ZAMRUD if lembar.title == "Ringkasan" else HIJAU
    wb.properties.title = f"Laporan kas infak {nama}"
    wb.properties.creator = "Kotak Amal Cerdas (besokkamis)"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
