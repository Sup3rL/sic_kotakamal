"""Dashboard Streamlit Smart Kotak Amal (SIC Batch 8 Stage 3).

Memenuhi bagian G guideline (dashboard & visualisasi) dan bagian I (AI Assistant LLM, opsional):
    - data sensor MPU6050 real-time (10 fitur per detik)
    - hasil prediksi model Random Forest + confidence + status buzzer
    - grafik historis (timeline kelas, confidence, acc_max/gyro_max, jumlah per kelas)
    - evaluasi model (accuracy, precision, recall, F1, confusion matrix)
    - panel donasi dari kamera (nominal, total terkumpul, foto terakhir)
    - dua mode sumber data:
        Live      : membaca GET /dashboard.json dari server.py (ESP32 -> HTTP -> server.py)
        Simulasi  : tanpa ESP32/server; memutar ulang baris nyata dari data_bersih/*.csv
                    lalu memprediksi dengan model yang sama (ai/mpu6050/models/mpu6050_rf.joblib)
    - AI Assistant opsional (Gemini API atau Ollama lokal). Tanpa LLM/internet dashboard tetap jalan.

Jalankan dari root repository:
    ai/.venv/bin/python -m streamlit run dashboard.py          # Linux
    ai\\.venv\\Scripts\\python -m streamlit run dashboard.py      # Windows

API key Gemini dibaca dari variabel lingkungan GEMINI_API_KEY atau .streamlit/secrets.toml,
tidak pernah ditulis di kode.
"""
from __future__ import annotations

import json
import os
import random
import re
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from ai.mpu6050.predict import DEFAULT_MODEL, load_bundle, predict_features

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data_bersih"
EVAL_FILE = ROOT / "ai" / "mpu6050" / "models" / "mpu6050_rf_evaluation.json"
HASIL_DIR = ROOT / "hasil"
MPU_LOG_FILE = HASIL_DIR / "mpu_log.txt"
MONEY_LOG_FILE = HASIL_DIR / "log.txt"

FEATURES = ["mean_x", "mean_y", "mean_z", "std_x", "std_y", "std_z",
            "acc_max", "acc_min", "gyro_max", "gyro_mean"]
CLASSES = ["Normal", "Diguncang", "Diangkat", "Terguling"]
CLASS_COLORS = ["#16a34a", "#d97706", "#ea580c", "#dc2626"]
BUZZER_PATTERN = {
    "Diguncang": "beep cepat",
    "Diangkat": "beep tegas berulang",
    "Terguling": "bunyi terus",
}
# Sama dengan firmware/esp32_main/esp32_main.ino: alarm aktif jika kelas bukan Normal
# dengan confidence >= 0,65 muncul 2x berturut-turut; mati setelah Normal 2x berturut-turut.
CONF_MIN = 0.65
CONFIRM_COUNT = 2
HISTORY_MAX = 600

st.set_page_config(page_title="Smart Kotak Amal", page_icon="🕌", layout="wide")


# ---------------------------------------------------------------- data & model
@st.cache_resource
def get_bundle():
    return load_bundle(DEFAULT_MODEL)


@st.cache_data
def load_dataset() -> pd.DataFrame:
    frames = [pd.read_csv(DATA_DIR / f"{c}.csv") for c in CLASSES if (DATA_DIR / f"{c}.csv").exists()]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


@st.cache_data
def load_evaluation() -> dict | None:
    try:
        return json.loads(EVAL_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def fetch_server(url: str, timeout: float = 1.5) -> dict | None:
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/dashboard.json", timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError):
        return None


def fetch_photo(url: str, timeout: float = 2.0) -> bytes | None:
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/latest.jpg", timeout=timeout) as r:
            return r.read()
    except (urllib.error.URLError, OSError):
        return None


def read_mpu_log(limit: int = HISTORY_MAX) -> pd.DataFrame:
    """Riwayat prediksi panjang dari hasil/mpu_log.txt (hanya ada jika server.py jalan di laptop ini)."""
    rows = []
    if MPU_LOG_FILE.exists():
        pat = re.compile(r"^(\S+) \| label=(\S+) confidence=([\d.]+)")
        for line in MPU_LOG_FILE.read_text(encoding="utf-8", errors="ignore").splitlines()[-limit:]:
            m = pat.match(line.strip())
            if m:
                rows.append({"waktu": pd.to_datetime(m[1]), "label": m[2], "confidence": float(m[3])})
    return pd.DataFrame(rows)


def read_money_log(limit: int = 200) -> pd.DataFrame:
    rows = []
    if MONEY_LOG_FILE.exists():
        pat = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) \| \S+ cam=(\S+) status=(\S+) total=Rp([\d.]+) n=(\d+)")
        for line in MONEY_LOG_FILE.read_text(encoding="utf-8", errors="ignore").splitlines()[-limit:]:
            m = pat.match(line.strip())
            if m:
                rows.append({"waktu": pd.to_datetime(m[1]), "cam": m[2], "status": m[3],
                             "nominal": int(m[4].replace(".", "")), "jumlah_uang": int(m[5])})
    return pd.DataFrame(rows)


def rp(n) -> str:
    return f"Rp{int(n or 0):,}".replace(",", ".")


# ---------------------------------------------------------------- state
ss = st.session_state
ss.setdefault("history", [])          # list of dict: waktu, label, confidence, sumber, fitur...
ss.setdefault("last_live_time", None)
ss.setdefault("alarm", None)
ss.setdefault("streak", {"label": None, "n": 0, "normal": 0})
ss.setdefault("sim_scenario", "Acak")
ss.setdefault("sim_current", None)
ss.setdefault("sim_left", 0)
ss.setdefault("chat", [])


def update_alarm(label: str, conf: float):
    """Tiru logika aktuator firmware supaya status buzzer di dashboard sama dengan perangkat."""
    s = ss.streak
    if label == "Normal":
        s["normal"] += 1
        s["label"], s["n"] = None, 0
        if s["normal"] >= CONFIRM_COUNT:
            ss.alarm = None
        return
    s["normal"] = 0
    if conf < CONF_MIN:
        s["label"], s["n"] = None, 0
        return
    s["n"] = s["n"] + 1 if s["label"] == label else 1
    s["label"] = label
    if s["n"] >= CONFIRM_COUNT:
        ss.alarm = label


def push_history(entry: dict):
    ss.history.append(entry)
    if len(ss.history) > HISTORY_MAX:
        del ss.history[: len(ss.history) - HISTORY_MAX]
    update_alarm(entry["label"], entry["confidence"])


def simulate_step(df: pd.DataFrame, bundle) -> dict:
    """Ambil satu baris nyata dari dataset sesuai skenario, lalu prediksi dengan model."""
    scenario = ss.sim_scenario
    if scenario == "Acak":
        # skenario berganti tiap beberapa detik; Normal paling sering seperti kondisi di masjid
        if ss.sim_left <= 0 or ss.sim_current is None:
            ss.sim_current = random.choices(CLASSES, weights=[5, 2, 2, 1])[0]
            ss.sim_left = random.randint(4, 10)
        ss.sim_left -= 1
        scenario = ss.sim_current
    pool = df[df["label"] == scenario]
    row = pool.sample(1).iloc[0]
    feats = {k: float(row[k]) for k in FEATURES}
    pred = predict_features(feats, bundle=bundle)
    return {"waktu": datetime.now(), "label": pred["label"], "confidence": pred["confidence"],
            "skenario": scenario, "sumber": f"simulasi ({row['sesi']})", **feats}


# ---------------------------------------------------------------- sidebar
st.sidebar.title("Pengaturan")
mode = st.sidebar.radio("Sumber data", ["Simulasi", "Live (server.py)"],
                        help="Simulasi tidak butuh ESP32, server, MQTT, maupun internet.")
server_url = st.sidebar.text_input("URL server.py", "http://localhost:8000",
                                   disabled=mode != "Live (server.py)")
interval = st.sidebar.slider("Interval refresh (detik)", 1, 5, 1)
if mode == "Simulasi":
    ss.sim_scenario = st.sidebar.selectbox(
        "Skenario gerakan", ["Acak"] + CLASSES,
        help="Baris diambil dari data_bersih/<Label>.csv (data sensor asli), lalu diprediksi model.")
running = st.sidebar.toggle("Jalankan", value=True)
if st.sidebar.button("Hapus riwayat dashboard"):
    ss.history, ss.alarm = [], None
    ss.streak = {"label": None, "n": 0, "normal": 0}

st.sidebar.divider()
st.sidebar.subheader("AI Assistant (opsional)")
llm_provider = st.sidebar.selectbox("Penyedia LLM", ["Nonaktif", "Gemini API", "Ollama (lokal)"])
if llm_provider == "Gemini API":
    llm_model = st.sidebar.text_input("Model Gemini", "gemini-2.5-flash")
    try:
        _secret_key = st.secrets.get("GEMINI_API_KEY")
    except Exception:  # tidak ada secrets.toml
        _secret_key = None
    gemini_key = os.environ.get("GEMINI_API_KEY") or _secret_key
    st.sidebar.caption("API key: " + ("ditemukan" if gemini_key else
                       "belum ada. Set env GEMINI_API_KEY atau .streamlit/secrets.toml"))
elif llm_provider == "Ollama (lokal)":
    llm_model = st.sidebar.text_input("Model Ollama", "llama3.2")
    ollama_url = st.sidebar.text_input("URL Ollama", "http://localhost:11434")

try:
    bundle = get_bundle()
except Exception as e:  # model hilang / versi sklearn tidak cocok
    bundle = None
    st.sidebar.error(f"Model MPU tidak dimuat: {e}")
dataset = load_dataset()
evaluation = load_evaluation()

# ---------------------------------------------------------------- header
st.title("🕌 Smart Kotak Amal — Dashboard AI + IoT")
st.caption("Team BesokKamis · SIC Batch 8 Stage 3 · MPU6050 → ESP32 → HTTP → Random Forest → buzzer/LCD + dashboard")

tab_live, tab_hist, tab_donasi, tab_model, tab_ai = st.tabs(
    ["📡 Monitoring", "📈 Histori", "💰 Donasi", "🧠 Evaluasi Model", "💬 AI Assistant"])


# ---------------------------------------------------------------- monitoring (auto refresh)
def collect_tick() -> dict | None:
    """Ambil satu data terbaru dari sumber yang dipilih. Mengembalikan payload server (mode live)."""
    if mode == "Simulasi":
        if bundle is not None and not dataset.empty:
            push_history(simulate_step(dataset, bundle))
        return None
    payload = fetch_server(server_url)
    if payload and payload.get("mpu", {}).get("waktu") and payload["mpu"]["waktu"] != ss.last_live_time:
        ss.last_live_time = payload["mpu"]["waktu"]
        feats = payload.get("mpu_features") or {}
        push_history({"waktu": pd.to_datetime(payload["mpu"]["waktu"]),
                      "label": payload["mpu"]["label"], "confidence": float(payload["mpu"]["confidence"]),
                      "skenario": None, "sumber": "ESP32 (HTTP)",
                      **{k: feats.get(k) for k in FEATURES}})
    ss.live_payload = payload
    return payload


@st.fragment(run_every=interval if running else None)
def monitoring_panel():
    payload = collect_tick() if running else ss.get("live_payload")
    latest = ss.history[-1] if ss.history else None

    c1, c2, c3, c4 = st.columns(4)
    if mode == "Live (server.py)":
        online = payload is not None
        c1.metric("Koneksi server", "Online" if online else "Offline")
        if not online:
            st.warning(f"server.py tidak menjawab di {server_url}. Jalankan server, atau pilih mode Simulasi.")
        elif not payload.get("mpu_enabled"):
            st.warning("server.py jalan tetapi model MPU tidak dimuat.")
    else:
        c1.metric("Mode", "Simulasi", help="Replay data sensor asli dari data_bersih/")

    if latest is None:
        c2.metric("Prediksi", "-")
        c3.metric("Confidence", "-")
        c4.metric("Buzzer", "-")
        st.info("Menunggu data sensor pertama…")
        return

    age = (datetime.now() - pd.to_datetime(latest["waktu"]).to_pydatetime().replace(tzinfo=None)).total_seconds()
    c2.metric("Prediksi model", latest["label"])
    c3.metric("Confidence", f"{latest['confidence'] * 100:.1f}%")
    c4.metric("Buzzer / LCD", "ALARM" if ss.alarm else "Diam",
              BUZZER_PATTERN.get(ss.alarm, "LCD: Kotak Amal") if ss.alarm else None,
              delta_color="inverse")

    if ss.alarm:
        st.error(f"🚨 PERINGATAN! Kotak **{ss.alarm}** — buzzer {BUZZER_PATTERN[ss.alarm]}, "
                 f"LCD: `PERINGATAN! / Kotak {ss.alarm}`")
    elif latest["label"] != "Normal":
        st.warning(f"Terdeteksi **{latest['label']}**, menunggu konfirmasi {CONFIRM_COUNT} detik "
                   f"berturut-turut (confidence ≥ {CONF_MIN:.0%}) sebelum alarm.")
    else:
        st.success("Kotak dalam kondisi Normal.")

    meta = f"Sumber: {latest['sumber']} · data {age:.0f} detik lalu"
    if latest.get("skenario"):
        benar = "✅ sesuai" if latest["skenario"] == latest["label"] else "❌ berbeda"
        meta += f" · skenario asli: {latest['skenario']} ({benar})"
    st.caption(meta)

    left, right = st.columns([3, 2])
    with left:
        st.markdown("**Fitur sensor MPU6050 (1 detik terakhir)**")
        cols = st.columns(5)
        for i, k in enumerate(FEATURES):
            v = latest.get(k)
            cols[i % 5].metric(k, "-" if v is None else (f"{v:.1f}" if abs(v) >= 10 else f"{v:.3f}"))
    with right:
        st.markdown("**Probabilitas per kelas**")
        if bundle is not None and all(latest.get(k) is not None for k in FEATURES):
            proba = bundle["model"].predict_proba([[latest[k] for k in FEATURES]])[0]
            pdf = pd.DataFrame({"kelas": list(bundle["model"].classes_), "probabilitas": proba})
            st.altair_chart(
                alt.Chart(pdf).mark_bar().encode(
                    x=alt.X("probabilitas:Q", scale=alt.Scale(domain=[0, 1]), axis=alt.Axis(format="%")),
                    y=alt.Y("kelas:N", sort=CLASSES, title=None),
                    color=alt.Color("kelas:N", scale=alt.Scale(domain=CLASSES, range=CLASS_COLORS), legend=None),
                ).properties(height=160),
                width="stretch")
        else:
            st.caption("Probabilitas tidak tersedia (fitur atau model belum ada).")

    hist = pd.DataFrame(ss.history[-60:])
    st.markdown("**Grafik berjalan: acc_max & gyro_max (60 data terakhir)**")
    g1, g2 = st.columns(2)
    for col, feat, unit, warna in ((g1, "acc_max", "g", "#2563eb"), (g2, "gyro_max", "°/s", "#9333ea")):
        col.altair_chart(
            alt.Chart(hist.dropna(subset=[feat])).mark_line(color=warna, point=alt.OverlayMarkDef(color=warna)).encode(
                x=alt.X("waktu:T", title=None, axis=alt.Axis(format="%H:%M:%S")), y=alt.Y(f"{feat}:Q", title=f"{feat} ({unit})"),
                tooltip=["waktu:T", "label:N", alt.Tooltip(f"{feat}:Q", format=".3f")],
            ).properties(height=200),
            width="stretch")


with tab_live:
    monitoring_panel()


# ---------------------------------------------------------------- histori
with tab_hist:
    st.subheader("Grafik historis prediksi")
    src = st.radio("Data histori", ["Sesi dashboard ini", "hasil/mpu_log.txt (server)"], horizontal=True)
    hist = pd.DataFrame(ss.history) if src == "Sesi dashboard ini" else read_mpu_log()
    if hist.empty:
        st.info("Belum ada riwayat. Jalankan mode Simulasi/Live, atau pastikan hasil/mpu_log.txt ada.")
    else:
        hist["waktu"] = pd.to_datetime(hist["waktu"])
        color = alt.Color("label:N", scale=alt.Scale(domain=CLASSES, range=CLASS_COLORS), title="Kelas")
        st.markdown("**Timeline kelas & confidence**")
        st.altair_chart(
            alt.Chart(hist).mark_circle(size=60).encode(
                x=alt.X("waktu:T", title="Waktu"),
                y=alt.Y("confidence:Q", scale=alt.Scale(domain=[0, 1]), axis=alt.Axis(format="%")),
                color=color, tooltip=["waktu:T", "label:N", alt.Tooltip("confidence:Q", format=".2f")],
            ).properties(height=260)
            + alt.Chart(pd.DataFrame({"y": [CONF_MIN]})).mark_rule(strokeDash=[4, 4], color="gray").encode(y="y:Q"),
            width="stretch")
        a, b = st.columns(2)
        with a:
            st.markdown("**Jumlah prediksi per kelas**")
            counts = hist["label"].value_counts().reindex(CLASSES, fill_value=0).reset_index()
            counts.columns = ["label", "jumlah"]
            st.altair_chart(alt.Chart(counts).mark_bar().encode(
                x=alt.X("label:N", sort=CLASSES, title=None), y="jumlah:Q", color=color,
                tooltip=["label", "jumlah"]).properties(height=240), width="stretch")
        with b:
            if "acc_max" in hist and hist["acc_max"].notna().any():
                st.markdown("**acc_max (g) dari waktu ke waktu**")
                st.altair_chart(alt.Chart(hist).mark_line().encode(
                    x=alt.X("waktu:T", title=None, axis=alt.Axis(format="%H:%M:%S")), y=alt.Y("acc_max:Q", title="g"),
                ).properties(height=240), width="stretch")
            else:
                st.caption("Log server hanya berisi label dan confidence; grafik fitur tersedia di riwayat sesi.")
        with st.expander("Tabel riwayat"):
            st.dataframe(hist.sort_values("waktu", ascending=False), width="stretch", hide_index=True)
            st.download_button("Unduh CSV", hist.to_csv(index=False).encode(), "riwayat_prediksi.csv", "text/csv")


# ---------------------------------------------------------------- donasi
with tab_donasi:
    st.subheader("Donasi uang kertas (ESP32-CAM + model deteksi uang)")
    payload = fetch_server(server_url) if mode == "Live (server.py)" else None
    money_log = read_money_log()
    if payload:
        money = payload.get("money") or {}
        c1, c2, c3 = st.columns(3)
        c1.metric("Total terkumpul", rp(payload.get("terkumpul")))
        c2.metric("Deteksi terakhir", money.get("status", "-"))
        c3.metric("Nominal foto terakhir", rp(money.get("total")))
        items = money.get("items") or []
        if items:
            st.dataframe(pd.DataFrame(items)[["kelas", "nominal", "confidence", "yakin"]],
                         hide_index=True, width="stretch")
        if payload.get("photo"):
            img = fetch_photo(server_url)
            if img:
                st.image(img, caption=payload["photo"]["label"], width=420)
    elif mode == "Live (server.py)":
        st.warning("server.py offline; data donasi live tidak tersedia.")
    else:
        st.info("Mode Simulasi hanya memutar ulang data MPU6050. Data donasi di bawah dibaca dari hasil/log.txt jika ada.")

    if not money_log.empty:
        ok = money_log[money_log["status"] == "ok"].copy()
        st.markdown("**Riwayat donasi tercatat (hasil/log.txt)**")
        if not ok.empty:
            ok["kumulatif"] = ok["nominal"].cumsum()
            st.altair_chart(alt.Chart(ok).mark_area(opacity=0.5, line=True).encode(
                x=alt.X("waktu:T", title=None, axis=alt.Axis(format="%H:%M:%S")), y=alt.Y("kumulatif:Q", title="Rupiah"),
                tooltip=["waktu:T", "nominal:Q", "kumulatif:Q"]).properties(height=220),
                width="stretch")
        st.dataframe(money_log.sort_values("waktu", ascending=False), hide_index=True, width="stretch")
    else:
        st.caption("Belum ada hasil/log.txt di laptop ini.")


# ---------------------------------------------------------------- evaluasi model
with tab_model:
    st.subheader("Evaluasi model Random Forest (scikit-learn)")
    if not evaluation:
        st.warning(f"Laporan evaluasi tidak ditemukan: {EVAL_FILE.relative_to(ROOT)}")
    else:
        oof = evaluation["out_of_fold"]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Accuracy", f"{oof['accuracy']:.1%}")
        c2.metric("Precision (macro)", f"{oof['macro_precision']:.1%}")
        c3.metric("Recall (macro)", f"{oof['macro_recall']:.1%}")
        c4.metric("F1-score (macro)", f"{oof['macro_f1']:.1%}")
        st.caption(f"{evaluation['validation']} · {evaluation['rows']} baris · "
                   f"{len(evaluation['unique_sessions'])} sesi · sklearn {evaluation.get('scikit_learn_version', '-')}")

        a, b = st.columns(2)
        with a:
            st.markdown("**Confusion matrix (out-of-fold)**")
            labels = oof["confusion_matrix_labels_order"]
            cm = pd.DataFrame([{"aktual": labels[i], "prediksi": labels[j], "jumlah": v}
                               for i, r in enumerate(oof["confusion_matrix"]) for j, v in enumerate(r)])
            base = alt.Chart(cm).encode(x=alt.X("prediksi:N", sort=labels), y=alt.Y("aktual:N", sort=labels))
            st.altair_chart(
                base.mark_rect().encode(color=alt.Color("jumlah:Q", scale=alt.Scale(scheme="blues"), legend=None))
                + base.mark_text(fontSize=14).encode(
                    text="jumlah:Q",
                    color=alt.condition(alt.datum.jumlah > 80, alt.value("white"), alt.value("black"))
                ).properties(height=300),
                width="stretch")
        with b:
            st.markdown("**Laporan per kelas**")
            rep = pd.DataFrame(oof["classification_report"]).T
            rep = rep.loc[[c for c in CLASSES if c in rep.index]]
            st.dataframe(rep.style.format({"precision": "{:.3f}", "recall": "{:.3f}",
                                           "f1-score": "{:.3f}", "support": "{:.0f}"}),
                         width="stretch")
            st.markdown("**Akurasi per fold (split berdasarkan sesi)**")
            folds = pd.DataFrame(evaluation["folds"])[["fold", "test_sessions", "accuracy", "test_rows"]]
            folds["test_sessions"] = folds["test_sessions"].apply(", ".join)
            st.dataframe(folds, hide_index=True, width="stretch")
        if evaluation.get("data_limitations"):
            st.caption("Keterbatasan data: " + evaluation["data_limitations"])

        if bundle is not None and hasattr(bundle["model"], "feature_importances_"):
            st.markdown("**Kepentingan fitur**")
            fi = pd.DataFrame({"fitur": bundle["features"], "importance": bundle["model"].feature_importances_})
            st.altair_chart(alt.Chart(fi).mark_bar().encode(
                x="importance:Q", y=alt.Y("fitur:N", sort="-x", title=None)).properties(height=260),
                width="stretch")

    if not dataset.empty:
        with st.expander("Contoh dataset berlabel (data_bersih/)"):
            st.write(dataset["label"].value_counts().reindex(CLASSES))
            st.dataframe(dataset.groupby("label").head(3), hide_index=True, width="stretch")


# ---------------------------------------------------------------- AI assistant
def build_context() -> dict:
    """Konteks faktual untuk LLM: hanya data yang benar-benar ada di dashboard."""
    hist = pd.DataFrame(ss.history)
    ctx = {"mode_sumber_data": mode, "waktu_sekarang": datetime.now().isoformat(timespec="seconds")}
    if hist.empty:
        ctx["prediksi_terbaru"] = "TIDAK TERSEDIA (belum ada data sensor)"
    else:
        last = hist.iloc[-1]
        ctx["prediksi_terbaru"] = {
            "waktu": str(last["waktu"]), "label": last["label"],
            "confidence": round(float(last["confidence"]), 3),
            "fitur_sensor": {k: (None if pd.isna(last.get(k)) else round(float(last[k]), 4)) for k in FEATURES},
        }
        recent = hist.tail(60)
        ctx["ringkasan_60_data_terakhir"] = {
            "jumlah_per_kelas": recent["label"].value_counts().to_dict(),
            "confidence_rata2": round(float(recent["confidence"].mean()), 3),
            "acc_max_tertinggi": None if recent["acc_max"].isna().all() else round(float(recent["acc_max"].max()), 3),
            "gyro_max_tertinggi": None if recent["gyro_max"].isna().all() else round(float(recent["gyro_max"].max()), 2),
        }
    ctx["status_aktuator"] = {"alarm_buzzer": ss.alarm or "tidak aktif",
                              "aturan": f"alarm jika kelas non-Normal conf>={CONF_MIN} {CONFIRM_COUNT}x berturut-turut"}
    if dataset is not None and not dataset.empty:
        ctx["rata2_fitur_dataset_per_kelas"] = (
            dataset.groupby("label")[["acc_max", "std_z", "gyro_max", "mean_z"]].mean().round(3).to_dict(orient="index"))
    if evaluation:
        o = evaluation["out_of_fold"]
        ctx["kinerja_model"] = {"accuracy": round(o["accuracy"], 3), "macro_f1": round(o["macro_f1"], 3)}
    payload = ss.get("live_payload") if mode == "Live (server.py)" else None
    if payload:
        ctx["donasi"] = {"terkumpul_rupiah": payload.get("terkumpul"),
                         "deteksi_terakhir": {k: (payload.get("money") or {}).get(k) for k in ("waktu", "status", "total")}}
    else:
        ctx["donasi"] = "TIDAK TERSEDIA di mode ini"
    return ctx


SYSTEM_PROMPT = (
    "Kamu adalah asisten untuk pengurus masjid yang memantau Smart Kotak Amal. "
    "Sistem memakai sensor MPU6050 dan model Random Forest dengan 4 kelas: Normal, Diguncang, Diangkat, Terguling. "
    "Jawab dalam Bahasa Indonesia, singkat dan jelas. Gunakan HANYA data pada KONTEKS. "
    "Jangan mengarang nilai sensor, confidence, prediksi, atau nominal donasi. "
    "Jika data yang ditanyakan tidak ada di konteks, katakan bahwa data tidak tersedia. "
    "Rekomendasi bersifat saran pemeriksaan, bukan pengganti sistem keamanan atau keputusan pengurus."
)


def ask_llm(question: str, ctx: dict) -> str:
    prompt = f"KONTEKS (JSON):\n{json.dumps(ctx, ensure_ascii=False, default=str)}\n\nPERTANYAAN: {question}"
    if llm_provider == "Gemini API":
        if not gemini_key:
            raise RuntimeError("GEMINI_API_KEY belum diatur")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{llm_model}:generateContent"
        body = {"system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.2}}
        req = urllib.request.Request(url, json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "x-goog-api-key": gemini_key})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read().decode())
        return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
    if llm_provider == "Ollama (lokal)":
        body = {"model": llm_model, "stream": False, "options": {"temperature": 0.2},
                "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}]}
        req = urllib.request.Request(ollama_url.rstrip("/") + "/api/chat", json.dumps(body).encode(),
                                     method="POST", headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode())["message"]["content"]
    raise RuntimeError("LLM nonaktif")


def offline_summary(ctx: dict) -> str:
    """Ringkasan tanpa LLM supaya assistant tetap berguna saat offline."""
    p = ctx.get("prediksi_terbaru")
    if not isinstance(p, dict):
        return "Data sensor belum tersedia, jadi belum ada kondisi yang bisa dijelaskan."
    f = p["fitur_sensor"]
    lines = [f"Prediksi terbaru **{p['label']}** (confidence {p['confidence']:.0%}) pada {p['waktu'][:19]}."]
    if f.get("acc_max") is not None:
        lines.append(f"acc_max {f['acc_max']:.2f} g, std_z {f['std_z']:.3f}, gyro_max {f['gyro_max']:.1f} °/s, "
                     f"mean_z {f['mean_z']:.2f} g.")
    ref = ctx.get("rata2_fitur_dataset_per_kelas", {}).get(p["label"])
    if ref:
        lines.append(f"Rata-rata kelas {p['label']} di dataset: acc_max {ref['acc_max']:.2f} g, "
                     f"gyro_max {ref['gyro_max']:.1f} °/s, mean_z {ref['mean_z']:.2f} g.")
    r = ctx.get("ringkasan_60_data_terakhir")
    if r:
        dist = ", ".join(f"{k} {v}x" for k, v in r["jumlah_per_kelas"].items())
        lines.append(f"{sum(r['jumlah_per_kelas'].values())} data terakhir: {dist}.")
    lines.append(f"Alarm buzzer: {ctx['status_aktuator']['alarm_buzzer']}.")
    if p["label"] != "Normal":
        lines.append("Saran: periksa kondisi kotak amal secara langsung atau lewat CCTV masjid.")
    return "  \n".join(lines)


with tab_ai:
    st.subheader("AI Assistant (opsional)")
    st.caption("LLM hanya menerima konteks dari dashboard ini (prediksi, fitur sensor, ringkasan histori, "
               "status buzzer, kinerja model). Sistem inti tetap berjalan tanpa LLM.")
    st.button("🔄 Perbarui konteks dari data terbaru")  # klik = rerun penuh, konteks dibangun ulang
    ctx = build_context()
    with st.expander("Konteks yang dikirim ke LLM"):
        st.json(ctx)
    st.markdown("**Ringkasan otomatis (tanpa LLM)**")
    st.info(offline_summary(ctx))

    examples = ["Mengapa sistem memprediksi kondisi saat ini?",
                "Ringkas pola gerakan 1 menit terakhir.",
                "Apa yang harus diperiksa pengurus sekarang?"]
    ex_cols = st.columns(len(examples))
    clicked = next((q for i, q in enumerate(examples) if ex_cols[i].button(q, width="stretch")), None)

    for msg in ss.chat:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
    question = st.chat_input("Tanya kondisi kotak amal…") or clicked
    if question:
        ss.chat.append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(question)
        with st.chat_message("assistant"):
            if llm_provider == "Nonaktif":
                answer = "LLM nonaktif. Berikut ringkasan dari data yang tersedia:  \n" + offline_summary(ctx)
            else:
                try:
                    with st.spinner("Menghubungi LLM…"):
                        answer = ask_llm(question, ctx)
                except Exception as e:
                    answer = (f"LLM tidak tersedia ({type(e).__name__}: {e}). "
                              "Ringkasan dari data yang tersedia:  \n" + offline_summary(ctx))
            st.markdown(answer)
        ss.chat.append({"role": "assistant", "content": answer})
