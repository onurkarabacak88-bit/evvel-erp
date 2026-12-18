"""ADIM 180 · 4. TUR — Codex 4. tur: kararlar ayrı satır (ey_bar_ac_karar), geri alma, çakışma, eski ':ss', eski istek, öneri kontrolü."""
import io, contextlib, sys, os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__)); sys.path.insert(0, _HERE)
with contextlib.redirect_stdout(io.StringIO()):
    from tur3_sim import *
SONUC4 = []
def kayit4(no, ad, sonuc, dogru): SONUC4.append(dogru); print(f"{'✅' if dogru else '❌'} {no} | {ad} | {sonuc}")
def yoksay(tur=None):
    try: return YB.ac_eksik_yoksay(YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-17", urun_id=SU, tur=tur), "j")["mesaj"]
    except HTTPException as e: return f"{e.status_code} {e.detail}"
def geri_al():
    try: return YB.ac_eksik_geri_al(YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-17", urun_id=SU, tur="dogrula"), "j")["mesaj"]
    except HTTPException as e: return f"{e.status_code} {e.detail}"
# Z4 — önce 'Sayım hatası' (normal satır), sonra 'Sabah sayımı doğruydu' → açık 409 (sessiz başarı yok)
basla(kur(20, 8, 25)); yoksay(None); m = yoksay("dogrula")
kayit4("Z4", "Sayım hatası sonrası sabah işareti açıkça reddedilir", m[:90], m.startswith("409") and "Sayım hatası" in m)
# Z5 — yanlış işaret geri alınır (düşüm yokken); geri alınınca şüphe kartı döner
basla(kur(20, 8, 25)); m1 = yoksay("dogrula"); k1 = sorted(kartlar()); ae = kartlar()["bar_ac_eksik"]
geri_btn = [e["etiket"] for e in ae["eylemler"]]
m2 = geri_al(); k2 = sorted(kartlar())
kayit4("Z5", "işaret → kart 'geri al' düğmeli → geri al → eski hâl", f"{m1[:60]} · {k1} · {geri_btn} · {m2[:40]} · {k2}",
       k1 == ["bar_ac_eksik"] and "Sabah sayımı işaretini geri al" in geri_btn and m2.startswith("Sabah sayımı işareti geri alındı") and k2 == ["bar_ac_eksik", "bar_sayim_suphe"])
# Z5b — düşüm yapıldıktan sonra geri alma KAPALI
basla(kur(20, 8, 25)); yoksay("dogrula"); g = kartlar()["bar_ac_eksik"]["eylemler"][0]["govde"]; d = dus(g["adet"], g["beklenen_eksik"]); m = geri_al()
kayit4("Z5b", "düşümden sonra işaret geri alınamaz", f"düş {d} · geri al {m[:60]}", d == "OK 24" and m.startswith("409"))
# P3-2 — ertesi gün depo sayılmışsa mesaj 'ayrıca düşüm yok' der
basla(kur(26, 14, 17)); SAYIMLAR[("depo:sube-zafer", SU)] = "2026-12-18"; m = yoksay("dogrula")
kayit4("P3-2", "depo sonradan sayıldıysa mesaj doğru", m, "ayrıca düşüm yapılmayacak" in m)
m_ok = None
basla(kur(20, 8, 25)); m_ok = yoksay("dogrula")
kayit4("P3-2b", "satır oluştuysa mesajda eksik/öneri", m_ok, "eksik 17, öneri 24" in m_ok)
# Z10 — kaldırılan tur='sayim' düşüm isteği stok yazmaz
basla(kur(20, 8, 25))
try:
    YB.ac_eksik_dus_yaz(None, YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-17", urun_id=SU, adet=24, tur="sayim"), "merkez"); z10 = "geçti"
except HTTPException as e: z10 = f"{e.status_code}"
kayit4("Z10", "eski ':ss' düşüm isteği 409, hareket yok", f"{z10} · yazılan {len(YAZ)}", z10 == "409" and not YAZ)
# Z14 — eksik aynı, öneri değişti (koli içi 24 → 12): beklenen_oneri ile 409
basla(kur(20, 8, 25)); yoksay("dogrula"); g = kartlar()["bar_ac_eksik"]["eylemler"][0]["govde"]
d = dus(g["adet"] * 2, g["beklenen_eksik"]) if False else None
try:
    YB.ac_eksik_dus_yaz(None, YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-17", urun_id=SU, adet=48, beklenen_eksik=17, beklenen_oneri=48), "merkez"); z14 = "geçti"
except HTTPException as e: z14 = f"{e.status_code}"
YAZ.clear()
kayit4("Z14", "ekranın gördüğü öneri farklıysa 409", z14, z14 == "409")
# Z8/Z9 — veride eski ':ss' düşümü varsa o gün 'düşüm yapıldı' sayılır (yeni işaret / ikinci düşüm açılmaz)
basla(kur(20, 8, 25))
HAREKET.append({"tur": "ac", "hedef": "bar:sube-zafer", "is_gunu": date(2026, 12, 17), "urun_id": SU, "adet": 12, "kaynak_ref": "ac_eksik:sube-zafer:2026-12-17:su:ss:ac"})
k = kartlar(); m = yoksay("dogrula")
kayit4("Z8/Z9", "eski ':ss' hareketi 'yapıldı' sayılır", f"kartlar {sorted(k)} · şüphe eylemleri {[e['etiket'] for e in k.get('bar_sayim_suphe', {}).get('eylemler', [])]} · işaret {m[:30]}",
       "bar_ac_eksik" not in k and [e["etiket"] for e in k["bar_sayim_suphe"]["eylemler"]] == ["Kontrol ettim"] and m.startswith("409"))
print("SONUÇ:", "HEPSİ GEÇTİ" if all(SONUC4) else f"{SONUC4.count(False)} BAŞARISIZ")
