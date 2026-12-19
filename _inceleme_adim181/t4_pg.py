"""ADIM 181 · 2. TUR — Codex 1. tur bulguları GERÇEK PostgreSQL ile: P1-1 kesir/bool/eksi · P2-2 çevrilmiş üst sınır · P2-1 çelişen ikili (sevk/telefon)
· P1-3 katalog ↔ sayım kilidi (iki bağlantı) · P1-4 son yazım GÜNCEL katalogla girişten · P2-4 koli faturası tane içini korur · P2-5 etiket düzeltme
fatura kilidi · P2-6 teyit korunur · P2-8 oluşturmada ambalaj adı."""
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
kid = str(uuid.uuid4()); k.execute("INSERT INTO ey_urun_kategori (id, ad, aktif, sira) VALUES (%s,'Sarf',TRUE,1)", (kid,))
pec = U.urun_olustur(k, kid, "Baskılı Peçete", "t", birim="paket", fatura_birim="adet", sayim_ici=50, koli_ici=20, koli_ad="koli")["id"]
c.commit()
bil = lambda uid: (U.urun_bilgi(k, [uid])[uid])
u = bil(pec); c.commit()
# P1-1
for no, p in (("1,9", [{"birim": "paket", "adet": 1.9}]), ("'1.9'", [{"birim": "paket", "adet": "1.9"}]), ("True", [{"birim": "paket", "adet": True}]),
              ("-0,3", [{"birim": "paket", "adet": -0.3}]), ("'abc'", [{"birim": "paket", "adet": "abc"}])):
    t("P1-1", f"{no} → 400", h(lambda: U.miktar_cevir(u, p))[0] == 400, str(h(lambda: U.miktar_cevir(u, p))))
t("P1-1b", "'12' metni (tam) kabul · 12,0 kabul", U.miktar_cevir(u, [{"birim": "paket", "adet": "12"}]) == 12 and U.miktar_cevir(u, [{"birim": "paket", "adet": "12,0"}]) == 12)
t("P1-1c", "eski 'abc' + birimli → 400 (ValueError sızmaz)", h(lambda: U.satir_miktari(u, {"sayilan": "abc", "miktar": [{"birim": "paket", "adet": 3}]}, "sayilan"))[0] == 400)
# P2-2
t("P2-2", "100.000 paket → 400 (çevrilmiş toplam sınırı)", h(lambda: U.miktar_cevir(u, [{"birim": "paket", "adet": 100000}]))[0] == 400)
t("P2-2b", "99.999 paket kabul · 4.999.950 tane = 99.999 paket kabul", U.miktar_cevir(u, [{"birim": "paket", "adet": 99999}]) == 99999
  and U.miktar_cevir(u, [{"birim": "tane", "adet": 4999950}]) == 99999)
# P2-1 sevk
import evvel_yeni_tanim_api as TA
TA.subeler = lambda cur: [{"id": "sube-tema"}, {"id": "sube-zafer"}]
D.depo_hazirla(k); c.commit()
r = h(lambda: D.sevk_yaz(k, kaynak_sube="sube-tema", hedef_sube="sube-zafer", kalemler=[{"urun_id": pec, "adet": 3, "miktar": [{"birim": "paket", "adet": 2}]}],
                         kim="t", istek_id="ist-" + uuid.uuid4().hex[:12]))
t("P2-1", "sevk: eski adet 3 + birimli 2 → 400", isinstance(r, tuple) and r[0] == 400, str(r)); c.rollback()
# P2-4 koli faturası tane içini korur
t("P2-4", "_cevrim(paket, koli 12, fatura koli, tane 100) → tane 100 korunur, fatura_ici 12", U._cevrim("paket", 12, "koli", 100, None) == ("koli", 100, 12))
t("P2-4b", "fatura tane: tane içi şart", h(lambda: U._cevrim("paket", None, "adet", None, None))[0] == 400 and U._cevrim("paket", None, "adet", 50, None) == ("adet", 50, None))
t("P2-4c", "birim_maliyet: koli faturası 250 ₺ / 20 = 12,5 · tane faturası 0,25 × 50 = 12,5",
  float(U.birim_maliyet({"birim": "paket", "fatura_birim": "koli", "fatura_ici": 20, "sayim_ici": 50}, 250)) == 12.5
  and float(U.birim_maliyet({"birim": "paket", "fatura_birim": "adet", "sayim_ici": 50}, "0.25")) == 12.5)
# P2-8
t("P2-8", "oluştururken ambalaj adı = sayım birimi → 400", h(lambda: U.urun_olustur(k, kid, "Kötü", "t", birim="paket", koli_ici=12, koli_ad="paket"))[0] == 400); c.rollback()
# P2-5 / P2-6 — etiket düzeltme fatura kilidi, teyit korunur
eld = U.urun_olustur(k, kid, "Eldiven", "t", birim="adet", fatura_birim="kutu", fatura_ici=2, birim_teyit=True)["id"]; c.commit()
D._yaz(k, [("g1", "giris", eld, "Eldiven", 11, "dışarı:toptanci", "depo:sube-tema", date(2026, 11, 27), datetime(2026, 11, 27), "t", "", "g1")], yeni=True); c.commit()
def duzelt(uid, **kw):
    e = bil(uid); c.commit()
    base = dict(ad=e["ad"], kategori_id=kid, birim=e["birim"], koli_ici=e.get("koli_ici"), aktif=True,
                fatura_birim=None if e["fatura_birim"] == e["birim"] else e["fatura_birim"], sayim_ici=e.get("sayim_ici"), fatura_ici=e.get("fatura_ici"))
    base.update(kw)
    return h(lambda: U.urun_duzelt(uid, U.UrunBody(**base), "j"))
r = duzelt(eld, birim="kutu", sayim_ici=100, fatura_birim=None, fatura_ici=None, etiket_duzelt=True, sebep="defter zaten kutu sayıyordu")
t("P2-5", "etiket düzeltmede fatura çevrimi (1 kutu = 2) değişiyorsa → 409", isinstance(r, tuple) and r[0] in (409,), str(r)); c.rollback()
pec2 = U.urun_olustur(k, kid, "Kalem", "t", birim="adet", birim_teyit=True)["id"]; c.commit()
r = duzelt(pec2, ad="Tükenmez Kalem")
e2 = bil(pec2); c.commit()
t("P2-6", "teyitli üründe yalnız ad değişince teyit KORUNUR (teyit gönderilmedi)", r.get("ok") and e2["birim_teyit"], str(r))
# P1-3 — kilit: sayım işlemi katalog satırını okuyup kilitlerken düzeltme bekler
ca = psycopg2.connect(cursor_factory=psycopg2.extras.RealDictCursor, **_B0); ka = ca.cursor()
r1 = D.sayim_yaz(ka, konum="depo:sube-zafer", satirlar=[{"urun_id": pec, "miktar": [{"birim": "tane", "adet": 100}]}], kim="t")   # kilit tutuluyor (commit yok)
olay = {}
def guncelle():
    t0 = time.time(); olay["r"] = duzelt(pec, sayim_ici=100, fatura_birim="adet", teyit=True); olay["sure"] = time.time() - t0
th = threading.Thread(target=guncelle); th.start(); time.sleep(1.0)
bekliyor = th.is_alive()
ca.commit(); th.join()
t("P1-3", "sayım işlemi bitene dek katalog düzeltmesi BEKLER (sonra yeni katsayı)", bekliyor and olay["sure"] >= 0.9 and r1["kayit"][0]["sayilan"] == 2,
  f"bekledi={bekliyor} süre={olay.get('sure', 0):.2f}s sayılan={r1['kayit'][0]['sayilan']}")
u2 = bil(pec); c.commit()
t("P1-3b", "düzeltme sonrası 100 tane = 1 paket (yeni katsayı)", U.miktar_cevir(u2, [{"birim": "tane", "adet": 100}]) == 1)
# P1-4 — son yazım girişten GÜNCEL katalogla: eski saklı sayilan (2) yerine giriş (100 tane) → 1
k.execute("DELETE FROM ey_stok_sayim"); c.commit()
P._personel = lambda cur, s, p: {"id": "p1", "ad": "Test"}
P._calistir = lambda sube_id, anahtar, is_, tur=None, govde=None: (lambda cc: (is_(cc[1], {"gun": date.today()}), cc[0].commit())[0])(
    (lambda c_: (c_, c_.cursor()))(psycopg2.connect(cursor_factory=psycopg2.extras.RealDictCursor, **_B0)))
gv = P.UrunSayimBody(personel_id="p1", konum="depo:sube-koycegiz", urunler=[{"id": pec, "ad": "Baskılı Peçete"}],
                     sayilan={pec: 2}, giris={pec: [{"birim": "tane", "adet": 100}]}, kapsam="kirmizi", oid="o-" + uuid.uuid4().hex[:8])
r = h(lambda: P.urun_sayim_yaz("sube-koycegiz", gv))
k.execute("SELECT satirlar FROM ey_stok_sayim WHERE konum='depo:sube-koycegiz'"); s_ = k.fetchone(); c.commit()
sat = (s_ or {}).get("satirlar") or []
sat = json.loads(sat) if isinstance(sat, str) else sat
t("P1-4", "telefon/QR son yazım: saklı 2 değil, giriş 100 tane GÜNCEL katalogla = 1 paket; iz 'giris' son kayıtta", bool(sat) and sat[0]["sayilan"] == 1
  and sat[0].get("giris") == [{"birim": "tane", "adet": 100}], f"{r} · {sat}")
print("SONUÇ:", "HEPSİ GEÇTİ" if all(T) else f"{T.count(False)} BAŞARISIZ")
