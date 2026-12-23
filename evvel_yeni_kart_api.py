"""💳 EVVEL YENİ · KARTLAR (2026-10-16).

Sahip: "kartları kur ama evvelde sürekli hesaplama yapma vs için çok çabalıyordu; ödeme alanından kartların
limitlerinde hareketi arttırması yeterli — daha basit bir mantıkta kursak daha başarılı olacaktır."

SADE MODEL — tek rakam: KULLANILABİLİR LİMİT (bankanın uygulamasında yazan rakam).
  · Çıpa (teyit): bir tarihte bankada yazan kullanılabilir limit. İlk çıpa eski sistemin son ekstre kaydı.
  · Sonrası: Ödeme formunda KARTLA ödenen her parça kullanılabiliri AZALTIR; "Kart borcu" ödemesi ARTIRIR.
  · Teyit: bankadaki rakam girilir → yeni çıpa; sistemin beklediğiyle FARK gösterilir (girilmemiş harcama/ödeme).
  · Son ödeme: kartın son ödeme günü + teyitte girilen ekstre borcu − o tarihten sonra ödenen = KALAN.
  Taksit / faiz / satır eşleştirme YOK (bilinçli). Asgari HESAPLANMAZ — bankanın yazdığı rakam yalnız takvim etiketi için girilir
  (sahip 1 Kas, Fable L4b): "asgari ödendi · kalan devretti"; devreden kısım bir sonraki ekstre teyidiyle bankadan gelir.
"""

import uuid
from datetime import date

from evvel_yeni_cekirdek import TrTutar   # para alanı: Türkçe tutar kuralı (TEK yer)
from evvel_yeni_cekirdek import tl as _tl_tr   # Türkçe para biçimi TEK yer (f-string içinde iç içe tırnak YOK — canlı Python 3.11)
from typing import Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from evvel_yeni_vt import db, savepoint
from evvel_yeni_kasa_api import kasa_hazirla as _hazirla, kasa_kayitlari as _yukle
from evvel_yeni_cekirdek import aktor as _aktor, bugun as _bugun, kurus as _kurus, tl_sayi as _tl_sayi, bekleyen_is_kaydet
from evvel_yeni_cekirdek import takvim_durumu
from evvel_yeni_kopru import gecis_odenen

router = APIRouter(prefix="/api/evvel-yeni/kart", tags=["evvel-yeni-kart"])

_HAZIR = False


def kart_hazirla(cur) -> None:
    """Kart alanları + teyit defteri; ilk çıpa eski sistemin son ekstre kaydından (yalnız BOŞ olanlara)."""
    global _HAZIR
    if _HAZIR:
        _asgari_kolonu(cur)
        return
    from evvel_yeni_tanim_api import kartlar as _kartlar, tanim_hazirla
    tanim_hazirla(cur)   # eski kart limit/kesim kopyası da orada (ey_kart Tanımlar'ın — F#31)
    # kart kolonları Tanımlar'da tanımlı (tek şema sahibi — Dalga 3)
    cur.execute("""CREATE TABLE IF NOT EXISTS ey_kart_teyit (
        id TEXT PRIMARY KEY, kart_id TEXT NOT NULL, tarih DATE NOT NULL,
        kullanilabilir BIGINT NOT NULL, ekstre_borc BIGINT, son_odeme DATE,
        sistem_beklenen BIGINT, kaynak TEXT NOT NULL DEFAULT 'elle', not_ TEXT,
        girilen TEXT, zaman TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
    try:
        with savepoint(cur, "sp_ey_kart_cipa"):
            cur.execute("SELECT DISTINCT kart_id FROM ey_kart_teyit WHERE kaynak <> 'geri_alindi'")
            teyitli = {dict(x)["kart_id"] for x in cur.fetchall() or []}
            limit = {k["id"]: k.get("limit_tutar") for k in _kartlar(cur) if k["id"] not in teyitli}
            cur.execute("""SELECT DISTINCT ON (kart_id) kart_id::text AS id, kesim_tarihi, son_odeme_tarihi, donem_borcu, kullanilabilir_limit
                             FROM kart_ekstre_donem WHERE kart_id::text = ANY(%s) ORDER BY kart_id, donem DESC, olusturma DESC""", (list(limit),))
            for r in cur.fetchall() or []:
                r = {**dict(r), "limit_tutar": limit.get(dict(r)["id"])}
                borc = _kurus(r["donem_borcu"] or 0)
                if r["kullanilabilir_limit"] is not None:
                    kul, not_ = _kurus(r["kullanilabilir_limit"]), "tahmini başlangıç (eski sistemin son ekstresi) — bankadaki rakamı gir"
                elif r["limit_tutar"]:
                    kul, not_ = int(r["limit_tutar"]) - borc, "eski sistem · TAHMİNİ (limit − ekstre borcu) — bankadan teyit et"
                else:
                    continue
                cur.execute("""INSERT INTO ey_kart_teyit (id, kart_id, tarih, kullanilabilir, ekstre_borc, son_odeme, kaynak, not_, girilen)
                               VALUES (%s,%s,%s,%s,%s,%s,'eski_sistem',%s,'eski sistem kopyası')""",
                            ("kt-" + uuid.uuid4().hex[:12], r["id"], r["kesim_tarihi"] or _bugun(), kul, borc or None,
                             r["son_odeme_tarihi"], not_))
    except Exception:  # noqa: BLE001
        pass
    _HAZIR = True
    _asgari_kolonu(cur)


_ASGARI = False


def _asgari_kolonu(cur) -> None:
    """Sahip 1 Kas (Fable L4b): ekstre teyidinde bankanın yazdığı ASGARİ. Yalnız eksikse, savepoint + lock_timeout (avans teslim_pid kalıbı)."""
    global _ASGARI
    if _ASGARI:
        return
    ck = __import__("evvel_yeni_cekirdek")
    if not ck.kolon_var(cur, "ey_kart_teyit", "asgari"):
        try:
            with savepoint(cur, "sp_ey_kart_asgari"):
                _lt = ck.lock_timeout_ayarla(cur, "3s")
                cur.execute("ALTER TABLE ey_kart_teyit ADD COLUMN IF NOT EXISTS asgari BIGINT")
                ck.lock_timeout_ayarla(cur, _lt)
        except Exception:  # noqa: BLE001
            pass   # sonraki istekte yeniden
        return   # Codex P1 (adım 62): kuran işlem geri alınabilir → bayrak ancak SONRAKİ istekte kolon görülünce açılır
    if not ck.ddl_bu_islemde(cur):
        _ASGARI = True


def _hareketler(kayit) -> dict:
    """Ödeme formundan kart hareketleri: {kart_id: [(gun, kurus_etki, aciklama)]} — harcama eksi, borç ödemesi artı."""
    out = {}
    for h in kayit:
        if h["tur"] != "odeme":
            continue
        v = h["veri"]
        for p in v.get("kart_parcalar") or []:
            out.setdefault(str(p["kart_id"]), []).append({"gun": h["is_gunu"], "tutar": -int(p["tutar"]), "tur": "harcama",
                                                          "aciklama": v.get("aciklama"), "id": h["id"], "zaman": h.get("kayit_zamani")})
        k = v.get("konu") or {}
        if k.get("kart_id"):
            tut = sum(int(p["tutar"]) for p in v.get("parcalar") or [])
            out.setdefault(str(k["kart_id"]), []).append({"gun": h["is_gunu"], "tutar": tut, "tur": "borc_odeme",
                                                          "aciklama": v.get("aciklama"), "id": h["id"], "donem": k.get("donem"),
                                                          "zaman": h.get("kayit_zamani")})
    return out


def _teyitten_sonra(x: dict, tarih, zaman) -> bool:
    """TEK kural (E2E #2): hareket teyitten SONRA mı — teyit gününden sonraki gün, ya da AYNI gün teyit kaydından sonra yazılmışsa
    (önce: aynı günkü her hareket dışarıda kalıyordu; teyidi sabah girip öğlen kartla ödeme yapılınca bakiye yeni teyide kadar yanlış)."""
    t = tarih.isoformat() if hasattr(tarih, "isoformat") else str(tarih)
    if x["gun"] != t:
        return x["gun"] > t
    # Fable: GERİYE DÖNÜK teyit (dünün bankası bugün girildi) → o günün bütün hareketleri bankanın rakamında sayılır (eski kural);
    # zaman kıyası yalnız teyit, kendi gününde girildiyse (sabah teyit + öğlen kartla ödeme)
    if not zaman or __import__("evvel_yeni_cekirdek").tr_gun(zaman).isoformat() != t:
        return False
    return bool(x.get("zaman") and x["zaman"] > zaman)


def ekstre_teyitleri(satirlar) -> dict:
    """TEK kural (S-B1, sim 23 Eki) — ay → {'ekstre', 'son', 'tarih', 'zaman'}; satirlar ESKİDEN YENİYE (ekstre_borc + son_odeme dolu).
    Rakam ve son ödeme günü EN SON teyitten. Teyit tarihi ise aynı ekstrenin (aynı son ödeme günü + aynı tutar) İLK teyidinden:
    banka 'dönem borcu'nu ödeme yapıldı diye değiştirmez → aynı ekstre ertesi gün yeniden teyit edilince aradaki ödemeler
    o ekstrede kalır (önce önceki aya itiliyordu, kalan şişiyordu → çift ödeme riski). Tutar değiştiyse yeni rakam esas (eski kural)."""
    out = {}
    for t in satirlar:
        a = t["son_odeme"].strftime("%Y-%m")
        e = int(t["ekstre_borc"])
        o = out.get(a)
        if o and o["son"] == t["son_odeme"] and o["ekstre"] == e:
            if t.get("asgari"):   # Fable L4b (1 Kas): asgari sonradan aynı ekstre yeniden teyit edilerek eklenir — EN SON girilen
                o["asgari"] = int(t["asgari"])
            continue   # aynı ekstrenin yeniden teyidi — ilk teyit tarihi korunur
        out[a] = {"ekstre": e, "son": t["son_odeme"], "tarih": t["tarih"], "zaman": t.get("zaman"),
                  "asgari": int(t["asgari"]) if t.get("asgari") else None}
    return out


def odeme_ayi(kart: dict, tarih, donem: Optional[str], teyit_son: dict, teyit_tarih: Optional[dict] = None,
              odeme_zaman=None, teyit_zaman: Optional[dict] = None) -> str:
    """TEK KURAL (tekrar denetimi C-T1-09: özet ile takvim ayrı kuralla kalan hesaplıyordu) — bir kart borcu ödemesi hangi ayın
    ekstresine sayılır: dönemi açıkça seçildiyse o ay; değilse tarihinden SONRAKİ ilk son ödeme günü (teyitteki gerçek tarih > kartın
    son ödeme günü > ay sonu). teyit_son: {'YYYY-AA': date}.
    Dalga 1 denetimi B1: o ayın ekstresi TEYİT EDİLDİĞİ günden ÖNCE yapılan ödeme bankanın verdiği ekstre rakamına zaten yansımıştır →
    o ekstreden bir daha düşülmez; bir önceki ayın GEÇ ödemesi sayılır. teyit_tarih: {'YYYY-AA': teyit günü}."""
    if donem:
        return str(donem)[:7]
    t = tarih if isinstance(tarih, date) else date.fromisoformat(str(tarih)[:10])
    teyit_tarih = teyit_tarih or {}
    y, m = t.year, t.month
    for _ in range(3):
        a = f"{y}-{m:02d}"
        son = teyit_son.get(a) or _son_gun(y, m, kart.get("son_odeme_gunu") or 31)
        if son >= t:
            # B54 (Fable 22 Eki): aynı gün → saat sırası TEK kuralla (_teyitten_sonra): sabah teyit + öğlen ödeme = BU ayın ekstresi.
            # Saat yoksa (eski kayıt) ya da teyit geriye dönükse eski tarih kuralı aynen (KAYIP OLMAMA).
            if teyit_tarih.get(a) and not _teyitten_sonra({"gun": t.isoformat(), "zaman": odeme_zaman}, teyit_tarih[a],
                                                          (teyit_zaman or {}).get(a)):
                return __import__("evvel_yeni_cekirdek").ay_kaydir(a, -1)   # ekstre ondan sonra kesildi → önceki ayın geç ödemesi (T1-22)
            return a
        y, m = y + (m == 12), m % 12 + 1
    return t.strftime("%Y-%m")


def _sonraki_son_odeme(kesim_gunu, son_odeme_gunu, bugun: date) -> Optional[date]:
    if not son_odeme_gunu:
        return None
    from evvel_yeni_cekirdek import ay_gunu as gun_yap   # vade günü TEK kural (T1-10)
    aday = gun_yap(bugun.year, bugun.month, son_odeme_gunu)
    if aday < bugun:
        y, m = (bugun.year + (bugun.month == 12), bugun.month % 12 + 1)
        aday = gun_yap(y, m, son_odeme_gunu)
    return aday


def kart_durumu(cur, bugun: Optional[date] = None, kayit=None) -> list:
    """Her kart: çıpa + sonraki hareketler → şimdiki kullanılabilir; son ödeme ve kalan."""
    kart_hazirla(cur)
    bugun = bugun or _bugun()
    kartlar = __import__("evvel_yeni_tanim_api").kartlar(cur)   # Tanımlar'ın kapısı (F#31)
    cur.execute("SELECT * FROM ey_kart_teyit WHERE kaynak <> 'geri_alindi' ORDER BY tarih DESC, zaman DESC")
    teyitler = {}
    for r in cur.fetchall() or []:
        teyitler.setdefault(dict(r)["kart_id"], []).append(dict(r))
    if kayit is None:
        _, _, kayit, _ = _yukle(cur, tum_donemler=True)
    H = _hareketler(kayit)
    out = []
    for k in kartlar:
        ty = [_gunu_doldur(k, t) for t in teyitler.get(k["id"], [])]
        cipa = ty[0] if ty else None
        hs = sorted(H.get(k["id"], []), key=lambda x: x["gun"])
        sonra = [x for x in hs if cipa and _teyitten_sonra(x, cipa["tarih"], cipa.get("zaman"))]
        kul = (int(cipa["kullanilabilir"]) + sum(x["tutar"] for x in sonra)) if cipa else None
        limit = int(k["limit_tutar"]) if k.get("limit_tutar") else None
        # son ödeme: çıpanın ekstre borcu − çıpadan sonra yapılan borç ödemeleri
        ekstre_cipa = next((t for t in ty if t.get("ekstre_borc") is not None), None)   # Codex P2: 0 TL ekstre de teyittir (takvimle aynı)
        # sahip 1 Kas (Fable L4b): borç dağılımı — bu dönem harcaması (son ekstre teyidinden sonra formdan) + önceki dönemlerden devreden
        # (kullanılan − bu dönem; içinde ekstre kalanı + taksitler — ayırmaya veri yok, uydurulmaz). Tanımlar'daki açılış borcu yalnız bilgi.
        ref = ekstre_cipa or cipa
        bdh = -sum(x["tutar"] for x in hs if x["tur"] == "harcama" and ref and _teyitten_sonra(x, ref["tarih"], ref.get("zaman")))
        so = None
        asgari = None
        if ekstre_cipa:
            if ekstre_cipa.get("son_odeme"):   # C-T1-09: takvimle AYNI kural — ödeme o ekstrenin ayına yerleştiyse düşülür
                ety = [t for t in reversed(ty) if t.get("son_odeme") and t.get("ekstre_borc") is not None]   # B3: takvimle AYNI teyit kümesi
                ets = ekstre_teyitleri(ety)   # S-B1: takvimle AYNI tek kural
                tson = {a: v["son"] for a, v in ets.items()}
                ttar = {a: v["tarih"] for a, v in ets.items()}
                tzam = {a: v["zaman"] for a, v in ets.items()}
                e_ay = ekstre_cipa["son_odeme"].strftime("%Y-%m")
                asgari = (ets.get(e_ay) or {}).get("asgari")
                odenen = sum(x["tutar"] for x in hs if x["tur"] == "borc_odeme" and odeme_ayi(k, x["gun"], x.get("donem"), tson, ttar, x.get("zaman"), tzam) == e_ay)
            else:
                asgari = int(ekstre_cipa["asgari"]) if ekstre_cipa.get("asgari") else None
                odenen = sum(x["tutar"] for x in hs if x["tur"] == "borc_odeme" and _teyitten_sonra(x, ekstre_cipa["tarih"], ekstre_cipa.get("zaman")))
            son_tarih = ekstre_cipa.get("son_odeme")
            kaydi, gecen = False, None
            if son_tarih and son_tarih < bugun:
                son_tarih = None   # o ekstrenin son günü geçti — sıradaki son ödeme günü
                kaydi = True
                vade_ = ekstre_cipa["son_odeme"]
                sonradan = sum(x["tutar"] for x in hs if x["tur"] == "borc_odeme" and not x.get("donem") and x["gun"] > vade_.isoformat())
                kl_ = int(ekstre_cipa["ekstre_borc"]) - odenen - sonradan   # son günden sonra yapılan (dönemi seçilmemiş) ödeme bu borcu kapatır
                if kl_ >= 100 and not (asgari and odenen + sonradan >= asgari - 100):
                    gecen = {"tarih": vade_.isoformat(), "gun": (bugun - vade_).days, "kalan": _tl_sayi(kl_), "ekstre": _tl_sayi(int(ekstre_cipa["ekstre_borc"]))}
            son_tarih = son_tarih or _sonraki_son_odeme(k.get("kesim_gunu"), k.get("son_odeme_gunu"), bugun)
            kalan = max(0, int(ekstre_cipa["ekstre_borc"]) - odenen)
            so = {"tarih": son_tarih.isoformat() if son_tarih else None, "gun_kaldi": (son_tarih - bugun).days if son_tarih else None,
                  "ekstre": _tl_sayi(int(ekstre_cipa["ekstre_borc"])), "odenen": _tl_sayi(odenen), "kalan": _tl_sayi(kalan),
                  "ekstre_tarihi": ekstre_cipa["tarih"].isoformat(), "eski": ekstre_cipa["kaynak"] == "eski_sistem",
                  # Fable: son günü geçen ekstrenin kalanı sıradaki aya taşınıyordu → yeni ekstre girilene kadar "teyit gerekli"
                  "teyit_gerekli": kaydi, "gecen": gecen,
                  # sahip 1 Kas: bankanın asgarisi ödendiyse vade karşılandı — kalan devreder (bir sonraki ekstreyle bankadan gelir)
                  "asgari": _tl_sayi(asgari) if asgari else None,
                  "asgari_odendi": bool(asgari and not kaydi and kalan > 0 and odenen >= asgari - 100),
                  "asgari_odenmisti": bool(asgari and kaydi and kalan > 0 and odenen >= asgari - 100)}   # Fable L6 c2: takvimle aynı söz
            if kaydi:
                so["kalan"] = None
        else:
            st = _sonraki_son_odeme(k.get("kesim_gunu"), k.get("son_odeme_gunu"), bugun)
            if st:
                so = {"tarih": st.isoformat(), "gun_kaldi": (st - bugun).days, "ekstre": None, "odenen": None, "kalan": None, "ekstre_tarihi": None}
        out.append({
            "id": k["id"], "ad": k["ad"], "banka": k.get("banka"), "kimin": k.get("kimin"), "limit_grup": k.get("limit_grup"),
            "limit": _tl_sayi(limit) if limit else None, "kesim_gunu": k.get("kesim_gunu"), "son_odeme_gunu": k.get("son_odeme_gunu"),
            "kullanilabilir": _tl_sayi(kul) if kul is not None else None,
            "kullanilan": _tl_sayi(limit - kul) if (limit and kul is not None) else None,
            "cipa": ({"tarih": cipa["tarih"].isoformat(), "kullanilabilir": _tl_sayi(int(cipa["kullanilabilir"])), "kaynak": cipa["kaynak"],
                      "not": cipa.get("not_"), "fark": (_tl_sayi(int(cipa["kullanilabilir"]) - int(cipa["sistem_beklenen"]))
                                                       if cipa.get("sistem_beklenen") is not None else None)} if cipa else None),
            "teyit_gun_once": (bugun - cipa["tarih"]).days if cipa else None,
            "acilis_borc": _tl_sayi(int(k["acilis_borc"])) if k.get("acilis_borc") else None,   # Tanımlar · dönem başı — yalnız bilgi
            "borc_dagilim": _borc_dagilim(limit - kul if (limit and kul is not None) else None, bdh),
            "hareketler": [{**x, "tutar": _tl_sayi(x["tutar"])} for x in reversed(sonra)][:40],
            "son_odeme": so,
            "teyitler": [{"id": t["id"], "tarih": t["tarih"].isoformat(), "kullanilabilir": _tl_sayi(int(t["kullanilabilir"])),
                          "ekstre_borc": _tl_sayi(int(t["ekstre_borc"])) if t.get("ekstre_borc") else None, "kaynak": t["kaynak"],
                          "fark": _tl_sayi(int(t["kullanilabilir"]) - int(t["sistem_beklenen"])) if t.get("sistem_beklenen") is not None else None,
                          "girilen": t.get("girilen")} for t in ty[:6]],
            "_cipa_tarih": cipa["tarih"].isoformat() if cipa else None, "_cipa_kul": int(cipa["kullanilabilir"]) if cipa else None,
            "_cipa_zaman": cipa.get("zaman") if cipa else None,
            "_sonra_kr": [(x["gun"], int(x["tutar"])) for x in sonra],   # C-T1-02: teyit beklenen BÜTÜN hareketlerden (kuruş)
            "_limit": limit,
            "_bdh": bdh,
        })
    # ORTAK LİMİT (ör. aynı bankanın iki kartı tek limiti paylaşır): grubun en yeni teyidi + TÜM grup kartlarının sonraki hareketleri
    gruplar = {}
    for k in out:
        if k["limit_grup"]:
            gruplar.setdefault(k["limit_grup"], []).append(k)
    for g, ks in gruplar.items():
        if len(ks) < 2:
            continue
        en = max((k for k in ks if k["_cipa_tarih"]), key=lambda k: (k["_cipa_tarih"], str(k["_cipa_zaman"] or "")), default=None)   # aynı gün iki kart teyit edildiyse SON girilen
        lim = max((k["_limit"] or 0) for k in ks) or None
        kul = None
        if en:
            kul = en["_cipa_kul"] + sum(x["tutar"] for k in ks for x in H.get(k["id"], []) if _teyitten_sonra(x, en["_cipa_tarih"], en["_cipa_zaman"]))
        for k in ks:
            k["grup"] = {"ad": g, "kartlar": [x["ad"] for x in ks], "limit": _tl_sayi(lim) if lim else None,
                         "kullanilabilir": _tl_sayi(kul) if kul is not None else None,
                         "kullanilan": _tl_sayi(lim - kul) if (lim and kul is not None) else None, "teyit_karti": en["ad"] if en else None}
            k["kullanilabilir"], k["kullanilan"], k["limit"] = k["grup"]["kullanilabilir"], k["grup"]["kullanilan"], k["grup"]["limit"]
            k["borc_dagilim"] = _borc_dagilim(lim - kul if (lim and kul is not None) else None, sum(x["_bdh"] for x in ks))   # Fable: grupta grup toplamı
    return out


def _borc_dagilim(kullanilan, bu_donem) -> Optional[dict]:
    """Kullanılan (kuruş) = bu dönem harcaması + önceki dönemlerden devreden. Devreden eksi çıkarsa 0 + teyit notu (Fable L4b)."""
    if kullanilan is None:
        return None
    devreden = kullanilan - bu_donem
    return {"bu_donem": _tl_sayi(bu_donem), "devreden": _tl_sayi(max(0, devreden)), "tutmuyor": devreden < 0, "fark": _tl_sayi(max(0, -devreden))}


def kart_isleri(cur, kayit) -> list:
    """Bekleyen işler için: son ödemesi ≤7 gün kalan (ve kalanı olan) kartlar + son günü GEÇMİŞ, kapanmamış ekstre (45 gün)."""
    out = []
    for k in kart_durumu(cur, kayit=kayit):
        so = k["son_odeme"]
        g = (so or {}).get("gecen")
        if g and not so.get("eski") and g["gun"] <= 45:   # 23 Ara: son günü geçen borç listeden düşüyordu — en çok o gün görünmeli
            out.append({"tur": "kart_son_odeme", "grup": "odeme", "id": f"kso:{k['id']}:{g['tarih']}", "tarih": g["tarih"], "ad": k["ad"],
                        "gun_kaldi": -g["gun"], "kalan": g["kalan"], "ekstre": g["ekstre"]})
            continue
        if (so and not so.get("eski") and not so.get("asgari_odendi") and so["gun_kaldi"] is not None and 0 <= so["gun_kaldi"] <= 7
                and (so["kalan"] is None or so["kalan"] > 0)):
            out.append({"tur": "kart_son_odeme", "grup": "odeme", "id": f"kso:{k['id']}:{so['tarih']}", "tarih": so["tarih"], "ad": k["ad"],
                        "gun_kaldi": so["gun_kaldi"], "kalan": so["kalan"], "ekstre": so["ekstre"]})
    return out


from evvel_yeni_cekirdek import ay_gunu as _son_gun  # noqa: E402 — vade günü TEK kural (T1-10)


def _gunu_doldur(kart: dict, t: dict) -> dict:
    """Son ödeme günü yazılmadan girilmiş ekstre: kartın son ödeme gününden bulunur (takvimde hiç görünmüyor, özette hiç kapanmıyordu)."""
    if t.get("ekstre_borc") is None or t.get("son_odeme"):
        return t
    son = _sonraki_son_odeme(kart.get("kesim_gunu"), kart.get("son_odeme_gunu"), t["tarih"])
    return {**t, "son_odeme": son} if son else t


def _eski_plan(cur, arsivden: bool = True) -> dict:
    """KÖPRÜ (eski sistem kalkınca SİL — KESIM_LISTESI): eski odeme_plani kart satırları {(kart_id, 'YYYY-AA'): {ekstre, odenen}}.
    Geçiş süresince kart borcu hâlâ eski 'Öde' ile ödeniyor; yoksa takvim yanlış 'gecikti' der. 1 Kasım son aktarımından sonra arşivden."""
    if arsivden:
        ar = __import__("evvel_yeni_cekirdek").arsiv_cift_oku(cur, "kart", "eski_plan")
        if ar is not None:
            return ar
    out = {}
    try:
        with savepoint(cur, "sp_ey_kart_eski_plan"):
            cur.execute("""SELECT kart_id::text AS kid, TO_CHAR(COALESCE(referans_ay, tarih), 'YYYY-MM') AS ay,
                                  MAX(odenecek_tutar) AS ekstre,   -- Fable: mükerrer plan satırları toplanmasın
                                  SUM(CASE WHEN durum='odendi' THEN COALESCE(odenen_tutar, odenecek_tutar)
                                           ELSE COALESCE(odenen_tutar, 0) END) AS odenen   -- Codex: kısmi (asgariye ulaşmayan) ödeme de sayılır
                             FROM odeme_plani WHERE kart_id IS NOT NULL AND COALESCE(durum,'') <> 'iptal' GROUP BY 1, 2""")
            for r in cur.fetchall() or []:
                r = dict(r)
                out[(r["kid"], r["ay"])] = {"ekstre": _kurus(round(float(r["ekstre"] or 0), 2)), "odenen": _kurus(round(float(r["odenen"] or 0), 2))}
    except Exception:  # noqa: BLE001
        if not arsivden:   # son aktarım: hata YUTULMAZ (boş arşiv yazılmasın)
            raise
    return out


@router.get("/takvim")
def kart_takvimi(yil: Optional[int] = None):
    """💳 KART ÖDEME TAKVİMİ (sahip 2026-10-17: "kredi kartı ödemeleri için de kira takvimi gibi") — kart × 12 ay:
    son ödeme günü · ekstre (teyitten; yoksa eski planın tutarı 'eski') · ödenen (Ödeme → Kart borcu; geçişte eski 'Öde' de) · durum."""
    _hazirla()
    bugun = _bugun()
    yil = yil or bugun.year
    with db() as (conn, cur):
        kart_hazirla(cur)
        kartlar = __import__("evvel_yeni_tanim_api").kartlar(cur)   # Tanımlar'ın kapısı (F#31)
        # Codex: aynı aya birden çok teyit → EN SON girilen kazanır (sıralı okuma); teyitteki gerçek son ödeme tarihi korunur
        cur.execute("""SELECT * FROM ey_kart_teyit
                        WHERE ekstre_borc IS NOT NULL AND kaynak <> 'geri_alindi' ORDER BY tarih, zaman""")
        kart_ty, kmap = {}, {k["id"]: k for k in kartlar}
        for r in cur.fetchall() or []:
            r = _gunu_doldur(kmap.get(dict(r)["kart_id"]) or {}, dict(r))
            if not r.get("son_odeme"):
                continue
            kart_ty.setdefault(r["kart_id"], []).append(r)
        teyit = {(kid_, a): (v["ekstre"], v["son"], v["tarih"], v["zaman"], v["asgari"])   # S-B1: kart özetiyle AYNI tek kural
                 for kid_, rs in kart_ty.items() for a, v in ekstre_teyitleri(rs).items()}
        eski = _eski_plan(cur)
        bas = __import__("evvel_yeni_cekirdek").borc_baslangici(cur)
        import evvel_yeni_odeme_api as odeme   # PUBLIC özet (Kasa'nın iç defterine dokunmadan)
        tum_od = odeme.konu_odemeleri(cur, "kart_borcu")
    out = []
    for k in kartlar:
        odemeler = sorted((x for x in tum_od if str(x.get("kart_id")) == str(k["id"])), key=lambda x: x["tarih"])
        # Her ayın etkin son ödeme günü (teyit > kartın günü > ay sonu). Dönemi seçilmemiş her ödeme TEK bir aya gider:
        # tarihine en yakın, tarihinden sonraki ilk son ödeme günü (Codex 2. tur: aralıklar çakışmasın).
        sonlar = {}
        for m in range(1, 13):
            a = f"{yil}-{m:02d}"
            ty = teyit.get((k["id"], a))
            sonlar[a] = ty[1] if ty else (_son_gun(yil, m, k["son_odeme_gunu"]) if k.get("son_odeme_gunu") else _son_gun(yil, m, 31))
        yer = {}
        for x in odemeler:
            if x.get("donem"):
                yer[x["donem"]] = yer.get(x["donem"], 0) + x["toplam"]
                continue
            hedef_ay = odeme_ayi(k, x["tarih"], None, {a: v[1] for (kid_, a), v in teyit.items() if kid_ == k["id"]},
                                 {a: v[2] for (kid_, a), v in teyit.items() if kid_ == k["id"]}, x.get("zaman"),
                                 {a: v[3] for (kid_, a), v in teyit.items() if kid_ == k["id"]})
            yer[hedef_ay] = yer.get(hedef_ay, 0) + x["toplam"]
        aylar = []
        for m in range(1, 13):
            a = f"{yil}-{m:02d}"
            ty = teyit.get((k["id"], a))
            son = sonlar[a] if (ty or k.get("son_odeme_gunu")) else None
            od_yeni = yer.get(a, 0)
            # sahip 1 Kas (Fable L4b b): eski sistem kesildi — arşiv YALNIZ Evvel Yeni öncesi aylar için (Ziraat Ekim 111.000 mükerrerdi)
            e = (eski.get((k["id"], a)) or {}) if a < bas else {}
            od_e = int(e.get("odenen") or 0)
            od, iki_yerde = gecis_odenen(od_yeni, od_e)   # iki sistemde de varsa TOPLANMAZ — TEK kural (C-T1-08)
            ekstre, ekstre_kaynak = (ty[0] if ty else None), "teyit"
            asg = ty[4] if ty else None   # bankanın asgarisi (sahip 1 Kas)
            if ekstre is None and e.get("ekstre"):
                ekstre, ekstre_kaynak = int(e["ekstre"]), "eski"
            if ekstre is None:
                ekstre_kaynak = None
            if ekstre is None and od > 0:
                durum = "odeme_var"         # Codex: ekstre bilinmeden 'ödendi' DENMEZ
            elif ekstre is None and son and k.get("eklenme") and son < k["eklenme"]:
                durum = "once"              # S-B2: kart eklenmeden önce son günü geçmiş ay 'gecikti' değil (eski kartlarda eklenme boş → eski kural)
            else:   # TEK kural (çekirdek takvim_durumu — C-T1-11)
                durum = takvim_durumu(ekstre, od, son, bugun, once=a < bas)
                # bankanın asgarisi ödendi → borç kapanmadı ama vade karşılandı (kart özel; çekirdek değişmez)
                if durum in ("kismi", "gecikti") and asg and od >= asg - 100:
                    durum = "asgari_odendi"
                if durum == "gecikti" and ekstre is None:
                    durum = "ekstre_yok"   # 23 Ara: ekstresi hiç girilmemiş ay 'gecikti' (borç var) denmez — bilinmiyor
            aylar.append({"ay": a, "son_odeme": son.isoformat() if son else None, "ekstre": _tl_sayi(ekstre) if ekstre is not None else None,
                          "ekstre_kaynak": ekstre_kaynak, "odenen": _tl_sayi(od),
                          "kalan": _tl_sayi(max(0, ekstre - od)) if ekstre is not None else None, "durum": durum, "iki_yerde": iki_yerde,
                          "asgari": _tl_sayi(asg) if asg else None})
        out.append({"id": k["id"], "ad": k["ad"], "kimin": k.get("kimin"), "son_odeme_gunu": k.get("son_odeme_gunu"), "aylar": aylar,
                    "yil_odenen": round(sum(x["odenen"] for x in aylar), 2)})
    return {"yil": yil, "bugun": bugun.isoformat(), "baslangic": bas, "kartlar": out}


@router.get("/ozet")
def kart_ozet():
    _hazirla()
    with db() as (conn, cur):
        kartlar = kart_durumu(cur)
    bugun = _bugun()
    for k in kartlar:
        for x in ("_cipa_tarih", "_cipa_kul", "_cipa_zaman", "_limit", "_sonra_kr", "_bdh"):
            k.pop(x, None)
    goruldu, tekil = set(), []
    for k in kartlar:   # ortak limitli grup toplamda BİR kez
        anahtar = ("g", k["grup"]["ad"]) if k.get("grup") else ("k", k["id"])
        if anahtar not in goruldu:
            goruldu.add(anahtar)
            tekil.append(k)
    yaklasan = [k for k in kartlar if k["son_odeme"] and not k["son_odeme"].get("eski") and not k["son_odeme"].get("asgari_odendi")
                and k["son_odeme"]["gun_kaldi"] is not None and 0 <= k["son_odeme"]["gun_kaldi"] <= 7
                and (k["son_odeme"]["kalan"] is None or k["son_odeme"]["kalan"] > 0)]
    return {"bugun": bugun.isoformat(), "kartlar": kartlar,
            "toplam": {"limit": round(sum(k["limit"] or 0 for k in tekil), 2),
                       "kullanilabilir": round(sum(k["kullanilabilir"] or 0 for k in tekil), 2),
                       "son_odeme_kalan": round(sum((k["son_odeme"] or {}).get("kalan") or 0 for k in yaklasan), 2)},
            "yaklasan": [{"id": k["id"], "ad": k["ad"], **k["son_odeme"]} for k in sorted(yaklasan, key=lambda k: k["son_odeme"]["gun_kaldi"])],
            "not": "Kullanılabilir limit = son teyit + sonrasında ödeme formunda kartla ödenenler (−) ve kart borcu ödemeleri (+). "
                   "Bankadaki rakamı girdiğinde fark görünür."}


class TeyitBody(BaseModel):
    kullanilabilir: TrTutar
    tarih: Optional[str] = None
    ekstre_borc: Optional[TrTutar] = None
    asgari: Optional[TrTutar] = None   # bankanın yazdığı asgari (sahip 1 Kas) — hesaplanmaz
    son_odeme: Optional[str] = None
    not_: Optional[str] = None


@router.post("/{kid}/teyit")
def kart_teyit(kid: str, body: TeyitBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Bankanın uygulamasındaki KULLANILABİLİR LİMİT (+ istenirse ekstre borcu ve son ödeme tarihi) → yeni çıpa."""
    bugun = _bugun()
    try:
        tarih = date.fromisoformat((body.tarih or bugun.isoformat())[:10])
        son = date.fromisoformat(body.son_odeme[:10]) if body.son_odeme else None
    except ValueError:
        raise HTTPException(400, "Tarih YYYY-AA-GG olmalı")
    if tarih > bugun:
        raise HTTPException(400, "Gelecek tarihli teyit olmaz")
    if _kurus(body.kullanilabilir) < 0:   # matris KA-2 (Fable L4b A): bankada eksi kullanılabilir görünmez — kesin giriş hatası
        raise HTTPException(400, "Kullanılabilir limit eksi olamaz")
    if body.ekstre_borc is not None and _kurus(body.ekstre_borc) < 0:
        raise HTTPException(400, "Ekstre borcu eksi olamaz")
    asg = _kurus(body.asgari) if body.asgari is not None else 0
    if asg < 0:
        raise HTTPException(400, "Asgari eksi olamaz")
    if asg and body.ekstre_borc is None:
        raise HTTPException(400, "Asgari ancak ekstre borcuyla birlikte girilir")
    if asg and asg > _kurus(body.ekstre_borc):
        raise HTTPException(400, "Asgari ekstre borcundan büyük olamaz")
    _hazirla()
    with db() as (conn, cur):
        kim = _aktor(cur, x_evvel_oturum)
        hepsi = kart_durumu(cur)
        d = next((k for k in hepsi if k["id"] == kid), None)
        if not d:
            raise HTTPException(404, "Kart bulunamadı")
        lim = (max((k.get("_limit") or 0) for k in hepsi if (k.get("grup") or {}).get("ad") == d["grup"]["ad"]) if d.get("grup")
               else d.get("_limit")) or None   # ortak limitli grupta grubun limiti
        beklenen = None
        onceki_kaynak = (d.get("cipa") or {}).get("kaynak")
        d_acilis = _kurus(d["acilis_borc"]) if d.get("acilis_borc") else 0
        if d.get("grup"):
            if tarih == bugun and d["grup"]["kullanilabilir"] is not None:
                beklenen = _kurus(d["grup"]["kullanilabilir"])
        elif d["cipa"] and d["cipa"]["tarih"] <= tarih.isoformat():
            beklenen = int(d["_cipa_kul"]) + sum(t for g, t in d["_sonra_kr"] if g <= tarih.isoformat())   # ekrandaki 40 değil, hepsi
        eb = _kurus(body.ekstre_borc) if body.ekstre_borc is not None else None
        if eb is not None and son is None:
            son = _sonraki_son_odeme(d.get("kesim_gunu"), d.get("son_odeme_gunu"), tarih)
            if son is None:
                raise HTTPException(400, "Ekstrenin son ödeme gününü de yaz")
        cur.execute("""INSERT INTO ey_kart_teyit (id, kart_id, tarih, kullanilabilir, ekstre_borc, asgari, son_odeme, sistem_beklenen, kaynak, not_, girilen)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'elle',%s,%s)""",
                    ("kt-" + uuid.uuid4().hex[:12], kid, tarih, _kurus(body.kullanilabilir), eb, asg or None, son, beklenen,   # Codex P1: 0 ₺ ekstre de teyit
                     (body.not_ or "").strip()[:200] or None, kim))
    fark = (_kurus(body.kullanilabilir) - beklenen) if beklenen is not None else None
    if fark is None:
        msg = "Teyit kaydedildi — bundan sonra buradan hesaplanır"
    elif abs(fark) < 100:
        msg = "Teyit kaydedildi — sistemle TUTTU ✓"
    else:
        # sahip 1 Kas (Fable L4b): önceki çıpa eski sistemin TAHMİNİ ise (taksitleri bilmez) eksi fark eskiden devreden borç olabilir;
        # gerçek banka teyidinden sonra devreden borç zaten o rakamın içindedir → o durumda anılmaz (yanlış yere baktırmaz)
        if fark < 0 and onceki_kaynak == "eski_sistem":
            neden = "ilk gerçek banka teyidi — eskiden devreden borç / taksit olabilir" + (
                " (Tanımlar'da devreden borç " + _tl_tr(int(d_acilis)) + ")" if d_acilis else "")
        elif fark < 0:
            neden = "forma girilmemiş kart harcaması ya da banka faiz / ücreti olabilir"
        else:
            neden = "girilmemiş kart borcu ödemesi / iade olabilir"
        msg = f"Teyit kaydedildi — bankada {_tl_tr(abs(fark))} {'daha AZ' if fark < 0 else 'daha FAZLA'} kullanılabilir: " + neden
    if lim and _kurus(body.kullanilabilir) > lim:   # matris KA-1 (Fable L4b A): fazla ödemede banka limitin üstünü gösterir — engel değil, soru
        msg += f" · limitin {_tl_tr(_kurus(body.kullanilabilir) - lim)} üstünde — kartta alacak (fazla ödeme) var mı?"
    return {"ok": True, "mesaj": msg, "fark": _tl_sayi(fark) if fark is not None else None}


@router.post("/teyit/{tid}/sil")
def teyit_sil(tid: str, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Yanlış girilen teyidi geri al (önceki çıpa geçerli olur). E2E #19: SİLİNMEZ — 'geri_alindi' damgası + kim/ne zaman notu (iz)."""
    _hazirla()
    with db() as (conn, cur):
        kart_hazirla(cur)
        kim = __import__("evvel_yeni_cekirdek").merkez_aktor(cur, x_evvel_oturum)
        cur.execute("""UPDATE ey_kart_teyit SET kaynak='geri_alindi',
                              not_ = LEFT(COALESCE(not_ || ' · ', '') || 'geri alındı: ' || %s || ' ' || to_char(NOW() AT TIME ZONE 'Europe/Istanbul', 'DD.MM HH24:MI'), 400)
                        WHERE id=%s AND kaynak='elle' RETURNING id""", (kim, tid))
        if not cur.fetchone():
            raise HTTPException(404, "Teyit bulunamadı")
    return {"ok": True}


# 🧩 Bekleyen işler kayıt defterine (Kasa bu modülü tanımaz; modül kapanınca satırları da kalkar)
bekleyen_is_kaydet("kart", lambda cur, b: kart_isleri(cur, b["kayit"]))


# ✂️ ARŞİV SAĞLAMASI (24 Kas · Codex L4b D — YAZMAZ): Faz B eski okuyucuyu silmeden ÖNCE arşivin doğruluğunu KANITLAR.
# Arşivdeki "eski ödenen kart borcu" ↔ eski odeme_plani'ndan ŞİMDİ hesaplanan aynı çıktı. Eski tablo hâlâ ayakta olduğu için
# bugün ölçülebilir; silindikten sonra ölçülemez. Arşiv YOK (None) ile BOŞ arşiv ({}) ayrı sonuçlardır.
def kesim_sagla(cur) -> dict:
    from evvel_yeni_cekirdek import arsiv_cift_oku, arsiv_sagla, tablo_var
    ar = arsiv_cift_oku(cur, "kart", "eski_plan")
    canli = None
    if tablo_var(cur, "odeme_plani"):
        try:
            canli = _eski_plan(cur, arsivden=False)
        except Exception:  # noqa: BLE001 — sağlama hiçbir ekranı düşürmez
            canli = None
    return arsiv_sagla(ar, canli, lambda v: int((v or {}).get("odenen") or 0))


# ✂️ 1 KASIM SON AKTARIM (manifest 'kesim') — eski "Öde" ekranında ödenmişler BİR KEZ arşive; sonra takvim eski tabloyu okumaz.
def kesim_dondur(cur, yazan: str, ay: str) -> dict:
    if not __import__("evvel_yeni_cekirdek").tablo_var(cur, "odeme_plani"):   # eski okuyucu hatayı yutup {} döner — boş arşiv yazılmasın
        raise RuntimeError("eski odeme_plani okunamıyor — arşiv yazılmadı")
    n = __import__("evvel_yeni_cekirdek").arsiv_cift_yaz(cur, "kart", "eski_plan", _eski_plan(cur, arsivden=False), yazan)
    return {"kart_ay": n, "uyari": None if n else "0 satır — eski ödenen bulunamadı, kontrol et"}   # Fable: HTTP 200 ≠ yazıldı
