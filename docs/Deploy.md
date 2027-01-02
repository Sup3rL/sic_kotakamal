# Deploy online (gratis, tanpa kartu)

Setelah deploy, kotak amal dan dashboard bisa dipakai dari mana saja, tanpa laptop yang menyala.

| Bagian | Layanan gratis | Isinya |
| --- | --- | --- |
| Database + foto | Supabase (Free) | semua yang dulu ada di folder `hasil/` |
| Server AI untuk ESP32 | Vercel (Hobby) | `server.py` lewat `api/index.py`: deteksi uang, koin, alarm, notifikasi |
| Dashboard DKM dan jemaah | Streamlit Community Cloud | `dashboard.py` dan `dashboard_jamaah.py` |

Mode laptop tetap bisa dipakai seperti biasa. Mode online aktif hanya kalau alamat dan kunci Supabase diisi.

**Kunci dan password tidak boleh ditulis di kode, di chat, atau di-commit.** Tempelkan hanya di kolom pengaturan
masing-masing layanan (Environment Variables di Vercel, Secrets di Streamlit) dan di `.streamlit/secrets.toml` di
laptop, yang tidak ikut ter-commit.

## 1. Supabase (database)

1. Buka supabase.com, lalu masuk dengan GitHub. Klik **New project**, beri nama (misalnya `kotakamal`), buat
   *database password* (simpan di tempat aman), pilih region **Southeast Asia (Singapore)**, lalu klik
   **Create new project**. Tunggu sekitar 2 menit.
2. Di menu kiri, buka **SQL Editor** lalu **New query**. Tempel **seluruh** isi `deploy/supabase.sql`, lalu
   klik **Run**. Hasilnya harus "Success". File ini aman dijalankan ulang.
3. Buka **Project Settings → API Keys** dan catat dua hal:
   - **Project URL**, contoh `https://abcdxyz.supabase.co`
   - **Secret key** (`sb_secret_...`). Kalau yang ada hanya kunci lama, pakai `service_role`.
     Jangan pakai `anon` atau `publishable`, karena tabel dikunci untuk kunci publik.

## 2. Pindahkan data lama dari laptop (boleh dilewati)

Tambahkan bagian ini ke `.streamlit/secrets.toml` di laptop:

```toml
[supabase]
url = "https://abcdxyz.supabase.co"
kunci = "sb_secret_..."
```

Lalu jalankan dari folder `sic_kotakamal`:

```bash
ai\.venv\Scripts\python scripts\pindah_ke_awan.py      # Windows (PowerShell)
ai/.venv/Scripts/python scripts/pindah_ke_awan.py      # Git Bash
```

Skrip ini memindahkan riwayat infak, isi kotak, aksi pengurus, riwayat pengosongan, foto ragu, pengeluaran,
kategori, dan foto bukti. Skrip menolak berjalan kalau Supabase sudah berisi data, supaya tidak tercatat dua kali.

Selama bagian `[supabase]` ada di `secrets.toml` laptop, `server.py` dan dashboard di laptop juga membaca dan
menulis ke Supabase. Kalau mau kembali ke folder `hasil/`, hapus bagian itu.

## 3. Vercel (server untuk ESP32)

1. Buka vercel.com dan masuk dengan GitHub. Klik **Add New → Project**. Kalau repo organisasi belum muncul, klik
   **Adjust GitHub App Permissions**, lalu izinkan organisasi `besokkamis-sic8` (harus akun Owner organisasi).
2. Pilih `besokkamis-sic8/sic_kotakamal`, lalu klik **Import**.
3. Isi **Framework Preset** dengan **Other**. Root Directory tetap `./`.
4. Buka **Environment Variables** dan tambahkan tiga variabel:
   - `SUPABASE_URL`: Project URL dari langkah 1
   - `SUPABASE_KEY`: secret key dari langkah 1
   - `PENGURUS_TOKEN`: nilai `token` di bagian `[pengurus]` pada `.streamlit/secrets.toml` laptop
     (dibuat `scripts/atur_password.py`)
5. Klik **Deploy** dan tunggu sampai selesai (sekitar 2–4 menit, karena model AI ikut dipasang).
6. Buka `https://<nama-project>.vercel.app/cek`. Semua baris harus baik:

   ```json
   {"server": "online", "database": "terhubung (...)", "model_uang": "siap",
    "token_pengurus": "terpasang", "notifikasi": "0 perangkat pengurus terdaftar"}
   ```

   Kalau ada baris yang menulis `GAGAL`, baca pesannya. Biasanya ada variabel yang salah ketik. Setelah
   membetulkan variabel, jalankan **Deployments → ⋯ → Redeploy**.

Setelah ini setiap `git push` ke `main` otomatis memperbarui server.

## 4. Streamlit Community Cloud (dashboard)

Dashboard DKM:

1. Buka share.streamlit.io dan masuk dengan GitHub. Klik **Create app**, lalu pilih **Deploy a public app from
   GitHub**.
2. Isi Repository `besokkamis-sic8/sic_kotakamal`, Branch `main`, dan Main file path `dashboard.py`. App URL boleh
   diisi, misalnya `kotakamal-dkm`.
3. Buka **Advanced settings → Secrets**, lalu tempel isi berikut. Nilainya disalin dari `.streamlit/secrets.toml`
   laptop dan alamat Vercel.

   ```toml
   server = "https://<nama-project>.vercel.app"
   GEMINI_API_KEY = "..."            # opsional, untuk chatbot
   GEMINI_MODEL = "gemini-3.5-flash-lite"

   [pengurus]
   password_hash = "..."
   token = "..."

   [supabase]
   url = "https://abcdxyz.supabase.co"
   kunci = "sb_secret_..."
   ```

4. Klik **Deploy**.

Dashboard jemaah: ulangi langkah yang sama dengan Main file path `dashboard_jamaah.py` (misalnya
`kotakamal-jemaah`). Secrets-nya cukup `server` dan `[supabase]`, tanpa `[pengurus]` dan tanpa Gemini.

Paket yang dipasang Streamlit ada di `requirements.txt` di folder utama. Paket untuk Vercel ada di
`api/requirements.txt`.

## 5. ESP32 ke server online

1. Flash ulang **esp32_main** dengan firmware terbaru. Dengan server HTTPS, firmware ini mengirim data gerakan
   tiap 5 detik saat kotak diam dan tiap detik saat kotak digerakkan, supaya hemat kuota Vercel. Firmware
   esp32_cam tidak perlu di-flash ulang.
2. Ganti alamat server di kedua papan tanpa flash:
   - ESP32 utama: ketik `w` di Serial Monitor, lalu buka halaman pengaturan di HP.
   - ESP32-CAM: ketik `wifi`, lalu buka halaman pengaturan di HP.

   Isi **Alamat server** dengan `<nama-project>.vercel.app`, tanpa `https://`. HTTPS dipakai otomatis.
3. Di Serial Monitor ESP32 utama akan muncul `[NET] server https://... (HTTPS)`.

## 6. Notifikasi alarm di HP pengurus

Alamat server berubah, jadi setiap HP pengurus perlu mengaktifkan notifikasi lagi. Buka dashboard DKM online,
masuk, lalu tekan **Aktifkan notifikasi di perangkat ini** di panel Alarm.

## Batas paket gratis

- **Vercel Hobby**: 1 juta permintaan per bulan. Kotak amal memakai sekitar 600 ribu. Dashboard tidak
  memakai kuota ini karena membaca Supabase langsung. Kalau batas terlampaui, Vercel menghentikan server sampai
  bulan berikutnya, jadi jangan menambah papan ESP32 lain ke server yang sama.
- **Supabase Free**: database 500 MB (riwayat gerakan otomatis dibuang setelah 7 hari), foto 1 GB, dan
  5 GB data keluar per bulan. Project dijeda kalau 7 hari tidak dipakai. Selama kotak menyala, project tetap
  aktif. Kalau sempat dijeda, buka Supabase lalu klik **Restore project** (gratis).
- **Streamlit Community Cloud**: aplikasi tidur kalau 12 jam tidak dibuka. Saat dibuka lagi, klik tombol
  bangunkan dan tunggu sekitar 1 menit. Notifikasi alarm di HP tetap jalan walau dashboard sedang tidur,
  karena dikirim oleh server di Vercel.
