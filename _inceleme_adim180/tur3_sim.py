"""ADIM 180 · 3. TUR — Codex 3. tur: ikinci düşüm yolu kaldırıldı ("Sabah sayımı doğruydu" = stoka dokunmayan işaret → TEK düşüm yolu).
Her işlemden sonra yazılan hareketler deftere geri eklenir ve hesap YENİDEN yapılır; transfer / sayım geri / tüketim TOPLAMLARI doğrulanır."""
import io, contextlib, sys, os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__)); sys.path.insert(0, _HERE)
with contextlib.redirect_stdout(io.StringIO()):
    from tam_sim2 import *
SONUC3 = []
def kayit(no, ad, sonuc, dogru): SONUC3.append(dogru); print(f"{'✅' if dogru else '❌'} {no} | {ad} | {sonuc}")
SAYIMLAR = {}
depo.son_depo_sayimlari = lambda cur: dict(SAYIMLAR)
TOPLAM = {"ac": 0, "sayim": 0, "tuketim": 0}
def basla(kur):
    sifirla(); AYAR.clear(); KARAR.clear(); SAYIMLAR.clear(); YAZ.clear(); kur()
    for k_ in TOPLAM: TOPLAM[k_] = 0
def deftere():   # yazılan hareketleri bar hesabının okuduğu deftere ekle (gerçek akış: düzeltme ertesi hesapta görünür)
    for h in YAZ:
        TOPLAM[h["tur"]] += h["adet"]
        if h["tur"] == "ac":
            HAREKET.append({"tur": "ac", "hedef": h["hedef"], "is_gunu": h["gun"], "urun_id": h["urun_id"], "adet": h["adet"], "kaynak_ref": h["kaynak_ref"]})
    YAZ.clear()
def kartlar(): return {i["tur"]: i for i in YENI._ac_eksik_isleri(None, None)}
def dus(adet=None, beklenen=None):
    try:
        r = YB.ac_eksik_dus_yaz(None, YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-17", urun_id=SU, adet=adet, beklenen_eksik=beklenen), "merkez")
        deftere(); return f"OK {r['adet']}"
    except HTTPException as e:
        YAZ.clear(); return f"{e.status_code}"
def isaret(tur):
    try:
        YB.ac_eksik_yoksay(YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-17", urun_id=SU, tur=tur), "j"); return "OK"
    except HTTPException as e:
        return f"{e.status_code}"
def kur(dk, a, kk):
    return lambda: (S("kapanis","2026-12-16","23:49",{SU:dk},"x"), S("acilis","2026-12-17","09:07",{SU:a},"x"), S("kapanis","2026-12-17","23:50",{SU:kk},"x"))
oz = lambda: f"transfer {TOPLAM['ac']} · sayım geri {TOPLAM['sayim']} · tüketim {TOPLAM['tuketim']}"

# Y1/Y2 — B7 20→8→25, personel "iki koli açtık, sabah sayımı doğru" — İKİ SIRA AYNI SONUÇ (Codex kabul: 24 / 17 / 7)
basla(kur(20, 8, 25)); a = isaret("dogrula"); k = kartlar(); ae = k["bar_ac_eksik"]
b = dus(ae["eylemler"][0]["govde"]["adet"], ae["eylemler"][0]["govde"]["beklenen_eksik"])
kayit("Y1", "işaret → düş (B7)", f"işaret {a} · kartlar {sorted(k)} · düş {b} · {oz()} · sonra kart {sorted(kartlar())}",
      (TOPLAM["ac"], TOPLAM["sayim"], TOPLAM["tuketim"]) == (24, 17, 7) and kartlar() == {})
basla(kur(20, 8, 25)); b = dus(12, 5); k2 = kartlar(); a = isaret("dogrula")
kayit("Y2", "düş → işaret (B7): işaret REDDEDİLİR, ikinci gider yazılamaz", f"düş {b} · {oz()} · kartlar {sorted(k2)} · işaret {a} · şüphe kartı eylemleri {[e['etiket'] for e in k2.get('bar_sayim_suphe', {}).get('eylemler', [])]}",
      (TOPLAM["ac"], TOPLAM["sayim"], TOPLAM["tuketim"]) == (12, 5, 7) and a == "409" and [e["etiket"] for e in k2["bar_sayim_suphe"]["eylemler"]] == ["Kontrol ettim"])
# Y3/Y4 — 10→8→13 (ham fark 5, devir −2)
basla(kur(10, 8, 13)); isaret("dogrula"); ae = kartlar()["bar_ac_eksik"]; b = dus(ae["eylemler"][0]["govde"]["adet"], ae["eylemler"][0]["govde"]["beklenen_eksik"])
kayit("Y3", "10→8→13 işaret → düş", f"{b} · {oz()}", (TOPLAM["ac"], TOPLAM["sayim"], TOPLAM["tuketim"]) == (12, 5, 7))
basla(kur(10, 8, 13)); b = dus(12, 3); a = isaret("dogrula")
kayit("Y4", "10→8→13 düş → işaret reddedilir", f"{b} · {oz()} · işaret {a}", (TOPLAM["ac"], TOPLAM["sayim"], TOPLAM["tuketim"]) == (12, 3, 9) and a == "409")
# Y5/Y6 — 14→8→22 · Y7/Y8 — 21→8→26
for no, (dk, a_, kk), bek in (("Y5", (14, 8, 22), (24, 14, 10)), ("Y7", (21, 8, 26), (24, 18, 6))):
    basla(kur(dk, a_, kk)); isaret("dogrula"); ae = kartlar()["bar_ac_eksik"]; b = dus(ae["eylemler"][0]["govde"]["adet"], ae["eylemler"][0]["govde"]["beklenen_eksik"])
    kayit(no, f"{dk}→{a_}→{kk} işaret → düş (tek düzeltme)", f"{b} · {oz()}", (TOPLAM["ac"], TOPLAM["sayim"], TOPLAM["tuketim"]) == bek and kartlar() == {})
# Y9 — 18→6→18
basla(kur(18, 6, 18)); isaret("dogrula"); ae = kartlar()["bar_ac_eksik"]; b = dus(ae["eylemler"][0]["govde"]["adet"], ae["eylemler"][0]["govde"]["beklenen_eksik"]); b2 = dus(12, 12)
kayit("Y9", "18→6→18 işaret → düş → ikinci düş", f"{b} · ikinci {b2} · {oz()}", (TOPLAM["ac"], TOPLAM["sayim"], TOPLAM["tuketim"]) == (12, 12, 0) and b2 == "409")
# Y10 — eski ekran: satır değişti (işaretten ÖNCE görülen eksik 5, sonra 18) → 409
basla(kur(21, 8, 26)); eski = kartlar()["bar_ac_eksik"]["eylemler"][0]["govde"]; isaret("dogrula"); b = dus(eski["adet"], eski["beklenen_eksik"])
kayit("Y10", "eski ekran kararı (eksik değişti) reddedilir", f"eski öneri {eski['adet']} / eksik {eski['beklenen_eksik']} → {b} · {oz()}", b == "409" and TOPLAM["ac"] == 0)
# Y11 — 26→14→17, ertesi gün depo SAYILDI → işaretten sonra satır depo sayımı korumasıyla gizli, düşüm yok
basla(kur(26, 14, 17)); SAYIMLAR[("depo:sube-zafer", SU)] = "2026-12-18"; a = isaret("dogrula"); k = kartlar(); b = dus(12, 3)
kayit("Y11", "ertesi gün depo sayımı: işaret sonrası düşüm YOK", f"işaret {a} · kartlar {sorted(k)} · düş {b} · {oz()}", "bar_ac_eksik" not in k and b == "409" and TOPLAM["ac"] == 0)
# Y12–Y14 — işaret başka gün / ürün / şubeye sızmaz
basla(kur(20, 8, 25)); YB.ac_eksik_yoksay(YB.AcEksikBody(sube_id="sube-zafer", gun="2026-12-16", urun_id=SU, tur="dogrula"), "j") if False else None
AYAR["bar_ac_eksik_yoksay"] = json.dumps(["ssd:sube-zafer:2026-12-16:su", "ssd:sube-zafer:2026-12-17:lak", "ssd:sube-tema:2026-12-17:su"])
kayit("Y12-14", "başka gün / ürün / şube işareti etkilemez", sorted(kartlar()), sorted(kartlar()) == ["bar_ac_eksik", "bar_sayim_suphe"])
# Y18 — şüphe kartında reddedilen deneme kanıtı
basla(kur(18, 6, 18)); RET[("sube-zafer", "2026-12-17", SU)] = [{"saat": "17.12 14:00", "personel": "GÖKÇE", "adet": 12, "sebep": "Gün kapandı"}]
alt = kartlar()["bar_sayim_suphe"]["alt"]; RET.clear()
kayit("Y18", "şüphe kartında REDDEDİLEN deneme görünür", alt[-90:], "REDDEDİLEN Ürün Aç: 17.12 14:00 · GÖKÇE · 12 adet" in alt)
# Normal akış gerilemedi: canlı laktozsuz (kayıt yok) eski ile AYNI hareketler
basla(lambda: (S("kapanis","2026-12-16","23:43",{SU:3},"x"), S("acilis","2026-12-17","08:57",{SU:3},"x"), S("kapanis","2026-12-17","23:49",{SU:13},"x")))
ae = kartlar()["bar_ac_eksik"]; b = dus(ae["eylemler"][0]["govde"]["adet"], ae["eylemler"][0]["govde"]["beklenen_eksik"])
kayit("N1", "normal akış (3→13, kayıt yok) eskisiyle aynı: 12 / 10 / 2", f"{b} · {oz()}", (TOPLAM["ac"], TOPLAM["sayim"], TOPLAM["tuketim"]) == (12, 10, 2))
basla(lambda: (S("kapanis","2026-12-16","23:43",{SU:3},"x"), S("acilis","2026-12-17","08:57",{SU:3},"x"), S("kapanis","2026-12-17","23:49",{SU:13},"x")))
b = dus(12, None)
kayit("N2", "beklenen_eksik göndermeyen eski istemci yine çalışır (geri uyum)", f"{b} · {oz()}", b == "OK 12")
print("SONUÇ:", "HEPSİ GEÇTİ" if all(SONUC3) else f"{SONUC3.count(False)} BAŞARISIZ")
