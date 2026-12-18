"""ADIM 180 · 4. TUR — karar tablosu (ey_bar_ac_karar) GERÇEK PostgreSQL + GERÇEK _karar_yaz / _karar_iptal / _ae_yoksaylar.
Codex 4. tur P1-1 (2000 kesmesi) · P1-2 (eşzamanlı kayıp) · geri alma / yeniden işaretleme · okuma hatası işlemi zehirlemez."""
import os as _os, sys, json, types, contextlib, re, threading, time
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
import evvel_yeni_cekirdek as ck
ESKI_LISTE = json.dumps([f"sube-x:2026-12-{(i % 28) + 1:02d}:u{i}" for i in range(2000)])   # ortak ayarda 2000 eski karar
ck.ayar_oku = lambda cur, k, v=None: ESKI_LISTE if k == "bar_ac_eksik_yoksay" else v
import evvel_yeni_bar_api as YB
B = dict(host=_os.environ.get("PGHOST", "/tmp/pgsim"), port=int(_os.environ.get("PGPORT", "55432")), user="postgres", dbname="postgres",
         cursor_factory=psycopg2.extras.RealDictCursor)
c0 = psycopg2.connect(**B); c0.autocommit = True; c0.cursor().execute("DROP TABLE IF EXISTS ey_bar_ac_karar")
T = []
def t(no, ad, kosul, bilgi=""): T.append(kosul); print(f"{'✅' if kosul else '❌'} {no} | {ad} | {bilgi}")
gun = (date.today()).isoformat()   # okuma penceresi CURRENT_DATE - 120 → bugünün tarihi
# P1-1 — 2000 eski karar varken yeni 'ssd' işareti KAYBOLMAZ
c1 = psycopg2.connect(**B); k1 = c1.cursor()
YB._KARAR_HAZIR = False
YB._karar_yaz(k1, "sube-zafer", gun, "su", "ssd", "merkez"); c1.commit()
yok = YB._ae_yoksaylar(k1)
t("P1-1", "2000 eski karar + yeni ssd: işaret okunur", f"ssd:sube-zafer:{gun}:su" in yok and len(yok) >= 2001, f"toplam {len(yok)}")
# P1-2 — iki bağlantı AYNI ANDA farklı ürün işaretler → ikisi de kalır
c2 = psycopg2.connect(**B); c3 = psycopg2.connect(**B)
k2, k3 = c2.cursor(), c3.cursor()
YB._karar_yaz(k2, "sube-zafer", gun, "lak", "ssd", "A")   # A açık işlem
YB._karar_yaz(k3, "sube-zafer", gun, "yy", "ssd", "B")    # B açık işlem (A henüz commit etmedi)
c2.commit(); c3.commit()
yok = YB._ae_yoksaylar(k1); c1.commit()
t("P1-2", "eşzamanlı iki işaret: ikisi de kalır", {f"ssd:sube-zafer:{gun}:lak", f"ssd:sube-zafer:{gun}:yy"} <= yok)
# P1-2b — iki şube aynı anda
YB._karar_yaz(k2, "sube-zafer", gun, "b8", "", "A"); YB._karar_yaz(k3, "sube-tema", gun, "b8", "", "B"); c2.commit(); c3.commit()
yok = YB._ae_yoksaylar(k1); c1.commit()
t("P1-2b", "iki şube eşzamanlı: ikisi de kalır", {f"sube-zafer:{gun}:b8", f"sube-tema:{gun}:b8"} <= yok)
# AYNI satıra eşzamanlı iki yazım: biri bekler, hata yok, tek satır
def yaz_bekle():
    c = psycopg2.connect(**B); k = c.cursor(); YB._karar_yaz(k, "sube-zafer", gun, "su", "ss", "C"); time.sleep(0.5); c.commit(); c.close()
th = threading.Thread(target=yaz_bekle); th.start(); time.sleep(0.1)
YB._karar_yaz(k3, "sube-zafer", gun, "su", "ss", "D"); c3.commit(); th.join()
k1.execute("SELECT count(*) AS n FROM ey_bar_ac_karar WHERE sube_id='sube-zafer' AND urun_id='su' AND tur='ss'"); n = k1.fetchone()["n"]; c1.commit()
t("AYNI", "aynı karar eşzamanlı iki kez: hata yok, tek satır", n == 1, f"satır {n}")
# Geri alma + yeniden işaretleme
r = YB._karar_iptal(k1, "sube-zafer", gun, "su", "ssd", "merkez"); c1.commit()
yok = YB._ae_yoksaylar(k1); c1.commit()
t("GERİ", "ssd geri alındı → okunmaz (iz kalır)", r == 1 and f"ssd:sube-zafer:{gun}:su" not in yok)
r2 = YB._karar_iptal(k1, "sube-zafer", gun, "su", "ssd", "merkez"); c1.commit()
t("GERİ2", "ikinci geri alma: 0 satır (409'a gider)", r2 == 0)
YB._karar_yaz(k1, "sube-zafer", gun, "su", "ssd", "merkez"); c1.commit()
yok = YB._ae_yoksaylar(k1); c1.commit()
k1.execute("SELECT iptal, iptal_kim FROM ey_bar_ac_karar WHERE sube_id='sube-zafer' AND urun_id='su' AND tur='ssd'"); row = k1.fetchone(); c1.commit()
t("YENİDEN", "geri alınan işaret yeniden verilir (tek satır, iptal temizlenir)", f"ssd:sube-zafer:{gun}:su" in yok and row["iptal"] is False and row["iptal_kim"] is None)
# Okuma hatası dış işlemi zehirlemez (karar tablosu kilitli / bozuk sütun benzetimi: tabloyu yeniden adlandır, hazır bayrağı açık)
k1.execute("CREATE TEMP TABLE dis_islem (x int)"); k1.execute("INSERT INTO dis_islem VALUES (42)")
k1.execute("ALTER TABLE ey_bar_ac_karar RENAME TO ey_bar_ac_karar_x")
YB._KARAR_HAZIR = True   # hazırlık atlanır → SELECT patlar
yok = YB._ae_yoksaylar(k1)
k1.execute("SELECT x FROM dis_islem"); x = k1.fetchone()["x"]
t("SP", "karar okuma patlasa da dış işlem sağlam, eski liste döner", x == 42 and len(yok) == 2000, f"dış işlem {x} · liste {len(yok)}")
c1.rollback()
print("SONUÇ:", "HEPSİ GEÇTİ" if all(T) else f"{T.count(False)} BAŞARISIZ")
