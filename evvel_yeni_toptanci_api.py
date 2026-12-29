"""🚚 EVVEL YENİ · TOPTANCILAR (2026-10-16) — genel hatlar. Sahip + Codex + Fable kurgusu.

Sahip: mal hem depoya hem şubeye gelir · borç TESLİMDE doğar · fatura bazen gelir bazen gelmez · ödeme çoğu vadeli,
genelde kartla (Ödeme formundan) · sipariş AYRI alan · teslimi ŞUBE PANELİ girer; fatura geldiyse tutarı yazar,
gelmediyse kâğıtta fiyat yoksa tutarı göremez.

TEK KAYIT = TESLİM (ey_toptanci_teslim). İçinde hem TAHMİNİ hem KESİN tutar:
  · kesin_tutar: şubenin yazdığı fatura/fiş tutarı ya da merkezin sonradan girdiği → borç bu.
  · tahmini: adet × birim fiyat (önce bu toptancının önceki kesinleşmiş teslimlerinden çıkan birim fiyat,
    yoksa ürünün son alış fiyatı KDV dahil, yoksa katalog) — fiyatı olmayan kalem UYDURULMAZ ("fiyat eksik").
  · Fatura gelince AYNI kaydın kesin_tutarı dolar → yeni borç açılmaz → çift sayım yapısal olarak imkânsız
    (eski Evvel'in GRNI + fatura çift sayımı burada olamaz).
BORÇ = açılış + Σ(kesin ya da tahmini) − Σ ödeme (Ödeme formu, konu=Toptancı). Ekranda kesin · tahmini · tutarı
bilinmeyen ayrı. Vadesi geçen = ödemeler en eski borçtan düşülerek EKRANDA hesaplanır (hiçbir yere yazılmaz; FIFO sonra).
Sapma: kesin tutar tahminden %30+ farklıysa uyarı (koli/adet karışmış olabilir).
"""

import json
import logging
import uuid
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from evvel_yeni_cekirdek import TrTutar   # para alanı: Türkçe tutar kuralı (TEK yer)
from evvel_yeni_cekirdek import tl as _tl_tr   # Türkçe para biçimi TEK yer (f-string içinde iç içe tırnak YOK — canlı Python 3.11)
from typing import List, Optional

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from evvel_yeni_vt import db, savepoint
from evvel_yeni_kasa_api import kasa_hazirla as _hazirla, kasa_kayitlari as _yukle
from evvel_yeni_cekirdek import merkez_aktor
from evvel_yeni_cekirdek import aktor as _aktor, bugun as _bugun, is_gunu as _is_gunu, kurus as _kurus, tl_sayi as _tl_sayi, bekleyen_is_kaydet

router = APIRouter(prefix="/api/evvel-yeni/toptanci", tags=["evvel-yeni-toptanci"])
log = logging.getLogger(__name__)
_HAZIR = False
SAPMA_ORAN = 0.30   # (eski) — adım 169'dan beri yalnız GERİYE UYUMLULUK için; kullanılmıyor
# 📈 adım 169 (sahip 14 Ara "bu sapmayı yüzde 5 indir"): UYARI eşiği %5. ÖĞRENME ayrı kural (_fiyat_ogren): yalnız TEK kalemli
# teslimde, sapma ≤ %5 ise; çok kalemli teslimde oranla dağıtma KALKTI (Sıcak Çikolata 384,54 ↔ faturada 479,75 — farkı bütün
# kalemlere eşit oranda yaymak yanlış fiyat öğretiyordu). Çok kalemde gerçek fiyat: "Faturadaki fiyatları gir" (kalem_fiyat_yaz).
SAPMA_UYARI = 0.05
SAPMA_OGRENME = 0.05
BILINMEYEN_UYARI_GUN = 7


def _kr(x) -> int:
    """Kuruşa YUVARLAYARAK çevir (KDV / oran çarpımı) — çekirdek kurus_yuvarla (Dalga 4, F#5: aynısının kopyasıydı)."""
    from evvel_yeni_cekirdek import kurus_yuvarla
    return kurus_yuvarla(x)


def _kdv_kesir(oran) -> Decimal:
    """kalem_kdv_oran KESİR saklıyor (0.10 = %10); yüzde (10) gelirse çevir. Önceki '/100' KDV'yi binde bire indiriyordu
    (Espresso 750 ₺ + %1 = 757,50 olmalıyken 750,75 gösteriyordu)."""
    o = Decimal(str(oran or 0))
    return o / 100 if o >= 1 else o


def toptanci_hazirla(cur) -> None:
    """Canlı 503 dersi (2026-10-19): ayrı bağlantı (havuz dolu / kilit) düşüyordu → hazırlık ÇAĞIRANIN işleminde, SAVEPOINT +
    kısa lock_timeout ile ve yalnız EKSİK olanı kurar. Bayrak ancak bir SONRAKİ çağrıda nesneler (işlenmiş) görülünce açılır —
    çağıranın işlemi geri alınsa da 'tablo yok + bayrak açık' kalmaz (Fable E1 #1)."""
    global _HAZIR
    if _HAZIR:
        return
    if (__import__("evvel_yeni_cekirdek").tablo_var(cur, "ey_toptanci_belge", "idx_ey_top_belge", "ey_urun_fiyat_gecmis", "ey_toptanci_teslim",
                                                    "idx_ey_top_teslim_sube_gun", "ey_urun_fiyat_gecmis_iptal")   # adım 169b: yeni tablo da kısa yolda sorulur
            and _kolon_var(cur, "ey_toptanci_belge", "iptal_zaman") and _kolon_var(cur, "ey_toptanci", "vade_gun")
            and _kolon_var(cur, "ey_toptanci_teslim", "fatura_istek_zaman")):
        _HAZIR = True
        return
    try:
        with savepoint(cur, "sp_ey_toptanci_hazirla"):
            _onceki_lt = __import__("evvel_yeni_cekirdek").lock_timeout_ayarla(cur, "3s")
            _toptanci_ddl(cur)
            __import__("evvel_yeni_cekirdek").lock_timeout_ayarla(cur, _onceki_lt)   # çağıranın değeri geri (Fable D4-4)
    except Exception:  # noqa: BLE001 — kilit beklemesi vb.: ana tablolar varsa ekran AÇIK kalır, sonraki istek yine dener
        log.warning("toptancı hazırlığı yapılamadı — ana tablolar varsa devam", exc_info=True)
        if not _var(cur, "ey_toptanci_teslim"):
            raise HTTPException(503, "Toptancı tabloları hazırlanamadı — birazdan tekrar dene")


def _kolon_var(cur, tablo: str, kolon: str) -> bool:
    return __import__("evvel_yeni_cekirdek").kolon_var(cur, tablo, kolon)   # TEK kural çekirdekte


def _var(cur, ad: str) -> bool:
    return __import__("evvel_yeni_cekirdek").tablo_var(cur, ad)   # çekirdek (F#14)


def _toptanci_ddl(cur) -> None:
    """Yalnız EKSİK olanı kurar — var olan tabloya ALTER / INDEX kilidi istenmez (canlı 503 dersi, 2026-10-19)."""
    if not _var(cur, "ey_toptanci"):
        from evvel_yeni_tanim_api import tanim_hazirla
        tanim_hazirla(cur)
    if not _kolon_var(cur, "ey_toptanci", "vade_gun"):   # vade_gun Tanımlar'da tanımlı (tek şema sahibi — Dalga 3)
        from evvel_yeni_tanim_api import tanim_hazirla
        tanim_hazirla(cur)
    cur.execute("""CREATE TABLE IF NOT EXISTS ey_toptanci_teslim (
        id TEXT PRIMARY KEY, kaynak_ref TEXT UNIQUE, toptanci_id TEXT NOT NULL, toptanci_ad TEXT,
        sube_id TEXT, tarih DATE NOT NULL, kalemler JSONB NOT NULL DEFAULT '[]'::jsonb,
        tahmini BIGINT, fiyat_eksik INT NOT NULL DEFAULT 0,
        fatura_geldi BOOLEAN, kesin_tutar BIGINT, fatura_no TEXT, kesin_kaynak TEXT,
        teslim_alan TEXT, aciklama TEXT, iptal BOOLEAN NOT NULL DEFAULT FALSE, iptal_sebep TEXT,
        iz JSONB NOT NULL DEFAULT '[]'::jsonb, zaman TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
    # Sahip (2026-10-16): "ürün fiyatlarını paneldeki kategori şekliyle kur; fiyatı olmayanı elle girebilelim" (KDV dahil, kuruş)
    cur.execute("""CREATE TABLE IF NOT EXISTS ey_urun_fiyat (
        urun_id TEXT PRIMARY KEY, birim BIGINT NOT NULL, girilen TEXT, zaman TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
    cur.execute("""CREATE TABLE IF NOT EXISTS ey_toptanci_fiyat (
        toptanci_id TEXT NOT NULL, urun_anahtar TEXT NOT NULL, birim BIGINT NOT NULL, tarih DATE NOT NULL,
        kaynak TEXT, zaman TIMESTAMPTZ NOT NULL DEFAULT NOW(), PRIMARY KEY (toptanci_id, urun_anahtar))""")
    # Fable (altyapı #3): TARİHLİ fiyat geçmişi — YALNIZ EKLENİR (silinmez, ezilmez). "O gün geçerli fiyat" buradan okunur.
    # tur: 'elle' (merkez girdi; birim NULL = elle fiyat o günden itibaren kaldırıldı) · 'toptanci' (kesin tutardan öğrenilen).
    # Sözleşme: birim = KURUŞ, KDV DAHİL, 1 SAYIM BİRİMİ (yeni katalog). Eski kimlikli kayıtlar eski birimdedir.
    cur.execute("""CREATE TABLE IF NOT EXISTS ey_urun_fiyat_gecmis (
        id TEXT PRIMARY KEY, urun_id TEXT NOT NULL, tur TEXT NOT NULL, toptanci_id TEXT, birim BIGINT, tarih DATE NOT NULL,
        kaynak TEXT, girilen TEXT, zaman TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
    cur.execute("""CREATE TABLE IF NOT EXISTS ey_urun_fiyat_gecmis_iptal (
        gecmis_id TEXT PRIMARY KEY, sebep TEXT NOT NULL, kim TEXT, zaman TIMESTAMPTZ NOT NULL DEFAULT NOW())""")   # adım 169
    if not _var(cur, "idx_ey_fiyat_g"):
        cur.execute("CREATE INDEX IF NOT EXISTS idx_ey_fiyat_g ON ey_urun_fiyat_gecmis (urun_id, tur, tarih DESC, zaman DESC)")
    # E1 (sahip onayı 2026-10-19): fatura belgesi TESLİMİN EKİ — ayrı fatura nesnesi / OCR / eşleştirme YOK (eski hastalık).
    cur.execute("""CREATE TABLE IF NOT EXISTS ey_toptanci_belge (
        id TEXT PRIMARY KEY, teslim_id TEXT NOT NULL, sayfa INT NOT NULL, mime TEXT NOT NULL, boyut INT NOT NULL, veri BYTEA NOT NULL,
        sha256 TEXT NOT NULL, yukleyen TEXT, kaynak TEXT NOT NULL, iptal BOOLEAN NOT NULL DEFAULT FALSE, iptal_kim TEXT, iptal_zaman TIMESTAMPTZ,
        zaman TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
    for k_, t_ in (("iptal_kim", "TEXT"), ("iptal_zaman", "TIMESTAMPTZ")):
        if not _kolon_var(cur, "ey_toptanci_belge", k_):
            cur.execute(f"ALTER TABLE ey_toptanci_belge ADD COLUMN IF NOT EXISTS {k_} {t_}")
    if not _var(cur, "idx_ey_top_belge"):
        cur.execute("CREATE INDEX IF NOT EXISTS idx_ey_top_belge ON ey_toptanci_belge (teslim_id) WHERE NOT iptal")
    for k_, t_ in (("fatura_istek_zaman", "TIMESTAMPTZ"), ("fatura_istek_kim", "TEXT")):   # 29 Eki 5bv-c: "fatura istendi" izi
        if not _kolon_var(cur, "ey_toptanci_teslim", k_):
            cur.execute(f"ALTER TABLE ey_toptanci_teslim ADD COLUMN IF NOT EXISTS {k_} {t_}")
    if not _var(cur, "idx_ey_top_teslim_sube_gun"):   # Codex 22 Eki: panel durumu (5-15 sn) bugünkü teslimleri okur
        cur.execute("CREATE INDEX IF NOT EXISTS idx_ey_top_teslim_sube_gun ON ey_toptanci_teslim (sube_id, tarih, zaman)")
    from evvel_yeni_cekirdek import ayar_oku, ayar_yaz
    if not ayar_oku(cur, "fiyat_gecmis_kopya") and __import__("evvel_yeni_cekirdek").tablo_var(cur, "ey_urun", "ey_urun_fiyat", "ey_toptanci_fiyat"):   # bir kez (E2E #9: katalog yoksa bekler)
        _idler = __import__("evvel_yeni_urun_api").urun_idleri(cur)   # Ürün'ün PUBLIC kapısı (Codex P2: ey_urun JOIN'i kalktı)
        cur.execute("""INSERT INTO ey_urun_fiyat_gecmis (id, urun_id, tur, birim, tarih, kaynak, girilen)
                       SELECT 'fg-' || md5(f.urun_id || ':ilk'), f.urun_id, 'elle', f.birim, DATE '2026-10-01', 'ilk kopya (ey_urun_fiyat)', f.girilen
                         FROM ey_urun_fiyat f WHERE f.urun_id = ANY(%s) ON CONFLICT (id) DO NOTHING""", (_idler,))   # Fable: eski kimlik kopyalanmaz
        cur.execute("""INSERT INTO ey_urun_fiyat_gecmis (id, urun_id, tur, toptanci_id, birim, tarih, kaynak)
                       SELECT 'fg-' || md5(toptanci_id || ':' || urun_anahtar || ':ilk'), urun_anahtar, 'toptanci', toptanci_id, birim, tarih,
                              'ilk kopya (' || COALESCE(kaynak, 'toptancı') || ')'
                         FROM ey_toptanci_fiyat f WHERE f.urun_anahtar = ANY(%s) ON CONFLICT (id) DO NOTHING""", (_idler,))
        ayar_yaz(cur, "fiyat_gecmis_kopya", "1", "kurulum")
    if not ayar_oku(cur, "fiyat_iptal_teslim_onarim"):   # bir kez (23 Ara): önceden iptal edilmiş teslimlerden öğrenilip geçerli kalan fiyatlar
        cur.execute("SELECT id FROM ey_toptanci_teslim WHERE iptal")
        for t in [dict(r)["id"] for r in cur.fetchall() or []]:
            _teslim_fiyat_iptal(cur, t, "teslim iptal edilmişti", "sistem onarımı")
        ayar_yaz(cur, "fiyat_iptal_teslim_onarim", "1", "kurulum")


def _fiyat_gecmis_yaz(cur, urun_id: str, tur: str, birim: Optional[int], tarih: date, kaynak: str,
                      toptanci_id: Optional[str] = None, girilen: Optional[str] = None) -> None:
    cur.execute("""INSERT INTO ey_urun_fiyat_gecmis (id, urun_id, tur, toptanci_id, birim, tarih, kaynak, girilen)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                ("fg-" + uuid.uuid4().hex[:16], str(urun_id), tur, toptanci_id, birim, tarih, kaynak, girilen))


def _gecmis_iptal(cur, kosul: str, prm: tuple, sebep: str, kim: Optional[str]) -> int:
    """📈 adım 169: koşula uyan (henüz iptal edilmemiş) fiyat geçmişi satırlarını İPTAL işaretler — satır silinmez, izde kalır."""
    cur.execute(f"""INSERT INTO ey_urun_fiyat_gecmis_iptal (gecmis_id, sebep, kim)
                    SELECT g.id, %s, %s FROM ey_urun_fiyat_gecmis g WHERE ({kosul}){_IPTAL_DEGIL}
                    ON CONFLICT (gecmis_id) DO NOTHING""", (sebep[:200], kim) + tuple(prm))
    return cur.rowcount or 0


def _teslim_fiyat_iptal(cur, tid: str, sebep: str, kim: Optional[str], fatura: bool = True) -> set:
    """Bir teslimden öğrenilmiş fiyat satırlarını iptal eder (fatura=False: yalnız toplam tutardan öğrenilenler) ve toptancının güncel
    fiyatını geçmişten yeniden kurar. Dönüş: etkilenen ürünler. (23 Ara: iptal edilen teslimin fiyatı geçerli kalıyordu.)"""
    kos = "(kaynak = %s" + (" OR kaynak LIKE %s" if fatura else "") + ")"
    prm = (f"kesin tutar · teslim {tid}",) + ((f"fatura · teslim {tid}%",) if fatura else ())
    cur.execute("SELECT DISTINCT urun_id, toptanci_id FROM ey_urun_fiyat_gecmis g WHERE " + kos + _IPTAL_DEGIL, prm)
    et = [(str(dict(r)["urun_id"]), str(dict(r)["toptanci_id"])) for r in cur.fetchall() or []]
    if et:
        _gecmis_iptal(cur, kos, prm, sebep, kim)
        for uid, top in et:
            _toptanci_fiyat_turet(cur, top, uid)
    return {u for u, _t in et}


def _fatura_fiyatli(cur, tid: str) -> bool:
    cur.execute("SELECT 1 FROM ey_urun_fiyat_gecmis g WHERE kaynak LIKE %s" + _IPTAL_DEGIL + " LIMIT 1", (f"fatura · teslim {tid}%",))
    return cur.fetchone() is not None


def _toptanci_fiyat_turet(cur, toptanci_id: str, urun_id: str) -> None:
    """📈 adım 169 (denetim B3): ey_toptanci_fiyat GEÇMİŞTEN türetilir (iptaller hariç, en yeni tarih/zaman) — upsert'e güvenilmez:
    geriye tarihli fatura fiyatı daha yeni tarihli kirli değeri ezemiyordu."""
    cur.execute("""SELECT birim, tarih, kaynak FROM ey_urun_fiyat_gecmis g WHERE urun_id=%s AND tur='toptanci' AND toptanci_id=%s
                     AND birim IS NOT NULL""" + _IPTAL_DEGIL + " ORDER BY tarih DESC, zaman DESC LIMIT 1", (str(urun_id), str(toptanci_id)))
    r = cur.fetchone()
    if not r:
        cur.execute("DELETE FROM ey_toptanci_fiyat WHERE toptanci_id=%s AND urun_anahtar=%s", (str(toptanci_id), str(urun_id)))
        return
    r = dict(r)
    cur.execute("""INSERT INTO ey_toptanci_fiyat (toptanci_id, urun_anahtar, birim, tarih, kaynak) VALUES (%s,%s,%s,%s,%s)
                   ON CONFLICT (toptanci_id, urun_anahtar) DO UPDATE SET birim=EXCLUDED.birim, tarih=EXCLUDED.tarih, kaynak=EXCLUDED.kaynak, zaman=NOW()""",
                (str(toptanci_id), str(urun_id), int(r["birim"]), r["tarih"], ("fatura" if str(r.get("kaynak") or "").startswith("fatura") else "kesin tutar")))


from evvel_yeni_cekirdek import ad_anahtari as _n  # noqa: E402 — ad anahtarı TEK yerde (F#6)


def _anahtar(k: dict) -> str:
    uid = str(k.get("urun_id") or "").strip()
    if uid:
        return uid
    return "ad:" + _n(k.get("urun_ad") or k.get("ad") or "")


def _tahmin(cur, toptanci_id: str, kalemler: List[dict], gun: date, oku=None):
    """Kalem kalem adet × birim (kuruş, KDV dahil). Dönüş: (kalem satırları, tahmini toplam | None, fiyat_eksik sayısı)."""
    satir, eksik, top = [], 0, 0
    kalemler = [dict(k) for k in kalemler]
    adsiz = [k for k in kalemler if not k.get("urun_id") and (k.get("urun_ad") or k.get("ad"))]
    from evvel_yeni_cekirdek import yeni_donem as _yd
    if adsiz and _yd(cur):   # yeni dönem: ad çözümü YENİ katalogdan (eski kimlik sızmasın)
        from evvel_yeni_urun_api import katalog as _kat
        _ad = {_n(u["ad"]): str(u["id"]) for kk in _kat(cur) for u in kk["urunler"]}
        for k in adsiz:
            n = _n(k.get("urun_ad") or k.get("ad"))
            if n in _ad:
                k["urun_id"] = _ad[n]
        adsiz = []
    if adsiz:   # geçiş: panel kalemi urun_id taşımazsa ADIYLA eski katalogdan bul (yoksa gereksiz "fiyat yok")
        try:
            with savepoint(cur, "sp_ey_top_ad"):
                cur.execute("SELECT id::text AS id, ad FROM siparis_urun WHERE aktif")
                ad_id = {_n(dict(x)["ad"]): dict(x)["id"] for x in cur.fetchall() or []}
                for k in adsiz:
                    n = _n(k.get("urun_ad") or k.get("ad"))
                    if n in ad_id:
                        k["urun_id"] = ad_id[n]
        except Exception:  # noqa: BLE001
            pass
    anahtarlar = [_anahtar(k) for k in kalemler]
    tf = {}
    cur.execute("SELECT urun_anahtar, birim FROM ey_toptanci_fiyat WHERE toptanci_id=%s AND urun_anahtar = ANY(%s)",
                (toptanci_id, anahtarlar))
    for r in cur.fetchall() or []:
        tf[dict(r)["urun_anahtar"]] = int(dict(r)["birim"])
    genel, kdv, katalog, elle = {}, {}, {}, {}
    idler = [str(k.get("urun_id")) for k in kalemler if k.get("urun_id")]
    if idler:
        cur.execute("SELECT urun_id, birim FROM ey_urun_fiyat WHERE urun_id = ANY(%s)", (idler,))
        elle = {dict(r)["urun_id"]: int(dict(r)["birim"]) for r in cur.fetchall() or []}
    from evvel_yeni_urun_api import urun_bilgi
    yeni_k = set(urun_bilgi(cur, [i for i in idler]))   # yeni katalog kimlikleri → tek fiyat servisi (fiyat_bilgi, o gün geçerli)
    eski_idler = [i for i in idler if i not in yeni_k]
    if eski_idler and not _yd(cur):   # F#39: eski fiyat kaynakları YALNIZ geçişte ve yalnız eski kimlikler için (kesimden sonra hiç sorulmaz)
        try:
            with savepoint(cur, "sp_ey_top_fiyat"):
                cur.execute("SELECT id::text AS id, depo_stok_kalem_kodu, birim_fiyat_tl FROM siparis_urun WHERE id::text = ANY(%s)", (eski_idler,))
                urun = {dict(r)["id"]: dict(r) for r in cur.fetchall() or []}
                kodlar = set(eski_idler) | {u["depo_stok_kalem_kodu"] for u in urun.values() if u.get("depo_stok_kalem_kodu")}
                cur.execute("""SELECT DISTINCT ON (kalem_kodu) kalem_kodu, birim_maliyet_tl FROM urun_alis_fiyat
                                WHERE kalem_kodu = ANY(%s) AND birim_maliyet_tl > 0 AND gecerli_baslangic <= %s
                                ORDER BY kalem_kodu, gecerli_baslangic DESC, created_at DESC""", (list(kodlar), gun))
                af = {dict(r)["kalem_kodu"]: Decimal(dict(r)["birim_maliyet_tl"]) for r in cur.fetchall() or []}
                cur.execute("SELECT kalem_kodu, kdv_oran FROM kalem_kdv_oran WHERE kalem_kodu = ANY(%s)", (list(kodlar),))
                ko = {dict(r)["kalem_kodu"]: Decimal(dict(r)["kdv_oran"] or 0) for r in cur.fetchall() or []}
                for uid in eski_idler:
                    u = urun.get(uid) or {}
                    for kod in (uid, u.get("depo_stok_kalem_kodu")):
                        if kod and kod in af:
                            genel[uid] = af[kod]
                            kdv[uid] = ko.get(kod, ko.get(uid))
                            break
                    if u.get("birim_fiyat_tl"):
                        katalog[uid] = Decimal(u["birim_fiyat_tl"])
        except Exception as e:  # noqa: BLE001
            log.warning("toptancı tahmin: fiyat okunamadı: %s", str(e)[:150])
    oku = oku or (fiyat_okuyucu(cur, list(yeni_k)) if yeni_k else None)
    for k, an in zip(kalemler, anahtarlar):
        adet = int(k.get("adet") or 0)
        uid = str(k.get("urun_id") or "")
        birim, fk = None, None
        if uid in yeni_k:   # F#18: yeni katalogda TEK fiyat kuralı (Ürün fiyatları ekranıyla AYNI), bu toptancının fiyatıyla
            f_ = oku(uid, gun, toptanci_id) or oku(uid, gun)
            if f_:
                birim, fk = f_["kurus"], f"{f_['kaynak']} fiyatı"
        elif an in tf:   # eski kimlik / ad anahtarı (geçiş) — tarihsiz toptancı fiyatı
            birim, fk = tf[an], "bu toptancının önceki faturası"
        elif uid in elle:
            birim, fk = elle[uid], "elle girilen fiyat"
        elif uid in genel:
            oran = (kdv.get(uid) if kdv.get(uid) is not None else Decimal(0))
            birim, fk = _kr(genel[uid] * (1 + _kdv_kesir(oran))), "son alış fiyatı" + ("" if kdv.get(uid) is not None else " (KDV oranı yok)")
        elif uid in katalog:
            birim, fk = _kr(katalog[uid]), "katalog"
        t = birim * adet if birim is not None else None
        if t is None:
            eksik += 1
        else:
            top += t
        satir.append({"urun_id": uid or None, "anahtar": an, "ad": k.get("urun_ad") or k.get("ad"), "adet": adet,
                      "birim": _tl_sayi(birim) if birim is not None else None, "tutar": _tl_sayi(t) if t is not None else None, "fk": fk})
    return satir, (top if satir and eksik < len(satir) else None), eksik


def _fiyat_ogren(cur, t: dict, gun: date) -> None:
    """Kesin tutar gelince bu toptancı için birim fiyatları öğren (tahmin oranına göre dağıt; tek ürünse tutar ÷ adet)."""
    kal = __import__("evvel_yeni_cekirdek").json_ac(t["kalemler"], [])
    kesin = t.get("kesin_tutar")
    if t.get("id"):   # adım 169: tutar değişti → bu teslimden önce ÖĞRENİLMİŞ (kesin tutar) satırlar geçersiz; fatura satırları KALIR
        _teslim_fiyat_iptal(cur, t["id"], "teslimin kesin tutarı değişti", "sistem", fatura=False)
    if not kal or not kesin:
        return
    if t.get("id") and _fatura_fiyatli(cur, t["id"]):
        return   # denetim B: faturadaki kalem fiyatları girilmiş teslimde toplamdan öğrenme YOK (faturayı ezmesin)
    # adım 169: yalnız TEK kalem, fiyatı eksik değil, sapma ≤ %5 → tutar ÷ adet. Çok kalemde oranla dağıtma KALKTI.
    if len(kal) != 1 or not kal[0].get("adet") or not t.get("tahmini") or int(t.get("fiyat_eksik") or 0):
        return
    if abs(kesin - int(t["tahmini"])) / int(t["tahmini"]) > SAPMA_OGRENME:
        return
    birimler = {kal[0]["anahtar"]: int(round(kesin / int(kal[0]["adet"])))}
    from evvel_yeni_urun_api import urun_bilgi
    yeni_idler = set(urun_bilgi(cur, [a for a in birimler if not str(a).startswith("ad:")]))   # Fable: geçmişe yalnız ey_urun kimliği
    for an, b in birimler.items():
        if b > 0 and an in yeni_idler:
            _fiyat_gecmis_yaz(cur, an, "toptanci", b, gun, f"kesin tutar · teslim {t.get('id') or ''}".strip(" ·"), toptanci_id=t["toptanci_id"])
        if b > 0 and an not in yeni_idler:   # eski kimlik / ad anahtarı (geçiş) — geçmişe girmez, eski yoldan kalır
            cur.execute("""INSERT INTO ey_toptanci_fiyat (toptanci_id, urun_anahtar, birim, tarih, kaynak) VALUES (%s,%s,%s,%s,'kesin tutar')
                           ON CONFLICT (toptanci_id, urun_anahtar) DO UPDATE SET birim=EXCLUDED.birim, tarih=EXCLUDED.tarih, zaman=NOW()
                           WHERE ey_toptanci_fiyat.tarih <= EXCLUDED.tarih""", (t["toptanci_id"], an, b, gun))
    for an in [a for a in birimler if a in yeni_idler]:
        _toptanci_fiyat_turet(cur, t["toptanci_id"], an)


# 📈 adım 169 (bağımsız denetim B1): geçmiş YALNIZ EKLENİR — yanlış öğrenilmiş satır silinmez/ezilmez, ayrı tabloda İPTAL işaretlenir.
_IPTAL_DEGIL = " AND NOT EXISTS (SELECT 1 FROM ey_urun_fiyat_gecmis_iptal i WHERE i.gecmis_id = g.id)"
# adım 180 (Codex 8. tur P1-1): aynı gün + aynı zaman damgalı iki fiyat satırında KESİN sıra (tek ve toplu okuma aynı satırı seçsin)
_FIYAT_SIRA = "tarih DESC, zaman DESC, id DESC"


def _gecerli_satir(rs: List[dict], gun: date, toptanci_id: Optional[str] = None) -> Optional[dict]:
    """TEK KURAL — rs: bir ürünün geçerli (iptalsiz) geçmişi, eskiden yeniye. O güne kadar EN YENİ satır kazanır (toptancıdan öğrenilen ya da
    elle); en yeni satır 'elle kaldırıldı' ise toptancının o güne kadarki en yenisi. toptanci_id verilirse başka toptancıların fiyatı sayılmaz."""
    a = [r for r in rs if r["tarih"] <= gun and (not toptanci_id or r["tur"] != "toptanci" or str(r["toptanci_id"]) == str(toptanci_id))]
    if a and a[-1]["birim"] is None:
        a = [r for r in a if r["tur"] == "toptanci" and r["birim"] is not None]
    return a[-1] if a else None


def fiyat_okuyucu(cur, idler: Optional[List[str]] = None):
    """PUBLIC — çok ürün / çok gün okuyanlar için: geçmiş BİR kez okunur, f(urun_id, gun, toptanci_id=None) bellekten cevap verir
    (sözleşme fiyat_bilgi'de). 23 Ara: gider ayı ürün × gün kadar sorgu atıyordu."""
    toptanci_hazirla(cur)
    ids = sorted({str(i).strip() for i in idler if i}) if idler is not None else None
    kos, prm = (" AND g.urun_id = ANY(%s)", (ids,)) if ids is not None else ("", ())
    cur.execute(f"""SELECT urun_id, tur, toptanci_id, birim, tarih FROM ey_urun_fiyat_gecmis g WHERE TRUE{kos}{_IPTAL_DEGIL}
                    ORDER BY tarih, zaman, id""", prm)
    R = {}
    for r in cur.fetchall() or []:
        R.setdefault(str(dict(r)["urun_id"]), []).append(dict(r))
    cur.execute("SELECT urun_id, birim FROM ey_urun_fiyat" + (" WHERE urun_id = ANY(%s)" if ids is not None else ""), prm)
    eski = {str(dict(r)["urun_id"]): int(dict(r)["birim"]) for r in cur.fetchall() or [] if dict(r)["birim"]}

    def f(urun_id, gun: Optional[date] = None, toptanci_id: Optional[str] = None) -> Optional[dict]:
        uid = str(urun_id or "").strip()
        rs = R.get(uid)
        if rs is None:   # tarihli geçmişi HİÇ yok (eski kimlik / geçiş) → bugünkü tablo; geçmişi varsa uydurma yok
            return {"kurus": eski[uid], "kdv_dahil": True, "birim": "sayim", "kaynak": "elle", "tarih": None} if uid in eski else None
        r = _gecerli_satir(rs, gun or _bugun(), toptanci_id)
        return {"kurus": int(r["birim"]), "kdv_dahil": True, "birim": "sayim", "kaynak": "toptancı" if r["tur"] == "toptanci" else "elle",
                "tarih": r["tarih"].isoformat()} if r else None
    return f


def fiyat_bilgi(cur, urun_id: str, gun: Optional[date] = None, toptanci_id: Optional[str] = None) -> Optional[dict]:
    """PUBLIC — TEK FİYAT KURALI, SÖZLEŞMELİ: {kurus, kdv_dahil: True, birim: 'sayim', kaynak, tarih} ya da None (UYDURMA yok).
    O GÜN geçerli fiyat (_gecerli_satir). Okuyan modül KDV EKLEMEZ. toptanci_id: teslim tahmini — başka toptancının fiyatı sayılmaz."""
    return fiyat_okuyucu(cur, [urun_id])(urun_id, gun, toptanci_id) if urun_id else None


_TESLIM_KAYNAK = __import__("re").compile(r"^(?:fatura|kesin tutar) · teslim ([^\s·]+)")


def _kaynak_teslim(kaynak) -> Optional[str]:
    """adım 182 (sahip 19 Ara "fatura işaretine tıklayınca faturayı göstermeli"): fiyat satırının geldiği teslim — kaynak metni bu
    biçimi TEK yerde yazıyor (_fiyat_gecmis_yaz 'kesin tutar · teslim …' · kalem fiyatı 'fatura · teslim …'); başka kaynak → None."""
    m = _TESLIM_KAYNAK.match(str(kaynak or ""))
    return m.group(1) if m else None


def _degisimler(rs: List[dict]) -> List[dict]:
    """adım 185 — fiyat değişimlerinin TEK hesabı (ürün izi · kart · zam takibi). rs: BİR ürünün geçmiş satırları (tarih, zaman, id sırasıyla).
    Toptancı satırı kendi önceki fiyatıyla; toptancının ilk fiyatı ve elle girilen, ondan önce GEÇERLİ olan fiyatla kıyaslanır.
    cins: zam / indirim = aynı toptancının iki faturası (kesin) · ilk_fatura = önceki fiyat elle girilmişti (zam da olabilir, kayıt
    düzeltmesi de) · toptanci_farki = önceki fiyat başka toptancınındı · elle · ilk = kıyaslanacak fiyat yok."""
    gecerli = [r for r in rs if not r.get("iptal_sebep")]

    def onceki_gecerli(i: int, gun_once: bool):   # fiyat_bilgi ile AYNI kural (en yeni satır; elle kaldırıldıysa toptancının en yenisi)
        on = [x for x in gecerli[:i] if not gun_once or x["tarih"] < gecerli[i]["tarih"]]
        if on and on[-1]["birim"] is None:
            on = [x for x in on if x["tur"] == "toptanci" and x["birim"] is not None]
        return on[-1] if on else None

    seri, out = {}, []
    for i, r in enumerate(gecerli):
        if r["birim"] is None:   # elle fiyat kaldırıldı → toptancının fiyatına dönülür: bu da bir değişimdir
            g0, g1 = onceki_gecerli(i, False), _gecerli_satir(gecerli[:i + 1], r["tarih"])
            if g0 and g1 and int(g0["birim"]) != int(g1["birim"]):
                b0, b1 = int(g0["birim"]), int(g1["birim"])
                out.append({"tarih": r["tarih"].isoformat(), "seri": g1.get("toptanci") or "toptancı", "anahtar": g1["toptanci_id"], "onceki": _tl_sayi(b0),
                            "yeni": _tl_sayi(b1), "fark": _tl_sayi(b1 - b0), "yuzde": round((b1 - b0) * 100 / b0, 1), "kiyas": "onceki_gecerli",
                            "cins": "elle_kaldirildi", "kaynak": r.get("kaynak") or "elle", "girilen": r.get("girilen"), "teslim_id": None})
            continue
        top = r["tur"] == "toptanci"
        anahtar = r["toptanci_id"] if top else "elle"
        b, once, kiyas, cins = int(r["birim"]), seri.get(anahtar), "seri", None
        seri[anahtar] = b
        g_ = onceki_gecerli(i, gun_once=False)
        elle_arada = top and once is not None and g_ is not None and g_["tur"] != "toptanci"   # arada elle fiyat girildi: zam orada yazıldı
        if (top and once == b and not elle_arada) or ((not top or elle_arada) and g_ is not None and int(g_["birim"]) == b):
            continue   # geçerli fiyat değişmedi
        if once is None or not top or elle_arada:
            g0 = g_ if elle_arada else onceki_gecerli(i, gun_once=top)
            once, kiyas = (int(g0["birim"]), "onceki_gecerli") if g0 else (None, None)
            cins = "ilk" if g0 is None else "elle" if not top else "ilk_fatura" if g0["tur"] != "toptanci" else "toptanci_farki"
        fark = b - once if once is not None else None
        out.append({"tarih": r["tarih"].isoformat(), "seri": r.get("toptanci") or ("elle" if anahtar == "elle" else anahtar), "anahtar": anahtar,
                    "onceki": _tl_sayi(once) if once is not None else None, "yeni": _tl_sayi(b),
                    "fark": _tl_sayi(fark) if fark is not None else None,
                    "yuzde": round(fark * 100 / once, 1) if fark is not None and once else None, "kiyas": kiyas,
                    "cins": cins or ("zam" if fark > 0 else "indirim"),
                    "kaynak": r.get("kaynak") or r["tur"], "girilen": r.get("girilen"), "teslim_id": _kaynak_teslim(r.get("kaynak"))})
    return out


def _fiyat_cizgisi(rs: List[dict]) -> List[dict]:
    """adım 185 (sahip 23 Ara "30 tl'den 45 tl çıkmışsa çıkış çizelgesini de görmeliyim"): satır olan her günün sonunda GEÇERLİ fiyat —
    fiyat_bilgi ile AYNI kural (en yeni satır; elle kaldırıldıysa toptancının en yenisi). Aynı fiyatla gelen fatura da nokta olur."""
    g, out = [r for r in rs if not r.get("iptal_sebep")], {}
    for i, r in enumerate(g):
        x = r if r["birim"] is not None else next((y for y in reversed(g[:i]) if y["tur"] == "toptanci" and y["birim"] is not None), None)
        if x:
            out[r["tarih"].isoformat()] = {"tarih": r["tarih"].isoformat(), "fiyat": _tl_sayi(int(x["birim"])), "seri": x.get("toptanci") or "elle"}
        else:   # elle fiyat kaldırıldı, yerine fiyat yok: çizgi burada biter
            out[r["tarih"].isoformat()] = {"tarih": r["tarih"].isoformat(), "fiyat": None, "seri": None}
    return list(out.values())


def _toptanci_serileri(rs: List[dict]) -> List[dict]:
    """Toptancı başına kendi fiyat çizgisi — iki toptancı dönüşümlü gelince tek çizgi zikzak yapıp olmayan zam gösteriyordu (23 Ara)."""
    out = {}
    for r in rs:
        if r["tur"] == "toptanci" and r["birim"] is not None and not r.get("iptal_sebep"):
            s = out.setdefault(str(r["toptanci_id"]), {"ad": r.get("toptanci") or "?", "n": {}})
            s["n"][r["tarih"].isoformat()] = {"tarih": r["tarih"].isoformat(), "fiyat": _tl_sayi(int(r["birim"])), "seri": s["ad"]}
    return [{"ad": s["ad"], "cizgi": list(s["n"].values())} for s in out.values()]


def _gecmis_satirlari(cur, idler: Optional[List[str]] = None) -> dict:
    """{urun_id: [geçmiş satırları — eskiden yeniye, iptaller işaretli]} (idler yoksa bütün ürünler)."""
    kos = "WHERE g.urun_id = ANY(%s)" if idler is not None else ""
    cur.execute(f"""SELECT g.id, g.urun_id, g.tur, g.birim, g.tarih, g.kaynak, g.girilen, g.zaman, g.toptanci_id, t.ad AS toptanci,
                           i.sebep AS iptal_sebep
                      FROM ey_urun_fiyat_gecmis g LEFT JOIN ey_toptanci t ON t.id = g.toptanci_id
                      LEFT JOIN ey_urun_fiyat_gecmis_iptal i ON i.gecmis_id = g.id
                     {kos} ORDER BY g.tarih, g.zaman, g.id""", (idler,) if idler is not None else ())
    out = {}
    for r in cur.fetchall() or []:
        out.setdefault(str(dict(r)["urun_id"]), []).append(dict(r))
    return out


def _son_degisim(rs: List[dict]) -> Optional[dict]:
    """Kart: geçerli fiyatın SON GERÇEK değişimi. Eskiden son satır bir gün öncesiyle kıyaslanıyordu → aynı fiyatla ikinci fatura gelince
    zam işareti kayboluyordu (Filtre Kahve 757,50 → 883,75; adım 185)."""
    g = [r for r in rs if not r.get("iptal_sebep")]
    if not g:
        return None
    son = g[-1] if g[-1]["birim"] is not None else next((r for r in reversed(g) if r["tur"] == "toptanci" and r["birim"] is not None), None)
    if not son:
        return None
    a = son["toptanci_id"] if son["tur"] == "toptanci" else "elle"
    d = next((x for x in reversed(_degisimler(rs)) if x["anahtar"] == a), None)
    return {k: d[k] for k in ("tarih", "onceki", "yuzde", "cins")} if d and d["fark"] else None


def fiyat_izi(cur, urun_id: str) -> dict:
    """📈 adım 169 (sahip 14 Ara "ürüne tıkladığımda iz mantığında göreyim tarihleriyle, ne kadarlık artış"): ürünün fiyat geçmişi.
    YALNIZ OKUR. Artış/azalış TOPTANCI BAŞINA hesaplanır (bağımsız denetim C: toptancılar dönüşümlü gelince "genel geçerli fiyat"
    zikzak çizip sahte artış gösterirdi); elle girilenler ayrı seri. İptal edilen (yanlış öğrenilmiş) satır seride yok, kayıtlarda
    üstü çizili görünür. guncel = fiyat_bilgi (TEK kural — Gider'in kullandığı fiyat)."""
    toptanci_hazirla(cur)
    uid = str(urun_id or "").strip()
    rs = _gecmis_satirlari(cur, [uid]).get(uid, [])
    degisim = _degisimler(rs)   # adım 185: TEK hesap
    son = {}
    for r in rs:
        if r["tur"] == "toptanci" and r["birim"] is not None and not r["iptal_sebep"]:
            son[r["toptanci_id"]] = r
    g = fiyat_bilgi(cur, uid)
    # adım 182: her teslimin (iptal edilmemiş) fatura sayfası sayısı — ekran yalnız faturası olan satırı tıklanır yapar
    tidler = sorted({t for t in (_kaynak_teslim(r.get("kaynak")) for r in rs) if t})
    belge = {}
    if tidler:
        cur.execute("SELECT teslim_id, COUNT(*) AS n FROM ey_toptanci_belge WHERE teslim_id = ANY(%s) AND NOT iptal GROUP BY teslim_id", (tidler,))
        belge = {dict(x)["teslim_id"]: int(dict(x)["n"]) for x in cur.fetchall() or []}
    for x in degisim:
        x["belge_sayi"] = belge.get(x["teslim_id"], 0) if x["teslim_id"] else 0
    return {"urun_id": uid, "guncel": _tl_sayi(g["kurus"]) if g else None, "guncel_kaynak": g["kaynak"] if g else None,
            "guncel_tarih": g.get("tarih") if g else None, "degisimler": degisim, "cizgi": _fiyat_cizgisi(rs), "seriler": _toptanci_serileri(rs), "bugun": _bugun().isoformat(),
            "satirlar": [{"tarih": r["tarih"].isoformat(), "birim": _tl_sayi(int(r["birim"])) if r["birim"] is not None else None,
                          "tur": r["tur"], "kaynak": r.get("kaynak"), "toptanci": r.get("toptanci"), "girilen": r.get("girilen"),
                          "zaman": str(r["zaman"])[:16], "iptal": r.get("iptal_sebep"), "teslim_id": _kaynak_teslim(r.get("kaynak")),
                          "belge_sayi": belge.get(_kaynak_teslim(r.get("kaynak")), 0)} for r in reversed(rs)],
            "toptancilar": sorted([{"toptanci": r.get("toptanci") or r["toptanci_id"], "birim": _tl_sayi(int(r["birim"])),
                                    "tarih": r["tarih"].isoformat()} for r in son.values()], key=lambda x: x["tarih"], reverse=True)}


@router.get("/fiyat/{urun_id}/gecmis")
def urun_fiyat_gecmisi(urun_id: str, x_evvel_oturum: Optional[str] = Header(default=None)):
    with db() as (conn, cur):
        merkez_aktor(cur, x_evvel_oturum)   # çekirdek kapısı (F#2)
        v = fiyat_izi(cur, urun_id)
    # adım 182 · Codex P1-1: fatura uçları (belge listesi + belge) AYRI izin (toptanci.liste) — açamayacağı bağlantı gösterilmez
    try:
        from evvel_yeni_yetki import yol_izinli
        v["belge_gorur"] = all(yol_izinli("GET", y, x_evvel_oturum) for y in
                               ("/api/evvel-yeni/toptanci/teslim/x/belgeler", "/api/evvel-yeni/toptanci/belge/x"))
    except Exception:  # noqa: BLE001 — izin okunamıyorsa bağlantı gösterilmez (kapı yine karar verir)
        log.warning("toptanci: fatura izni okunamadı", exc_info=True)
        v["belge_gorur"] = False
    return v


def guncel_fiyatlar(cur, idler: List[str], gun: Optional[date] = None) -> dict:
    """PUBLIC (adım 180): {urun_id: kuruş} — fiyat_bilgi ile AYNI kural, toplu. gun yoksa iş günü (02:00 kuralı)."""
    ids = sorted({str(i) for i in idler if i})
    if not ids:
        return {}
    f, g0 = fiyat_okuyucu(cur, ids), gun or _is_gunu()
    return {u: x["kurus"] for u in ids for x in [f(u, g0)] if x and x["kurus"]}


def guncel_fiyat(cur, urun_id: str, gun: Optional[date] = None) -> Optional[int]:
    """PUBLIC — TEK FİYAT KURALI (kuruş, KDV dahil): o güne kadar öğrenilen en yeni toptancı fiyatı (kesin tutardan)
    → elle girilen ürün fiyatı → yok (None: okuyan modül 'fiyatı eksik' der, uydurmaz).
    BİRİM: fiyat, kaydın girildiği birimdedir. Yeni şube panelinin kayıtları (ey_urun kimliği) SAYIM biriminde girilir → fiyat
    1 sayım birimidir. Ekim'e kadarki eski kimlikli kayıtlar eski birimdedir (Fable: çevrim yapılmış sanılmasın)."""
    f = fiyat_bilgi(cur, urun_id, gun)   # Fable: tarihli geçmişten (o gün geçerli); sözleşme fiyat_bilgi'de
    return f["kurus"] if f else None


def teslim_kalemleri(cur, teslim_idler: List[str]) -> dict:
    """PUBLIC (Sipariş takibi): {teslim_id: {urun_id: adet}} — iptal edilmiş teslim dönmez."""
    idler = sorted({str(x) for x in teslim_idler or [] if x})
    if not idler or not _var(cur, "ey_toptanci_teslim"):
        return {}
    cur.execute("SELECT id, kalemler FROM ey_toptanci_teslim WHERE id = ANY(%s) AND NOT iptal", (idler,))
    out = {}
    for r in cur.fetchall() or []:
        r = dict(r)
        ks = __import__("evvel_yeni_cekirdek").json_ac(r["kalemler"], [])
        d = out.setdefault(r["id"], {})
        for k in ks:
            d[str(k.get("urun_id"))] = d.get(str(k.get("urun_id")), 0) + int(k.get("adet") or 0)
    return out


def teslim_alanlari(cur, teslim_idler: List[str]) -> dict:
    """PUBLIC (Sipariş kartı · 29 Eki fikir taraması E26 · Codex "kim, neyi, ne zaman aldı"): {teslim_id: {kim, zaman 'GG.AA'}} —
    iptal edilmiş teslim dönmez. Fable L6-116: zaman = TESLİM GÜNÜ (kayıt saati değil — merkez geçmiş tarihli girebilir); merkezden
    girilen teslimde kim = 'merkez girdi' (teslim_alan orada kaydı giren merkez kullanıcısıdır)."""
    idler = sorted({str(x) for x in teslim_idler or [] if x})
    if not idler or not _var(cur, "ey_toptanci_teslim"):
        return {}
    cur.execute("SELECT id, teslim_alan, tarih, kaynak_ref FROM ey_toptanci_teslim WHERE id = ANY(%s) AND NOT iptal", (idler,))
    return {dict(r)["id"]: {"kim": "merkez girdi" if (dict(r)["kaynak_ref"] or "").startswith("merkez:") else dict(r)["teslim_alan"],
                            "zaman": dict(r)["tarih"].strftime("%d.%m")} for r in cur.fetchall() or []}


def son_toptancilar(cur, urun_idler: List[str]) -> dict:
    """PUBLIC (Sipariş 'varsayılanları uygula'): {urun_id: toptanci_id} — ürünün EN SON teslim edildiği (iptal olmayan) toptancı."""
    idler = sorted({str(x) for x in urun_idler or [] if x})
    if not idler or not _var(cur, "ey_toptanci_teslim"):
        return {}
    cur.execute("""SELECT DISTINCT ON (k->>'urun_id') k->>'urun_id' AS u, t.toptanci_id AS t
                     FROM ey_toptanci_teslim t, jsonb_array_elements(t.kalemler) k
                    WHERE NOT t.iptal AND k->>'urun_id' = ANY(%s) ORDER BY k->>'urun_id', t.tarih DESC, t.zaman DESC""", (idler,))
    return {dict(r)["u"]: str(dict(r)["t"]) for r in cur.fetchall() or []}


def iptal_teslim_refleri(cur, bas: date, son: date, onek: str = "panel:teslim:") -> set:
    """PUBLIC (Gider): iptal edilmiş teslimlerin kaynak_ref'leri (tarih bas..son, önekli). Tablo yoksa boş."""
    if not __import__("evvel_yeni_cekirdek").tablo_var(cur, "ey_toptanci_teslim"):
        return set()
    cur.execute("SELECT kaynak_ref FROM ey_toptanci_teslim WHERE iptal AND kaynak_ref LIKE %s AND tarih BETWEEN %s AND %s",
                (onek.replace("%", r"\%").replace("_", r"\_") + "%", bas, son))
    return {dict(r)["kaynak_ref"] for r in cur.fetchall() or []}


def teslim_yaz(cur, *, kaynak_ref: str, toptanci_id: str, toptanci_ad: str, sube_id: Optional[str], gun: date,
               kalemler: List[dict], fatura_geldi: Optional[bool], kesin_tutar: Optional[int], fatura_no: Optional[str],
               teslim_alan: Optional[str], aciklama: Optional[str] = None, kesin_kaynak: str = "şube") -> Optional[str]:
    """Panel ya da merkez teslimi → tek kayıt (kaynak_ref ile bir kez)."""
    toptanci_hazirla(cur)
    # Fable: eski sistemde sonradan açılan toptancı Evvel Yeni'de yoksa teslim görünmezdi → tanımı kendiliğinden aç
    from evvel_yeni_tanim_api import toptanci_yoksa_ac   # toptancı tablosu Tanımlar'ın (F#32)
    toptanci_yoksa_ac(cur, toptanci_id, toptanci_ad, "panel teslimi")
    satir, tahmini, eksik = _tahmin(cur, toptanci_id, kalemler, gun)
    tid = "tt-" + uuid.uuid4().hex[:12]
    cur.execute("""INSERT INTO ey_toptanci_teslim (id, kaynak_ref, toptanci_id, toptanci_ad, sube_id, tarih, kalemler, tahmini, fiyat_eksik,
                        fatura_geldi, kesin_tutar, fatura_no, kesin_kaynak, teslim_alan, aciklama)
                   VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (kaynak_ref) DO NOTHING RETURNING id""",
                (tid, kaynak_ref, toptanci_id, toptanci_ad, sube_id, gun, json.dumps(satir, ensure_ascii=False), tahmini, eksik,
                 fatura_geldi, kesin_tutar, (fatura_no or "").strip()[:40] or None, kesin_kaynak if kesin_tutar else None,
                 teslim_alan, (aciklama or "").strip()[:300] or None))
    r = cur.fetchone()
    # 📈 adım 169 (METRO 27 Kas / PASTA 17·27 Kas: şube tutar bilinmeyince "1 ₺" yazdı → borç ~22.000 ₺ eksik göründü):
    # şubenin yazdığı tutar, tam (fiyatı eksik kalemi olmayan) tahminin %10'undan azsa kayıt DURUR — gerçek toplam istenir.
    if r and kesin_tutar and kesin_kaynak == "şube" and tahmini and not eksik and kesin_tutar * 10 < tahmini:
        raise HTTPException(400, f"Yazılan tutar ({_tl_tr(kesin_tutar)}) bu teslim için çok düşük — faturanın en altındaki ÖDENECEK TOPLAMI "
                                 "(KDV dahil) yaz. Tutarı göremiyorsan 'Fatura geldi mi?' sorusuna HAYIR de, merkez sonra girer.")
    if r and kesin_tutar and kesin_kaynak != "şube":   # sahip (2026-10-19, E5): fiyat YALNIZ merkez kesinleştirince öğrenilir
        _fiyat_ogren(cur, {"id": dict(r)["id"], "toptanci_id": toptanci_id, "kalemler": satir, "kesin_tutar": kesin_tutar, "tahmini": tahmini,
                           "fiyat_eksik": eksik}, gun)
    return dict(r)["id"] if r else None


def _hesap(cur, bugun: date):
    toptanci_hazirla(cur)
    from evvel_yeni_tanim_api import tanim_listesi   # Tanımlar'ın kapısı (F#32)
    tlar = tanim_listesi(cur, "ey_toptanci", ("ad", "kategori", "telefon", "acilis_bakiye", "aktif", "vade_gun"))
    belge_say = {}
    if _var(cur, "ey_toptanci_belge"):   # canlı 503 dersi: belge tablosu henüz yoksa Toptancılar yine AÇILIR
        cur.execute("SELECT teslim_id, COUNT(*) AS n FROM ey_toptanci_belge WHERE NOT iptal GROUP BY teslim_id")
        belge_say = {dict(r)["teslim_id"]: int(dict(r)["n"]) for r in cur.fetchall() or []}
    # adım 169: faturadaki kalem fiyatları girilmiş teslimler (ekranda "fiyatlar faturadan ✓")
    cur.execute("SELECT kaynak, urun_id, birim, tarih FROM ey_urun_fiyat_gecmis g WHERE kaynak LIKE 'fatura · teslim %%'" + _IPTAL_DEGIL)
    fatura_fiyatli = {}   # {teslim: {fiyat: {ürün: ₺}, tarih}} — form yeniden açılınca kayıtlı fatura fiyatı gelsin (tahmin değil)
    for r in [dict(x) for x in cur.fetchall() or []]:
        ff = fatura_fiyatli.setdefault(_kaynak_teslim(r["kaynak"]), {"fiyat": {}, "tarih": r["tarih"].isoformat()})
        ff["fiyat"][str(r["urun_id"])] = _tl_sayi(int(r["birim"]))
    cur.execute("SELECT * FROM ey_toptanci_teslim ORDER BY tarih, zaman")
    teslimler = [dict(r) for r in cur.fetchall() or []]
    # 📁 1 KASIM KESİMİ (Opus retro ❌ + Fable L4b D, 28 Eki): eski şube panelinin 1 Kasım ÖNCESİ teslimi (urun_sevk:) ESKİ defterin
    # borcudur — ödemesi de eski "Öde"de; açılış bakiyesi = eski cari bakiye (Ekim teslimleri dahil). Burada sayılırsa çift sayım.
    # Bakiyeye / vadeye / şube dağılımına / bilinmeyene girmez, hareketlerde gri kalır. Yeni panel (pilot) ve merkez teslimi sayılır.
    _eski_defter_isaretle(cur, teslimler)
    bilinen = {t["id"] for t in tlar}
    for x in teslimler:
        if x["toptanci_id"] not in bilinen:
            bilinen.add(x["toptanci_id"])
            tlar.append({"id": x["toptanci_id"], "ad": f"{x.get('toptanci_ad') or x['toptanci_id']} (Tanımlarda yok)", "kategori": None,
                         "telefon": None, "acilis_bakiye": 0, "aktif": True, "vade_gun": None})
    sube_ad = __import__("evvel_yeni_tanim_api").adlar(cur, "ey_sube")
    _, C, kayit, _ = _yukle(cur, tum_donemler=True)
    from evvel_yeni_odeme_api import konu_odemeleri   # Ödeme'nin tek okuyucusu (Kaçırılan #1) — 'nereden' de orada
    odemeler = {}
    for x in konu_odemeleri(cur, "toptanci", kayit=kayit, C=C):
        if x["toptanci_id"]:
            odemeler.setdefault(str(x["toptanci_id"]), []).append(
                {"id": x["id"], "tarih": x["tarih"], "tur": "odeme", "tutar": x["toplam"], "aciklama": x["aciklama"], "kim": x["kim"],
                 "kartla": x["kartla"], "nereden": x["nereden"]})
    out = []
    for t in tlar:
        ts = [x for x in teslimler if x["toptanci_id"] == t["id"]]
        od = sorted(odemeler.get(t["id"], []), key=lambda x: x["tarih"])
        if not t["aktif"] and not ts and not od:
            continue
        vg = t.get("vade_gun")
        acilis = int(t["acilis_bakiye"] or 0)
        kesin = tahmini = 0
        bilinmeyen = []
        borclar = ([{"tarih": None, "vade": None, "tutar": acilis, "ad": "açılış"}] if acilis > 0 else [])
        har = []
        for x in ts:
            kal = __import__("evvel_yeni_cekirdek").json_ac(x["kalemler"], [])
            borc = int(x["kesin_tutar"]) if x.get("kesin_tutar") is not None else (int(x["tahmini"]) if x.get("tahmini") is not None else None)
            sapma = None
            if x.get("kesin_tutar") and x.get("tahmini") and not int(x.get("fiyat_eksik") or 0):   # adım 169: tahmin kısmiyse sapma YOK
                sapma = (int(x["kesin_tutar"]) - int(x["tahmini"])) / int(x["tahmini"])
            vade = (x["tarih"] + timedelta(days=vg)) if vg is not None else None
            if not x["iptal"] and not x["eski_defter"]:
                if x.get("kesin_tutar") is not None:
                    kesin += int(x["kesin_tutar"])
                elif borc is not None:
                    tahmini += borc
                else:
                    bilinmeyen.append(x)
                if borc:
                    borclar.append({"tarih": x["tarih"], "vade": vade, "tutar": borc})
            har.append({"id": x["id"], "tur": "teslim", "tarih": x["tarih"].isoformat(), "sube": sube_ad.get(x.get("sube_id"), x.get("sube_id") or "Şubesiz (merkez girdi)"),   # F2.2 T-1: "—" ne olduğunu söylemiyordu
                        "kalemler": kal, "tahmini": _tl_sayi(int(x["tahmini"])) if x.get("tahmini") is not None else None,
                        "fiyat_eksik": x.get("fiyat_eksik") or 0, "kesin": _tl_sayi(int(x["kesin_tutar"])) if x.get("kesin_tutar") is not None else None,
                        "fatura_geldi": x.get("fatura_geldi"), "fatura_no": x.get("fatura_no"), "kesin_kaynak": x.get("kesin_kaynak"),
                        "borc": _tl_sayi(borc) if borc is not None else None, "eski_defter": x["eski_defter"],
                        "durum": ("eski" if x["eski_defter"] else "kesin" if x.get("kesin_tutar") is not None else "tahmini" if borc is not None else "bilinmiyor"),
                        "sapma": round(sapma * 100) if sapma is not None else None, "sapma_uyari": bool(sapma is not None and abs(sapma) > SAPMA_UYARI),
                        "fatura_fiyatli": x["id"] in fatura_fiyatli, "fatura_fiyat": fatura_fiyatli.get(x["id"]),
                        "vade": vade.isoformat() if vade else None, "teslim_alan": x.get("teslim_alan"), "aciklama": x.get("aciklama"),
                        "iptal": x["iptal"], "iptal_sebep": x.get("iptal_sebep"), "iz": x.get("iz") or [],
                        "belge_sayi": belge_say.get(x["id"], 0),
                        "fatura_tekrar": [y["tarih"].isoformat() for y in _ayni_fatura(ts, x.get("fatura_no"), x["id"])] if not x["iptal"] else [],
                        "belge_eksik": bool(x.get("fatura_geldi") and not belge_say.get(x["id"]) and not x["iptal"] and not x["eski_defter"])})
        od_top = sum(o["tutar"] for o in od)
        har += [{**o, "tutar": _tl_sayi(o["tutar"])} for o in od]
        har.sort(key=lambda z: z["tarih"], reverse=True)
        # vadesi geçen: ödemeyi en eski borçtan düş (yalnız ekranda)
        kalan_od = od_top + (-acilis if acilis < 0 else 0)   # Codex: eksi açılış (alacak) vadeli borçtan düşer
        gecen = hafta = uc_gun = belirsiz = 0
        for b in borclar:
            k_ = max(0, b["tutar"] - kalan_od)
            kalan_od = max(0, kalan_od - b["tutar"])
            if not k_:
                continue
            if b["vade"] is None:
                belirsiz += k_
            elif b["vade"] < bugun:
                gecen += k_
            elif (b["vade"] - bugun).days <= 7:
                hafta += k_
                if (b["vade"] - bugun).days <= 3:
                    uc_gun += k_
        bakiye = acilis + kesin + tahmini - od_top
        sube_dag, odeme_dag = {}, {}
        for x in har:
            if x["tur"] == "teslim" and not x["iptal"] and not x.get("eski_defter") and x.get("borc") is not None:
                d = sube_dag.setdefault(x["sube"], {"tutar": 0.0, "sayi": 0})
                d["tutar"] = round(d["tutar"] + x["borc"], 2)
                d["sayi"] += 1
            elif x["tur"] == "odeme":
                for n in x.get("nereden") or []:
                    k_ = ("💳 " if n["tur"] == "kart" else "💵 ") + n["ad"]
                    odeme_dag[k_] = round(odeme_dag.get(k_, 0) + n["tutar"], 2)
        eksik_tahmin = [x for x in ts if not x["iptal"] and not x["eski_defter"] and x.get("kesin_tutar") is None and x.get("tahmini") is not None and (x.get("fiyat_eksik") or 0) > 0]
        fis = _fatura_istenecek(ts, bugun)
        out.append({"id": t["id"], "ad": t["ad"], "kategori": t.get("kategori"), "aktif": t["aktif"], "vade_gun": vg,
                    "eksik_tahmin_sayi": len(eksik_tahmin),
                    "acilis": _tl_sayi(acilis), "kesin": _tl_sayi(kesin), "tahmini": _tl_sayi(tahmini), "odenen": _tl_sayi(od_top),
                    "bakiye": _tl_sayi(bakiye), "bilinmeyen_sayi": len(bilinmeyen),
                    "bilinmeyen_eski": [{"id": b["id"], "tarih": b["tarih"].isoformat()} for b in bilinmeyen if (bugun - b["tarih"]).days >= BILINMEYEN_UYARI_GUN],
                    "vadesi_gecen": _tl_sayi(gecen), "bu_hafta": _tl_sayi(hafta), "uc_gun": _tl_sayi(uc_gun), "vadesi_belirsiz": _tl_sayi(belirsiz),
                    "sapma_sayi": sum(1 for h in har if h.get("sapma_uyari") and not h.get("iptal") and not h.get("fatura_fiyatli")),
                    "fatura_tekrar_sayi": sum(1 for h in har if h.get("fatura_tekrar")),   # 5by-d: aynı fatura no başka teslimde (uyarı)
                    "sube_dagilim": [{"sube": k, **v} for k, v in sorted(sube_dag.items(), key=lambda z: -z[1]["tutar"])],
                    "odeme_dagilim": [{"nereden": k, "tutar": v} for k, v in sorted(odeme_dag.items(), key=lambda z: -z[1])],
                    "hareketler": har, "son_hareket": har[0]["tarih"] if har else None,
                    "fatura_iste": _fatura_iste_ozet(t, fis, sube_ad) if fis else None})
    out.sort(key=lambda x: (-(x["vadesi_gecen"] or 0), -x["bakiye"], x["ad"]))
    return out


def _fatura_no_norm(s) -> str:
    """Mükerrer fatura no karşılaştırması (29 Eki fikir taraması 5by-d · Codex): boşluk atılır, büyük / küçük harf farkı yok sayılır."""
    return "".join(str(s or "").split()).casefold()


def _ayni_fatura(ts: list, fatura_no, haric_id=None) -> list:
    """Aynı toptancının iptal olmayan BAŞKA teslimlerinde aynı fatura no (normalize) — UYARI içindir, engel değil
    (aynı fatura birden fazla teslimi kapsayabilir — Codex)."""
    n = _fatura_no_norm(fatura_no)
    return [x for x in ts if n and not x["iptal"] and x["id"] != haric_id and _fatura_no_norm(x.get("fatura_no")) == n] if n else []


def _ayni_fatura_uyari(cur, toptanci_id: str, fatura_no, haric_id) -> str:
    cur.execute("SELECT id, tarih, fatura_no, iptal FROM ey_toptanci_teslim WHERE toptanci_id=%s AND fatura_no IS NOT NULL", (str(toptanci_id),))
    xs = _ayni_fatura([dict(r) for r in cur.fetchall() or []], fatura_no, haric_id)
    if not xs:
        return ""
    gun = ", ".join(x["tarih"].strftime("%d.%m") for x in sorted(xs, key=lambda z: z["tarih"]))
    return f" ⚠ Aynı fatura no ({str(fatura_no).strip()}) bu toptancıda {gun} teslimde de var — aynı fatura iki teslimi kapsıyorsa sorun yok, değilse kontrol et (mükerrer ödeme olmasın)"


def _eski_defter_isaretle(cur, teslimler: list) -> None:
    """1 Kasım kesimi kuralı TEK yer (Fable L6-113: _hesap + fatura_iste kopyası): eski panelin panel_baslangic öncesi teslimi eski defterin borcu."""
    _pb = __import__("evvel_yeni_cekirdek").panel_baslangic(cur)
    for x in teslimler:
        x["eski_defter"] = (x.get("kaynak_ref") or "").startswith("urun_sevk:") and x["tarih"] < _pb


def _fatura_istenecek(ts: list, bugun: date) -> list:
    """📲 FATURA İSTE (29 Eki kaçak taraması 5bv-c · sahip "c olsun" · L4b Fable): faturası GELMEMİŞ (fatura_geldi True değil), iptal
    değil, eski defter değil, 7+ gündür (BILINMEYEN_UYARI_GUN — "tutarı bilinmeyen" bekleyen işiyle AYNI eşik) teslimler. Taze teslim
    girmez (toptancı faturayı çoğu kez bir sonraki teslimle getirir; erken istemek kaba)."""
    return [x for x in ts if not x["iptal"] and not x["eski_defter"] and x.get("fatura_geldi") is not True
            and (bugun - x["tarih"]).days >= BILINMEYEN_UYARI_GUN]


def _fatura_iste_ozet(t: dict, fis: list, sube_ad: dict) -> dict:
    """Toptancı başına TEK kibar mesaj (sahip 29 Eki "daha kibar, teşekkürler") — metin SUNUCUDAN (tek gerçek), fiyat / tutar / bakiye YOK.
    İz: teslim satırında fatura_istek_zaman / kim (KANIT DEĞİL — Gönder'e WhatsApp'ta sahip basar); hepsi istendiyse en son istek görünür."""
    from evvel_yeni_cekirdek import telefon_wa, tr_tarih_saat
    satir = []
    for x in sorted(fis, key=lambda z: z["tarih"]):
        kal = __import__("evvel_yeni_cekirdek").json_ac(x["kalemler"], [])
        ozet = ", ".join(f"{k.get('ad') or 'ürün'} ×{k.get('adet')}" for k in kal[:3]) + (" …" if len(kal) > 3 else "")
        sube = sube_ad.get(x.get("sube_id")) if x.get("sube_id") else None
        satir.append(f"• {x['tarih'].strftime('%d.%m')} — {sube + ' şubesi' if sube else 'merkez depo'}" + (f" — {ozet}" if ozet else ""))
    metin = ("Merhaba, iyi günler 🌷\n\nTULİPİ olarak aşağıdaki teslimatlarımızın faturasını paylaşabilirseniz çok seviniriz:\n\n"
             + "\n".join(satir) + "\n\nŞimdiden teşekkür ederiz, iyi çalışmalar dileriz.\n\nTULİPİ Coffee")
    izler = [(x.get("fatura_istek_zaman"), x.get("fatura_istek_kim")) for x in fis]
    son = max(izler, key=lambda z: z[0]) if all(z for z, _k in izler) else None
    return {"sayi": len(fis), "wa_no": telefon_wa(t.get("telefon")), "wa_metin": metin,
            "istendi": tr_tarih_saat(son[0]) if son else None, "isteyen": son[1] if son else None}


class FaturaIsteBody(BaseModel):
    toptanci_id: str


@router.post("/fatura-iste")
def fatura_iste(body: FaturaIsteBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Merkez "📲 Fatura iste"ye bastı → mesaja giren teslimlere "istendi" izi (kim / zaman). Kanıt değil; tekrar basılırsa üstüne yazar.
    Bekleyen işe yeni satır açmaz — mevcut "tutar bilinmiyor" satırı istendiği tarihi taşır."""
    _hazirla()
    with db() as (conn, cur):
        toptanci_hazirla(cur)
        kim = merkez_aktor(cur, x_evvel_oturum)
        cur.execute("SELECT * FROM ey_toptanci_teslim WHERE toptanci_id=%s ORDER BY tarih", (str(body.toptanci_id),))
        ts = [dict(r) for r in cur.fetchall() or []]
        _eski_defter_isaretle(cur, ts)
        fis = _fatura_istenecek(ts, _bugun())
        if not fis:
            raise HTTPException(409, "Bu toptancıda faturası istenecek teslim yok — sayfayı yenile")
        # Fable L6-113: belge ekleme ile AYNI sıra — önce satır kilidi (id sırasıyla), advisory kilit yok (yalnız iz kolonu yazılır)
        cur.execute("SELECT id FROM ey_toptanci_teslim WHERE id = ANY(%s) ORDER BY id FOR UPDATE", ([x["id"] for x in fis],))
        cur.execute("UPDATE ey_toptanci_teslim SET fatura_istek_zaman=NOW(), fatura_istek_kim=%s WHERE id = ANY(%s)",
                    (kim, [x["id"] for x in fis]))
    return {"ok": True, "mesaj": f"{len(fis)} teslimin faturası istendi olarak işaretlendi — mesajı WhatsApp'ta Gönder'e basmayı unutma"}


def toptanci_bakiyesi(cur, tid: str, bugun: date) -> dict:
    """PUBLIC (Tanımlar › pasif yap, B69): {bakiye ₺ (+ borç, − alacak), bilinmeyen: tutarı bilinmeyen teslim sayısı} — Toptancılar
    ekranıyla AYNI hesap (_hesap). Fable: fiyatsız teslim bakiyeye girmez ama borçtur → pasif kararında ayrıca sayılır."""
    x = next((x for x in _hesap(cur, bugun) if str(x["id"]) == str(tid)), None) or {}
    return {"bakiye": x.get("bakiye") or 0, "bilinmeyen": x.get("bilinmeyen_sayi") or 0}


@router.get("/ozet")
def toptanci_ozet():
    _hazirla()
    with db() as (conn, cur):
        tl = _hesap(cur, _bugun())
    T = lambda k: round(sum(x[k] for x in tl if x["bakiye"] > 0 or k != "bakiye"), 2)  # noqa: E731
    return {"toptancilar": tl,
            "toplam": {"bakiye": round(sum(x["bakiye"] for x in tl if x["bakiye"] > 0), 2),
                       "alacak": round(-sum(x["bakiye"] for x in tl if x["bakiye"] < 0), 2),
                       "borclu_sayi": sum(1 for x in tl if x["bakiye"] > 0), "kesin": T("kesin"), "tahmini": T("tahmini"),
                       "vadesi_gecen": T("vadesi_gecen"), "bu_hafta": T("bu_hafta"), "vadesi_belirsiz": T("vadesi_belirsiz"),
                       "bilinmeyen_sayi": sum(x["bilinmeyen_sayi"] for x in tl), "eksik_tahmin_sayi": sum(x["eksik_tahmin_sayi"] for x in tl)},
            "not": "Borç = açılış + teslimler (kesin tutar, yoksa adet × fiyat tahmini) − ödemeler. Fatura gelince aynı teslimin tutarı "
                   "kesinleşir, yeni borç açılmaz. Vadesi geçen: ödemeler en eski borçtan düşülerek hesaplanır."}


@router.get("/aylik")
def toptanci_aylik(ay: Optional[str] = None):
    """AYLIK FATURA / TESLİM TUTARI (toptancı başına, KÜÇÜK cevap): ÖDEME değil, o ay GELEN teslim borcu — /ozet büyük (tüm hareketler) ve
    60.000 karakterde kesilebiliyor; bu uç yalnız ay toplamlarını verir. ay=YYYY-AA (boşsa içinde bulunulan ay). Kural /ozet ile AYNI:
    iptal ve eski defter (1 Kasım öncesi eski panel teslimi) sayılmaz; tutar = kesin (fatura) yoksa tahmin; ikisi de yoksa 'bilinmeyen'."""
    bugun = _bugun()
    try:
        y, a = (int(p) for p in (ay or bugun.strftime("%Y-%m")).split("-"))
        bas = date(y, a, 1)
    except ValueError:
        raise HTTPException(400, "ay YYYY-AA olmalı")
    son = date(y + (a == 12), a % 12 + 1, 1)
    _hazirla()
    with db() as (conn, cur):
        toptanci_hazirla(cur)
        cur.execute("SELECT * FROM ey_toptanci_teslim WHERE tarih >= %s AND tarih < %s ORDER BY tarih, zaman", (bas, son))
        ts = [dict(r) for r in cur.fetchall() or []]
        _eski_defter_isaretle(cur, ts)
    satir = {}
    for x in ts:
        if x["iptal"] or x["eski_defter"]:
            continue
        s = satir.setdefault(x["toptanci_id"], {"id": x["toptanci_id"], "ad": x.get("toptanci_ad") or x["toptanci_id"], "teslim_sayi": 0,
                                                "kesin": 0, "tahmini": 0, "fatura_gelen_sayi": 0, "fatura_bekleyen_sayi": 0, "bilinmeyen_sayi": 0})
        s["teslim_sayi"] += 1
        if x.get("kesin_tutar") is not None:
            s["kesin"] += int(x["kesin_tutar"])
        elif x.get("tahmini") is not None:
            s["tahmini"] += int(x["tahmini"])
        else:
            s["bilinmeyen_sayi"] += 1
        s["fatura_gelen_sayi" if x.get("fatura_geldi") is True else "fatura_bekleyen_sayi"] += 1
    liste = []
    for s in satir.values():
        liste.append({**s, "kesin": _tl_sayi(s["kesin"]), "tahmini": _tl_sayi(s["tahmini"]), "toplam": _tl_sayi(s["kesin"] + s["tahmini"])})
    liste.sort(key=lambda z: (-z["toplam"], z["ad"]))
    return {"ay": bas.strftime("%Y-%m"), "toptancilar": liste,
            "toplam": {"kesin": round(sum(z["kesin"] for z in liste), 2), "tahmini": round(sum(z["tahmini"] for z in liste), 2),
                       "toplam": round(sum(z["toplam"] for z in liste), 2), "teslim_sayi": sum(z["teslim_sayi"] for z in liste),
                       "bilinmeyen_sayi": sum(z["bilinmeyen_sayi"] for z in liste)},
            "not": "Ödeme DEĞİL — o ay gelen teslimlerin borcu. kesin = faturası/tutarı kesinleşmiş; tahmini = adet × fiyat (fatura gelmemiş)."}


def toptanci_isleri(cur) -> list:
    """Bekleyen işler: vadesi geçen / 3 gün içinde dolan borç · 7+ gündür tutarı bilinmeyen teslim."""
    bugun = _bugun()
    out = []
    for t in _hesap(cur, bugun):
        if t["vadesi_gecen"] > 0:
            out.append({"tur": "toptanci_vade", "grup": "odeme", "id": f"tv:{t['id']}", "tarih": bugun.isoformat(), "ad": t["ad"],
                        "tutar": t["vadesi_gecen"], "gecti": True})
        if t["uc_gun"] > 0:
            out.append({"tur": "toptanci_vade", "grup": "odeme", "id": f"t3:{t['id']}", "tarih": bugun.isoformat(), "ad": t["ad"],
                        "tutar": t["uc_gun"], "gecti": False})
        if t["bilinmeyen_eski"]:
            out.append({"tur": "toptanci_tutar", "grup": "tedarik", "id": f"tb:{t['id']}", "tarih": t["bilinmeyen_eski"][0]["tarih"], "ad": t["ad"],
                        "sayi": len(t["bilinmeyen_eski"]), "istendi": (t.get("fatura_iste") or {}).get("istendi")})   # 5bv-c: aynı satır kendini anlatır
    return out


class TeslimBody(BaseModel):
    toptanci_id: str
    sube_id: Optional[str] = None
    tarih: Optional[str] = None
    tutar: Optional[TrTutar] = None
    fatura_geldi: Optional[bool] = None
    fatura_no: Optional[str] = None
    aciklama: Optional[str] = None
    istek_id: Optional[str] = None   # aynı kayıt iki kez gönderilirse (ağ koptu, çift dokunma) ikinci borç açılmaz


@router.post("/teslim")
def merkez_teslim(body: TeslimBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Merkezin elle girdiği teslim (panel dışı gelen mal, açılış sonrası unutulan teslim)."""
    try:
        gun = date.fromisoformat((body.tarih or _is_gunu().isoformat())[:10])   # boşsa İŞ GÜNÜ (gece 00–02 önceki gün)
    except ValueError:
        raise HTTPException(400, "Tarih YYYY-AA-GG olmalı")
    if gun > _bugun():
        raise HTTPException(400, "Gelecek tarihli teslim girilemez")
    t = _kurus(body.tutar) if body.tutar is not None else None
    if t is not None and t <= 0:
        raise HTTPException(400, "Tutar sıfırdan büyük olmalı")
    _hazirla()
    with db() as (conn, cur):
        toptanci_hazirla(cur)
        r = __import__("evvel_yeni_tanim_api").tanim_oku(cur, "ey_toptanci", body.toptanci_id, ("ad",))   # F#32
        if not r:
            raise HTTPException(404, "Toptancı bulunamadı")
        if body.sube_id and not __import__("evvel_yeni_tanim_api").tanim_oku(cur, "ey_sube", body.sube_id, ("ad",)):
            raise HTTPException(400, "Şube bulunamadı")   # E2E #15
        ref = "merkez:" + (__import__("evvel_yeni_cekirdek").istek_dogrula(body.istek_id) if body.istek_id else uuid.uuid4().hex[:12])
        cur.execute("SELECT 1 FROM ey_toptanci_teslim WHERE kaynak_ref=%s", (ref,))
        if cur.fetchone():
            return {"ok": True, "tekrar": True, "mesaj": f"{dict(r)['ad']} teslimi zaten girilmişti"}
        if t:
            cur.execute("""SELECT 1 FROM ey_toptanci_teslim WHERE toptanci_id=%s AND tarih=%s AND kesin_tutar=%s AND NOT iptal""",
                        (body.toptanci_id, gun, t))
            if cur.fetchone() and not (body.aciklama or "").startswith("!"):
                raise HTTPException(409, "BENZER KAYIT: aynı toptancı, aynı gün, aynı tutarda teslim zaten var. Gerçekten ikinci teslimse açıklamanın başına ! koy.")
        kim = _aktor(cur, x_evvel_oturum)
        tekrar = _ayni_fatura_uyari(cur, body.toptanci_id, body.fatura_no, None)   # yazmadan ÖNCE: yeni satır kendini saymasın
        teslim_yaz(cur, kaynak_ref=ref, toptanci_id=body.toptanci_id, toptanci_ad=dict(r)["ad"],
                   sube_id=body.sube_id, gun=gun, kalemler=[], fatura_geldi=body.fatura_geldi, kesin_tutar=t,
                   fatura_no=body.fatura_no, teslim_alan=kim, aciklama=(body.aciklama or "").lstrip("!"), kesin_kaynak="merkez")
    return {"ok": True, "mesaj": f"{dict(r)['ad']} teslimi girildi" + ("" if t else " — tutar sonra girilecek") + tekrar}


class TutarBody(BaseModel):
    tutar: TrTutar
    fatura_geldi: Optional[bool] = True
    fatura_no: Optional[str] = None
    sebep: Optional[str] = None


@router.post("/teslim/{tid}/tutar")
def teslim_tutar(tid: str, body: TutarBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Fatura sonradan geldi / tutar düzeltmesi — AYNI teslimin kesin tutarı (eski değer izde kalır)."""
    t = _kurus(body.tutar)
    if t <= 0:
        raise HTTPException(400, "Tutar sıfırdan büyük olmalı")
    _hazirla()
    with db() as (conn, cur):
        toptanci_hazirla(cur)
        cur.execute("SELECT * FROM ey_toptanci_teslim WHERE id=%s AND NOT iptal FOR UPDATE", (tid,))
        x = cur.fetchone()
        if not x:
            raise HTTPException(404, "Teslim bulunamadı ya da iptal")
        x = dict(x)
        if x.get("kesin_tutar") is not None and len((body.sebep or "").strip()) < 3:
            raise HTTPException(400, "Tutar zaten kesin — değiştirmek için sebep yaz")
        kim = _aktor(cur, x_evvel_oturum)
        iz = (x.get("iz") or []) + [{"zaman": _bugun().isoformat(), "kim": kim, "eski": _tl_sayi(int(x["kesin_tutar"])) if x.get("kesin_tutar") else None,
                                     "yeni": _tl_sayi(t), "sebep": (body.sebep or "fatura geldi").strip()[:150]}]
        cur.execute("""UPDATE ey_toptanci_teslim SET kesin_tutar=%s, fatura_geldi=%s, fatura_no=COALESCE(%s, fatura_no), kesin_kaynak='merkez',
                              iz=%s::jsonb WHERE id=%s""",
                    (t, body.fatura_geldi, (body.fatura_no or "").strip()[:40] or None, json.dumps(iz, ensure_ascii=False), tid))
        x["kesin_tutar"] = t
        _fiyat_ogren(cur, x, x["tarih"])
        tekrar = _ayni_fatura_uyari(cur, x["toptanci_id"], (body.fatura_no or "").strip() or x.get("fatura_no"), tid)
    sap = ""
    if x.get("tahmini") and not int(x.get("fiyat_eksik") or 0):
        s = (t - int(x["tahmini"])) / int(x["tahmini"])
        if abs(s) > SAPMA_UYARI:
            sap = (f" ⚠ tahminden %{round(s * 100)} farklı — fiyat değişmiş ya da birim karışmış olabilir"
                   + (" · faturadaki kalem fiyatlarını gir" if len(__import__("evvel_yeni_cekirdek").json_ac(x.get("kalemler"), []) or []) > 1 else ""))
    return {"ok": True, "mesaj": f"Tutar kesinleşti: {_tl_tr(t)}{sap}{tekrar}"}


class KalemFiyat(BaseModel):
    urun_id: str
    birim: TrTutar                 # birim fiyat, KDV DAHİL (faturadaki birim fiyat + KDV) — 'fiyat_birimi' biriminde
    fiyat_birimi: Optional[str] = None   # adım 181: fiyat hangi birimin (tane · paket · koli …) — boş = sayım birimi; sunucu çevirir


class KalemFiyatBody(BaseModel):
    fiyatlar: List[KalemFiyat]
    tarih: Optional[str] = None    # faturanın tarihi (YYYY-AA-GG) — yoksa teslim günü
    belge: Optional[str] = None    # fatura no / belge adı — kaynağa yazılır
    mutabakat_yok: bool = False    # satırlar teslimin bütün kalemini kapsamıyorsa (fatura başka ürünleri de içeriyor) → sebep ZORUNLU
    sebep: Optional[str] = None


def kalem_fiyat_yaz(cur, tid: str, body: KalemFiyatBody, kim: str, dene: bool = False) -> dict:
    """📈 adım 169 · "Faturadaki fiyatları gir" (sahip 14 Ar "yüklenmiş faturalardan fiyatlama çıkart ve fiyatları tekrar güncelle").
    Kalem kalem KDV DAHİL birim fiyat → fiyat geçmişine tur='toptanci' (bu toptancı), kaynak 'fatura · teslim <id> · <belge>',
    tarih = fatura tarihi. Sistemde OCR YOK (sahip 19 Eki E1) — fiyatı merkez (ya da sahip onayıyla asistan) okuyup yazar.
    Kurallar (bağımsız denetim): teslim kilitlenir · aynı değer ikinci kez yazılmaz (belirlenimci kimlik) · aynı teslim+ürün için farklı
    değer gelirse önceki fatura satırı İPTAL edilir · teslimin bütün kalemleri fiyatlıysa Σ(adet × fiyat) ≈ kesin tutar (±max(1 ₺, %0,5))
    yoksa YAZILMAZ · ey_toptanci_fiyat geçmişten türetilir · açık tahminler tazelenir. dene=True: hiçbir şey yazmaz, ne olacağını döner."""
    import hashlib
    toptanci_hazirla(cur)
    cur.execute("SELECT * FROM ey_toptanci_teslim WHERE id=%s AND NOT iptal FOR UPDATE", (tid,))
    x = cur.fetchone()
    if not x:
        raise HTTPException(404, "Teslim bulunamadı ya da iptal")
    x = dict(x)
    if not body.fiyatlar:
        raise HTTPException(400, "En az bir kalem fiyatı yaz")
    gun = x["tarih"]
    if body.tarih:
        try:
            gun = date.fromisoformat(body.tarih[:10])
        except ValueError:
            raise HTTPException(400, "Fatura tarihi YYYY-AA-GG olmalı")
        if gun > _is_gunu() or (x["tarih"] - gun).days > 45 or (gun - x["tarih"]).days > 45:
            raise HTTPException(400, "Fatura tarihi teslim gününden en çok 45 gün uzak olabilir (gelecek tarih olmaz)")
    from evvel_yeni_urun_api import urun_bilgi
    idler = [str(f.urun_id) for f in body.fiyatlar]
    if len(set(idler)) != len(idler):
        raise HTTPException(400, "Aynı ürün iki kez yazılmış")
    bil = urun_bilgi(cur, idler, kilit=not dene)   # Codex 2. tur P2-1: kayıtta katalog katsayısı işlem bitene dek değişmez
    yok = [i for i in idler if i not in bil]
    if yok:
        raise HTTPException(400, f"Ürün yeni katalogda yok ({len(yok)}) — listeyi yenile")
    fiyat, girilen = {}, {}
    from evvel_yeni_urun_api import fiyat_birimleri as girdi_birimleri   # giriş birimleri + fatura birimi (TEK katsayı)
    for f in body.fiyatlar:
        b = _kurus(f.birim)
        u_ = bil[str(f.urun_id)]
        if b <= 0:
            raise HTTPException(400, f"{u_['ad']}: fiyat sıfırdan büyük olmalı")
        fb = (f.fiyat_birimi or u_.get("birim") or "adet").strip()
        if fb == "adet" and (u_.get("birim") or "adet") != "adet":
            fb = "tane"   # eski istemci: tane faturası 'adet' diye gelebilir (aynı katsayı)
        if fb != (u_.get("birim") or "adet"):
            # adım 181 (Baskılı Peçete 0,25 ₺ tane ↔ 12,60 ₺ paket · Pipet 0,60 ↔ 51 ₺): faturadaki fiyat başka birimdeyse TEK çevrimle
            # sayım birimine çevrilir — fiyat geçmişi HEP sayım biriminde (gider = adet × fiyat aynı birimde kalır)
            g = next((x for x in girdi_birimleri(u_) if x["kod"] == fb), None)
            if not g:
                raise HTTPException(400, f"{u_['ad']}: '{fb}' bu ürünün birimi değil — " + " / ".join(x["kod"] for x in girdi_birimleri(u_)))
            girilen[str(f.urun_id)] = {"birim": fb, "fiyat": _tl_sayi(b)}
            b = int((Decimal(b) * g["bolen"] / g["carpan"]).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            if b <= 0:
                raise HTTPException(400, f"{u_['ad']}: {fb} fiyatı çok küçük — sayım birimi fiyatı 0 kuruş çıkıyor")
        fiyat[str(f.urun_id)] = b
    kal = __import__("evvel_yeni_cekirdek").json_ac(x["kalemler"], []) or []
    kal_id = {str(k.get("urun_id")): int(k.get("adet") or 0) for k in kal if k.get("urun_id")}
    mutabakat = None
    if kal_id and set(kal_id) <= set(fiyat) and x.get("kesin_tutar") is not None:
        top = sum(fiyat[u] * a for u, a in kal_id.items())
        fark = top - int(x["kesin_tutar"])
        tol = max(100, int(abs(int(x["kesin_tutar"])) * 0.005))
        mutabakat = {"satir_toplam": _tl_sayi(top), "kesin": _tl_sayi(int(x["kesin_tutar"])), "fark": _tl_sayi(fark), "tutuyor": abs(fark) <= tol}
        if not mutabakat["tutuyor"] and not body.mutabakat_yok:
            raise HTTPException(409, f"Kalem fiyatlarının toplamı {_tl_tr(top)}, teslimin kesin tutarı {_tl_tr(int(x['kesin_tutar']))} "
                                     f"(fark {_tl_tr(fark)}) — fiyatları ya da kesin tutarı kontrol et (KDV dahil mi?)")
    elif not body.mutabakat_yok and kal_id and not set(kal_id) <= set(fiyat):
        raise HTTPException(400, "Teslimin bütün kalemlerine fiyat yaz — yalnız bir kısmıysa 'mutabakat yok' işaretle ve sebep yaz")
    if body.mutabakat_yok and len((body.sebep or "").strip()) < 5:
        raise HTTPException(400, "Mutabakat yapılmayacaksa sebep yaz (en az 5 harf)")
    belge = (body.belge or x.get("fatura_no") or "").strip()[:60]
    kaynak = f"fatura · teslim {tid}" + (f" · {belge}" if belge else "")
    plan = []
    for uid, b in fiyat.items():
        onceki = fiyat_bilgi(cur, uid, gun, x["toptanci_id"])
        gid = "fgf-" + hashlib.md5(f"{tid}:{uid}:{b}:{gun}".encode()).hexdigest()[:16]
        plan.append({"urun_id": uid, "ad": bil[uid]["ad"], "birim": _tl_sayi(b), "sayim_birimi": bil[uid].get("birim"), "girilen": girilen.get(uid),
                     "onceki": _tl_sayi(onceki["kurus"]) if onceki else None,
                     "yuzde": round((b - onceki["kurus"]) * 100 / onceki["kurus"], 1) if onceki and onceki["kurus"] else None,
                     "teslimde": uid in kal_id, "_gid": gid, "_b": b})
    if dene:
        return {"dene": True, "tarih": gun.isoformat(), "kaynak": kaynak, "mutabakat": mutabakat,
                "plan": [{k: v for k, v in p.items() if not k.startswith("_")} for p in plan]}
    yazilan = 0
    for p in plan:
        # aynı teslim + ürün için önceki FARKLI fatura satırı → iptal (düzeltme); aynı değer → belirlenimci kimlik, ikinci kez yazılmaz
        _gecmis_iptal(cur, "urun_id = %s AND kaynak LIKE %s AND id <> %s", (p["urun_id"], f"fatura · teslim {tid}%", p["_gid"]),
                      "aynı teslimin fatura fiyatı düzeltildi", kim)
        cur.execute("SELECT 1 FROM ey_urun_fiyat_gecmis_iptal WHERE gecmis_id=%s", (p["_gid"],))
        if cur.fetchone():   # 10 → 12 → yine 10: ilk 10 satırı iptal işaretli duruyor; yeni kimlikle yazılmazsa fiyat kaybolur
            p["_gid"] = "fgf-" + uuid.uuid4().hex[:16]
        cur.execute("""INSERT INTO ey_urun_fiyat_gecmis (id, urun_id, tur, toptanci_id, birim, tarih, kaynak, girilen)
                       VALUES (%s,%s,'toptanci',%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING""",
                    (p["_gid"], p["urun_id"], x["toptanci_id"], p["_b"], gun, kaynak[:200], kim))
        yazilan += cur.rowcount or 0
        _toptanci_fiyat_turet(cur, x["toptanci_id"], p["urun_id"])
    # bu teslimden TOPLAMDAN öğrenilmiş satırlar artık geçersiz (fatura kalem fiyatı esas)
    _teslim_fiyat_iptal(cur, tid, "faturadaki kalem fiyatı girildi", kim, fatura=False)
    iz = (x.get("iz") or []) + [{"zaman": _bugun().isoformat(), "kim": kim, "eski": None, "yeni": None,
                                 "sebep": f"faturadaki kalem fiyatları girildi ({len(plan)} ürün{', mutabakat yok: ' + body.sebep.strip()[:80] if body.mutabakat_yok else ''})"}]
    cur.execute("UPDATE ey_toptanci_teslim SET iz=%s::jsonb WHERE id=%s", (json.dumps(iz, ensure_ascii=False), tid))
    tahminleri_tazele(cur, [p["urun_id"] for p in plan])
    artan = [p for p in plan if p["yuzde"] and p["yuzde"] > 0]
    return {"ok": True, "yazilan": yazilan, "mutabakat": mutabakat, "plan": [{k: v for k, v in p.items() if not k.startswith("_")} for p in plan],
            "mesaj": f"{len(plan)} ürünün fatura fiyatı kaydedildi" + (f" · {len(artan)} üründe artış" if artan else "")
                     + ("" if yazilan else " (zaten kayıtlıydı)")}


@router.post("/teslim/{tid}/kalem-fiyat")
def teslim_kalem_fiyat(tid: str, body: KalemFiyatBody, dene: bool = False, x_evvel_oturum: Optional[str] = Header(default=None)):
    _hazirla()
    with db() as (conn, cur):
        kim = _aktor(cur, x_evvel_oturum)
        cur.execute("SELECT pg_advisory_xact_lock(hashtext('ey_toptanci_fiyat_yaz'))")   # denetim: fiyat yazımı + tazele tek sırada
        return kalem_fiyat_yaz(cur, tid, body, kim, dene=dene)


class IptalBody(BaseModel):
    sebep: str


# ─────────────── E1 · FATURA BELGESİ (teslimin eki) ───────────────
BELGE_MAX_SAYFA = 6
BELGE_MAX = {"image/jpeg": 900_000, "image/png": 900_000, "image/webp": 900_000, "application/pdf": 3_500_000}


def _belge_coz(veri: str, mime: Optional[str]) -> tuple:
    import base64
    import hashlib
    v = (veri or "").strip()
    if v.startswith("data:"):
        bas, _, v = v.partition(",")
        mime = mime or bas[5:].split(";")[0]
    if mime not in BELGE_MAX:
        raise HTTPException(400, "Yalnız fotoğraf (JPEG/PNG) ya da PDF")
    try:
        ham = base64.b64decode(v, validate=True)
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "Dosya okunamadı")
    if not ham:
        raise HTTPException(400, "Dosya boş")
    if len(ham) > BELGE_MAX[mime]:
        raise HTTPException(400, "Dosya çok büyük (fotoğraf en çok 0,9 MB · PDF en çok 3,5 MB)")
    imza = {b"\xff\xd8\xff": "image/jpeg", b"\x89PNG": "image/png", b"%PDF": "application/pdf", b"RIFF": "image/webp"}
    if not any(ham.startswith(k) and (m == mime) for k, m in imza.items()) or (mime == "image/webp" and ham[8:12] != b"WEBP"):
        raise HTTPException(400, "Dosya türü içeriğiyle uyuşmuyor")
    return ham, mime, hashlib.sha256(ham).hexdigest()


def _belge_ekle(cur, tid: str, ham: bytes, mime: str, sha: str, yukleyen: str, kaynak: str) -> dict:
    # Codex 22 Eki P1: teslim satırı kilidi (panel S9 geri alma ile AYNI kilit) — 'merkez belgesi yok' denip geri alınırken belge eklenmesin
    cur.execute("SELECT iptal FROM ey_toptanci_teslim WHERE id=%s FOR UPDATE", (tid,))
    t0 = cur.fetchone()
    if not t0 or dict(t0)["iptal"]:
        raise HTTPException(409, "Bu teslim iptal edilmiş / geri alınmış — belge eklenemez")
    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("ey_top_belge:" + tid,))
    cur.execute("SELECT id FROM ey_toptanci_belge WHERE teslim_id=%s AND sha256=%s AND NOT iptal", (tid, sha))
    r = cur.fetchone()
    if r:   # aynı dosya ikinci kez (tekrar gönderim) → yeni sayfa açılmaz
        return {"id": dict(r)["id"], "tekrar": True}
    cur.execute("SELECT COALESCE(MAX(sayfa), 0) AS s, COUNT(*) AS n FROM ey_toptanci_belge WHERE teslim_id=%s AND NOT iptal", (tid,))
    s = dict(cur.fetchone())
    if int(s["n"]) >= BELGE_MAX_SAYFA:
        raise HTTPException(409, f"Bu teslime en çok {BELGE_MAX_SAYFA} sayfa eklenir")
    bid = "tb-" + uuid.uuid4().hex[:12]
    cur.execute("""INSERT INTO ey_toptanci_belge (id, teslim_id, sayfa, mime, boyut, veri, sha256, yukleyen, kaynak)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (bid, tid, int(s["s"]) + 1, mime, len(ham), ham, sha, yukleyen, kaynak))
    return {"id": bid, "sayfa": int(s["s"]) + 1, "tekrar": False}


GOVDE_MAX = 5_000_000   # base64 3,5 MB PDF ≈ 4,7 MB (Fable E1 #2: kimlik doğrulamadan önce sınırsız gövde okunmasın)


async def _govde_oku(request: Request) -> dict:
    try:
        n = int(request.headers.get("content-length") or 0)
    except ValueError:
        n = 0
    if n > GOVDE_MAX:
        raise HTTPException(413, "Dosya çok büyük")
    ham = bytearray()
    async for parca in request.stream():
        ham.extend(parca)
        if len(ham) > GOVDE_MAX:
            raise HTTPException(413, "Dosya çok büyük")
    try:
        v = json.loads(bytes(ham) or b"{}")
    except ValueError:
        raise HTTPException(400, "İstek okunamadı")
    if not isinstance(v, dict):
        raise HTTPException(400, "İstek okunamadı")
    return {"ham": bytes(ham), "v": v}


@router.post("/teslim/{tid}/belge")
async def belge_merkez(tid: str, request: Request, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Merkez: faturayı sonradan (PDF / fotoğraf) teslime ekler. Gövde: {veri: base64/data URL, mime?}."""
    g = await _govde_oku(request)
    return await run_in_threadpool(lambda: _belge_merkez(tid, g["v"], x_evvel_oturum))


def _belge_merkez(tid: str, v: dict, x_evvel_oturum: Optional[str]) -> dict:
    ham, mime, sha = _belge_coz(str(v.get("veri") or ""), v.get("mime"))
    with db() as (conn, cur):
        toptanci_hazirla(cur)
        kim = merkez_aktor(cur, x_evvel_oturum)   # çekirdek kapısı (F#2)
        cur.execute("SELECT 1 FROM ey_toptanci_teslim WHERE id=%s AND NOT iptal", (tid,))
        if not cur.fetchone():
            raise HTTPException(404, "Teslim bulunamadı ya da iptal")
        r = _belge_ekle(cur, tid, ham, mime, sha, kim, "merkez")
    return {"ok": True, **r, "mesaj": "Belge zaten ekliydi" if r["tekrar"] else f"Belge eklendi (sayfa {r['sayfa']})"}


def _telefon_teslim(cur, request_headers, method, yol, govde: bytes, tid: str, sube: Optional[str]) -> tuple:
    """Telefon (imzalı) → kişi; teslim o şubenin, son 2 gün, iptal değil; kişi o şubede İÇERİDE. Yoklama kapalıysa 503."""
    from evvel_yeni_moduller import acik as _acik
    if not _acik("yoklama"):
        raise HTTPException(503, "Telefon onayı kapalı — merkez PDF ekler")
    import evvel_yeni_yoklama_api as y
    _c, p = y.telefon_kisisi(cur, request_headers, method, yol, govde)   # Yoklama'nın tek kapısı (K4)
    cur.execute("SELECT id, sube_id, toptanci_ad, tarih, kesin_tutar, tahmini, fatura_geldi FROM ey_toptanci_teslim WHERE id=%s AND NOT iptal", (tid,))
    t = cur.fetchone()
    if not t:
        raise HTTPException(404, "Teslim bulunamadı")
    t = dict(t)
    if sube and str(t["sube_id"]) != str(sube):
        raise HTTPException(409, "Bu teslim başka şubenin")
    if t["tarih"] < _bugun() - timedelta(days=2):
        raise HTTPException(409, "Teslim eski — faturayı merkez eklesin")
    if not y.acik_mi(cur, str(t["sube_id"]), p["id"]):
        raise HTTPException(409, "Önce bu şubeye QR ile giriş yap")
    return p, t


@router.get("/teslim/{tid}/belge-telefon")
async def belge_telefon_ozet(tid: str, request: Request, sube: Optional[str] = None):
    def _is():
        with db() as (conn, cur):
            toptanci_hazirla(cur)
            p, t = _telefon_teslim(cur, request.headers, "GET", request.url.path, b"", tid, sube)
            cur.execute("SELECT COUNT(*) AS n FROM ey_toptanci_belge WHERE teslim_id=%s AND NOT iptal", (tid,))
            n = int(dict(cur.fetchone())["n"])
        tut = t.get("kesin_tutar") if t.get("kesin_tutar") is not None else t.get("tahmini")
        return {"kisi": p["ad"], "toptanci": t["toptanci_ad"], "tarih": t["tarih"].isoformat(), "belge_sayi": n, "max": BELGE_MAX_SAYFA,
                "tutar": _tl_sayi(int(tut)) if tut is not None else None, "fatura_geldi": t.get("fatura_geldi")}
    return await run_in_threadpool(_is)


@router.post("/teslim/{tid}/belge-telefon")
async def belge_telefon(tid: str, request: Request):
    g = await _govde_oku(request)
    ham_govde, v = g["ham"], g["v"]
    if len(str(v.get("veri") or "")) > 1_300_000:   # telefon fotoğrafı küçültülmüş JPEG — çözmeden önce kes
        raise HTTPException(400, "Fotoğraf çok büyük — yeniden çek")

    def _is():
        with db() as (conn, cur):
            toptanci_hazirla(cur)
            p, t = _telefon_teslim(cur, request.headers, "POST", request.url.path, ham_govde, tid, v.get("sube"))
            ham, mime, sha = _belge_coz(str(v.get("veri") or ""), v.get("mime"))
            return _belge_ekle(cur, tid, ham, mime, sha, p["ad"], "telefon")
    r = await run_in_threadpool(_is)
    return {"ok": True, **r, "mesaj": "Bu sayfa zaten eklendi" if r["tekrar"] else f"Sayfa {r['sayfa']} eklendi"}


@router.get("/teslim/{tid}/belgeler")
def belgeler(tid: str, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Merkez (Toptancı Kitabı): teslimin sayfa listesi (META — veri yok; her sayfa /belge/{id} ile tek tek)."""
    with db() as (conn, cur):
        toptanci_hazirla(cur)
        merkez_aktor(cur, x_evvel_oturum)   # çekirdek kapısı (F#2)
        cur.execute("""SELECT id, sayfa, mime, boyut, yukleyen, kaynak, zaman FROM ey_toptanci_belge
                        WHERE teslim_id=%s AND NOT iptal ORDER BY sayfa""", (tid,))
        rows = [dict(x) for x in cur.fetchall() or []]
    return {"sayfalar": [{"id": r["id"], "sayfa": r["sayfa"], "mime": r["mime"], "boyut": r["boyut"], "yukleyen": r["yukleyen"],
                          "kaynak": r["kaynak"], "zaman": r["zaman"].isoformat()} for r in rows]}


@router.get("/belge/{bid}")
def belge_getir(bid: str, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Merkez: tek sayfanın kendisi (resim / PDF)."""
    from fastapi.responses import Response
    with db() as (conn, cur):
        toptanci_hazirla(cur)
        merkez_aktor(cur, x_evvel_oturum)   # çekirdek kapısı (F#2)
        cur.execute("SELECT mime, veri FROM ey_toptanci_belge WHERE id=%s AND NOT iptal", (bid,))
        r = cur.fetchone()
        if not r:
            raise HTTPException(404, "Belge bulunamadı")
        r = dict(r)
    return Response(content=bytes(r["veri"]), media_type=r["mime"], headers={"Cache-Control": "private, max-age=3600"})


@router.post("/belge/{bid}/kaldir")
def belge_kaldir(bid: str, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Merkez: yanlış sayfayı kaldırır (silinmez — iptal, iz kalır)."""
    with db() as (conn, cur):
        toptanci_hazirla(cur)
        kim = merkez_aktor(cur, x_evvel_oturum)   # çekirdek kapısı (F#2)
        cur.execute("UPDATE ey_toptanci_belge SET iptal=TRUE, iptal_kim=%s, iptal_zaman=NOW() WHERE id=%s AND NOT iptal RETURNING id", (kim, bid))
        if not cur.fetchone():
            raise HTTPException(404, "Belge bulunamadı")
    return {"ok": True, "mesaj": "Sayfa kaldırıldı"}


SUBE_GERI_ONEK = "şube geri aldı"   # iptal sebebinin başı: şubenin geri alması (merkez iptalinden ayırt eden TEK yer)


def teslim_iptal_et(cur, tid: str, sebep: str, sayilan_varsa_dur: bool = False, sube_kim: Optional[str] = None) -> str:
    """PUBLIC — teslimi iptal eder (borçtan düşer) + panel teslimiyse depo girişi geri alınır + bağlı sipariş kalemleri çözülür.
    TEK iptal yolu: merkez (Toptancılar) ve şube paneli (S9 'Hatalı? Geri al') aynı kapıyı kullanır. Dönen: ek bilgi metni.
    Çağıranın işleminde çalışır; teslim yoksa / zaten iptalse 404. sube_kim verilirse (panel S9) sebep 'şube geri aldı · kişi · …' olur."""
    if sube_kim:
        sebep = f"{SUBE_GERI_ONEK} · {sube_kim} · {sebep[:150]}"
    cur.execute("SELECT kaynak_ref FROM ey_toptanci_teslim WHERE id=%s", (tid,))
    r0 = cur.fetchone()
    if r0 and (dict(r0)["kaynak_ref"] or "").startswith("panel:teslim:"):
        from evvel_yeni_moduller import acik as _acik
        if not _acik("depo"):   # Codex: borç düşüp stok kalmasın — önce Depo açılmalı
            raise HTTPException(409, "Depo modülü kapalı — bu teslimin depo girişi de geri alınmalı; önce Depo'yu aç")
    cur.execute("UPDATE ey_toptanci_teslim SET iptal=TRUE, iptal_sebep=%s WHERE id=%s AND NOT iptal RETURNING id, kaynak_ref",
                (sebep[:250], tid))
    r = cur.fetchone()
    if not r:
        raise HTTPException(404, "Teslim bulunamadı ya da zaten iptal")
    ek = ""
    et = _teslim_fiyat_iptal(cur, tid, "teslim iptal edildi", None)
    if et:
        tahminleri_tazele(cur, sorted(et))
        ek = f" · bu teslimden öğrenilen {len(et)} fiyat da geri alındı"
    # KİLİT SIRASI panel teslimiyle AYNI: önce Depo, sonra Sipariş (Codex P2: ters sıra eşzamanlı teslim + iptalde kilitlenme yapıyordu)
    ref = dict(r)["kaynak_ref"] or ""
    if ref.startswith("panel:teslim:"):   # yeni panel teslimi: depo girişi de geri alınır (Depo açık — yukarıda denetlendi)
        from evvel_yeni_depo_api import hareket_iptal
        d = hareket_iptal(cur, bag=ref, sebep=f"toptancı teslimi iptal · {sebep[:100]}")
        if sayilan_varsa_dur and d["kalan"]:   # Fable S9: panelden geri almada sayılmış ürün sessiz stok fazlası bırakmasın → işlem
            raise HTTPException(409, "Bu teslimdeki ürün sonradan sayılmış — geri almak için merkeze haber ver")   # tamamen geri alınır
        ek += f" · depo girişi geri alındı ({d['iptal']} kalem)" + (
            f" · sonradan SAYILAN {', '.join(d['kalan'])} geri alınmadı (stok sayımla kesinleşti)" if d["kalan"] else "")
    from evvel_yeni_moduller import acik as _acik2
    if _acik2("siparis"):   # Fable D4-1: bağlı sipariş kalemleri çözülür → yeniden 'bekleniyor' (yumuşak bağ)
        n_ = __import__("evvel_yeni_siparis_api").teslim_iptal_edildi(cur, tid)
        ek += f" · {n_} sipariş kalemi yeniden bekleniyor" if n_ else ""
    return ek


def panel_teslim_kilitle(cur, tid: str, sube_id: str) -> Optional[dict]:
    """PUBLIC (şube paneli S9): bu şubenin PANEL teslimini kilitler (FOR UPDATE) → {tarih, iptal, merkez_isledi} ya da None.
    merkez_isledi = merkez tutarı düzeltti (iz) ya da merkez belge ekledi (telefonla çekilen fotoğraf personelin kendi eki — sayılmaz)."""
    cur.execute("SELECT id, kaynak_ref, sube_id, tarih, iptal, iz FROM ey_toptanci_teslim WHERE id=%s FOR UPDATE", (tid,))
    t = cur.fetchone()
    t = dict(t) if t else None
    if not t or str(t.get("sube_id") or "") != str(sube_id) or not (t.get("kaynak_ref") or "").startswith("panel:teslim:"):
        return None
    cur.execute("SELECT 1 FROM ey_toptanci_belge WHERE teslim_id=%s AND kaynak='merkez' AND NOT iptal LIMIT 1", (tid,))
    return {"ref": t["kaynak_ref"], "tarih": t["tarih"], "iptal": bool(t["iptal"]), "merkez_isledi": bool(t.get("iz")) or cur.fetchone() is not None}


def panel_teslimleri(cur, sube_id: str, gun: date) -> List[dict]:
    """PUBLIC (şube paneli S9): o şubenin o günkü PANEL teslimleri (iptaller dahil) — kalem/adet, teslim alan, merkez işledi mi.
    Tutar DÖNMEZ (panelde yalnız personelin kendi girdiği teslim görünür; borç/fiyat merkezin)."""
    cur.execute("""SELECT t.id, t.toptanci_ad, t.kalemler, t.teslim_alan, t.iptal, t.iptal_sebep, t.iz, t.zaman,
                          EXISTS (SELECT 1 FROM ey_toptanci_belge b WHERE b.teslim_id=t.id AND b.kaynak='merkez' AND NOT b.iptal) AS mb
                   FROM ey_toptanci_teslim t
                   WHERE t.sube_id=%s AND t.tarih=%s AND t.kaynak_ref LIKE 'panel:teslim:%%' ORDER BY t.zaman""", (str(sube_id), gun))
    out = []
    for x in cur.fetchall() or []:
        x = dict(x)
        k = x.get("kalemler") or []
        out.append({"id": x["id"], "toptanci": x.get("toptanci_ad"), "kalem": len(k), "adet": sum(int(i.get("adet") or 0) for i in k),
                    "teslim_alan": x.get("teslim_alan"), "iptal": bool(x["iptal"]), "merkez_isledi": bool(x.get("iz")) or bool(x.get("mb")),
                    "iptal_eden": None if not x["iptal"] else ("sube" if (x.get("iptal_sebep") or "").startswith(SUBE_GERI_ONEK) else "merkez"),
                    "saat": x["zaman"].astimezone(__import__("evvel_yeni_zaman").TR_TZ).strftime("%H:%M") if x.get("zaman") else None})
    return out


@router.post("/teslim/{tid}/iptal")
def teslim_iptal(tid: str, body: IptalBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    if len((body.sebep or "").strip()) < 3:
        raise HTTPException(400, "İptal sebebini yaz")
    _hazirla()
    with db() as (conn, cur):
        toptanci_hazirla(cur)
        ek = teslim_iptal_et(cur, tid, f"{body.sebep.strip()[:150]} · {_aktor(cur, x_evvel_oturum)}")
    return {"ok": True, "mesaj": "Teslim iptal edildi — borçtan düştü" + ek}



# ─────────────── ÜRÜN FİYATLARI (panel kataloğu şeklinde) ───────────────
def _elle_ve_toptanci_fiyatlari(cur, idler: Optional[List[str]] = None) -> tuple:
    """(elle girilen fiyat {urun_id: satır}, toptancı fiyatları {anahtar: [{toptanci, birim, tarih}]}) — yeni ve eski fiyat ekranı
    ORTAK (Dalga 4, K8: iki birebir kopya). idler None → hepsi."""
    kos, prm = ("WHERE urun_id = ANY(%s)", (idler,)) if idler is not None else ("", ())
    cur.execute(f"SELECT urun_id, birim, girilen, zaman FROM ey_urun_fiyat {kos}", prm)
    elle = {dict(r)["urun_id"]: dict(r) for r in cur.fetchall() or []}
    tad = __import__("evvel_yeni_tanim_api").adlar(cur, "ey_toptanci")   # toptancı adı Tanımlar'dan (F#32)
    kos2 = "WHERE f.urun_anahtar = ANY(%s)" if idler is not None else ""
    cur.execute(f"SELECT f.urun_anahtar, f.birim, f.tarih, f.toptanci_id FROM ey_toptanci_fiyat f {kos2}", prm)
    top_f = {}
    for r in cur.fetchall() or []:
        r = dict(r)
        top_f.setdefault(r["urun_anahtar"], []).append({"toptanci": tad.get(str(r["toptanci_id"])), "birim": _tl_sayi(int(r["birim"])),
                                                        "tarih": r["tarih"].isoformat()})
    return elle, top_f


def _fiyat_bekliyor(h: dict) -> Optional[str]:
    """Kesin tutarlı teslimin fatura fiyatları girilmeli mi? 'fiyatsiz' = fiyatı hiç bilinmeyen kalem var · 'sapma' = tahminden %5'ten çok
    farklı · 'kucuk' = çok kalemli, fark %5'in altında (hangi ürün arttı belli değil). None: gerek yok / sistem kendisi öğrendi."""
    kal = [k for k in h.get("kalemler") or [] if k.get("urun_id")]
    if h["tur"] != "teslim" or h.get("iptal") or h.get("eski_defter") or h.get("fatura_fiyatli") or h.get("kesin") is None or not kal:
        return None
    if h.get("fiyat_eksik"):
        return "fiyatsiz"
    if h.get("sapma_uyari"):
        return "sapma"
    if len(kal) > 1 and h.get("tahmini") and abs(h["kesin"] - h["tahmini"]) > max(1, h["kesin"] * 0.005):   # fatura mutabakat payıyla aynı
        return "kucuk"
    return None


@router.get("/fiyat-degisimleri")
def fiyat_degisimleri(x_evvel_oturum: Optional[str] = Header(default=None)):
    """📈 ZAM TAKİBİ (adım 185 · sahip 23 Ara "izlerde ürün artışlarını takip edebilmeliyiz"): bütün ürünlerin fiyat değişimleri tek listede,
    yeniden eskiye. YALNIZ OKUR. bekleyen: tutarı kesin ama kalem fiyatı girilmemiş teslimler (_fiyat_bekliyor) — zam burada sessizce
    kalıyordu (sistem yalnız tek kalem + küçük sapmada kendi öğrenir)."""
    _hazirla()
    with db() as (conn, cur):
        merkez_aktor(cur, x_evvel_oturum)
        toptanci_hazirla(cur)
        from evvel_yeni_urun_api import katalog as _ey_katalog
        ur = {str(u["id"]): {"ad": u["ad"], "birim": u.get("birim") or "adet", "kategori": k["ad"]} for k in _ey_katalog(cur) for u in k["urunler"]}
        satir = [{**{k: v for k, v in d.items() if k != "anahtar"}, "urun_id": uid, **ur[uid]}
                 for uid, rs in _gecmis_satirlari(cur, list(ur)).items() for d in _degisimler(rs) if d["fark"]]
        tidler = sorted({d["teslim_id"] for d in satir if d["teslim_id"]})
        belge, adet = {}, {}
        if tidler:
            cur.execute("SELECT teslim_id, COUNT(*) AS n FROM ey_toptanci_belge WHERE teslim_id = ANY(%s) AND NOT iptal GROUP BY teslim_id", (tidler,))
            belge = {dict(x)["teslim_id"]: int(dict(x)["n"]) for x in cur.fetchall() or []}
            cur.execute("SELECT id, kalemler FROM ey_toptanci_teslim WHERE id = ANY(%s) AND NOT iptal", (tidler,))
            for x in cur.fetchall() or []:
                for k in __import__("evvel_yeni_cekirdek").json_ac(dict(x)["kalemler"], []) or []:
                    if k.get("urun_id"):
                        an = (dict(x)["id"], str(k["urun_id"]))
                        adet[an] = adet.get(an, 0) + int(k.get("adet") or 0)
        for d in satir:
            d["belge_sayi"] = belge.get(d["teslim_id"], 0)
            d["adet"] = adet.get((d["teslim_id"], d["urun_id"])) or None
            d["etki"] = round(d["fark"] * d["adet"], 2) if d["adet"] else None   # bu alımda fazladan (+) / eksik (−) ödenen
        satir.sort(key=lambda d: (d["tarih"], d["ad"]), reverse=True)
        try:
            from evvel_yeni_yetki import yol_izinli
            liste = yol_izinli("GET", "/api/evvel-yeni/toptanci/ozet", x_evvel_oturum)
            gorur = all(yol_izinli("GET", y, x_evvel_oturum) for y in
                        ("/api/evvel-yeni/toptanci/teslim/x/belgeler", "/api/evvel-yeni/toptanci/belge/x"))
        except Exception:  # noqa: BLE001 — izin okunamıyorsa teslim tutarı / fatura gösterilmez
            log.warning("toptanci: zam takibi izni okunamadı", exc_info=True)
            liste = gorur = False
        bekleyen = [{"h": h, "t": {"id": t["id"], "ad": t["ad"]}, "neden": n} for t in _hesap(cur, _bugun()) for h in t["hareketler"]
                    for n in [_fiyat_bekliyor(h)] if n] if liste else None
    if bekleyen:
        bekleyen.sort(key=lambda x: x["h"]["tarih"], reverse=True)
        bekleyen.sort(key=lambda x: x["neden"] == "kucuk")
    return {"degisimler": satir, "bekleyen": bekleyen, "belge_gorur": gorur}


def _fiyatlar_yeni(cur) -> dict:
    """Yeni katalog (ey_urun) × o gün geçerli fiyat (fiyat_bilgi). 1 SAYIM birimi, KDV dahil."""
    from evvel_yeni_urun_api import katalog as _ey_katalog
    kat = _ey_katalog(cur)
    idler = [str(u["id"]) for k in kat for u in k["urunler"]]
    elle, top_f = _elle_ve_toptanci_fiyatlari(cur, idler)
    gecmis, oku = _gecmis_satirlari(cur, idler), fiyat_okuyucu(cur, idler)
    out = []
    for k in kat:
        satir = []
        for u in k["urunler"]:
            uid = str(u["id"])
            f = oku(uid)
            e = elle.get(uid)
            son = _son_degisim(gecmis.get(uid, []))   # adım 172 · 185: geçerli fiyatın SON gerçek değişimi
            satir.append({"id": uid, "ad": u["ad"], "gecerli": _tl_sayi(f["kurus"]) if f else None, "kaynak": f["kaynak"] if f else None, "son_degisim": son,
                          "birim": u.get("birim") or "adet", "koli": u.get("koli_ici"),
                          "elle": _tl_sayi(int(e["birim"])) if e else None, "elle_kim": e.get("girilen") if e else None,
                          "son_alis": None, "katalog": None, "toptanci": top_f.get(uid, [])})
        out.append({"id": str(k["id"]), "ad": k["ad"], "emoji": k.get("emoji"), "urunler": satir,
                    "eksik": sum(1 for x in satir if x["gecerli"] is None)})
    from evvel_yeni_cekirdek import yeni_donem
    return {"kategoriler": out, "eksik": sum(k["eksik"] for k in out), "toplam": sum(len(k["urunler"]) for k in out), "evren": "yeni",
            "varsayilan_evren": "yeni" if yeni_donem(cur) else "eski",
            "not": "YENİ KATALOG — fiyat 1 SAYIM birimi başına (ürünün biriminde), KDV DAHİL. Geçerli olan EN YENİ tarihli fiyattır: "
                   "toptancı faturasından öğrenilen ya da elle girilen. Her değişiklik tarihli geçmişe yazılır (geçen ayın gideri o günün fiyatıyla hesaplanır)."}


@router.get("/fiyatlar")
def urun_fiyatlari(evren: Optional[str] = None):
    """Panel kataloğu (siparis_kategori → siparis_urun) + her ürünün GEÇERLİ fiyatı (KDV dahil) ve kaynağı.
    Sıra: elle girilen → son alış (KDV dahil) → katalog. Toptancıya özel öğrenilen fiyatlar ayrıca listelenir."""
    _hazirla()
    with db() as (conn, cur):
        toptanci_hazirla(cur)
        from evvel_yeni_cekirdek import yeni_donem
        if (evren == "yeni") if evren in ("yeni", "eski") else yeni_donem(cur):
            return _fiyatlar_yeni(cur)
        cur.execute("SELECT id::text AS id, kod, ad, emoji, sira FROM siparis_kategori WHERE aktif ORDER BY sira, ad")
        kats = [dict(r) for r in cur.fetchall() or []]
        cur.execute("""SELECT id::text AS id, kategori_id::text AS kategori_id, ad, sira, birim_fiyat_tl, depo_stok_kalem_kodu
                         FROM siparis_urun WHERE aktif ORDER BY sira, ad""")
        urunler = [dict(r) for r in cur.fetchall() or []]
        birimler = {}
        try:   # birim / koli bilgisi (eski kurulumda kolon olmayabilir)
            with savepoint(cur, "sp_ey_fiyat_birim"):
                cur.execute("""SELECT id::text AS id, birim, COALESCE(koli_ic_adet, koli_adet) AS koli FROM siparis_urun WHERE aktif""")
                birimler = {dict(r)["id"]: dict(r) for r in cur.fetchall() or []}
        except Exception:  # noqa: BLE001
            pass
        idler = [u["id"] for u in urunler]
        kodlar = list(set(idler) | {u["depo_stok_kalem_kodu"] for u in urunler if u.get("depo_stok_kalem_kodu")})
        af, ko = {}, {}
        try:
            with savepoint(cur, "sp_ey_fiyat_af"):
                cur.execute("""SELECT DISTINCT ON (kalem_kodu) kalem_kodu, birim_maliyet_tl, gecerli_baslangic FROM urun_alis_fiyat
                                WHERE kalem_kodu = ANY(%s) AND birim_maliyet_tl > 0
                                ORDER BY kalem_kodu, gecerli_baslangic DESC, created_at DESC""", (kodlar,))
                af = {dict(r)["kalem_kodu"]: dict(r) for r in cur.fetchall() or []}
                cur.execute("SELECT kalem_kodu, kdv_oran FROM kalem_kdv_oran WHERE kalem_kodu = ANY(%s)", (kodlar,))
                ko = {dict(r)["kalem_kodu"]: Decimal(dict(r)["kdv_oran"] or 0) for r in cur.fetchall() or []}
        except Exception as e:  # noqa: BLE001
            log.warning("ürün fiyatları: alış fiyatı okunamadı: %s", str(e)[:150])
        elle, top_f = _elle_ve_toptanci_fiyatlari(cur)
    out = []
    for k in kats:
        satir = []
        for u in [x for x in urunler if x["kategori_id"] == k["id"]]:
            son = None
            for kod in (u["id"], u.get("depo_stok_kalem_kodu")):
                if kod and kod in af:
                    oran = ko.get(kod, ko.get(u["id"]))
                    son = {"birim": _tl_sayi(_kr(Decimal(af[kod]["birim_maliyet_tl"]) * (1 + _kdv_kesir(oran or 0)))),
                           "kdv_yok": oran is None, "tarih": af[kod]["gecerli_baslangic"].isoformat() if af[kod].get("gecerli_baslangic") else None}
                    break
            e = elle.get(u["id"])
            kat = float(u["birim_fiyat_tl"]) if u.get("birim_fiyat_tl") else None
            if e:
                gecerli, kaynak = _tl_sayi(int(e["birim"])), "elle"
            elif son:
                gecerli, kaynak = son["birim"], "son alış"
            elif kat:
                gecerli, kaynak = kat, "katalog"
            else:
                gecerli, kaynak = None, None
            bk = birimler.get(u["id"]) or {}
            satir.append({"id": u["id"], "ad": u["ad"], "gecerli": gecerli, "kaynak": kaynak,
                          "birim": (bk.get("birim") or "").strip() or None, "koli": int(bk["koli"]) if bk.get("koli") else None,
                          "elle": _tl_sayi(int(e["birim"])) if e else None, "elle_kim": e.get("girilen") if e else None,
                          "son_alis": son, "katalog": kat, "toptanci": top_f.get(u["id"], [])})
        out.append({"id": k["id"], "ad": k["ad"], "emoji": k.get("emoji"), "urunler": satir,
                    "eksik": sum(1 for x in satir if x["gecerli"] is None)})
    return {"kategoriler": out, "eksik": sum(k["eksik"] for k in out), "toplam": sum(len(k["urunler"]) for k in out), "evren": "eski",
            "varsayilan_evren": "eski",
            "not": "GEÇİŞ (eski katalog) — Her şey ADET başına (sahip: 'her şeyi sayılabilir, adet mantığında fiyatlayalım'), KDV DAHİL — şube teslimde adet sayar. "
                   "Sıra: elle girilen → son alış → katalog. "
                   "Toptancı tahmini önce o toptancının kendi faturasından öğrenilen fiyatı kullanır."}


class FiyatBody(BaseModel):
    urun_id: str
    birim: Optional[TrTutar] = None     # boş → elle fiyat silinir
    tarih: Optional[str] = None         # hangi günden geçerli (YYYY-AA-GG); boş = bugün, ürünün İLK fiyatıysa sistemin başından


def tahminleri_tazele(cur, urunler: Optional[List[str]] = None) -> int:
    """Kesinleşmemiş (ve iptal olmayan) teslimlerin tahminini güncel fiyatlarla yeniden hesapla (Codex: fiyat girilince eski tahmin kalıyordu).
    F6.3 T1 (1 Kasım kesimi): yeni dönemde ESKİ dönem teslimleri yeniden hesaplanmaz — eski kimlikli kalemin fiyatı artık sorulmaz,
    tahmin 'fiyat yok'a dönerdi; Ekim tahmini son hâliyle DONAR (kesin tutar girilince zaten kapanır)."""
    from evvel_yeni_cekirdek import panel_baslangic, yeni_donem
    sinir = panel_baslangic(cur) if yeni_donem(cur) else date(2000, 1, 1)
    kos, prm = ("", ()) if urunler is None else (   # yalnız fiyatı değişen ürünü taşıyan teslimler
        " AND EXISTS (SELECT 1 FROM jsonb_array_elements(kalemler) k WHERE k->>'urun_id' = ANY(%s))", ([str(u) for u in urunler],))
    cur.execute(f"SELECT id, toptanci_id, tarih, kalemler FROM ey_toptanci_teslim WHERE kesin_tutar IS NULL AND NOT iptal AND tarih >= %s{kos} ORDER BY id",
                (sinir,) + prm)
    n, xs = 0, [dict(r) for r in cur.fetchall() or []]
    oku = fiyat_okuyucu(cur) if xs else None
    for x in xs:
        kal = __import__("evvel_yeni_cekirdek").json_ac(x["kalemler"], [])
        if not kal:
            continue
        satir, tahmini, eksik = _tahmin(cur, x["toptanci_id"], [{"urun_id": k.get("urun_id"), "urun_ad": k.get("ad"), "adet": k.get("adet")} for k in kal], x["tarih"], oku)
        cur.execute("UPDATE ey_toptanci_teslim SET kalemler=%s::jsonb, tahmini=%s, fiyat_eksik=%s WHERE id=%s AND kesin_tutar IS NULL",
                    (json.dumps(satir, ensure_ascii=False), tahmini, eksik, x["id"]))   # denetim: araya giren kesin tutar ezilmesin
        n += 1
    return n


@router.post("/fiyat")
def urun_fiyat_gir(body: FiyatBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    _hazirla()
    with db() as (conn, cur):
        toptanci_hazirla(cur)
        # F#38: ÖNCE yeni katalog (PUBLIC urun_ad); eski siparis_urun yalnız geçişte ve savepoint'te — eski tablo kalkınca 500 olmasın
        from evvel_yeni_cekirdek import yeni_donem
        from evvel_yeni_urun_api import urun_ad
        ad = urun_ad(cur, body.urun_id)
        r = {"ad": ad} if ad else None
        if not r and not yeni_donem(cur):
            try:
                with savepoint(cur, "sp_ey_fiyat_eski_ad"):
                    cur.execute("SELECT ad FROM siparis_urun WHERE id::text=%s", (body.urun_id,))
                    r = cur.fetchone()
            except Exception:  # noqa: BLE001
                r = None
        if not r:
            raise HTTPException(404, "Ürün bulunamadı")
        kim = _aktor(cur, x_evvel_oturum)
        if body.birim is None:
            cur.execute("DELETE FROM ey_urun_fiyat WHERE urun_id=%s RETURNING urun_id", (body.urun_id,))
            from evvel_yeni_urun_api import urun_bilgi
            if cur.fetchone() and urun_bilgi(cur, [body.urun_id]):
                _fiyat_gecmis_yaz(cur, body.urun_id, "elle", None, _is_gunu(), "elle fiyat kaldırıldı", girilen=kim)
            tahminleri_tazele(cur, [body.urun_id])
            return {"ok": True, "mesaj": f"{dict(r)['ad']}: elle fiyat kaldırıldı"}
        b = _kurus(body.birim)
        if b <= 0:
            raise HTTPException(400, "Fiyat sıfırdan büyük olmalı")
        cur.execute("""INSERT INTO ey_urun_fiyat (urun_id, birim, girilen) VALUES (%s,%s,%s)
                       ON CONFLICT (urun_id) DO UPDATE SET birim=EXCLUDED.birim, girilen=EXCLUDED.girilen, zaman=NOW()""",
                    (body.urun_id, b, kim))
        from evvel_yeni_urun_api import urun_bilgi
        from evvel_yeni_cekirdek import panel_baslangic
        gun = _is_gunu()   # gece 00–02 girilen fiyat o İŞ GÜNÜNE
        if urun_bilgi(cur, [body.urun_id]):   # eski kimlik fiyat geçmişine girmez
            cur.execute("SELECT 1 FROM ey_urun_fiyat_gecmis g WHERE urun_id=%s" + _IPTAL_DEGIL + " LIMIT 1", (body.urun_id,))
            ilk = cur.fetchone() is None
            if body.tarih:
                try:
                    gun = date.fromisoformat(body.tarih[:10])
                except ValueError:
                    raise HTTPException(400, "Tarih YYYY-AA-GG olmalı")
                if gun > _is_gunu() or gun < panel_baslangic(cur):
                    raise HTTPException(400, f"Fiyat {panel_baslangic(cur):%d.%m.%Y} ile bugün arasında bir günden geçerli olabilir")
            elif ilk:   # ürünün ilk fiyatı: bugünden yazılırsa önceki tüketim fiyatsız kalıyordu
                gun = min(gun, panel_baslangic(cur))
            _fiyat_gecmis_yaz(cur, body.urun_id, "elle", b, gun, "elle", girilen=kim)
        tahminleri_tazele(cur, [body.urun_id])
    return {"ok": True, "mesaj": f"{dict(r)['ad']}: {_tl_tr(b)} (KDV dahil) · {gun:%d.%m.%Y} gününden geçerli"}


# 🧩 Bekleyen işler kayıt defterine (Kasa bu modülü tanımaz; modül kapanınca satırları da kalkar)
bekleyen_is_kaydet("toptanci", lambda cur, b: toptanci_isleri(cur))

