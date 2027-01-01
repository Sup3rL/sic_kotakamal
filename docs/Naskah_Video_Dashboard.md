# Naskah Video Penjelasan Dashboard — Smart Kotak Amal (Team BesokKamis)

> **Arsip.** Naskah Stage 3. Nama produk (sekarang infaQu) dan angka di dalamnya belum diperbarui.

Target durasi **±4 menit**. Video ini khusus menjelaskan dashboard pengurus (`dashboard.py`). Kolom "Layar" berisi
yang direkam, kolom "Aksi" berisi yang dilakukan saat merekam, dan kolom "Narasi" boleh dibaca bebas, tidak harus
kata per kata.

## Persiapan sebelum merekam

- [ ] `server.py` berjalan (Terminal 1), lalu dashboard dibuka di `http://localhost:8501` (Terminal 2).
- [ ] ESP32 utama dan ESP32-CAM menyala dan tersambung Wi-Fi. Kartu "Status kotak" menampilkan **Aman**, bukan "Menunggu data sensor".
- [ ] Sudah ada beberapa infak tercatat supaya banner, grafik 7 hari, dan tabel pengeluaran tidak kosong.
- [ ] Sisakan minimal satu foto di panel **Cek infak yang belum terbaca**. Kalau tidak ada, masukkan uang dengan posisi miring atau terlipat sampai model ragu.
- [ ] Siapkan uang kertas untuk demo infak dan kamera HP untuk merekam kotak (split screen).
- [ ] Zoom browser ±90% supaya banner dan tiga kartu atas muat dalam satu layar.
- [ ] Jangan tampilkan `secrets.h`, terminal yang memuat alamat IP, atau password Wi-Fi.

## Naskah

| Waktu | Bagian | Layar | Aksi | Narasi |
|---|---|---|---|---|
| 0:00–0:20 | Pembuka | Dashboard dari atas, utuh | Diam, biarkan halaman tampil | "Ini dashboard Smart Kotak Amal. Dashboard ini dibuat untuk pengurus masjid: semua informasi ada di satu halaman, bisa dibuka dari laptop atau HP selama satu jaringan Wi-Fi dengan server. Datanya diperbarui otomatis setiap detik lewat HTTP dari server, tanpa MQTT." |
| 0:20–0:50 | Banner infak | Banner hijau bergambar masjid | Arahkan kursor ke angka total, lalu ke baris "Hari ini" | "Yang paling atas adalah total infak terkumpul. Di bawahnya ada infak hari ini dan berapa kali orang berinfak. Kalau sebagian dana sudah dialokasikan, di sini juga tertulis sisa saldonya. Semua nominal ini berasal dari kamera di dalam kotak: setiap uang masuk difoto, lalu model YOLO membaca nominalnya." |
| 0:50–1:15 | Demo infak masuk | Split screen: kotak + banner | Masukkan satu lembar uang, tunggu angka bertambah | "Kita coba masukkan Rp10.000. Sensor IR mendeteksi uang, kamera memotret, server membaca nominalnya, dan beberapa detik kemudian total di dashboard bertambah. Infak ini juga muncul di daftar Aktivitas terakhir di bagian bawah." |
| 1:15–1:55 | Kartu Status kotak | Kartu "Status kotak" | Guncang kotak ±5 detik, lalu letakkan lagi | "Kartu ini menampilkan hasil model Random Forest yang membaca sensor MPU6050. Saat kotak diam statusnya Aman. Di bawahnya ada bacaan sensor: kemiringan, getaran, putaran, dan kapan data terakhir diterima. Sekarang saya guncang kotaknya. Status berubah merah menjadi Kotak diguncang, lengkap dengan pola buzzer dan tingkat keyakinan model. Alarm baru menyala kalau model yakin minimal 65% selama dua detik berturut-turut, jadi ketukan biasa tidak membuat alarm palsu. Setelah kotak diletakkan, status kembali Aman." |
| 1:55–2:10 | Kartu Isi kotak amal | Kartu bergambar tabung | Tunjuk persentase | "Kartu kedua menunjukkan seberapa penuh kotak, diukur sensor jarak VL53L0X. Warnanya hijau kalau masih lega, kuning kalau hampir penuh, dan merah kalau sudah waktunya dikosongkan." |
| 2:10–2:40 | Pengaturan Alarm | Kartu "Pengaturan Alarm" | Guncang kotak sampai buzzer bunyi, klik **Hentikan alarm**. Lalu geser toggle ke Off, kemudian kembalikan ke On | "Kalau alarm berbunyi dan ternyata itu pengurus sendiri, tombol Hentikan alarm mematikan buzzer dalam sekitar satu detik. Kalau kotak mau dipindah atau dibersihkan, alarm bisa dimatikan sementara dengan tombol ini. Buzzer diam, tapi setiap kejadian tetap dicatat. Setelah selesai, nyalakan lagi." |
| 2:40–3:05 | Cek infak yang belum terbaca | Buka panel "Cek infak yang belum terbaca" | Tunjuk foto, isi nominal, klik **Simpan hasil cek** | "Kadang uang masuk dalam posisi terlipat dan model tidak yakin membaca nominalnya. Uang seperti itu tidak langsung dihitung, tapi fotonya ditampilkan di sini beserta tebakan model. Pengurus cukup melihat foto, mengisi nominal yang benar, lalu menyimpannya. Nominal itu langsung masuk ke total infak. Kalau ternyata bukan uang, isi nol." |
| 3:05–3:35 | Pengeluaran & alokasi dana | Tabel pengeluaran + Ringkasan | Tambah satu baris (tanggal, peruntukan, kategori, nominal), klik **Simpan perubahan** | "Bagian ini untuk transparansi dana. Pengurus mencatat ke mana uang infak dipakai, misalnya bayar listrik atau santunan. Kategorinya bisa ditambah sendiri. Total pengeluaran tidak bisa melebihi infak yang terkumpul, jadi pencatatan tetap masuk akal. Di sebelah kanan ada ringkasan per kategori dan sisa dana yang masih bisa dialokasikan." |
| 3:35–4:00 | Riwayat & Aktivitas terakhir | Grafik "Gerakan 10 menit", lalu ganti ke "Infak 7 hari" | Arahkan kursor ke titik merah di grafik, lalu klik tombol "Infak 7 hari" | "Grafik riwayat menunjukkan gerakan kotak sepuluh menit terakhir. Warna titik adalah hasil prediksi model, jadi guncangan tadi terlihat jelas. Grafik kedua menampilkan infak tujuh hari terakhir. Di kanan, Aktivitas terakhir merangkum infak masuk, kejadian mencurigakan, dan tindakan pengurus secara berurutan." |
| 4:00–4:15 | Panel tambahan | Buka "Detail sensor", lalu "Foto deteksi terakhir" | Buka dan tutup tiap panel | "Untuk pengecekan teknis, Detail sensor menampilkan sepuluh fitur MPU6050 yang dipakai model, dan Foto deteksi terakhir menampilkan foto uang terakhir beserta hasil bacaan model." |
| 4:15–4:30 | Penutup | Scroll kembali ke atas | Diam | "Dengan dashboard ini, pengurus bisa memantau infak, keamanan kotak, dan pemakaian dana dari satu halaman secara real-time. Terima kasih." |

## Tips

- Rekam segmen 1:15–2:40 (status, isi, alarm) dalam satu take tanpa potongan supaya perubahan real-time terlihat jujur.
- Setelah mengguncang kotak, tunggu 2–3 detik sebelum menunjuk kartu status karena dashboard diperbarui tiap detik.
- Kalau ingin menunjukkan kondisi lain, lakukan juga **angkat** (beep berulang) dan **gulingkan** (bunyi terus) di segmen status, lalu tambah ±20 detik ke durasi.
- Pastikan angka di narasi (65%, dua detik, VL53L0X) sama dengan laporan. Kalau konfigurasi firmware berubah, sesuaikan narasinya.
