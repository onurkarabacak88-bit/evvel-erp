"""ADIM 180 — TAM SİMÜLASYON: eski (HEAD 5b1443ae) ↔ yeni kod, GERÇEK fonksiyonlar, sahte veritabanı.
Bölüm A: bar hesabı (_bar_yeni) · B: merkez listesi / öneri / düşüm sorusu · C: Ürün Aç sunucu ucu (ret yolları) · D: ay taraması."""
import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_REPO = _os.environ.get("EVVEL_REPO", _os.path.dirname(_HERE))
_ESKI = _os.environ.get("ESKI_DIR", "/tmp/eski")   # eski sürüm: git show 5b1443ae:<dosya> > $ESKI_DIR/<dosya>
import sys, types, importlib.util
from datetime import date, datetime, timedelta
sys.path.insert(0, _HERE)
from sim_bar import *          # sahte modüller + YENİ bar kodu (evvel_yeni_bar_api)
import evvel_yeni_bar_api as YENI, evvel_yeni_cekirdek as ck
spec = importlib.util.spec_from_file_location("eski_bar", _os.path.join(_ESKI, "evvel_yeni_bar_api.py"))
ESKI = importlib.util.module_from_spec(spec); spec.loader.exec_module(ESKI)
URUNLER.append({"id": "b8", "ad": "8oz Bardak", "aktif": True, "panel": True, "koli_ici": 50})
import json as _json
def _yok_oku(cur):   # 4. tur: karar tablosu yerine ayar listesi (A/B/D'de karar yok; tablo davranışı tur4_pg.py'de)
    try: return set(_json.loads(ck.ayar_oku(cur, "bar_ac_eksik_yoksay") or "[]"))
    except Exception: return set()
YENI._ae_yoksaylar = _yok_oku
B8 = "b8"

def gun_calis(mod, gun, kod):
    g0 = date.fromisoformat(gun)
    r = mod._bar_yeni(None, [{"id": "sube-zafer", "ad": "ZAFER"}], g0.replace(day=1), g0.replace(day=1) - timedelta(days=1), g0)
    gg = next(x for x in r["subeler"][0]["gunler"] if x["gun"] == gun)
    return next(k for k in gg["kalemler"] if k["kod"] == kod), gg

SONUC = []
def A(no, ad, kod, gun, kurulum, beklenen):
    sifirla(); kurulum()
    e, _ = gun_calis(ESKI, gun, kod); y, gg = gun_calis(YENI, gun, kod)
    f = lambda k: ("— hesaplanamaz" if k["net_eksilme"] is None else f"🚩 ürün aç eksik {k['ac_eksik']}" if k["ac_eksik"] else ("⚠ sabah sayımı? " + str(k.get('sayim_suphe')) if k.get("sayim_suphe") else "✓ temiz"))
    sayi = f"dünK {y['dun_kapanis']} · gece {y['gece_ac']} · sabah {y['acilis']} · gün içi {y['gun_ici_ac']} · akşam {y['kapanis']} · net {y['net_eksilme']} · devir {y['devir_fark']}"
    dogru = beklenen(y)
    SONUC.append(("A", no, ad, sayi, f(e), f(y) + (f" · devir {y['devir_fark']:+d} görünür" if y['devir_fark'] else ""), "✅" if dogru else "❌"))

S = lambda *a, **k: sayim(*a, **k)
# ---------- A) BAR HESABI ----------
A(1, "Doğru: gün içinde 12 Ürün Aç", LAK, "2026-12-16", lambda: (S("kapanis","2026-12-15","23:40",{LAK:3},"x"), S("acilis","2026-12-16","09:00",{LAK:3},"x"), urun_ac("2026-12-16","12:00",{LAK:12}), S("kapanis","2026-12-16","23:40",{LAK:13},"x")), lambda y: y["ac_eksik"]==0)
A(2, "Hiç Ürün Aç yok, koli bara kondu (canlı laktozsuz 16.12)", LAK, "2026-12-16", lambda: (S("kapanis","2026-12-15","23:43",{LAK:3},"x"), S("acilis","2026-12-16","08:57",{LAK:3},"x"), S("kapanis","2026-12-16","23:49",{LAK:13},"x")), lambda y: y["ac_eksik"]==10)
A(3, "Yanlış ürün seçildi (Yarım Yağlı)", LAK, "2026-12-16", lambda: (S("kapanis","2026-12-15","23:40",{LAK:3,YY:14},"x"), S("acilis","2026-12-16","09:00",{LAK:3,YY:14},"x"), urun_ac("2026-12-16","12:00",{YY:12}), S("kapanis","2026-12-16","23:40",{LAK:13,YY:2},"x")), lambda y: y["ac_eksik"]==10)
A(4, "Ürün Aç açılıştan ÖNCE, koli sayımdan SONRA bara", LAK, "2026-12-16", lambda: (S("kapanis","2026-12-15","23:40",{LAK:3},"x"), urun_ac("2026-12-16","08:40",{LAK:12}), S("acilis","2026-12-16","09:00",{LAK:3},"x"), S("kapanis","2026-12-16","23:40",{LAK:13},"x")), lambda y: y["ac_eksik"]==0)
A(5, "Ürün Aç açılıştan önce, koli sayımda bardaydı", LAK, "2026-12-16", lambda: (S("kapanis","2026-12-15","23:40",{LAK:3},"x"), urun_ac("2026-12-16","08:40",{LAK:12}), S("acilis","2026-12-16","09:00",{LAK:15},"x"), S("kapanis","2026-12-16","23:40",{LAK:13},"x")), lambda y: y["ac_eksik"]==0 and y["devir_fark"]==0)
A(6, "Sabah koli sayılmadı (canlı su 17.12)", SU, "2026-12-17", lambda: (S("kapanis","2026-12-16","23:49",{SU:26},"x"), S("acilis","2026-12-17","09:07",{SU:14},"x"), S("kapanis","2026-12-17","23:50",{SU:17},"x")), lambda y: y["ac_eksik"]==0 and y["devir_fark"]==-12)
A(7, "Kayıt doğru, akşam 1 FAZLA sayıldı", LAK, "2026-12-16", lambda: (S("kapanis","2026-12-15","23:40",{LAK:2},"x"), S("acilis","2026-12-16","09:00",{LAK:2},"x"), urun_ac("2026-12-16","10:00",{LAK:12}), S("kapanis","2026-12-16","23:40",{LAK:15},"x")), lambda y: y["ac_eksik"]==1)
A(8, "Koli açtı ama kutuya 1 yazdı", LAK, "2026-12-16", lambda: (S("kapanis","2026-12-15","23:40",{LAK:2},"x"), S("acilis","2026-12-16","09:00",{LAK:2},"x"), urun_ac("2026-12-16","10:00",{LAK:1}), S("kapanis","2026-12-16","23:40",{LAK:10},"x")), lambda y: y["ac_eksik"]==7)
A(9, "Gece GERÇEK kayıp 12 + gün içinde koli açıldı, girilmedi", SU, "2026-12-17", lambda: (S("kapanis","2026-12-16","23:49",{SU:26},"x"), S("acilis","2026-12-17","09:07",{SU:14},"x"), S("kapanis","2026-12-17","23:50",{SU:17},"x")), lambda y: y["devir_fark"]==-12)
A(10, "Sabah eksik sayım + AYRICA Ürün Aç unutuldu", SU, "2026-12-17", lambda: (S("kapanis","2026-12-16","23:49",{SU:20},"x"), S("acilis","2026-12-17","09:07",{SU:8},"x"), S("kapanis","2026-12-17","23:50",{SU:25},"x")), lambda y: y["ac_eksik"]==5)
A(11, "Sabah FAZLA sayıldı (devir +), kayıt yok", SU, "2026-12-17", lambda: (S("kapanis","2026-12-16","23:49",{SU:10},"x"), S("acilis","2026-12-17","09:07",{SU:12},"x"), S("kapanis","2026-12-17","23:50",{SU:14},"x")), lambda y: y["ac_eksik"]==2)
A(12, "Dün kapalı (son kapanış 2 gün önce), kayıt yok", LAK, "2026-12-16", lambda: (S("kapanis","2026-12-14","23:40",{LAK:5},"x"), S("acilis","2026-12-16","09:00",{LAK:5},"x"), S("kapanis","2026-12-16","23:40",{LAK:15},"x")), lambda y: y["ac_eksik"]==10)
A(13, "Kayıt yok ama tüketim yüksek (eksik gizlenir)", LAK, "2026-12-16", lambda: (S("kapanis","2026-12-15","23:40",{LAK:2},"x"), S("acilis","2026-12-16","09:00",{LAK:2},"x"), S("kapanis","2026-12-16","23:40",{LAK:1},"x")), lambda y: y["ac_eksik"]==0)
A(14, "Gece Ürün Aç (kapanıştan sonra, açılıştan önce), koli sayımda", SU, "2026-12-17", lambda: (S("kapanis","2026-12-16","23:49",{SU:5},"x"), urun_ac("2026-12-16","23:55",{SU:12}), S("acilis","2026-12-17","09:00",{SU:17},"x"), S("kapanis","2026-12-17","23:50",{SU:10},"x")), lambda y: y["ac_eksik"]==0 and y["devir_fark"]==0)
A(15, "Merkez daha önce düşmüş (ac_eksik düzeltmesi) → gün temiz", LAK, "2026-12-16", lambda: (S("kapanis","2026-12-15","23:43",{LAK:3},"x"), S("acilis","2026-12-16","08:57",{LAK:3},"x"), S("kapanis","2026-12-16","23:49",{LAK:13},"x"), HAREKET.append({"tur":"ac","hedef":"bar:sube-zafer","is_gunu":date(2026,12,16),"urun_id":LAK,"adet":12,"kaynak_ref":"ac_eksik:sube-zafer:2026-12-16:lak:ac"})), lambda y: y["ac_eksik"]==0)
A(16, "Bardak fişek (50): sabah fişek sayılmadı", B8, "2026-12-17", lambda: (S("kapanis","2026-12-16","23:49",{B8:80},"x"), S("acilis","2026-12-17","09:07",{B8:30},"x"), S("kapanis","2026-12-17","23:50",{B8:60},"x")), lambda y: y["ac_eksik"]==0)
A(17, "Açılış yok (yalnız kapanış)", LAK, "2026-12-16", lambda: (S("kapanis","2026-12-15","23:40",{LAK:3},"x"), S("kapanis","2026-12-16","23:40",{LAK:13},"x")), lambda y: y["ac_eksik"]==0)
A(18, "Kapanış yok", LAK, "2026-12-16", lambda: (S("kapanis","2026-12-15","23:40",{LAK:3},"x"), S("acilis","2026-12-16","09:00",{LAK:3},"x")), lambda y: y["ac_eksik"]==0)

# ---------- B) MERKEZ LİSTESİ / ÖNERİ / SORU ----------
ck.yeni_donem = lambda cur, d: True
ck.ayar_oku = lambda cur, k: "[]"
sys.modules["evvel_yeni_urun_api"].urun_bilgi = lambda cur, ids: {u["id"]: u for u in URUNLER if u["id"] in ids}
depo.son_depo_sayimlari = lambda cur: {}
depo.koli_payi = lambda k: 2 if int(k or 0) >= 50 else 0
depo.acilis_birimi = lambda k: "fişek" if int(k or 0) >= 50 else "koli"
RET = {}
pm = types.ModuleType("evvel_yeni_panel_api"); pm.urun_ac_retleri = lambda cur, b, s: RET; sys.modules["evvel_yeni_panel_api"] = pm
TARAN = []
def ozet_yap(mod):
    def bar_ozet(ay, evren=None):
        TARAN.append(ay); g0 = date.fromisoformat(ay + "-01")
        son = min(date(2026, 12, 17), (g0.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1))
        return mod._bar_yeni(None, [{"id": "sube-zafer", "ad": "ZAFER"}], g0, g0 - timedelta(days=1), son)
    return bar_ozet
YENI.bar_ozet = ozet_yap(YENI); ESKI.bar_ozet = ozet_yap(ESKI)
def B(no, ad, kurulum, bekle, bugun=date(2026, 12, 18)):
    sifirla(); RET.clear(); kurulum()
    le = ESKI.ac_eksik_listesi(None, bugun=bugun); ly = YENI.ac_eksik_listesi(None, bugun=bugun)
    fe = "; ".join(f"{x['urun']} {x['gun'][5:]} eksik {x['eksik']} → öneri {x['oneri']} (gider {x['satilan']})" for x in le) or "liste boş"
    fy = "; ".join(f"{x['urun']} {x['gun'][5:]} eksik {x['eksik']} → öneri {x['oneri']} (gider {x['satilan']})" for x in ly) or "liste boş"
    soru = " | ".join(YENI._ae_etki(x) for x in ly)
    isler = YENI._ac_eksik_isleri(None, None)
    sor_var = all(e.get("sor") for i in isler for e in i["eylemler"])
    # Codex 2. tur: ✅ yalnız soru varlığına değil DEĞERLERE de bakar — bekle = [(eksik, öneri, gider, kayıtlı, ret sayısı)]
    gercek = [(x["eksik"], x["oneri"], x["satilan"], x["kayitli"], len(x["retler"])) for x in ly]
    dogru = sor_var and gercek == bekle
    SONUC.append(("B", no, ad, f"beklenen {bekle} · gerçek {gercek}", fe, fy + (f" · SORU: {soru}" if soru else "") + ("" if sor_var else " · ❗düş sorusu YOK"), "✅" if dogru else "❌"))
kur7 = lambda: (S("kapanis","2026-12-15","23:40",{LAK:2},"x"), S("acilis","2026-12-16","09:00",{LAK:2},"x"), urun_ac("2026-12-16","10:00",{LAK:12}), S("kapanis","2026-12-16","23:40",{LAK:15},"x"), S("acilis","2026-12-17","09:00",{LAK:15},"x"), S("kapanis","2026-12-17","23:40",{LAK:15},"x"))
kur2 = lambda: (S("kapanis","2026-12-15","23:43",{LAK:3},"x"), S("acilis","2026-12-16","08:57",{LAK:3},"x"), S("kapanis","2026-12-16","23:49",{LAK:13},"x"), S("acilis","2026-12-17","09:00",{LAK:13},"x"), S("kapanis","2026-12-17","23:40",{LAK:13},"x"))
kur6 = lambda: (S("kapanis","2026-12-16","23:49",{SU:26},"x"), S("acilis","2026-12-17","09:07",{SU:14},"x"), S("kapanis","2026-12-17","23:50",{SU:17},"x"))
B(1, "Canlı laktozsuz 16.12 (kayıt yok)", kur2, [(10, 12, 2, 0, 0)])
B(2, "Aynı + REDDEDİLEN deneme (gün değişti)", lambda: (kur2(), RET.__setitem__(("sube-zafer","2026-12-16",LAK), [{"saat":"16.12 14:05","personel":"İBRAHİM GÖKKAYA","adet":12,"sebep":"gün değişti — tablette 2026-12-15 günü girilmişti"}])), [(10, 12, 2, 0, 1)])
B(3, "Kayıt doğru, akşam 1 fazla (koli kuralı korunur, bilgi notu)", kur7, [(1, 12, 11, 12, 0)])
B(4, "Canlı su 17.12 (sabah koli sayılmadı)", kur6, [])
B(5, "Bardak 8oz: 13 fazla, kayıt yok (fişek 50)", lambda: (S("kapanis","2026-12-16","23:49",{B8:30},"x"), S("acilis","2026-12-17","09:07",{B8:30},"x"), S("kapanis","2026-12-17","23:50",{B8:43},"x")), [(13, 50, 37, 0, 0)])

# ---------- D) AY TARAMASI ----------
for bg in (date(2026,12,10), date(2026,12,18), date(2027,1,5), date(2026,3,1)):
    TARAN.clear(); sifirla(); YENI.ac_eksik_listesi(None, bugun=bg); y = list(TARAN)
    TARAN.clear(); ESKI.ac_eksik_listesi(None, bugun=bg); e = list(TARAN)
    bas = bg - timedelta(days=45); bekl = []
    a_ = bas.replace(day=1)
    while a_ <= bg: bekl.append(a_.strftime("%Y-%m")); a_ = (a_.replace(day=28)+timedelta(days=4)).replace(day=1)
    SONUC.append(("D", bg.isoformat(), f"45 gün taraması (bugün {bg.strftime('%d.%m.%Y')})", "", ", ".join(e), ", ".join(y), "✅" if y == bekl else "❌"))

for r in SONUC:
    print(" | ".join(str(x) for x in r))
