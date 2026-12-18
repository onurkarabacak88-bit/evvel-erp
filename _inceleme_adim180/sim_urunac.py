"""GERÇEK evvel_yeni_panel_api.urun_ac uç noktası — sahte veritabanıyla. Her ret yolunu tek tek tetikler."""
import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_REPO = _os.environ.get("EVVEL_REPO", _os.path.dirname(_HERE))
_ESKI = _os.environ.get("ESKI_DIR", "/tmp/eski")   # eski sürüm: git show 5b1443ae:<dosya> > $ESKI_DIR/<dosya>
import sys, types, json, traceback
from datetime import date
sys.path.insert(0, _REPO)

class Cur:
    rowcount = 0
    def execute(self, *a, **k): pass
    def fetchone(self): return None
    def fetchall(self): return []
class Ctx:
    def __enter__(self): return (None, Cur())
    def __exit__(self, *a): return False
dbm = types.ModuleType("database"); dbm.db = lambda *a, **k: Ctx(); dbm.savepoint = lambda *a, **k: Ctx()
sys.modules["database"] = dbm
ts_m = types.ModuleType("tr_saat"); ts_m.bugun_tr = lambda: date(2026, 12, 16); sys.modules["tr_saat"] = ts_m

import os, importlib.util
if os.environ.get("PANEL") == "eski":
    _sp = importlib.util.spec_from_file_location("evvel_yeni_panel_api", _os.path.join(_ESKI, "evvel_yeni_panel_api.py"))
    P = importlib.util.module_from_spec(_sp); sys.modules["evvel_yeni_panel_api"] = P; _sp.loader.exec_module(P)
else:
    import evvel_yeni_panel_api as P   # GERÇEK KOD
from fastapi import HTTPException

GUN = date(2026, 12, 16)
DURUM = {}
DENEME, YAZILAN, OLAY = [], [], []

def kur(**d):
    DURUM.clear(); DURUM.update(dict(kapali=False, ara=None, urun_sayim=None, kuru=False, pin_ok=True, qr=True,
                                     lak_aktif=True, olagan=None, cikis=False))
    DURUM.update(d); YAZILAN.clear(); OLAY.clear()

# ---- yalnız DIŞ bağımlılıklar taklit; karar veren kod GERÇEK ----
P._bugun = lambda: GUN
P._modul_acik = lambda k: True
P._deneme_ac = lambda sid, tur, gun, govde: (DENEME.append({"tur": tur, "gun": str(gun), "sonuc": "bekliyor"}) or str(len(DENEME) - 1))
def _dk(did, sonuc, sebep=None, uyarilar=None):
    if did is not None: DENEME[int(did)].update(sonuc=sonuc, sebep=sebep)
P._deneme_kapat = _dk
P._sube = lambda cur, sid: {"id": sid, "ad": "ZAFER"}
P.deneme_mi = lambda cur, g=None, sube_id=None: DURUM["kuru"]
P._gun_kapali = lambda cur, sid, g: DURUM["kapali"]
P._ara_sayim_guncelle = lambda cur, sid, g: DURUM["ara"]
P._urun_sayim_satir = lambda cur, sid: DURUM["urun_sayim"]
P._qr_gerekli = lambda cur, sid: True
P._yoklama = lambda: types.SimpleNamespace(acik_mi=lambda c, s, p: DURUM["qr"], girdi_mi=lambda *a: DURUM["qr"])
P.ac_olagan = lambda cur, sid, gun: ({"lak": DURUM["olagan"]} if DURUM["olagan"] else {})
KOKLER = set()
def _olay_stub(cur, **k):   # gerçek _olay: aynı kök ikinci kez → None (tekrar gönderim)
    if k["kok"] in KOKLER: return None
    KOKLER.add(k["kok"]); OLAY.append(k); return f"olay{len(OLAY)}"
P._olay = _olay_stub
for m, ad, f in [
    ("evvel_yeni_cekirdek", "istek_dogrula", lambda i: None),
    ("evvel_yeni_depo_api", "depo_hazirla", lambda c: None),
    ("evvel_yeni_depo_api", "hareket_yaz", lambda cur, **k: (YAZILAN.append(k) or True)),
    ("evvel_yeni_kasa_api", "kasa_hazirla", lambda: None),
    ("evvel_yeni_olay", "olay_tablosu_kur", lambda: None),
    ("evvel_yeni_urun_api", "katalog", lambda c, **k: []),
    ("evvel_yeni_urun_api", "urun_bilgi", lambda c, ids: {i: {"id": i, "ad": "Laktozsuz Süt", "aktif": DURUM["lak_aktif"], "birim": "adet",
                                                               "sayim_ici": None, "koli_ici": 12, "panel_sayim": True, "takip": "sayim"} for i in ids}),
    ("evvel_yeni_urun_api", "gununde_tuketilir", lambda u: False),
    ("evvel_yeni_tanim_api", "secim_listeleri", lambda c: {"personel": [{"id": "ibrahim", "ad": "İBRAHİM GÖKKAYA", "aktif": True, "sube_id": "sube-zafer", "cikis": None}]}),
    ("evvel_yeni_tanim_api", "ayrildi_mi", lambda cikis, g: DURUM["cikis"]),
]:
    mod = __import__(m, fromlist=[ad]); setattr(mod, ad, f)
def _pin(cur, pid, pin):
    if not DURUM["pin_ok"]: raise HTTPException(403, "PIN hatalı")
sys.modules["evvel_yeni_tanim_api"].pin_dogrula = _pin
P.tezgahta_sayilir = lambda u: True

def gonder(baslik, adet=12, istemci_gunu="2026-12-16", emin=False, istek=None, sifirla=True, **durum):
    kur(**durum)
    if sifirla: KOKLER.clear()
    govde = P.UrunAcBody(istemci_gunu=istemci_gunu, personel_id="ibrahim", pin="1234", istek_id=istek or f"ist-{len(DENEME)}",
                         kalemler=[{"urun_id": "lak", "adet": adet}], emin=emin)
    try:
        r = P.urun_ac("sube-zafer", govde)
        sonuc = f"200 · sunucu mesajı «{r.get('mesaj')}»" + (" (DENEME modu)" if r.get("kuru") else "") + (" · tekrar=True" if r.get("tekrar") else "")
    except HTTPException as e:
        sonuc = f"{e.status_code} RET · ekranda: «{e.detail}»"
    dep = DENEME[-1] if DENEME else {}
    print(f"\n### {baslik}\n  sunucu     : {sonuc}\n  depo hareketi yazıldı mı: {'EVET → ' + YAZILAN[0]['hedef'] if YAZILAN else 'HAYIR'}"
          f"\n  ret defteri: {dep.get('sonuc')} — {dep.get('sebep') or ''}")
    return bool(YAZILAN)
import evvel_yeni_toptanci_api as _T; _T.toptanci_hazirla = lambda c: None
import logging; logging.disable(logging.CRITICAL)
