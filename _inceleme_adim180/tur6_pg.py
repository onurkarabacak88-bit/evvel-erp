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
# 7. tur P1-2: ters yönlü sayım (konum → dışarı:sayim) ve aynı adlı BAŞKA kimlik eşleşmez
yaz("sayim:ters", "sayim", 99, "depo:sube-tema", "dışarı:sayim", date(2026, 12, 15))
d5 = D.sayim_adet_duzelt(k, "depo:sube-tema", "2026-12-15", "Eldiven", 99, 0, iz, yaz=False)
t("E5", "ters yönlü sayım çıkışı eşleşmez ('yok')", d5["durum"] == "yok", str(d5))
D._yaz(k, [("ac:baska", "ac", "baska-eldiven", "Eldiven", 100, "depo:sube-tema", "dışarı:tuketim", date(2026, 12, 16), datetime(2026, 12, 16), "t", "", "ac:baska")], yeni=True)
d6 = D.ac_adet_duzelt(k, "sube-tema", "2026-12-16", "Eldiven", 100, 1, iz, yaz=False, urun_id="fab-eldiven")
d7 = D.ac_adet_duzelt(k, "sube-tema", "2026-12-16", "Eldiven", 100, 1, iz, yaz=False)
t("E6", "kimlik verilince aynı adlı başka ürün eşleşmez · kimliksiz eski satırlar aynen", d6["durum"] == "yok" and d7["durum"] == "bulundu", f"{d6} · {d7}")
c.rollback()
# 7. tur P2-2/P2-3: elle fiyat kaldırıldı → toptancı · gelecekteki fiyat bugünü belirlemez (eski tablo da devreye girmez)
gecmis("kapak", "toptanci", 5000, bugun - timedelta(days=20), datetime.now() - timedelta(days=20))
gecmis("kapak", "elle", 6000, bugun - timedelta(days=10), datetime.now() - timedelta(days=10))
gecmis("kapak", "elle", None, bugun - timedelta(days=2), datetime.now() - timedelta(days=2))   # elle kaldırıldı
gecmis("yenisi", "elle", 70000, bugun + timedelta(days=3), datetime.now())
v2 = dict(e_vals); v2["urun_id"] = "yenisi"; v2["birim"] = 70000
k.execute(f"INSERT INTO ey_urun_fiyat ({', '.join(v2)}) VALUES ({', '.join(['%s'] * len(v2))})", tuple(v2.values())); c.commit()
f2 = TP.guncel_fiyatlar(k, ["kapak", "yenisi"]); c.commit()
tek = {u: (TP.fiyat_bilgi(k, u) or {}).get("kurus") for u in ("kapak", "yenisi", "eldiven", "espresso", "su")}; c.commit()
t("F5", "elle kaldırılınca toptancı fiyatı · gelecekte geçerli fiyat bugün yok (eski tablo devreye girmez)", f2 == {"kapak": 5000}, str(f2))
t("F6", "toplu fiyat = tek fiyat kuralı (fiyat_bilgi) her üründe", all(TP.guncel_fiyatlar(k, [u]).get(u) == tek[u] for u in tek), str(tek))
c.rollback()
# 8. tur P1-1: rastgele fiyat geçmişleri (iptal, elle kaldırma, gelecek, AYNI zaman damgası, eski tablo) — toplu = tekil, her gün
import random
random.seed(180)
k.execute("DELETE FROM ey_urun_fiyat_gecmis_iptal"); k.execute("DELETE FROM ey_urun_fiyat_gecmis"); k.execute("DELETE FROM ey_urun_fiyat"); c.commit()
ayni = datetime(2026, 12, 1, 10, 0, 0)
urunler = [f"r{i}" for i in range(300)]
for u in urunler:
    for _ in range(random.randint(0, 6)):
        d = bugun + timedelta(days=random.randint(-40, 5))
        z = ayni if random.random() < 0.3 else datetime.combine(d, datetime.min.time()) + timedelta(minutes=random.randint(0, 900))
        tur_ = random.choice(["elle", "toptanci", "toptanci"])
        bir = None if (tur_ == "elle" and random.random() < 0.25) else random.randint(100, 90000)
        gid = gecmis(u, tur_, bir, d, z)
        if random.random() < 0.1:
            iv = {"gecmis_id": gid, **{col: ("test" if col != "id" else __import__("uuid").uuid4().hex) for col in ik if col not in ("gecmis_id", "zaman")}}
            k.execute(f"INSERT INTO ey_urun_fiyat_gecmis_iptal ({', '.join(iv)}) VALUES ({', '.join(['%s'] * len(iv))})", tuple(iv.values()))
    if random.random() < 0.3:
        v3 = dict(e_vals); v3["urun_id"] = u; v3["birim"] = random.randint(100, 9000)
        k.execute(f"INSERT INTO ey_urun_fiyat ({', '.join(v3)}) VALUES ({', '.join(['%s'] * len(v3))})", tuple(v3.values()))
c.commit()
farkli = []
for gn in (bugun - timedelta(days=20), bugun - timedelta(days=1), bugun):
    top = TP.guncel_fiyatlar(k, urunler, gn)
    for u in urunler:
        f1 = TP.fiyat_bilgi(k, u, gn)
        if (f1 or {}).get("kurus") != top.get(u): farkli.append((gn.isoformat(), u, f1, top.get(u)))
c.commit()
t("F7", "rastgele 300 ürün × 3 gün (eşit zaman damgaları dahil): toplu = fiyat_bilgi", not farkli, f"fark {len(farkli)} · {farkli[:2]}")
# Uçtan uca: gerçek gider/urun-ac-duzelt (yalnız Tema Eldiven satırları; kimlikli) — kuru, yaz, ikinci koşu
import evvel_yeni_gider_api as G, evvel_yeni_cekirdek as CK
from fastapi import HTTPException as _H
G.db = _db; G._aktor = lambda cur, j: "sahip-test"; CK.arsiv_yaz = lambda *a, **kw: None
k.execute("DELETE FROM ey_stok_hareket"); c.commit()
yaz("giris:1", "giris", 11, "dışarı:toptanci", "depo:sube-tema", date(2026, 11, 27))
yaz("panel:ac:sube-tema:x:0", "ac", 100, "depo:sube-tema", "dışarı:tuketim", date(2026, 12, 13))
yaz("sayim:tema:14", "sayim", 99, "dışarı:sayim", "depo:sube-tema", date(2026, 12, 14), "Sayım — defter -89, sayılan 10")
c.commit()
G.URUN_AC_DUZELTME_YENI = tuple(x for x in G.URUN_AC_DUZELTME_YENI if x[2] == "Eldiven")
G.URUN_AC_SAYIM_DUZELTME = tuple(x for x in G.URUN_AC_SAYIM_DUZELTME if x[2] == "Eldiven")
G.URUN_AC_DUZELTME_YENI = tuple(x[:6] + ("fab-eldiven",) for x in G.URUN_AC_DUZELTME_YENI)   # test kimliği
G.URUN_AC_SAYIM_DUZELTME = tuple(x[:6] + ("fab-eldiven",) for x in G.URUN_AC_SAYIM_DUZELTME)
r1 = G.urun_ac_duzelt(kuru=True, x_evvel_oturum="j")
t("U1", "kuru koşu: 2 satır planlandı, hiçbir şey yazılmadı", len(r1["duzeltilecek"]) == 2 and bakiye() == 10, str(r1["duzeltilecek"]))
r2 = G.urun_ac_duzelt(kuru=False, x_evvel_oturum="j")
k.execute("SELECT tur, adet FROM ey_stok_hareket WHERE urun_ad='Eldiven' AND tur IN ('ac','sayim') ORDER BY tur"); rr = [(x["tur"], x["adet"]) for x in k.fetchall()]; c.commit()
t("U2", "yazma: ac 1 · sayım 0 · defter 10", rr == [("ac", 1), ("sayim", 0)] and bakiye() == 10, str(rr))
r3 = G.urun_ac_duzelt(kuru=False, x_evvel_oturum="j")
t("U3", "ikinci koşu: ikisi de 'zaten', yazım yok", len(r3["zaten_duzeltilmis"]) == 2 and not r3.get("duzeltilen") and not r3.get("duzeltilecek"), str(r3))
print("SONUÇ:", "HEPSİ GEÇTİ" if all(T) else f"{T.count(False)} BAŞARISIZ")
