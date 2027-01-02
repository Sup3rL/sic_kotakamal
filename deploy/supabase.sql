-- Kotak Amal Cerdas: database online di Supabase (paket Free).
-- Cara pakai: Supabase > project > SQL Editor > New query > tempel SELURUH isi file ini > Run.
-- Aman dijalankan ulang: yang sudah ada tidak dihapus dan data tidak hilang.
--
-- Isinya pengganti folder hasil/ di laptop:
--   kotak          1 baris: isi kotak, hasil foto terakhir, status sensor, perintah alarm (hasil/total.json dll.)
--   donasi         riwayat infak (hasil/log.txt)
--   mpu_log        riwayat gerakan kotak (hasil/mpu_log.txt), disimpan 7 hari
--   admin_log      aksi pengurus (hasil/admin_log.txt)
--   pengosongan    riwayat kosongkan kotak (hasil/pengosongan.json)
--   ragu           foto yang nominalnya perlu dicek pengurus (hasil/ragu/*.json)
--   koin           id koin yang sudah dicatat (supaya kiriman ulang ESP32 tidak dihitung dua kali)
--   langganan_push perangkat pengurus yang menerima notifikasi alarm (hasil/langganan_push.json)
--   simpanan       data dashboard: pengeluaran dan kategori (hasil/pengeluaran.json, hasil/kategori.json)
-- Foto (foto kamera, foto berkotak, foto ragu, bukti pengeluaran) disimpan di Storage, bucket "kotak" (privat).
--
-- Keamanan: semua tabel memakai Row Level Security tanpa policy, jadi kunci publik (anon/publishable) tidak
-- bisa membaca atau menulis apa pun. Hanya server (Vercel) dan dashboard (Streamlit) yang memegang secret key.

create sequence if not exists versi_data;

create table if not exists kotak (
  id int primary key default 1 check (id = 1),
  seq bigint not null default 0,
  status text not null default '-',
  total bigint not null default 0,
  terkumpul bigint not null default 0,
  mpu jsonb not null default '{"waktu": null, "label": null, "confidence": null}',
  fitur jsonb not null default '{}',
  isi_brankas jsonb not null default '{"persen": null, "waktu": null}',
  isi_koin jsonb not null default '{"persen": null, "waktu": null}',
  buzzer_mati boolean not null default false,
  buzzer_mati_sejak text,
  stop_pending_sejak text,
  stop_terakhir text,
  reset_terakhir text,
  alarm jsonb,
  money jsonb,
  foto text,
  diubah timestamptz not null default now()
);
insert into kotak (id) values (1) on conflict (id) do nothing;

create table if not exists donasi (
  id bigint generated always as identity primary key,
  waktu timestamp(0) not null,
  cam text not null default 'top',
  status text not null,
  nominal bigint not null default 0,
  jumlah_uang int not null default 0,
  deteksi text not null default '',
  baris text not null default ''
);
create index if not exists donasi_cam_id on donasi (cam, id);

create table if not exists mpu_log (
  id bigint generated always as identity primary key,
  waktu timestamp not null,
  label text,
  confidence double precision,
  fitur jsonb not null default '{}'
);
create index if not exists mpu_log_waktu on mpu_log (waktu);

create table if not exists admin_log (
  id bigint generated always as identity primary key,
  waktu timestamp(0) not null,
  aksi text not null
);

create table if not exists pengosongan (
  id bigint generated always as identity primary key,
  waktu text not null,
  tercatat bigint not null,
  dihitung bigint,
  selisih bigint,
  petugas text not null,
  catatan text not null default ''
);

create table if not exists ragu (
  nama text primary key,
  waktu text not null,
  cam text not null default 'top',
  tebakan bigint not null default 0,
  items jsonb not null default '[]',
  dicek boolean not null default false,
  nominal_cek bigint,
  dicek_pada text,
  versi bigint not null default nextval('versi_data')
);

create table if not exists koin (
  id text primary key,
  waktu timestamp not null,
  pulsa int not null,
  nominal int not null
);

create table if not exists langganan_push (
  endpoint text primary key,
  perangkat text not null default '',
  sejak text not null
);

create table if not exists simpanan (
  kunci text primary key,
  nilai jsonb not null,
  versi bigint not null default nextval('versi_data')
);

alter table kotak enable row level security;
alter table donasi enable row level security;
alter table mpu_log enable row level security;
alter table admin_log enable row level security;
alter table pengosongan enable row level security;
alter table ragu enable row level security;
alter table koin enable row level security;
alter table langganan_push enable row level security;
alter table simpanan enable row level security;

-- ------------------------------------------------------------------ fungsi (dipanggil lewat /rest/v1/rpc/...)
-- Semua perubahan angka (isi kotak, nomor hasil foto) terjadi di dalam database dalam satu langkah, jadi dua
-- kiriman yang datang bersamaan (koin dan uang kertas) tidak saling menimpa.

-- Rupiah seperti di server.py: 15000 -> Rp15.000
create or replace function rupiah(n bigint) returns text language sql immutable
set search_path = public as $$
  select 'Rp' || replace(to_char(coalesce(n, 0), 'FM999,999,999,999,990'), ',', '.')
$$;

-- POST /mpu/predict: catat gerakan, perbarui status sensor, ambil perintah "hentikan alarm" sekali saja.
create or replace function mpu_masuk(p_waktu text, p_label text, p_confidence double precision, p_fitur jsonb,
                                     p_isi int, p_isi_koin int)
returns jsonb language plpgsql set search_path = public as $$
declare
  k kotak;
begin
  insert into mpu_log (waktu, label, confidence, fitur) values (p_waktu::timestamp, p_label, p_confidence, p_fitur);
  select * into k from kotak where id = 1 for update;
  update kotak set
    mpu = jsonb_build_object('waktu', p_waktu, 'label', p_label, 'confidence', p_confidence),
    fitur = p_fitur,
    isi_brankas = case when p_isi between 0 and 100
                  then jsonb_build_object('persen', p_isi, 'waktu', p_waktu) else isi_brankas end,
    isi_koin = case when p_isi_koin between 0 and 100
               then jsonb_build_object('persen', p_isi_koin, 'waktu', p_waktu) else isi_koin end,
    stop_pending_sejak = null,
    diubah = now()
  where id = 1;
  return jsonb_build_object('buzzer_mati', k.buzzer_mati, 'stop_pending_sejak', k.stop_pending_sejak,
                            'alarm', k.alarm);
end $$;

-- POST /capture: catat hasil foto. p_lcd = foto dari kamera LCD (top): nomor hasil naik, isi kotak bertambah
-- kalau statusnya ok.
create or replace function hasil_foto(p_donasi jsonb, p_lcd boolean, p_money jsonb, p_foto text)
returns jsonb language plpgsql set search_path = public as $$
declare
  k kotak;
begin
  insert into donasi (waktu, cam, status, nominal, jumlah_uang, deteksi, baris)
  select waktu, cam, status, nominal, jumlah_uang, deteksi, baris
  from jsonb_populate_record(null::donasi, p_donasi);
  update kotak set
    seq = case when p_lcd then seq + 1 else seq end,
    status = case when p_lcd then p_donasi->>'status' else status end,
    total = case when p_lcd then (p_donasi->>'nominal')::bigint else total end,
    terkumpul = case when p_lcd and p_donasi->>'status' = 'ok'
                then terkumpul + (p_donasi->>'nominal')::bigint else terkumpul end,
    money = p_money,
    foto = p_foto,
    diubah = now()
  where id = 1
  returning * into k;
  return jsonb_build_object('seq', k.seq, 'terkumpul', k.terkumpul);
end $$;

-- POST /coin: satu koin dari CH-926. baru = false kalau id ini sudah pernah dicatat.
create or replace function koin_masuk(p_id text, p_pulsa int, p_nominal int, p_waktu text, p_donasi jsonb)
returns jsonb language plpgsql set search_path = public as $$
declare
  n int;
  t bigint;
begin
  insert into koin (id, waktu, pulsa, nominal) values (p_id, p_waktu::timestamp, p_pulsa, p_nominal)
  on conflict (id) do nothing;
  get diagnostics n = row_count;
  if n = 0 then
    select terkumpul into t from kotak where id = 1;
    return jsonb_build_object('baru', false, 'terkumpul', t);
  end if;
  if p_nominal > 0 then
    update kotak set terkumpul = terkumpul + p_nominal, diubah = now() where id = 1 returning terkumpul into t;
    insert into donasi (waktu, cam, status, nominal, jumlah_uang, deteksi, baris)
    select waktu, cam, status, nominal, jumlah_uang, deteksi, baris
    from jsonb_populate_record(null::donasi, p_donasi);
  else
    select terkumpul into t from kotak where id = 1;
  end if;
  return jsonb_build_object('baru', true, 'terkumpul', t);
end $$;

-- POST /admin/kosongkan: isi tercatat kembali ke 0, angka sebelumnya disimpan di pengosongan.
create or replace function kosongkan_kotak(p_waktu text, p_dihitung bigint, p_petugas text, p_catatan text)
returns jsonb language plpgsql set search_path = public as $$
declare
  t bigint;
  r pengosongan;
begin
  select terkumpul into t from kotak where id = 1 for update;
  update kotak set terkumpul = 0, diubah = now() where id = 1;
  insert into pengosongan (waktu, tercatat, dihitung, selisih, petugas, catatan)
  values (p_waktu, t, p_dihitung, case when p_dihitung is null then null else p_dihitung - t end, p_petugas,
          coalesce(p_catatan, ''))
  returning * into r;
  return jsonb_build_object('waktu', r.waktu, 'tercatat', r.tercatat, 'dihitung', r.dihitung,
                            'selisih', r.selisih, 'petugas', r.petugas, 'catatan', r.catatan);
end $$;

-- POST /admin/ragu/cek: hasil cek manual. kode 404 = foto tidak ada, 409 = sudah dicek.
-- nominal > 0 masuk ke isi kotak dan ke riwayat infak (status manual) pada waktu foto.
create or replace function cek_ragu(p_nama text, p_nominal bigint, p_dicek_pada text, p_cam text)
returns jsonb language plpgsql set search_path = public as $$
declare
  r ragu;
  t bigint;
  w timestamp;
  c text;
begin
  select * into r from ragu where nama = p_nama for update;
  if not found then
    return jsonb_build_object('kode', 404, 'pesan', 'foto tidak ditemukan');
  end if;
  if r.dicek then
    return jsonb_build_object('kode', 409, 'pesan', 'foto ini sudah dicek');
  end if;
  update ragu set dicek = true, nominal_cek = p_nominal, dicek_pada = p_dicek_pada,
                  versi = nextval('versi_data') where nama = p_nama;
  if p_nominal > 0 then
    update kotak set terkumpul = terkumpul + p_nominal, diubah = now() where id = 1;
    w := date_trunc('second', r.waktu::timestamp);
    c := coalesce(nullif(r.cam, ''), p_cam);
    insert into donasi (waktu, cam, status, nominal, jumlah_uang, deteksi, baris)
    values (w, c, 'manual', p_nominal, 0, 'dicek=' || p_nama,
            to_char(w, 'YYYY-MM-DD HH24:MI:SS') || ' | ' || to_char(w, 'HH24:MI:SS') || ' cam=' || c ||
            ' status=manual total=' || rupiah(p_nominal) || ' n=0 dicek=' || p_nama);
  end if;
  select terkumpul into t from kotak where id = 1;
  return jsonb_build_object('kode', 200, 'pesan', 'tersimpan', 'waktu', r.waktu, 'terkumpul', t);
end $$;

-- Dashboard: satu permintaan mengambil semua yang berubah sejak permintaan sebelumnya (hemat kuota Supabase).
create or replace function sinkron(p_mpu bigint, p_donasi bigint, p_log bigint, p_kosong bigint, p_versi bigint,
                                   p_cam text)
returns jsonb language sql stable set search_path = public as $$
  select jsonb_build_object(
    'kotak', (select to_jsonb(k) - 'alarm' from kotak k where id = 1),
    'mpu', coalesce((select jsonb_agg(to_jsonb(m) order by m.id)
                     from (select * from mpu_log where id > p_mpu order by id desc limit 600) m), '[]'),
    'donasi', coalesce((select jsonb_agg(jsonb_build_object('id', d.id, 'waktu', d.waktu, 'status', d.status,
                                                            'nominal', d.nominal, 'jumlah_uang', d.jumlah_uang,
                                                            'deteksi', d.deteksi) order by d.id)
                        from donasi d where d.id > p_donasi and d.cam = p_cam), '[]'),
    'log', coalesce((select jsonb_agg(to_jsonb(a) order by a.id)
                     from (select * from admin_log where id > p_log order by id desc limit 30) a), '[]'),
    'pengosongan', coalesce((select jsonb_agg(to_jsonb(p) order by p.id) from pengosongan p where p.id > p_kosong),
                            '[]'),
    'ragu', coalesce((select jsonb_agg(to_jsonb(r) order by r.versi) from ragu r where r.versi > p_versi), '[]'),
    'simpanan', coalesce((select jsonb_agg(to_jsonb(s) order by s.versi) from simpanan s where s.versi > p_versi),
                         '[]')
  )
$$;

-- Dashboard menyimpan pengeluaran/kategori: versi baru supaya dashboard lain ikut membaca.
create or replace function simpan_data(p_kunci text, p_nilai jsonb)
returns bigint language sql set search_path = public as $$
  insert into simpanan (kunci, nilai, versi) values (p_kunci, p_nilai, nextval('versi_data'))
  on conflict (kunci) do update set nilai = excluded.nilai, versi = excluded.versi
  returning versi
$$;

-- Fungsi hanya untuk server & dashboard (secret key), bukan untuk kunci publik.
revoke execute on all functions in schema public from public;
do $$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    execute 'revoke execute on all functions in schema public from anon, authenticated';
    execute 'revoke all on all tables in schema public from anon, authenticated';
    execute 'revoke all on all sequences in schema public from anon, authenticated';
  end if;
  if exists (select 1 from pg_roles where rolname = 'service_role') then
    execute 'grant execute on all functions in schema public to service_role';
    execute 'grant all on all tables in schema public to service_role';
    execute 'grant all on all sequences in schema public to service_role';
  end if;
end $$;

-- ------------------------------------------------------------------ penyimpanan foto
do $$
begin
  if exists (select 1 from information_schema.tables where table_schema = 'storage' and table_name = 'buckets') then
    insert into storage.buckets (id, name, public) values ('kotak', 'kotak', false) on conflict (id) do nothing;
  end if;
end $$;

notify pgrst, 'reload schema';
