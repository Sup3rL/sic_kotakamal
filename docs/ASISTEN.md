# Asisten "Tanya Kotak Amal"

Pengurus bertanya dengan bahasa sehari-hari, misalnya "minggu lalu dapat berapa?", lalu mendapat angka dari
catatan kotak. Logikanya ada di `asisten.py` dan siap dipanggil dari dashboard. **Dashboard belum memakainya.**

## Cara kerja

```text
Pertanyaan -> Gemini memilih intent dan periode -> Python menghitung dari catatan -> kalimat jawaban
Tombol cepat --------------------------------------^  (tanpa Gemini dan tanpa internet)
```

- Gemini tidak menghitung dan tidak melihat data infak. Yang dikirim hanya teks pertanyaan dan daftar intent.
- Pertanyaan dikirim dengan `store: false`. Pada paket gratis, Google menyatakan isi permintaan bisa dipakai untuk
  memperbaiki produknya, jadi beri tahu pengurus supaya tidak menulis nama atau data pribadi.
- Asisten hanya membaca. Ia tidak bisa mengubah nominal, pengeluaran, atau alarm.
- Alarm tetap diputuskan oleh model gerakan, bukan oleh asisten.

## Isi kunci API

1. Buat kunci di <https://aistudio.google.com/apikey>.
2. Salin `.streamlit/secrets.example.toml` menjadi `.streamlit/secrets.toml`, lalu isi `GEMINI_API_KEY`.
3. Coba dari root repository, dengan `server.py` menyala:

```bash
ai\.venv\Scripts\python asisten.py "minggu lalu dapat berapa?"
ai\.venv\Scripts\python asisten.py --cepat ringkasan minggu_ini
```

`secrets.toml` tidak ikut ke GitHub. Jangan menulis kunci langsung di kode. Kunci yang baru dibuat bisa ditolak
sekitar satu menit pertama.

## Pasang di dashboard

Tambahkan `import asisten` di atas `dashboard.py`, tempel fungsi ini di atas `halaman_utama()`, lalu panggil
`bagian_tanya()` di dalam `halaman_utama()`, misalnya setelah panel "Cek infak yang belum terbaca".

```python
@st.fragment
def bagian_tanya():
    st.markdown("### Tanya Kotak Amal")
    hasil = None
    for kolom, (tulisan, intent, periode) in zip(st.columns(len(asisten.TOMBOL_CEPAT)), asisten.TOMBOL_CEPAT):
        if kolom.button(tulisan, key=f"cepat_{intent}", width="stretch"):
            hasil = asisten.jawab(intent, periode, asisten.ambil_data(server_url()))
    with st.form("form_tanya", border=False):
        pertanyaan = st.text_input("Pertanyaan", max_chars=asisten.MAKS_HURUF,
                                   placeholder="mis. minggu lalu dapat berapa?")
        if st.form_submit_button("Tanya", type="primary"):
            with st.spinner("Membaca pertanyaan..."):
                kunci, model = asisten.baca_pengaturan()
                hasil = asisten.tanya(pertanyaan, asisten.ambil_data(server_url()), kunci, model)
    st.caption("Pertanyaan dibaca oleh Gemini. Jangan menulis nama atau data pribadi.")
    if hasil:
        st.session_state["hasil_tanya"] = hasil
    hasil = st.session_state.get("hasil_tanya")
    if hasil:
        (st.success if hasil["ok"] else st.warning)(hasil["jawaban"])
        if hasil["rentang"]:
            st.caption(f"Periode: {hasil['rentang']}")
```

Periode sebaiknya selalu ditampilkan, supaya salah tafsir langsung terlihat.

## Fungsi yang dipakai

| Fungsi | Kegunaan |
|---|---|
| `ambil_data(server)` | Membaca infak, foto ragu, dan status dari `server.py`, serta `hasil/pengeluaran.json` |
| `tanya(pertanyaan, data, kunci, model)` | Pertanyaan bebas, lewat Gemini |
| `jawab(intent, periode, data)` | Tombol cepat, tanpa Gemini |
| `baca_pengaturan()` | Kunci dan nama model dari environment atau `secrets.toml` |

`tanya()` dan `jawab()` mengembalikan `{"ok", "jawaban", "intent", "periode", "rentang"}`. Kalau ada gangguan, `ok`
bernilai `False` dan `jawaban` berisi pesan yang bisa langsung ditampilkan.

**Intent:** `ringkasan`, `total_infak`, `hari_terbanyak`, `pecahan_tersering`, `bandingkan`, `pengeluaran`,
`perlu_dicek`, `status_kotak`, `tidak_dikenal`.

**Periode:** `hari_ini`, `kemarin`, `minggu_ini`, `minggu_lalu`, `bulan_ini`, `bulan_lalu`, `semua`. Minggu dimulai
hari Senin. `bandingkan` memakai rentang yang sama panjang, misalnya Senin sampai Kamis ini dengan Senin sampai
Kamis lalu.

## Halaman jemaah

Batasi topiknya supaya pengeluaran, foto ragu, dan status kotak tidak ikut terbuka:

```python
asisten.tanya(pertanyaan, data, kunci, model, intent_boleh=asisten.INTENT_JEMAAH)
```

Panggil dari sisi server, jangan pernah menaruh kunci API di HTML atau JavaScript. Untuk halaman yang terbuka ke
internet, lebih aman hanya memakai tombol cepat, karena pertanyaan bebas dari siapa saja bisa menghabiskan kuota.

## Uji

```bash
ai\.venv\Scripts\python scripts/uji_asisten.py            # hitungan dan gangguan, tanpa internet
ai\.venv\Scripts\python scripts/uji_asisten.py --gemini   # + 40 pertanyaan ke Gemini, target 36 benar
```

Laporan uji Gemini ditulis ke `docs/hasil_uji/` dan bisa dipakai untuk bagian *Optional LLM Integration* di laporan.

## Batasan

- Yang dihitung adalah uang yang tercatat, bukan jumlah orang.
- Tanggal tertentu, "jumat kemarin", dan "3 bulan terakhir" belum didukung. Asisten akan meminta periode lain.
- Uang yang dicek manual hanya punya total, jadi tidak ikut hitungan pecahan tersering.
- `hasil/pengeluaran.json` dibaca dari laptop yang menjalankan asisten, bukan dari alamat server.
- Riwayat ikut hilang kalau data di-reset dengan `scripts/reset_data.py`.
