"""ADIM 182 — fiyat izinde fiyatın geldiği teslimin faturası (sahip 19 Ara)."""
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
import evvel_yeni_toptanci_api as TP
for t_ in ("ey_urun_fiyat_gecmis", "ey_urun_fiyat_gecmis_iptal", "ey_toptanci_belge"):
    k0.execute(f"DROP TABLE IF EXISTS {t_} CASCADE")
U._hazirla()
c = psycopg2.connect(cursor_factory=psycopg2.extras.RealDictCursor, **_B0); k = c.cursor()
TP.toptanci_hazirla(k); c.commit()
uid = "u-soda"
def fg(gid, birim, gun, kaynak, tid=None):
    k.execute("INSERT INTO ey_urun_fiyat_gecmis (id, urun_id, tur, toptanci_id, birim, tarih, kaynak, girilen) VALUES (%s,%s,'toptanci','tp-metro',%s,%s,%s,'t')",
              (gid, uid, birim, gun, kaynak))
def belge(bid, tid, sayfa, iptal=False):
    k.execute("INSERT INTO ey_toptanci_belge (id, teslim_id, sayfa, mime, boyut, veri, sha256, kaynak, iptal) VALUES (%s,%s,%s,'image/jpeg',3,%s,'x','merkez',%s)",
              (bid, tid, sayfa, psycopg2.Binary(b"abc"), iptal))
fg("g1", 1220, date(2026, 10, 1), "kesin tutar · teslim tt-aaa")
fg("g2", 1201, date(2026, 11, 13), "fatura · teslim tt-bbb · Metro e-irsaliye 13.11 · elle okundu")
fg("g3", 1250, date(2026, 12, 1), "fatura · teslim tt-ccc")
fg("g4", 1300, date(2026, 12, 5), "elle")
fg("g5", 1310, date(2026, 12, 6), "ilk kopya (fatura · teslim tt-bbb)")
belge("b1", "tt-bbb", 1); belge("b2", "tt-bbb", 2); belge("b3", "tt-ccc", 1, iptal=True); belge("b4", "tt-aaa", 1)
c.commit()
v = TP.fiyat_izi(k, uid); c.commit()
d = {x["tarih"]: x for x in v["degisimler"]}
t("F1", "fatura satırı → teslim_id + 2 sayfa", d["2026-11-13"]["teslim_id"] == "tt-bbb" and d["2026-11-13"]["belge_sayi"] == 2, str(d["2026-11-13"]))
t("F2", "faturası iptal edilmiş teslim → belge_sayi 0 (tıklanmaz)", d["2026-12-01"]["teslim_id"] == "tt-ccc" and d["2026-12-01"]["belge_sayi"] == 0)
t("F3", "kesin tutar satırı → teslim ve belgesi", d["2026-10-01"]["teslim_id"] == "tt-aaa" and d["2026-10-01"]["belge_sayi"] == 1)
t("F4", "elle / ilk kopya → teslim yok (başta olmayan 'teslim' eşleşmez)", d["2026-12-05"]["teslim_id"] is None and d["2026-12-06"]["teslim_id"] is None and d["2026-12-06"]["belge_sayi"] == 0)
s = {x["tarih"]: x for x in v["satirlar"]}
t("F5", "bütün kayıtlarda da aynı alanlar", s["2026-11-13"]["belge_sayi"] == 2 and s["2026-12-05"]["teslim_id"] is None and s["2026-12-01"]["belge_sayi"] == 0)
t("F6", "fiyat değerleri değişmedi (yalnız alan eklendi)", v["guncel"] is not None and d["2026-11-13"]["yeni"] == 12.01 and d["2026-11-13"]["onceki"] == 12.2, str(v["guncel"]))
v0 = TP.fiyat_izi(k, "yok-urun"); c.commit()
t("F7", "geçmişi olmayan ürün → hata yok, belge sorgusu yapılmaz", v0["degisimler"] == [] and v0["satirlar"] == [])
# ── Codex 1. tur P1-1: fatura uçları ayrı izin — fiyat izi 'belge_gorur' der (yol_izinli: istek_karari ile AYNI karar, gözlemsiz)
import evvel_yeni_yetki as Y
TP.merkez_aktor = lambda cur, j: "kisi"
Y.kip_onbellekli = lambda: "zorla"
def kisi(**iz): return {"kid": "k1", "aktif": True, "hata": False, "izinler": iz}
def gorur(k_, kip="zorla"):
    Y.jeton_kisi = lambda j: k_; Y.kip_onbellekli = lambda: kip
    return TP.urun_fiyat_gecmisi(uid, "jeton")["belge_gorur"]
g0 = sum(v["sayi"] for v in Y.GOZLEM.values())
t("X1a", "yalnız toptanci.fiyat → belge_gorur False (düğme yok)", gorur(kisi(**{"toptanci.fiyat": "gor"})) is False)
t("X1b", "yalnız urun.katalog → False", gorur(kisi(**{"urun.katalog": "gor"})) is False)
t("X1c", "toptanci.fiyat + toptanci.liste → True", gorur(kisi(**{"toptanci.fiyat": "gor", "toptanci.liste": "gor"})) is True)
t("X1d", "sahip / ortak giriş (hepsi) → True", gorur({"kid": None, "hepsi": True}) is True)
t("X1e", "gözlem kipinde (kapı engellemiyor) → True", gorur(kisi(**{"toptanci.fiyat": "gor"}), kip="gozlem") is True)
t("X1f", "pasif hesap → False", gorur({**kisi(**{"toptanci.liste": "gor"}), "aktif": False}) is False)
t("X1g", "sormak gözlem sayacına yazmaz", sum(v["sayi"] for v in Y.GOZLEM.values()) == g0, str(sum(v["sayi"] for v in Y.GOZLEM.values()) - g0))
Y.jeton_kisi = lambda j: (_ for _ in ()).throw(RuntimeError("okunamadı"))
t("X1h", "izin okunamazsa → False (bağlantı gösterilmez, hata yok)", TP.urun_fiyat_gecmisi(uid, "jeton")["belge_gorur"] is False)
Y.jeton_kisi = lambda j: kisi(**{"toptanci.fiyat": "gor"}); Y.kip_onbellekli = lambda: "zorla"
t("X1i", "istek_karari aynı karar: belge listesi 403, fiyat izi geçer",
  Y.istek_karari("GET", "/api/evvel-yeni/toptanci/teslim/tt-bbb/belgeler", "j")[0] == 403 and Y.istek_karari("GET", f"/api/evvel-yeni/toptanci/fiyat/{uid}/gecmis", "j") is None)
print("SONUÇ:", "HEPSİ GEÇTİ" if all(T) else f"{T.count(False)} BAŞARISIZ")
