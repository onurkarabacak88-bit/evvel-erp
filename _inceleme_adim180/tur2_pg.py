"""ADIM 180 · 2. TUR — urun_ac_retleri GERÇEK PostgreSQL: Codex X18–X27 + savepoint (personel tablosu yokken işlem zehirlenmesin)."""
import os as _os, sys, json, types, contextlib, re
from datetime import date
_HERE = _os.path.dirname(_os.path.abspath(__file__)); _REPO = _os.environ.get("EVVEL_REPO", _os.path.dirname(_HERE)); sys.path.insert(0, _REPO)
import psycopg2, psycopg2.extras
@contextlib.contextmanager
def savepoint(cur, ad="sp"):   # database.savepoint ile AYNI davranış
    ad = re.sub(r"[^a-zA-Z0-9_]", "", ad)[:40] or "sp"; cur.execute(f"SAVEPOINT {ad}")
    try: yield
    except Exception:
        cur.execute(f"ROLLBACK TO SAVEPOINT {ad}"); cur.execute(f"RELEASE SAVEPOINT {ad}"); raise
    else: cur.execute(f"RELEASE SAVEPOINT {ad}")
db = types.ModuleType("database"); db.db = None; db.savepoint = savepoint; sys.modules["database"] = db
ts = types.ModuleType("tr_saat"); ts.bugun_tr = lambda: date(2026, 12, 18); sys.modules["tr_saat"] = ts
import importlib.util
sp = importlib.util.spec_from_file_location("pnl", _os.path.join(_REPO, "evvel_yeni_panel_api.py")); P = importlib.util.module_from_spec(sp); sp.loader.exec_module(P)
conn = psycopg2.connect(host=_os.environ.get("PGHOST", "/tmp/pgsim"), port=int(_os.environ.get("PGPORT", "55432")), user="postgres", dbname="postgres",
                        cursor_factory=psycopg2.extras.RealDictCursor)
cur = conn.cursor()   # autocommit KAPALI — tek işlem (zehirlenme sınaması)
cur.execute("DROP TABLE IF EXISTS ey_panel_deneme; DROP TABLE IF EXISTS ey_personel")
cur.execute("""CREATE TABLE ey_panel_deneme (id TEXT PRIMARY KEY, sube_id TEXT NOT NULL, tur TEXT NOT NULL, is_gunu DATE NOT NULL, istek_id TEXT,
  personel_id TEXT, govde JSONB NOT NULL DEFAULT '{}'::jsonb, sonuc TEXT NOT NULL DEFAULT 'bekliyor', sebep TEXT,
  zaman TIMESTAMPTZ NOT NULL DEFAULT NOW(), islendi BOOLEAN NOT NULL DEFAULT FALSE, isleyen TEXT, uyarilar JSONB, goruldu TEXT)""")
n = [0]
def ekle(sube, isg, istek, kal, sonuc, sebep, zaman, pid="ibo", tur="urun_ac"):
    n[0] += 1
    cur.execute("INSERT INTO ey_panel_deneme (id,sube_id,tur,is_gunu,istek_id,personel_id,govde,sonuc,sebep,zaman) VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s)",
                (str(n[0]), sube, tur, isg, istek, pid, json.dumps({"kalemler": [{"urun_id": u, "adet": a} for u, a in kal]}), sonuc, sebep, zaman))
Z = "sube-zafer"
ekle(Z, "2026-12-16", "a18", [("su", 12)], "ret", "X18 01:59:59", "2026-12-17 01:59:59+03")
ekle(Z, "2026-12-17", "a19", [("su", 12)], "ret", "X19 02:00", "2026-12-17 02:00:00+03")
ekle(Z, "2026-12-16", None, [("lak", 12)], "ret", "X20 NULL ret", "2026-12-16 10:00+03"); ekle(Z, "2026-12-16", None, [("lak", 12)], "ok", None, "2026-12-16 10:05+03")
ekle(Z, "2026-12-16", "a21", [("lak", 12)], "ret", "X21 başka şube başarı", "2026-12-16 11:00+03"); ekle("sube-tema", "2026-12-16", "a21", [("lak", 12)], "ok", None, "2026-12-16 11:05+03")
ekle(Z, "2026-12-16", "a22", [("su", 12)], "ret", "X22 su ret", "2026-12-16 12:00+03"); ekle(Z, "2026-12-16", "a22", [("lak", 12)], "ok", None, "2026-12-16 12:01+03")
ekle(Z, "2026-12-16", "a23", [("su", 12)], "ret", "X23 12 ret", "2026-12-16 13:00+03"); ekle(Z, "2026-12-16", "a23", [("su", 1)], "ok", None, "2026-12-16 13:01+03")
ekle(Z, "2026-12-16", "a24", [("lak", 6)], "ok", None, "2026-12-16 14:00+03"); ekle(Z, "2026-12-16", "a24", [("lak", 6)], "ret", "X24 başarıdan SONRA ret", "2026-12-16 14:30+03")
ekle(Z, "2026-12-15", "a25", [("su", 24)], "ret", "X25 tablet 15.12, gönderim 17.12", "2026-12-17 12:00+03")
ekle(Z, "2026-12-16", "a27", [("lak", 12)], "ret", "X27 ret", "2026-12-16 15:00+03"); ekle(Z, "2026-12-16", "a27", [("lak", 12)], "ok_uyarili", None, "2026-12-16 15:01+03")
ekle(Z, "2026-12-16", "a28", [("lak", 12)], "ret", "fire", "2026-12-16 16:00+03", tur="fire")
def bul(r, sebep): return [(k, d) for k, v in r.items() for d in v if d["sebep"].startswith(sebep)]
TEST = []
def t(no, ad, kosul, bilgi=""): TEST.append(kosul); print(f"{'✅' if kosul else '❌'} {no} | {ad} | {bilgi}")
# ey_personel YOK → ad '?' ama işlem zehirlenmemeli
r = P.urun_ac_retleri(cur, date(2026, 12, 16), date(2026, 12, 17))
cur.execute("SELECT 1 AS bir"); t("SP", "personel tablosu yokken işlem zehirlenmedi (sonraki sorgu çalıştı)", cur.fetchone()["bir"] == 1, "adlar '?'")
t("X18", "01:59:59 → 16.12", [k[1] for k, _ in bul(r, "X18")] == ["2026-12-16"])
t("X19", "02:00 → 17.12", [k[1] for k, _ in bul(r, "X19")] == ["2026-12-17"])
t("X20", "NULL istek: ret görünür (NULL'lar birbirini kapatmaz)", len(bul(r, "X20")) == 1)
t("X21", "başka şubede aynı istek başarısı Zafer reddini gizlemez", len(bul(r, "X21")) == 1)
t("X22", "su reddi → aynı istekle SÜT başarısı: su reddi GÖRÜNÜR", len(bul(r, "X22")) == 1, str([k for k, _ in bul(r, "X22")]))
x23 = bul(r, "X23"); t("X23", "12 ret → 1 başarı: ret görünür + 'sonra yalnız 1 adet kaydedildi'", len(x23) == 1 and "yalnız 1 adet" in x23[0][1]["sebep"], x23[0][1]["sebep"] if x23 else "")
t("X24", "başarıdan SONRA gelen ret görünür", len(bul(r, "X24")) == 1)
t("X25", "tablet 15.12, gönderim 17.12, sorgu yalnız 17.12 → bulunur", len(bul(P.urun_ac_retleri(cur, date(2026,12,17), date(2026,12,17)), "X25")) == 1)
t("X27", "ret → aynı istek ok_uyarili: gizlenir", len(bul(r, "X27")) == 0)
t("FIRE", "fire türü dahil değil", len(bul(r, "fire")) == 0)
# ey_personel VAR → adlar gelir
cur.execute("CREATE TABLE ey_personel (id TEXT PRIMARY KEY, ad TEXT NOT NULL)"); cur.execute("INSERT INTO ey_personel VALUES ('ibo','İBRAHİM GÖKKAYA')")
r = P.urun_ac_retleri(cur, date(2026, 12, 16), date(2026, 12, 16))
t("AD", "personel adı gelir", bul(r, "X22")[0][1]["personel"] == "İBRAHİM GÖKKAYA")
cur.execute("EXPLAIN SELECT sube_id FROM ey_panel_deneme WHERE tur='urun_ac' AND sonuc IN ('ret','hata') AND zaman >= now() AND zaman < now()")
conn.rollback()
print("SONUÇ:", "HEPSİ GEÇTİ" if all(TEST) else f"{TEST.count(False)} BAŞARISIZ")
