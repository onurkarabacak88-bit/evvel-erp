"""ADIM 181 · 4. TUR — Codex 3. tur: eksik alanlı güncellemede tek katsayı (Z7), hareketli üründe ambalaj = fatura kilidi (Z8), tek tane seçeneği (Z11)."""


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
x = U.urun_olustur(k, kid, "Fişekli", "t", birim="paket", koli_ici=12, koli_ad="fişek", fatura_birim="fişek")["id"]; c.commit()
e0 = U.urun_bilgi(k, [x])[x]; c.commit()
t("Z0", "fatura = ambalaj (fişek) → fatura_ici 12 türetildi", e0["fatura_ici"] == 12 and e0["koli_ad"] == "fişek", str(e0["fatura_ici"]))
def duzelt(uid, **kw):
    e = U.urun_bilgi(k, [uid])[uid]; c.commit()
    base = dict(ad=e["ad"], kategori_id=kid, birim=e["birim"], koli_ici=e.get("koli_ici"), aktif=True,
                fatura_birim=None if e["fatura_birim"] == e["birim"] else e["fatura_birim"], sayim_ici=e.get("sayim_ici"), fatura_ici=e.get("fatura_ici"))
    base.update(kw)   # koli_ad BİLEREK gönderilmez (eski / eksik alanlı istek)
    return h(lambda: U.urun_duzelt(uid, U.UrunBody(**base), "j"))
r = duzelt(x, fatura_ici=24)
e1 = U.urun_bilgi(k, [x])[x]; c.commit()
t("Z7", "koli_ad gönderilmeden fatura içi 24 → 400, kayıt değişmedi (12)", isinstance(r, tuple) and r[0] == 400 and e1["fatura_ici"] == 12, str(r))
D.depo_hazirla(k); c.commit()
D._yaz(k, [("g1", "giris", x, "Fişekli", 3, "dışarı:toptanci", "depo:sube-tema", date(2026, 12, 1), datetime(2026, 12, 1), "t", "", "g1")], yeni=True); c.commit()
r = duzelt(x, koli_ici=10, fatura_ici=None)
e2 = U.urun_bilgi(k, [x])[x]; c.commit()
t("Z8", "hareketli, fatura = ambalaj: koli içi 12 → 10 → 409 (kilit), çelişkili kayıt yok", isinstance(r, tuple) and r[0] == 409 and e2["koli_ici"] == 12 and e2["fatura_ici"] == 12, str(r))
pec = {"ad": "P", "birim": "paket", "sayim_ici": 50, "fatura_birim": "adet"}
fb = [g["kod"] for g in U.fiyat_birimleri(pec)]
t("Z11", "paket ×50 tane faturası: fiyat birimleri paket · tane (tek 'tane')", fb == ["paket", "tane"], str(fb))
print("SONUÇ:", "HEPSİ GEÇTİ" if all(T) else f"{T.count(False)} BAŞARISIZ")
