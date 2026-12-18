"""🥤 EVVEL YENİ · BAR SAYIMI (2026-10-16) — açılış/kapanış bardak + bar içi ürün sayımı.

Ortak karar (sahip + Codex + Fable + Claude):
  · SAYIM KALIR, üstüne yapışmış motorlar (satış tahmini, kayıp, zimmet, Truth, reçete–Evo) GELMEZ.
  · Kalemler: 8oz · 14oz · plastik bardak · su · Redbull · soda · cookie · PASTA TOPLAM (sahip: "toplam").
    Süt / şurup / kahve / kapak / peçete sayılmaz — ürün aç ile izlenir.
  · İki hesap, tek yerde:
      DEVİR FARKI   = bugün açılış − (dün kapanış + gece ürün aç)      → "gece bir şey eksildi mi?"
      NET EKSİLME   = açılış + gün içi ürün aç − kapanış                → satış+fire+ikram karışık; "kayıp" DENMEZ
      ÜRÜN AÇ EKSİK = net eksilme < 0 (sayılandan fazlası çıkamaz)      → ürün aç girilmemiş olabilir
  · Sayım GİDERİ değiştirmez (gider = ürün aç × fiyat), KASAYA para olarak bağlanmaz. Kimseye suç yazılmaz.
  · Ürün aç kaynağı GİDERLE AYNI: URUN_AC + URUN_KULLANIMA_AL, [BİTTİ] hariç. Gece/gün içi ayrımı OLAY SAATİYLE
    (kapanıştan sonra + ertesi açılıştan önce açılan = gece).
  · Eksik kalem = "sayılmadı" (0 sayılmaz). Kapanışı olmayan gün hesaplanmaz.
YALNIZ OKUR — eski tablolara yazmaz.
"""

import json
import logging
from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter

from database import db, savepoint

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/evvel-yeni/bar", tags=["evvel-yeni-bar"])

KALEMLER = [
    ("bardak_kucuk", "8oz bardak"), ("bardak_buyuk", "14oz bardak"), ("bardak_plastik", "Plastik bardak"),
    ("su_adet", "Su"), ("redbull_adet", "Redbull"), ("soda_adet", "Soda"), ("cookie_adet", "Cookie"), ("pasta", "Pasta (toplam)"),
]
KODLAR = [k for k, _ in KALEMLER]
_PASTA_IZ = ("pasta", "porsiyon", "san sebast", "magnolya", "tart", "snickers", "malaga", "rulo", "browni", "cream puff",
             "kavala", "cup", "profiterol", "kare ", "dilim", "cheesecake", "tiramisu")


def _anahtar_ad(ad: str) -> Optional[str]:
    """Ürün adından sayım kalemi — eski motorun eşlemesinin sade kopyası (eski dosya kalkınca da çalışsın)."""
    n = (ad or "").strip().lower()
    if not n:
        return None
    if "bardak" in n:
        if "plastik" in n:
            return "bardak_plastik"
        if "karton" in n and not ("oz" in n):
            return None
        if "14" in n and "oz" in n or any(w in n for w in ("buyuk", "büyük", "large", "orta")):
            return "bardak_buyuk"
        if "8" in n and "oz" in n or any(w in n for w in ("kucuk", "küçük", "small")):
            return "bardak_kucuk"
        return None
    if n in ("su", "su adet", "su_adet", "su sisesi", "su şişesi") or (" su " in f" {n} " and len(n) <= 15):
        return "su_adet"
    if "sade maden" in n or "soda" in n:   # Fable B3 (21 Eki): katalog adı 'Sade Maden Suyu'; aromalılar tezgahta sayılmaz (P2-b)
        return "soda_adet"
    if "cookie" in n and not any(w in n for w in ("şurup", "surup")):   # Fable S5: 'Cookie Şurup' kurabiye değil
        return "cookie_adet"
    for w, k in (("redbull", "redbull_adet"), ("red bull", "redbull_adet")):
        if w in n:
            return k
    if any(w in n for w in _PASTA_IZ):
        return "pasta"
    return None


def _kod_anahtar(kod: Optional[str]) -> Optional[str]:
    k = (kod or "").strip()
    if k in KODLAR:
        return k
    if k == "pasta_adet" or k.startswith("pasta_"):
        return "pasta"
    return None


def _sayim(meta, alan: str) -> Optional[dict]:
    """meta.<alan> → {kalem: adet|None}. Pasta toplam = pasta_adet + bütün pasta_* çeşitleri."""
    m = meta if isinstance(meta, dict) else (json.loads(meta) if meta else {})
    blok = m.get(alan)
    if blok is None and alan == "acilis_stok_sayim":
        blok = m.get("stok_sayim")
    if not isinstance(blok, dict) or not blok:
        return None
    out = {}
    for k in KODLAR[:-1]:
        v = blok.get(k)
        out[k] = int(v) if isinstance(v, (int, float)) or (isinstance(v, str) and v.strip().lstrip("-").isdigit()) else None
    # Pasta: çeşitler varsa ONLARIN toplamı; yoksa pasta_adet (ikisi birden toplanmaz — çift sayım, Codex)
    cesit = [int(v) for kk, v in blok.items() if kk.startswith("pasta_") and kk != "pasta_adet" and isinstance(v, (int, float))]
    tek = blok.get("pasta_adet")
    out["pasta"] = sum(cesit) if cesit and sum(cesit) > 0 else (int(tek) if isinstance(tek, (int, float)) else (sum(cesit) if cesit else None))
    return out


from evvel_yeni_kopru import urun_ac_parcala as _urun_ac_parcala   # köprü tek yerde (kesimde dosya silinir)


def _sevk_pasta_parcala(aciklama: str) -> list:
    """URUN_SEVK_JSON (eski panel tedarikçiden teslim) → pasta kategorisindeki kalemlerin adetleri."""
    raw = aciklama or ""
    if not raw.startswith("URUN_SEVK_JSON:"):
        return []
    try:
        obj = json.loads(raw[len("URUN_SEVK_JSON:"):].split(" | ", 1)[0].strip())
    except Exception:  # noqa: BLE001
        return []
    out = []
    for it in (obj.get("kalemler") or []) if isinstance(obj, dict) else []:
        if (isinstance(it, dict) and str(it.get("kategori_id") or "").lower() == "pasta"
                and _anahtar_ad(str(it.get("urun_ad") or "")) in (None, "pasta")):   # Fable P2-a: 'Cookie (Kurabiye)' pasta değil
            try:
                n = int(it.get("adet") or 0)
            except (TypeError, ValueError):
                n = 0
            if n > 0:
                out.append(n)
    return out


def _sevk_kaydi_mi(x: tuple, sevk: list) -> bool:
    """ac listesindeki satır bir teslim (URUN_SEVK) satırından mı geldi (olay saati eşleşmesi)."""
    return any(x[0] == d["olay_ts"] for d in sevk)


def _stok_ekle_parcala(aciklama: str):
    """URUN_STOK_EKLE: 'URUN_STOK_JSON:{"delta":{stok_key:adet}}' → [(kalem, adet)] — bara doğrudan giriş."""
    raw = aciklama or ""
    if not raw.startswith("URUN_STOK_JSON:"):
        return []
    try:
        obj = json.loads(raw[len("URUN_STOK_JSON:"):].split(" | ", 1)[0].strip())
    except Exception:  # noqa: BLE001
        return []
    out = []
    for k, v in ((obj or {}).get("delta") or {}).items():
        kk = _kod_anahtar(k)
        try:
            n = int(v or 0)
        except (TypeError, ValueError):
            n = 0
        if kk and n > 0:
            out.append((kk, n))
    return out


def _bos():
    return {k: 0 for k in KODLAR}


from evvel_yeni_cekirdek import tr_duvar as _tr_saat, tr_tarih_saat as _saat   # Dalga 4 (F#4): saat biçimi TEK yerde — çekirdek


def vardiya_bardaklari(cur, sube_id: str, gun: date, kesim_ts, kesim_say: list) -> Optional[dict]:
    """PUBLIC (Satış › Kasa devir defteri, DEVIR_KURGU_V2 Faz 2 — sahip 24 Eki "Faz 2 başla"): günü kasa devriyle İKİ vardiyaya böler.
    Formül bar_ozet ile AYNI (net eksilme = baştaki sayım + arada bara giren − sondaki sayım), yalnız bardak kalemleri:
      1. vardiya = açılış sayımı + (açılış→devir) açılan − DEVİR sayımı · 2. vardiya = devir sayımı + (devir→kapanış) açılan − kapanış sayımı.
    kesim_say: devir olayının resmi bardak sayımı [{urun_id, sayilan}]. Açılış / kapanış / devirde bardak eksikse None (hesaplanmaz)."""
    # G73 (sim 24 Eki): kalemler = DEVİRDE SAYILAN bardaklar (katalogda pasif eski bardak kaydı varsa iki liste ayrışıyordu)
    bid = {str(x.get("urun_id")) for x in kesim_say or [] if x.get("urun_id")}
    if not bid:
        return None
    ev, ac = {}, []
    for o in __import__("evvel_yeni_olay").panel_olaylari(cur, sube_id=str(sube_id), bas=gun, son=gun, turler={"acilis", "kapanis", "urun_ac"}):
        v = o["v"]
        if o["tur"] == "urun_ac":
            ac += [(o["olay_zamani"], str(x.get("urun_id")), int(x.get("adet") or 0)) for x in v.get("kalemler") or [] if str(x.get("urun_id")) in bid]
            continue
        ev[o["tur"]] = {"ts": o["olay_zamani"], "say": {str(x.get("urun_id")): x.get("sayilan") for x in v.get("sayim") or []}}
    dv = {str(x.get("urun_id")): x.get("sayilan") for x in kesim_say or []}
    if "acilis" not in ev or "kapanis" not in ev or not kesim_ts:
        return None

    def toplam(say):
        n = [say.get(i) for i in bid]
        return None if any(x is None for x in n) else sum(int(x) for x in n)

    def acilan(t0, t1):
        t0, t1 = _tr_saat(t0), _tr_saat(t1)
        return sum(a for ts, _i, a in ac if t0 < _tr_saat(ts) <= t1)

    A, D, K = toplam(ev["acilis"]["say"]), toplam(dv), toplam(ev["kapanis"]["say"])
    if None in (A, D, K):
        return None
    return {"v1": A + acilan(ev["acilis"]["ts"], kesim_ts) - D, "v2": D + acilan(kesim_ts, ev["kapanis"]["ts"]) - K}


def _bar_yeni(cur, subeler: list, ay_bas: date, bas: date, son: date) -> dict:
    """YENİ DÖNEM (1 Kasım — panel_baslangic): Evvel Yeni defterlerinden. Formül AYNI (eski panel):
    DEVİR FARKI = bugün açılış − (dün kapanış + gece bara giren) · NET EKSİLME = açılış + gün içi bara giren − kapanış.
    Kalemler = katalogda 'panelde sayılır' ürünler (ey_urun kimliği) + PASTA TOPLAM. Bara giren = Ürün Aç'ta açılan tezgah ürünü
    (olay saati) + pasta sevk kabulü (Depo defteri, yeni evren). Sahip (2026-10-19): açılış/kapanışta YALNIZ tezgah sayılır."""
    from evvel_yeni_urun_api import katalog
    kat = katalog(cur, hepsi=True)   # Fable: sayımı yapılmış ürün sonradan pasife alınırsa kalem kaybolmasın
    sayilan = [(str(u["id"]), u["ad"]) for k in kat for u in k["urunler"] if __import__("evvel_yeni_urun_api").tezgahta_sayilir(u)]
    sayilan_id = {i for i, _ in sayilan}
    # sahip P1 (20 Eki): katalogdaki 'gününde tüketilir' TEK GERÇEK (Dalga 4, F#8: işaretli yoksa ADDAN tahmin eden ikinci kural kalktı —
    # tahmin başka ekranlarla ayrışıyordu). İşaretli ürün yoksa ekranda uyarı.
    pasta_id = {str(u["id"]) for k in kat for u in k["urunler"] if __import__("evvel_yeni_urun_api").gununde_tuketilir(u)}
    # sahip (21 Eki): pastalar 'gününde' işaretlenmeyecek → KATALOG KATEGORİSİ 'Pasta' (ürün adı tahmini değil) da pasta girişidir
    pasta_id |= {str(u["id"]) for k in kat if "pasta" in str(k.get("ad") or "").lower() for u in k["urunler"]
                 if not __import__("evvel_yeni_urun_api").tezgahta_sayilir(u)}   # Fable P2-a: tezgahta ayrı sayılan (Cookie) pasta değil
    kalemler = sayilan + [("pasta", "Pasta (toplam)")]
    kodlar = [k for k, _ in kalemler]
    # Satış kontrolü bardakları anlam anahtarıyla arar (bardak_kucuk/buyuk/plastik) — ürün adından TEK eşleştiriciyle
    anahtar_of = {k: ("pasta" if k == "pasta" else _anahtar_ad(ad)) for k, ad in kalemler}
    sids = {s_["id"] for s_ in subeler}
    ev, ac = {}, {}
    # B84 (Fable 22 Eki): dün kapalıysa SON kapanışla kıyas — 14 gün geriye okunur (Satış son_kapanislar ile aynı sınır)
    _sb = {}   # şube → gerçek kayıt başlangıcı (olay başına sorgu olmasın)
    for o in __import__("evvel_yeni_olay").panel_olaylari(cur, bas=bas - timedelta(days=14), son=son + timedelta(days=1), turler={"acilis", "kapanis", "urun_ac"}):
        if str(o["sube_id"]) not in sids:   # F#12: iptal/panel süzgeci Olay'da
            continue
        sid = str(o["sube_id"])
        # F6.3: yeni dönem ayında 1 Kasım öncesi yeni panel kaydı (28–30 Eki prova) "dün kapanışı" sayılmaz — 🧪 pilot şubede kendi başlangıcı (Fable C+)
        _s0 = _sb.get(sid) or _sb.setdefault(sid, __import__("evvel_yeni_cekirdek").sube_baslangic(cur, sid))
        if o["is_gunu"] < _s0 <= son:   # şubenin gerçek kayıt başlangıcından önceki yeni panel kaydı PROVA (pilot Ekim'de de — ilk sabah prova kapanışıyla kıyaslanmaz)
            continue
        v = o["v"]   # panel_olaylari açtı
        if o["tur"] == "urun_ac":
            for x in v.get("kalemler") or []:
                if str(x.get("urun_id")) in sayilan_id:
                    ac.setdefault(sid, []).append((o["olay_zamani"], o["is_gunu"], str(x["urun_id"]), int(x.get("adet") or 0)))
            continue
        say = {str(x.get("urun_id")): (int(x["sayilan"]) if x.get("sayilan") is not None else None) for x in v.get("sayim") or []}
        say["pasta"] = None if v.get("pasta_toplam") is None else int(v["pasta_toplam"])
        ev.setdefault(sid, {}).setdefault(o["is_gunu"], {})[o["tur"]] = {"say": say, "ts": o["olay_zamani"], "kim": o.get("personel_ad")}
    if pasta_id:   # pasta vitrine sevkle gelir (ürün aç ile değil) — şubenin KABUL ettiği pasta = bara giren pasta
        try:
            from evvel_yeni_moduller import acik as _acik
            if _acik("depo"):
                # Fable #7 / sahip P1: şubeye DOĞRUDAN gelen pasta (Tedarikçiden teslim al = giris) da bara girer
                from evvel_yeni_depo_api import hareketler   # Depo'nun kapısı (F#34)
                for h in hareketler(cur, turler=("kabul", "giris", "fazla_onay"), bas=bas - timedelta(days=14), son=son + timedelta(days=1),
                                    hedef_onek=["depo:"], urun_idler=list(pasta_id)):
                    ac.setdefault(h["hedef"].split(":", 1)[1], []).append((h["olay_zaman"], h["is_gunu"], "pasta", int(h["adet"])))
        except Exception:  # noqa: BLE001
            log.warning("bar: pasta kabulü okunamadı", exc_info=True)
    # 📦 adım 175 (sahip 14 Ara "unutulan ürün aç koli koli otomatik gelsin"): merkezin "ürün aç girilmemiş" düzeltmesi (depo→bar,
    # kaynak_ref 'ac_eksik:…:ac') panel olayı değil depo defterindedir → o İŞ GÜNÜNÜN gün içi açılanına eklenir (gün temizlenir, net doğru)
    ae = {}
    # adım 180 · 3. tur (Codex 3. tur P1-1/P1-2/P1-3): personel "sabah sayımı DOĞRUYDU, koli girilmedi" dedi → STOKA DOKUNMAYAN işaret
    # ('ssd:' öneki, Sayım hatası ile aynı ayar). İşaretli (şube, gün, ürün)'de devir kuralı uygulanmaz → fark NORMAL ürün aç eksiği
    # satırına döner ve TEK düşüm yolundan (depo sayımı koruması, yapıldı kontrolü, koli kuralı) geçer. İkinci düşüm yolu YOK.
    try:
        ss_ok = {x[4:] for x in _ae_yoksaylar(cur) if str(x).startswith("ssd:")}
    except Exception:  # noqa: BLE001
        ss_ok = set()
    try:
        from evvel_yeni_moduller import acik as _acik_m
        if _acik_m("depo"):
            from evvel_yeni_depo_api import hareketler as _hr
            for h in _hr(cur, turler=("ac",), bas=bas - timedelta(days=14), son=son + timedelta(days=1), hedef_onek=["bar:"]):
                if str(h.get("kaynak_ref") or "").startswith("ac_eksik:"):
                    k_ = (h["hedef"].split(":", 1)[1], h["is_gunu"] if isinstance(h["is_gunu"], date) else date.fromisoformat(str(h["is_gunu"])[:10]))
                    ae.setdefault(k_, {}).setdefault(str(h["urun_id"]), 0)
                    ae[k_][str(h["urun_id"])] += int(h["adet"])
    except Exception:  # noqa: BLE001
        log.warning("bar: ürün aç düzeltmeleri okunamadı", exc_info=True)
    # F1.12 R7-3 (sim 26 Eki · Opus + Codex + Fable A): pasif ürün kalem olur YALNIZ okunan pencerede izi varsa (sayımda değer ya da Ürün Aç) —
    # sayılmış ürün pasife alınınca kaybolmaz (eski karar), hiç izi olmayan pasif ürün boş satır üretmez. Süzme olaylardan SONRA.
    aktif = {str(u["id"]): bool(u["aktif"]) for k in kat for u in k["urunler"]}
    izli = {uid for gunler_ in ev.values() for turler in gunler_.values() for o in turler.values()
            for uid, deger in o["say"].items() if deger is not None}
    izli |= {x[2] for l in ac.values() for x in l if x[3]}
    kalemler = [(k, ad) for k, ad in kalemler if k == "pasta" or aktif.get(k, True) or k in izli]
    kodlar = [k for k, _ in kalemler]

    def bos():
        return {k: 0 for k in kodlar}

    def ac_topla(sid, t0, t1):
        out = bos()
        t0, t1 = _tr_saat(t0), _tr_saat(t1)
        for ts, _g, k, adet in ac.get(sid, []):
            ts = _tr_saat(ts)
            if ts is not None and t0 is not None and t1 is not None and t0 < ts <= t1:
                out[k] += adet
        return out

    # Codex 3. tur P3-2: o İŞ GÜNÜNE yazılmış personel Ürün Aç toplamı bir kez — (şube) → {(gün, ürün): adet}
    kayit_gunleri: dict = {}
    for sid_, l_ in ac.items():
        d_ = kayit_gunleri.setdefault(sid_, {})
        for _ts, ig_, uid_, n_ in l_:
            if uid_ != "pasta":
                d_[(str(ig_)[:10], uid_)] = d_.get((str(ig_)[:10], uid_), 0) + n_
    sonuc = []
    for s_ in subeler:
        sid = s_["id"]
        gunler = []
        g = ay_bas
        while g <= son:
            e = ev.get(sid, {}).get(g, {})
            dun = ev.get(sid, {}).get(g - timedelta(days=1), {})
            acil, kap, dkap = e.get("acilis"), e.get("kapanis"), dun.get("kapanis")
            dkap_gun = None
            if dkap is None and acil and not dun.get("acilis"):   # B84: dün kapalı → son kapanış; araya kapanışsız açılış girerse zincir kopuk
                for i in range(2, 15):
                    gg = ev.get(sid, {}).get(g - timedelta(days=i), {})
                    if gg.get("kapanis"):
                        dkap, dkap_gun = gg["kapanis"], (g - timedelta(days=i)).isoformat()
                        break
                    if gg.get("acilis"):
                        break
            A, K, DK = (acil or {}).get("say"), (kap or {}).get("say"), (dkap or {}).get("say")
            gun = {"gun": g.isoformat(), "acilis_var": bool(acil), "kapanis_var": bool(kap), "kalemler": [], "devir_fark": 0, "ac_eksik": 0,
                   "kapanisci": (kap or {}).get("kim"), "kapanis_saat": _saat(kap["ts"]) if kap else None,
                   "acilisci": (acil or {}).get("kim"), "acilis_saat": _saat(acil["ts"]) if acil else None,
                   "dun_kapanisci": (dkap or {}).get("kim"), "dun_gunu": dkap_gun}
            if acil and kap:
                gun_ici = ac_topla(sid, acil["ts"], kap["ts"])
            elif acil:   # Codex P2 (B63): kapanış yokken de giren görünsün — açılıştan ertesi açılışa, o yoksa İŞ GÜNÜ SONUNA (02:00) kadar
                # (Codex 2. kontrol: açık uç geçmiş kapanışsız güne ertesi günün girişlerini taşırdı)
                from evvel_yeni_cekirdek import is_gunu_zamani as _igz
                gun_ici = ac_topla(sid, acil["ts"], (ev.get(sid, {}).get(g + timedelta(days=1), {}).get("acilis") or {}).get("ts") or _igz(g, 1, 59))
            else:
                gun_ici = bos()
            gece = ac_topla(sid, dkap["ts"], acil["ts"]) if (dkap and acil) else bos()
            for uid_, n_ in (ae.get((sid, g)) or {}).items():   # adım 175: merkez düzeltmesi gün içi açılana
                if uid_ in gun_ici:
                    gun_ici[uid_] += n_
            # F5.1 R8-1 (sim 26 Eki · Opus + Fable C): pasta sabah açılıştan ÖNCE gelir ama kabul kaydı çoğu kez açılıştan SONRA girilir →
            # açılış anı kesimi pastada sahte devir farkı + çift eksilme veriyordu. Pasta: dün kapanış + O İŞ GÜNÜ gelen − bugün kapanış;
            # devir farkı yok (açılış pasta sayımı yalnız bilgi). Dün kapanışı yoksa hesaplanmaz (açılışa geri düşülmez — çift sayım döner).
            pasta_gelen = sum(x[3] for x in ac.get(sid, []) if x[2] == "pasta" and str(x[1])[:10] == g.isoformat())
            for k, ad in kalemler:
                a = A.get(k) if A else None
                kk = K.get(k) if K else None
                dk = DK.get(k) if DK else None
                if k == "pasta":
                    # Fable: dün kapalıysa (B84, dkap_gun) eski kapanıştan bugüne arada atılan pasta neti şişirir → hesaplanmaz
                    net = (dk + pasta_gelen - kk) if (dk is not None and kk is not None and not dkap_gun) else None
                    # kaydı hiç girilmemiş pasta sinyali korunur: sabah vitrinde, dün kapanış + O GÜN GELEN'den FAZLA pasta varsa (+N);
                    # gün içinde sonra gelen ikinci teslimat eksi fark üretmesin diye yalnız ARTI fark gösterilir
                    pdev = (a - dk - pasta_gelen) if (a is not None and dk is not None) else None
                    pdev = pdev if (pdev or 0) > 0 else None
                    if pdev:
                        gun["devir_fark"] += 1
                    gun["kalemler"].append({"kod": k, "ad": ad, "anahtar": anahtar_of[k], "pasif": False, "dun_kapanis": dk, "gece_ac": None,
                                            "acilis": a, "acilis_bilgi": True, "devir_fark": pdev, "gun_ici_ac": pasta_gelen, "kapanis": kk,
                                            "net_eksilme": net, "ac_eksik": (-net if net is not None and net < 0 else 0)})
                    if net is not None and net < 0:
                        gun["ac_eksik"] += 1
                    continue
                net = (a + gun_ici[k] - kk) if (a is not None and kk is not None) else None
                devir = (a - (dk + gece[k])) if (a is not None and dk is not None) else None
                ac_eksik = -net if net is not None and net < 0 else 0
                sayim_suphe = 0
                # 🧮 adım 180 (sahip 18 Ara Zafer "girdik diyorlar" · Codex P1-1/P1-3): sabah sayımı dün akşam + gece açılandan DÜŞÜKSE
                # (devir < 0) eksi net iki şeyden gelebilir: sabah eksik sayıldı (koli sayılmadı / Ürün Aç sayımdan önce girildi, koli
                # sonra bara kondu) ya da gerçekten Ürün Aç girilmedi. Dün akşamdan yürüyen hesap (dün kapanış + gece + gün içi − akşam)
                # eksiyi kapatıyorsa sebep SAYIM'dır → "ürün aç girilmemiş" DENMEZ (merkez yanlış koli düşmesin; Zafer su 17.12:
                # 26 → sabah 14 → akşam 17). Kapatamadığı kısım yine ürün aç eksiğidir. Devir farkı ayrıca görünmeye devam eder.
                if ac_eksik and devir is not None and devir < 0 and _ae_anahtar(sid, g.isoformat(), k) not in ss_ok:
                    net_dun = dk + gece[k] + gun_ici[k] - kk
                    ac_eksik = -net_dun if net_dun < 0 else 0
                    sayim_suphe = -net - ac_eksik
                # Codex 2. tur P2-2: merkeze gösterilen "o gün Ürün Aç kaydı var" kanıtı hesap PENCERESİNDEN bağımsız — o İŞ GÜNÜNE
                # yazılmış personel Ürün Aç toplamı (önceki kapanış yokken açılıştan önce girilen kayıt da görünür)
                kayitli_gun = kayit_gunleri.get(str(sid), {}).get((g.isoformat(), k), 0)
                gun["kalemler"].append({"kod": k, "ad": ad, "anahtar": anahtar_of[k], "pasif": not aktif.get(k, True), "dun_kapanis": dk, "gece_ac": gece[k], "acilis": a,
                                        "devir_fark": devir, "gun_ici_ac": gun_ici[k], "kapanis": kk, "net_eksilme": net,
                                        "ac_eksik": ac_eksik, "sayim_suphe": sayim_suphe, "kayitli_gun": kayitli_gun})
                if devir:
                    gun["devir_fark"] += 1
                if ac_eksik:
                    gun["ac_eksik"] += 1
            gun["durum"] = ("kapanis_yok" if not kap else "acilis_yok" if not acil else
                            "sorun" if (gun["devir_fark"] or gun["ac_eksik"]) else "tamam")
            gunler.append(gun)
            g += timedelta(days=1)
        sonuc.append({"sube_id": sid, "ad": s_["ad"], "gunler": gunler,
                      "panel_yok": not any(x["acilis_var"] or x["kapanis_var"] for x in gunler),
                      "ozet": {"devir_sorunlu_gun": sum(1 for x in gunler if x["devir_fark"]),
                               "ac_eksik_gun": sum(1 for x in gunler if x["ac_eksik"]),
                               "kapanis_yok": sum(1 for x in gunler if x["durum"] == "kapanis_yok"),
                               "tamam": sum(1 for x in gunler if x["durum"] == "tamam")}})
    return {"kalemler": [{"kod": k, "ad": a, "anahtar": anahtar_of[k]} for k, a in kalemler], "subeler": sonuc, "evren": "yeni",
            "uyari": None if pasta_id else "Katalogda 'gününde tüketilir' işaretli ürün yok — pasta girişi sayılamıyor (Ürün kataloğu)",
            "not": "YENİ PANEL — tezgah sayımı (açılış/kapanış) + Ürün Aç'ta bara açılan + pasta kabulü. Devir farkı = bugün açılış − "
                   "(dün kapanış + gece giren). Net eksilme = açılış + gün içi giren − kapanış (satış + fire + ikram; kayıp değildir). "
                   "Eksiye düşerse Ürün Aç girilmemiş olabilir. PASTA: dün kapanış + o iş günü gelen (kabul / teslim) − kapanış; "
                   "devir farkı yalnız ARTI = sabah vitrinde, kaydı o gün hiç girilmemiş pasta (kabul açılıştan sonra girilse de sahte fark çıkmaz). Pasta eksiye düşerse "
                   "kabul kaydı başka güne girilmiş olabilir. Sayım gideri ve kasayı değiştirmez."}


def _pilot_ekle(sonuc: dict, subeler: list, ay_bas: date, bas: date, son: date) -> dict:
    """🧪 Pilot şube (sahip 28 Eki "hiçbir eksik kalmasın" · Fable Faz B notu): eski / arşiv Ekim özetinde pilot şubenin pilot gününden
    itibaren günleri YENİ panelden (aynı formül _bar_yeni), öncesi eski kaynaktan — satır içinde gün gün birleşir, özet yeniden sayılır."""
    from evvel_yeni_cekirdek import pilot_baslangiclari
    try:
        with db() as (conn, cur):
            pilot = {s: g for s, g in pilot_baslangiclari(cur).items() if ay_bas <= g <= son}
            if not pilot:
                return sonuc
            yeni = {r["sube_id"]: r for r in _bar_yeni(cur, [s for s in subeler if s["id"] in pilot], ay_bas, bas, son)["subeler"]}
    except Exception:  # noqa: BLE001 — birleştirme okunamazsa eski özet yine döner
        log.warning("bar: pilot günleri birleştirilemedi", exc_info=True)
        return sonuc
    satirlar = []
    for r in sonuc.get("subeler") or []:
        sid = r.get("sube_id")
        if sid in pilot and sid in yeni:
            pg = pilot[sid].isoformat()
            gunler = [g for g in r.get("gunler") or [] if g["gun"] < pg] + [g for g in yeni[sid]["gunler"] if g["gun"] >= pg]
            r = {**r, "gunler": gunler, "pilot_gun": pg,
                 "panel_yok": not any(x["acilis_var"] or x["kapanis_var"] for x in gunler),
                 "ozet": {"devir_sorunlu_gun": sum(1 for x in gunler if x["devir_fark"]),
                          "ac_eksik_gun": sum(1 for x in gunler if x["ac_eksik"]),
                          "kapanis_yok": sum(1 for x in gunler if x["durum"] == "kapanis_yok"),
                          "tamam": sum(1 for x in gunler if x["durum"] == "tamam")}}
        satirlar.append(r)
    return {**sonuc, "subeler": satirlar}


@router.get("/ozet")
def bar_ozet(ay: Optional[str] = None, sube_id: Optional[str] = None, evren: Optional[str] = None):
    from evvel_yeni_tanim_api import subeler as _ey_subeler
    from evvel_yeni_cekirdek import bugun as _bugun, yeni_donem
    bugun = _bugun()
    a_ = (ay or bugun.strftime("%Y-%m"))[:7]
    ay_bas = date.fromisoformat(a_ + "-01")
    ay_son = (ay_bas.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    bas, son = ay_bas - timedelta(days=1), min(ay_son, bugun)
    with db() as (conn, cur):
        subeler = [s for s in _ey_subeler(cur) if not sube_id or s["id"] == sube_id]
        # A2/B4 (köprü taraması 23 Eki): kaynak BAKILAN aya göre (bugüne değil) — 1 Kasım'dan sonra Ekim raporu eski köprüden dolu gelir
        if (evren == "yeni") if evren in ("yeni", "eski") else yeni_donem(cur, son):   # Evvel Yeni defterleri; eski okuma yalnız geçişte
            return {"ay": a_, **_bar_yeni(cur, subeler, ay_bas, bas, son)}
        from evvel_yeni_cekirdek import arsiv_oku   # 1 Kasım kesimi: eski ay dondurulmuş çıktıdan (eski tablo okunmaz)
        ar = None if evren == "eski" else arsiv_oku(cur, "bar", f"ozet:{a_}")
        if ar is not None:
            sset = {s["id"] for s in subeler}
            return _pilot_ekle({**ar, "subeler": [s for s in ar.get("subeler") or [] if s.get("sube_id") in sset], "dondu": True},
                               subeler, ay_bas, bas, son)
        sids = [s["id"] for s in subeler]
        cur.execute("""SELECT sube_id::text AS sube_id, tarih, tip, cevap_ts, meta, personel_ad FROM sube_operasyon_event
                        WHERE tarih BETWEEN %s AND %s AND durum='tamamlandi' AND tip IN ('ACILIS','KAPANIS')
                          AND sube_id::text = ANY(%s) ORDER BY tarih, cevap_ts NULLS LAST""", (bas, son + timedelta(days=1), sids))
        olaylar = [dict(r) for r in cur.fetchall() or []]
        # Kapanış olayında personel_ad boş gelir → kapanışı gönderen kişi panelin ciro taslağından (devir defteriyle aynı kaynak)
        kapanan = {}
        try:
            with savepoint(cur, "sp_ey_bar_kapanan"):
                cur.execute("""SELECT DISTINCT ON (sube_id, tarih) sube_id::text AS sid, tarih, gonderen_ad FROM ciro_taslak
                                WHERE tarih BETWEEN %s AND %s AND COALESCE(gonderen_ad,'') NOT ILIKE '%%evo%%'
                                ORDER BY sube_id, tarih, olusturma DESC""", (bas - timedelta(days=1), son))
                kapanan = {(dict(r)["sid"], dict(r)["tarih"]): dict(r)["gonderen_ad"] for r in cur.fetchall() or []}
        except Exception:  # noqa: BLE001
            pass
        cur.execute("""SELECT sube_id::text AS sube_id, tarih, olay_ts, aciklama FROM operasyon_defter
                        WHERE etiket IN ('URUN_AC','URUN_KULLANIMA_AL') AND tarih BETWEEN %s AND %s
                          AND NOT (etiket='URUN_AC' AND aciklama LIKE '%%[BİTTİ]%%') AND sube_id::text = ANY(%s)
                        ORDER BY olay_ts""", (bas, son + timedelta(days=1), sids))
        defter = [dict(r) for r in cur.fetchall() or []]
        # Bara doğrudan giriş (sahip: pasta vitrine sevkle gelir, ürün aç ile değil)
        cur.execute("""SELECT sube_id::text AS sube_id, tarih, olay_ts, aciklama FROM operasyon_defter
                        WHERE etiket = 'URUN_STOK_EKLE' AND tarih BETWEEN %s AND %s AND sube_id::text = ANY(%s)""",
                    (bas, son + timedelta(days=1), sids))
        stok_ekle = [dict(r) for r in cur.fetchall() or []]
        # Fable B2 (21 Eki): pasta şubeye TEDARİKÇİDEN doğrudan gelir (eski panel 'Ürün Teslim Al' = URUN_SEVK) — bara giren pasta
        cur.execute("""SELECT id::text AS id, sube_id::text AS sube_id, tarih, olay_ts, aciklama FROM operasyon_defter
                        WHERE etiket = 'URUN_SEVK' AND tarih BETWEEN %s AND %s AND sube_id::text = ANY(%s)
                          AND id::text NOT IN (SELECT ref_event_id::text FROM operasyon_defter
                                                WHERE etiket = 'URUN_SEVK_IPTAL' AND ref_event_id IS NOT NULL)""",
                    (bas, son + timedelta(days=1), sids))
        sevk = [dict(r) for r in cur.fetchall() or []]
        pasta_kabul = []
        try:
            with savepoint(cur, "sp_ey_bar_kabul"):
                cur.execute("""SELECT y.sube_id::text AS sube_id, y.kabul_ts, y.kalem_kodu, COALESCE(y.kalem_adi, su.ad) AS ad,
                                      COALESCE(y.kabul_adet, 0) AS adet, su.depo_stok_kalem_kodu
                                 FROM stok_yolda y LEFT JOIN siparis_urun su ON su.id::text = y.kalem_kodu
                                WHERE y.kabul_ts IS NOT NULL AND y.kabul_adet > 0 AND y.sube_id::text = ANY(%s)
                                  AND (y.kabul_ts AT TIME ZONE 'Europe/Istanbul')::date BETWEEN %s AND %s""",
                            (sids, bas, son + timedelta(days=1)))
                pasta_kabul = [dict(r) for r in cur.fetchall() or []]
        except Exception:  # noqa: BLE001
            pasta_kabul = []
        idler = sorted({u for d in defter for u, _, _ in _urun_ac_parcala(d["aciklama"]) if u})
        urun = {}
        if idler:
            try:
                with savepoint(cur, "sp_ey_bar_urun"):
                    cur.execute("SELECT id::text AS id, ad, depo_stok_kalem_kodu FROM siparis_urun WHERE id::text = ANY(%s)", (idler,))
                    urun = {dict(r)["id"]: dict(r) for r in cur.fetchall() or []}
            except Exception:  # noqa: BLE001
                urun = {}

    def anahtar(uid, ad):
        u = urun.get(uid) or {}
        return _kod_anahtar(u.get("depo_stok_kalem_kodu")) or _anahtar_ad(u.get("ad") or ad)

    # şube → [(ts, kalem, adet)] ürün aç; şube → gün → {ACILIS, KAPANIS}
    ac = {}
    for d in defter:
        for uid, ad, adet in _urun_ac_parcala(d["aciklama"]):
            k = anahtar(uid, ad)
            if k:
                ac.setdefault(d["sube_id"], []).append((d["olay_ts"], d["tarih"], k, adet))
    for d in stok_ekle:
        for k, adet in _stok_ekle_parcala(d["aciklama"]):
            ac.setdefault(d["sube_id"], []).append((d["olay_ts"], d["tarih"], k, adet))
    sevk_pasta_gun = set()
    for d in sevk:
        for adet in _sevk_pasta_parcala(d["aciklama"]):
            ac.setdefault(d["sube_id"], []).append((d["olay_ts"], d["tarih"], "pasta", adet))
            sevk_pasta_gun.add((d["sube_id"], d["tarih"]))
    if sevk_pasta_gun:   # pasta hem teslim hem ürün aç ile girildiyse (Tema 20 Eki) TEK kaynak teslim: teslimden sonraki 24 saatteki ürün aç pastası düşer
        sevk_ts = {}
        for d in sevk:
            if _sevk_pasta_parcala(d["aciklama"]):
                sevk_ts.setdefault(d["sube_id"], []).append(_tr_saat(d["olay_ts"]))
        for sid_, lst in ac.items():
            ac[sid_] = [x for x in lst if not (x[2] == "pasta" and not _sevk_kaydi_mi(x, sevk) and _tr_saat(x[0]) is not None
                                                and any(s is not None and s <= _tr_saat(x[0]) <= s + timedelta(hours=24)
                                                        for s in sevk_ts.get(sid_, [])))]
    for r in pasta_kabul:
        k = _kod_anahtar(r.get("depo_stok_kalem_kodu")) or _kod_anahtar(r.get("kalem_kodu")) or _anahtar_ad(r.get("ad"))
        if k == "pasta":   # yalnız pasta: diğer kalemler depoya girer, bara ürün aç ile geçer
            ac.setdefault(r["sube_id"], []).append((r["kabul_ts"], None, k, int(r["adet"])))
    ev = {}
    for e in olaylar:
        ev.setdefault(e["sube_id"], {}).setdefault(e["tarih"], {})[e["tip"]] = e   # aynı gün ikinci kayıt sonuncuyu tutar

    _tr = _tr_saat   # TR duvar saati (çekirdek tr_duvar — aynı dosyadaki ikinci kopya kalktı)

    def ac_topla(sid, t0, t1, gun_yedek=None):
        """(t0, t1] aralığında açılan; saat yoksa iş gününe göre."""
        out = _bos()
        t0, t1 = _tr(t0), _tr(t1)
        for ts, tarih, k, adet in ac.get(sid, []):
            ts = _tr(ts)
            if ts is not None and t0 is not None and t1 is not None:
                if t0 < ts <= t1:
                    out[k] += adet
            elif gun_yedek is not None and tarih == gun_yedek:
                out[k] += adet
        return out

    sonuc = []
    for s in subeler:
        sid = s["id"]
        gunler = []
        g = ay_bas
        while g <= son:
            e = ev.get(sid, {}).get(g, {})
            dun = ev.get(sid, {}).get(g - timedelta(days=1), {})
            acil, kap, dkap = e.get("ACILIS"), e.get("KAPANIS"), dun.get("KAPANIS")
            A = _sayim(acil["meta"], "acilis_stok_sayim") if acil else None
            K = _sayim(kap["meta"], "kapanis_stok_sayim") if kap else None
            DK = _sayim(dkap["meta"], "kapanis_stok_sayim") if dkap else None
            gun = {"gun": g.isoformat(), "acilis_var": bool(A), "kapanis_var": bool(K), "kalemler": [], "devir_fark": 0, "ac_eksik": 0,
                   # sahip: "bar sayımında tıklandığında akşam kapanışçı olan personellerin isimlerini yazsın"
                   "kapanisci": (kap or {}).get("personel_ad") or (kapanan.get((sid, g)) if kap else None), "kapanis_saat": _saat(kap["cevap_ts"]) if kap else None,
                   "acilisci": (acil or {}).get("personel_ad"), "acilis_saat": _saat(acil["cevap_ts"]) if acil else None,
                   "dun_kapanisci": (dkap or {}).get("personel_ad") or (kapanan.get((sid, g - timedelta(days=1))) if dkap else None)}
            gun_ici = ac_topla(sid, acil["cevap_ts"] if acil else None, kap["cevap_ts"] if kap else None) if (acil and kap) else _bos()
            gece = ac_topla(sid, dkap["cevap_ts"] if dkap else None, acil["cevap_ts"] if acil else None) if (dkap and acil) else _bos()
            for k, ad in KALEMLER:
                a = A.get(k) if A else None
                kk = K.get(k) if K else None
                dk = DK.get(k) if DK else None
                net = (a + gun_ici[k] - kk) if (a is not None and kk is not None) else None
                devir = (a - (dk + gece[k])) if (a is not None and dk is not None) else None
                gun["kalemler"].append({"kod": k, "ad": ad, "dun_kapanis": dk, "gece_ac": gece[k], "acilis": a, "devir_fark": devir,
                                        "gun_ici_ac": gun_ici[k], "kapanis": kk, "net_eksilme": net,
                                        "ac_eksik": (-net if net is not None and net < 0 else 0)})
                if devir:
                    gun["devir_fark"] += 1
                if net is not None and net < 0:
                    gun["ac_eksik"] += 1
            gun["durum"] = ("kapanis_yok" if not K else "acilis_yok" if not A else
                            "sorun" if (gun["devir_fark"] or gun["ac_eksik"]) else "tamam")
            gunler.append(gun)
            g += timedelta(days=1)
        sonuc.append({"sube_id": sid, "ad": s["ad"], "gunler": gunler,
                      # Fable: Alsancak panelde sayım yapmıyor — ekranlar bunu "sorun" gibi göstermesin
                      "panel_yok": not any(x["acilis_var"] or x["kapanis_var"] for x in gunler),
                      "ozet": {"devir_sorunlu_gun": sum(1 for x in gunler if x["devir_fark"]),
                               "ac_eksik_gun": sum(1 for x in gunler if x["ac_eksik"]),
                               "kapanis_yok": sum(1 for x in gunler if x["durum"] == "kapanis_yok"),
                               "tamam": sum(1 for x in gunler if x["durum"] == "tamam")}})
    return _pilot_ekle({"ay": a_, "kalemler": [{"kod": k, "ad": a} for k, a in KALEMLER], "subeler": sonuc, "evren": "eski",
            "not": "Bara giriş = ürün aç + panelden stok ekle + pasta sevk kabulü. Devir farkı = bugün açılış − (dün kapanış + gece giren). Net eksilme = açılış + gün içi açılan − kapanış "
                   "(satış + fire + ikram birlikte; kayıp değildir). Net eksilme eksiye düşerse ürün aç girilmemiş olabilir. "
                   "Sayım gideri ve kasayı değiştirmez."}, subeler, ay_bas, bas, son)





# ── AÇIK KAPILAR (sök-tak): başka modüller iç '_' fonksiyonu değil BU adları kullanır — içerik aynı, kapı tek ──
kod_anahtar = _kod_anahtar
anahtar_ad = _anahtar_ad


def bar_gunu(cur, gun: date, sube_id: Optional[str] = None) -> dict:
    """PUBLIC — TEK iş gününün bar kaydı, çağıranın işleminde (Satış › sabah satırı, B62/B63): {şube: gün} — hesap _bar_yeni (tek formül;
    ay boyu hesap ve ikinci bağlantı açılmaz). Yalnız yeni evren."""
    from evvel_yeni_tanim_api import subeler as _ey_subeler
    subeler = [s for s in _ey_subeler(cur) if not sube_id or s["id"] == sube_id]
    r = _bar_yeni(cur, subeler, gun, gun - timedelta(days=1), gun)
    return {s["sube_id"]: s["gunler"][-1] for s in r["subeler"] if s["gunler"]}


# ✂️ 1 KASIM SON AKTARIM (KESIM_1KASIM_ENVANTERI ⚖️ · manifest 'kesim') — çekirdek (evvel_yeni_moduller /kesim) çağırır, kendi
# savepoint'inde; kuru denemede sonra geri alınır. Modül YALNIZ kendi arşiv anahtarını yazar. Kesim yayınında eski okuyucularla birlikte silinir.
def kesim_dondur(cur, yazan: str, ay: str) -> dict:
    """Bar: Ekim + iki önceki ay (Satış kontrolü bakılan ay + iki önceki ayı okur — Opus karar 2; 🟡 E2E E4: Ağustos
    dondurulmadığı için eski tablo kalkınca Ekim satış kontrolü 'bar okunamadı 2026-08' veriyordu)."""
    from evvel_yeni_cekirdek import arsiv_yaz, ay_kaydir
    out = {}
    for a in (ay_kaydir(ay, -2), ay_kaydir(ay, -1), ay):
        v = bar_ozet(a, evren="eski")
        arsiv_yaz(cur, "bar", f"ozet:{a}", v, yazan)
        out[a] = len(v.get("subeler") or [])
    return {"ay_sube": out}


# ─────────────── 📦 ÜRÜN AÇ GİRİLMEMİŞ — KOLİ KOLİ (adım 175 · sahip 14 Ara) ───────────────
# Sahip: "Redbull girişi adet bazında değil 24 adettir … bu aradaki fark fark edildiğinde genelde 24 adet açılmış satılmış ama sisteme
# girişi olmadığı için hata oluşmuştur" · "yapılacak işlerde öncelik direk koli olarak adet bazında otomatik gelsin, bardak 50, su 12".
# Bar akşam sayımı (sabah + gün içi açılan)'dan FAZLA → depodan bara koli geçmiş, Ürün Aç girilmemiş. Öneri = eksik koliye yuvarlanır.
# Düşülünce TEK bag'de: depo→bar (koli) · bar→dışarı:sayim (eksik: kapanış sayımının yazdığı sahte 'fazla' geri) · bar→tüketim
# (koli − eksik: görünmeyen satış, gidere girer). Ürün depoda o günden SONRA sayıldıysa listeye GELMEZ — açık o sayımda çözüldü
# (tam koli eksik → tüketim, C) — çift düşmesin. Bar bu düzeltmeyi o günün gün içi açılanı sayar (gün temizlenir).
AC_EKSIK_GUN = 45
_AE_YOKSAY = "bar_ac_eksik_yoksay"


def _ae_anahtar(sid, gun, uid) -> str:
    return f"{sid}:{gun}:{uid}"


# 🗂 adım 180 · 4. tur (Codex 4. tur P1-1/P1-2): merkez kararları (Sayım hatası · Kontrol ettim · Sabah sayımı doğruydu) AYRI SATIR.
# Eski yer ortak ayar listesiydi: alfabetik sıralanıp 2000'de kesiliyordu (yeni 'ss:' / 'ssd:' anahtarı aynı işlemde atılıyordu) ve
# oku-değiştir-yaz yarışında iki eşzamanlı karardan biri kayboluyordu. Tabloda her karar tek satır (PK) — INSERT atomik, kesme yok.
# Eski ayar listesi OKUNMAYA devam eder (geri uyum); yeni yazım yalnız tabloya. Anahtar biçimi aynı ('', 'ss:', 'ssd:' + şube:gün:ürün).
_AE_ONEK = {"": "", "ss": "ss:", "ssd": "ssd:"}
_KARAR_HAZIR = False


def _karar_hazirla(cur) -> None:
    global _KARAR_HAZIR
    if _KARAR_HAZIR:
        return
    with savepoint(cur, "sp_bar_ac_karar_ddl"):
        cur.execute("SELECT pg_advisory_xact_lock(7012180)")
        cur.execute("""CREATE TABLE IF NOT EXISTS ey_bar_ac_karar (
            sube_id TEXT NOT NULL, gun DATE NOT NULL, urun_id TEXT NOT NULL, tur TEXT NOT NULL DEFAULT '',
            kim TEXT, zaman TIMESTAMPTZ NOT NULL DEFAULT NOW(), iptal BOOLEAN NOT NULL DEFAULT FALSE, iptal_kim TEXT, iptal_zaman TIMESTAMPTZ,
            PRIMARY KEY (sube_id, gun, urun_id, tur))""")
    _KARAR_HAZIR = True


def _ae_yoksaylar(cur) -> set:
    from evvel_yeni_cekirdek import ayar_oku
    out: set = set()
    try:
        out |= set(json.loads(ayar_oku(cur, _AE_YOKSAY) or "[]"))   # eski kararlar (adım 175–179)
    except Exception:  # noqa: BLE001
        pass
    try:
        with savepoint(cur, "sp_bar_ac_karar_oku"):
            _karar_hazirla(cur)
            cur.execute("SELECT sube_id, gun, urun_id, tur FROM ey_bar_ac_karar WHERE NOT iptal AND gun >= CURRENT_DATE - 120")
            for r in [dict(x) for x in cur.fetchall() or []]:
                out.add(_AE_ONEK.get(r["tur"], "") + _ae_anahtar(r["sube_id"], r["gun"].isoformat() if hasattr(r["gun"], "isoformat") else str(r["gun"])[:10], r["urun_id"]))
    except Exception:  # noqa: BLE001 — karar tablosu okunamazsa eski liste ile devam (log)
        log.warning("bar: ürün aç kararları okunamadı", exc_info=True)
    return out


def _karar_iptal(cur, sube_id: str, gun: str, urun_id: str, tur: str, kim: str) -> int:
    """Kararı geri al (satır kalır, iptal izli). Dönüş: etkilenen satır sayısı."""
    _karar_hazirla(cur)
    cur.execute("""UPDATE ey_bar_ac_karar SET iptal = TRUE, iptal_kim = %s, iptal_zaman = NOW()
                    WHERE sube_id = %s AND gun = %s AND urun_id = %s AND tur = %s AND NOT iptal""", (kim, sube_id, gun, urun_id, tur))
    return cur.rowcount or 0


def _ae_bag_kok(kaynak_ref) -> str:
    """'ac_eksik:şube:gün:ürün[:ss]:ac' → 'ac_eksik:şube:gün:ürün' — inceleme dalındaki eski ':ss' düşümü de AYNI satırın düşümü sayılır
    (Codex 4. tur P2-3; canlıya hiç çıkmadı ama veri varsa çift düzeltme açılmasın)."""
    k = str(kaynak_ref or "").rsplit(":", 1)[0]
    return k[:-3] if k.endswith(":ss") else k


def _karar_yaz(cur, sube_id: str, gun: str, urun_id: str, tur: str, kim: str) -> None:
    """Tek karar satırı — eşzamanlı yazımda kayıp yok (PK + ON CONFLICT). Daha önce geri alınmışsa yeniden etkinleşir."""
    _karar_hazirla(cur)
    cur.execute("""INSERT INTO ey_bar_ac_karar (sube_id, gun, urun_id, tur, kim) VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (sube_id, gun, urun_id, tur) DO UPDATE SET iptal = FALSE, kim = EXCLUDED.kim, zaman = NOW(),
                       iptal_kim = NULL, iptal_zaman = NULL""", (sube_id, gun, urun_id, tur, kim))


def _koli_oneri(eksik: int, koli) -> int:
    """Eksik koliye yuvarlanır (Redbull 4 → 24). Tane sayılan büyük kolide (bardak 50, içinden 48–51 çıkar) ±2 pay: 51 → 1 koli (51)."""
    from evvel_yeni_depo_api import koli_payi
    k = int(koli or 0)
    if k <= 1:
        return eksik
    n = max(1, -(-(eksik - koli_payi(k)) // k))
    return max(n * k, eksik)


def _tarama(cur, bugun: Optional[date] = None) -> tuple:
    """Son AC_EKSIK_GUN günün bar kalemleri TEK taramada: (bugün, baş, ürün-aç-eksik satırları, sabah-sayımı-şüphesi satırları).
    adım 180: iki liste aynı bar özetinden çıkar (Bekleyen işler özeti iki kez hesaplamasın)."""
    from evvel_yeni_cekirdek import is_gunu as _ig, yeni_donem
    bugun = bugun or _ig()
    bas = bugun - timedelta(days=AC_EKSIK_GUN)
    # adım 180 (Codex P3-1): yalnız ilk ve son ay alınıyordu — 45 gün üç aya yayılınca ortadaki ay hiç taranmıyordu (10 Ara → Kasım yok)
    aylar, _a = [], bas.replace(day=1)
    while _a <= bugun:
        aylar.append(_a.strftime("%Y-%m"))
        _a = (_a.replace(day=28) + timedelta(days=4)).replace(day=1)
    satir, suphe = [], []
    for a in aylar:
        if not yeni_donem(cur, date.fromisoformat(a + "-28")):
            continue
        b = bar_ozet(a, evren="yeni")
        for s_ in b.get("subeler") or []:
            for g in s_["gunler"]:
                if not (bas.isoformat() <= g["gun"] < bugun.isoformat()):
                    continue
                for k in g["kalemler"]:
                    if k["kod"] == "pasta":
                        continue
                    if k.get("ac_eksik"):
                        satir.append((s_["sube_id"], s_["ad"], g["gun"], k))
                    if k.get("sayim_suphe"):
                        suphe.append((s_["sube_id"], s_["ad"], g["gun"], k))
    from evvel_yeni_depo_api import hareketler
    yapildi = {_ae_bag_kok(h.get("kaynak_ref")) for h in hareketler(cur, turler=("ac",), bas=bas, son=bugun, hedef_onek=["bar:"])
               if str(h.get("kaynak_ref") or "").startswith("ac_eksik:")} if (satir or suphe) else set()
    retler = {}
    if satir or suphe:
        try:   # adım 180: o gün o ürün için REDDEDİLEN Ürün Aç denemeleri (personel "girdim" diyorsa cevap burada)
            from evvel_yeni_panel_api import urun_ac_retleri
            with savepoint(cur, "sp_bar_ac_retleri"):   # yutulan SQL hatası Bekleyen işler işlemini zehirlemesin
                retler = urun_ac_retleri(cur, bas, bugun)
        except Exception:  # noqa: BLE001 — ret izi okunamazsa liste yine çıkar
            log.warning("bar: ürün aç retleri okunamadı", exc_info=True)
    return bugun, bas, satir, suphe, retler, yapildi


def ac_eksik_listesi(cur, bugun: Optional[date] = None, _tar: Optional[tuple] = None) -> list:
    """PUBLIC — son AC_EKSIK_GUN günün düşülmemiş 'ürün aç girilmemiş' satırları (pasta hariç: girişte tüketilir, ayrı iş)."""
    from evvel_yeni_urun_api import urun_bilgi
    bugun, bas, satir, _s, retler, yapildi = _tar or _tarama(cur, bugun)
    if not satir:
        return []
    bil = urun_bilgi(cur, sorted({k["kod"] for *_x, k in satir}))
    yok = _ae_yoksaylar(cur)
    from evvel_yeni_depo_api import son_depo_sayimlari
    sayildi = son_depo_sayimlari(cur)   # depo o günden SONRA sayıldıysa açık o sayımda çözüldü (tam koli → tüketim) — burada çift düşülmez
    out = []
    for sid, sad, gun, k in satir:
        u = bil.get(k["kod"])
        if not u:
            continue
        an = _ae_anahtar(sid, gun, k["kod"])
        if an in yok or f"ac_eksik:{an}" in yapildi:
            continue
        sg = sayildi.get((f"depo:{sid}", k["kod"]))
        if sg and str(sg)[:10] >= gun:   # Codex P1.1: AYNI gün depo sayımı da (akşam sayılıp ertesi gün A düşülürse çift düşerdi)
            continue
        eksik = int(k["ac_eksik"])
        # KOLİ KURALI AYNEN (sahip 14 Ara + 18 Ara "koli mantığı geliştirdik, 1 adet fark 12 olmasının sebebi o"): eksik koliye yuvarlanır.
        # adım 180: o gün personelin Ürün Aç kaydı varsa YALNIZ BİLGİ olarak taşınır (düş sorusunda görünür) — merkez karar verir.
        kayitli = int(k.get("kayitli_gun") or 0)
        oneri = _koli_oneri(eksik, u.get("koli_ici"))
        out.append({"sube_id": sid, "sube": sad, "gun": gun, "urun_id": k["kod"], "urun": u["ad"], "eksik": eksik, "koli_ici": u.get("koli_ici"),
                    "oneri": oneri, "satilan": oneri - eksik, "acilis": k.get("acilis"), "acilan": k.get("gun_ici_ac"), "kapanis": k.get("kapanis"),
                    "kayitli": kayitli, "retler": retler.get((str(sid), gun, str(k["kod"]))) or [],
                    "ham_fark": -int(k["net_eksilme"]) if k.get("net_eksilme") is not None and k["net_eksilme"] < 0 else eksik,
                    "sayim_suphe": int(k.get("sayim_suphe") or 0), "dun_kapanis": k.get("dun_kapanis"),
                    "ssd": ("ssd:" + an) in yok})   # adım 180 · 4. tur: 'Sabah sayımı doğruydu' işaretiyle açılan satır (geri alınabilir)
    return out


def _ae_etki(x: dict) -> str:
    """adım 180: 'düş' basılınca ne olacağı TEK cümle (Bekleyen işler sorusu + Depo listesi) — merkez kanıtı görmeden düşmesin."""
    par = [f"Depodan {x['oneri']} adet bara geçer", f"{x['satilan']} adet tüketim (gider) yazılır" if x["satilan"] else "gidere bir şey girmez"]
    if x.get("kayitli"):
        par.append(f"Bilgi: o gün personel bu üründen {x['kayitli']} adet Ürün Aç girmiş — ikinci koli mi açıldı, sayım mı yanlış, kontrol et")
    for r_ in x.get("retler") or []:
        par.append(f"REDDEDİLEN deneme: {r_['saat']} · {r_['personel']} · {r_.get('adet')} adet · {r_['sebep']}")
    return " · ".join(par)


def sayim_suphe_listesi(cur, bugun: Optional[date] = None, _tar: Optional[tuple] = None) -> list:
    """PUBLIC (adım 180): sabah sayımı dün akşamdan DÜŞÜK, akşam fazla — ürün aç eksiği DEĞİL, sayım kontrolü (düşüm YOK).
    Gerçek gece kaybı + girilmemiş Ürün Aç da aynı rakamları verir (ayırt edilemez) → merkez görsün diye Bekleyen işler'e düşer."""
    bugun, _b, _s, suphe, retler, yapildi = _tar or _tarama(cur, bugun)
    if not suphe:
        return []
    from evvel_yeni_urun_api import urun_bilgi
    bil = urun_bilgi(cur, sorted({k["kod"] for *_x, k in suphe}))
    yok = _ae_yoksaylar(cur)
    out = []
    for sid, sad, gun, k in suphe:
        if "ss:" + _ae_anahtar(sid, gun, k["kod"]) in yok:
            continue
        fark = int(k["sayim_suphe"])
        oneri = _koli_oneri(fark, (bil.get(k["kod"]) or {}).get("koli_ici"))   # personel doğrularsa koli kuralı aynen
        out.append({"sube_id": sid, "sube": sad, "gun": gun, "urun_id": k["kod"], "urun": k["ad"], "fark": fark, "eksik": fark,
                    "oneri": oneri, "satilan": oneri - fark, "koli_ici": (bil.get(k["kod"]) or {}).get("koli_ici"),
                    "dun_kapanis": k.get("dun_kapanis"), "gece": k.get("gece_ac"), "acilis": k.get("acilis"), "acilan": k.get("gun_ici_ac"),
                    "kapanis": k.get("kapanis"), "devir": k.get("devir_fark"), "kayitli": int(k.get("kayitli_gun") or 0),
                    "retler": retler.get((str(sid), gun, str(k["kod"]))) or [],
                    # Codex 3. tur P1-1: o gün o ürün için düşüm ZATEN yapıldıysa "sabah sayımı doğruydu" işareti verilmez —
                    # ikinci düzeltme sıraya bağlı gider üretirdi; kalan fark sahibin kuralıyla depo sayımında çıkar
                    "duzeltildi": f"ac_eksik:{_ae_anahtar(sid, gun, k['kod'])}" in yapildi})
    return out


def _ac_eksik_isleri(cur, baglam) -> list:
    out = []
    tar = _tarama(cur)
    for x in sayim_suphe_listesi(cur, _tar=tar):   # adım 180: düşüm YOK — yalnız kontrol (devir farkı bilgisiyle)
        g = x["gun"]
        out.append({"genel": True, "tur": "bar_sayim_suphe", "grup": "tedarik", "kirmizi": False, "id": f"ss:{_ae_anahtar(x['sube_id'], g, x['urun_id'])}",
                    "tarih": g, "etiket": "🔢 Sabah sayımı eksik?", "sayfa": "bar",
                    "ad": f"{x['sube']} · {x['urun']} · {g[8:10]}.{g[5:7]}",
                    "alt": (f"dün akşam {x['dun_kapanis']}" + (f" + gece açılan {x['gece']}" if x["gece"] else "") + f" → sabah {x['acilis']}"
                            f" ({x['devir']:+d}) · gün içi açılan {x['acilan']} → akşam {x['kapanis']}: sabah eksik sayılmış olabilir"
                            " (koli / fişek sayılmadı ya da Ürün Aç sayımdan önce girildi)."
                            # Codex 2. tur P1-3: sabah sayımı hatalıysa günün gideri bu kadar FAZLA görünür (sabah düşüğü tüketim yazıldı,
                            # akşam fazlası 'sayım fazlası' olarak geri girdi — gideri düşürmez)
                            f" Sabah sayımı hatalıysa günün gideri ≈{x['fark']} adet FAZLA görünür."
                            " Gece gerçek kayıp + girilmemiş Ürün Aç da aynı rakamı verir — personele sor."
                            + "".join(f" · ⚠ REDDEDİLEN Ürün Aç: {r_['saat']} · {r_['personel']} · {r_.get('adet')} adet · {r_['sebep']}" for r_ in x["retler"])
                            + (" · Bu gün bu ürün için merkez düşümü yapıldı — varsa ek fark depo sayımında kontrol edilir." if x["duzeltildi"] else "")),
                    "eylemler": [{"etiket": "Kontrol ettim", "ana": True, "yol": "/evvel-yeni/bar/ac-eksik/yoksay",
                                  "govde": {"sube_id": x["sube_id"], "gun": g, "urun_id": x["urun_id"], "tur": "sayim"},
                                  "sor": "Sabah sayımı hatası olarak kontrol edildi mi? Listeden kalkar, stoğa dokunulmaz."},
                                 # Codex 2. tur P1-4 → 3. tur P1-1/2/3: STOKA DOKUNMAZ — yalnız "sabah sayımı doğruydu" işareti; fark normal
                                 # 'Ürün aç girilmemiş' satırına döner, TEK düşüm yolundan geçer (sıra farkı / depo sayımı koruması / eski ekran)
                                 *([] if x["duzeltildi"] else [{"etiket": "Sabah sayımı doğruydu", "yol": "/evvel-yeni/bar/ac-eksik/yoksay",
                                  "govde": {"sube_id": x["sube_id"], "gun": g, "urun_id": x["urun_id"], "tur": "dogrula"},
                                  "sor": (f"{x['sube']} · {x['urun']} · {g[8:10]}.{g[5:7]}: personel sabah sayımının DOĞRU olduğunu ve Ürün Aç'ı"
                                          " girmediğini doğruladı mı? Stoğa dokunulmaz — fark 'Ürün aç girilmemiş' satırına geçer, oradan düşülür.")}])]})
    for x in ac_eksik_listesi(cur, _tar=tar):
        koli = int(x["koli_ici"] or 0)
        n_koli = x["oneri"] // koli if koli > 1 else None
        from evvel_yeni_depo_api import acilis_birimi
        kb = acilis_birimi(koli)   # bardak 'fişek' (50), içecek 'koli' (sahip 14 Ara)
        g = x["gun"]
        out.append({"genel": True, "tur": "bar_ac_eksik", "grup": "tedarik", "kirmizi": True, "id": f"ae:{_ae_anahtar(x['sube_id'], g, x['urun_id'])}",
                    "tarih": g, "etiket": "📦 Ürün aç girilmemiş", "sayfa": "bar",
                    "ad": f"{x['sube']} · {x['urun']} · {g[8:10]}.{g[5:7]}",
                    # Codex 2. tur P2-4: karma satırda ham fark ile kalan ayrı yazılır (Bar ekranı −17, burada 5 — açıklamasız çelişmesin)
                    "alt": (f"sabah {x['acilis']} + açılan {x['acilan']} → akşam {x['kapanis']}: "
                            + (f"{x['ham_fark']} fazla — {x['sayim_suphe']}'i sabah sayımıyla açıklanıyor (dün akşam {x['dun_kapanis']}), kalan {x['eksik']} için Ürün Aç eksik — "
                               if x.get("sayim_suphe") else f"{x['eksik']} fazla sayıldı — ")
                            + (f"büyük ihtimalle {n_koli} {kb} ({x['oneri']} adet) açıldı, {x['satilan']} satıldı" if n_koli
                               else f"{x['oneri']} adet açılmış")
                            + " · düşülünce depo azalır, satılan gidere girer"
                            + (f" · ⚠ o gün {x['kayitli']} adet Ürün Aç kaydı VAR" if x.get("kayitli") else "")
                            + (f" · ⚠ {len(x['retler'])} REDDEDİLEN Ürün Aç denemesi" if x.get("retler") else "")),
                    "eylemler": [{"etiket": f"{x['oneri']} adet düş", "ana": True, "yol": "/evvel-yeni/bar/ac-eksik/dus",
                                  "govde": {"sube_id": x["sube_id"], "gun": g, "urun_id": x["urun_id"], "adet": x["oneri"], "beklenen_eksik": x["eksik"], "beklenen_oneri": x["oneri"]},
                                  "sor": f"{x['sube']} · {x['urun']} · {g[8:10]}.{g[5:7]}: {_ae_etki(x)}. Düşülsün mü?"},   # adım 180 (Codex P1-2)
                                 *([{"etiket": "Sabah sayımı işaretini geri al", "yol": "/evvel-yeni/bar/ac-eksik/geri-al",   # Codex 4. tur P2-2
                                     "govde": {"sube_id": x["sube_id"], "gun": g, "urun_id": x["urun_id"], "tur": "dogrula"},
                                     "sor": "Yanlış mı işaretlendi? Satır eski hâline (sabah sayımı şüphesi) döner. Stoğa dokunulmaz."}] if x.get("ssd") else []),
                                 {"etiket": "Sayım hatası", "yol": "/evvel-yeni/bar/ac-eksik/yoksay",
                                  "govde": {"sube_id": x["sube_id"], "gun": g, "urun_id": x["urun_id"]},
                                  "sor": "Bu fark sayım hatası mı? Listeden kalkar, stoğa dokunulmaz."}]})
    return out


try:
    from evvel_yeni_cekirdek import bekleyen_is_kaydet as _bik
    _bik("bar_ac_eksik", _ac_eksik_isleri)
except Exception:  # noqa: BLE001
    log.warning("bar: bekleyen iş kaydı yapılamadı", exc_info=True)


from pydantic import BaseModel   # noqa: E402
from fastapi import Header, HTTPException   # noqa: E402


class AcEksikBody(BaseModel):
    sube_id: str
    gun: str
    urun_id: str
    adet: Optional[int] = None
    tur: Optional[str] = None   # adım 180 (yalnız yoksay): 'sayim' = sabah sayımı hatası kontrol edildi (ss:) · 'dogrula' = sabah sayımı DOĞRUYDU (ssd:)
    beklenen_eksik: Optional[int] = None   # adım 180 (yalnız düş): ekranın gördüğü eksik — değiştiyse 409 (eski ekran kararı yazılmaz)
    beklenen_oneri: Optional[int] = None   # adım 180 · 4. tur: ekranın gördüğü öneri — değiştiyse 409


def _ae_kim(cur, x_evvel_oturum) -> str:
    from evvel_yeni_cekirdek import merkez_aktor   # çekirdek kapısı (F#2) — merkez dışı reddedilir
    return merkez_aktor(cur, x_evvel_oturum)


def ac_eksik_dus_yaz(cur, b: AcEksikBody, kim: str) -> dict:
    from evvel_yeni_depo_api import hareket_yaz, konum_kilitle
    if b.adet is not None and b.adet <= 0:   # Codex P3.3
        raise HTTPException(400, "Adet 1 ya da daha fazla olmalı")
    # Codex P1.2: depo sayımıyla AYNI konum kilidi — kilitten SONRA yeniden doğrula (arada sabitlenen sayım farkı çift düşmesin)
    konum_kilitle(cur, f"depo:{b.sube_id}", f"bar:{b.sube_id}")
    if b.tur:   # Codex 4. tur P2-4: kaldırılan 'Personel doğruladı · düş' (tur='sayim') eski ekrandan gelirse stok YAZILMAZ
        raise HTTPException(409, "Bu işlem kaldırıldı — sayfayı yenile ('Sabah sayımı doğruydu' işaretini kullan)")
    gun = date.fromisoformat(b.gun[:10])
    _bg = max(gun + timedelta(days=1), __import__("evvel_yeni_cekirdek").is_gunu())
    x = next((r for r in ac_eksik_listesi(cur, bugun=_bg)
              if r["sube_id"] == b.sube_id and r["gun"] == gun.isoformat() and r["urun_id"] == b.urun_id), None)
    if not x:
        raise HTTPException(409, "Bu gün için ürün aç eksiği yok ya da zaten düşülmüş / sayım hatası işaretlenmiş — sayfayı yenile")
    # Codex 3. tur P1-3: ekranın gördüğü eksik kilit SONRASI değiştiyse (başkası düştü / sabah sayımı işaretlendi) eski kararla yazılmaz
    if (b.beklenen_eksik is not None and int(b.beklenen_eksik) != int(x["eksik"])) or \
       (b.beklenen_oneri is not None and int(b.beklenen_oneri) != int(x["oneri"])):   # Codex 4. tur P3-1: öneri de (koli içi değişmiş)
        raise HTTPException(409, f"Bu satır değişti (eksik {x['eksik']}, öneri {x['oneri']}) — sayfayı yenileyip yeniden onayla")
    adet = int(b.adet or x["oneri"])
    if adet < x["eksik"]:
        raise HTTPException(400, f"En az {x['eksik']} adet düşülmeli (akşam sayımı bu kadar fazla)")
    an = _ae_anahtar(b.sube_id, gun.isoformat(), b.urun_id)
    bag, depo, bar = f"ac_eksik:{an}", f"depo:{b.sube_id}", f"bar:{b.sube_id}"
    acik = f"Ürün aç girilmemiş — merkez düzeltmesi ({x['acilis']} + {x['acilan']} → {x['kapanis']}, {x['eksik']} fazla sayıldı)"
    ortak = dict(urun_id=b.urun_id, urun_ad=x["urun"], kim=kim, bag=bag, gun=gun)
    if not hareket_yaz(cur, kaynak_ref=f"{bag}:ac", tur="ac", adet=adet, kaynak=depo, hedef=bar, aciklama=acik, **ortak):
        raise HTTPException(409, "Bu düzeltme az önce başka biri tarafından yazıldı — sayfayı yenile")   # Codex P1.6
    hareket_yaz(cur, kaynak_ref=f"{bag}:sayim", tur="sayim", adet=x["eksik"], kaynak=bar, hedef="dışarı:sayim",
                aciklama="Kapanış sayımının sahte 'fazla'sı geri (ürün aç girilmediği için)", **ortak)
    if adet - x["eksik"] > 0:
        hareket_yaz(cur, kaynak_ref=f"{bag}:tuketim", tur="tuketim", adet=adet - x["eksik"], kaynak=bar, hedef="dışarı:tuketim",
                    aciklama="Ürün aç girilmemiş — görünmeyen satış (bar)", **ortak)
    return {"ok": True, "adet": adet, "satilan": adet - x["eksik"],
            "mesaj": f"{x['urun']}: {adet} adet ürün aç düşüldü ({adet - x['eksik']} satış gidere girdi)"}


@router.get("/ac-eksik/liste")
def ac_eksik_liste_uc():
    """adım 176: Depo ekranı da aynı listeyi gösterir (Yapılacak işler ile TEK kaynak)."""
    with db() as (_c, cur):
        from evvel_yeni_depo_api import acilis_birimi
        return {"satirlar": [{**x, "birim_adi": acilis_birimi(x["koli_ici"]), "etki": _ae_etki(x)} for x in ac_eksik_listesi(cur)]}


@router.post("/ac-eksik/dus")
def ac_eksik_dus(b: AcEksikBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    with db() as (_c, cur):
        return ac_eksik_dus_yaz(cur, b, _ae_kim(cur, x_evvel_oturum))


@router.post("/ac-eksik/yoksay")
def ac_eksik_yoksay(b: AcEksikBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Sayım hatası (tur yok) · Kontrol ettim (tur='sayim') · Sabah sayımı doğruydu (tur='dogrula'). Stoka DOKUNMAZ.
    adım 180 · 4. tur: karar AYRI SATIR (ey_bar_ac_karar) — kesme / eşzamanlı kayıp yok."""
    if (b.tur or "") not in ("", "sayim", "dogrula"):
        raise HTTPException(400, "Bilinmeyen karar türü")
    gun_s = date.fromisoformat(b.gun[:10]).isoformat()
    an = _ae_anahtar(b.sube_id, gun_s, b.urun_id)
    with db() as (_c, cur):
        kim = _ae_kim(cur, x_evvel_oturum)
        mesaj = {"sayim": "Sabah sayımı hatası olarak kontrol edildi — listeden kalktı"}.get(b.tur or "", "Sayım hatası olarak işaretlendi — listeden kalktı")
        if b.tur == "dogrula":   # Codex 3. tur P1-1: yalnız düşüm YAPILMAMIŞ şüphe satırı işaretlenir (kilit altında yeniden doğrula)
            from evvel_yeni_depo_api import konum_kilitle
            konum_kilitle(cur, f"depo:{b.sube_id}", f"bar:{b.sube_id}")
            bg = max(date.fromisoformat(gun_s) + timedelta(days=1), __import__("evvel_yeni_cekirdek").is_gunu())
            x = next((r for r in sayim_suphe_listesi(cur, bugun=bg) if r["sube_id"] == b.sube_id and r["gun"] == gun_s and r["urun_id"] == b.urun_id), None)
            if not x or x["duzeltildi"]:
                raise HTTPException(409, "Bu satır değişti ya da bu gün için düşüm zaten yapıldı — sayfayı yenile")
            if an in _ae_yoksaylar(cur):   # Codex 4. tur P2-1: normal satır daha önce 'Sayım hatası' ile kapatılmış — işaret işe yaramaz
                raise HTTPException(409, "Bu gün / ürün daha önce 'Sayım hatası' olarak kapatılmış — sabah sayımı işareti fark satırını açmaz. Merkeze danış.")
            _karar_yaz(cur, b.sube_id, gun_s, b.urun_id, "ssd", kim)
            # Codex 4. tur P3-2: işaretten sonra satır gerçekten oluştu mu — söylenen ile olan aynı olsun
            y = next((r for r in ac_eksik_listesi(cur, bugun=bg) if r["sube_id"] == b.sube_id and r["gun"] == gun_s and r["urun_id"] == b.urun_id), None)
            mesaj = (f"Sabah sayımı doğru işaretlendi — fark 'Ürün aç girilmemiş' satırına geçti (eksik {y['eksik']}, öneri {y['oneri']})" if y else
                     "Sabah sayımı doğru işaretlendi. Ürün sonradan depoda sayıldığı / satır kapandığı için ayrıca düşüm yapılmayacak.")
        else:
            _karar_yaz(cur, b.sube_id, gun_s, b.urun_id, "ss" if b.tur == "sayim" else "", kim)
    return {"ok": True, "mesaj": mesaj}


@router.post("/ac-eksik/geri-al")
def ac_eksik_geri_al(b: AcEksikBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    """adım 180 · 4. tur (Codex 4. tur P2-2): yanlış verilen 'Sabah sayımı doğruydu' işaretini geri al — YALNIZ o gün o ürün için
    düşüm YAPILMAMIŞSA (yapıldıysa karar ile stok hareketi ayrışmasın diye kapalı). Stoka dokunmaz."""
    if b.tur != "dogrula":
        raise HTTPException(400, "Yalnız 'Sabah sayımı doğruydu' işareti geri alınır")
    gun_s = date.fromisoformat(b.gun[:10]).isoformat()
    with db() as (_c, cur):
        kim = _ae_kim(cur, x_evvel_oturum)
        from evvel_yeni_depo_api import konum_kilitle, hareketler
        konum_kilitle(cur, f"depo:{b.sube_id}", f"bar:{b.sube_id}")
        an = _ae_anahtar(b.sube_id, gun_s, b.urun_id)
        g_ = date.fromisoformat(gun_s)
        if any(_ae_bag_kok(h.get("kaynak_ref")) == f"ac_eksik:{an}" for h in hareketler(cur, turler=("ac",), bas=g_, son=g_, hedef_onek=["bar:"])):
            raise HTTPException(409, "Bu gün / ürün için düşüm yapılmış — işaret geri alınamaz")
        if not _karar_iptal(cur, b.sube_id, gun_s, b.urun_id, "ssd", kim):
            raise HTTPException(409, "Geri alınacak işaret yok — sayfayı yenile")
    return {"ok": True, "mesaj": "Sabah sayımı işareti geri alındı — satır eski sınıflandırmasına döndü"}
