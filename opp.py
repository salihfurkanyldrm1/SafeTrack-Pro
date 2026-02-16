import streamlit as st
from datetime import datetime, timedelta, time
import firebase_admin
from firebase_admin import credentials, db
import os
import pandas as pd
from io import BytesIO
import time as sleep_time

# =====================================================
# 🔐 SABİT ADMIN
# =====================================================
ADMIN_USER = "admin"
ADMIN_PASS = "1234"
ADMIN_NAME = "Sistem Yöneticisi"

# =====================================================
# 🔥 FIREBASE (GÜVENLİ VE PAYLAŞILABİLİR BAĞLANTI)
# =====================================================
DATABASE_URL = "https://kontrolpanel-default-rtdb.europe-west1.firebasedatabase.app"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SERVICE_KEY = os.path.join(BASE_DIR, "kontrolpanel-firebase-adminsdk-fbsvc-5979751ab9.json")

if not firebase_admin._apps:
    try:
        # 1. ÖNCE YEREL DOSYA KONTROL EDİLİR (Bilgisayarında çalışırken)
        if os.path.exists(SERVICE_KEY):
            cred = credentials.Certificate(SERVICE_KEY)
            firebase_admin.initialize_app(cred, {"databaseURL": DATABASE_URL})
        
        # 2. DOSYA YOKSA STREAMLIT SECRETS KONTROL EDİLİR (Deploy sonrası)
        elif "firebase" in st.secrets:
            firebase_creds = dict(st.secrets["firebase"])
            if "private_key" in firebase_creds:
                firebase_creds["private_key"] = firebase_creds["private_key"].replace("\\n", "\n")
            cred = credentials.Certificate(firebase_creds)
            firebase_admin.initialize_app(cred, {"databaseURL": DATABASE_URL})
            
        else:
            st.error("Bağlantı anahtarı bulunamadı: Ne JSON dosyası ne de Secrets tanımlı.")
    except Exception as e:
        st.error(f"Firebase Bağlantı Hatası: {e}")

# =====================================================
# 🧠 HESAPLAMA MOTORU
# =====================================================
def ucret_hesapla_detay(giris, cikis, mola_aktif, mola_saat, saatlik):
    dt_g = datetime.combine(datetime.now().date(), giris)
    dt_c = datetime.combine(datetime.now().date(), cikis)
    if dt_c <= dt_g:
        dt_c += timedelta(days=1)
    
    brut_saat = (dt_c - dt_g).total_seconds() / 3600
    gercek_mola = mola_saat if mola_aktif else 0
    net_saat = max(0, brut_saat - gercek_mola)
    
    dakika_adim = 15
    toplam_dilim = int((net_saat * 60) / dakika_adim)
    
    detay = {
        "normal": {"saat": 0, "tutar": 0},
        "gece": {"saat": 0, "tutar": 0},
        "fazla": {"saat": 0, "tutar": 0},
        "gece_fazla": {"saat": 0, "tutar": 0},
    }
    
    su_an = dt_g
    if gercek_mola > 0:
        su_an += timedelta(hours=gercek_mola)

    calisilan_saat = 0
    for _ in range(toplam_dilim):
        gece = su_an.hour >= 20 or su_an.hour < 6
        fazla = calisilan_saat >= 8

        katsayi, etiket = 1, "normal"
        if gece and fazla: katsayi, etiket = 1.8, "gece_fazla"
        elif gece: katsayi, etiket = 1.2, "gece"
        elif fazla: katsayi, etiket = 1.5, "fazla"

        dilim_sure = dakika_adim / 60
        tutar = dilim_sure * saatlik * katsayi
        
        detay[etiket]["saat"] += dilim_sure
        detay[etiket]["tutar"] += tutar
        
        calisilan_saat += dilim_sure
        su_an += timedelta(minutes=dakika_adim)
    
    gercek_toplam_hakedis = sum(d["tutar"] for d in detay.values())
    return round(gercek_toplam_hakedis, 2), round(calisilan_saat, 2), detay

# =====================================================
# 🔌 VERİ KATMANI
# =====================================================
def users_ref(): return db.reference("users")
def mesai_ref(): return db.reference("mesailer")
def odeme_ref(): return db.reference("odemeler")

def normalize(uid, u):
    defaults = {"isim": uid, "rol": "personel", "saatlik_ucret": 200, "hakedis": 0, "odenen": 0, "aktif": True}
    for k, v in defaults.items():
        if k not in u: u[k] = v
    return u

def get_users():
    raw = users_ref().get() or {}
    return {uid: normalize(uid, u) for uid, u in raw.items()}

def register_user(uid, sifre, size_ad_soyad):
    users_ref().child(uid).set({"sifre": sifre, "rol": "personel", "isim": size_ad_soyad, "saatlik_ucret": 200, "hakedis": 0, "odenen": 0, "aktif": True})

def to_excel(df):
    output = BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        df.to_excel(writer, index=False, sheet_name='Rapor')
    return output.getvalue()

# =====================================================
# 🚀 STREAMLIT BAŞLANGIÇ
# =====================================================
st.set_page_config("SafeTrack Pro", layout="wide")
if "user" not in st.session_state:
    st.session_state.user, st.session_state.role = None, None

# =====================================================
# 🔑 GİRİŞ / KAYIT
# =====================================================
if st.session_state.user is None:
    t1, t2 = st.tabs(["🔑 Giriş", "📝 Kayıt"])
    with t1:
        u = st.text_input("Kullanıcı Adı").lower().strip()
        p = st.text_input("Şifre", type="password")
        if st.button("Giriş"):
            if u == ADMIN_USER and p == ADMIN_PASS:
                st.session_state.user, st.session_state.role = u, "admin"
                st.rerun()
            users = get_users()
            if u in users and users[u]["sifre"] == p and users[u]["aktif"]:
                st.session_state.user, st.session_state.role = u, "personel"
                st.rerun()
            st.error("Hatalı giriş")
    with t2:
        ru, rp, rn = st.text_input("Kullanıcı Adı", key="ru").lower().strip(), st.text_input("Şifre", type="password", key="rp"), st.text_input("Ad Soyad", key="rn")
        if st.button("Kayıt Ol"):
            register_user(ru, rp, rn); st.success("Kayıt tamamlandı")

# =====================================================
# 👑 ADMIN PANEL
# =====================================================
elif st.session_state.role == "admin":
    st.sidebar.title(f"👑 {ADMIN_NAME}")
    if st.sidebar.button("Çıkış"):
        st.session_state.user = st.session_state.role = None; st.rerun()

    users = get_users()
    personeller = {u["isim"]: k for k, u in users.items() if u["rol"] == "personel" and u.get("aktif", True)}
    
    st.subheader("📊 Genel Dashboard")
    mesailer = mesai_ref().get() or {}
    odemeler = odeme_ref().get() or {}

    toplam_mesai_saat = sum(m.get("net_saat", 0) for m in mesailer.values())
    toplam_hakedis_genel = sum(m.get("toplam", 0) for m in mesailer.values())
    toplam_odenen_genel = sum(o.get("tutar", 0) for o in odemeler.values())
    toplam_borc_genel = toplam_hakedis_genel - toplam_odenen_genel

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Toplam Mesai", f"{round(toplam_mesai_saat, 2)} Saat")
    c2.metric("Toplam Hakediş", f"{round(toplam_hakedis_genel, 2)} TL")
    c3.metric("Ödenen Mesai", f"{round(toplam_odenen_genel, 2)} TL")
    c4.metric("Kalan Ödeme", f"{round(toplam_borc_genel, 2)} TL")

    genel_liste = []
    for uid, udata in users.items():
        if udata["rol"] == "personel":
            p_hak = sum(m.get("toplam", 0) for m in mesailer.values() if m.get("personel") == uid)
            p_ode = sum(o.get("tutar", 0) for o in odemeler.values() if o.get("personel") == uid)
            genel_liste.append({"Personel": udata["isim"], "Kullanıcı Adı": uid, "Toplam Hakediş": p_hak, "Toplam Ödenen": p_ode, "Kalan": p_hak - p_ode})
    
    if genel_liste:
        df_genel = pd.DataFrame(genel_liste)
        excel_genel = to_excel(df_genel)
        st.download_button("📥 Tüm Personel Listesini Excel Olarak İndir", data=excel_genel, file_name=f"Genel_Rapor_{datetime.now().strftime('%d_%m_%Y')}.xlsx")

    st.divider()
    sec = st.selectbox("İncelemek İstediğiniz Personeli Seçin", sorted(personeller))
    pid = personeller[sec]
    p = users[pid]

    tum_mesailer = mesai_ref().get() or {}
    tum_odemeler = odeme_ref().get() or {}

    p_toplam_hakedis = sum(m.get("toplam", 0) for m in tum_mesailer.values() if m.get("personel") == pid)
    p_toplam_odenen = sum(o.get("tutar", 0) for o in tum_odemeler.values() if o.get("personel") == pid)
    p_gercek_bakiye = p_toplam_hakedis - p_toplam_odenen

    p_haftalik_saat = 0
    p_aylik_saat = 0
    now = datetime.now()
    hafta_basi = now - timedelta(days=now.weekday())
    ay_basi = now.replace(day=1, hour=0, minute=0, second=0)

    for m in tum_mesailer.values():
        if m.get("personel") == pid:
            m_tarih = datetime.fromisoformat(m["tarih"])
            if m_tarih >= hafta_basi: p_haftalik_saat += m.get("net_saat", 0)
            if m_tarih >= ay_basi: p_aylik_saat += m.get("net_saat", 0)

    st.markdown(f"### 👤 {p['isim']} Finansal Özeti")
    k1, k2, k3 = st.columns(3)
    k1.info(f"📅 **Haftalık Mesai:**\n\n{round(p_haftalik_saat, 2)} Saat")
    k2.info(f"🗓️ **Aylık Mesai:**\n\n{round(p_aylik_saat, 2)} Saat")
    k3.warning(f"💳 **Kalan Alacak:**\n\n{round(p_gercek_bakiye, 2)} TL")
    
    hareketler = []
    for m in mesailer.values():
        if m["personel"] == pid:
            hareketler.append({"Tarih": m["tarih"], "Tür": "Mesai", "Tutar": m["toplam"], "Açıklama": f"{round(m.get('net_saat',0), 2)} Saat Çalışma"})
    for o in odemeler.values():
        if o["personel"] == pid:
            hareketler.append({"Tarih": o["tarih"], "Tür": "Ödeme", "Tutar": -o["tutar"], "Açıklama": "Maaş Ödemesi"})
    
    df_p = pd.DataFrame(hareketler)
    if not df_p.empty:
        df_p = df_p.sort_values("Tarih")
        df_p["Bakiye"] = df_p["Tutar"].cumsum()
        st.write("### 📜 Finansal Geçmiş")
        st.dataframe(df_p, use_container_width=True)
        
        excel_p = to_excel(df_p)
        st.download_button(f"📥 {p['isim']} Raporunu Excel İndir", data=excel_p, file_name=f"{p['isim']}_Rapor.xlsx")

    st.markdown("---")
    st.subheader("🗑️ Kayıt Silme İşlemleri")
    with st.expander("⚠️ Hatalı girişleri buradan silebilirsiniz"):
        del_col1, del_col2 = st.columns(2)
        with del_col1:
            st.markdown("**🕒 Mesai Sil**")
            mesai_secenekleri = {f"{m['tarih'][:16]} | {m['toplam']} TL": k for k, m in mesailer.items() if m["personel"] == pid}
            if mesai_secenekleri:
                sec_m = st.selectbox("Silinecek mesai", options=list(mesai_secenekleri.keys()), key="msil")
                if st.button("Mesaiyi Sil"):
                    mesai_ref().child(mesai_secenekleri[sec_m]).delete()
                    st.toast("Silindi!"); sleep_time.sleep(1); st.rerun()
        with del_col2:
            st.markdown("**💸 Ödeme Sil**")
            odeme_secenekleri = {f"{o['tarih'][:16]} | {o['tutar']} TL": k for k, o in odemeler.items() if o["personel"] == pid}
            if odeme_secenekleri:
                sec_o = st.selectbox("Silinecek ödeme", options=list(odeme_secenekleri.keys()), key="osil")
                if st.button("Ödemeyi Sil"):
                    odeme_ref().child(odeme_secenekleri[sec_o]).delete()
                    st.toast("Silindi!"); sleep_time.sleep(1); st.rerun()

    st.markdown("---")
    st.subheader("👤 Personel Yönetimi")
    with st.expander("🚫 Personeli Pasife Al"):
        if st.button(f"{p['isim']} - Pasife Al"):
            users_ref().child(pid).update({"aktif": False})
            st.toast("Personel pasife alındı."); sleep_time.sleep(1); st.rerun()

    col_u, col_o = st.columns(2)
    with col_u:
        st.subheader("💰 Saatlik Ücret")
        yeni = st.number_input("Ücret", value=float(p["saatlik_ucret"]))
        if st.button("Güncelle"): 
            users_ref().child(pid).update({"saatlik_ucret": yeni})
            st.rerun()
    
    with col_o:
        st.subheader("💸 Ödeme Yap")
        odeme_tutar = st.number_input("Ödeme Tutarı", min_value=0.0)
        if st.button("Ödeme Kaydet"):
            odeme_ref().push({"personel": pid, "tutar": odeme_tutar, "tarih": datetime.now().isoformat()})
            st.rerun()

    st.subheader("🕒 Yeni Mesai Ekle")
    g, c = st.time_input("Giriş", value=time(9,0)), st.time_input("Çıkış", value=time(18,0))
    mola_aktif = st.checkbox("Mola Uygula", value=False)
    m_saat = st.number_input("Mola Süresi (Saat)", 0.0, 3.0, 1.0)
    toplam, sure, detay = ucret_hesapla_detay(g, c, mola_aktif, m_saat, p["saatlik_ucret"])
    
    with st.expander("🔍 Hesaplama Detayı"):
        st.table(pd.DataFrame([{"Tür": k, "Saat": v["saat"], "Tutar": v["tutar"]} for k, v in detay.items()]))
        st.markdown(f"**Toplam Hakediş: {toplam} TL**")

    if st.button("Mesaiyi Onayla"):
        mesai_ref().push({"personel": pid, "toplam": toplam, "net_saat": sure, "detay": detay, "tarih": datetime.now().isoformat()})
        st.rerun()

# =====================================================
# 👷 PERSONEL PANEL
# =====================================================
else:
    u = get_users()[st.session_state.user]
    st.title(f"👤 {u['isim']}")
    mesailer, odemeler = mesai_ref().get() or {}, odeme_ref().get() or {}
    me_hakedis = sum(m.get("toplam", 0) for m in mesailer.values() if m["personel"] == st.session_state.user)
    me_odenen = sum(o.get("tutar", 0) for o in odemeler.values() if o["personel"] == st.session_state.user)
    
    st.metric("Toplam Hakediş", f"{round(me_hakedis, 2)} TL")
    st.metric("Kalan Alacak", f"{round(me_hakedis - me_odenen, 2)} TL")
    
    hareketler = []
    for m in mesailer.values():
        if m["personel"] == st.session_state.user: hareketler.append({"Tarih": m["tarih"], "Tür": "Mesai", "Tutar": m["toplam"]})
    for o in odemeler.values():
        if o["personel"] == st.session_state.user: hareketler.append({"Tarih": o["tarih"], "Tür": "Ödeme", "Tutar": -o["tutar"]})
    
    df_me = pd.DataFrame(hareketler)
    if not df_me.empty:
        df_me = df_me.sort_values("Tarih"); st.dataframe(df_me)
        excel_me = to_excel(df_me)
        st.download_button("📥 Excel İndir", data=excel_me, file_name="Mesai_Gecmisim.xlsx")

    if st.sidebar.button("Çıkış"):
        st.session_state.user = st.session_state.role = None; st.rerun()