"""Evvel bar 'ürün aç girilmemiş' tespiti — GERÇEK _bar_yeni kodu, sahte veritabanıyla.
Senaryolar Zafer 15-17 Aralık canlı rakamlarından kuruldu."""
import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_REPO = _os.environ.get("EVVEL_REPO", _os.path.dirname(_HERE))
_ESKI = _os.environ.get("ESKI_DIR", "/tmp/eski")   # eski sürüm: git show 5b1443ae:<dosya> > $ESKI_DIR/<dosya>
import sys, types, json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
sys.path.insert(0, _REPO)
TR = ZoneInfo("Europe/Istanbul")

# ---- sahte modüller (DB yerine) ----
dbm = types.ModuleType("database")
class _Ctx:
    def __enter__(self): return (None, None)
    def __exit__(self, *a): return False
dbm.db = lambda: _Ctx(); dbm.savepoint = lambda *a, **k: _Ctx()
sys.modules["database"] = dbm
ts_m = types.ModuleType("tr_saat"); ts_m.bugun_tr = lambda: date(2026, 12, 18); sys.modules["tr_saat"] = ts_m

LAK, YY, SU = "lak", "yy", "su"
URUNLER = [{"id": LAK, "ad": "Laktozsuz Süt", "aktif": True, "panel": True, "koli_ici": 12},
           {"id": YY, "ad": "Yarım Yağlı Süt", "aktif": True, "panel": True, "koli_ici": 12},
           {"id": SU, "ad": "Su", "aktif": True, "panel": True, "koli_ici": 12}]
urun = types.ModuleType("evvel_yeni_urun_api")
urun.katalog = lambda cur, hepsi=False: [{"ad": "İçecek", "urunler": URUNLER}]
urun.tezgahta_sayilir = lambda u: u.get("panel")
urun.gununde_tuketilir = lambda u: False
sys.modules["evvel_yeni_urun_api"] = urun
mod = types.ModuleType("evvel_yeni_moduller"); mod.acik = lambda ad: True; sys.modules["evvel_yeni_moduller"] = mod
kopru = types.ModuleType("evvel_yeni_kopru"); kopru.urun_ac_parcala = lambda *a, **k: []; sys.modules["evvel_yeni_kopru"] = kopru

OLAYLAR, HAREKET = [], []
olay = types.ModuleType("evvel_yeni_olay")
olay.panel_olaylari = lambda cur, sube_id=None, bas=None, son=None, turler=None: [
    o for o in OLAYLAR if (not turler or o["tur"] in turler) and bas <= o["is_gunu"] <= son]
sys.modules["evvel_yeni_olay"] = olay
depo = types.ModuleType("evvel_yeni_depo_api")
depo.hareketler = lambda cur, turler=(), bas=None, son=None, hedef_onek=None, urun_idler=None, **k: [
    h for h in HAREKET if h["tur"] in turler]
depo.konum_kilitle = lambda cur, *a: None   # tur 6: Sayım hatası da konum kilidi alır
depo.bag_durumu = lambda cur, bag: {"aktif": sum(1 for h in HAREKET if str(h.get("kaynak_ref") or "").startswith(bag + ":")), "iptal_ac": 0}
sys.modules["evvel_yeni_depo_api"] = depo

import evvel_yeni_cekirdek as ck
ck.sube_baslangic = lambda cur, sid: date(2026, 11, 1)
import evvel_yeni_bar_api as bar   # GERÇEK KOD

def t(gun, hhmm):
    h, m = map(int, hhmm.split(":")); g = date.fromisoformat(gun)
    if h < 2: g += timedelta(days=1)
    return datetime(g.year, g.month, g.day, h, m, tzinfo=TR)

def sayim(tur, gun, hhmm, adetler, kim):
    OLAYLAR.append({"tur": tur, "sube_id": "sube-zafer", "is_gunu": date.fromisoformat(gun), "olay_zamani": t(gun, hhmm),
                    "personel_ad": kim, "v": {"sayim": [{"urun_id": k, "sayilan": v} for k, v in adetler.items()], "pasta_toplam": None}})

def urun_ac(gun, hhmm, kalemler, is_gunu=None):
    OLAYLAR.append({"tur": "urun_ac", "sube_id": "sube-zafer", "is_gunu": date.fromisoformat(is_gunu or gun), "olay_zamani": t(gun, hhmm),
                    "v": {"kalemler": [{"urun_id": k, "adet": v} for k, v in kalemler.items()]}})

def calistir(baslik, gun, urunler=(LAK, SU)):
    g0 = date.fromisoformat(gun)
    r = bar._bar_yeni(None, [{"id": "sube-zafer", "ad": "ZAFER"}], g0.replace(day=1), g0.replace(day=1) - timedelta(days=1), g0)
    gg = next(x for x in r["subeler"][0]["gunler"] if x["gun"] == gun)
    print(f"\n### {baslik}")
    for k in gg["kalemler"]:
        if k["kod"] in urunler:
            bayrak = f"🚩 ÜRÜN AÇ GİRİLMEMİŞ ({k['ac_eksik']} fazla)" if k["ac_eksik"] else "✓ temiz"
            dv = f" · devir farkı {k['devir_fark']:+d}" if k["devir_fark"] else ""
            print(f"  {k['ad']:16} dün akşam {k['dun_kapanis']} · gece açılan {k['gece_ac']} · sabah {k['acilis']} · gün içi açılan {k['gun_ici_ac']}"
                  f" · akşam {k['kapanis']} → net {k['net_eksilme']}{dv}   {bayrak}")
    return gg

def sifirla(): OLAYLAR.clear(); HAREKET.clear()
