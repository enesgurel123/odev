# ⚡ Tek Pedallı Sürüş (One-Pedal) ve Rejeneratif Frenleme Hesaplayıcısı

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=flat&logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-1.35+-FF4B4B?style=flat&logo=streamlit&logoColor=white)
![Plotly](https://img.shields.io/badge/Plotly-5.22+-3F4F75?style=flat&logo=plotly&logoColor=white)
![GitHub Codespaces](https://img.shields.io/badge/GitHub-Codespaces-181717?style=flat&logo=github&logoColor=white)

Elektrikli araçlarda **WLTP Class 3** hız-zaman profilini kullanarak frenleme (negatif ivme) anlarında bataryaya geri depolanan rejenerasyon enerjisini ($\text{Wh}$) ve mekanik fren balatası aşınmasının ne kadar önlendiğini hesaplayan **Streamlit** tabanlı simülasyon paneli.

---

## 📋 Proje Bilgileri

| Alan | Detay |
| :--- | :--- |
| **Proje** | Proje 4.1 — 4 Haftalık Modüler Projeler (Sistemler ve Protokoller) |
| **Konu** | Çekiş Motorları ve Sürüş Dinamiği |
| **Ders Sorumlusu** | Prof. Dr. Ahmet Karaküçük |
| **Geliştiriciler** | Mehmet Ali Olgun, Enes Gürel |
| **üniversite ve bölüm** | Bursa Uludağ üniversitesi Hibrit ve Elektrikli Taşıtlar Teknolojisi |
---

## ✨ Özellikler

- **WLTP Class 3 Veri Desteği:** Dahili 1800 saniyelik örnek WLTP Class 3 profili ile anında çalışır; ayrıca kendi EPA/WLTP `.csv` dosyanızı yükleyebilirsiniz (`mph` → `km/h` otomatik dönüştürme destekli).
- **Tek Pedallı Sürüş (One-Pedal) Modları:** Düşük, Orta, Yüksek ve Özel rejenerasyon gücü ($\text{kW}$) ile maksimum yavaşlama ivmesi ($\text{m/s}^2$) ayarları.
- **İnteraktif Plotly Grafikleri:**
  - Frenleme bölgeleri vurgulu hız-zaman profili.
  - Çekiş gücü ($+\text{kW}$), batarya rejenerasyonu ($-\text{kW}$) ve mekanik fren kaybı ($-\text{kW}$) grafiği.
  - Kümülatif enerji kazanımı ve fren enerjisi dağılımı.
- **Balata Aşınması & Menzil Analizi:** Önlenen mekanik fren aşınma oranı ($\%$), tahmini balata ömrü artışı ve kazanılan ekstra menzil ($\text{km}$).
- **CSV Dışa Aktarım:** Hesaplanan saniye bazlı verileri tek tıkla `.csv` olarak indirme.

---

## 🧮 Hesaplama Modeli

Yalnızca frenleme anlarında ($v_2 < v_1$) bataryaya geri depolanan enerji:

$$
E_{\text{rej}} = \frac{\frac{1}{2} \cdot m \cdot \left(v_1^2 - v_2^2\right) \cdot \eta}{3600}
$$

- $m$: Araç ağırlığı ($\text{kg}$)
- $v_1, v_2$: Ardışık saniyelerdeki hızlar ($\text{m/s}$)
- $\eta$: Motor, invertör ve batarya toplam verim katsayısı

---

## 📂 Depo Yapısı

```text
.
├── .devcontainer/
│   └── devcontainer.json   # GitHub Codespaces yapılandırması
├── app.py                  # Ana Streamlit uygulaması
├── requirements.txt        # Python bağımlılıkları
└── README.md               # Proje dokümantasyonu
```

---

## 🚀 Kurulum ve Çalıştırma

### Seçenek 1: GitHub Codespaces (Önerilen)

1. Sağ üstteki **<> Code** butonuna tıklayın.
2. **Codespaces** sekmesinden **Create codespace on main** seçeneğini başlatın.
3. Terminalde bağımlılıkları yükleyin ve uygulamayı çalıştırın:

```bash
pip install -r requirements.txt
streamlit run app.py
```

4. Sağ altta açılan `8501` portu bildiriminden **Open in Browser** seçeneğine tıklayın.

### Seçenek 2: Yerel Kurulum

```bash
git clone https://github.com/<kullanici-adin>/<depo-adin>.git
cd <depo-adin>
pip install -r requirements.txt
streamlit run app.py
```

---

## 📊 Beklenen CSV Formatı

Kendi verinizi yüklerken dosyanın aşağıdaki sütunları içermesi beklenir:

```csv
Time_s,Speed_kmh
0,0.0
1,2.4
2,5.8
3,10.2
```

---

## 🛠️ Kullanılan Kütüphaneler

- `streamlit`
- `plotly`
- `pandas`
- `numpy`
