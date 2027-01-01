# Chatbot "Tanya Kotak Amal": panduan untuk Claude

File ini ditulis untuk Claude (atau AI coding lain) yang akan memasang chatbot ke dashboard. Baca seluruhnya
sebelum mengubah kode.

**Tugasmu:** hubungkan `asisten.py` ke tampilan dashboard. Logika AI dan hitungannya sudah selesai, jadi yang
dikerjakan hanya bagian tampilan. Jangan menulis ulang `asisten.py`.

## 1. Tentang proyek

Kotak Amal Cerdas adalah kotak amal masjid yang menghitung dan mencatat uang kertas (kamera + model YOLO) dan koin.
Fungsi utamanya **menghitung uang**. Alarm gerakan hanya pendukung. Data masuk ke `server.py`, lalu ditampilkan di
`dashboard.py` (Streamlit).

Chatbot ini membantu pengurus bertanya dengan bahasa sehari-hari, misalnya "minggu lalu dapat berapa?".

## 2. Cara kerja AI-nya

```text
Pertanyaan bebas -> Gemini memilih intent + periode -> Python menghitung dari catatan -> kalimat jawaban
Tombol cepat     -------------------------------------^ (tanpa Gemini, tanpa internet)
```

Contoh: "minggu lalu dapet brp" -> Gemini menjawab `{"intent": "total_infak", "periode": "minggu_lalu"}` -> Python
menjumlahkan catatan -> "Infak minggu lalu Rp70.000 dari 2 catatan."

- Model: Gemini 3.5 Flash-Lite, dipanggil lewat REST dengan `requests`. Tidak perlu memasang SDK.
- Gemini **tidak pernah menulis angka**. Kalau ia salah menebak maksud, jawabannya bisa tidak nyambung, tapi angkanya
  tetap dari catatan asli.
- Ini bukan model yang dilatih sendiri. Model ML proyek ini tetap YOLO (uang) dan Random Forest (gerakan). LLM hanya
  fitur tambahan, sesuai panduan SIC yang menyebut LLM opsional.

**Intent:** `ringkasan`, `total_infak`, `hari_terbanyak`, `pecahan_tersering`, `bandingkan`, `pengeluaran`,
`perlu_dicek`, `status_kotak`, dan `tidak_dikenal` untuk pertanyaan di luar topik.

**Periode:** `hari_ini`, `kemarin`, `minggu_ini`, `minggu_lalu`, `bulan_ini`, `bulan_lalu`, `semua`. Periode lain
menjadi `tidak_didukung`, lalu pengguna diminta memilih yang tersedia.

## 3. File yang dibutuhkan

| File | Isi |
|---|---|
| `asisten.py` (root) | Seluruh logika. Hanya di-import |
| `scripts/uji_asisten.py` | Uji otomatis |
| `.streamlit/secrets.example.toml` | Contoh tempat kunci API |
| `docs/ASISTEN.md` | Penjelasan fungsi untuk manusia |

Kalau `asisten.py` belum ada di repo, **berhenti dan minta file itu** ke pemilik proyek. Jangan membuat versi sendiri.

## 4. Aturan yang tidak boleh dilanggar

1. Jangan biarkan Gemini menghitung, menulis angka, atau menyusun kalimat jawaban.
2. Jangan mengirim data infak, pengeluaran, atau foto ke Gemini. Yang dikirim hanya teks pertanyaan.
3. Chatbot hanya membaca. Jangan memberi kemampuan mengubah nominal, pengeluaran, atau alarm.
4. Kunci API hanya di `.streamlit/secrets.toml` atau environment `GEMINI_API_KEY`. Jangan menulisnya di kode, HTML,
   JavaScript, log, atau commit. Jangan meminta pengguna menempelkan kunci di chat.
5. Dashboard dan tombol cepat harus tetap jalan tanpa internet dan tanpa kunci.
6. Selalu tampilkan `rentang` di bawah jawaban, supaya salah tafsir periode langsung terlihat.
7. Jangan mengganti data yang gagal dibaca dengan Rp0. Tampilkan `jawaban` apa adanya.
8. Jangan meng-import `dashboard.py` dari file lain, karena halamannya langsung berjalan saat di-import.

## 5. Fungsi yang dipakai

```python
import asisten

data = asisten.ambil_data("http://127.0.0.1:8000")        # baca server.py dan hasil/pengeluaran.json
kunci, model = asisten.baca_pengaturan()                  # kunci bisa None
hasil = asisten.tanya("minggu lalu dapat berapa?", data, kunci, model)   # lewat Gemini
hasil = asisten.jawab("ringkasan", "minggu_ini", data)                   # tombol cepat
```

`tanya()` dan `jawab()` mengembalikan dict yang sama:

| Kunci | Isi |
|---|---|
| `ok` | `True` kalau terjawab, `False` kalau ditolak atau ada gangguan |
| `jawaban` | Kalimat yang langsung ditampilkan, termasuk saat gagal |
| `intent`, `periode` | Hasil pilihan, bisa `None` |
| `rentang` | Tanggal yang dihitung, bisa kosong |

Gangguan Gemini (kunci kosong, kuota habis, internet mati, lewat 8 detik) dan data yang tidak terbaca sudah ditangani
dan menjadi pesan di `jawaban`.

## 6. Langkah pemasangan di `dashboard.py`

1. Tambahkan `import asisten` di bagian import.
2. Tempel fungsi ini di atas `def halaman_utama():`.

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

3. Panggil `bagian_tanya()` di dalam `halaman_utama()`, setelah panel "Cek infak yang belum terbaca".
   Jangan menaruhnya di dalam fragment yang memakai `run_every`, supaya teks yang sedang diketik tidak terganggu.
4. Tampilannya boleh disesuaikan dengan gaya dashboard, asalkan aturan di bagian 4 tetap dipenuhi.

**Kalau dashboard-nya bukan Streamlit**, panggil `asisten.py` dari sisi server lewat satu endpoint. Jangan memanggil
Gemini dari browser, karena kuncinya akan terlihat.

**Kalau dipasang di halaman jemaah**, batasi topiknya supaya pengeluaran dan status kotak tidak terbuka:

```python
asisten.tanya(pertanyaan, data, kunci, model, intent_boleh=asisten.INTENT_JEMAAH)
asisten.jawab(intent, periode, data, intent_boleh=asisten.INTENT_JEMAAH)
```

Tombol `ringkasan` dan `perlu_dicek` akan ditolak di halaman jemaah, jadi siapkan daftar tombol sendiri. Untuk halaman
yang terbuka ke internet, lebih aman hanya memakai tombol, karena pertanyaan bebas bisa menghabiskan kuota.

## 7. Kunci API

Pemilik proyek yang mengisi kuncinya sendiri: salin `.streamlit/secrets.example.toml` menjadi
`.streamlit/secrets.toml`, lalu isi `GEMINI_API_KEY`. File itu sudah ada di `.gitignore`. Pemasangan bisa dikerjakan
dan diuji dulu tanpa kunci lewat tombol cepat.

## 8. Cara memeriksa hasilnya

```bash
ai\.venv\Scripts\python scripts/uji_asisten.py            # harus lolos semua, tanpa internet
ai\.venv\Scripts\python scripts/uji_asisten.py --gemini   # butuh kunci, sekitar 4 menit, target 36 dari 40
```

Lalu jalankan `server.py` dan dashboard, dan pastikan:

- [ ] Keempat tombol cepat menjawab tanpa kunci dan tanpa internet.
- [ ] Tanpa kunci, tombol **Tanya** menampilkan "Kunci API Gemini belum diisi", bukan error.
- [ ] Saat `server.py` mati, muncul "tidak bisa dibaca", bukan Rp0.
- [ ] Angka "hari ini" sama dengan angka infak hari ini di dashboard.
- [ ] "Siapa presiden Indonesia?" dan "matikan alarmnya" ditolak (butuh kunci).
- [ ] Kunci API tidak muncul di `git diff`.

## 9. Status dan batasan

- Uji hitungan dan gangguan sudah lolos dengan data contoh. **Uji dengan Gemini asli belum dilakukan**, karena
  kuncinya belum diisi. Jangan menulis angka akurasi chatbot sebelum uji itu dijalankan.
- Sapaan seperti "assalamualaikum" masih dijawab sebagai pertanyaan di luar topik.
- Tanggal tertentu, "jumat kemarin", dan "3 bulan terakhir" belum didukung.
- Yang dihitung adalah uang yang tercatat, bukan jumlah orang. Riwayat alarm belum bisa ditanyakan.
- Uang yang dicek manual hanya punya total, jadi tidak ikut hitungan pecahan tersering.
- `hasil/pengeluaran.json` dibaca dari komputer yang menjalankan dashboard, bukan dari alamat server.

Commit dan push dikerjakan pemilik repo, kecuali ia memintamu.
