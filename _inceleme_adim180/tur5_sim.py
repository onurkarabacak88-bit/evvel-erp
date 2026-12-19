"""ADIM 180 · 5. TUR (sade) — 'Sabah sayımı doğruydu' işareti ve karar tablosu KALDIRILDI; tek düşüm yolu + bilgi kartı.
Merkez düşümünü geri al (dus-geri-al) — Zafer su 17.12 canlı vakası. Her işlemden sonra hareket deftere yazılır, hesap yenilenir."""
import io, contextlib, sys, os as _os, json
_HERE = _os.path.dirname(_os.path.abspath(__file__)); sys.path.insert(0, _HERE)
with contextlib.redirect_stdout(io.StringIO()):
    from tam_sim2 import *
T5 = []
def k5(no, ad, sonuc, dogru): T5.append(dogru); print(f"{'✅' if dogru else '❌'} {no} | {ad} | {sonuc}")
SAYIMLAR = {}; depo.son_depo_sayimlari = lambda cur: dict(SAYIMLAR)
TOPLAM = {"ac": 0, "sayim": 0, "tuketim": 0}
def basla(kur):
    sifirla(); AYAR.clear(); SAYIMLAR.clear(); YAZ.clear(); [TOPLAM.__setitem__(k_, 0) for k_ in TOPLAM]; kur()
def deftere():
    for h in YAZ:
        TOPLAM[h["tur"]] += h["adet"]
        HAREKET.append({"tur": h["tur"], "hedef": h["hedef"], "is_gunu": h["gun"], "urun_id": h["urun_id"], "adet": h["adet"], "kaynak_ref": h["kaynak_ref"], "bag": h["bag"]})
    YAZ.clear()
def kartlar(): return {i["tur"]: i for i in YENI._ac_eksik_isleri(None, None)}
def dus(adet=None, be=None, bo=None, tur=None):
    try:
        r = YB.ac_eksik_dus_yaz(None, YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-17", urun_id=SU, adet=adet, beklenen_eksik=be, beklenen_oneri=bo, tur=tur), "merkez")
        deftere(); return f"OK {r['adet']}"
    except HTTPException as e:
        YAZ.clear(); return f"{e.status_code}"
def kur(dk, a, kk):
    return lambda: (S("kapanis","2026-12-16","23:49",{SU:dk},"x"), S("acilis","2026-12-17","09:07",{SU:a},"x"), S("kapanis","2026-12-17","23:50",{SU:kk},"x"))
oz = lambda: (TOPLAM["ac"], TOPLAM["sayim"], TOPLAM["tuketim"])
# hareket_iptal sahtesi: bag'e ait hareketleri defterden kaldır (gerçek kural 'sonradan sayıldıysa kalır' depo_api'de; tur5_pg.py)
IPTAL = []
def _iptal(cur, *, bag, sebep, hepsi_ya_hic=False, net_konum=False):
    kal = [h for h in HAREKET if h.get("bag") == bag]; IPTAL.extend(kal)
    HAREKET[:] = [h for h in HAREKET if h.get("bag") != bag]; return {"iptal": len(kal), "sayimli": False, "kalan": []}
depo.hareket_iptal = _iptal

# S1 — şüphe kartında yalnız 'Kontrol ettim'; kaldırılan 'dogrula' isteği 409
basla(kur(20, 8, 25)); k = kartlar()
try: YB.ac_eksik_yoksay(YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-17", urun_id=SU, tur="dogrula"), "j"); d = "geçti"
except HTTPException as e: d = str(e.status_code)
k5("S1", "şüphe kartı yalnız 'Kontrol ettim' · eski 'dogrula' isteği 409", f"{[e['etiket'] for e in k['bar_sayim_suphe']['eylemler']]} · dogrula {d}",
   [e["etiket"] for e in k["bar_sayim_suphe"]["eylemler"]] == ["Kontrol ettim"] and d == "409")
# S2 — B7 normal düşüm (kalan 5 → 12): 12/5/7; sonra şüphe kartı 'düşüm yapıldı' notu
g = k["bar_ac_eksik"]["eylemler"][0]["govde"]; r = dus(g["adet"], g["beklenen_eksik"], g["beklenen_oneri"]); k2 = kartlar()
k5("S2", "B7 normal düşüm 12/5/7 · sonra şüphe kartı notlu", f"{r} · {oz()} · {sorted(k2)}", oz() == (12, 5, 7) and "merkez düşümü yapıldı" in k2["bar_sayim_suphe"]["alt"])
# S3 — tek düşüm yolu korumaları: eski ekran (eksik/öneri), ertesi gün depo sayımı, kaldırılan tur='sayim'
basla(kur(20, 8, 25)); k5("S3a", "eksik değişti → 409", dus(12, 4, 12), dus(12, 4, 12) == "409")
basla(kur(20, 8, 25)); k5("S3b", "öneri değişti → 409", dus(24, 5, 24), dus(24, 5, 24) == "409")
basla(kur(20, 8, 25)); SAYIMLAR[("depo:sube-zafer", SU)] = "2026-12-18"; k5("S3c", "ertesi gün depo sayımı → satır yok, 409", f"{sorted(kartlar())} · {dus(12, 5, 12)}", "bar_ac_eksik" not in kartlar() and dus(12, 5, 12) == "409")
basla(kur(20, 8, 25)); k5("S3d", "kaldırılan tur='sayim' düşüm → 409, hareket yok", dus(24, tur="sayim"), dus(24, tur="sayim") == "409" and oz() == (0, 0, 0))
# S4 — eski ':ss' hareketi 'yapıldı' sayılır
basla(kur(20, 8, 25)); HAREKET.append({"tur": "ac", "hedef": "bar:sube-zafer", "is_gunu": date(2026, 12, 17), "urun_id": SU, "adet": 12, "kaynak_ref": "ac_eksik:sube-zafer:2026-12-17:su:ss:ac", "bag": "ac_eksik:sube-zafer:2026-12-17:su:ss"})
k = kartlar(); k5("S4", "eski ':ss' düşümü yapıldı sayılır (yeni düşüm açılmaz)", sorted(k), "bar_ac_eksik" not in k and "merkez düşümü yapıldı" in k["bar_sayim_suphe"]["alt"])

# Z — ZAFER SU 17.12 CANLI VAKA: eski kod '3 fazla → 12 düş' yaptı (ac 12 · sayım 3 · tüketim 9). Yeni kodla geri al + yeniden hesap.
basla(kur(26, 14, 17))
bag = "ac_eksik:sube-zafer:2026-12-17:su"
for tur_, adet, hedef in (("ac", 12, "bar:sube-zafer"), ("sayim", 3, "dışarı:sayim"), ("tuketim", 9, "dışarı:tuketim")):
    HAREKET.append({"tur": tur_, "hedef": hedef, "is_gunu": date(2026, 12, 17), "urun_id": SU, "adet": adet, "kaynak_ref": f"{bag}:{tur_}", "bag": bag})
once = sorted(kartlar())
r = YB.ac_eksik_dus_geri_al(YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-17", urun_id=SU, sebep="sabah sayımında koli sayılmamıştı (Zafer 17.12)", kusak=0), "j")
sonra = kartlar()
k5("Z1", "Zafer su 17.12: düzeltme geri alındı (3 hareket)", f"önce kartlar {once} · {r['mesaj']} · iptal edilen {[(h['tur'], h['adet']) for h in IPTAL]}",
   r["iptal"] == 3 and sorted((h["tur"], h["adet"]) for h in IPTAL) == [("ac", 12), ("sayim", 3), ("tuketim", 9)])
k5("Z2", "geri alındıktan sonra gün: 'sabah sayımı eksik?' kartı (düşüm önerisi YOK)", f"{sorted(sonra)} · {sonra.get('bar_sayim_suphe', {}).get('ad')}",
   sorted(sonra) == ["bar_sayim_suphe"])
try: YB.ac_eksik_dus_geri_al(YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-17", urun_id=SU, sebep="tekrar", kusak=0), "j"); z3 = "geçti"
except HTTPException as e: z3 = str(e.status_code)
k5("Z3", "ikinci geri alma → 409", z3, z3 == "409")
try: YB.ac_eksik_dus_geri_al(YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-17", urun_id=SU, sebep="", kusak=0), "j"); z4 = "geçti"
except HTTPException as e: z4 = str(e.status_code)
k5("Z4", "sebepsiz geri alma → 400", z4, z4 == "400")
print("SONUÇ:", "HEPSİ GEÇTİ" if all(T5) else f"{T5.count(False)} BAŞARISIZ")
