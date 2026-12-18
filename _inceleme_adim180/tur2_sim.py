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
sifirla(); AYAR.clear(); KARAR.clear(); kurX1()
k = kart(YENI)
kayit("X1a", "18→6→18 şüphe kartı: Kontrol ettim + Sabah sayımı doğruydu (stoka dokunmaz)", [e for _t, _a, e in k], [e for _t, _a, ee in k for e in ee] == [("Kontrol ettim", "sayim"), ("Sabah sayımı doğruydu", "dogrula")])
kayit("X1b", "kart metninde gider etkisi (P1-3)", k[0][1][-160:], "gideri ≈12 adet FAZLA" in k[0][1])
# X1c–X14c (':ss' ikinci düşüm yolu) 3. turda KALDIRILDI → tur3_sim.py yeni akışla (işaret → tek düşüm yolu) sınar

# P2-4 karma metin
sifirla(); AYAR.clear(); KARAR.clear(); kur10()
alt = [a for t, a, _e in kart(YENI) if t == "bar_ac_eksik"][0]
kayit("P2-4", "karma satır metni 17 / 12 / 5 ayrık", alt[:150], "17 fazla — 12'i sabah sayımıyla" in alt and "kalan 5" in alt)

# X8 — önceki kapanış YOK, 08:00 Ürün Aç 12, sabah 2, akşam 10 → kayıtlı kanıt görünmeli (P2-2)
sifirla(); AYAR.clear(); KARAR.clear()
urun_ac("2026-12-16","08:00",{LAK:12}); S("acilis","2026-12-16","09:00",{LAK:2},"x"); S("kapanis","2026-12-16","23:40",{LAK:10},"x")
S("acilis","2026-12-17","09:00",{LAK:10},"x"); S("kapanis","2026-12-17","23:40",{LAK:10},"x")
L = YENI.ac_eksik_listesi(None, bugun=date(2026,12,18))
kayit("X8", "önceki kapanış yokken açılış öncesi kayıt → kayıtlı 12 görünür", [(x["eksik"], x["kayitli"]) for x in L], L and L[0]["kayitli"] == 12)

# X7 — aynı gün iki Ürün Aç
sifirla(); AYAR.clear(); KARAR.clear()
S("kapanis","2026-12-15","23:40",{LAK:8},"x"); S("acilis","2026-12-16","09:00",{LAK:8},"x"); urun_ac("2026-12-16","10:00",{LAK:12}); urun_ac("2026-12-16","15:00",{LAK:12}); S("kapanis","2026-12-16","23:40",{LAK:36},"x")
S("acilis","2026-12-17","09:00",{LAK:36},"x"); S("kapanis","2026-12-17","23:40",{LAK:36},"x")
L = YENI.ac_eksik_listesi(None, bugun=date(2026,12,18))
kayit("X7", "iki Ürün Aç toplanır (kayıtlı 24, eksik 4)", [(x["eksik"], x["kayitli"]) for x in L], L and L[0]["kayitli"] == 24 and L[0]["eksik"] == 4)

# P1-1 yetki
import evvel_yeni_yetki as YT
kayit("P1-1", "yeni uç rol yetkisine bağlı", YT.yol_anahtari("GET", "/api/evvel-yeni/panel/urun-ac-retleri"), YT.yol_anahtari("GET", "/api/evvel-yeni/panel/urun-ac-retleri") == ("depo.nerede|depo.sayim", True))

