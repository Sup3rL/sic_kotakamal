"""Dashboard Streamlit Smart Kotak Amal (SIC Stage 3).

Isi dashboard sesuai guideline bagian G:
    - data sensor MPU6050 real-time (10 fitur per detik)
    - hasil prediksi Random Forest + confidence + status buzzer
    - grafik historis (fitur, prediksi, distribusi kelas, donasi)
    - data live dari ESP32 melalui HTTP (server.py)
    - evaluasi model (accuracy, precision, recall, F1, confusion matrix)

Jalankan dari root repository, memakai venv AI:
    ai/.venv/bin/streamlit run dashboard.py          # Linux
    ai\\.venv\\Scripts\\streamlit run dashboard.py      # Windows

Butuh server.py berjalan (default http://localhost:8000) dan ESP32 utama yang mengirim fitur MPU.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path

import altair as alt
import pandas as pd
import requests
import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from ai.mpu6050.predict import load_bundle  # noqa: E402

DATA_DIR = ROOT / "data_bersih"
OUT_DIR = ROOT / "hasil"
EVAL_FILE = ROOT / "ai" / "mpu6050" / "models" / "mpu6050_rf_evaluation.json"

FEATURES = [
    "mean_x", "mean_y", "mean_z", "std_x", "std_y", "std_z",
    "acc_max", "acc_min", "gyro_max", "gyro_mean",
]
CLASSES = ["Normal", "Diguncang", "Diangkat", "Terguling"]
CLASS_COLORS = ["#16a34a", "#f59e0b", "#ea580c", "#dc2626"]
FEATURE_UNITS = {k: "g" for k in FEATURES[:8]} | {"gyro_max": "°/s", "gyro_mean": "°/s"}

# Sama dengan firmware/esp32_main/esp32_main.ino (MPU_CONF_MIN, MPU_CONFIRM_COUNT, buzzerTick)
CONF_MIN = 0.65
CONFIRM_COUNT = 2
BUZZER_PATTERN = {
    "Normal": "Mati",
    "Diguncang": "Beep cepat",
    "Diangkat": "Beep berulang",
    "Terguling": "Bunyi terus",
}

HISTORY_MAX = 600

st.set_page_config(page_title="Smart Kotak Amal — Dashboard", page_icon="🕌", layout="wide")


# ---------------------------------------------------------------- data & model
@st.cache_resource
def get_bundle():
    return load_bundle()


@st.cache_data
def load_dataset() -> pd.DataFrame:
    frames = [pd.read_csv(DATA_DIR / f"{c}.csv") for c in CLASSES if (DATA_DIR / f"{c}.csv").exists()]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=FEATURES + ["label", "sesi"])


@st.cache_data
def load_evaluation() -> dict | None:
    try:
        return json.loads(EVAL_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def format_rp(n) -> str:
    return f"Rp{int(n or 0):,}".replace(",", ".")


def alarm_from_history(df: pd.DataFrame) -> str:
    """Tiru logika alarm firmware: kelas bahaya dengan conf >= 0.65 dua kali berturut-turut
    menyalakan alarm, dua kali Normal berturut-turut mematikannya."""
    alarm, alert_streak, normal_streak = "Normal", 0, 0
    for label, conf in zip(df["label"], df["confidence"]):
        if label == "Normal":
            alert_streak = 0
            normal_streak += 1
            if normal_streak >= CONFIRM_COUNT:
                alarm = "Normal"
        elif conf >= CONF_MIN:
            normal_streak = 0
            alert_streak += 1
            if alert_streak >= CONFIRM_COUNT:
                alarm = label
    return alarm


# ---------------------------------------------------------------- sumber data
def fetch_live(server: str):
    """Ambil riwayat MPU dan ringkasan dari server.py. Mengembalikan (df, payload, error)."""
    try:
        payload = requests.get(f"{server}/dashboard.json", timeout=2).json()
        try:
            hist = requests.get(f"{server}/mpu/history", timeout=2).json()
        except (requests.RequestException, ValueError):
            hist = payload.get("mpu_history", [])  # server versi lama
    except (requests.RequestException, ValueError) as e:
        return None, None, str(e)
    df = pd.DataFrame(hist)
    if not df.empty:
        df["waktu"] = pd.to_datetime(df["waktu"])
        df = df.sort_values("waktu").reset_index(drop=True)
    return df, payload, None


def parse_donation_log() -> pd.DataFrame:
    """hasil/log.txt -> tabel donasi. Contoh baris:
    2026-12-02 02:10:12 | 02:10:12 cam=top status=ok total=Rp10.000 n=1 k10000@0.93"""
    path = OUT_DIR / "log.txt"
    if not path.exists():
        return pd.DataFrame()
    pat = re.compile(r"^(\S+ \S+) \| \S+ cam=(\S+) status=(\S+) total=Rp([\d.]+) n=(\d+)\s*(.*)$")
    rows = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = pat.match(line.strip())
        if m:
            rows.append({
                "waktu": pd.to_datetime(m[1]), "cam": m[2], "status": m[3],
                "nominal": int(m[4].replace(".", "")), "jumlah_objek": int(m[5]), "deteksi": m[6],
            })
    return pd.DataFrame(rows)



# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("Pengaturan")
    server = st.text_input("Alamat server.py", "http://localhost:8000").rstrip("/")
    refresh = st.slider("Interval refresh (detik)", 1, 10, 1)
    window = st.slider("Panjang grafik (data terakhir)", 30, HISTORY_MAX, 120, step=30)
    st.divider()
    st.caption(f"Alarm buzzer: kelas bahaya dengan confidence ≥ {CONF_MIN:.2f} "
               f"sebanyak {CONFIRM_COUNT}× berturut-turut (logika firmware).")

st.title("🕌 Smart Kotak Amal — Dashboard Monitoring AI")
st.caption("Team BesokKamis · SIC Batch 8 Stage 3 · MPU6050 → HTTP → Random Forest → Buzzer/LCD + Dashboard")

tab_mon, tab_don, tab_model = st.tabs(["📡 Monitoring Keamanan", "💰 Donasi", "📊 Model & Dataset"])


# ---------------------------------------------------------------- tab monitoring
@st.fragment(run_every=refresh)
def monitoring():
    df, payload, err = fetch_live(server)
    if err:
        st.error(f"Tidak bisa terhubung ke {server}: {err}. Jalankan server.py terlebih dahulu.")
        return
    if not payload.get("mpu_enabled"):
        st.warning("Server berjalan, tetapi model MPU tidak dimuat.")
    src = f"🟢 Live dari {server}"

    if df is None or df.empty:
        st.info(f"{src} — belum ada prediksi. Pastikan ESP32 main mengirim ke POST /mpu/predict.")
        return

    last = df.iloc[-1]
    alarm = alarm_from_history(df.tail(20))
    age = (datetime.now() - last["waktu"].to_pydatetime()).total_seconds()
    st.caption(f"{src} · update terakhir {last['waktu']:%H:%M:%S} ({age:.0f} detik lalu) · {len(df)} prediksi tersimpan")
    if age > 10:
        st.warning("Data lebih dari 10 detik tidak berubah — cek koneksi ESP32 main.")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Prediksi model", last["label"])
    c2.metric("Confidence", f"{last['confidence'] * 100:.1f}%")
    c3.metric("Status alarm", alarm if alarm != "Normal" else "Aman")
    c4.metric("Buzzer", BUZZER_PATTERN.get(alarm, "-"))
    if alarm != "Normal":
        st.error(f"⚠️ Gerakan mencurigakan terdeteksi: **{alarm}**. Buzzer aktif ({BUZZER_PATTERN[alarm]}).")

    st.subheader("Data sensor real-time (fitur 1 detik terakhir)")
    cols = st.columns(5)
    for i, k in enumerate(FEATURES):
        val = last.get(k)
        cols[i % 5].metric(k, "-" if pd.isna(val) else f"{val:.3f} {FEATURE_UNITS[k]}")

    view = df.tail(window)
    st.subheader("Grafik historis")
    g1, g2 = st.columns(2)
    with g1:
        st.markdown("**Percepatan (g)**")
        st.line_chart(view.set_index("waktu")[[c for c in ["acc_max", "acc_min", "mean_z"] if c in view]],
                      height=240)
    with g2:
        st.markdown("**Kecepatan sudut (°/s)**")
        st.line_chart(view.set_index("waktu")[[c for c in ["gyro_max", "gyro_mean"] if c in view]], height=240)

    color = alt.Color("label:N", scale=alt.Scale(domain=CLASSES, range=CLASS_COLORS), title="Kelas")
    g3, g4 = st.columns([2, 1])
    with g3:
        st.markdown("**Timeline prediksi & confidence**")
        chart = alt.Chart(view).mark_circle(size=60).encode(
            x=alt.X("waktu:T", title=None),
            y=alt.Y("confidence:Q", scale=alt.Scale(domain=[0, 1]), title="Confidence"),
            color=color, tooltip=["waktu:T", "label:N", alt.Tooltip("confidence:Q", format=".2f")],
        )
        rule = alt.Chart(pd.DataFrame({"y": [CONF_MIN]})).mark_rule(strokeDash=[4, 4], color="gray").encode(y="y:Q")
        st.altair_chart(chart + rule, width="stretch")
    with g4:
        st.markdown("**Distribusi prediksi**")
        dist = view["label"].value_counts().reindex(CLASSES, fill_value=0).rename_axis("label").reset_index(name="jumlah")
        st.altair_chart(alt.Chart(dist).mark_bar().encode(
            x=alt.X("label:N", sort=CLASSES, title=None), y=alt.Y("jumlah:Q", title="Jumlah"), color=color,
        ), width="stretch")

    st.markdown("**Riwayat prediksi terbaru**")
    table_cols = ["waktu", "label", "confidence", "acc_max", "gyro_max"]
    st.dataframe(df[table_cols].tail(20).iloc[::-1], hide_index=True, width="stretch",
                 column_config={"waktu": st.column_config.DatetimeColumn(format="HH:mm:ss"),
                                "confidence": st.column_config.ProgressColumn(min_value=0, max_value=1, format="%.2f")})



with tab_mon:
    monitoring()


# ---------------------------------------------------------------- tab donasi
@st.fragment(run_every=max(refresh, 3))
def donasi():
    payload = None
    try:
        payload = requests.get(f"{server}/dashboard.json", timeout=2).json()
    except (requests.RequestException, ValueError):
        pass
    log = parse_donation_log()
    if payload:
        terkumpul = payload.get("terkumpul", 0)
    else:
        try:
            terkumpul = json.loads((OUT_DIR / "total.json").read_text(encoding="utf-8")).get("terkumpul", 0)
        except (OSError, ValueError):
            terkumpul = None

    c1, c2, c3 = st.columns(3)
    c1.metric("Total terkumpul (status ok)", format_rp(terkumpul) if terkumpul is not None else "-")
    c2.metric("Foto diproses", len(log))
    c3.metric("Perlu cek ulang (ragu/unknown)", int((log["status"] != "ok").sum()) if not log.empty else 0)

    left, right = st.columns([3, 2])
    with left:
        if log.empty:
            st.info("Belum ada hasil deteksi uang di hasil/log.txt.")
        else:
            ok = log[log["status"] == "ok"].copy()
            if not ok.empty:
                ok["kumulatif"] = ok["nominal"].cumsum()
                st.markdown("**Grafik donasi kumulatif**")
                st.altair_chart(alt.Chart(ok).mark_line(point=True, interpolate="step-after").encode(
                    x=alt.X("waktu:T", title=None), y=alt.Y("kumulatif:Q", title="Rupiah"),
                    tooltip=["waktu:T", "nominal:Q", "kumulatif:Q", "deteksi:N"]), width="stretch")
            st.markdown("**Status hasil deteksi**")
            st.altair_chart(alt.Chart(log).mark_bar().encode(
                x=alt.X("count():Q", title="Jumlah foto"), y=alt.Y("status:N", title=None),
                color=alt.Color("status:N", legend=None)), width="stretch")
            st.dataframe(log.iloc[::-1].head(30), hide_index=True, width="stretch")
    with right:
        money = payload.get("money") if payload else None
        if money is None and (OUT_DIR / "latest.json").exists():
            try:
                money = json.loads((OUT_DIR / "latest.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                money = None
        st.markdown("**Deteksi uang terakhir**")
        if money:
            st.write(f"Status: **{money.get('status')}** · Nominal: **{format_rp(money.get('total'))}** · "
                     f"{str(money.get('waktu', ''))[:19].replace('T', ' ')}")
            for it in money.get("items", []):
                st.write(f"- {it['kelas']} → {format_rp(it['nominal'])} (conf {it['confidence']:.2f})")
            foto = Path(money.get("foto", ""))
            boxed = OUT_DIR / foto.parent.name / foto.name
            if boxed.is_file():
                st.image(str(boxed), caption="Foto dengan kotak deteksi")
            elif payload and payload.get("photo"):
                st.image(f"{server}{payload['photo']['url']}", caption=payload["photo"]["label"])
        else:
            st.info("Belum ada hasil deteksi uang.")


with tab_don:
    donasi()


# ---------------------------------------------------------------- tab model
with tab_model:
    ev = load_evaluation()
    data = load_dataset()
    if ev:
        oof = ev["out_of_fold"]
        st.markdown(f"**{ev['model']}** · validasi: {ev['validation']} · {ev['rows']} baris · "
                    f"{len(ev['unique_sessions'])} sesi")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Accuracy", f"{oof['accuracy'] * 100:.1f}%")
        m2.metric("Precision (macro)", f"{oof['macro_precision'] * 100:.1f}%")
        m3.metric("Recall (macro)", f"{oof['macro_recall'] * 100:.1f}%")
        m4.metric("F1-score (macro)", f"{oof['macro_f1'] * 100:.1f}%")

        a, b = st.columns(2)
        with a:
            st.markdown("**Confusion matrix (out-of-fold)**")
            labels = oof["confusion_matrix_labels_order"]
            cm = pd.DataFrame([{"Aktual": labels[i], "Prediksi": labels[j], "n": v}
                               for i, row in enumerate(oof["confusion_matrix"]) for j, v in enumerate(row)])
            base = alt.Chart(cm).encode(x=alt.X("Prediksi:N", sort=labels), y=alt.Y("Aktual:N", sort=labels))
            st.altair_chart(
                base.mark_rect().encode(color=alt.Color("n:Q", scale=alt.Scale(scheme="blues"), legend=None))
                + base.mark_text(fontSize=14).encode(
                    text="n:Q", color=alt.condition("datum.n > 80", alt.value("white"), alt.value("black"))),
                width="stretch")
        with b:
            st.markdown("**Metrik per kelas**")
            rep = pd.DataFrame(oof["classification_report"]).T
            rep = rep.loc[[c for c in CLASSES if c in rep.index], ["precision", "recall", "f1-score", "support"]]
            st.dataframe(rep.style.format({"precision": "{:.3f}", "recall": "{:.3f}", "f1-score": "{:.3f}",
                                           "support": "{:.0f}"}), width="stretch")
            st.markdown("**Akurasi per fold**")
            st.dataframe(pd.DataFrame(ev["folds"])[["fold", "test_sessions", "test_rows", "accuracy"]],
                         hide_index=True, width="stretch")
        st.caption(f"Batasan data: {ev.get('data_limitations', '-')}")
    else:
        st.warning(f"Laporan evaluasi tidak ditemukan: {EVAL_FILE}")

    c, d = st.columns(2)
    with c:
        st.markdown("**Kepentingan fitur (Random Forest)**")
        try:
            model = get_bundle()["model"]
            imp = getattr(model, "feature_importances_", None)
            if imp is None and hasattr(model, "steps"):
                imp = getattr(model.steps[-1][1], "feature_importances_", None)
            if imp is not None:
                fi = pd.DataFrame({"fitur": get_bundle()["features"], "importance": imp})
                st.altair_chart(alt.Chart(fi).mark_bar().encode(
                    x="importance:Q", y=alt.Y("fitur:N", sort="-x", title=None)), width="stretch")
        except Exception as e:  # model tidak bisa dimuat
            st.warning(f"Model tidak bisa dimuat: {e}")
    with d:
        st.markdown("**Dataset (data_bersih/)**")
        if not data.empty:
            st.altair_chart(alt.Chart(data).mark_bar().encode(
                x=alt.X("label:N", sort=CLASSES, title=None), y=alt.Y("count():Q", title="Baris"),
                color=alt.Color("label:N", scale=alt.Scale(domain=CLASSES, range=CLASS_COLORS), legend=None)),
                width="stretch")
    if not data.empty:
        st.markdown("**Contoh dataset**")
        st.dataframe(data.groupby("label").head(2)[FEATURES + ["label", "sesi"]], hide_index=True,
                     width="stretch")
