"""ADIM 180 · 6. TUR — GERÇEK PostgreSQL: (1) tutar eşiği için toplu fiyat (guncel_fiyatlar) + supheli_esik · (2) Tema Eldiven düzeltmesi
gerçek ac_adet_duzelt / sayim_adet_duzelt ile (13.12 Ürün Aç 100 → 1 · 14.12 sayım farkı +99 → 0) — defter 11 → 10, gider 15.797 → 157,97 ₺."""
import os as _os, sys, json, types, contextlib, re
from datetime import date, datetime, timedelta
_HERE = _os.path.dirname(_os.path.abspath(__file__)); _REPO = _os.environ.get("EVVEL_REPO", _os.path.dirname(_HERE)); sys.path.insert(0, _REPO)
import psycopg2, psycopg2.extras
_B0 = dict(host=_os.environ.get("PGHOST", "/tmp/pgsim"), port=int(_os.environ.get("PGPORT", "55432")), user="postgres", dbname="postgres")
@contextlib.contextmanager
def savepoint(cur, ad="sp"):
    ad = re.sub(r"[^a-zA-Z0-9_]", "", ad)[:40] or "sp"; cur.execute(f"SAVEPOINT {ad}")
    try: yield
    except Exception:
        cur.execute(f"ROLLBACK TO SAVEPOINT {ad}"); cur.execute(f"RELEASE SAVEPOINT {ad}"); raise
    else: cur.execute(f"RELEASE SAVEPOINT {ad}")
@contextlib.contextmanager
def _db():
    c = psycopg2.connect(cursor_factory=psycopg2.extras.RealDictCursor, **_B0)
    try:
        yield c, c.cursor(); c.commit()
    except Exception:
        c.rollback(); raise
    finally: c.close()
db = types.ModuleType("database"); db.db = _db; db.savepoint = savepoint; sys.modules["database"] = db
ts = types.ModuleType("tr_saat"); ts.bugun_tr = lambda: date.today(); sys.modules["tr_saat"] = ts
c = psycopg2.connect(cursor_factory=psycopg2.extras.RealDictCursor, **_B0); k = c.cursor()
for t_ in ("ey_urun_fiyat_gecmis_iptal", "ey_urun_fiyat_gecmis", "ey_urun_fiyat", "ey_stok_hareket", "ey_stok_sayim"):
    k.execute(f"DROP TABLE IF EXISTS {t_} CASCADE")
c.commit()
import evvel_yeni_toptanci_api as TP, evvel_yeni_depo_api as D, evvel_yeni_panel_api as P
T = []
def t(no, ad, kosul, bilgi=""): T.append(bool(kosul)); print(f"{'✅' if kosul else '❌'} {no} | {ad} | {bilgi}")
TP.toptanci_hazirla(k); c.commit()
k.execute("SELECT column_name FROM information_schema.columns WHERE table_name='ey_urun_fiyat_gecmis'"); kol = {r["column_name"] for r in k.fetchall()}
k.execute("SELECT column_name, is_nullable, column_default FROM information_schema.columns WHERE table_name='ey_urun_fiyat'"); kol2 = {r["column_name"]: r for r in k.fetchall()}
def gecmis(uid, tur, birim, tarih, zaman):
    alanlar = {"urun_id": uid, "tur": tur, "birim": birim, "tarih": tarih, "zaman": zaman}
    if "id" in kol: alanlar["id"] = __import__("uuid").uuid4().hex
    if "kaynak" in kol: alanlar["kaynak"] = "test"
    if "kim" in kol: alanlar["kim"] = "test"
    k.execute(f"INSERT INTO ey_urun_fiyat_gecmis ({', '.join(alanlar)}) VALUES ({', '.join(['%s'] * len(alanlar))}) RETURNING id", tuple(alanlar.values()))
    return k.fetchone()["id"]
bugun = date.today()
gecmis("eldiven", "elle", 15797, bugun - timedelta(days=30), datetime.now() - timedelta(days=30))
gecmis("espresso", "elle", 80000, bugun - timedelta(days=60), datetime.now() - timedelta(days=60))
gecmis("espresso", "toptanci", 88375, bugun - timedelta(days=10), datetime.now() - timedelta(days=10))
iptal_id = gecmis("espresso", "elle", 1, bugun - timedelta(days=1), datetime.now() - timedelta(days=1))   # iptal edilecek yanlış giriş
k.execute("SELECT column_name FROM information_schema.columns WHERE table_name='ey_urun_fiyat_gecmis_iptal'"); ik = [r["column_name"] for r in k.fetchall()]
ivals = {"gecmis_id": iptal_id}
for col in ik:
    if col == "id": ivals[col] = __import__("uuid").uuid4().hex
    elif col not in ivals and col != "zaman": ivals[col] = "test"
k.execute(f"INSERT INTO ey_urun_fiyat_gecmis_iptal ({', '.join(ivals)}) VALUES ({', '.join(['%s'] * len(ivals))})", tuple(ivals.values()))
gecmis("gelecek", "elle", 999, bugun + timedelta(days=5), datetime.now())   # gelecekte geçerli — bugün yok
e_vals = {"urun_id": "su", "birim": 545}
for col, r in kol2.items():
    if col not in e_vals and r["is_nullable"] == "NO" and r["column_default"] is None: e_vals[col] = "test" if col != "zaman" else datetime.now()
k.execute(f"INSERT INTO ey_urun_fiyat ({', '.join(e_vals)}) VALUES ({', '.join(['%s'] * len(e_vals))})", tuple(e_vals.values()))
c.commit()
f = TP.guncel_fiyatlar(k, ["eldiven", "espresso", "su", "gelecek", "yok"]); c.commit()
t("F1", "toplu fiyat: en yeni geçerli, iptal yok sayıldı, eski tablo yedeği, gelecek/yok boş",
  f == {"eldiven": 15797, "espresso": 88375, "su": 545}, str(f))
e = {u: P.supheli_esik("adet", None, None, f.get(u)) for u in ("eldiven", "espresso", "su")}
t("F2", "tutar eşiği (3.000 ₺): Eldiven 19 · Espresso 4 · Su 551", e == {"eldiven": 19, "espresso": 4, "su": 551}, str(e))
t("F3", "Eldiven 100 → olağandışı sorulur · Espresso 2 → sorulmaz", 100 >= e["eldiven"] and 2 < e["espresso"])
t("F4", "fiyat yoksa eski eşikler aynen (adet, ortanca 1 → 10)", P.supheli_esik("adet", None, 1, None) == 10 and P.supheli_esik("adet", None, None, None) is None)
# (2) Tema Eldiven — gerçek depo tabloları
D.depo_hazirla(k); c.commit()
def yaz(ref, tur, adet, kaynak, hedef, gun, acik=""):
    D._yaz(k, [(ref, tur, "fab-eldiven", "Eldiven", adet, kaynak, hedef, gun, datetime.combine(gun, datetime.min.time()), "test", acik, ref)], yeni=True)
yaz("giris:1", "giris", 11, "dışarı:toptanci", "depo:sube-tema", date(2026, 11, 27))
yaz("panel:ac:sube-tema:x:0", "ac", 100, "depo:sube-tema", "dışarı:tuketim", date(2026, 12, 13))
yaz("sayim:tema:14", "sayim", 99, "dışarı:sayim", "depo:sube-tema", date(2026, 12, 14), "Sayım — defter -89, sayılan 10")
c.commit()
def bakiye():
    k.execute("""SELECT COALESCE(SUM(CASE WHEN hedef='depo:sube-tema' THEN adet ELSE 0 END),0) - COALESCE(SUM(CASE WHEN kaynak='depo:sube-tema' THEN adet ELSE 0 END),0) AS b
                 FROM ey_stok_hareket WHERE yeni AND NOT iptal AND urun_ad='Eldiven'"""); return int(k.fetchone()["b"])
once = bakiye()
iz = "DUZELTME 19.12 sahip onayı"
d1 = D.ac_adet_duzelt(k, "sube-tema", "2026-12-13", "Eldiven", 100, 1, iz, yaz=False)
d2 = D.sayim_adet_duzelt(k, "depo:sube-tema", "2026-12-14", "Eldiven", 99, 0, iz, yaz=False)
t("E1", "kuru koşu: iki satır da TEK eşleşme", d1["durum"] == "bulundu" and d2["durum"] == "bulundu", f"{d1} · {d2}")
D.ac_adet_duzelt(k, "sube-tema", "2026-12-13", "Eldiven", 100, 1, iz, yaz=True); D.sayim_adet_duzelt(k, "depo:sube-tema", "2026-12-14", "Eldiven", 99, 0, iz, yaz=True); c.commit()
sonra = bakiye()
t("E2", "defter: önce 10 (−89+99), sonra yine 10 (11 − 1 + 0) — bakiye değişmez, sayım tutarlı", once == 10 and sonra == 10, f"önce {once} · sonra {sonra}")
k.execute("SELECT adet FROM ey_stok_hareket WHERE tur='ac' AND urun_ad='Eldiven'"); ac = k.fetchone()["adet"]; c.commit()
t("E3", "gider tabanı: Ürün Aç 1 kutu (15.797 ₺ → 157,97 ₺)", ac == 1, f"ac {ac} × 157,97 ₺")
d3 = D.ac_adet_duzelt(k, "sube-tema", "2026-12-13", "Eldiven", 100, 1, iz, yaz=False); d4 = D.sayim_adet_duzelt(k, "depo:sube-tema", "2026-12-14", "Eldiven", 99, 0, iz, yaz=False)
t("E4", "ikinci koşu: 'zaten' (çift düzeltme yok)", d3["durum"] == "zaten" and d4["durum"] == "zaten", f"{d3} · {d4}")
c.rollback()
print("SONUÇ:", "HEPSİ GEÇTİ" if all(T) else f"{T.count(False)} BAŞARISIZ")
