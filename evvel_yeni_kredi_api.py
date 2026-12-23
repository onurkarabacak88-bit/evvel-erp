"""🏦 EVVEL YENİ · KREDİLER (2026-10-17) — tak-çıkar modül (sektor: genel).

Sahip: "Krediler içinde kredi takvimi yapsak" (kira takvimi gibi) · "Tek yerden ödeme: ödemeyi yapınca direk düşecek".
  · Kredi tanımı: ad, tür, aylık taksit, ödeme günü, ilk taksit ayı, taksit sayısı (Evvel Yeni'nin KENDİ tablosu ey_kredi).
    İlk kurulumda eski borc_envanteri'nden BİR KEZ kopyalanır (tablo boşsa) — sonra eskiye bakılmaz.
  · 📋 TAKSİT PLANI (adım 166 · Codex L4b B · sahip 13 Ara "masa üstünde kredi çekildi sisteme ekle" = Vakıfbank KGF Nefes 5.000.000 ₺,
    ilk 5 taksit 148.750,00 sonra 207.602,55, son taksit 207.602,16): bankanın verdiği gerçek "aylık tutarı olan kredi" DEĞİL,
    belirli tarihlerde belirli tutarlarda ödeme planıdır. Taksitleri farklı olan kredinin planı ey_kredi_taksit'te satır satır durur
    (vade TARİHİ + kuruş tutar); takvimin beklediği tutar O SATIRDAN gelir, aylik_taksit ikinci bir hesap kaynağı DEĞİLDİR (plan_var).
    plan_var=TRUE ama satır yoksa eski tutara SESSİZCE dönülmez — "plan bozuk" denir (Codex: eksik plan borç yok sayılmaz).
  · Borç = her ay taksit (takvimde beklenen). Ödeme = Ödeme modülünde "Kredi taksiti" + hangi kredi (konu.kredi_id).
  · Takvim: kredi × 12 ay: beklenen · ödenen · durum (ödendi / kısmi / gecikti / yaklaşıyor / gelecek / önce = Evvel Yeni öncesi, kayıt yok).
KÖPRÜ (eski sistem kalkınca SİL — KESIM_LISTESI): `_eski_odenen` eski odeme_plani'nde ödenmiş taksitleri sayar (geçiş
süresince ödemeler hâlâ eski "Öde" ile yapılıyor; yoksa takvim yanlış 'gecikti' der). `_ilk_kopya` bir kerelik tanım kopyası.
Tak-çıkar: Ödeme'nin PUBLIC `odeme_listesi`ni, Kasa'nın PUBLIC `donem_baslangici`nı kullanır; kimse bu modülü import etmez.
"""

import logging
import uuid
from datetime import date

from evvel_yeni_cekirdek import TrTutar   # para alanı: Türkçe tutar kuralı (TEK yer)
from typing import Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from evvel_yeni_vt import db, savepoint
from evvel_yeni_cekirdek import aktor as _aktor, ay_kaydir, bugun as _bugun, kurus as _kurus, tl_sayi as _tl_sayi
from evvel_yeni_cekirdek import takvim_durumu
from evvel_yeni_kopru import gecis_odenen

router = APIRouter(prefix="/api/evvel-yeni/kredi", tags=["evvel-yeni-kredi"])
log = logging.getLogger(__name__)
_HAZIR = False


def _hazirla():
    global _HAZIR
    if _HAZIR:
        return
    with db() as (conn, cur):
        cur.execute("SET LOCAL lock_timeout = '3s'")
        cur.execute("SELECT pg_advisory_xact_lock(7012031)")   # Fable: çok işçide ilk kopya bir kez
        cur.execute("""CREATE TABLE IF NOT EXISTS ey_kredi (
            id TEXT PRIMARY KEY, ad TEXT NOT NULL, tur TEXT, aylik_taksit BIGINT NOT NULL, odeme_gunu INT NOT NULL,
            ilk_ay TEXT NOT NULL, taksit_sayisi INT, aktif BOOLEAN NOT NULL DEFAULT TRUE, eski_id TEXT,
            kim TEXT, olusturma TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
        try:   # Fable: daha önce mükerrer kopya oluşmuşsa index kurulamaz — modül yine çalışsın (log)
            with savepoint(cur, "sp_ey_kredi_idx"):
                cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS ey_kredi_eski_id ON ey_kredi(eski_id) WHERE eski_id IS NOT NULL")
        except Exception as e:  # noqa: BLE001
            log.warning("krediler: eski_id tekil index kurulamadı (mükerrer kopya?): %s", str(e)[:150])
        # 📋 taksit planı (adım 166) — taksitleri farklı kredinin TEK gerçeği; plan_var olmadan takvim eski formülle çalışır
        # Codex L6 P2-4: kolon/tablo VARSA ALTER/CREATE hiç çalıştırılmaz — "IF NOT EXISTS" bile ACCESS EXCLUSIVE kilidi ister
        from evvel_yeni_cekirdek import kolon_var as _kv, tablo_var as _tv
        if not _kv(cur, "ey_kredi", "plan_var"):
            cur.execute("ALTER TABLE ey_kredi ADD COLUMN IF NOT EXISTS plan_var BOOLEAN NOT NULL DEFAULT FALSE")
        if not _tv(cur, "ey_kredi_taksit"):
            cur.execute("""CREATE TABLE IF NOT EXISTS ey_kredi_taksit (
                id TEXT PRIMARY KEY, kredi_id TEXT NOT NULL, sira INT NOT NULL, vade DATE NOT NULL, tutar BIGINT NOT NULL,
                kim TEXT, olusturma TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
            cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS ey_kredi_taksit_sira ON ey_kredi_taksit(kredi_id, sira)")
            cur.execute("CREATE INDEX IF NOT EXISTS ey_kredi_taksit_kredi ON ey_kredi_taksit(kredi_id, vade)")
        if not _tv(cur, "ey_kredi_tutar"):   # 23 Ara: aylık taksit değişince geçmiş aylar eski tutarıyla kalır
            cur.execute("""CREATE TABLE IF NOT EXISTS ey_kredi_tutar (kredi_id TEXT NOT NULL, gecerli_ay TEXT NOT NULL, tutar BIGINT NOT NULL, kim TEXT,
                             zaman TIMESTAMPTZ NOT NULL DEFAULT NOW(), PRIMARY KEY (kredi_id, gecerli_ay))""")
        cur.execute("SELECT COUNT(*) AS n FROM ey_kredi")
        if int(dict(cur.fetchone())["n"]) == 0:
            _ilk_kopya(cur)
    _HAZIR = True


def _ilk_kopya(cur) -> None:
    """KÖPRÜ (bir kez): eski borc_envanteri'ndeki AKTİF krediler → ey_kredi. Taksit sayısı = eski toplam_vade (TOPLAM)."""
    try:
        with savepoint(cur, "sp_ey_kredi_kopya"):
            cur.execute("""SELECT id::text AS id, kurum, borc_turu, aylik_taksit, odeme_gunu, ilk_taksit_tarihi, baslangic_tarihi,
                                  toplam_vade, aktif FROM borc_envanteri WHERE COALESCE(aktif, TRUE) = TRUE""")
            for r in cur.fetchall() or []:
                r = dict(r)
                ilk = r.get("ilk_taksit_tarihi")
                if not ilk and r.get("baslangic_tarihi"):   # Codex: eski hesap — ilk taksit başlangıçtan BİR AY sonra
                    b0 = r["baslangic_tarihi"]
                    ilk = date(b0.year + (b0.month == 12), b0.month % 12 + 1, 1)
                if not r.get("aylik_taksit") or not ilk:
                    continue
                cur.execute("""INSERT INTO ey_kredi (id, ad, tur, aylik_taksit, odeme_gunu, ilk_ay, taksit_sayisi, eski_id, kim)
                               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'eski sistemden kopya') ON CONFLICT DO NOTHING""",
                            (str(uuid.uuid4()), (r["kurum"] or "Kredi").strip(), r.get("borc_turu"), _kurus(round(float(r["aylik_taksit"]), 2)),
                             int(r.get("odeme_gunu") or ilk.day), str(ilk)[:7], int(r["toplam_vade"]) if r.get("toplam_vade") else None, r["id"]))
    except Exception as e:  # noqa: BLE001
        log.warning("krediler: eski tanımlar kopyalanamadı: %s", str(e)[:150])


def _eski_odenen(cur, arsivden: bool = True) -> dict:
    """KÖPRÜ: eski sistemde ödenmiş taksitler {(eski_kredi_id, 'YYYY-AA'): kuruş}. 1 Kasım son aktarımından sonra arşivden."""
    if arsivden:
        ar = __import__("evvel_yeni_cekirdek").arsiv_cift_oku(cur, "kredi", "eski_odenen")
        if ar is not None:
            return ar
    out = {}
    try:
        with savepoint(cur, "sp_ey_kredi_eski"):
            cur.execute("""SELECT kaynak_id::text AS kid, TO_CHAR(COALESCE(referans_ay, tarih), 'YYYY-MM') AS ay,
                                  SUM(COALESCE(odenen_tutar, odenecek_tutar)) AS t
                             FROM odeme_plani WHERE kaynak_tablo='borc_envanteri' AND durum='odendi' GROUP BY 1, 2""")
            for r in cur.fetchall() or []:
                r = dict(r)
                out[(r["kid"], r["ay"])] = out.get((r["kid"], r["ay"]), 0) + _kurus(round(float(r["t"] or 0), 2))
    except Exception:  # noqa: BLE001 — eski sistem kalkmış olabilir
        if not arsivden:   # son aktarım: hata YUTULMAZ (boş arşiv yazılmasın)
            raise
    return out


def _krediler(cur, hepsi: bool = False) -> list:
    cur.execute("SELECT * FROM ey_kredi" + ("" if hepsi else " WHERE aktif") + " ORDER BY odeme_gunu, ad")
    return [dict(r) for r in cur.fetchall() or []]


def kredi_listesi(cur) -> list:
    """PUBLIC (Ödeme › kredi taksiti, B67): aktif krediler [{id, ad}] — çağıranın işleminde, tablo yoksa boş."""
    from evvel_yeni_cekirdek import tablo_var
    if not tablo_var(cur, "ey_kredi"):
        return []
    return [{"id": str(k["id"]), "ad": k["ad"]} for k in _krediler(cur)]


# 💰 PARA GİRİŞİ sağlayıcısı (tak-çıkar · IS 5ds · Codex L4b): "Kredi kullanımı" yalnız Krediler'de tanımlı krediye bağlanır —
# taksit planı burada kalır, giriş ikinci bir yükümlülük yazmaz (alt 'kredi' — alinan_borclar onu okur).
def _giris_kredi_dogrula(cur, b) -> dict:
    k = next((x for x in kredi_listesi(cur) if x["id"] == str(b.kredi_id or "")), None)
    if not k:
        raise HTTPException(400, "Krediyi seç — listede yoksa önce Krediler › + Kredi ekle")
    return {"bag": {"modul": "kredi", "id": k["id"]}, "kimden": k["ad"][:80], "not": f"{k['ad']} · kredi kullanımı"}


def _giris_kredi_secenek(cur) -> dict:
    return {"krediler": kredi_listesi(cur)}


try:
    import evvel_yeni_kasa_api as _kasa_giris
    _kasa_giris.giris_konusu_kaydet("kredi", _giris_kredi_dogrula, _giris_kredi_secenek)
except Exception:  # noqa: BLE001
    logging.getLogger(__name__).warning("kredi: para girişi konusu kaydedilemedi", exc_info=True)


def _yeni_odenen(cur) -> dict:
    """Ödeme modülünün PUBLIC özetinden (tek okuma): {(kredi_id, 'YYYY-AA'): kuruş} — ait olduğu ay (takvimden seçilen)."""
    import evvel_yeni_odeme_api as odeme
    out = {}
    for x in odeme.konu_odemeleri(cur, "kredi"):
        if not x.get("kredi_id"):
            continue
        k = (x["kredi_id"], (x.get("donem") or x.get("ait_ay") or x["tarih"])[:7])
        out[k] = out.get(k, 0) + int(x["toplam"])
    return out


from evvel_yeni_cekirdek import ay_gunu as _gun  # noqa: E402 — vade günü TEK kural (T1-10)


# 📋 TAKSİT PLANI (adım 166 · Codex L4b B) — plan satırları planlı kredinin TEK gerçeği
def _plan_oku(cur, kredi_ids: list) -> dict:
    """{kredi_id: [{'sira', 'vade': date, 'tutar': kuruş}]} — sıraya göre. Tablo yoksa boş (çağıranın işlemi bozulmaz)."""
    from evvel_yeni_cekirdek import tablo_var
    if not kredi_ids or not tablo_var(cur, "ey_kredi_taksit"):
        return {}
    cur.execute("""SELECT kredi_id::text AS kid, sira, vade, tutar FROM ey_kredi_taksit
                    WHERE kredi_id = ANY(%s) ORDER BY sira""", (list(kredi_ids),))
    out: dict = {}
    for r in cur.fetchall() or []:
        r = dict(r)
        out.setdefault(r["kid"], []).append({"sira": int(r["sira"]), "vade": r["vade"], "tutar": int(r["tutar"])})
    return out


def _plan_uret(ilk_vade: date, adet: int, tutar: int, ilk_adet: int = 0, ilk_tutar: int = 0, son_tutar: int = 0) -> list:
    """Bankanın planını ÜRETEN tek hesap (önizleme ile kayıt AYNI yerden — iki hesap olmasın).
    ilk_adet taksit ilk_tutar, kalanı tutar; son_tutar verilmişse SON taksit o (yuvarlama kalanı, ör. 207.602,16)."""
    ilk_ay = f"{ilk_vade.year:04d}-{ilk_vade.month:02d}"
    out = []
    for i in range(adet):
        a = ay_kaydir(ilk_ay, i)
        t = ilk_tutar if i < ilk_adet else tutar
        if son_tutar and i == adet - 1:
            t = son_tutar
        out.append({"sira": i + 1, "vade": _gun(int(a[:4]), int(a[5:7]), ilk_vade.day), "tutar": int(t)})
    return out


def _plan_ozet(satirlar: list) -> dict:
    """Önizleme özeti: aynı tutarlı gruplar (ör. 5 × 148.750 · 42 × 207.602,55 · 1 × 207.602,16) + toplam."""
    gruplar = []
    for s in satirlar:
        if gruplar and gruplar[-1]["tutar"] == _tl_sayi(s["tutar"]):
            g = gruplar[-1]
            g["adet"] += 1
            g["son"] = s["vade"].isoformat()
        else:
            gruplar.append({"tutar": _tl_sayi(s["tutar"]), "adet": 1, "ilk": s["vade"].isoformat(), "son": s["vade"].isoformat()})
    return {"adet": len(satirlar), "toplam": _tl_sayi(sum(s["tutar"] for s in satirlar)), "gruplar": gruplar,
            "ilk_vade": satirlar[0]["vade"].isoformat() if satirlar else None,
            "son_vade": satirlar[-1]["vade"].isoformat() if satirlar else None}


@router.get("/liste")
def liste():
    """Ödeme formu için: aktif krediler (ad, taksit)."""
    _hazirla()
    with db() as (conn, cur):
        kr = _krediler(cur)
        pl = _plan_oku(cur, [k["id"] for k in kr if k.get("plan_var")])
        bg, tg = _bugun(), _tutar_gecmisi(cur)
        out = []
        for k in kr:
            gt = _gecerli_taksit(k, pl.get(k["id"]) if k.get("plan_var") else None, bg, tg)
            # Codex L6 P1-3: planı bozuk kredide tutar ÖNERİLMEZ, bozukluk söylenir (sessizce eski tutara dönmek yanıltır)
            out.append({"id": k["id"], "ad": k["ad"], "odeme_gunu": k["odeme_gunu"],
                        "taksit": _tl_sayi(gt) if gt is not None else None, "plan_bozuk": gt is None})
        return {"krediler": out}


def _kaynaklar(cur) -> dict:
    """Takvim hesabının okumaları — birden çok yıl isteyen çağıran bir kez okur."""
    return {"eski": _eski_odenen(cur), "bas": __import__("evvel_yeni_cekirdek").borc_baslangici(cur), "yeni": _yeni_odenen(cur), "tutar": _tutar_gecmisi(cur)}


def kredi_aylari(cur, yil: int, bugun: date, kaynak: Optional[dict] = None) -> tuple:
    """Kredi takviminin TEK hesabı (takvim ekranı + Bekleyen işler okur — kira_aylari ile aynı yapı). Dönüş (krediler, dönem başı)."""
    kr = _krediler(cur)
    q = kaynak or _kaynaklar(cur)
    eski, bas, yeni, tutarlar = q["eski"], q["bas"], q["yeni"], q["tutar"]
    planlar = _plan_oku(cur, [k["id"] for k in kr if k.get("plan_var")])
    aylar = [f"{yil}-{m:02d}" for m in range(1, 13)]
    out = []
    for k in kr:
        plan = planlar.get(k["id"]) if k.get("plan_var") else None
        # plan_var ama satır YOK: eski tutara sessizce dönülmez (Codex) — ay "yok", ekranda "plan bozuk" denir
        plan_bozuk = bool(k.get("plan_var")) and not plan
        if plan:   # planlı kredide başlangıç / bitiş / adet SATIRLARDAN çıkar (ikinci hesap kaynağı yok)
            ay_tutar: dict = {}
            ay_vade: dict = {}
            for s in plan:
                a = s["vade"].isoformat()[:7]
                ay_tutar[a] = ay_tutar.get(a, 0) + s["tutar"]
                ay_vade[a] = min(ay_vade[a], s["vade"]) if a in ay_vade else s["vade"]
            ilk_ay = min(ay_tutar)
            son_ay = max(ay_tutar)
        else:
            ay_tutar, ay_vade = {}, {}
            ilk_ay = k["ilk_ay"]
            son_ay = ay_kaydir(k["ilk_ay"], k["taksit_sayisi"] - 1) if k.get("taksit_sayisi") else None
        satir = []
        for a in aylar:
            if plan:
                aktif_ay = a in ay_tutar
                bek = ay_tutar.get(a, 0)
                vade = ay_vade.get(a) or _gun(int(a[:4]), int(a[5:7]), k["odeme_gunu"])
            else:
                aktif_ay = (not plan_bozuk) and a >= k["ilk_ay"] and (son_ay is None or a <= son_ay)
                bek = _ay_taksiti(k, tutarlar, a) if aktif_ay else 0
                vade = _gun(int(a[:4]), int(a[5:7]), k["odeme_gunu"])
            # Fable+Codex: aynı taksit iki sistemde de girilmişse TOPLANMAZ — yeni kayıt varsa eski sayılmaz; ikisi de varsa işaret
            od_y = yeni.get((k["id"], a), 0)
            od_e = eski.get((k.get("eski_id"), a), 0) if k.get("eski_id") else 0
            od, iki_yerde = gecis_odenen(od_y, od_e)   # toplanmaz (aynı taksit olabilir); büyüğü + işaret — TEK kural (C-T1-08)
            if not aktif_ay:
                durum = "yok"
            else:   # TEK kural (çekirdek takvim_durumu — C-T1-11)
                durum = takvim_durumu(bek, od, vade, bugun, once=a < bas)
            # adım 166 (Codex): "ödendi" diyen hücrede kuruş kalanı kalmaz — tolerans tek yerde (0,39 ₺ son taksit sahte alarmı)
            kalan = 0 if durum in ("odendi", "yok") else max(0, bek - od)
            satir.append({"ay": a, "beklenen": _tl_sayi(bek), "odenen": _tl_sayi(od), "kalan": _tl_sayi(kalan),
                          "durum": durum, "vade": vade.isoformat(), "iki_yerde": iki_yerde})
        gt = _gecerli_taksit(k, plan, bugun, tutarlar)
        out.append({"id": k["id"], "ad": k["ad"], "tur": k.get("tur"), "taksit": _tl_sayi(gt) if gt is not None else None,
                    "odeme_gunu": k["odeme_gunu"], "ilk_ay": ilk_ay, "son_ay": son_ay, "aylar": satir,
                    "plan_var": bool(k.get("plan_var")), "plan_bozuk": plan_bozuk, "plan_adet": len(plan) if plan else None,
                    "plan_ozet": _plan_ozet(plan)["gruplar"] if plan else None,
                    "yil_beklenen": _tl_sayi(sum(int(round(x["beklenen"] * 100)) for x in satir)),
                    "yil_odenen": _tl_sayi(sum(int(round(x["odenen"] * 100)) for x in satir))})
    return out, bas


def _tutar_gecmisi(cur) -> dict:
    """{kredi_id: [(ay, kuruş)…]} — plansız kredinin taksit sürümleri (yalnız tutarı değişmiş kredilerde satır var)."""
    from evvel_yeni_cekirdek import tablo_var
    if not tablo_var(cur, "ey_kredi_tutar"):
        return {}
    cur.execute("SELECT kredi_id, gecerli_ay, tutar FROM ey_kredi_tutar ORDER BY gecerli_ay")
    out: dict = {}
    for r in [dict(x) for x in cur.fetchall() or []]:
        out.setdefault(r["kredi_id"], []).append((r["gecerli_ay"], int(r["tutar"])))
    return out


def _ay_taksiti(k: dict, gecmis: dict, ay: str) -> int:
    g = [t for a, t in gecmis.get(k["id"], []) if a <= ay]
    return g[-1] if g else int(k["aylik_taksit"])


def _gecerli_taksit(k: dict, plan: Optional[list], bugun: date, tutarlar: Optional[dict] = None) -> Optional[int]:
    """Ödeme formunun öneri tutarı: planlı kredide BU AYIN (yoksa sıradaki, yoksa son) taksiti — sabit aylik_taksit yanıltmasın.
    Codex L6 P1-3: plan_var ama satır yoksa SESSİZCE aylik_taksit'e dönülmez — tutar önerilmez (bilinmeyen borç ≠ sıfır borç)."""
    if k.get("plan_var") and not plan:
        return None
    if not plan:
        return _ay_taksiti(k, tutarlar or {}, f"{bugun.year:04d}-{bugun.month:02d}")
    bu_ay = f"{bugun.year:04d}-{bugun.month:02d}"
    for s in plan:
        if s["vade"].isoformat()[:7] == bu_ay:
            return s["tutar"]
    for s in plan:
        if s["vade"] >= bugun:
            return s["tutar"]
    return plan[-1]["tutar"]


@router.get("/takvim")
def takvim(yil: Optional[int] = None):
    _hazirla()
    bugun = _bugun()
    yil = yil or bugun.year
    import evvel_yeni_kasa_api as kasa
    with db() as (conn, cur):
        out, bas = kredi_aylari(cur, yil, bugun)
        # B67: krediye bağlanmamış kredi taksiti ödemeleri — takvimde 'ödendi' görünmez; Ödeme defteri › Düzelt ile bağlanır (kayıp olmasın)
        import evvel_yeni_odeme_api as _od
        bagsiz = [{"id": x["id"], "tarih": x["tarih"], "toplam": _tl_sayi(int(x["toplam"]))} for x in _od.konu_odemeleri(cur, "kredi")
                  if not x.get("kredi_id") and not (x.get("konu") or {}).get("borc_ref")]   # D-1: alınan borç geri ödemesi taksit değil
        # F3.9 D-1 (sim 26 Eki · Opus + Fable + Codex A): dış girişte "Borç alındı / Kredi çekildi" — Kasa'nın PUBLIC kapısından (tek gerçek)
        alinan = kasa.alinan_borclar(cur)
    aylar = [f"{yil}-{m:02d}" for m in range(1, 13)]
    ay_top = [{"ay": a, "beklenen": round(sum(k["aylar"][i]["beklenen"] for k in out), 2),
               "odenen": round(sum(k["aylar"][i]["odenen"] for k in out), 2)} for i, a in enumerate(aylar)]
    return {"yil": yil, "bugun": bugun.isoformat(), "baslangic": bas, "krediler": out, "ay_toplam": ay_top, "bagsiz": bagsiz,
            "alinan_borclar": alinan}


_AY_AD = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık")


def _bekleyen(cur, baglam: dict) -> list:
    """Bekleyen işler › Ödemeler (sahip 29 Eki "kredi taksiti olsun" · L4b Fable e): kredi başına TEK satır — son 3 ayın GECİKEN
    taksiti (kırmızı) ya da 7 gün içinde gelen taksit (amber). Eşik çekirdek takvim_durumu (kart / kira ile aynı); ödeme girilince
    (Ödeme PUBLIC konu_odemeleri 'kredi') kendiliğinden düşer — Gördüm / kalıcı kayıt yok. İki sistemde birden ödenmiş ay ve
    krediye bağsız ödemeler düşmez (takvim ekranında görünür)."""
    bugun = _bugun()
    bu_ay = bugun.strftime("%Y-%m")
    pencere = {ay_kaydir(bu_ay, i) for i in range(-11, 2)}   # son 12 ay + gelecek ayın ilk günleri (3 aydan eski taksit listeden düşüyordu)
    kred = {}
    with savepoint(cur, "sp_ey_kredi_bekleyen"):   # okuma hatası ortak işlemi bozmasın
        q = _kaynaklar(cur)
        for yil in sorted({int(a[:4]) for a in pencere}):
            krs, _bas = kredi_aylari(cur, yil, bugun, q)
            for k in krs:
                d = kred.setdefault(k["id"], {"ad": k["ad"], "gec": [], "yak": [], "bozuk": False})
                d["bozuk"] = d["bozuk"] or bool(k.get("plan_bozuk"))
                for a in k["aylar"]:
                    if a["ay"] not in pencere or a["iki_yerde"] or a["kalan"] <= 0:
                        continue
                    if a["durum"] == "gecikti" and a["ay"] <= bu_ay:
                        d["gec"].append(a)
                    elif a["durum"] in ("yaklasiyor", "kismi") and 0 <= (date.fromisoformat(a["vade"]) - bugun).days <= 7:
                        d["yak"].append(a)
    out = []
    tl = lambda x: f"{x:,.0f}".replace(",", ".")  # noqa: E731
    for kid, d in kred.items():
        if d.get("bozuk"):   # Codex L6 P1-3: planı bulunamayan kredi SESSİZCE listeden düşmez — borç bilinmiyor, sıfır değil
            out.append({"tur": "kredi_plan_bozuk", "genel": True, "grup": "odeme", "id": f"kredi-plan:{kid}", "tarih": bugun.isoformat(),
                        "kirmizi": True, "yas_yok": True, "etiket": "🏦 Taksit planı bulunamadı", "ad": d["ad"],
                        "alt": "Bu kredinin taksit planı okunamıyor — taksitler takvimde görünmüyor. Krediler ekranından planı yeniden yaz.",
                        "sayfa": "kredi_takvimi", "dugme": "Kredi takvimi"})
            continue
        gec = bool(d["gec"])
        g = sorted(d["gec"] or d["yak"], key=lambda a: a["ay"])
        if not g:
            continue
        aylar = ", ".join(_AY_AD[int(a["ay"][5:7]) - 1] for a in g)
        v = g[0]["vade"]
        gun = abs((date.fromisoformat(v) - bugun).days)
        sure = (f"{gun} gün geçti" if gun else "bugün") if gec else ("bugün" if gun == 0 else f"{gun} gün kaldı")
        out.append({"tur": "kredi_taksit", "genel": True, "grup": "odeme", "id": f"kredi:{kid}", "tarih": v, "kirmizi": gec, "yas_yok": True,   # süre alt metinde (Fable L6-112: çift süre)
                    "etiket": "🏦 Taksit gecikti" if gec else "🏦 Kredi taksiti", "ad": d["ad"],
                    "alt": f"{aylar} taksiti · {tl(sum(a['kalan'] for a in g))} ₺ kalan · son gün {v[8:10]}.{v[5:7]} ({sure})",
                    "sayfa": "kredi_takvimi", "dugme": "Kredi takvimi"})
    return out


from evvel_yeni_cekirdek import bekleyen_is_kaydet  # noqa: E402
bekleyen_is_kaydet("kredi", _bekleyen)


class PlanBody(BaseModel):
    """Taksitleri farklı kredinin planı — sahip 7 alan yazar, satırları sunucu üretir (banka faizi HESAPLANMAZ)."""
    ilk_vade: str                            # ilk taksitin VADE TARİHİ (YYYY-AA-GG) — ay + ödeme günü buradan çıkar
    adet: int                                # toplam taksit sayısı
    tutar: TrTutar                           # olağan taksit tutarı
    ilk_adet: Optional[int] = None           # ilk kaç taksit farklı (ödemesiz dönem faizi)
    ilk_tutar: Optional[TrTutar] = None      # o taksitlerin tutarı
    son_tutar: Optional[TrTutar] = None      # son taksit farklıysa (yuvarlama kalanı)


class KrediBody(BaseModel):
    ad: str
    tur: Optional[str] = None
    aylik_taksit: Optional[TrTutar] = None   # plan verildiyse GEREKMEZ (plan tek gerçek)
    odeme_gunu: Optional[int] = None
    ilk_ay: Optional[str] = None
    taksit_sayisi: Optional[int] = None
    aktif: bool = True
    plan: Optional[PlanBody] = None
    gecerli_ay: Optional[str] = None         # düzeltmede: yeni aylık taksit hangi aydan geçerli (boş = bu ay)
    istek_id: Optional[str] = None


def _plan_dogrula(p: PlanBody) -> tuple:
    """(satırlar, ilk_vade) — tek doğrulama yeri; önizleme ile kayıt aynı kuralı kullanır."""
    try:
        iv = date.fromisoformat(str(p.ilk_vade)[:10])
    except ValueError:
        raise HTTPException(400, "İlk taksit tarihi GG.AA.YYYY olarak seçilmeli")
    if not 1 <= int(p.adet) <= 600:
        raise HTTPException(400, "Taksit sayısı 1–600")
    t = _kurus(p.tutar)
    if t <= 0:
        raise HTTPException(400, "Taksit tutarını gir")
    ia = int(p.ilk_adet or 0)
    it = _kurus(p.ilk_tutar) if p.ilk_tutar is not None else 0
    if (ia > 0) != (it > 0):
        raise HTTPException(400, "İlk taksitler farklıysa HEM kaç taksit HEM tutarı yazılmalı")
    if ia and not 1 <= ia < int(p.adet):
        raise HTTPException(400, "İlk farklı taksit sayısı toplam taksitten küçük olmalı")
    st = _kurus(p.son_tutar) if p.son_tutar is not None else 0
    if st < 0 or (p.son_tutar is not None and st <= 0):
        raise HTTPException(400, "Son taksit tutarı 0 olamaz")
    if st and int(p.adet) < 2:
        raise HTTPException(400, "Tek taksitli kredide 'son taksit farklı' olmaz")
    # Codex L6 P2-5: son taksit tarihi taşarsa üretici yakalanmayan hata verirdi (ör. 9999-12 + 1 ay) — 400 ile durdurulur
    son = ay_kaydir(f"{iv.year:04d}-{iv.month:02d}", int(p.adet) - 1)
    if not 1900 <= int(son[:4]) <= 2200:
        raise HTTPException(400, "Son taksit tarihi makul değil — ilk taksit tarihini ve taksit sayısını kontrol et")
    return _plan_uret(iv, int(p.adet), t, ia, it, st), iv


def _dogrula(b: KrediBody):
    """Plan YOKSA eski kural (tek aylık taksit). Plan VARSA tutar / gün / ay / adet PLANDAN çıkar — ikinci kaynak yok."""
    if not b.ad.strip():
        raise HTTPException(400, "Kredinin adını yaz")
    if b.plan is not None:
        satirlar, iv = _plan_dogrula(b.plan)
        return _kurus(b.plan.tutar), iv.day, f"{iv.year:04d}-{iv.month:02d}", len(satirlar), satirlar
    if b.aylik_taksit is None or b.odeme_gunu is None or not b.ilk_ay:
        raise HTTPException(400, "Aylık taksit, ödeme günü ve ilk taksit ayı gerekli")
    if not 1 <= int(b.odeme_gunu) <= 31:
        raise HTTPException(400, "Ödeme günü 1–31")
    try:
        date.fromisoformat(b.ilk_ay[:7] + "-01")
    except ValueError:
        raise HTTPException(400, "İlk taksit ayı YYYY-AA")
    if b.taksit_sayisi is not None and not 1 <= b.taksit_sayisi <= 600:
        raise HTTPException(400, "Taksit sayısı 1–600")
    t = _kurus(b.aylik_taksit)
    if t <= 0:
        raise HTTPException(400, "Aylık taksit gir")
    return t, int(b.odeme_gunu), b.ilk_ay[:7], b.taksit_sayisi, None


def _plan_yaz(cur, kid: str, satirlar: list, kim: str) -> None:
    """Planı TOPLUCA yazar (eskisi silinir) — yalnız ödeme kaydı yokken çağrılır (kredi_duzelt kapısı)."""
    cur.execute("DELETE FROM ey_kredi_taksit WHERE kredi_id = %s", (kid,))
    for s in satirlar:
        cur.execute("INSERT INTO ey_kredi_taksit (id, kredi_id, sira, vade, tutar, kim) VALUES (%s,%s,%s,%s,%s,%s)",
                    (str(uuid.uuid4()), kid, s["sira"], s["vade"], s["tutar"], kim))
    cur.execute("UPDATE ey_kredi SET plan_var = TRUE WHERE id = %s", (kid,))


@router.post("/plan/onizleme")
def plan_onizleme(p: PlanBody):
    """YAZMAZ — sahip 'Planı göster' deyince aynı üreticiden gruplar + toplam (ekran bunları yazar) ve satırların tamamı."""
    satirlar, _iv = _plan_dogrula(p)
    ozet = _plan_ozet(satirlar)
    ozet["satirlar"] = [{"sira": s["sira"], "vade": s["vade"].isoformat(), "tutar": _tl_sayi(s["tutar"])} for s in satirlar]
    return ozet


@router.post("")
def kredi_ekle(b: KrediBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    _hazirla()
    t, gun, ilk_ay, adet, satirlar = _dogrula(b)
    with db() as (conn, cur):
        kid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"evvel-kredi:{b.istek_id[:64]}")) if b.istek_id else str(uuid.uuid4())
        kim = _aktor(cur, x_evvel_oturum)
        cur.execute("SELECT 1 FROM ey_kredi WHERE id=%s", (kid,))
        if cur.fetchone():
            return {"ok": True, "id": kid, "tekrar": True, "mesaj": "Bu kredi zaten eklendi"}
        cur.execute("""INSERT INTO ey_kredi (id, ad, tur, aylik_taksit, odeme_gunu, ilk_ay, taksit_sayisi, aktif, kim)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (kid, b.ad.strip()[:120], b.tur, t, gun, ilk_ay, adet, b.aktif, kim))
        if satirlar:
            _plan_yaz(cur, kid, satirlar, kim)
    return {"ok": True, "id": kid, "mesaj": f"Kredi eklendi · {len(satirlar)} taksitlik plan yazıldı" if satirlar else "Kredi eklendi"}


@router.post("/{kid}")
def kredi_duzelt(kid: str, b: KrediBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    _hazirla()
    if not b.ad.strip():
        raise HTTPException(400, "Kredinin adını yaz")
    with db() as (conn, cur):
        cur.execute("SELECT * FROM ey_kredi WHERE id = %s", (kid,))
        m = cur.fetchone()
        if not m:
            raise HTTPException(404, "Kredi bulunamadı")
        m = dict(m)
        if b.plan is None and m.get("plan_var"):
            # Planlı kredide ad / tür / aktif değişir; tutar · gün · ay · adet PLANDAN gelir (form o alanları göstermez)
            t, gun, ilk_ay, adet, satirlar = m["aylik_taksit"], m["odeme_gunu"], m["ilk_ay"], m["taksit_sayisi"], None
        else:
            t, gun, ilk_ay, adet, satirlar = _dogrula(b)
        if satirlar:
            # Codex: ödeme bulunan kredide plan TOPLUCA yeniden üretilmez (geçmiş ayların beklediği tutar kayar)
            # L6 P1-2: kontrol ile yazım arasına ödeme girmesin — ödeme yazıcısının aldığı AYNI kilit (çekirdek KASA_KILIT)
            from evvel_yeni_cekirdek import kilit as _para_kilidi
            _para_kilidi(cur)
            eski = _eski_odenen(cur) if m.get("eski_id") else {}   # L6 P1-1: ESKİ sistemde / arşivde ödenmiş taksit de sayılır
            if any(k[0] == kid for k in _yeni_odenen(cur)) or any(k[0] == m["eski_id"] for k in eski):
                raise HTTPException(409, "Bu kredide ödeme kaydı var — taksit planı topluca yeniden üretilmez")
        kim = _aktor(cur, x_evvel_oturum)
        ga = (b.gecerli_ay or _bugun().strftime("%Y-%m"))[:7]
        try:
            date.fromisoformat(ga + "-01")
        except ValueError:
            raise HTTPException(400, "Yeni taksitin geçerli olduğu ay YYYY-AA")
        if b.plan is None and not m.get("plan_var") and int(t) != _ay_taksiti(m, _tutar_gecmisi(cur), ga):
            # ilk sürüm = bugüne kadarki tutar (baştan); sonra yeni tutar seçilen aydan itibaren
            cur.execute("INSERT INTO ey_kredi_tutar (kredi_id, gecerli_ay, tutar, kim) SELECT %s,'0001-01',%s,%s WHERE NOT EXISTS (SELECT 1 FROM ey_kredi_tutar WHERE kredi_id=%s)",
                        (kid, m["aylik_taksit"], kim, kid))
            cur.execute("DELETE FROM ey_kredi_tutar WHERE kredi_id=%s AND gecerli_ay > %s", (kid, ga))
            cur.execute("""INSERT INTO ey_kredi_tutar (kredi_id, gecerli_ay, tutar, kim) VALUES (%s,%s,%s,%s)
                           ON CONFLICT (kredi_id, gecerli_ay) DO UPDATE SET tutar=EXCLUDED.tutar, kim=EXCLUDED.kim, zaman=NOW()""", (kid, ga, t, kim))
        cur.execute("""UPDATE ey_kredi SET ad=%s, tur=%s, aylik_taksit=%s, odeme_gunu=%s, ilk_ay=%s, taksit_sayisi=%s, aktif=%s, kim=%s
                       WHERE id=%s""", (b.ad.strip()[:120], b.tur, t, gun, ilk_ay, adet, b.aktif, kim, kid))
        if satirlar:
            _plan_yaz(cur, kid, satirlar, kim)
    return {"ok": True, "mesaj": ("Kredi güncellendi" + (f" · {len(satirlar)} taksitlik plan yazıldı" if satirlar else ""))
            if b.aktif else "Kredi kapatıldı (takvimden kalktı)"}


# ✂️ 1 KASIM SON AKTARIM (manifest 'kesim') — eski "Öde" ekranında ödenmişler BİR KEZ arşive; sonra takvim eski tabloyu okumaz.
def kesim_dondur(cur, yazan: str, ay: str) -> dict:
    if not __import__("evvel_yeni_cekirdek").tablo_var(cur, "odeme_plani"):   # eski okuyucu hatayı yutup {} döner — boş arşiv yazılmasın
        raise RuntimeError("eski odeme_plani okunamıyor — arşiv yazılmadı")
    n = __import__("evvel_yeni_cekirdek").arsiv_cift_yaz(cur, "kredi", "eski_odenen", _eski_odenen(cur, arsivden=False), yazan)
    return {"kredi_ay": n, "uyari": None if n else "0 satır — eski ödenen bulunamadı, kontrol et"}   # Fable: HTTP 200 ≠ yazıldı
