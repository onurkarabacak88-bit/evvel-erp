"""ADIM 181 · BİRİMLİ GİRİŞ (2) — GERÇEK PostgreSQL: Ürün Aç / Fire kalemleri (panel _kalemler) · sipariş öncesi çevrim (_birimli) ·
merkez sevk (sevk_yaz miktar) · fatura fiyatı başka birimde (kalem_fiyat_yaz: tane fiyatı → paket fiyatı) · yanlış birim → 400."""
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
for t_ in ("ey_urun", "ey_urun_kategori", "ey_urun_iz", "ey_urun_surum", "ey_stok_hareket", "ey_stok_sayim"):
    k0.execute(f"DROP TABLE IF EXISTS {t_} CASCADE")
import evvel_yeni_urun_api as U, evvel_yeni_depo_api as D, evvel_yeni_panel_api as P
from fastapi import HTTPException
T = []
def t(no, ad, kosul, bilgi=""): T.append(bool(kosul)); print(f"{'✅' if kosul else '❌'} {no} | {ad} | {bilgi}")
def h(f):
    try: return f()
    except HTTPException as e: return (e.status_code, e.detail)
U._hazirla()
c = psycopg2.connect(cursor_factory=psycopg2.extras.RealDictCursor, **_B0); k = c.cursor()
kid = str(uuid.uuid4()); k.execute("INSERT INTO ey_urun_kategori (id, ad, aktif, sira) VALUES (%s,'Sarf',TRUE,1)", (kid,))
pec = U.urun_olustur(k, kid, "Baskılı Peçete", "t", birim="paket", fatura_birim="adet", sayim_ici=50, koli_ici=20)["id"]
k.execute("UPDATE ey_urun SET koli_ad='koli' WHERE id=%s", (pec,))
su = U.urun_olustur(k, kid, "Su", "t", birim="adet", koli_ici=12)["id"]; k.execute("UPDATE ey_urun SET koli_ad='koli' WHERE id=%s", (su,))
c.commit()
# (1) Ürün Aç / Fire kalemleri
kal = P._kalemler(k, [P.Kalem(urun_id=pec, miktar=[{"birim": "tane", "adet": 100}]), P.Kalem(urun_id=su, miktar=[{"birim": "koli", "adet": 1}])]); c.rollback()
kd = {x["urun_id"]: x for x in kal}
t("A1", "Ürün Aç: 100 tane peçete → 2 paket · 1 koli su → 12 adet · iz 'giris'", kd[pec]["adet"] == 2 and kd[su]["adet"] == 12 and kd[pec]["giris"] == [{"birim": "tane", "adet": 100}], str(kal))
t("A2", "Ürün Aç: 30 tane peçete → 400 (0,6 paket)", h(lambda: P._kalemler(k, [P.Kalem(urun_id=pec, miktar=[{"birim": "tane", "adet": 30}])]))[0] == 400); c.rollback()
t("A3", "eski istemci (adet sayısı) aynen", P._kalemler(k, [P.Kalem(urun_id=pec, adet=3)])[0]["adet"] == 3); c.rollback()
t("A4", "ne adet ne miktar → 400", h(lambda: P._kalemler(k, [P.Kalem(urun_id=pec)]))[0] == 400); c.rollback()
# (2) sipariş / kabul ön çevrimi
sat = [{"urun_id": su, "adet": None, "miktar": [{"birim": "koli", "adet": 2}, {"birim": "adet", "adet": 5}]}]
P._birimli(k, sat, "adet"); c.rollback()
t("B1", "sipariş: 2 koli + 5 adet su → 29", sat[0]["adet"] == 29 and "miktar" not in sat[0], str(sat))
# (3) merkez sevk
import evvel_yeni_tanim_api as TA
TA.subeler = lambda cur: [{"id": "sube-tema"}, {"id": "sube-zafer"}]
D.depo_hazirla(k); c.commit()
r = h(lambda: D.sevk_yaz(k, kaynak_sube="sube-tema", hedef_sube="sube-zafer", kalemler=[{"urun_id": su, "miktar": [{"birim": "koli", "adet": 3}]}],
                         kim="t", istek_id="ist-" + uuid.uuid4().hex[:12]))
ozet = r.get("kalemler") if isinstance(r, dict) else None
t("C1", "sevk: 3 koli su → 36 adet yazıldı", isinstance(r, dict) and any(x.get("adet") == 36 for x in (ozet or r.get("ozet") or [])), str(r)[:300])
c.rollback()
t("C2", "sevk: bilinmeyen birim → 400", h(lambda: D.sevk_yaz(k, kaynak_sube="sube-tema", hedef_sube="sube-zafer", kalemler=[{"urun_id": su, "miktar": [{"birim": "kasa", "adet": 1}]}],
                                                          kim="t", istek_id="ist-" + uuid.uuid4().hex[:12]))[0] == 400); c.rollback()
print("SONUÇ:", "HEPSİ GEÇTİ" if all(T) else f"{T.count(False)} BAŞARISIZ")
# (4) fatura fiyatı başka birimde → sayım birimine çevrilir (Baskılı Peçete 0,25 ₺/tane = 12,50 ₺/paket)
import evvel_yeni_toptanci_api as TP
TP.toptanci_hazirla(k); c.commit()
k.execute("SELECT column_name, is_nullable, column_default, data_type FROM information_schema.columns WHERE table_name='ey_toptanci_teslim'")
kol = {x["column_name"]: x for x in k.fetchall()}
v = {"id": "tt-" + uuid.uuid4().hex[:10], "toptanci_id": "top-1", "tarih": date.today(), "kalemler": json.dumps([{"urun_id": pec, "adet": 20}]),
     "kesin_tutar": 25000, "iptal": False}
for col, x in kol.items():
    if col not in v and x["is_nullable"] == "NO" and x["column_default"] is None:
        v[col] = False if x["data_type"] == "boolean" else (0 if x["data_type"] in ("integer", "bigint", "numeric") else (datetime.now() if "time" in x["data_type"] else "t"))
k.execute(f"INSERT INTO ey_toptanci_teslim ({', '.join(v)}) VALUES ({', '.join(['%s'] * len(v))})", tuple(v.values())); c.commit()
TP._is_gunu = lambda: date.today()
r = h(lambda: TP.kalem_fiyat_yaz(k, v["id"], TP.KalemFiyatBody(fiyatlar=[TP.KalemFiyat(urun_id=pec, birim="0,25", fiyat_birimi="tane")]), "t", dene=True))
p0 = (r.get("plan") or [{}])[0] if isinstance(r, dict) else {}
t("F1", "fatura 0,25 ₺/TANE → 12,50 ₺/paket; Σ 20 paket × 12,50 = 250 ₺ = kesin tutar (mutabakat tutar)", isinstance(r, dict) and p0.get("birim") == 12.5
  and p0.get("girilen") == {"birim": "tane", "fiyat": 0.25} and r["mutabakat"]["tutuyor"], str(r)[:400])
c.rollback()
r2 = h(lambda: TP.kalem_fiyat_yaz(k, v["id"], TP.KalemFiyatBody(fiyatlar=[TP.KalemFiyat(urun_id=pec, birim="0,25")]), "t", dene=True))
t("F2", "aynı 0,25 birimsiz (= paket fiyatı sanılır) → kesin tutarla tutmaz → 409 (yanlış birim yakalanır)", isinstance(r2, tuple) and r2[0] == 409, str(r2)[:200])
c.rollback()
r3 = h(lambda: TP.kalem_fiyat_yaz(k, v["id"], TP.KalemFiyatBody(fiyatlar=[TP.KalemFiyat(urun_id=pec, birim="250", fiyat_birimi="koli")]), "t", dene=True))
p3 = (r3.get("plan") or [{}])[0] if isinstance(r3, dict) else {}
t("F3", "koli fiyatı 250 ₺ (20 paket) → 12,50 ₺/paket", isinstance(r3, dict) and p3.get("birim") == 12.5, str(r3)[:300])
c.rollback()
t("F4", "ürünün olmayan birimi → 400", h(lambda: TP.kalem_fiyat_yaz(k, v["id"], TP.KalemFiyatBody(fiyatlar=[TP.KalemFiyat(urun_id=pec, birim="1", fiyat_birimi="kasa")]), "t", dene=True))[0] == 400)
c.rollback()
print("SONUÇ (fatura):", "HEPSİ GEÇTİ" if all(T) else f"{T.count(False)} BAŞARISIZ")
