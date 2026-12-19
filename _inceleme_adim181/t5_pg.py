"""ADIM 181 · 3. TUR — Codex 2. tur: tek katsayı (Y2/Y5/Y6), fiyat yazımı kilidi (iki bağlantı), açık görev güncel katalog."""

import os as _os, sys, types, contextlib, re, json, uuid, threading, time
from datetime import date, datetime
_HERE = _os.path.dirname(_os.path.abspath(__file__)); sys.path.insert(0, _os.path.dirname(_HERE))
import psycopg2, psycopg2.extras
_B0 = dict(host="/tmp/pgsim", port=55432, user="postgres", dbname="postgres")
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
c0 = psycopg2.connect(**_B0); c0.autocommit = True; k0 = c0.cursor()
for t_ in ("ey_urun", "ey_urun_kategori", "ey_urun_iz", "ey_urun_surum", "ey_stok_hareket", "ey_stok_sayim"):
    k0.execute(f"DROP TABLE IF EXISTS {t_} CASCADE")
import evvel_yeni_urun_api as U, evvel_yeni_depo_api as D, evvel_yeni_panel_api as P
import evvel_yeni_moduller as _M; _M.DURUM["depo"] = "yuklendi"
from fastapi import HTTPException
U._aktor = lambda cur, j: "sahip-test"
T = []
def t(no, ad, kosul, bilgi=""): T.append(bool(kosul)); print(f"{'✅' if kosul else '❌'} {no} | {ad} | {bilgi}")
def h(f):
    try: return f()
    except HTTPException as e: return (e.status_code, e.detail)
U._hazirla()
c = psycopg2.connect(cursor_factory=psycopg2.extras.RealDictCursor, **_B0); k = c.cursor()
kid = str(uuid.uuid4()); k.execute("INSERT INTO ey_urun_kategori (id, ad, aktif, sira) VALUES (%s,'Sarf',TRUE,1)", (kid,)); c.commit()
# Y2 — aynı ambalaj iki katsayı
t("Y2", "ambalaj fişek 12 + fatura fişek 24 → 400 (tek katsayı)", h(lambda: U._cevrim("paket", 12, "fişek", 100, 24, "fişek"))[0] == 400)
t("Y2b", "ambalaj fişek 12 + fatura fişek (sayı yok) → fatura_ici 12 türetilir", U._cevrim("paket", 12, "fişek", 100, None, "fişek") == ("fişek", 100, 12))
# Y5 — başka ambalaj faturası katsayısız
t("Y5", "fatura kutu, fatura içi boş (tane içi 100 var) → 400", h(lambda: U._cevrim("paket", None, "kutu", 100, None, None))[0] == 400)
t("Y5b", "fatura koli, ambalaj fişek (koli bilinmiyor) → koli içi şart → 400", h(lambda: U._cevrim("paket", 12, "koli", None, None, "fişek"))[0] == 400)
# Y6 — fatura kutu 24, ambalaj koli 12 → fiyat birimi kutu geçerli (÷24)
u6 = {"ad": "X", "birim": "paket", "sayim_ici": 100, "koli_ici": 12, "koli_ad": "koli", "fatura_birim": "kutu", "fatura_ici": 24}
fb = {g["kod"]: g for g in U.fiyat_birimleri(u6)}
t("Y6", "fiyat birimleri: paket · tane · koli(12) · kutu(24) — aynı katsayılar birim_maliyet ile", set(fb) == {"paket", "tane", "koli", "kutu"}
  and fb["kutu"]["carpan"] == 24 and float(U.birim_maliyet(u6, 120)) == 5.0, str(fb))
pec = U.urun_olustur(k, kid, "Baskılı Peçete", "t", birim="paket", fatura_birim="adet", sayim_ici=50)["id"]; c.commit()
# P2-1 fiyat yazımı kilidi
import evvel_yeni_toptanci_api as TP
TP.toptanci_hazirla(k); c.commit()
k.execute("SELECT column_name, is_nullable, column_default, data_type FROM information_schema.columns WHERE table_name='ey_toptanci_teslim'")
kol = {x["column_name"]: x for x in k.fetchall()}
v = {"id": "tt-" + uuid.uuid4().hex[:10], "toptanci_id": "top-1", "tarih": date.today(), "kalemler": json.dumps([{"urun_id": pec, "adet": 20}]), "kesin_tutar": 25000, "iptal": False}
for col, x in kol.items():
    if col not in v and x["is_nullable"] == "NO" and x["column_default"] is None:
        v[col] = False if x["data_type"] == "boolean" else (0 if x["data_type"] in ("integer", "bigint", "numeric") else (datetime.now() if "time" in x["data_type"] else "t"))
k.execute(f"INSERT INTO ey_toptanci_teslim ({', '.join(v)}) VALUES ({', '.join(['%s'] * len(v))})", tuple(v.values())); c.commit()
TP._is_gunu = lambda: date.today()
ca = psycopg2.connect(cursor_factory=psycopg2.extras.RealDictCursor, **_B0); ka = ca.cursor()
TP.kalem_fiyat_yaz(ka, v["id"], TP.KalemFiyatBody(fiyatlar=[TP.KalemFiyat(urun_id=pec, birim="0,25", fiyat_birimi="tane")]), "t")
olay = {}
def guncelle():
    e = U.urun_bilgi(k, [pec])[pec]; c.commit(); t0 = time.time()
    olay["r"] = h(lambda: U.urun_duzelt(pec, U.UrunBody(ad=e["ad"], kategori_id=kid, birim="paket", aktif=True, fatura_birim="adet", sayim_ici=100), "j"))
    olay["sure"] = time.time() - t0
th = threading.Thread(target=guncelle); th.start(); time.sleep(1.0); bekliyor = th.is_alive(); ca.commit(); th.join()
t("P2-1", "fiyat yazımı sürerken katalog katsayısı değişikliği BEKLER", bekliyor and olay["sure"] >= 0.9, f"bekledi={bekliyor} süre={olay.get('sure', 0):.2f} {olay.get('r')}")
# P2-2 açık görev güncel katalog
g = {"konum": "depo:sube-zafer", "urunler": [{"id": pec, "ad": "Baskılı Peçete", "birim": "paket", "sayim_ici": 50, "paket_esik": 50}]}
P.konum_paket_esik = lambda cur, konum, b, si: (max(int(si), 10) if si and b != "adet" else None)
gb = U.urun_bilgi(k, [pec]); c.commit()
gu = P._guncel_birim(k, "depo:sube-zafer", gb[pec], g["urunler"][0]); c.commit()
t("P2-2", "açık görev: tane içi / eşik / giriş böleni HEP güncel (100)", gu["sayim_ici"] == 100 and gu["paket_esik"] == 100
  and [x["bolen"] for x in gu["girisler"] if x["kod"] == "tane"] == [100], str(gu))
print("SONUÇ:", "HEPSİ GEÇTİ" if all(T) else f"{T.count(False)} BAŞARISIZ")
