"""Server AI Kotak Amal: deteksi uang dari foto dan klasifikasi MPU dari HTTP.

Endpoint HTTP (port 8000):
    POST /capture?cam=top   <- dari ESP32-CAM (firmware/esp32_cam/esp32_cam.ino)
    POST /mpu/predict       <- fitur MPU6050 per detik dari ESP32 main
    GET  /mpu/latest        -> prediksi MPU terbaru
    GET  /mpu/history       -> riwayat prediksi MPU + fitur (untuk dashboard Streamlit)

Setiap foto masuk langsung dideteksi:
    - photos/<cam>/<waktu>.jpg     foto asli
    - hasil/<cam>/<waktu>.jpg      foto berkotak (label + confidence)
    - hasil/log.txt                ringkasan per deteksi (terminal juga menampilkan)
    - hasil/latest.json            hasil deteksi terakhir (untuk dashboard/browser)
    - hasil/total.json             total terkumpul (untuk LCD di ESP32 main)
    - hasil/mpu_log.txt            riwayat prediksi MPU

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
import socket
import sys
import threading
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from ai.money.predict import MoneyDetector  # noqa: E402
from ai.mpu6050.predict import load_bundle as load_mpu_bundle, predict_features as predict_mpu_features  # noqa: E402

PORT = 8000
PHOTO_DIR = HERE / "photos"
OUT_DIR = HERE / "hasil"
LOG_FILE = OUT_DIR / "log.txt"
MPU_LOG_FILE = OUT_DIR / "mpu_log.txt"
TOTAL_FILE = OUT_DIR / "total.json"
LCD_CAM = "top"   # hanya kamera ini yang dihitung (kalau nanti ada "side", donasi tidak terhitung dobel)
# Model uang kertas saja (7 kelas k1000..k100000); koin tidak dibaca kamera.
# uang_kertas_kotak_v2 = uang_kertas_v2 yang di-fine-tune dengan ±285 foto ESP32-CAM dari kotak sendiri.
MONEY_MODEL = HERE / "ai" / "money" / "models" / "uang_kertas_kotak_v2.onnx"

_lock = threading.Lock()
_mpu_lock = threading.Lock()
lcd_state = {"seq": 0, "status": "-", "total": 0, "terkumpul": 0}
mpu_state = {"waktu": None, "label": None, "confidence": None}
mpu_features = {}
mpu_history = deque(maxlen=600)   # ±10 menit @1 Hz, terbaru di depan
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


def render_dashboard_html(payload):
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
    setInterval(refreshDashboard, 1000);
  </script>
</body>
</html>"""


class Handler(BaseHTTPRequestHandler):
    detector = None
    mpu_bundle = None

    def do_POST(self):
        url = urlparse(self.path)
        if url.path == "/mpu/predict":
            self._handle_mpu_predict()
            return
        if url.path != "/capture":
            self.send_error(404)
            return
        cam = parse_qs(url.query).get("cam", ["top"])[0].replace("/", "_")
        data = self.rfile.read(int(self.headers.get("Content-Length", 0)))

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

    def _handle_mpu_predict(self):
        global mpu_state, mpu_features
        length = int(self.headers.get("Content-Length", 0))
        if length <= 0 or length > 4096:
            self._send_json(400, {"error": "body JSON kosong atau terlalu besar"})
            return
        if self.mpu_bundle is None:
            self._send_json(503, {"error": "model MPU tidak tersedia di server"})
            return

        try:
            features = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(features, dict):
                raise ValueError("body harus berupa objek JSON fitur MPU")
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
        with _mpu_lock:
            mpu_state = result
            mpu_features = clean_features
            mpu_history.appendleft({**result, **clean_features})
        line = f"{result['waktu']} | label={result['label']} confidence={result['confidence']:.3f}"
        print(f"[MPU] {line}")
        append_mpu_log(line)
        self._send_json(200, result)

    def _dashboard_payload(self):
        with _lock:
            lcd = dict(lcd_state)
        with _mpu_lock:
            mpu = dict(mpu_state)
            feats = dict(mpu_features)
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
            "photo": photo,
            "money": money,
        }

    def do_GET(self):
        url = urlparse(self.path)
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

    def _send_bytes(self, ctype, data):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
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
    try:
        Handler.detector = MoneyDetector(str(MONEY_MODEL))
        print(f"AI dimuat: model {MONEY_MODEL.name}. Mulai mendengarkan di port {PORT}...")
    except Exception as e:
        print(f"GAGAL memuat AI: {e}")
        print("Jalankan dari folder ai/ pakai venv AI (.venv/bin/python ../server.py)")
        sys.exit(1)
    try:
        Handler.mpu_bundle = load_mpu_bundle()
        print(f"AI MPU dimuat: {HERE / 'ai' / 'mpu6050' / 'models' / 'mpu6050_rf.joblib'}")
    except Exception as e:
        print(f"AI MPU tidak dimuat; endpoint /mpu/predict tidak aktif: {e}")
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(("8.8.8.8", 80)); ip = s.getsockname()[0]; s.close()
    except OSError:
        ip = "<ip-laptop>"
    print(f"Server jalan. Di secrets.h (esp32_cam & esp32_main): SECRET_SERVER = \"http://{ip}:{PORT}\"")
    print(f"Terkumpul sejauh ini: Rp{lcd_state['terkumpul']:,} (reset: hapus hasil/total.json)".replace(",", "."))
    print(f"Foto: {PHOTO_DIR}  |  Hasil: {OUT_DIR}  |  MPU: POST /mpu/predict  |  Browser: http://localhost:{PORT}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
