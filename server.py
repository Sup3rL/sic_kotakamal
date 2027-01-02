"""Server AI Kotak Amal: deteksi uang dari foto dan klasifikasi MPU dari HTTP.

Endpoint HTTP (port 8000):
    POST /capture?cam=top   <- dari ESP32-CAM (firmware/esp32_cam/esp32_cam.ino)
    POST /mpu/predict       <- fitur MPU6050 per detik dari ESP32 main + label hasil model di ESP32 ("isi_brankas" persen, opsional)
                               dan "isi_koin" persen, opsional
    POST /coin              <- koin dari CH-926 lewat ESP32 main: {"id", "pulsa", "nominal"}
    GET  /mpu/latest        -> prediksi MPU terbaru
    GET  /mpu/history       -> riwayat prediksi MPU + fitur (untuk dashboard Streamlit)
    GET  /donasi/history    -> riwayat deteksi uang dari hasil/log.txt (untuk dashboard Streamlit)
    GET  /pengosongan       -> riwayat pengosongan kotak
    GET  /push/kunci        -> kunci publik VAPID untuk berlangganan notifikasi alarm (Web Push)
    POST /push/daftar       <- {"langganan": PushSubscription, "perangkat": "..."} dari dashboard pengurus
    POST /push/hapus        <- {"endpoint": "..."} saat notifikasi dimatikan di perangkat itu
    GET  /alarm/status      -> status alarm terkini, dibaca service worker saat menerima push
    POST /admin/kosongkan?petugas=..&dihitung=..&catatan=..
                            -> isi kotak dikeluarkan pengurus: isi tercatat kembali ke Rp0, riwayat disimpan.
                               Total infak keseluruhan tidak hilang (dashboard menjumlahkan riwayat ini).

Kontrol dari Panel Pengurus (dashboard Streamlit):
    GET  /admin/state                  -> status buzzer (nyala/mati), waktu stop/reset terakhir, log aksi
    POST /admin/buzzer/stop            -> hentikan alarm yang sedang bunyi (bunyi lagi kalau kotak
                                          masih digerakkan)
    POST /admin/buzzer/mute?on=1|0     -> matikan buzzer (on=1) sampai dinyalakan lagi (on=0)
    GET  /ragu                         -> daftar foto yang nominalnya ragu (perlu dicek manual)
    GET  /ragu/foto?nama=<nama>        -> foto berkotak untuk dicek
    POST /admin/ragu/cek?nama=<nama>&nominal=<rupiah>
                                       -> simpan hasil cek manual; nominal > 0 ditambahkan ke total infak
                                          (dicatat di log.txt dengan status=manual), 0 = bukan uang
Perintah buzzer dikirim ke ESP32 main lewat balasan POST /mpu/predict, field "buzzer":
    "normal" | "mute" (buzzer dimatikan dari dashboard) | "stop" (sekali, lalu kembali normal)

Setiap foto masuk langsung dideteksi:
    - photos/<cam>/<waktu>.jpg     foto asli
    - hasil/<cam>/<waktu>.jpg      foto berkotak (label + confidence)
    - hasil/log.txt                ringkasan per deteksi (terminal juga menampilkan)
    - hasil/latest.json            hasil deteksi terakhir (untuk dashboard/browser)
    - hasil/total.json             total terkumpul (untuk LCD di ESP32 main)
    - hasil/mpu_log.txt            riwayat prediksi MPU
    - hasil/ragu/<waktu>.jpg/.json foto yang nominalnya ragu + status cek manual pengurus
    - hasil/admin.json             waktu reset data terakhir (ditulis scripts/reset_data.py)
    - hasil/admin_log.txt          log aksi pengurus (hentikan alarm, alarm on/off, kosongkan kotak)
    - hasil/pengosongan.json       riwayat pengosongan kotak (isi tercatat, hasil hitung manual, petugas)

LCD di ESP32 main membaca GET /lcd  ->  "seq;status;total;terkumpul"   mis. "12;ok;10000;150000"
    seq        naik 1 tiap foto dari kamera LCD_CAM (ESP32 tahu ada hasil baru)
    terkumpul  jumlah semua hasil berstatus "ok" (tersimpan di hasil/total.json)

Jalankan (dari folder ai/, pakai venv AI):
    .venv/bin/python ../server.py            # Linux
    .venv/Scripts/python ../server.py        # Windows

Browser: http://localhost:8000  -> foto terakhir + hasil deteksi terakhir.
"""
import html
import json
import random
import re
import socket
import sys
import threading
from collections import deque
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

try:   # model gerakan cadangan untuk firmware lama (di server online tidak dipasang: label dari ESP32)
    from ai.mpu6050.predict import load_bundle as load_mpu_bundle, predict_features as predict_mpu_features  # noqa: E402
except ImportError:
    load_mpu_bundle = predict_mpu_features = None
import awan  # noqa: E402  (server online: data di Supabase, bukan di folder hasil/)
import notif_web  # noqa: E402  (notifikasi alarm ke semua perangkat pengurus lewat Web Push)
import kunci_pengurus  # noqa: E402  (token perintah pengurus; dibuat scripts/atur_password.py)

# Server online (Vercel): SUPABASE_URL + SUPABASE_KEY diisi. Tiap permintaan bisa dilayani mesin yang berbeda,
# jadi semua keadaan (isi kotak, alarm, perintah pengurus) dibaca dan ditulis ke Supabase, bukan ke memori.
# Tanpa itu (laptop): semuanya seperti biasa, di memori + folder hasil/.
AWAN = awan.aktif()
if AWAN:
    awan.atur_zona()

PORT = 8000
PHOTO_DIR = HERE / "photos"
OUT_DIR = HERE / "hasil"
LOG_FILE = OUT_DIR / "log.txt"
MPU_LOG_FILE = OUT_DIR / "mpu_log.txt"
TOTAL_FILE = OUT_DIR / "total.json"
ADMIN_FILE = OUT_DIR / "admin.json"
ADMIN_LOG_FILE = OUT_DIR / "admin_log.txt"
RAGU_DIR = OUT_DIR / "ragu"
PENGOSONGAN_FILE = OUT_DIR / "pengosongan.json"
NAMA_FOTO = re.compile(r"^\d{8}_\d{6}_\d{3}$")   # nama file dari /capture, mis. 20261203_210512_123
STOP_VALID_S = 30   # perintah "hentikan alarm" hangus kalau ESP32 tidak mengambilnya dalam 30 detik
LCD_CAM = "top"   # hanya kamera ini yang dihitung (kalau nanti ada "side", donasi tidak terhitung dobel)
# Model uang kertas saja (7 kelas k1000..k100000); koin dibaca CH-926, masuk lewat POST /coin.
# uang_kertas_kotak_v3 = dilatih lagi dengan 413 foto primer dari kotak (photos/top); v2 disimpan sebagai cadangan.
MONEY_MODEL = HERE / "ai" / "money" / "models" / "uang_kertas_kotak_v3.onnx"

_lock = threading.Lock()
_mpu_lock = threading.Lock()
lcd_state = {"seq": 0, "status": "-", "total": 0, "terkumpul": 0}
mpu_state = {"waktu": None, "label": None, "confidence": None}
vault_state = {"persen": None, "waktu": None}   # isi tempat uang kertas dari VL53L0X (dikirim bersama fitur MPU)
coin_vault_state = {"persen": None, "waktu": None}   # isi tempat koin dari VL53L0X kedua
coin_ids = deque(maxlen=500)   # id koin yang sudah dicatat: kiriman ulang dari ESP32 tidak dihitung dua kali
NOMINAL_KOIN = (100, 200, 500, 1000)
mpu_features = {}
mpu_history = deque(maxlen=600)   # ±10 menit @1 Hz, terbaru di depan
web_push = notif_web.WebPush(awan=AWAN)
pantau_alarm = notif_web.PantauAlarm(bangunkan=web_push.kirim_semua)
_admin_lock = threading.Lock()
_ragu_lock = threading.Lock()
_kosong_lock = threading.Lock()
# buzzer_mati sengaja tidak disimpan ke file: kalau server restart, buzzer kembali nyala (aman).
admin_state = {"buzzer_mati": False, "buzzer_mati_sejak": None,
               "stop_pending_sejak": None, "stop_terakhir": None, "reset_terakhir": None}
HTML_HISTORY_ROWS = 15

MPU_FEATURE_KEYS = (
    "mean_x", "mean_y", "mean_z",
    "std_x", "std_y", "std_z",
    "acc_max", "acc_min", "gyro_max", "gyro_mean",
)


def load_total():
    try:
        d = json.loads(TOTAL_FILE.read_text(encoding="utf-8"))
        lcd_state["seq"] = int(d.get("seq", 0))
        lcd_state["terkumpul"] = int(d.get("terkumpul", 0))
    except (OSError, ValueError):
        pass


def load_admin():
    try:
        d = json.loads(ADMIN_FILE.read_text(encoding="utf-8"))
        admin_state["reset_terakhir"] = d.get("reset_terakhir")
    except (OSError, ValueError):
        pass


def append_admin_log(text):
    if AWAN:
        awan.tambah("admin_log", {"waktu": f"{now():%Y-%m-%d %H:%M:%S}", "aksi": text})
        return
    ADMIN_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with ADMIN_LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(f"{now():%Y-%m-%d %H:%M:%S} | {text}\n")


def read_admin_log(limit=30):
    if AWAN:
        return [{"waktu": r["waktu"], "aksi": r["aksi"]}
                for r in awan.pilih("admin_log", select="waktu,aksi", order="id.desc", limit=limit)]
    try:
        lines = ADMIN_LOG_FILE.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    rows = []
    for line in lines[-limit:]:
        waktu, _, aksi = line.partition(" | ")
        if aksi:
            rows.append({"waktu": waktu.replace(" ", "T"), "aksi": aksi})
    return rows[::-1]


def admin_snapshot():
    if AWAN:
        k = awan.kotak()
        lcd_state["terkumpul"] = int(k.get("terkumpul") or 0)   # handler membaca isi kotak dari lcd_state
        return awan.admin_dari_kotak(k)
    with _admin_lock:
        d = dict(admin_state)
    d["stop_pending"] = d.pop("stop_pending_sejak") is not None
    return d


KELAS_MPU = ("Diangkat", "Diguncang", "Normal", "Terguling")


def label_dari_esp32(features):
    """Label + keyakinan yang sudah dihitung ESP32 (firmware dengan mpu_model.h), atau None kalau tidak ada
    atau tidak masuk akal (dihitung ulang di server)."""
    label, yakin = features.get("label"), features.get("confidence")
    if label not in KELAS_MPU or isinstance(yakin, bool) or not isinstance(yakin, (int, float)):
        return None
    if not 0.0 <= float(yakin) <= 1.0:
        return None
    return {"label": label, "confidence": float(yakin)}


def buzzer_command():
    """Perintah buzzer untuk ESP32 main, dikirim di balasan POST /mpu/predict."""
    with _admin_lock:
        if admin_state["buzzer_mati"]:
            admin_state["stop_pending_sejak"] = None
            return "mute"
        sejak = admin_state["stop_pending_sejak"]
        if sejak is not None:
            admin_state["stop_pending_sejak"] = None
            if (now() - datetime.fromisoformat(sejak)).total_seconds() <= STOP_VALID_S:
                return "stop"
    return "normal"


POLA_LOG = re.compile(r"^(\S+ \S+) \| \S+ cam=(\S+) status=(\S+) total=Rp([\d.]+) n=(\d+)\s*(.*)$")


def donasi_dari_baris(line):
    """Satu baris log.txt -> baris tabel donasi di Supabase (kolom sama dengan hasil parse_money_log)."""
    m = POLA_LOG.match(line.strip())
    if not m:
        raise ValueError(f"baris log tidak dikenal: {line}")
    return {"waktu": m[1], "cam": m[2], "status": m[3], "nominal": int(m[4].replace(".", "")),
            "jumlah_uang": int(m[5]), "deteksi": m[6], "baris": line}


def parse_money_log():
    """hasil/log.txt -> list donasi. Contoh baris:
    2026-12-02 02:10:12 | 02:10:12 cam=top status=ok total=Rp10.000 n=1 k10000@0.93"""
    if AWAN:
        return awan.jawab("/donasi/history")
    try:
        lines = LOG_FILE.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return []
    pat = POLA_LOG
    rows = []
    for line in lines:
        m = pat.match(line.strip())
        if m and m[2] == LCD_CAM:
            rows.append({"waktu": m[1].replace(" ", "T"), "status": m[3],
                         "nominal": int(m[4].replace(".", "")), "jumlah_uang": int(m[5]), "deteksi": m[6]})
    return rows


def simpan_ragu(nama, ts, cam, items, gambar):
    """Foto berstatus ragu disimpan terpisah agar pengurus bisa mengecek nominalnya sendiri."""
    if AWAN:
        if gambar is not None:
            import cv2
            ok, jpg = cv2.imencode(".jpg", gambar)
            if ok:
                awan.unggah(f"ragu/{nama}.jpg", jpg.tobytes())
        awan.tambah("ragu", {"nama": nama, "waktu": ts.isoformat(), "cam": cam,
                             "tebakan": sum(int(d.get("nominal", 0)) for d in items),
                             "items": [{k: d.get(k) for k in ("kelas", "nominal", "confidence")} for d in items]},
                    on_conflict="nama", abaikan=True)
        return
    RAGU_DIR.mkdir(parents=True, exist_ok=True)
    if gambar is not None:
        import cv2
        cv2.imwrite(str(RAGU_DIR / f"{nama}.jpg"), gambar)
    tebakan = sum(int(d.get("nominal", 0)) for d in items)
    meta = {"nama": nama, "waktu": ts.isoformat(), "cam": cam, "tebakan": tebakan,
            "items": [{k: d.get(k) for k in ("kelas", "nominal", "confidence")} for d in items],
            "dicek": False, "nominal_cek": None, "dicek_pada": None}
    (RAGU_DIR / f"{nama}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")


def daftar_ragu():
    if AWAN:
        return awan.jawab("/ragu")
    rows = []
    for f in sorted(RAGU_DIR.glob("*.json"), reverse=True) if RAGU_DIR.exists() else []:
        try:
            rows.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return rows


def cek_ragu(nama, nominal):
    """Simpan hasil cek manual. Mengembalikan (kode HTTP, pesan)."""
    if not NAMA_FOTO.match(nama or ""):
        return 400, "nama foto tidak valid"
    if nominal < 0 or nominal > 100_000_000:
        return 400, "nominal tidak valid"
    if AWAN:
        r = awan.rpc("cek_ragu", p_nama=nama, p_nominal=nominal, p_dicek_pada=now().isoformat(timespec="seconds"),
                     p_cam=LCD_CAM)
        if r["kode"] != 200:
            return r["kode"], r["pesan"]
        lcd_state["terkumpul"] = int(r["terkumpul"])
        if nominal == 0:
            append_admin_log(f"Foto {datetime.fromisoformat(r['waktu']):%H.%M} dicek manual: bukan uang")
        return 200, "tersimpan"
    f = RAGU_DIR / f"{nama}.json"
    with _ragu_lock:
        try:
            meta = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return 404, "foto tidak ditemukan"
        if meta.get("dicek"):
            return 409, "foto ini sudah dicek"
        meta.update(dicek=True, nominal_cek=nominal, dicek_pada=now().isoformat(timespec="seconds"))
        f.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    if nominal > 0:
        with _lock:
            lcd_state["terkumpul"] += nominal
            OUT_DIR.mkdir(parents=True, exist_ok=True)
            TOTAL_FILE.write_text(json.dumps({"seq": lcd_state["seq"], "terkumpul": lcd_state["terkumpul"]}),
                                  encoding="utf-8")
        # dicatat di waktu foto, supaya masuk ke hari infak yang benar
        ts = datetime.fromisoformat(meta["waktu"])
        append_log(f"{ts:%Y-%m-%d %H:%M:%S} | {ts:%H:%M:%S} cam={meta.get('cam', LCD_CAM)} status=manual "
                   f"total={format_rp(nominal)} n=0 dicek={nama}")   # tampil di dashboard sebagai infak masuk
    else:
        append_admin_log(f"Foto {datetime.fromisoformat(meta['waktu']):%H.%M} dicek manual: bukan uang")
    return 200, "tersimpan"


def baca_pengosongan():
    if AWAN:
        return awan.jawab("/pengosongan")
    try:
        rows = json.loads(PENGOSONGAN_FILE.read_text(encoding="utf-8"))
        return rows if isinstance(rows, list) else []
    except (OSError, ValueError):
        return []


def kosongkan_kotak(petugas, dihitung=None, catatan=""):
    """Pengurus mengeluarkan seluruh isi kotak. Isi tercatat (terkumpul) kembali ke 0 supaya dashboard
    mulai menghitung isi kotak dari kosong; angka sebelumnya disimpan di hasil/pengosongan.json.
    LCD tidak terpengaruh: LCD hanya menampilkan nominal infak yang baru masuk, bukan isi kotak.
    dihitung = hasil hitung tangan (boleh kosong). Mengembalikan (kode HTTP, data)."""
    petugas = " ".join(str(petugas or "").split())[:40]
    catatan = " ".join(str(catatan or "").split())[:120]
    if not petugas:
        return 400, {"error": "nama petugas wajib diisi"}
    if dihitung is not None and not 0 <= dihitung <= 1_000_000_000:
        return 400, {"error": "hasil hitung tidak valid"}
    if AWAN:
        data = awan.rpc("kosongkan_kotak", p_waktu=now().isoformat(timespec="seconds"), p_dihitung=dihitung,
                        p_petugas=petugas, p_catatan=catatan)
        tercatat = int(data["tercatat"])
        data = {k: data[k] for k in ("waktu", "tercatat", "dihitung", "selisih", "petugas", "catatan")}
        lcd_state["terkumpul"] = 0
    else:
        with _kosong_lock:
            with _lock:
                tercatat = lcd_state["terkumpul"]
                lcd_state["terkumpul"] = 0
                OUT_DIR.mkdir(parents=True, exist_ok=True)
                TOTAL_FILE.write_text(json.dumps({"seq": lcd_state["seq"], "terkumpul": 0}), encoding="utf-8")
            data = {"waktu": now().isoformat(timespec="seconds"), "tercatat": tercatat,
                    "dihitung": dihitung, "selisih": None if dihitung is None else dihitung - tercatat,
                    "petugas": petugas, "catatan": catatan}
            rows = baca_pengosongan() + [data]
            tmp = PENGOSONGAN_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(PENGOSONGAN_FILE)
    hitung = "" if dihitung is None else f", dihitung {format_rp(dihitung)}"
    append_admin_log(f"Kotak dikosongkan oleh {petugas}: tercatat {format_rp(tercatat)}{hitung}")
    return 200, data


def catat_koin(data):
    """Catat satu koin dari CH-926. Mengembalikan (kode HTTP, pesan). ValueError kalau data tidak valid."""
    kid, pulsa, nominal = data.get("id"), data.get("pulsa"), data.get("nominal")
    if not isinstance(kid, str) or not 0 < len(kid) <= 40:
        raise ValueError("id koin tidak valid")
    if type(pulsa) is not int or type(nominal) is not int or not 0 < pulsa <= 1000:
        raise ValueError("pulsa dan nominal harus angka")
    if nominal != 0 and nominal not in NOMINAL_KOIN:
        raise ValueError("nominal koin tidak dikenal")
    ts = now()
    if AWAN:
        line = f"{ts:%H:%M:%S} cam={LCD_CAM} status=koin total={format_rp(nominal)} n=1 pulsa={pulsa}"
        r = awan.rpc("koin_masuk", p_id=kid, p_pulsa=pulsa, p_nominal=nominal, p_waktu=ts.isoformat(),
                     p_donasi=donasi_dari_baris(f"{ts:%Y-%m-%d %H:%M:%S} | {line}"))
        lcd_state["terkumpul"] = int(r["terkumpul"] or 0)
        if not r["baru"]:
            return "sudah tercatat"
        if nominal > 0:
            print(line)
        else:
            print(f"[KOIN] {pulsa} pulsa tidak dikenal, tidak masuk total")
            append_admin_log(f"Koin tidak dikenal ({pulsa} pulsa), tidak masuk total")
        return "tersimpan"
    with _lock:
        if kid in coin_ids:
            return "sudah tercatat"
        if nominal > 0:
            # seq sengaja tidak dinaikkan: ESP32 memakainya untuk menunggu hasil foto uang kertas
            total = lcd_state["terkumpul"] + nominal
            OUT_DIR.mkdir(parents=True, exist_ok=True)
            TOTAL_FILE.write_text(json.dumps({"seq": lcd_state["seq"], "terkumpul": total}), encoding="utf-8")
            lcd_state["terkumpul"] = total
        coin_ids.append(kid)
    if nominal > 0:
        line = f"{ts:%H:%M:%S} cam={LCD_CAM} status=koin total={format_rp(nominal)} n=1 pulsa={pulsa}"
        print(line)
        append_log(f"{ts:%Y-%m-%d %H:%M:%S} | {line}")
    else:
        print(f"[KOIN] {pulsa} pulsa tidak dikenal, tidak masuk total")
        append_admin_log(f"Koin tidak dikenal ({pulsa} pulsa), tidak masuk total")
    return "tersimpan"


def update_lcd_state(status, total):
    with _lock:
        lcd_state["seq"] += 1
        lcd_state["status"] = status
        lcd_state["total"] = total
        if status == "ok":
            lcd_state["terkumpul"] += total
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        TOTAL_FILE.write_text(json.dumps({"seq": lcd_state["seq"], "terkumpul": lcd_state["terkumpul"]}),
                              encoding="utf-8")


def now():
    return datetime.now()


def latest_photo():
    files = sorted(PHOTO_DIR.glob("*/*.jpg"), key=lambda p: p.stat().st_mtime)
    return files[-1] if files else None


def append_log(line):
    if AWAN:
        awan.tambah("donasi", donasi_dari_baris(line))
        return
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def append_mpu_log(line):
    MPU_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with MPU_LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def format_rp(amount):
    return f"Rp{int(amount or 0):,}".replace(",", ".")


def _badge_class(label):
    return {
        "Normal": "badge-normal",
        "Diguncang": "badge-diguncang",
        "Diangkat": "badge-diangkat",
        "Terguling": "badge-terguling",
    }.get(label or "", "badge-wait")


def _short_time(iso_str):
    if not iso_str:
        return "-"
    return iso_str[11:19] if len(iso_str) >= 19 else iso_str


def render_dashboard_html(payload, jeda_ms=1000):
    mpu = payload["mpu"]
    feats = payload["mpu_features"]
    hist = payload["mpu_history"]
    money = payload["money"]
    photo = payload["photo"]

    label = mpu.get("label")
    conf = mpu.get("confidence")
    conf_pct = round(conf * 100, 1) if isinstance(conf, (int, float)) else 0.0
    mpu_status_text = (
        "Model siap (POST /mpu/predict)"
        if payload["mpu_enabled"]
        else "Model MPU tidak dimuat"
    )
    mpu_badge = html.escape(label) if label else "Menunggu data ESP32"
    mpu_conf_text = f"{conf_pct:.1f}% ({conf:.3f})" if isinstance(conf, (int, float)) else "-"
    mpu_time_text = html.escape(_short_time(mpu.get("waktu")))

    feat_cells = "".join(
        f"<div class='kv'><span>{k}</span><b>{feats[k]:.3f}</b></div>"
        if k in feats
        else f"<div class='kv'><span>{k}</span><b>-</b></div>"
        for k in MPU_FEATURE_KEYS
    )

    if hist:
        hist_rows = "".join(
            f"<tr><td>{html.escape(_short_time(h.get('waktu')))}</td>"
            f"<td><span class='pill {_badge_class(h.get('label'))}'>{html.escape(h.get('label') or '-')}</span></td>"
            f"<td>{h['confidence'] * 100:.1f}%</td>"
            f"<td>{h['acc_max']:.2f} g</td>"
            f"<td>{h['gyro_max']:.1f} &deg;/s</td></tr>"
            if isinstance(h.get("acc_max"), (int, float)) and isinstance(h.get("gyro_max"), (int, float))
            else f"<tr><td>{html.escape(_short_time(h.get('waktu')))}</td>"
                 f"<td><span class='pill {_badge_class(h.get('label'))}'>{html.escape(h.get('label') or '-')}</span></td>"
                 f"<td>{h['confidence'] * 100:.1f}%</td><td>-</td><td>-</td></tr>"
            for h in hist
        )
    else:
        hist_rows = "<tr><td colspan='5' class='muted'>Belum ada prediksi MPU6050.</td></tr>"

    if money:
        items = money.get("items") or []
        det = " | ".join(
            f"{html.escape(str(i['kelas']))} {format_rp(i['nominal'])} ({i['confidence']:.2f})"
            for i in items
        ) or "tidak ada uang"
        money_html = (
            f"<p>Status: <b>{html.escape(str(money.get('status', '-')))}</b> &nbsp; "
            f"Nominal foto: <b>{format_rp(money.get('total', 0))}</b></p>"
            f"<p class='muted'>{det}</p>"
        )
    else:
        money_html = "<p class='muted'>Belum ada hasil deteksi uang.</p>"

    photo_info = html.escape(photo["label"]) if photo else "Belum ada foto."
    photo_img = (
        f"<img id='latest-img' src='{html.escape(photo['url'])}' data-url='{html.escape(photo['url'])}' alt='Foto terakhir'>"
        if photo
        else "<img id='latest-img' style='display:none' data-url='' alt='Foto terakhir'>"
    )

    return f"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <noscript><meta http-equiv="refresh" content="2"></noscript>
  <title>Kotak Amal — Monitor AI</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{ font-family: system-ui, -apple-system, sans-serif; margin: 0; padding: 16px; background: #f3f4f6; color: #111827; }}
    .wrap {{ max-width: 1100px; margin: 0 auto; }}
    header {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 16px; }}
    h1 {{ font-size: 20px; margin: 0; }}
    .total-box {{ background: #fff; border: 1px solid #e5e7eb; border-radius: 10px; padding: 8px 14px; font-size: 14px; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 16px; }}
    .card {{ background: #fff; border: 1px solid #e5e7eb; border-radius: 12px; padding: 16px; }}
    .card h2 {{ font-size: 16px; margin: 0 0 12px; display: flex; justify-content: space-between; align-items: center; gap: 8px; }}
    .muted {{ color: #6b7280; font-size: 13px; }}
    .pill {{ display: inline-block; padding: 3px 10px; border-radius: 999px; font-weight: 600; font-size: 13px; }}
    .pill-lg {{ font-size: 18px; padding: 6px 14px; }}
    .badge-normal {{ background: #dcfce7; color: #166534; }}
    .badge-diguncang {{ background: #fef3c7; color: #92400e; }}
    .badge-diangkat {{ background: #ffedd5; color: #9a3412; }}
    .badge-terguling {{ background: #fee2e2; color: #991b1b; }}
    .badge-wait {{ background: #e5e7eb; color: #374151; }}
    .mpu-hero {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 10px; }}
    .bar-bg {{ height: 8px; background: #e5e7eb; border-radius: 999px; overflow: hidden; margin-bottom: 14px; }}
    .bar-fill {{ height: 100%; background: #2563eb; transition: width 0.2s ease; }}
    .kv-grid {{ display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 6px; margin: 10px 0 14px; }}
    @media (max-width: 600px) {{ .kv-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
    .kv {{ background: #f9fafb; border: 1px solid #e5e7eb; border-radius: 8px; padding: 6px 8px; font-size: 12px; }}
    .kv span {{ display: block; color: #6b7280; }}
    .kv b {{ font-size: 13px; font-variant-numeric: tabular-nums; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
    th, td {{ text-align: left; padding: 6px 8px; border-bottom: 1px solid #f3f4f6; font-variant-numeric: tabular-nums; }}
    th {{ color: #6b7280; font-weight: 600; font-size: 12px; }}
    img {{ max-width: 100%; border-radius: 8px; border: 1px solid #e5e7eb; margin-top: 8px; display: block; }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>Smart Kotak Amal &mdash; Monitor AI</h1>
        <div class="muted" id="mpu-engine">{html.escape(mpu_status_text)}</div>
      </div>
      <div class="total-box">Terkumpul: <b id="terkumpul">{format_rp(payload['terkumpul'])}</b></div>
    </header>

    <div class="grid">
      <section class="card">
        <h2>
          <span>AI Gerakan (MPU6050)</span>
          <span class="muted" id="mpu-time">Update: {mpu_time_text}</span>
        </h2>
        <div class="mpu-hero">
          <span id="mpu-badge" class="pill pill-lg {_badge_class(label)}">{mpu_badge}</span>
          <div class="muted">Confidence: <b id="mpu-conf">{mpu_conf_text}</b></div>
        </div>
        <div class="bar-bg"><div id="mpu-bar" class="bar-fill" style="width:{conf_pct:.1f}%"></div></div>

        <div class="muted">Fitur 1 detik terakhir</div>
        <div class="kv-grid" id="mpu-features">{feat_cells}</div>

        <div class="muted" style="margin-bottom:6px">Riwayat prediksi terbaru</div>
        <table>
          <thead><tr><th>Waktu</th><th>Kelas</th><th>Conf</th><th>Acc max</th><th>Gyro max</th></tr></thead>
          <tbody id="mpu-history">{hist_rows}</tbody>
        </table>
      </section>

      <section class="card">
        <h2>
          <span>AI Nominal Uang (Kamera)</span>
          <span class="muted" id="photo-info">{photo_info}</span>
        </h2>
        <div id="money-box">{money_html}</div>
        {photo_img}
      </section>
    </div>
  </div>

  <script>
    const FEATURE_KEYS = {json.dumps(list(MPU_FEATURE_KEYS))};
    const BADGE_MAP = {{
      Normal: "badge-normal",
      Diguncang: "badge-diguncang",
      Diangkat: "badge-diangkat",
      Terguling: "badge-terguling"
    }};
    function rp(n) {{
      return "Rp" + Number(n || 0).toLocaleString("id-ID");
    }}
    function shortTime(iso) {{
      return iso && iso.length >= 19 ? iso.slice(11, 19) : (iso || "-");
    }}
    function badgeClass(label) {{
      return BADGE_MAP[label] || "badge-wait";
    }}
    function el(tag, cls, text) {{
      const node = document.createElement(tag);
      if (cls) node.className = cls;
      if (text !== undefined) node.textContent = text;
      return node;
    }}
    async function refreshDashboard() {{
      try {{
        const res = await fetch("/dashboard.json", {{ cache: "no-store" }});
        if (!res.ok) return;
        const d = await res.json();

        document.getElementById("terkumpul").textContent = rp(d.terkumpul);
        document.getElementById("mpu-engine").textContent = d.mpu_enabled
          ? "Model siap (POST /mpu/predict)"
          : "Model MPU tidak dimuat";

        const mpu = d.mpu || {{}};
        const badge = document.getElementById("mpu-badge");
        badge.textContent = mpu.label || "Menunggu data ESP32";
        badge.className = "pill pill-lg " + badgeClass(mpu.label);
        const pct = typeof mpu.confidence === "number" ? (mpu.confidence * 100) : 0;
        document.getElementById("mpu-conf").textContent =
          typeof mpu.confidence === "number" ? `${{pct.toFixed(1)}}% (${{mpu.confidence.toFixed(3)}})` : "-";
        document.getElementById("mpu-bar").style.width = `${{pct.toFixed(1)}}%`;
        document.getElementById("mpu-time").textContent = "Update: " + shortTime(mpu.waktu);

        const featGrid = document.getElementById("mpu-features");
        featGrid.replaceChildren(...FEATURE_KEYS.map((k) => {{
          const box = el("div", "kv");
          box.append(el("span", "", k));
          const val = d.mpu_features && typeof d.mpu_features[k] === "number"
            ? d.mpu_features[k].toFixed(3) : "-";
          box.append(el("b", "", val));
          return box;
        }}));

        const tbody = document.getElementById("mpu-history");
        const hist = d.mpu_history || [];
        if (!hist.length) {{
          const tr = el("tr");
          const td = el("td", "muted", "Belum ada prediksi MPU6050.");
          td.colSpan = 5;
          tr.append(td);
          tbody.replaceChildren(tr);
        }} else {{
          tbody.replaceChildren(...hist.map((h) => {{
            const tr = el("tr");
            tr.append(el("td", "", shortTime(h.waktu)));
            const tdCls = el("td");
            tdCls.append(el("span", "pill " + badgeClass(h.label), h.label || "-"));
            tr.append(tdCls);
            tr.append(el("td", "", typeof h.confidence === "number" ? `${{(h.confidence * 100).toFixed(1)}}%` : "-"));
            tr.append(el("td", "", typeof h.acc_max === "number" ? `${{h.acc_max.toFixed(2)}} g` : "-"));
            tr.append(el("td", "", typeof h.gyro_max === "number" ? `${{h.gyro_max.toFixed(1)}} °/s` : "-"));
            return tr;
          }}));
        }}

        const moneyBox = document.getElementById("money-box");
        if (d.money) {{
          const p1 = el("p");
          p1.append("Status: ", el("b", "", d.money.status || "-"), "   Nominal foto: ", el("b", "", rp(d.money.total)));
          const items = d.money.items || [];
          const det = items.map((i) => `${{i.kelas}} ${{rp(i.nominal)}} (${{Number(i.confidence).toFixed(2)}})`).join(" | ") || "tidak ada uang";
          moneyBox.replaceChildren(p1, el("p", "muted", det));
        }} else {{
          moneyBox.replaceChildren(el("p", "muted", "Belum ada hasil deteksi uang."));
        }}

        const photoInfo = document.getElementById("photo-info");
        const img = document.getElementById("latest-img");
        if (d.photo) {{
          photoInfo.textContent = d.photo.label;
          if (img.dataset.url !== d.photo.url) {{
            img.dataset.url = d.photo.url;
            img.src = d.photo.url;
          }}
          img.style.display = "block";
        }} else {{
          photoInfo.textContent = "Belum ada foto.";
          img.style.display = "none";
        }}
      }} catch (e) {{
        // abaikan error jaringan sementara saat server restart
      }}
    }}
    setInterval(refreshDashboard, {jeda_ms});
  </script>
</body>
</html>"""


def muat_detektor():
    """Model uang kertas (onnxruntime + OpenCV, beberapa detik). Di server online baru dimuat saat foto pertama,
    supaya kiriman gerakan dari ESP32 tetap cepat walau mesin baru dinyalakan."""
    from ai.money.predict import MoneyDetector
    return MoneyDetector(str(MONEY_MODEL))


def cek_online():
    """GET /cek di server online: untuk memastikan deploy berhasil (database, model uang, token, notifikasi)."""
    hasil = {"server": "online"}
    try:
        k = awan.kotak("seq,terkumpul")
        hasil["database"] = f"terhubung (isi kotak {format_rp(k['terkumpul'])}, hasil foto ke-{k['seq']})"
    except awan.GagalAwan as e:
        hasil["database"] = f"GAGAL: {e}"
    try:
        import cv2  # noqa: F401
        import onnxruntime  # noqa: F401
        hasil["model_uang"] = "siap" if MONEY_MODEL.is_file() else f"GAGAL: {MONEY_MODEL.name} tidak ikut terunggah"
    except ImportError as e:
        hasil["model_uang"] = f"GAGAL: paket belum terpasang ({e.name}), cek api/requirements.txt"
    hasil["token_pengurus"] = "terpasang" if kunci_pengurus.token_server() else "BELUM: isi PENGURUS_TOKEN"
    try:
        hasil["notifikasi"] = f"{len(web_push.langganan.semua())} perangkat pengurus terdaftar"
    except awan.GagalAwan:
        hasil["notifikasi"] = "-"
    return hasil


def alarm_awan():
    """Pemantau alarm online: keadaannya disimpan di Supabase (kolom kotak.alarm), bukan di memori."""
    k = awan.kotak("alarm,buzzer_mati")
    a = notif_web.PantauAlarm.dari_dict(k.get("alarm"), bangunkan=web_push.kirim_semua)
    a._bisu = bool(k.get("buzzer_mati"))
    return a


def simpan_alarm_awan(a, sebelum):
    if a.ke_dict() != sebelum:
        awan.ubah("kotak", {"alarm": a.ke_dict()}, id="eq.1")


class Handler(BaseHTTPRequestHandler):
    detector = None
    mpu_bundle = None

    @classmethod
    def _detektor(cls):
        if cls.detector is None and AWAN:
            cls.detector = muat_detektor()
        return cls.detector

    # Rute Web Push dipanggil dari browser (dashboard / service worker) di alamat lain, jadi perlu izin CORS.
    # Hanya rute ini; rute /admin/ tetap tanpa CORS.
    RUTE_PUSH = ("/push/kunci", "/push/daftar", "/push/hapus", "/alarm/status")

    def do_OPTIONS(self):
        if urlparse(self.path).path in self.RUTE_PUSH:
            self.send_response(204)
            self._cors()
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Max-Age", "86400")
            self.end_headers()
        else:
            self.send_error(404)

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")

    def _pengurus_ok(self) -> bool:
        """Perintah pengurus (/admin/...) hanya dengan token dari dashboard DKM yang sudah login. Tanpa token di
        secrets.toml / environment (belum diatur), server bersikap seperti dulu: hanya aman di Wi-Fi sendiri."""
        token = kunci_pengurus.token_server()
        if not token or kunci_pengurus.token_cocok(self.headers.get(kunci_pengurus.HEADER_TOKEN), token):
            return True
        self._send_json(401, {"error": "perintah pengurus ditolak: token salah atau tidak ada"})
        return False

    def _handle_push(self, url):
        if url.path == "/push/kunci":
            self._send_json(200, {"kunci": web_push.vapid.publik}, cors=True)
            return
        if url.path == "/alarm/status":
            self._send_json(200, (alarm_awan() if AWAN else pantau_alarm).status(), cors=True)
            return
        length = int(self.headers.get("Content-Length", 0))
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8")) if 0 < length <= 4096 else None
        except (UnicodeDecodeError, json.JSONDecodeError):
            data = None
        if not isinstance(data, dict):
            self._send_json(400, {"error": "body JSON tidak valid"}, cors=True)
            return
        if url.path == "/push/daftar":
            ok = web_push.langganan.daftar(data.get("langganan") or {}, data.get("perangkat", ""))
            if ok:
                append_admin_log(f"Notifikasi alarm diaktifkan di perangkat: {str(data.get('perangkat', ''))[:60]}")
            self._send_json(200 if ok else 400, {"ok": ok}, cors=True)
        else:
            web_push.langganan.hapus(str(data.get("endpoint") or ""))
            self._send_json(200, {"ok": True}, cors=True)

    def _aman(self, kerja):
        """Server online: Supabase sedang tidak bisa dihubungi -> 503 (ESP32 mencoba lagi), bukan error 500."""
        try:
            kerja()
        except awan.GagalAwan as e:
            print(f"[AWAN] {e}")
            self._send_json(503, {"error": "database online tidak terhubung, coba lagi"})

    def do_POST(self):
        self._aman(self._do_post)

    def do_GET(self):
        self._aman(self._do_get)

    def _do_post(self):
        url = urlparse(self.path)
        if url.path in ("/push/daftar", "/push/hapus"):
            self._handle_push(url)
            return
        if url.path == "/mpu/predict":
            self._handle_mpu_predict()
            return
        if url.path == "/coin":
            self._handle_coin()
            return
        if url.path.startswith("/admin/"):
            if self._pengurus_ok():
                self._handle_admin(url)
            return
        if url.path != "/capture":
            self.send_error(404)
            return
        cam = parse_qs(url.query).get("cam", ["top"])[0].replace("/", "_")
        data = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if AWAN:
            self._capture_awan(cam, data)
            return

        ts = now()
        folder = PHOTO_DIR / cam
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / (f"{ts:%Y%m%d_%H%M%S_%f}"[:-3] + ".jpg")
        path.write_bytes(data)

        hasil = None
        try:
            hasil = self.detector.predict(data)
        except Exception as e:
            hasil = {"status": "error", "total": 0, "items": [], "error": str(e), "result": None}

        # ringkasan baris: waktu cam status total n per-uang
        ringkas = " ".join(f"{d['kelas']}@{d['confidence']:.2f}" for d in hasil["items"])
        line = (f"{ts:%H:%M:%S} cam={cam} status={hasil['status']} "
                f"total=Rp{hasil['total']:,} n={len(hasil['items'])} {ringkas}".replace(",", "."))
        print(line)
        append_log(f"{ts:%Y-%m-%d %H:%M:%S} | {line}")

        # foto berkotak + JSON
        if hasil.get("result") is not None:
            import cv2
            of = OUT_DIR / cam
            of.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(of / path.name), hasil["result"])
        if cam == LCD_CAM:
            update_lcd_state(hasil["status"], hasil["total"])
            if hasil["status"] == "ragu":
                gambar = hasil.get("result")
                if gambar is None:
                    import cv2
                    import numpy as np
                    gambar = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
                simpan_ragu(path.stem, ts, cam, hasil["items"], gambar)
        latest = {"waktu": ts.isoformat(), "cam": cam, "foto": str(path), **{k: hasil[k] for k in ("status", "total", "items")}}
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        (OUT_DIR / "latest.json").write_text(json.dumps(latest, ensure_ascii=False, indent=2), encoding="utf-8")

        count = len(list(folder.glob("*.jpg")))
        body = json.dumps({"cam": cam, "saved": path.name, "count": count,
                           "status": hasil["status"], "total": hasil["total"]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _deteksi(self, data):
        try:
            return self._detektor().predict(data)
        except Exception as e:
            return {"status": "error", "total": 0, "items": [], "error": str(e), "result": None}

    def _capture_awan(self, cam, data):
        """POST /capture di server online: foto ke Supabase Storage, hasil ke database (hasil_foto)."""
        ts = now()
        nama = f"{ts:%Y%m%d_%H%M%S_%f}"[:-3] + ".jpg"
        foto = f"foto/{cam}/{nama}"
        awan.unggah(foto, data)
        hasil = self._deteksi(data)
        ringkas = " ".join(f"{d['kelas']}@{d['confidence']:.2f}" for d in hasil["items"])
        line = (f"{ts:%H:%M:%S} cam={cam} status={hasil['status']} "
                f"total=Rp{hasil['total']:,} n={len(hasil['items'])} {ringkas}".replace(",", "."))
        print(line)
        import cv2
        if hasil.get("result") is not None:
            ok, jpg = cv2.imencode(".jpg", hasil["result"])
            if ok:
                awan.unggah(awan.jalur_berkotak(foto), jpg.tobytes())
        latest = {"waktu": ts.isoformat(), "cam": cam, "foto": foto, **{k: hasil[k] for k in ("status", "total", "items")}}
        r = awan.rpc("hasil_foto", p_donasi=donasi_dari_baris(f"{ts:%Y-%m-%d %H:%M:%S} | {line}"),
                     p_lcd=cam == LCD_CAM, p_money=latest, p_foto=foto)
        if cam == LCD_CAM and hasil["status"] == "ragu":
            gambar = hasil.get("result")
            if gambar is None:
                import numpy as np
                gambar = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
            simpan_ragu(Path(nama).stem, ts, cam, hasil["items"], gambar)
        self._send_json(200, {"cam": cam, "saved": nama, "count": int(r["seq"]),
                              "status": hasil["status"], "total": hasil["total"]})

    def _mpu_awan(self, result, clean_features, isi, isi_koin):
        """POST /mpu/predict di server online. Satu panggilan database (mpu_masuk) mencatat gerakan dan mengambil
        perintah pengurus; keadaan alarm hanya ditulis kalau berubah."""
        r = awan.rpc("mpu_masuk", p_waktu=result["waktu"], p_label=result["label"],
                     p_confidence=float(result["confidence"]), p_fitur=clean_features, p_isi=isi, p_isi_koin=isi_koin)
        sejak = r.get("stop_pending_sejak")
        if r.get("buzzer_mati"):
            perintah = "mute"
        elif sejak and (now() - datetime.fromisoformat(sejak)).total_seconds() <= STOP_VALID_S:
            perintah = "stop"
        else:
            perintah = "normal"
        a = notif_web.PantauAlarm.dari_dict(r.get("alarm"), bangunkan=web_push.kirim_semua)
        sebelum = a.ke_dict()
        a.catat(result["label"], float(result["confidence"]), buzzer_mati=(perintah == "mute"))
        simpan_alarm_awan(a, sebelum)
        if random.random() < 0.002:     # sesekali: riwayat gerakan lebih dari 7 hari dibuang (batas 500 MB)
            awan.hapus("mpu_log", waktu=f"lt.{(now() - timedelta(days=7)).isoformat()}")
        return perintah

    def _handle_coin(self):
        length = int(self.headers.get("Content-Length", 0))
        if length <= 0 or length > 1024:
            self._send_json(400, {"error": "body JSON kosong atau terlalu besar"})
            return
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("body harus berupa objek JSON")
            pesan = catat_koin(data)
        except ValueError as e:   # termasuk JSON/UTF-8 rusak
            self._send_json(400, {"error": str(e)})
            return
        with _lock:
            terkumpul = lcd_state["terkumpul"]
        self._send_json(200, {"pesan": pesan, "terkumpul": terkumpul})

    def _handle_mpu_predict(self):
        global mpu_state, mpu_features, vault_state, coin_vault_state
        length = int(self.headers.get("Content-Length", 0))
        if length <= 0 or length > 4096:
            self._send_json(400, {"error": "body JSON kosong atau terlalu besar"})
            return
        try:
            features = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(features, dict):
                raise ValueError("body harus berupa objek JSON fitur MPU")
            # Firmware baru menjalankan Random Forest di ESP32 sendiri dan mengirim hasilnya: server
            # memakai label itu supaya dashboard dan notifikasi sama persis dengan bunyi buzzer.
            # Firmware lama hanya mengirim fitur: server yang menebak.
            prediction = label_dari_esp32(features)
            if prediction is None:
                if self.mpu_bundle is None or predict_mpu_features is None:
                    self._send_json(503, {"error": "model MPU tidak tersedia di server"})
                    return
                prediction = predict_mpu_features(features, bundle=self.mpu_bundle)
        except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as e:
            self._send_json(400, {"error": str(e)})
            return

        clean_features = {k: float(features[k]) for k in MPU_FEATURE_KEYS if k in features}
        result = {
            "waktu": now().isoformat(),
            "label": prediction["label"],
            "confidence": prediction["confidence"],
        }
        def persen(kunci):
            try:
                return int(features.get(kunci, -1))
            except (TypeError, ValueError):
                return -1
        isi, isi_koin = persen("isi_brankas"), persen("isi_koin")
        if AWAN:
            self._send_json(200, {**result, "buzzer": self._mpu_awan(result, clean_features, isi, isi_koin)})
            return
        with _mpu_lock:
            mpu_state = result
            mpu_features = clean_features
            if 0 <= isi <= 100:
                vault_state = {"persen": isi, "waktu": result["waktu"]}
            if 0 <= isi_koin <= 100:
                coin_vault_state = {"persen": isi_koin, "waktu": result["waktu"]}
            mpu_history.appendleft({**result, **clean_features})
        line = f"{result['waktu']} | label={result['label']} confidence={result['confidence']:.3f}"
        print(f"[MPU] {line}")
        append_mpu_log(line)
        perintah = buzzer_command()
        pantau_alarm.catat(result["label"], float(result["confidence"]), buzzer_mati=(perintah == "mute"))
        self._send_json(200, {**result, "buzzer": perintah})

    def _handle_admin(self, url):
        # presisi mikrodetik: dashboard membandingkan dengan waktu prediksi MPU di detik yang sama
        waktu = now().isoformat()
        if url.path == "/admin/ragu/cek":
            q = parse_qs(url.query)
            try:
                nominal = int(q.get("nominal", [""])[0])
            except ValueError:
                self._send_json(400, {"error": "nominal harus angka"})
                return
            kode, pesan = cek_ragu(q.get("nama", [""])[0], nominal)
            with _lock:
                terkumpul = lcd_state["terkumpul"]
            self._send_json(kode, {"pesan": pesan, "terkumpul": terkumpul})
            return
        if url.path == "/admin/kosongkan":
            q = parse_qs(url.query)
            teks = q.get("dihitung", [""])[0].strip()
            try:
                dihitung = int(teks) if teks else None
            except ValueError:
                self._send_json(400, {"error": "hasil hitung harus angka"})
                return
            kode, data = kosongkan_kotak(q.get("petugas", [""])[0], dihitung, q.get("catatan", [""])[0])
            self._send_json(kode, data)
            return
        if AWAN and url.path in ("/admin/buzzer/stop", "/admin/buzzer/mute"):
            if url.path == "/admin/buzzer/stop":
                awan.ubah("kotak", {"stop_pending_sejak": waktu, "stop_terakhir": waktu}, id="eq.1")
                append_admin_log("Alarm dihentikan dari dashboard")
                a = alarm_awan()
                sebelum = a.ke_dict()
                a.hentikan()
                simpan_alarm_awan(a, sebelum)
            else:
                on = parse_qs(url.query).get("on", ["1"])[0] in ("1", "true", "on")
                berubah = bool(awan.kotak("buzzer_mati")["buzzer_mati"]) != on
                nilai = {"buzzer_mati": on, "buzzer_mati_sejak": waktu if on else None}
                if not on:
                    nilai.update(stop_pending_sejak=waktu, stop_terakhir=waktu)
                awan.ubah("kotak", nilai, id="eq.1")
                if berubah:
                    append_admin_log("Alarm diubah ke Off dari dashboard" if on else "Alarm dikembalikan ke On")
            snap = admin_snapshot()
            self._send_json(200, {**snap, "terkumpul": lcd_state["terkumpul"]})
            return
        if url.path == "/admin/buzzer/stop":
            with _admin_lock:
                admin_state["stop_pending_sejak"] = waktu
                admin_state["stop_terakhir"] = waktu
            append_admin_log("Alarm dihentikan dari dashboard")
            pantau_alarm.hentikan()
        elif url.path == "/admin/buzzer/mute":
            on = parse_qs(url.query).get("on", ["1"])[0] in ("1", "true", "on")
            with _admin_lock:
                berubah = admin_state["buzzer_mati"] != on
                admin_state["buzzer_mati"] = on
                admin_state["buzzer_mati_sejak"] = waktu if on else None
                if not on:
                    # alarm lama tidak langsung bunyi lagi saat buzzer dinyalakan kembali
                    admin_state["stop_pending_sejak"] = waktu
                    admin_state["stop_terakhir"] = waktu
            if berubah:
                append_admin_log("Alarm diubah ke Off dari dashboard" if on else "Alarm dikembalikan ke On")
        else:
            self._send_json(404, {"error": "endpoint admin tidak dikenal"})
            return
        with _lock:
            terkumpul = lcd_state["terkumpul"]
        self._send_json(200, {**admin_snapshot(), "terkumpul": terkumpul})

    def _dashboard_payload(self):
        with _lock:
            lcd = dict(lcd_state)
        with _mpu_lock:
            mpu = dict(mpu_state)
            feats = dict(mpu_features)
            vault = dict(vault_state)
            coin_vault = dict(coin_vault_state)
            hist = list(mpu_history)[:HTML_HISTORY_ROWS]
        p = latest_photo()
        photo = None
        if p:
            photo = {
                "label": f"{p.parent.name}/{p.name}",
                "url": f"/latest.jpg?{p.stat().st_mtime}",
            }
        money = None
        lp = OUT_DIR / "latest.json"
        if lp.exists():
            try:
                money = json.loads(lp.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                money = None
        return {
            "mpu_enabled": self.mpu_bundle is not None,
            "mpu": mpu,
            "mpu_features": feats,
            "mpu_history": hist,
            "terkumpul": lcd["terkumpul"],
            "admin": admin_snapshot(),
            "isi_brankas": vault,
            "isi_koin": coin_vault,
            "photo": photo,
            "money": money,
        }

    RUTE_AWAN = ("/mpu/latest", "/mpu/history", "/dashboard.json", "/donasi/history", "/pengosongan", "/ragu")

    def _get_awan(self, url):
        """GET di server online. Mengembalikan False kalau rute ini dilayani seperti biasa (do_GET)."""
        if url.path in self.RUTE_AWAN:
            self._send_json(200, awan.jawab(url.path))
        elif url.path == "/admin/state":
            if self._pengurus_ok():
                self._send_json(200, awan.jawab("/admin/state"))
        elif url.path == "/lcd":
            d = awan.kotak("seq,status,total,terkumpul")
            self._send_bytes("text/plain", f"{d['seq']};{d['status']};{d['total']};{d['terkumpul']}".encode())
        elif url.path in ("/ragu/foto", "/latest.jpg"):
            if url.path == "/ragu/foto":
                nama = parse_qs(url.query).get("nama", [""])[0]
                data = awan.unduh(f"ragu/{nama}.jpg") if NAMA_FOTO.match(nama) else None
            else:
                foto = awan.kotak("foto").get("foto")
                data = awan.unduh(foto) if foto else None
            if not data:
                self.send_error(404, "foto tidak ditemukan")
                return True
            # alamat foto tidak pernah berubah isinya: boleh disimpan browser, tidak perlu ditanya lagi
            self._send_bytes("image/jpeg", data, cache="private, max-age=86400")
        elif url.path == "/latest.json":
            money = awan.kotak("money").get("money")
            if not money:
                self.send_error(404, "no result yet")
                return True
            self._send_json(200, money)
        elif url.path == "/cek":
            self._send_json(200, cek_online())
        elif url.path == "/":
            self._send_bytes("text/html; charset=utf-8",
                             render_dashboard_html(awan.jawab("/dashboard.json"), jeda_ms=15000).encode("utf-8"))
        else:
            return False
        return True

    def _do_get(self):
        url = urlparse(self.path)
        if url.path in ("/push/kunci", "/alarm/status"):
            self._handle_push(url)
            return
        if AWAN and self._get_awan(url):
            return
        if url.path == "/lcd":
            with _lock:
                d = dict(lcd_state)
            self._send_bytes("text/plain", f"{d['seq']};{d['status']};{d['total']};{d['terkumpul']}".encode())
            return
        if url.path == "/mpu/latest":
            with _mpu_lock:
                d = dict(mpu_state)
            self._send_json(200, d)
            return
        if url.path == "/mpu/history":
            with _mpu_lock:
                hist = list(mpu_history)
            self._send_json(200, hist)
            return
        if url.path == "/dashboard.json":
            self._send_json(200, self._dashboard_payload())
            return
        if url.path == "/donasi/history":
            self._send_json(200, parse_money_log())
            return
        if url.path == "/pengosongan":
            self._send_json(200, baca_pengosongan())
            return
        if url.path == "/admin/state":
            if not self._pengurus_ok():
                return
            with _lock:
                terkumpul = lcd_state["terkumpul"]
            self._send_json(200, {**admin_snapshot(), "terkumpul": terkumpul, "log": read_admin_log()})
            return
        if url.path == "/ragu":
            self._send_json(200, daftar_ragu())
            return
        if url.path == "/ragu/foto":
            nama = parse_qs(url.query).get("nama", [""])[0]
            f = RAGU_DIR / f"{nama}.jpg"
            if not NAMA_FOTO.match(nama) or not f.is_file():
                self.send_error(404, "foto tidak ditemukan")
                return
            self._send_bytes("image/jpeg", f.read_bytes())
            return
        if url.path == "/latest.jpg":
            p = latest_photo()
            if not p:
                self.send_error(404, "no photo yet")
                return
            self._send_bytes("image/jpeg", p.read_bytes())
            return
        if url.path == "/latest.json":
            p = OUT_DIR / "latest.json"
            if not p.exists():
                self.send_error(404, "no result yet")
                return
            self._send_bytes("application/json", p.read_bytes())
            return

        payload = self._dashboard_payload()
        self._send_bytes("text/html; charset=utf-8", render_dashboard_html(payload).encode("utf-8"))

    def _send_bytes(self, ctype, data, cache=None):
        self.send_response(200)
        if cache:
            self.send_header("Cache-Control", cache)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, status, data, cors=False):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        if cors:
            self._cors()
            self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    PHOTO_DIR.mkdir(exist_ok=True)
    OUT_DIR.mkdir(exist_ok=True)
    load_total()
    load_admin()
    try:
        Handler.detector = muat_detektor()
        print(f"AI dimuat: model {MONEY_MODEL.name}. Mulai mendengarkan di port {PORT}...")
    except Exception as e:
        print(f"GAGAL memuat AI: {e}")
        print("Jalankan dari folder ai/ pakai venv AI (.venv/bin/python ../server.py)")
        sys.exit(1)
    try:
        if load_mpu_bundle is None:
            raise ImportError("scikit-learn/joblib belum terpasang")
        Handler.mpu_bundle = load_mpu_bundle()
        print(f"AI MPU dimuat: {HERE / 'ai' / 'mpu6050' / 'models' / 'mpu6050_rf.joblib'}")
    except Exception as e:
        print(f"AI MPU tidak dimuat; endpoint /mpu/predict tidak aktif: {e}")
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(("8.8.8.8", 80)); ip = s.getsockname()[0]; s.close()
    except OSError:
        ip = "<ip-laptop>"
    print(f"Server jalan. Di secrets.h (esp32_cam & esp32_main): SECRET_SERVER = \"http://{ip}:{PORT}\"")
    print(f"Terkumpul sejauh ini: Rp{lcd_state['terkumpul']:,} (reset semua data: python scripts/reset_data.py)".replace(",", "."))
    print(f"Foto: {PHOTO_DIR}  |  Hasil: {OUT_DIR}  |  MPU: POST /mpu/predict  |  Browser: http://localhost:{PORT}")
    print(f"Notifikasi alarm (Web Push): {len(web_push.langganan.semua())} perangkat pengurus terdaftar")
    print("Perintah pengurus: " + ("dikunci token (hanya dashboard DKM yang sudah login)" if kunci_pengurus.token_server()
          else "BELUM dikunci. Buat password pengurus: python scripts/atur_password.py"))
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
