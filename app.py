import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

# ---------------------------------------------------------
# Sayfa Ayarları
# ---------------------------------------------------------
st.set_page_config(
    page_title="Proje 4.1 | Tek Pedallı Sürüş & Rejeneratif Frenleme",
    page_icon="⚡",
    layout="wide",
)

# ---------------------------------------------------------
# Örnek WLTP Class 3 (1800 sn) Hız-Zaman Profili Üretici
# ---------------------------------------------------------
@st.cache_data
def generate_sample_wltp_class3() -> pd.DataFrame:
    """
    4 fazlı (Low, Medium, High, Extra High) 1800 saniyelik gerçekçi bir
    WLTP Class 3 benzeri (Time_s, Speed_kmh) sürüş profili oluşturur.
    """
    rng = np.random.default_rng(42)
    t = np.arange(0, 1801, 1, dtype=float)
    speed = np.zeros_like(t)

    # (başlangıç_sn, bitiş_sn, tepe_hız_kmh, sert_fren_mi)
    segments = [
        # Faz 1: Low (Şehir içi - 0..589 sn)
        (15, 75, 38, False),
        (95, 165, 52, True),
        (185, 250, 44, False),
        (275, 340, 56, False),
        (365, 430, 48, True),
        (455, 565, 54, False),
        # Faz 2: Medium (Banliyö - 590..1022 sn)
        (600, 710, 72, False),
        (730, 845, 76, True),
        (865, 1005, 68, False),
        # Faz 3: High (Şehirler arası - 1023..1477 sn)
        (1035, 1180, 92, False),
        (1200, 1345, 97, True),
        (1365, 1465, 88, False),
        # Faz 4: Extra High (Otoyol - 1478..1800 sn)
        (1485, 1775, 131, True),
    ]

    for start, end, peak, hard_brake in segments:
        dur = end - start
        accel_len = int(dur * 0.28)
        decel_len = int(dur * (0.12 if hard_brake else 0.25))
        cruise_len = dur - accel_len - decel_len

        # Hızlanma (yumuşak S-eğrisi)
        x_acc = np.linspace(0, np.pi, accel_len)
        acc = peak * 0.5 * (1 - np.cos(x_acc))

        # Seyir (hafif hız dalgalanmaları)
        x_cr = np.linspace(0, 4 * np.pi, cruise_len)
        cruise = peak * (0.94 + 0.06 * np.sin(x_cr) + rng.normal(0, 0.015, cruise_len))

        # Yavaşlama (frenleme)
        x_dec = np.linspace(0, np.pi, decel_len)
        dec = cruise[-1] * 0.5 * (1 + np.cos(x_dec))

        profile = np.concatenate([acc, cruise, dec])
        speed[start:end] = np.clip(profile, 0, 135)

    return pd.DataFrame({"Time_s": t.astype(int), "Speed_kmh": np.round(speed, 2)})


# ---------------------------------------------------------
# Fizik ve Enerji Hesaplama Motoru
# ---------------------------------------------------------
def calculate_regen_metrics(
    df: pd.DataFrame,
    mass_kg: float,
    regen_efficiency: float,
    max_regen_power_kw: float,
    max_regen_decel: float,
    min_regen_speed_kmh: float,
    include_road_loads: bool,
    cd_a: float,
    c_rr: float,
) -> tuple[pd.DataFrame, dict]:
    data = df.copy().sort_values("Time_s").reset_index(drop=True)

    # Temel kinematik büyüklükler
    data["dt_s"] = data["Time_s"].diff().fillna(0.0)
    data["Speed_ms"] = data["Speed_kmh"] / 3.6
    v_prev = data["Speed_ms"].shift(1).fillna(data["Speed_ms"])
    v_curr = data["Speed_ms"]
    v_avg = 0.5 * (v_prev + v_curr)

    # İvme (m/s^2)
    dt_safe = data["dt_s"].replace(0, np.nan)
    data["Accel_ms2"] = ((v_curr - v_prev) / dt_safe).fillna(0.0)

    # Mesafe (km)
    data["Dist_m"] = v_avg * data["dt_s"]
    total_distance_km = data["Dist_m"].sum() / 1000.0

    # Kinetik enerji değişimi (Joule) - Pozitif değer: yavaşlama sırasında açığa çıkan enerji
    dE_kinetic_J = 0.5 * mass_kg * (v_prev**2 - v_curr**2)

    # Yol dirençleri (İsteğe bağlı)
    g = 9.81
    rho_air = 1.225
    if include_road_loads:
        f_roll = np.where(v_avg > 0.01, c_rr * mass_kg * g, 0.0)
        f_aero = 0.5 * rho_air * cd_a * (v_avg**2)
        e_road_load_J = (f_roll + f_aero) * v_avg * data["dt_s"]
    else:
        e_road_load_J = np.zeros(len(data))

    # Yalnızca frenleme (negatif ivme) anlarını tespit et
    is_braking = (data["Accel_ms2"] < -0.02) & (data["dt_s"] > 0)

    # Tekerleklerde frenleme ile sönümlenmesi gereken net enerji (J)
    e_brake_req_J = np.where(
        is_braking, np.maximum(0.0, dE_kinetic_J - e_road_load_J), 0.0
    )

    # Frenleme anındaki toplam fren gücü (W)
    p_brake_req_W = np.where(data["dt_s"] > 0, e_brake_req_J / np.maximum(data["dt_s"], 1e-9), 0.0)

    # Tek pedallı sürüş ve motor rejenerasyon sınırları
    p_limit_power_W = max_regen_power_kw * 1000.0
    p_limit_decel_W = (mass_kg * max_regen_decel) * v_avg
    v_cutoff_ms = min_regen_speed_kmh / 3.6

    # Rejeneratif motorun karşılayabildiği mekanik frenleme gücü (W)
    regen_active = is_braking & (v_avg >= v_cutoff_ms)
    p_regen_wheel_W = np.where(
        regen_active,
        np.minimum(p_brake_req_W, np.minimum(p_limit_power_W, p_limit_decel_W)),
        0.0,
    )

    # Enerji dağılımı (J -> Wh dönüşümü: / 3600)
    e_regen_wheel_J = p_regen_wheel_W * data["dt_s"]
    e_battery_J = e_regen_wheel_J * regen_efficiency
    e_conv_loss_J = e_regen_wheel_J * (1.0 - regen_efficiency)
    e_mech_brake_J = np.maximum(0.0, e_brake_req_J - e_regen_wheel_J)

    # Çekiş (hızlanma) gücü tahmini (grafikte bağlam göstermek için)
    is_traction = (data["Accel_ms2"] > 0.02) & (data["dt_s"] > 0)
    e_traction_J = np.where(is_traction, np.maximum(0.0, -dE_kinetic_J) + e_road_load_J, 0.0)
    p_traction_kW = np.where(data["dt_s"] > 0, (e_traction_J / np.maximum(data["dt_s"], 1e-9)) / 1000.0, 0.0)

    # DataFrame'e ekle
    data["Is_Braking"] = is_braking
    data["Brake_Total_Wh"] = e_brake_req_J / 3600.0
    data["Regen_Wheel_Wh"] = e_regen_wheel_J / 3600.0
    data["Regen_Battery_Wh"] = e_battery_J / 3600.0
    data["Conv_Loss_Wh"] = e_conv_loss_J / 3600.0
    data["Mech_Brake_Wh"] = e_mech_brake_J / 3600.0

    data["Traction_Power_kW"] = p_traction_kW
    data["Regen_Battery_Power_kW"] = -(p_regen_wheel_W * regen_efficiency) / 1000.0
    data["Mech_Brake_Power_kW"] = -(
        np.where(data["dt_s"] > 0, e_mech_brake_J / np.maximum(data["dt_s"], 1e-9), 0.0)
    ) / 1000.0

    data["Cum_Regen_Battery_Wh"] = data["Regen_Battery_Wh"].cumsum()
    data["Cum_Mech_Brake_Wh"] = data["Mech_Brake_Wh"].cumsum()
    data["Cum_Brake_Total_Wh"] = data["Brake_Total_Wh"].cumsum()

    # Özet metrikler
    total_brake_wh = float(data["Brake_Total_Wh"].sum())
    total_regen_wheel_wh = float(data["Regen_Wheel_Wh"].sum())
    total_battery_wh = float(data["Regen_Battery_Wh"].sum())
    total_conv_loss_wh = float(data["Conv_Loss_Wh"].sum())
    total_mech_brake_wh = float(data["Mech_Brake_Wh"].sum())

    # Mekanik fren balatası aşınma önleme oranı:
    # Rejenerasyon olmasaydı tüm fren enerjisi (total_brake_wh) balatalarda ısıya dönüşecekti.
    pad_wear_prevented_pct = (
        (total_regen_wheel_wh / total_brake_wh) * 100.0 if total_brake_wh > 0 else 0.0
    )
    overall_recovery_pct = (
        (total_battery_wh / total_brake_wh) * 100.0 if total_brake_wh > 0 else 0.0
    )

    # Tahmini balata ömrü uzama katsayısı ve kazanılan menzil (160 Wh/km referans)
    pad_life_multiplier = (
        (total_brake_wh / total_mech_brake_wh) if total_mech_brake_wh > 1e-6 else float("inf")
    )
    extra_range_km = total_battery_wh / 160.0

    summary = {
        "total_distance_km": total_distance_km,
        "duration_s": float(data["Time_s"].max() - data["Time_s"].min()),
        "max_speed_kmh": float(data["Speed_kmh"].max()),
        "braking_seconds": float(data.loc[data["Is_Braking"], "dt_s"].sum()),
        "total_brake_wh": total_brake_wh,
        "total_regen_wheel_wh": total_regen_wheel_wh,
        "total_battery_wh": total_battery_wh,
        "total_conv_loss_wh": total_conv_loss_wh,
        "total_mech_brake_wh": total_mech_brake_wh,
        "pad_wear_prevented_pct": pad_wear_prevented_pct,
        "overall_recovery_pct": overall_recovery_pct,
        "pad_life_multiplier": pad_life_multiplier,
        "extra_range_km": extra_range_km,
        "peak_regen_kw": float(abs(data["Regen_Battery_Power_kW"].min())),
    }

    return data, summary


# ---------------------------------------------------------
# Yan Menü (Sidebar) - Veri ve Araç Parametreleri
# ---------------------------------------------------------
st.sidebar.title("⚙️ Simülasyon Ayarları")

st.sidebar.subheader("1. Sürüş Döngüsü Verisi (CSV)")
data_source = st.sidebar.radio(
    "Veri Kaynağı Seçin:",
    ["Hazır Örnek WLTP Class 3 Verisi", "Kendi EPA / WLTP CSV Dosyamı Yükle"],
)

raw_df = None
if data_source == "Hazır Örnek WLTP Class 3 Verisi":
    raw_df = generate_sample_wltp_class3()
    st.sidebar.download_button(
        label="📥 Örnek WLTP CSV İndir",
        data=raw_df.to_csv(index=False).encode("utf-8"),
        file_name="wltp_class3_sample.csv",
        mime="text/csv",
    )
else:
    uploaded = st.sidebar.file_uploader("CSV dosyası yükleyin", type=["csv"])
    if uploaded is not None:
        try:
            temp_df = pd.read_csv(uploaded)
            cols = list(temp_df.columns)
            default_time_idx = cols.index("Time_s") if "Time_s" in cols else 0
            default_speed_idx = (
                cols.index("Speed_kmh") if "Speed_kmh" in cols else min(1, len(cols) - 1)
            )
            time_col = st.sidebar.selectbox("Zaman Sütunu (saniye)", cols, index=default_time_idx)
            speed_col = st.sidebar.selectbox("Hız Sütunu", cols, index=default_speed_idx)
            speed_unit = st.sidebar.radio("Dosyadaki Hız Birimi", ["km/h", "mph (EPA)"])

            raw_df = pd.DataFrame(
                {
                    "Time_s": pd.to_numeric(temp_df[time_col], errors="coerce"),
                    "Speed_kmh": pd.to_numeric(temp_df[speed_col], errors="coerce"),
                }
            ).dropna()

            if speed_unit == "mph (EPA)":
                raw_df["Speed_kmh"] = raw_df["Speed_kmh"] * 1.60934
        except Exception as e:
            st.sidebar.error(f"CSV okunamadı: {e}")

st.sidebar.markdown("---")
st.sidebar.subheader("2. Araç & Tek Pedallı Sürüş (One-Pedal)")

mass_kg = st.sidebar.slider("Araç Ağırlığı (kg)", 1000, 3000, 1850, step=50)
regen_eff_pct = st.sidebar.slider(
    "Motor + İnvertör + Batarya Verimi (%)", 40, 95, 78, step=1
)

one_pedal_mode = st.sidebar.select_slider(
    "Tek Pedallı Sürüş (One-Pedal) Seviyesi",
    options=["Düşük", "Orta", "Yüksek (Tam One-Pedal)", "Özel"],
    value="Yüksek (Tam One-Pedal)",
)

mode_presets = {
    "Düşük": (35.0, 1.0),
    "Orta": (75.0, 2.0),
    "Yüksek (Tam One-Pedal)": (130.0, 3.0),
}

if one_pedal_mode != "Özel":
    max_regen_kw, max_regen_decel = mode_presets[one_pedal_mode]
    st.sidebar.caption(
        f"Aktif Limitler → Maks. Rejen Gücü: **{max_regen_kw:.0f} kW** | "
        f"Maks. Rejen İvmesi: **-{max_regen_decel:.1f} m/s²**"
    )
else:
    max_regen_kw = st.sidebar.slider("Maksimum Rejenerasyon Gücü (kW)", 10.0, 250.0, 100.0, 5.0)
    max_regen_decel = st.sidebar.slider("Maks. Tek Pedal Yavaşlama (m/s²)", 0.5, 4.5, 2.5, 0.1)

min_regen_speed_kmh = st.sidebar.slider(
    "Rejenerasyon Kesme Hızı (km/h)",
    0.0,
    15.0,
    5.0,
    0.5,
    help="Çok düşük hızlarda elektrik motorunun geri kazanımı kesilir ve mekanik fren devreye girer.",
)

with st.sidebar.expander("🌬️ Gelişmiş: Yol Dirençleri (Opsiyonel)"):
    include_road_loads = st.checkbox(
        "Aerodinamik ve Yuvarlanma Direncini Dahil Et",
        value=False,
        help="Kapalıyken saf kinetik enerji değişimi (½·m·Δv²) üzerinden hesaplama yapılır.",
    )
    cd_a = st.number_input("Cd · A (m²)", min_value=0.3, max_value=1.5, value=0.62, step=0.02)
    c_rr = st.number_input("Yuvarlanma Direnci (Crr)", min_value=0.005, max_value=0.025, value=0.010, step=0.001, format="%.3f")


# ---------------------------------------------------------
# Ana Ekran Başlığı
# ---------------------------------------------------------
st.title("⚡ Proje 4.1: Tek Pedallı Sürüş (One-Pedal) ve Rejeneratif Frenleme Hesaplayıcısı")
st.markdown(
    "WLTP Class 3 sürüş döngüsü hız profilinden negatif ivmeleri tespit ederek **bataryaya geri depolanan "
    "elektrik enerjisini (Wh)** ve **mekanik fren balatası aşınmasının ne kadar önlendiğini** analiz eder."
)

if raw_df is None or len(raw_df) < 2:
    st.info("👈 Devam etmek için sol menüden örnek veriyi seçin veya bir WLTP CSV dosyası yükleyin.")
    st.stop()

# Hesaplamayı çalıştır
res_df, summary = calculate_regen_metrics(
    df=raw_df,
    mass_kg=mass_kg,
    regen_efficiency=regen_eff_pct / 100.0,
    max_regen_power_kw=max_regen_kw,
    max_regen_decel=max_regen_decel,
    min_regen_speed_kmh=min_regen_speed_kmh,
    include_road_loads=include_road_loads,
    cd_a=cd_a,
    c_rr=c_rr,
)

# ---------------------------------------------------------
# Üst KPI Kartları
# ---------------------------------------------------------
col1, col2, col3, col4, col5 = st.columns(5)

col1.metric(
    "🔋 Bataryaya Geri Depolanan",
    f"{summary['total_battery_wh']:,.1f} Wh",
    f"{summary['total_battery_wh'] / 1000:.3f} kWh",
)
col2.metric(
    "🛡️ Balata Aşınması Önleme",
    f"%{summary['pad_wear_prevented_pct']:.1f}",
    f"Mekanik Fren: {summary['total_mech_brake_wh']:.1f} Wh",
)
col3.metric(
    "♻️ Net Enerji Geri Kazanımı",
    f"%{summary['overall_recovery_pct']:.1f}",
    f"Toplam Fren: {summary['total_brake_wh']:.1f} Wh",
)
col4.metric(
    "🛣️ Ekstra Menzil Kazanımı",
    f"+{summary['extra_range_km']:.2f} km",
    f"Döngü: {summary['total_distance_km']:.1f} km",
)
col5.metric(
    "⚡ Pik Rejen Gücü",
    f"{summary['peak_regen_kw']:.1f} kW",
    f"Fren Süresi: {summary['braking_seconds']:.0f} sn",
)

st.markdown("---")

# ---------------------------------------------------------
# Sekmeler (Görselleştirme, Enerji Dağılımı, Veri Tablosu)
# ---------------------------------------------------------
tab1, tab2, tab3 = st.tabs(
    ["📈 Hız & Güç Profili", "🔋 Kümülatif Enerji & Balata Analizi", "📋 Veri & Dışa Aktarım"]
)

with tab1:
    fig_profile = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.08,
        subplot_titles=(
            "WLTP Hız-Zaman Profili (Frenleme Bölgeleri Vurgulu)",
            "Anlık Güç Akışı: Çekiş (+) vs. Rejenerasyon & Mekanik Fren (-)",
        ),
    )

    # Üst grafik: Hız
    fig_profile.add_trace(
        go.Scatter(
            x=res_df["Time_s"],
            y=res_df["Speed_kmh"],
            name="Araç Hızı (km/h)",
            line=dict(color="#1f77b4", width=2),
        ),
        row=1,
        col=1,
    )

    braking_speed = np.where(res_df["Is_Braking"], res_df["Speed_kmh"], np.nan)
    fig_profile.add_trace(
        go.Scatter(
            x=res_df["Time_s"],
            y=braking_speed,
            name="Frenleme / Negatif İvme",
            line=dict(color="#2ecc71", width=3),
        ),
        row=1,
        col=1,
    )

    # Alt grafik: Güçler
    fig_profile.add_trace(
        go.Scatter(
            x=res_df["Time_s"],
            y=res_df["Traction_Power_kW"],
            name="Çekiş Gücü (+kW)",
            line=dict(color="#3498db", width=1.2),
            opacity=0.6,
        ),
        row=2,
        col=1,
    )
    fig_profile.add_trace(
        go.Scatter(
            x=res_df["Time_s"],
            y=res_df["Regen_Battery_Power_kW"],
            name="Bataryaya Rejenerasyon (-kW)",
            fill="tozeroy",
            line=dict(color="#27ae60", width=1.5),
        ),
        row=2,
        col=1,
    )
    fig_profile.add_trace(
        go.Scatter(
            x=res_df["Time_s"],
            y=res_df["Mech_Brake_Power_kW"],
            name="Mekanik Fren Isı Kaybı (-kW)",
            fill="tozeroy",
            line=dict(color="#e74c3c", width=1.5),
        ),
        row=2,
        col=1,
    )

    fig_profile.update_yaxes(title_text="Hız (km/h)", row=1, col=1)
    fig_profile.update_yaxes(title_text="Güç (kW)", row=2, col=1)
    fig_profile.update_xaxes(title_text="Zaman (saniye)", row=2, col=1)
    fig_profile.update_layout(height=620, hovermode="x unified", legend=dict(orientation="h", y=1.08))

    st.plotly_chart(fig_profile, use_container_width=True)

with tab2:
    c_left, c_right = st.columns([3, 2])

    with c_left:
        fig_cum = go.Figure()
        fig_cum.add_trace(
            go.Scatter(
                x=res_df["Time_s"],
                y=res_df["Cum_Brake_Total_Wh"],
                name="Toplam Frenleme Kinetik Enerjisi (Wh)",
                line=dict(color="#7f8c8d", width=2, dash="dash"),
            )
        )
        fig_cum.add_trace(
            go.Scatter(
                x=res_df["Time_s"],
                y=res_df["Cum_Regen_Battery_Wh"],
                name="Bataryaya Depolanan Rejen Enerjisi (Wh)",
                fill="tozeroy",
                line=dict(color="#27ae60", width=2.5),
            )
        )
        fig_cum.add_trace(
            go.Scatter(
                x=res_df["Time_s"],
                y=res_df["Cum_Mech_Brake_Wh"],
                name="Mekanik Balatada Kaybolan Enerji (Wh)",
                fill="tozeroy",
                line=dict(color="#e74c3c", width=2),
            )
        )
        fig_cum.update_layout(
            title="Kümülatif Frenleme Enerjisi ve Geri Kazanım (Wh)",
            xaxis_title="Zaman (saniye)",
            yaxis_title="Enerji (Wh)",
            hovermode="x unified",
            height=440,
            legend=dict(orientation="h", y=-0.2),
        )
        st.plotly_chart(fig_cum, use_container_width=True)

    with c_right:
        fig_pie = go.Figure(
            data=[
                go.Pie(
                    labels=[
                        "Bataryaya Depolanan (Rejen)",
                        "Motor/İnvertör Dönüşüm Kaybı",
                        "Mekanik Fren Balatası (Isı)",
                    ],
                    values=[
                        summary["total_battery_wh"],
                        summary["total_conv_loss_wh"],
                        summary["total_mech_brake_wh"],
                    ],
                    hole=0.45,
                    marker_colors=["#27ae60", "#f39c12", "#e74c3c"],
                )
            ]
        )
        fig_pie.update_layout(
            title="Frenleme Kinetik Enerjisinin Dağılımı",
            height=440,
            legend=dict(orientation="h", y=-0.15),
        )
        st.plotly_chart(fig_pie, use_container_width=True)

    # Mekanik fren balatası yorum kutusu
    life_text = (
        f"yaklaşık **{summary['pad_life_multiplier']:.1f} kat**"
        if np.isfinite(summary["pad_life_multiplier"])
        else "**neredeyse sınırsız (mekanik fren neredeyse hiç kullanılmadı)**"
    )
    st.success(
        f"**Mekanik Fren Balatası Değerlendirmesi:** Toplam **{summary['total_brake_wh']:.1f} Wh** "
        f"frenleme enerjisinin **{summary['total_regen_wheel_wh']:.1f} Wh**'lik kısmı çekiş motoru "
        f"tarafından karşılandı. Bu sayede mekanik fren balatası aşınması **%{summary['pad_wear_prevented_pct']:.1f}** "
        f"oranında önlendi ve balata ömrünün {life_text} uzaması öngörülmektedir."
    )

with tab3:
    st.subheader("Hesaplanan Saniye Bazlı Sürüş Verileri")
    display_cols = [
        "Time_s",
        "Speed_kmh",
        "Accel_ms2",
        "Is_Braking",
        "Brake_Total_Wh",
        "Regen_Battery_Wh",
        "Mech_Brake_Wh",
        "Cum_Regen_Battery_Wh",
    ]
    st.dataframe(res_df[display_cols].round(4), use_container_width=True, height=400)

    st.download_button(
        label="⬇️ Hesaplama Sonuçlarını CSV Olarak İndir",
        data=res_df[display_cols].to_csv(index=False).encode("utf-8"),
        file_name="proje_4_1_rejeneratif_sonuclar.csv",
        mime="text/csv",
    )