"""GERÇEK PostgreSQL + GERÇEK urun_ac_retleri (yeni kod). Tablo şeması panel kodundaki CREATE TABLE ile aynı."""
import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_REPO = _os.environ.get("EVVEL_REPO", _os.path.dirname(_HERE))
_ESKI = _os.environ.get("ESKI_DIR", "/tmp/eski")   # eski sürüm: git show 5b1443ae:<dosya> > $ESKI_DIR/<dosya>
import sys, json, types
from datetime import date
sys.path.insert(0, _REPO)
import psycopg2, psycopg2.extras
conn = psycopg2.connect(host=_os.environ.get("PGHOST", "/tmp/pgsim"), port=int(_os.environ.get("PGPORT", "55432")), user="postgres", dbname="postgres", cursor_factory=psycopg2.extras.RealDictCursor)
conn.autocommit = True; cur = conn.cursor()
cur.execute("DROP TABLE IF EXISTS ey_panel_deneme")
cur.execute("""CREATE TABLE ey_panel_deneme (id TEXT PRIMARY KEY, sube_id TEXT NOT NULL, tur TEXT NOT NULL, is_gunu DATE NOT NULL, istek_id TEXT,
  personel_id TEXT, govde JSONB NOT NULL DEFAULT '{}'::jsonb, sonuc TEXT NOT NULL DEFAULT 'bekliyor', sebep TEXT,
  zaman TIMESTAMPTZ NOT NULL DEFAULT NOW(), islendi BOOLEAN NOT NULL DEFAULT FALSE, isleyen TEXT, uyarilar JSONB, goruldu TEXT)""")
L = "lak"; S_ = "su"
rows = [
 ("1", "sube-zafer", "urun_ac", "2026-12-16", "i1", "ibo", [{"urun_id": L, "adet": 12}], "ret", "gün değişti — tablette 2026-12-15 günü girilmişti", "2026-12-16 14:05+03"),
 ("2", "sube-zafer", "urun_ac", "2026-12-16", "i2", "ibo", [{"urun_id": L, "adet": 12}, {"urun_id": S_, "adet": 24}], "ret", "PIN hatalı", "2026-12-16 15:00+03"),
 ("3", "sube-zafer", "urun_ac", "2026-12-16", "i2", "ibo", [{"urun_id": L, "adet": 12}, {"urun_id": S_, "adet": 24}], "ok", None, "2026-12-16 15:01+03"),
 ("4", "sube-zafer", "urun_ac", "2026-12-16", "i4", "gokce", [{"urun_id": S_, "adet": 12}], "hata", "deadlock", "2026-12-16 16:00+03"),
 ("5", "sube-zafer", "fire", "2026-12-16", "i5", "gokce", [{"urun_id": L, "adet": 1}], "ret", "PIN hatalı", "2026-12-16 16:10+03"),
 ("6", "sube-zafer", "urun_ac", "2026-11-01", "i6", "gokce", [{"urun_id": L, "adet": 12}], "ret", "eski", "2026-11-01 10:00+03"),
 ("7", "sube-koycegiz", "urun_ac", "2026-12-16", "i2", "x", [{"urun_id": L, "adet": 12}], "ret", "Gün kapandı", "2026-12-16 23:59+03"),
 ("8", "sube-zafer", "urun_ac", "2026-12-17", None, "gokce", [{"urun_id": L, "adet": 6}], "ret", "QR", "2026-12-17 09:00+03"),
 ("9", "sube-zafer", "urun_ac", "2026-12-17", "i9", "gokce", {"bozuk": True}, "ret", "bozuk gövde", "2026-12-17 09:30+03"),
 # 'gün değişti' GERÇEK biçimi: is_gunu = tabletin ESKİ günü (15.12), zaman = yeni gün → 16.12 satırında görünmeli
 ("10", "sube-zafer", "urun_ac", "2026-12-15", "i10", "ibo", [{"urun_id": L, "adet": 12}], "ret", "gün değişti — tablette 2026-12-15 günü girilmişti", "2026-12-16 10:00+03"),
 # gece 01:30 → önceki iş günü (16.12)
 ("11", "sube-zafer", "urun_ac", "2026-12-16", "i11", "gokce", [{"urun_id": S_, "adet": 12}], "ret", "Gün kapandı", "2026-12-17 01:30+03"),
]
for r in rows:
    cur.execute("INSERT INTO ey_panel_deneme (id,sube_id,tur,is_gunu,istek_id,personel_id,govde,sonuc,sebep,zaman) VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s)",
                (r[0], r[1], r[2], r[3], r[4], r[5], json.dumps(r[6] if isinstance(r[6], dict) else {"kalemler": r[6]}), r[7], r[8], r[9]))
import contextlib, re as _re
@contextlib.contextmanager
def _savepoint(cur, ad="sp"):   # database.savepoint ile AYNI davranış
    ad = _re.sub(r"[^a-zA-Z0-9_]", "", ad)[:40] or "sp"; cur.execute(f"SAVEPOINT {ad}")
    try: yield
    except Exception:
        cur.execute(f"ROLLBACK TO SAVEPOINT {ad}"); cur.execute(f"RELEASE SAVEPOINT {ad}"); raise
    else: cur.execute(f"RELEASE SAVEPOINT {ad}")
db = types.ModuleType("database"); db.db = None; db.savepoint = _savepoint; sys.modules["database"] = db
ts = types.ModuleType("tr_saat"); ts.bugun_tr = lambda: date(2026, 12, 18); sys.modules["tr_saat"] = ts
tn = types.ModuleType("evvel_yeni_tanim_api"); tn.secim_listeleri = lambda c: {"personel": [{"id": "ibo", "ad": "İBRAHİM GÖKKAYA"}, {"id": "gokce", "ad": "GÖKÇE DEĞİRMENCİ"}]}
sys.modules["evvel_yeni_tanim_api"] = tn
import importlib.util
sp = importlib.util.spec_from_file_location("pnl", _os.path.join(_REPO, "evvel_yeni_panel_api.py"))
P = importlib.util.module_from_spec(sp)
try:
    sp.loader.exec_module(P)
except Exception as e:
    print("modül yüklenemedi:", e); raise
cur.execute("DROP TABLE IF EXISTS ey_personel"); cur.execute("CREATE TABLE ey_personel (id TEXT PRIMARY KEY, ad TEXT NOT NULL)")
cur.execute("INSERT INTO ey_personel VALUES ('ibo','İBRAHİM GÖKKAYA'), ('gokce','GÖKÇE DEĞİRMENCİ')")
conn.autocommit = False   # gerçek uçta olduğu gibi işlem içinde
r = P.urun_ac_retleri(cur, date(2026, 12, 4), date(2026, 12, 18))
for k, v in sorted(r.items()):
    for d in v: print(f"  {k[0]} · {k[1]} · {k[2]} → {d}")
beklenen = {("sube-zafer","2026-12-16","lak"): 2, ("sube-zafer","2026-12-16","su"): 2, ("sube-koycegiz","2026-12-16","lak"): 1, ("sube-zafer","2026-12-17","lak"): 1}
gercek = {k: len(v) for k, v in r.items()}
print("BEKLENEN:", beklenen == gercek, "| gerçek:", gercek)
print("  - #2 PIN hatası aynı istekle sonra OK → gizlendi:", not any(d["sebep"] == "PIN hatalı" for v in r.values() for d in v))
print("  - Köyceğiz'de aynı istek_id 'i2' (başka şube) → gizlenmedi:", ("sube-koycegiz","2026-12-16","lak") in r)
print("  - fire türü dahil değil, 01.11 aralık dışı, bozuk gövde atlandı, istek_id NULL ret gösterildi")
