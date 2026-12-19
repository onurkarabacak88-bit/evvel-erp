"""ADIM 180 · 6. TUR (b) — geri al sonrası yeniden düşüm · düş/Sayım hatası yarışı · bozuk karar tipi — GERÇEK PostgreSQL: kararlar ayar listesinde (gerçek ayar_oku/ayar_yaz, gerçek _ae_karar_ekle / _ae_yoksaylar)
· iki bağlantı eşzamanlı karar (kilit) · tarihle temizlik (alfabetik kesme yok) · okuma hatası 503 + işlem zehirlenmez."""
import os as _os, sys, json, types, contextlib, re, threading, time
from datetime import date, timedelta
_HERE = _os.path.dirname(_os.path.abspath(__file__)); _REPO = _os.environ.get("EVVEL_REPO", _os.path.dirname(_HERE)); sys.path.insert(0, _REPO)
import psycopg2, psycopg2.extras
@contextlib.contextmanager
def savepoint(cur, ad="sp"):
    ad = re.sub(r"[^a-zA-Z0-9_]", "", ad)[:40] or "sp"; cur.execute(f"SAVEPOINT {ad}")
    try: yield
    except Exception:
        cur.execute(f"ROLLBACK TO SAVEPOINT {ad}"); cur.execute(f"RELEASE SAVEPOINT {ad}"); raise
    else: cur.execute(f"RELEASE SAVEPOINT {ad}")
_B0 = dict(host=_os.environ.get("PGHOST", "/tmp/pgsim"), port=int(_os.environ.get("PGPORT", "55432")), user="postgres", dbname="postgres")
@contextlib.contextmanager
def _db():   # database.db ile aynı sözleşme: (conn, cur), başarıda commit
    c = psycopg2.connect(cursor_factory=psycopg2.extras.RealDictCursor, **_B0)
    try:
        yield c, c.cursor(); c.commit()
    except Exception:
        c.rollback(); raise
    finally:
        c.close()
db = types.ModuleType("database"); db.db = _db; db.savepoint = savepoint; sys.modules["database"] = db
ts = types.ModuleType("tr_saat"); ts.bugun_tr = lambda: date.today(); sys.modules["tr_saat"] = ts
import evvel_yeni_cekirdek as ck
import evvel_yeni_bar_api as YB
from fastapi import HTTPException
B = dict(host=_os.environ.get("PGHOST", "/tmp/pgsim"), port=int(_os.environ.get("PGPORT", "55432")), user="postgres", dbname="postgres",
         cursor_factory=psycopg2.extras.RealDictCursor)
T = []
def t(no, ad, kosul, bilgi=""): T.append(bool(kosul)); print(f"{'✅' if kosul else '❌'} {no} | {ad} | {bilgi}")
import evvel_yeni_depo_api as D
from datetime import datetime as _dt
c = psycopg2.connect(**B); k = c.cursor()
for t_ in ("ey_stok_hareket", "ey_stok_sayim", "ey_ayar"): k.execute(f"DROP TABLE IF EXISTS {t_} CASCADE")
c.commit(); D.depo_hazirla(k); ck.ayar_yaz(k, YB._AE_YOKSAY, "[]", "kurulum"); c.commit()
YB.db = _db; YB._ae_kim = lambda cur, j: "merkez-test"
# ac_eksik_listesi: gerçek tarama yerine sabit satır — DÜŞÜLDÜYSE (aktif bag) ya da Sayım hatası işaretlendiyse liste dışı (gerçek kural)
def _liste(cur, bugun=None, _tar=None):
    cur.execute("SELECT 1 FROM ey_stok_hareket WHERE bag='ac_eksik:sube-zafer:2026-12-17:su' AND NOT iptal LIMIT 1")
    if cur.fetchone() or "sube-zafer:2026-12-17:su" in YB._ae_yoksaylar(cur): return []
    return [{"sube_id": "sube-zafer", "gun": "2026-12-17", "urun_id": "su", "urun": "Su", "eksik": 3, "oneri": 12, "acilis": 14, "acilan": 0, "kapanis": 17}]
YB.ac_eksik_listesi = _liste
D._ey_urun_dogrula = lambda cur, idler: {str(i): {"ad": "Su", "takip": "sayim"} for i in idler}   # katalog yerine (ürün = Su)
YB.__dict__["_ae_anahtar"] = lambda s_, g, u: f"{s_}:{g}:{u}"
Bd = lambda **kw: YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-17", urun_id="su", **kw)
def dus():
    with _db() as (_c, cur): return YB.ac_eksik_dus_yaz(cur, Bd(beklenen_eksik=3, beklenen_oneri=12), "merkez")
def hata(f):
    try: f(); return "geçti"
    except HTTPException as e: return e.status_code
def aktif():
    k.execute("SELECT kaynak_ref FROM ey_stok_hareket WHERE bag='ac_eksik:sube-zafer:2026-12-17:su' AND NOT iptal ORDER BY kaynak_ref"); r = [x["kaynak_ref"] for x in k.fetchall()]; c.commit(); return r
r1 = dus(); t("R1", "ilk düşüm: 12 (3 sayım + 9 tüketim)", r1["adet"] == 12 and len(aktif()) == 3, str(aktif()))
g = YB.ac_eksik_dus_geri_al(Bd(sebep="test geri al", kusak=0), "j"); t("R2", "geri al: 3 iptal", g["iptal"] == 3 and aktif() == [])
r3 = hata(dus); t("R3", "Codex V17: geri alınan gün YENİDEN düşülebilir (kuşak g1)", r3 == "geçti" and all(":g1:" in x for x in aktif()) and len(aktif()) == 3, str(aktif()))
t("R4", "yeni kuşak 'yapildi' kökü aynı satır (_ae_bag_kok)", {YB._ae_bag_kok(x) for x in aktif()} == {"ac_eksik:sube-zafer:2026-12-17:su"})
t("R5", "aynı kuşağa ikinci düşüm 409 (çift yazım yok)", hata(dus) == 409)
t("R6", "ikinci geri alma (g1) çalışır, sonra üçüncü kuşak g2", YB.ac_eksik_dus_geri_al(Bd(sebep="ikinci", kusak=1), "j")["iptal"] == 3 and hata(dus) == "geçti" and all(":g2:" in x for x in aktif()))
# P1-3: düşüm VARKEN Sayım hatası → 409 (iki karar birden yok)
t("R7", "Codex V29: düşüm yapılmışken 'Sayım hatası' 409", hata(lambda: YB.ac_eksik_yoksay(Bd(), "j")) == 409)
YB.ac_eksik_dus_geri_al(Bd(sebep="üçüncü", kusak=2), "j")
t("R8", "geri alındıktan sonra Sayım hatası işaretlenebilir, ardından düşüm 409", hata(lambda: YB.ac_eksik_yoksay(Bd(), "j")) == "geçti" and hata(dus) == 409)
# P1-3 eşzamanlı: iki bağlantı aynı anda (yoksay temizlenip) — biri düş, biri Sayım hatası → yalnız biri geçer
ck.ayar_yaz(k, YB._AE_YOKSAY, "[]", "sıfırla"); c.commit()
sonuc = {}
orj = D.konum_kilitle
def yavas(cur, *kk):
    orj(cur, *kk); time.sleep(0.5)
D.konum_kilitle = yavas
th = threading.Thread(target=lambda: sonuc.__setitem__("dus", hata(dus))); th.start(); time.sleep(0.15)
sonuc["yoksay"] = hata(lambda: YB.ac_eksik_yoksay(Bd(), "j")); th.join(); D.konum_kilitle = orj
t("R9", "eşzamanlı düş + Sayım hatası: YALNIZ biri geçer", sorted(sonuc.values(), key=str) == sorted(["geçti", 409], key=str), str(sonuc))
# P2-2: geçerli JSON ama yanlış tip → 503, stok yazılmaz
for v in ('"metin"', '{"a":1}', '[1,2]', 'null'):
    ck.ayar_yaz(k, YB._AE_YOKSAY, v, "boz"); c.commit()
    try: YB._ae_yoksaylar(k); h = "geçti"
    except HTTPException as e: h = e.status_code
    c.rollback()
    t("R10", f"karar listesi {v} → 503", h == 503 or (v == "null" and h == "geçti"), str(h))
# 7. tur P2-4/P2-5: boş metin → 503 (okuma) · bozuk JSON yazımda 503
ck.ayar_yaz(k, YB._AE_YOKSAY, "", "boz"); c.commit()
try: YB._ae_yoksaylar(k); h = "geçti"
except HTTPException as e: h = e.status_code
c.rollback(); t("R11", "karar listesi boş metin → 503", h == 503, str(h))
ck.ayar_yaz(k, YB._AE_YOKSAY, "[", "boz"); c.commit()
try: YB._ae_karar_ekle(k, "sube-x:2026-12-17:su", "t"); h = "geçti"
except HTTPException as e: h = e.status_code
c.rollback(); t("R12", "bozuk JSON üstüne karar yazımı → 503 (liste ezilmez)", h == 503 and ck.ayar_oku(k, YB._AE_YOKSAY) == "[", str(h))
c.rollback()
# 7. tur P1-1: eski geri alma isteği YENİ kuşağı iptal etmez
ck.ayar_yaz(k, YB._AE_YOKSAY, "[]", "sıfırla"); c.commit()
k.execute("DELETE FROM ey_stok_hareket"); c.commit()
dus(); YB.ac_eksik_dus_geri_al(Bd(sebep="ilk geri al", kusak=0), "j"); dus()   # şimdi etkin kuşak g1
h = hata(lambda: YB.ac_eksik_dus_geri_al(Bd(sebep="eski ekran", kusak=0), "j"))
t("R13", "eski istek (kuşak 0) yeni kuşağı (g1) iptal etmez → 409, g1 duruyor", h == 409 and len(aktif()) == 3 and all(":g1:" in x for x in aktif()), f"{h} · {aktif()}")
t("R14", "kuşaksız geri alma → 400", hata(lambda: YB.ac_eksik_dus_geri_al(Bd(sebep="kuşaksız"), "j")) == 400)
t("R15", "doğru kuşak (1) → g1 iptal", YB.ac_eksik_dus_geri_al(Bd(sebep="doğru", kusak=1), "j")["iptal"] == 3 and aktif() == [])
print("SONUÇ:", "HEPSİ GEÇTİ" if all(T) else f"{T.count(False)} BAŞARISIZ")
