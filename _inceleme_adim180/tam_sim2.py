import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_REPO = _os.environ.get("EVVEL_REPO", _os.path.dirname(_HERE))
_ESKI = _os.environ.get("ESKI_DIR", "/tmp/eski")   # eski sürüm: git show 5b1443ae:<dosya> > $ESKI_DIR/<dosya>
import sys; sys.path.insert(0, _HERE)
import io, contextlib
with contextlib.redirect_stdout(io.StringIO()):
    from tam_sim import *          # aynı kurulum (eski/yeni bar + sahte modüller)
AYAR = {}
ck.ayar_oku = lambda cur, k: AYAR.get(k, "[]")
ck.ayar_yaz = lambda cur, k, v, kim: AYAR.__setitem__(k, v)
ck.merkez_aktor = lambda cur, j: "merkez"
import evvel_yeni_bar_api as YB
# adım 180 · 5. tur: kararlar ayar listesinde — bellekte (gerçek kilit / tarih temizliği tur5_pg.py'de gerçek PostgreSQL ile)
KARAR = {}
def _ekle(cur, anahtar, kim):
    l = set(json.loads(AYAR.get("bar_ac_eksik_yoksay", "[]"))); l.add(anahtar); AYAR["bar_ac_eksik_yoksay"] = json.dumps(sorted(l))
YB._ae_karar_ekle = _ekle
YB._ae_yoksaylar = lambda cur: set(json.loads(AYAR.get("bar_ac_eksik_yoksay", "[]")))
YB.db = lambda: types.SimpleNamespace(__enter__=lambda s: (None, None), __exit__=lambda s, *a: False)
class _C:
    def __enter__(self): return (None, None)
    def __exit__(self, *a): return False
YB.db = lambda: _C()
def isler(mod):
    return [(i["tur"], i["ad"], [e["etiket"] for e in i["eylemler"]]) for i in mod._ac_eksik_isleri(None, None)]
def B2(no, ad, kur):
    sifirla(); AYAR.clear(); KARAR.clear(); kur()
    print(f"B{no} | {ad}\n   ESKİ: {isler(ESKI)}\n   YENİ: {isler(YENI)}")
B2(6, "Su 17.12 (sabah koli sayılmadı / ya da gece kayıp + unutulan Ürün Aç)", kur6)
kur10 = lambda: (S("kapanis","2026-12-16","23:49",{SU:20},"x"), S("acilis","2026-12-17","09:07",{SU:8},"x"), S("kapanis","2026-12-17","23:50",{SU:25},"x"))
B2(7, "Sabah 12 eksik sayım + AYRICA 5 fazla (ürün aç unutuldu)", kur10)
print("   → 'Kontrol ettim' (sayım satırı) basıldı:")
YB.ac_eksik_yoksay(YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-17", urun_id=SU, tur="sayim"), "j")
print(f"   YENİ sonra: {isler(YENI)}")
print("   → 'Sayım hatası' (ürün aç satırı) basıldı:")
YB.ac_eksik_yoksay(YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-17", urun_id=SU), "j")
print(f"   YENİ sonra: {isler(YENI)}")
print("\nDÜŞÜM UCU (ac_eksik_dus_yaz) — gerçek fonksiyon")
YAZ = []
depo.hareket_yaz = lambda cur, **k: (YAZ.append(k) or True); depo.konum_kilitle = lambda cur, *a: None
ck.is_gunu = lambda: date(2026, 12, 18)
from fastapi import HTTPException
for ad, kur, adet in (("B6 su 17.12 (artık ürün aç satırı yok)", kur6, 12), ("B7 kalan 5 fazla → 12 düş", kur10, 12), ("B7 eksikten az (4) düş", kur10, 4)):
    sifirla(); AYAR.clear(); KARAR.clear(); kur(); YAZ.clear()
    try:
        r = YB.ac_eksik_dus_yaz(None, YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-17", urun_id=SU, adet=adet), "merkez")
        print(f"   {ad}: OK · {r['mesaj']} · hareketler: " + ", ".join(f"{h['tur']} {h['adet']} {h['kaynak']}→{h['hedef']}" for h in YAZ))
    except HTTPException as e:
        print(f"   {ad}: {e.status_code} · {e.detail}")
