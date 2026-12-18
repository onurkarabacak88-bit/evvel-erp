import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_REPO = _os.environ.get("EVVEL_REPO", _os.path.dirname(_HERE))
_ESKI = _os.environ.get("ESKI_DIR", "/tmp/eski")   # eski sürüm: git show 5b1443ae:<dosya> > $ESKI_DIR/<dosya>
import sys; sys.path.insert(0, _HERE)
from sim_bar import *

print("=" * 100); print("A) CANLI VERİ AYNEN — Zafer 15-17 Aralık"); print("=" * 100)
sayim("kapanis", "2026-12-15", "23:43", {LAK: 3, YY: 14, SU: 22}, "GÖKÇE")
sayim("acilis", "2026-12-16", "08:57", {LAK: 3, YY: 14, SU: 22}, "GÖKÇE")
urun_ac("2026-12-16", "12:00", {SU: 24, YY: 12})          # Gökçe 24 su, İbrahim 12 yarım yağlı — LAKTOZSUZ YOK
sayim("kapanis", "2026-12-16", "23:49", {LAK: 13, YY: 7, SU: 26}, "İBRAHİM")
sayim("acilis", "2026-12-17", "09:07", {LAK: 13, YY: 7, SU: 14}, "GÖKÇE")
sayim("kapanis", "2026-12-17", "23:50", {LAK: 13, YY: 7, SU: 17}, "İBRAHİM")
calistir("16.12 (canlı)", "2026-12-16", (LAK, SU, YY))
calistir("17.12 (canlı)", "2026-12-17", (LAK, SU))

print("\n" + "=" * 100); print("B) 'PERSONEL GİRDİ' DESE NE OLURDU — aynı gün, farklı giriş biçimleri (laktozsuz 16.12)"); print("=" * 100)
def gun16(ac_saat=None, ac_kalem=None, sabah_lak=3, is_gunu=None):
    sifirla()
    sayim("kapanis", "2026-12-15", "23:43", {LAK: 3, SU: 22, YY: 14}, "x")
    sayim("acilis", "2026-12-16", "08:57", {LAK: sabah_lak, SU: 22, YY: 14}, "x")
    if ac_saat: urun_ac("2026-12-16", ac_saat, ac_kalem, is_gunu)
    sayim("kapanis", "2026-12-16", "23:49", {LAK: 13, SU: 22, YY: 2}, "x")
gun16("15:00", {LAK: 12}); calistir("B1 · Gün içinde Laktozsuz 12 Ürün Aç girildi", "2026-12-16", (LAK,))
gun16(); calistir("B2 · Hiç Ürün Aç yok, koli yalnız 'Depodan Gelen'de KABUL edildi (canlıdaki durum)", "2026-12-16", (LAK,))
gun16("15:00", {YY: 12}); calistir("B3 · Laktozsuz yerine YANLIŞLIKLA Yarım Yağlı seçildi", "2026-12-16", (LAK, YY))
gun16("08:40", {LAK: 12}, sabah_lak=3); calistir("B4 · Ürün Aç AÇILIŞTAN ÖNCE (08:40) girildi, koli bara sayımdan SONRA kondu", "2026-12-16", (LAK,))
gun16("08:40", {LAK: 12}, sabah_lak=15); calistir("B5 · Ürün Aç açılıştan önce girildi, koli sayımda bardaydı", "2026-12-16", (LAK,))

print("\n" + "=" * 100); print("C) SU 17.12 — sabah sayımı"); print("=" * 100)
def gun17(sabah):
    sifirla()
    sayim("kapanis", "2026-12-16", "23:49", {SU: 26, LAK: 13}, "x")
    sayim("acilis", "2026-12-17", "09:07", {SU: sabah, LAK: 13}, "x")
    sayim("kapanis", "2026-12-17", "23:50", {SU: 17, LAK: 13}, "x")
gun17(14); calistir("C1 · Canlı: sabah 14 sayıldı (dün akşam 26)", "2026-12-17", (SU,))
gun17(26); calistir("C2 · Sabah koli de sayılsaydı (26)", "2026-12-17", (SU,))
