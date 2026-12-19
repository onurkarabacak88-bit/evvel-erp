"""ADIM 181 · BİRİMLİ GİRİŞ — GERÇEK PostgreSQL: katalog (koli_ad, gerçek teyit, etiket düzeltme, kilit) · TEK çevrim (miktar_cevir) ·
merkez/şube sayımı (sayim_yaz) · sevk (sevk_yaz) · Ürün Aç/Fire kalemleri (_kalemler) · eski istemci (yalnız sayı) geçişi."""
import os as _os, sys, types, contextlib, re, json, uuid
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
for t_ in ("ey_urun", "ey_urun_kategori", "ey_urun_iz", "ey_urun_surum", "ey_urun_takma", "ey_stok_hareket", "ey_stok_sayim"):
    k0.execute(f"DROP TABLE IF EXISTS {t_} CASCADE")
import evvel_yeni_urun_api as U, evvel_yeni_depo_api as D
from fastapi import HTTPException
U._aktor = lambda cur, j: "sahip-test"
import evvel_yeni_moduller as _M; _M.DURUM["depo"] = "yuklendi"   # canlıdaki gibi depo yüklü (kilit çalışsın)
T = []
def t(no, ad, kosul, bilgi=""): T.append(bool(kosul)); print(f"{'✅' if kosul else '❌'} {no} | {ad} | {bilgi}")
def h(f):
    try: return f()
    except HTTPException as e: return (e.status_code, e.detail)
U._hazirla()
c = psycopg2.connect(cursor_factory=psycopg2.extras.RealDictCursor, **_B0); k = c.cursor()
kid = str(uuid.uuid4()); k.execute("INSERT INTO ey_urun_kategori (id, ad, aktif, sira) VALUES (%s,'Sarf',TRUE,1)", (kid,)); c.commit()
kapak = U.urun_olustur(k, kid, "Plastik Kapak", "t", birim="fişek", fatura_birim="adet", sayim_ici=100)["id"]
eld = U.urun_olustur(k, kid, "Eldiven", "t", birim="adet")["id"]
bardak = U.urun_olustur(k, kid, "14oz Bardak", "t", birim="adet", koli_ici=50)["id"]
c.commit()
k.execute("SELECT id, birim_teyit, koli_ad FROM ey_urun"); r0 = {x["id"]: x for x in k.fetchall()}; c.commit()
t("K1", "yeni ürün kendiliğinden TEYİTLİ değil (koli girilse de)", not r0[bardak]["birim_teyit"] and not r0[eld]["birim_teyit"])
# geçiş kuralı (sürüm 6): koli_ad boşsa bardak → fişek
k.execute("UPDATE ey_urun SET koli_ad=NULL"); k.execute("DELETE FROM ey_urun_surum"); k.execute("INSERT INTO ey_urun_surum VALUES (5)"); c.commit()
U._HAZIR = False; U._hazirla()
k.execute("SELECT id, koli_ad FROM ey_urun"); ka = {x["id"]: x["koli_ad"] for x in k.fetchall()}; c.commit()
t("K2", "geçiş: koli içi 50 bardak → 'fişek'; koli içi olmayan → boş", ka[bardak] == "fişek" and ka[kapak] is None and ka[eld] is None, str(ka))
bil = U.urun_bilgi(k, [kapak, eld, bardak]); c.commit()
t("K3", "giriş birimleri: kapak fişek|tane · bardak adet|fişek · eldiven adet", [g["kod"] for g in bil[kapak]["girisler"]] == ["fişek", "tane"]
  and [g["kod"] for g in bil[bardak]["girisler"]] == ["adet", "fişek"] and [g["kod"] for g in bil[eld]["girisler"]] == ["adet"])
# hareket yaz (Eldiven defteri 'adet' diye ama aslında kutu)
D.depo_hazirla(k); c.commit()
D._yaz(k, [("g1", "giris", eld, "Eldiven", 11, "dışarı:toptanci", "depo:sube-tema", date(2026, 11, 27), datetime(2026, 11, 27), "t", "", "g1")], yeni=True); c.commit()
def duzelt(uid, **kw):
    e = U.urun_bilgi(k, [uid])[uid]; c.commit()
    base = dict(ad=e["ad"], kategori_id=kid, birim=e["birim"], koli_ici=e.get("koli_ici"), aktif=True,
                fatura_birim=None if e["fatura_birim"] == e["birim"] else e["fatura_birim"], sayim_ici=e.get("sayim_ici"), fatura_ici=e.get("fatura_ici"))
    base.update(kw)
    return h(lambda: U.urun_duzelt(uid, U.UrunBody(**base), "j"))
r1 = duzelt(eld, birim="kutu", sayim_ici=100)
t("K4", "hareketli üründe birim değişikliği → 409 (eski kilit aynen)", isinstance(r1, tuple) and r1[0] == 409, str(r1))
r2 = duzelt(eld, birim="kutu", sayim_ici=100, etiket_duzelt=True, sebep="x")
t("K5", "etiket düzeltme sebepsiz → 400", isinstance(r2, tuple) and r2[0] == 400, str(r2))
r3 = duzelt(eld, birim="kutu", sayim_ici=100, etiket_duzelt=True, sebep="defter zaten kutu sayıyordu (sahip 19.12)", teyit=True)
e2 = U.urun_bilgi(k, [eld])[eld]; c.commit()
k.execute("SELECT alan FROM ey_urun_iz WHERE urun_id=%s", (eld,)); izler = {x["alan"] for x in k.fetchall()}; c.commit()
t("K6", "etiket düzeltme: kutu ×100, teyitli, iz 'etiket_duzelt', defter (11) dokunulmadı", r3.get("ok") and e2["birim"] == "kutu" and e2["sayim_ici"] == 100
  and e2["birim_teyit"] and "etiket_duzelt" in izler and D._bakiyeler(k, yeni=True).get((eld, "depo:sube-tema")) == 11, f"{r3} · {e2['girisler']}")
c.commit()
r4 = duzelt(bardak, koli_ad="kutu")
e3 = U.urun_bilgi(k, [bardak])[bardak]; c.commit()
t("K7", "birim/çevrim alanı değişince teyit düşer (açık teyit yoksa)", r4.get("ok") and e3["koli_ad"] == "kutu" and not e3["birim_teyit"], str(r4))
t("K8", "ambalaj adı geçersiz → 400 · birimle aynı → 400", duzelt(bardak, koli_ad="çuval")[0] == 400 and duzelt(bardak, koli_ad="adet")[0] == 400)
duzelt(bardak, koli_ad="fişek", teyit=True)
# SAYIM (TEK yol: sayim_yaz) — birimli
r = D.sayim_yaz(k, konum="depo:sube-tema", satirlar=[{"urun_id": kapak, "miktar": [{"birim": "tane", "adet": 17400}]},
                                                    {"urun_id": bardak, "miktar": [{"birim": "fişek", "adet": 3}, {"birim": "adet", "adet": 12}]},
                                                    {"urun_id": eld, "miktar": [{"birim": "kutu", "adet": 10}]}], kim="t", tur="sayim"); c.commit()
ky = {x["urun_id"]: x for x in r["kayit"]}
t("S1", "Tema 18.12 vakası: 17.400 TANE kapak → 174 fişek (birim kutusunda tane yazılabildiği için)", ky[kapak]["sayilan"] == 174, str(ky[kapak]))
t("S2", "bardak 3 fişek + 12 adet → 162 · eldiven 10 kutu → 10 · iz 'giris' saklı", ky[bardak]["sayilan"] == 162 and ky[eld]["sayilan"] == 10
  and ky[bardak].get("giris") == [{"birim": "fişek", "adet": 3}, {"birim": "adet", "adet": 12}])
t("S3", "250 tane kapak → 400 (2,5 fişek — sessiz yuvarlama yok)", h(lambda: D.sayim_yaz(k, konum="depo:sube-tema", satirlar=[{"urun_id": kapak, "miktar": [{"birim": "tane", "adet": 250}]}], kim="t"))[0] == 400)
c.rollback()
t("S4", "eldivene 'adet' birimi artık yok → 400", h(lambda: D.sayim_yaz(k, konum="depo:sube-tema", satirlar=[{"urun_id": eld, "miktar": [{"birim": "adet", "adet": 100}]}], kim="t"))[0] == 400)
c.rollback()
t("S5", "eldiven 100 TANE → 1 kutu", D.sayim_yaz(k, konum="depo:sube-zafer", satirlar=[{"urun_id": eld, "miktar": [{"birim": "tane", "adet": 100}]}], kim="t")["kayit"][0]["sayilan"] == 1)
c.rollback()
r = D.sayim_yaz(k, konum="depo:sube-koycegiz", satirlar=[{"urun_id": kapak, "sayilan": 3}], kim="t"); c.rollback()
t("S6", "eski istemci (yalnız sayı) = sayım birimi (geçiş)", r["kayit"][0]["sayilan"] == 3)
t("S7", "ikisi birden gelir ve tutmazsa → 400", h(lambda: D.sayim_yaz(k, konum="depo:sube-tema", satirlar=[{"urun_id": kapak, "sayilan": 5, "miktar": [{"birim": "fişek", "adet": 4}]}], kim="t"))[0] == 400)
c.rollback()
print("SONUÇ:", "HEPSİ GEÇTİ" if all(T) else f"{T.count(False)} BAŞARISIZ")
