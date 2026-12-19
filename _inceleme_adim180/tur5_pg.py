"""ADIM 180 · 5. TUR — GERÇEK PostgreSQL: kararlar ayar listesinde (gerçek ayar_oku/ayar_yaz, gerçek _ae_karar_ekle / _ae_yoksaylar)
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
c0 = psycopg2.connect(**B); c0.autocommit = True; c0.cursor().execute("DROP TABLE IF EXISTS ey_ayar CASCADE")
T = []
def t(no, ad, kosul, bilgi=""): T.append(bool(kosul)); print(f"{'✅' if kosul else '❌'} {no} | {ad} | {bilgi}")
bugun = ck.is_gunu()
g_ = lambda n: (bugun - timedelta(days=n)).isoformat()
# 1) 2500 güncel karar + 300 eski (200 gün önce) varken yeni 'ss:' eklenir → yeni kalır, eskiler tarihle temizlenir, güncellerin hiçbiri atılmaz
c1 = psycopg2.connect(**B); k1 = c1.cursor()
ilk = [f"sube-x:{g_(i % 40)}:u{i}" for i in range(2500)] + [f"sube-x:{g_(200)}:e{i}" for i in range(300)]
ck.ayar_yaz(k1, YB._AE_YOKSAY, json.dumps(ilk), "kurulum"); c1.commit()
YB._ae_karar_ekle(k1, f"ss:sube-zafer:{g_(1)}:su", "merkez"); c1.commit()
yok = YB._ae_yoksaylar(k1); c1.commit()
t("K1", "2500 güncel karar + yeni 'ss:' — hiçbiri kesilmez", f"ss:sube-zafer:{g_(1)}:su" in yok and sum(1 for x in yok if ':u' in x) == 2500, f"toplam {len(yok)}")
t("K2", "200 gün önceki kararlar tarihle temizlendi", not any(":e" in x for x in yok))
# 2) iki bağlantı AYNI ANDA farklı karar → ikisi de kalır (ayar başına işlem kilidi)
c2 = psycopg2.connect(**B); k2 = c2.cursor()
def yaz_bekle():
    c3 = psycopg2.connect(**B); k3 = c3.cursor(); YB._ae_karar_ekle(k3, f"sube-zafer:{g_(2)}:lak", "B"); time.sleep(0.6); c3.commit(); c3.close()
th = threading.Thread(target=yaz_bekle); th.start(); time.sleep(0.2)
YB._ae_karar_ekle(k2, f"ss:sube-tema:{g_(2)}:su", "A"); c2.commit(); th.join()
yok = YB._ae_yoksaylar(k1); c1.commit()
t("K3", "eşzamanlı iki karar: ikisi de kalır", {f"sube-zafer:{g_(2)}:lak", f"ss:sube-tema:{g_(2)}:su"} <= yok)
# 3) okuma hatası → 503, dış işlem sağlam
k1.execute("CREATE TEMP TABLE dis (x int)"); k1.execute("INSERT INTO dis VALUES (42)")
k1.execute("ALTER TABLE ey_ayar RENAME TO ey_ayar_x")
try: YB._ae_yoksaylar(k1); h = "geçti"
except HTTPException as e: h = e.status_code
k1.execute("SELECT x FROM dis"); x = k1.fetchone()["x"]; c1.rollback()
t("K4", "karar okunamazsa 503 (eksik kararla stok yazılmaz) · dış işlem sağlam", h == 503 and x == 42, f"{h} · dış {x}")
print("SONUÇ:", "HEPSİ GEÇTİ" if all(T) else f"{T.count(False)} BAŞARISIZ")

# ───────── GERİ AL: gerçek depo tabloları + gerçek hareket_iptal + gerçek ac_eksik_dus_geri_al ─────────
T2 = []
def t2(no, ad, kosul, bilgi=""): T2.append(bool(kosul)); print(f"{'✅' if kosul else '❌'} {no} | {ad} | {bilgi}")
import evvel_yeni_depo_api as D
YB._ae_kim = lambda cur, j: "merkez-test"
c = psycopg2.connect(**B); k = c.cursor()
try:
    k.execute("DROP TABLE IF EXISTS ey_stok_hareket CASCADE; DROP TABLE IF EXISTS ey_stok_sayim CASCADE"); c.commit()
    D._HAZIR = False if hasattr(D, "_HAZIR") else None
    D.depo_hazirla(k); c.commit()
    ok_tablo = True
except Exception as e:
    c.rollback(); ok_tablo = False; print("depo tabloları kurulamadı:", str(e)[:200])
if ok_tablo:
    gun = date(2026, 12, 17); bag = "ac_eksik:sube-zafer:2026-12-17:su"
    k.execute("SELECT column_name FROM information_schema.columns WHERE table_name='ey_stok_hareket'"); kol = {r["column_name"] for r in k.fetchall()}
    from datetime import datetime as _dt
    def ekle(ref, tur, adet, kaynak, hedef, b=bag):   # stok defterinin GERÇEK yazıcısı
        D._yaz(k, [(ref, tur, "su", "Su", adet, kaynak, hedef, gun, _dt.now(), "yönetim", "test", b)], yeni=True)
    ekle(f"{bag}:ac", "ac", 12, "depo:sube-zafer", "bar:sube-zafer"); ekle(f"{bag}:sayim", "sayim", 3, "bar:sube-zafer", "dışarı:sayim")
    ekle(f"{bag}:tuketim", "tuketim", 9, "bar:sube-zafer", "dışarı:tuketim"); c.commit()
    YB.db = _db
    r = YB.ac_eksik_dus_geri_al(YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-17", urun_id="su", sebep="Zafer 17.12 sabah sayımı", kusak=0), "j")
    k.execute("SELECT tur, adet, iptal, iptal_sebep FROM ey_stok_hareket WHERE bag=%s ORDER BY tur", (bag,)); rs = [dict(x) for x in k.fetchall()]; c.commit()
    t2("G1", "gerçek hareket_iptal: 3 hareket iptal, iz kaldı (sebep)", r["iptal"] == 3 and all(x["iptal"] for x in rs) and all("Zafer 17.12" in (x["iptal_sebep"] or "") for x in rs), r["mesaj"])
    acik = D.hareketler(k, turler=("ac", "sayim", "tuketim"), bas=gun, son=gun); c.commit()
    t2("G2", "iptal edilenler defter okumasında yok (bar hesabı / gider görmez)", not [h for h in acik if h.get("bag") == bag or str(h.get("kaynak_ref", "")).startswith(bag)])
    try: YB.ac_eksik_dus_geri_al(YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-17", urun_id="su", sebep="tekrar", kusak=0), "j"); g3 = "geçti"
    except HTTPException as e: g3 = e.status_code
    t2("G3", "ikinci geri alma 409", g3 == 409, str(g3))
    # G4 (Codex 6. tur): düzeltmeden SONRA depo sayıldı → yarım geri alma YOK (bar 17 → 29 olmasın): 409, hiçbir satır iptal edilmez
    gun2 = date(2026, 12, 18); bag2 = "ac_eksik:sube-zafer:2026-12-18:su"
    def ekle2(ref, tur, adet, kaynak, hedef):
        D._yaz(k, [(ref, tur, "su", "Su", adet, kaynak, hedef, gun2, _dt.now(), "yönetim", "test", bag2)], yeni=True)
    ekle2(f"{bag2}:ac", "ac", 12, "depo:sube-zafer", "bar:sube-zafer"); ekle2(f"{bag2}:sayim", "sayim", 3, "bar:sube-zafer", "dışarı:sayim")
    ekle2(f"{bag2}:tuketim", "tuketim", 9, "bar:sube-zafer", "dışarı:tuketim"); c.commit()
    k.execute("SELECT column_name, is_nullable, column_default, data_type FROM information_schema.columns WHERE table_name='ey_stok_sayim'")
    sk = {r["column_name"]: r for r in k.fetchall()}
    import json as _j, uuid as _u
    v = {"id": _u.uuid4().hex, "konum": "depo:sube-zafer", "is_gunu": gun2, "kim": "t", "satirlar": _j.dumps([{"urun_id": "su", "adet": 20}]),
         "yeni": True, "zaman": _dt.now() + timedelta(seconds=5), "durum": "onaylandi"}
    for col, r in sk.items():
        if col not in v and r["is_nullable"] == "NO" and r["column_default"] is None:
            v[col] = False if r["data_type"] == "boolean" else ("sayim" if "char" in r["data_type"] or r["data_type"] == "text" else 0)
    k.execute(f"INSERT INTO ey_stok_sayim ({', '.join(v)}) VALUES ({', '.join(['%s'] * len(v))})", tuple(v.values())); c.commit()
    try: YB.ac_eksik_dus_geri_al(YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-18", urun_id="su", sebep="sayılmış gün", kusak=0), "j"); g4 = "geçti"
    except HTTPException as e: g4 = (e.status_code, e.detail)
    k.execute("SELECT count(*) AS n FROM ey_stok_hareket WHERE bag=%s AND iptal", (bag2,)); n4 = k.fetchone()["n"]; c.commit()
    t2("G4", "sonradan depo sayıldı → 409 ve HİÇBİR satır iptal edilmedi (yarım geri alma yok)", isinstance(g4, tuple) and g4[0] == 409 and n4 == 0, f"{g4} · iptal {n4}")
    # G5 (canlıda görüldü 19.12): düzeltmeden SONRA yalnız BAR günlük tezgâh sayımı (tur 'gunluk') — bar'da net 0 → geri alma GEÇER
    gun3 = date(2026, 12, 19); bag3 = "ac_eksik:sube-zafer:2026-12-19:su5"   # ayrı ürün: G4'ün (gelecek damgalı) depo sayımı karışmasın
    def ekle3(ref, tur, adet, kaynak, hedef):
        D._yaz(k, [(ref, tur, "su5", "Su", adet, kaynak, hedef, gun3, _dt.now(), "yönetim", "test", bag3)], yeni=True)
    ekle3(f"{bag3}:ac", "ac", 12, "depo:sube-zafer", "bar:sube-zafer"); ekle3(f"{bag3}:sayim", "sayim", 3, "bar:sube-zafer", "dışarı:sayim")
    ekle3(f"{bag3}:tuketim", "tuketim", 9, "bar:sube-zafer", "dışarı:tuketim"); c.commit()
    v3 = dict(v); v3.update(id=_u.uuid4().hex, konum="bar:sube-zafer", is_gunu=gun3, zaman=_dt.now() + timedelta(seconds=5), satirlar=_j.dumps([{"urun_id": "su5", "adet": 17}]))
    if "tur" in sk: v3["tur"] = "gunluk"
    k.execute(f"INSERT INTO ey_stok_sayim ({', '.join(v3)}) VALUES ({', '.join(['%s'] * len(v3))})", tuple(v3.values())); c.commit()
    def bak(kon):
        k.execute("""SELECT COALESCE(SUM(CASE WHEN hedef=%s THEN adet ELSE 0 END),0) - COALESCE(SUM(CASE WHEN kaynak=%s THEN adet ELSE 0 END),0) AS b
                     FROM ey_stok_hareket WHERE yeni AND NOT iptal AND bag=%s""", (kon, kon, bag3)); x = int(k.fetchone()["b"]); c.commit(); return x
    d0, b0 = bak("depo:sube-zafer"), bak("bar:sube-zafer")
    r5 = YB.ac_eksik_dus_geri_al(YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-19", urun_id="su5", sebep="bar sayıldı, depo sayılmadı", kusak=0), "j")
    d1, b1 = bak("depo:sube-zafer"), bak("bar:sube-zafer")
    t2("G5", "yalnız bar günlük sayımı sonrası: 3 hareket geri alındı · depo +12 · bar değişmedi", r5["iptal"] == 3 and d1 - d0 == 12 and b1 == b0 == 0,
       f"{r5['mesaj']} · depo etkisi {d0}→{d1} · bar {b0}→{b1}")
    # G6: net_konum yalnız hepsi_ya_hic ile
    bag6 = "ac_eksik:sube-zafer:2026-12-20:su6"
    D._yaz(k, [(f"{bag6}:ac", "ac", "su6", "Su", 12, "depo:sube-zafer", "bar:sube-zafer", date(2026, 12, 20), _dt.now(), "y", "t", bag6)], yeni=True); c.commit()
    try: D.hareket_iptal(k, bag=bag6, sebep="x", net_konum=True); g6 = "geçti"
    except ValueError: g6 = "ValueError"
    c.rollback()
    k.execute("SELECT count(*) AS n FROM ey_stok_hareket WHERE bag=%s AND iptal", (bag6,)); n6 = k.fetchone()["n"]; c.commit()
    t2("G6", "net_konum hepsi_ya_hic olmadan → ValueError, hiçbir satır iptal edilmez (gerçek aktif bag)", g6 == "ValueError" and n6 == 0, f"{g6} · iptal {n6}")
print("GERİ AL SONUÇ:", ("HEPSİ GEÇTİ" if all(T2) else f"{T2.count(False)} BAŞARISIZ") if T2 else "ÇALIŞMADI")
