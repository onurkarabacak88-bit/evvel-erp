"""ADIM 180 · 2. TUR — Codex 2. tur bulgularının (P1-1…P3-3) ve yeni varyasyonlarının (X1, X8, X14, X22–X28) sınaması."""
import io, contextlib, sys, os as _os, json, types
_HERE = _os.path.dirname(_os.path.abspath(__file__)); sys.path.insert(0, _HERE)
with contextlib.redirect_stdout(io.StringIO()):
    from tam_sim2 import *   # eski/yeni bar + sahte modüller + düşüm ucu sahteleri
R2 = []
def kayit(no, ad, sonuc, dogru): R2.append((no, ad, sonuc, "✅" if dogru else "❌")); print(f"{'✅' if dogru else '❌'} {no} | {ad} | {sonuc}")

def kart(mod):
    return [(i["tur"], i["alt"], [(e["etiket"], e.get("govde", {}).get("tur")) for e in i["eylemler"]]) for i in mod._ac_eksik_isleri(None, None)]
# X1 — gece gerçek kayıp + girilmemiş koli: şüphe kartından DOĞRULANMIŞ düşüm (P1-4)
kurX1 = lambda: (S("kapanis","2026-12-16","23:49",{SU:18},"x"), S("acilis","2026-12-17","09:07",{SU:6},"x"), S("kapanis","2026-12-17","23:50",{SU:18},"x"))
sifirla(); AYAR.clear(); kurX1()
k = kart(YENI)
kayit("X1a", "18→6→18 şüphe kartı: Kontrol ettim + Personel doğruladı", [e for _t, _a, e in k], any(e[0].startswith("Personel doğruladı · 12") for _t, _a, ee in k for e in ee))
kayit("X1b", "kart metninde gider etkisi (P1-3)", k[0][1][-160:], "gideri ≈12 adet FAZLA" in k[0][1])
YAZ.clear()
r = YB.ac_eksik_dus_yaz(None, YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-17", urun_id=SU, adet=12, tur="sayim"), "merkez")
kayit("X1c", "doğrulanmış düşüm (tur=sayim) hareketleri", ", ".join(f"{h['tur']} {h['adet']} {h['kaynak']}→{h['hedef']} [{h['kaynak_ref']}]" for h in YAZ),
      [h["tur"] for h in YAZ] == ["ac", "sayim"] and YAZ[0]["kaynak_ref"].endswith(":ss:ac"))
# düzeltme deftere girince (bar 'ae' okur) şüphe kapanmalı
for h in YAZ:
    if h["tur"] == "ac": HAREKET.append({"tur": "ac", "hedef": h["hedef"], "is_gunu": h["gun"], "urun_id": h["urun_id"], "adet": h["adet"], "kaynak_ref": h["kaynak_ref"]})
kayit("X1d", "düşümden sonra yeniden hesap: kart kalmamalı", kart(YENI), kart(YENI) == [])
try:
    YB.ac_eksik_dus_yaz(None, YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-17", urun_id=SU, adet=12, tur="sayim"), "merkez"); kayit("X1e", "ikinci kez düşüm", "geçti", False)
except HTTPException as e:
    kayit("X1e", "ikinci kez doğrulanmış düşüm reddedilmeli", f"{e.status_code} {e.detail}", e.status_code == 409)

# B7 karma: önce şüpheden doğrulanmış düşüm, sonra ürün aç satırı — bag'ler çakışmamalı
sifirla(); AYAR.clear(); kur10(); YAZ.clear()
YB.ac_eksik_dus_yaz(None, YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-17", urun_id=SU, adet=12, tur="sayim"), "merkez")
r2 = YB.ac_eksik_dus_yaz(None, YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-17", urun_id=SU, adet=12), "merkez")
kayit("X14b", "B7: şüphe düşümü + ürün aç düşümü aynı gün — iki ayrı bag", sorted({h["bag"] for h in YAZ}), len({h["bag"] for h in YAZ}) == 2)

# P2-4 karma metin
sifirla(); AYAR.clear(); kur10()
alt = [a for t, a, _e in kart(YENI) if t == "bar_ac_eksik"][0]
kayit("P2-4", "karma satır metni 17 / 12 / 5 ayrık", alt[:150], "17 fazla — 12'i sabah sayımıyla" in alt and "kalan 5" in alt)

# X8 — önceki kapanış YOK, 08:00 Ürün Aç 12, sabah 2, akşam 10 → kayıtlı kanıt görünmeli (P2-2)
sifirla(); AYAR.clear()
urun_ac("2026-12-16","08:00",{LAK:12}); S("acilis","2026-12-16","09:00",{LAK:2},"x"); S("kapanis","2026-12-16","23:40",{LAK:10},"x")
S("acilis","2026-12-17","09:00",{LAK:10},"x"); S("kapanis","2026-12-17","23:40",{LAK:10},"x")
L = YENI.ac_eksik_listesi(None, bugun=date(2026,12,18))
kayit("X8", "önceki kapanış yokken açılış öncesi kayıt → kayıtlı 12 görünür", [(x["eksik"], x["kayitli"]) for x in L], L and L[0]["kayitli"] == 12)

# X7 — aynı gün iki Ürün Aç
sifirla(); AYAR.clear()
S("kapanis","2026-12-15","23:40",{LAK:8},"x"); S("acilis","2026-12-16","09:00",{LAK:8},"x"); urun_ac("2026-12-16","10:00",{LAK:12}); urun_ac("2026-12-16","15:00",{LAK:12}); S("kapanis","2026-12-16","23:40",{LAK:36},"x")
S("acilis","2026-12-17","09:00",{LAK:36},"x"); S("kapanis","2026-12-17","23:40",{LAK:36},"x")
L = YENI.ac_eksik_listesi(None, bugun=date(2026,12,18))
kayit("X7", "iki Ürün Aç toplanır (kayıtlı 24, eksik 4)", [(x["eksik"], x["kayitli"]) for x in L], L and L[0]["kayitli"] == 24 and L[0]["eksik"] == 4)

# P1-1 yetki
import evvel_yeni_yetki as YT
kayit("P1-1", "yeni uç rol yetkisine bağlı", YT.yol_anahtari("GET", "/api/evvel-yeni/panel/urun-ac-retleri"), YT.yol_anahtari("GET", "/api/evvel-yeni/panel/urun-ac-retleri") == ("depo.nerede|depo.sayim", True))

# X14c — B7: personel doğruladı (ss 12 düş) → deftere işlenir → kalan 5 artık 'ürün aç eksik' (sabah sayımı doğru kabul)
sifirla(); AYAR.clear(); kur10(); YAZ.clear()
YB.ac_eksik_dus_yaz(None, YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-17", urun_id=SU, adet=12, tur="sayim"), "merkez")
for h in YAZ:
    if h["tur"] == "ac": HAREKET.append({"tur": "ac", "hedef": h["hedef"], "is_gunu": h["gun"], "urun_id": h["urun_id"], "adet": h["adet"], "kaynak_ref": h["kaynak_ref"]})
kk = [(t, a[:70]) for t, a, _e in kart(YENI)]
kayit("X14c", "doğrulanmış şüphe düşümünden sonra kalan 5 → ürün aç eksik (şüphe yok)", kk, [t for t, _a in kk] == ["bar_ac_eksik"] and "5 fazla" in kk[0][1])
