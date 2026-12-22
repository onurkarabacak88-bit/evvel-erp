"""💸 EVVEL YENİ · GİDER (2026-10-15) — ŞUBENİN KENDİ İŞLETME YÜKÜ.

Sahip kararları:
  · "Şubeler sanki hiç borcu yokmuş gibi — yalnız malı ve tükettiği giderleri ödemekle
    mükellef. Krediler, ev taksiti vb. şubenin değil" → borç/kredi/patron şahsi buraya
    GİRMEZ (patron katmanı).
  · ORTAK KARAR (sahip + Codex + Claude, 2026-10-15): ŞUBE MAL GİDERİ = ÜRÜN AÇ × fiyat
    (gerçekten açılıp kullanılan). DEPODAN SEVK BEDELİ AYRI hesaplanır, gidere EKLENMEZ —
    sevk stoktur, tüketim giderdir; aradaki fark "şubenin rafında bekleyen mal".
  · "Depo Gazze'de; fatura vergisel sebeple Zafer'e kesiliyor" → fatura şubesi KULLANILMAZ.
  · Ödeme formundan girilen kira / fatura / personel / anlık / diğer → AİT OLDUĞU AYA,
    seçilen şubeye (ya da Ortak satırına) gider olarak yazılır. Ödeme yolu gideri değiştirmez.
  · "Depoya geliş fiyatından değil GÜNCELLENMİŞ fiyattan" → sevk gününde geçerli EN SON
    onaylı alış fiyatı (urun_alis_fiyat; adet başına, KDV hariç) → KDV eklenir (gelir
    KDV dahil olduğu için iki taraf aynı dilde).
  · Fiyat yoksa katalog fiyatı; o da yoksa UYDURULMAZ, "fiyatı eksik" sayılır.
  · Dükkân çekmecesinden yapılan harcamalar şubenin küçük gideri; ama PATRON ŞAHSİ olanlar
    (ör. "Onur bey sigara") tek tıkla ÇEKİŞ'e ayrılır — şube gideri sayılmaz.

Eski tablolardan YALNIZ OKUR. Kendi küçük tablosu: ey_gider_sinif (elle sınıflandırma).
"""

import logging
from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from database import db, savepoint
from evvel_yeni_kasa_api import kasa_hazirla as _hazirla, pos_oranlari as _oranlar, kasa_kayitlari as _yukle
from evvel_yeni_cekirdek import aktor as _aktor, kilit as _kilit, kurus as _kurus, tl_sayi as _tl_sayi
from evvel_yeni_gelir_api import ay_sinirlari as _ay_sinirlari
from evvel_yeni_kasa_api import kapanis_kanallari as _kapanis_kanallari   # TEK kanal kuralı Kasa (T1-14)

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/evvel-yeni/gider", tags=["evvel-yeni-gider"])

# 👥 ŞUBE PERSONEL YÜKÜ (IS 5db · sahip 31 Eki "kart şubesi vergisel, isimler önemli değil, maaşlar aynı" · Fable + Opus tarafsız → Opus karar):
# şube personelinin TOPLAM hak edişi şubelere KADRO NORMU oranında; kişinin kart şubesi dağıtım anahtarı DEĞİL. Kart şubesi olmayan
# (İbrahim / Merve) ORTAK'ta kalır (Kazanç ciroyla dağıtır). Sonraki adım: 1 Kasım'dan QR yoklamasıyla gerçekleşen kişi-gün (norm = yedek).
PERSONEL_NORM = {"sube-zafer": 4, "sube-tema": 1.5, "sube-koycegiz": 1.5, "sube-alsancak": 1.5}   # 1,5 = 1 tam + 1 yarı zamanlı

TURLER = {"mal": "Mal (tüketim — sayımdan)", "kira": "Kira", "fatura": "Fatura / abonelik", "personel": "Personel",
          "dukkan": "Dükkân küçük giderleri", "anlik": "Anlık gider", "diger": "Diğer", "komisyon": "POS / online komisyonu",
          "sgk": "SGK (işveren primi)"}
KALEMLER = list(TURLER)
# 🏷 NİTELİK (adım 183 · sahip 22 Ara: "yaptırılan şeyler … anlık giderler ve normal şubenin kasasından çıkmış giderler haricinde de karlılık
# görebilmek" · Fable + Codex): her ay olan → 'olagan' · bir kerelik → 'tek' · işletmenin gideri olmayan (kredi masrafı, hisse alımı) → 'disi'.
# İşaret yoksa: anlık / diğer / dükkân kasası 'tek' sayılır (sahibin tarifi), gerisi 'olagan'. 'disi' HİÇBİR kazanca girmez, ayrı listelenir.
NITELIKLER = ("olagan", "tek", "disi")
_TEK_VARSAYILAN = ("anlik", "diger", "dukkan")
VARSAYILAN_KDV = Decimal("0.10")
_SINIF_HAZIR = False


def _sinif_tablosu(cur):
    global _SINIF_HAZIR
    if _SINIF_HAZIR:
        return
    from evvel_yeni_cekirdek import ddl_kur, kolon_var
    if __import__("evvel_yeni_cekirdek").tablo_var(cur, "ey_gider_sinif"):   # 19 Eki dersi: yalnız eksikse DDL
        if not kolon_var(cur, "ey_gider_sinif", "nitelik"):   # adım 183: olagan | tek | disi
            ddl_kur(cur, "ey_gider_sinif_nitelik", lambda c: c.execute("ALTER TABLE ey_gider_sinif ADD COLUMN IF NOT EXISTS nitelik TEXT"))
        _SINIF_HAZIR = True
        return
    with savepoint(cur, "sp_ey_gider_sinif"):   # Fable: SET LOCAL çağıranın (Ödeme) işlemine sızıyordu → savepoint + DEFAULT
        _onceki_lt = __import__("evvel_yeni_cekirdek").lock_timeout_ayarla(cur, "3s")
        cur.execute("""CREATE TABLE IF NOT EXISTS ey_gider_sinif (
                         kaynak_ref TEXT PRIMARY KEY, tur TEXT NOT NULL, kimin TEXT, nitelik TEXT,
                         degistiren TEXT, zaman TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
        __import__("evvel_yeni_cekirdek").lock_timeout_ayarla(cur, _onceki_lt)   # çağıranın değeri geri (Fable D4-4)


def _depo_id(cur) -> Optional[str]:
    """Depo şubesi: sevkiyatların EN ÇOK çıktığı kaynak (subeler'de depo bayrağı yok)."""
    try:
        with savepoint(cur, "sp_ey_depo"):
            cur.execute("""SELECT COALESCE(y.sevk_kaynak_depo_sube_id, t.hedef_depo_sube_id, t.sevkiyat_sube_id) AS d, COUNT(*) n
                             FROM stok_yolda y LEFT JOIN siparis_talep t ON t.id = y.siparis_talep_id
                            WHERE y.sevk_ts >= NOW() - INTERVAL '120 days'
                            GROUP BY 1 ORDER BY 2 DESC LIMIT 1""")
            r = cur.fetchone()
            if r and dict(r).get("d"):
                return str(dict(r)["d"])
    except Exception:  # noqa: BLE001
        pass
    return "sube-tema"


_FIYAT_SQL = """
  LEFT JOIN LATERAL (
    SELECT birim_maliyet_tl, gecerli_baslangic FROM urun_alis_fiyat
     WHERE kalem_kodu = s.kalem_kodu AND gecerli_baslangic <= s.gun
     ORDER BY gecerli_baslangic DESC, created_at DESC LIMIT 1) f ON TRUE
  LEFT JOIN siparis_urun su ON su.id::text = s.kalem_kodu
  LEFT JOIN kalem_kdv_oran k ON k.kalem_kodu = s.kalem_kodu
"""


def _mal_satirlari(cur, bas: date, son: date, depo: str):
    """(şube_id, gün, kalem, adet, net_birim, kdv_oran, kaynak, fiyat_kaynak) — sevk + doğrudan teslim."""
    satir = []
    # 1) Depo → şube sevkiyatları (stok_yolda; adet = sevk_adet; iptaller zaten silinmiş)
    try:
        with savepoint(cur, "sp_ey_sevk"):
            cur.execute(f"""
              WITH s AS (
                SELECT y.sube_id, y.kalem_kodu, y.kalem_adi, y.sevk_adet::numeric AS adet,
                       (y.sevk_ts AT TIME ZONE 'Europe/Istanbul')::date AS gun,
                       COALESCE(y.sevk_kaynak_depo_sube_id, t.hedef_depo_sube_id, t.sevkiyat_sube_id) AS kaynak_depo
                  FROM stok_yolda y LEFT JOIN siparis_talep t ON t.id = y.siparis_talep_id
                 WHERE y.sevk_adet > 0
                   AND (y.sevk_ts AT TIME ZONE 'Europe/Istanbul')::date BETWEEN %s AND %s)
              SELECT s.sube_id, s.gun, s.kalem_kodu, COALESCE(s.kalem_adi, su.ad, s.kalem_kodu) AS ad, s.adet,
                     COALESCE(f.birim_maliyet_tl, su.birim_fiyat_tl) AS birim,
                     CASE WHEN f.birim_maliyet_tl IS NOT NULL THEN 'alış fiyatı'
                          WHEN su.birim_fiyat_tl IS NOT NULL THEN 'katalog' END AS fk,
                     f.gecerli_baslangic AS fiyat_tarihi, COALESCE(k.kdv_oran, %s) AS kdv
                FROM s {_FIYAT_SQL}
               WHERE s.sube_id IS DISTINCT FROM s.kaynak_depo""", (bas, son, VARSAYILAN_KDV))
            for r in cur.fetchall() or []:
                satir.append({**dict(r), "kaynak": "depodan sevk"})
    except Exception as e:  # noqa: BLE001
        log.warning("evvel-yeni gider: sevk okunamadı: %s", str(e)[:200])
    # 2) Toptancının doğrudan şubeye getirdiği (merkez_stok_sevk; depoya girişler hariç)
    try:
        with savepoint(cur, "sp_ey_dogrudan"):
            cur.execute(f"""
              WITH s AS (SELECT sube_id, kalem_kodu, adet::numeric AS adet, tarih AS gun FROM merkez_stok_sevk
                          WHERE tarih BETWEEN %s AND %s AND adet > 0 AND sube_id IS DISTINCT FROM %s)
              SELECT s.sube_id, s.gun, s.kalem_kodu, COALESCE(su.ad, s.kalem_kodu) AS ad, s.adet,
                     COALESCE(f.birim_maliyet_tl, su.birim_fiyat_tl) AS birim,
                     CASE WHEN f.birim_maliyet_tl IS NOT NULL THEN 'alış fiyatı'
                          WHEN su.birim_fiyat_tl IS NOT NULL THEN 'katalog' END AS fk,
                     f.gecerli_baslangic AS fiyat_tarihi, COALESCE(k.kdv_oran, %s) AS kdv
                FROM s {_FIYAT_SQL}""", (bas, son, depo, VARSAYILAN_KDV))
            for r in cur.fetchall() or []:
                satir.append({**dict(r), "kaynak": "toptancıdan doğrudan"})
    except Exception as e:  # noqa: BLE001
        log.warning("evvel-yeni gider: doğrudan teslim okunamadı: %s", str(e)[:200])
    return satir


from evvel_yeni_kopru import urun_ac_parcala as _urun_ac_parcala   # köprü tek yerde (kesimde dosya silinir)


def _tuketim_satirlari(cur, bas: date, son: date):
    """ŞUBE MAL GİDERİ = ÜRÜN AÇ (gerçekten açılıp kullanılan) × o gün geçerli son alış fiyatı.

    · Kaynak: operasyon_defter URUN_AC + URUN_KULLANIMA_AL; '[BİTTİ]' satırları HARİÇ (aynı ürün iki kez sayılmasın).
    · Adet AÇILIŞ biriminde; urun_alis_fiyat.birim_maliyet_tl zaten açılış birimi başına (KDV hariç) → çevirme yok.
    · Fiyat zinciri: ürün kimliği → depo kalem kodu → katalog; hiçbiri yoksa UYDURULMAZ (fiyatı eksik).
    · Gün kesin mi: o gün tamamlanmış KAPANIS var mı (yoksa gün içi ürün aç sürebilir)."""
    satir = []
    try:
        with savepoint(cur, "sp_ey_tuketim"):
            cur.execute("""SELECT sube_id, tarih, aciklama FROM operasyon_defter
                            WHERE etiket IN ('URUN_AC','URUN_KULLANIMA_AL') AND tarih BETWEEN %s AND %s
                              AND NOT (etiket='URUN_AC' AND aciklama LIKE '%%[BİTTİ]%%')""", (bas, son))
            ham = cur.fetchall() or []
            top = {}
            for r in ham:
                r = dict(r)
                for uid, ad, adet in _urun_ac_parcala(r["aciklama"]):
                    if not uid:
                        continue
                    k = (str(r["sube_id"]), r["tarih"], uid)
                    if k in top:
                        top[k][1] += adet
                    else:
                        top[k] = [ad, adet]
            if not top:
                return satir
            idler = sorted({k[2] for k in top})
            cur.execute("""SELECT id::text AS id, ad, depo_stok_kalem_kodu, birim_fiyat_tl FROM siparis_urun
                            WHERE id::text = ANY(%s)""", (idler,))
            urun = {dict(r)["id"]: dict(r) for r in cur.fetchall() or []}
            kodlar = set(idler) | {u["depo_stok_kalem_kodu"] for u in urun.values() if u.get("depo_stok_kalem_kodu")}
            cur.execute("""SELECT kalem_kodu, gecerli_baslangic, birim_maliyet_tl FROM urun_alis_fiyat
                            WHERE kalem_kodu = ANY(%s) AND birim_maliyet_tl > 0
                            ORDER BY kalem_kodu, gecerli_baslangic DESC, created_at DESC""", (list(kodlar),))
            fiyat = {}
            for r in cur.fetchall() or []:
                r = dict(r)
                fiyat.setdefault(r["kalem_kodu"], []).append((r["gecerli_baslangic"], r["birim_maliyet_tl"]))
            cur.execute("SELECT kalem_kodu, kdv_oran FROM kalem_kdv_oran WHERE kalem_kodu = ANY(%s)", (list(kodlar),))
            kdv = {dict(r)["kalem_kodu"]: dict(r)["kdv_oran"] for r in cur.fetchall() or []}
            cur.execute("""SELECT DISTINCT sube_id::text AS s, tarih FROM sube_operasyon_event
                            WHERE tip='KAPANIS' AND durum='tamamlandi' AND tarih BETWEEN %s AND %s""", (bas, son))
            kesin = {(dict(r)["s"], dict(r)["tarih"]) for r in cur.fetchall() or []}
    except Exception as e:  # noqa: BLE001
        log.warning("evvel-yeni gider: ürün aç okunamadı: %s", str(e)[:200])
        return satir

    def _bul(kod, gun):
        for bg, b in fiyat.get(kod) or []:
            if bg <= gun:
                return b, bg
        return None, None

    for (sid, gun, uid), (ad, adet) in top.items():
        u = urun.get(uid) or {}
        birim, ft, fk, kod = None, None, None, uid
        for k in (uid, u.get("depo_stok_kalem_kodu")):
            if k:
                birim, ft = _bul(k, gun)
                if birim is not None:
                    fk, kod = "alış fiyatı", k
                    break
        if birim is None and u.get("birim_fiyat_tl"):
            birim, fk = u["birim_fiyat_tl"], "katalog"
        satir.append({"sube_id": sid, "gun": gun, "kalem_kodu": uid, "ad": u.get("ad") or ad or uid, "adet": adet,
                      "birim": birim, "fk": fk, "fiyat_tarihi": ft, "kdv": kdv.get(kod, kdv.get(uid)),
                      "kaynak": "ürün aç", "gun_kesin": (sid, gun) in kesin})
    return satir


# ─────────────── YENİ DÖNEM (1 Kasım — panel_baslangic) OKUYUCULARI: Evvel Yeni defterleri ───────────────
# Kaynak TEK: Depo hareket defteri (yeni evren, ey_urun kimliği) × fiyat_bilgi (o gün geçerli; KDV DAHİL kuruş, sayım birimi →
# KDV bir daha EKLENMEZ). Gün kesin = yeni panelin kapanış olayı. Depo / Toptancı modülü kapalıysa (tak-çıkar) mal satırı boş + uyarı.
def _yeni_fiyatci(cur):
    from evvel_yeni_toptanci_api import fiyat_bilgi
    onbellek = {}

    def f(uid, gun):
        k = (uid, gun)
        if k not in onbellek:
            onbellek[k] = fiyat_bilgi(cur, uid, gun)
        return onbellek[k]
    return f


def _modul_acik(kod: str) -> bool:
    from evvel_yeni_moduller import acik as _acik
    return _acik(kod)


def _yeni_kesin_gunler(cur, bas: date, son: date) -> set:
    """(şube, gün) — yeni panelin kapanış olayı yazılmış günler (iptal edilmemiş)."""
    try:
        from evvel_yeni_olay import panel_olaylari   # F#12
        return {(str(o["sube_id"]), o["is_gunu"]) for o in panel_olaylari(cur, bas=bas, son=son, turler={"kapanis"})}
    except Exception:  # noqa: BLE001
        log.warning("evvel-yeni gider: kapanış olayları okunamadı", exc_info=True)
        return set()


def _yeni_hareketler(cur, bas: date, son: date, turler: tuple, **suzgec) -> list:
    """Depo defteri (yeni evren) — Depo'nun PUBLIC kapısından (F#36: önce ey_stok_hareket'e kendi SQL'iyle uzanıyordu)."""
    from evvel_yeni_depo_api import hareketler
    return hareketler(cur, turler=turler, bas=bas, son=son, **suzgec)


def _depo_sayim_farki(cur, bas: date, son: date) -> dict:
    """BİLGİ (gidere GİRMEZ — sahip T3-19): depo sayımında kayıp / fazla yazılan malın fiyatla net tutarı {şube: kuruş, + = kayıp} + yolda kayıp.
    Merkez depo kaybı Tema'nın satışından doğmaz → şubeye yüklenmez, ekranda ayrı söylenir (Fable + Codex 22 Ara)."""
    if not _modul_acik("depo"):
        return {}
    fiyat, out = _yeni_fiyatci(cur), {}
    for h in _yeni_hareketler(cur, bas, son, ("sayim",)):
        k, d = str(h["kaynak"]), str(h["hedef"])
        yon = (1, k) if k.startswith("depo:") and d == "dışarı:sayim" else (-1, d) if k == "dışarı:sayim" and d.startswith("depo:") else None
        f = fiyat(h["urun_id"], h["is_gunu"]) if yon else None
        if f:
            sid = yon[1].split(":", 1)[1]
            out[sid] = out.get(sid, 0) + yon[0] * int(h["adet"]) * int(f["kurus"])
    return out


def _dagit(tutar: int, agirlik: dict) -> dict:
    """Tutarı ağırlıkla böl; kuruş artığı en büyük paya (toplam birebir). Ağırlık yoksa {}."""
    A = {k: Decimal(str(v)) for k, v in agirlik.items() if v and v > 0}
    top = sum(A.values())
    if not tutar or not top:
        return {}
    p = {k: int(Decimal(tutar) * v / top) for k, v in A.items()}
    p[max(p, key=lambda k: (A[k], k))] += tutar - sum(p.values())
    return p


def _tuketim_satirlari_yeni(cur, bas: date, son: date) -> list:
    """ŞUBE MAL GİDERİ (yeni dönem) = 'dışarı:tuketim'e giden hareketler: Ürün Aç ('ac' — açılınca biten ürün, depodan) +
    bar sayım farkı ('tuketim' — tezgahta sayılan bardak/süt/su; açılış + bara açılan − kapanış). Bardak kolisi açılınca depo→bar
    TAŞINIR (gider değil) → aynı ürün iki kez gider olmaz (sahip 2026-10-19: yalnız tezgah sayılır)."""
    if not _modul_acik("depo"):
        return []
    fiyat = _yeni_fiyatci(cur)
    kesin = _yeni_kesin_gunler(cur, bas, son)
    top = {}
    for h in _yeni_hareketler(cur, bas, son, ("ac", "tuketim"), hedefler=["dışarı:tuketim"], kaynak_onek=["depo:", "bar:"]):
        sid = h["kaynak"].split(":", 1)[1]
        k = (sid, h["is_gunu"], h["urun_id"], "gununde" if (h.get("kaynak_ref") or "").endswith(":gununde") else h["tur"])
        top.setdefault(k, [h["urun_ad"], 0])[1] += int(h["adet"])
    # Sahip (20 Eki, T3-19 kararı): FIRE / İKRAM / PERSONEL kullanımı ayrı gider satırı (sayım/panel hatası 'dışarı:sayim' gidere GİRMEZ).
    # Tezgahta sayılan ürünün firesi: 20 Eki'den önce DEPODAN düşüyordu → bar sayım farkının İÇİNDEydi, ayrıca yazılmaz. Sahip kararıyla
    # (D-4) artık BARDAN düşer → bar bakiyesi önceden azalır, sayım farkı fireyi içermez → fire AYRI satır yazılır (Codex P1: yoksa kaybolur).
    from evvel_yeni_depo_api import FIRE_GIDER_ETIKET as etiket   # TEK yer Depo'da (iade ayrı satır — sahip 20 Eki)
    fire = _yeni_hareketler(cur, bas, son, ("fire",), hedefler=list(etiket), kaynak_onek=["depo:", "bar:"])
    if fire:
        from evvel_yeni_urun_api import urun_bilgi
        bil = urun_bilgi(cur, sorted({str(h["urun_id"]) for h in fire}))
        for h in fire:
            if h["kaynak"].startswith("depo:") and __import__("evvel_yeni_urun_api").tezgahta_sayilir(bil.get(str(h["urun_id"])) or {}):
                continue   # eski (depodan düşen) tezgah firesi — sayım farkında zaten var
            k = (h["kaynak"].split(":", 1)[1], h["is_gunu"], h["urun_id"], etiket[h["hedef"]])
            top.setdefault(k, [h["urun_ad"], 0])[1] += int(h["adet"])
    satir = []
    from evvel_yeni_urun_api import urun_bilgi as _ub   # KDV oranı Ürün'ün kapısından (marj katmanı: malın KDV'si ayrılır)
    kdvler = {k: v.get("kdv_oran") for k, v in (_ub(cur, sorted({str(u) for (_s, _g, u, _t) in top})) or {}).items()} if top else {}
    for (sid, gun, uid, tur), (ad, adet) in top.items():
        f = fiyat(uid, gun)
        satir.append({"sube_id": sid, "gun": gun, "kalem_kodu": uid, "ad": ad or uid, "adet": adet, "kdv": kdvler.get(str(uid)),
                      "birim_kurus": f["kurus"] if f else None, "fk": f["kaynak"] if f else None, "fiyat_tarihi": f.get("tarih") if f else None,
                      "kaynak": {"ac": "ürün aç", "gununde": "gününde tüketilir (pasta — girişte)",
                                 **{v: v for v in etiket.values()}}.get(tur, "günlük sayım (kullanılan)"),   # fire etiketleri TEK yer (Depo)
                      "gun_kesin": (sid, gun) in kesin})
    return satir


def _mal_satirlari_yeni(cur, bas: date, son: date, depo: str) -> list:
    """DEPODAN SEVK BEDELİ (yeni dönem, gidere EKLENMEZ): şubenin KABUL ettiği sevkler (yolda → depo:şube) + toptancıdan doğrudan
    şubeye giriş (dışarı:toptanci → depo:şube, depo hariç) × o gün geçerli fiyat."""
    if not _modul_acik("depo"):
        return []
    fiyat = _yeni_fiyatci(cur)
    satir = []
    # Codex: teslimi iptal edilip stoğu sayımla kalan giriş sevk bedelinde sayılmasın (modül kapalı da olsa) — Toptancı'nın kapısı (F#36)
    from evvel_yeni_toptanci_api import iptal_teslim_refleri
    iptal_teslim = iptal_teslim_refleri(cur, bas, son)
    for h in _yeni_hareketler(cur, bas, son, ("kabul", "giris"), hedef_onek=["depo:"]):
        if h.get("bag") in iptal_teslim:
            continue
        sid = h["hedef"].split(":", 1)[1]
        if h["tur"] == "kabul" and h["kaynak"] != "yolda":
            continue
        if h["tur"] == "giris" and (h["kaynak"] != "dışarı:toptanci" or sid == depo):
            continue
        f = fiyat(h["urun_id"], h["is_gunu"])
        satir.append({"sube_id": sid, "gun": h["is_gunu"], "kalem_kodu": h["urun_id"], "ad": h["urun_ad"] or h["urun_id"], "adet": int(h["adet"]),
                      "birim_kurus": f["kurus"] if f else None, "fk": f["kaynak"] if f else None, "fiyat_tarihi": f.get("tarih") if f else None,
                      "kaynak": "depodan sevk" if h["tur"] == "kabul" else "toptancıdan doğrudan"})
    return satir


@router.get("/ozet")
def gider_ozet(ay: Optional[str] = None, evren: Optional[str] = None):
    return gider_hesapla(ay, evren)


def gider_hesapla(ay: Optional[str] = None, evren: Optional[str] = None, kesim: Optional[date] = None) -> dict:
    """PUBLIC (Şube kazancı): kesim verilirse mal · komisyon · dükkân · personel yalnız o GÜNE kadar (gelirle aynı gün — adım 183).
    Şube şube kendi işletme gideri: mal (sevk × güncel fiyat, KDV dahil) · dükkân küçük
    giderleri · POS/online komisyonu. Patron şahsi çekişler AYRI (gider değil)."""
    _hazirla()
    a_, ay_bas, ay_son, bugun = _ay_sinirlari(ay)
    if kesim and kesim < min(ay_son, bugun):
        gun_son = kesim
    else:
        gun_son = min(ay_son, bugun)
        kesim = None
    bas_i, son_i = ay_bas.isoformat(), (gun_son if kesim else ay_son).isoformat()
    okunamadi = []   # adım 183 (Codex P1): okunamayan kaynak "0 gider" sanılmasın — Kazanç kırmızı uyarır
    # 1 Kasım kesimi (Fable L4b A, 27 Eki): yalnız ESKİ tablolardan gelen mal / sevk ham satırları dondurulur (eski_mal:<ay>);
    # ödeme formu · kira tahakkuku · personel · dükkân giderleri · sınıflandırma HER ZAMAN canlı — Ekim'e ait sonradan girilen gider kaybolmaz
    ar = None
    with db() as (conn, cur):
        _sinif_tablosu(cur)
        cep_list, C, kayit, _ = _yukle(cur, tum_donemler=True)
        oranlar = _oranlar(cur)
        if not oranlar:
            okunamadi.append("POS / online oranı")
        from evvel_yeni_tanim_api import gunun_orani, sube_oran_gecmisi
        oran_gec = sube_oran_gecmisi(cur)
        from evvel_yeni_tanim_api import subeler as _sb_hepsi
        pasif_sube = {str(x["id"]) for x in _sb_hepsi(cur, hepsi=True) if not x["aktif"]}   # F3.13: Kasam B13 kuralı
        from evvel_yeni_cekirdek import yeni_donem
        # A2/B4: kaynak BAKILAN ayın son (görülen) gününe göre — 1 Kasım'dan sonra Ekim gideri boş görünmesin
        yeni = (evren == "yeni") if evren in ("yeni", "eski") else yeni_donem(cur, min(ay_son, bugun))
        if yeni:   # Evvel Yeni defterleri (tek kaynak); eski okuyucular (köprü) yalnız geçişte — kesimde silinir
            from evvel_yeni_tanim_api import depo_sube_id
            depo = depo_sube_id(cur) or "sube-tema"
            mal = _tuketim_satirlari_yeni(cur, ay_bas, gun_son)
            sevk = _mal_satirlari_yeni(cur, ay_bas, gun_son, depo)
            sayim_farki = _depo_sayim_farki(cur, ay_bas, gun_son)
            depo_kapali = not _modul_acik("depo")
        else:
            from evvel_yeni_cekirdek import arsiv_oku
            ar = None if evren == "eski" else arsiv_oku(cur, "gider", f"eski_mal:{a_}")
            if ar is not None:   # Ekim mal / sevk dondurulmuş ham satırlardan (eski tablo okunmaz)
                depo = ar.get("depo")
                mal = [{**r, "gun": date.fromisoformat(str(r["gun"])[:10])} for r in ar.get("mal") or []]
                sevk = [{**r, "gun": date.fromisoformat(str(r["gun"])[:10])} for r in ar.get("sevk") or []]
            else:
                depo = _depo_id(cur)
                mal = _tuketim_satirlari(cur, ay_bas, min(ay_son, bugun))
                sevk = _mal_satirlari(cur, ay_bas, min(ay_son, bugun), depo)
            depo_kapali, sayim_farki = False, {}
            # 🧪 pilot şube (sahip 28 Eki "hiçbir eksik kalmasın" · Fable Faz B notu): pilot gününden itibaren mal / sevk YENİ defterden
            from evvel_yeni_cekirdek import pilot_baslangiclari
            pilot = {s: g for s, g in pilot_baslangiclari(cur).items() if ay_bas <= g <= min(ay_son, bugun)}
            if pilot:
                from evvel_yeni_tanim_api import depo_sube_id
                _pl = lambda r: str(r["sube_id"]) in pilot and r["gun"] >= pilot[str(r["sube_id"])]   # noqa: E731
                try:   # Fable L6: yeni defter okunamazsa ekran yine açılsın (eski satırlar kalır), bar _pilot_ekle ile aynı
                    with savepoint(cur, "sp_ey_pilot"):
                        y_mal = [r for r in _tuketim_satirlari_yeni(cur, ay_bas, min(ay_son, bugun)) if _pl(r)]
                        y_sevk = [r for r in _mal_satirlari_yeni(cur, ay_bas, min(ay_son, bugun), depo_sube_id(cur) or "sube-tema") if _pl(r)]
                    mal = [r for r in mal if not _pl(r)] + y_mal
                    sevk = [r for r in sevk if not _pl(r)] + y_sevk
                except Exception:  # noqa: BLE001
                    log.warning("gider: pilot günleri birleştirilemedi", exc_info=True)
        cur.execute("SELECT kaynak_ref, tur, kimin, nitelik FROM ey_gider_sinif")
        sinif = {dict(r)["kaynak_ref"]: dict(r) for r in cur.fetchall() or []}
    subeler = {c["sube_id"]: c for c in cep_list if c["tur"] == "sube"}
    sube_cep = {sid: "sube:" + sid for sid in subeler}
    S = {sid: {**{k: 0 for k in KALEMLER}, "satirlar": [], "fiyat_eksik": 0, "katalog": 0, "kesin_degil": set(),
               "sevk": 0, "sevk_eksik": 0, "sevk_satir": [], "mal_kdv": 0, "kdv_varsayilan": 0, "tek": 0, "fatura_kdvsiz": 0, "fatura_tek": 0} for sid in subeler}
    ORTAK = {"toplam": 0, "tek": 0, "satirlar": []}
    DISI = {"toplam": 0, "satirlar": []}   # işletme gideri değil (nitelik 'disi')

    def nitelik(ref, tip):
        n = (sinif.get(ref) or {}).get("nitelik")
        return (n, True) if n in NITELIKLER else (("tek" if tip in _TEK_VARSAYILAN else "olagan"), False)
    disarida = 0
    # 1) MAL
    for r in mal:
        sid = str(r["sube_id"])
        if sid not in S:
            disarida += 1
            continue
        adet = Decimal(str(r["adet"] or 0))
        if not r.get("gun_kesin", True):
            S[sid]["kesin_degil"].add(r["gun"].isoformat())
        if (r.get("birim_kurus") if "birim_kurus" in r else r["birim"]) is None:
            S[sid]["fiyat_eksik"] += 1
            S[sid]["satirlar"].append({"gun": r["gun"].isoformat(), "tur": "mal", "aciklama": f"{r['ad']} · {r['kaynak']}", "adet": float(adet),
                                       "birim": None, "tutar": 0, "not": "FİYATI EKSİK"})
            continue
        if "birim_kurus" in r:   # yeni dönem: fiyat_bilgi KDV DAHİL kuruş, sayım birimi — KDV EKLENMEZ (Fable: çift KDV yok)
            t = int(r["birim_kurus"]) * int(adet)
            birim_kdvli = Decimal(int(r["birim_kurus"])) / 100
            not_ = f"{r['fk']} fiyatı" + (f" ({r['fiyat_tarihi']})" if r.get("fiyat_tarihi") else "") + " · KDV dahil"
        else:
            kdv = Decimal(str(r["kdv"])) if r["kdv"] is not None else VARSAYILAN_KDV   # adım 183 (Fable): %0'lı kalem %10 sayılıyordu
            birim_kdvli = Decimal(str(r["birim"])) * (1 + kdv)
            t = _kurus((adet * birim_kdvli).quantize(Decimal("0.01")))
            not_ = f"{r['fk']}" + (f" ({r['fiyat_tarihi']})" if r.get("fiyat_tarihi") else "") + f" · KDV %{int(kdv * 100)} dahil"
        S[sid]["mal"] += t
        # MARJ KATMANI (Fable + Codex 2 Kas): malın içindeki KDV — oran yoksa %10 varsayılır ve sayılır (ekranda "varsayılan" notu)
        if "birim_kurus" in r:
            kd = Decimal(str(r["kdv"])) if r.get("kdv") is not None else VARSAYILAN_KDV
        else:
            kd = kdv   # eski dönem: maliyete eklenen oranın AYNISI ayrılır (Fable L6: %0 kalemde iki hesap ayrışmasın)
        S[sid]["kdv_varsayilan"] += r.get("kdv") is None
        S[sid]["mal_kdv"] += int(Decimal(t) * kd / (1 + kd))
        S[sid]["katalog"] += r["fk"] == "katalog"
        S[sid]["satirlar"].append({"gun": r["gun"].isoformat(), "tur": "mal", "aciklama": f"{r['ad']} · {r['kaynak']}",
                                   "adet": float(adet), "birim": float(birim_kdvli.quantize(Decimal('0.01'))), "tutar": _tl_sayi(t),
                                   "not": not_})
    # 1b) DEPODAN SEVK BEDELİ — AYRI hesap, gidere EKLENMEZ (sevk = stok; tüketim = gider)
    for r in sevk:
        sid = str(r["sube_id"])
        if sid not in S:
            continue
        adet = Decimal(str(r["adet"] or 0))
        if (r.get("birim_kurus") if "birim_kurus" in r else r["birim"]) is None:
            S[sid]["sevk_eksik"] += 1
            S[sid]["sevk_satir"].append({"gun": r["gun"].isoformat(), "aciklama": f"{r['ad']} · {r['kaynak']}", "adet": float(adet), "birim": None, "tutar": 0})
            continue
        if "birim_kurus" in r:   # yeni dönem: KDV dahil kuruş
            birim_kdvli = Decimal(int(r["birim_kurus"])) / 100
            t = int(r["birim_kurus"]) * int(adet)
        else:
            birim_kdvli = Decimal(str(r["birim"])) * (1 + Decimal(str(r["kdv"] or VARSAYILAN_KDV)))
            t = _kurus((adet * birim_kdvli).quantize(Decimal("0.01")))
        S[sid]["sevk"] += t
        S[sid]["sevk_satir"].append({"gun": r["gun"].isoformat(), "aciklama": f"{r['ad']} · {r['kaynak']}", "adet": float(adet),
                                     "birim": float(birim_kdvli.quantize(Decimal('0.01'))), "tutar": _tl_sayi(t)})
    # 1c) ÖDEME FORMUNDAN GİDERLER — ait olduğu ay; şubeye ya da Ortak'a
    sgk_havuz, sgk_kayit = 0, []
    for h in kayit:
        v = h["veri"]
        if h["tur"] != "odeme" or v.get("kaynak") != "odeme_formu":
            continue
        tip = (v.get("konu") or {}).get("tip") or "diger"
        if (not v.get("gider") and tip != "sgk") or (v.get("ait_ay") or h["is_gunu"][:7]) != a_:
            continue   # SGK eski kayıtta gider:False saklı — konu tipinden karar (Fable L4b, göç yok)
        if tip == "sgk":   # işveren primi → SGK havuzu (aşağıda kadro normuyla); kayıttaki şube / Ortak yalnız bilgi
            sgk_havuz += int(v.get("toplam", h["tutar"]))
            sgk_kayit.append({"gun": h["is_gunu"], "tur": "sgk", "aciklama": v.get("aciklama"), "adet": None, "birim": None,
                              "tutar": _tl_sayi(int(v.get("toplam", h["tutar"]))), "not": "ödeme: " + " + ".join(sorted(set(v.get("yontemler") or [])))})
            continue
        if tip in ("personel", "kira"):
            continue   # personel hak edişten, kira TAHAKKUKTAN yazılır (aşağıda) — ödeme yalnız kasayı etkiler
        tip = tip if tip in TURLER else "diger"
        t = int(v.get("toplam", h["tutar"]))
        satir = {"gun": h["is_gunu"], "tur": tip, "aciklama": v.get("aciklama"), "adet": None, "birim": None, "tutar": _tl_sayi(t),
                 "not": "ödeme: " + " + ".join(sorted(set(v.get("yontemler") or [])))}
        sid = v.get("kimin_kod")
        ref = h.get("kaynak_ref") or h["id"]
        nt, elle_ = nitelik(ref, tip)
        satir.update(kaynak_ref=ref, nitelik=nt, nitelik_elle=elle_)
        if nt == "disi":
            DISI["toplam"] += t
            DISI["satirlar"].append({**satir, "sube": subeler[sid]["kisa"] if sid in S else "Ortak"})
            continue
        if sid in S:
            S[sid][tip] += t
            S[sid]["tek"] += t if nt == "tek" else 0
            S[sid]["fatura_tek"] += t if nt == "tek" and tip == "fatura" else 0
            if tip == "fatura" and (v.get("konu") or {}).get("fatura_turu") == "POS cihaz ücreti":
                S[sid]["fatura_kdvsiz"] += t   # banka kesintisi — KDV'si ayrılmaz (Fable)
            S[sid]["satirlar"].append(satir)
        else:
            ORTAK["toplam"] += t
            ORTAK["tek"] += t if nt == "tek" else 0
            ORTAK["satirlar"].append(satir)
    # 1c') KİRA — TAHAKKUK (sahip 2026-10-17): o ayın tanımlı kirası, ödenmiş olsun olmasın; "mülk bizim" şubede yok
    try:
        with db() as (_c3, cur3):
            from evvel_yeni_kira_api import kira_tahakkuk
            kt = kira_tahakkuk(cur3, a_)
    except Exception as e:  # noqa: BLE001
        log.warning("evvel-yeni gider: kira tahakkuku okunamadı: %s", str(e)[:200])
        okunamadi.append("kira")
        kt = {}
    for sid in S:
        k_ = kt.get(sid)
        S[sid]["kira_durum"] = "yok" if k_ == "yok" else ("tanimsiz" if k_ is None else "var")
        if isinstance(k_, int) and k_ > 0:
            S[sid]["kira"] += k_
            S[sid]["satirlar"].append({"gun": a_ + "-01", "tur": "kira", "aciklama": "Kira (ayın tahakkuku — ödeme durumu Kira takviminde)",
                                       "adet": None, "birim": None, "tutar": _tl_sayi(k_), "not": "tahakkuk"})
    # 1d) PERSONEL — Maaşlar'ın HAK EDİŞİ (sahip + Codex: gider bir kez, çalışma ayına; avans/ödeme gider değil)
    try:
        with db() as (_c2, cur2):
            from evvel_yeni_maas_api import calisilan_subeler, personel_giderleri
            pg = personel_giderleri(cur2, a_, kesim=kesim)
            cs = {}
            try:   # dağıtım anahtarı okunamazsa gider yine yazılır (kadro yedeği) — toplam değişmez
                with savepoint(cur2, "sp_ey_gider_yer"):
                    cs = calisilan_subeler(cur2, ay_bas, gun_son)
            except Exception:  # noqa: BLE001
                log.warning("evvel-yeni gider: çalışılan şube okunamadı", exc_info=True)
                cs = None
    except Exception as e:  # noqa: BLE001
        log.warning("evvel-yeni gider: maaş hak edişi okunamadı: %s", str(e)[:200])
        okunamadi.append("personel hak edişi")
        pg, cs = [], None
    # KADRO YEDEĞİ (QR / plan izi olmayan kişi ve 1 Kasım öncesi): şube O AY açıktıysa payı var. adım 183 (Fable + Codex P1): bugünkü
    # 'aktif' bayrağı geçmiş aya uygulanıyordu → Alsancak kapanınca Ekim / Kasım payı öbür şubelere kayıyordu. Pasif şube: o ayki son
    # kapanış gününe kadar gün oranında.
    son_kap = {}
    for h in kayit:
        if h["tur"] == "kapanis" and bas_i <= h["is_gunu"] <= son_i:
            _s = (C.get(h["cep"]) or {}).get("sube_id")
            son_kap[_s] = max(son_kap.get(_s, ""), h["is_gunu"])
    norm = {}
    for sid in S:
        n = Decimal(str(PERSONEL_NORM.get(sid, 0)))
        if sid in pasif_sube:
            n = n * ((date.fromisoformat(son_kap[sid]) - ay_bas).days + 1) / ((gun_son - ay_bas).days + 1) if son_kap.get(sid) else Decimal(0)
        if n:
            norm[sid] = n
    havuz, havuz_kisi, per, qr_kisi, yedek_kisi = 0, [], {}, 0, 0
    for x in pg:
        satir = {"gun": a_ + "-01", "tur": "personel", "aciklama": x["ad"] + (" · tahmini (ay onaylanmadı)" if x["tahmini"] else ""),
                 "adet": None, "birim": None, "tutar": _tl_sayi(x["tutar"]), "not": "hak ediş" + (" · eski sistem" if x["kaynak"] == "eski_sistem" else "")}
        if x["sube_id"] in S:   # şube personeli: KENDİ hak edişi çalıştığı şubelere (kart şubesi vergisel — anahtar değil)
            yer = {s_: g_ for s_, g_ in ((cs or {}).get(x["pid"]) or {}).get("saat" if x.get("yari") else "gun", {}).items() if s_ in S}
            pay = _dagit(x["tutar"], yer or norm)
            if not pay:   # norm da yok (yeni şube) → ORTAK'a, sessizce kaybolmasın
                ORTAK["toplam"] += x["tutar"]
                ORTAK["satirlar"].append(satir)
                continue
            qr_kisi, yedek_kisi = qr_kisi + bool(yer), yedek_kisi + (not yer)
            for s_, t_ in pay.items():
                per[s_] = per.get(s_, 0) + t_
            havuz += x["tutar"]
            havuz_kisi.append({**satir, "dagilim": {subeler[s_]["kisa"]: _tl_sayi(t_) for s_, t_ in pay.items()}, "dagilim_kaynak": "çalıştığı günler" if yer else "kadro yedeği"})
        else:
            ORTAK["toplam"] += x["tutar"]
            ORTAK["satirlar"].append(satir)
    for sid, t in per.items():
        S[sid]["personel"] += t
        S[sid]["satirlar"].append({"gun": a_ + "-01", "tur": "personel", "adet": None, "birim": None, "tutar": _tl_sayi(t),
                                   "aciklama": f"Şube personeli payı (toplam {_tl_sayi(havuz)} ₺)",
                                   "not": f"{qr_kisi} kişi çalıştığı günlere göre" + (f" · {yedek_kisi} kişi kadro yedeğiyle" if yedek_kisi else "")
                                          + " — kart şubesi anahtar değil"})
    anahtar = per or norm   # SGK maaşla AYNI anahtar
    # 1d') SGK İŞVEREN PRİMİ — maaşla AYNI anahtar (Fable L4b): SGK şirket / kart şubesi bazında ödenir (Zafer Ltd'nin primi Köyceğiz'de
    # çalışanı da kapsar) → toplam, kadro normuyla şubelere; Ortak seçilen SGK da havuza. Ödeme modülü kapalıysa kayıt yok → 0 (Kazanç uyarır)
    sp = _dagit(sgk_havuz, anahtar)
    if sp:
        for sid, t in sp.items():
            S[sid]["sgk"] += t
            S[sid]["satirlar"].append({"gun": a_ + "-01", "tur": "sgk", "adet": None, "birim": None, "tutar": _tl_sayi(t),
                                       "aciklama": f"Şube SGK payı (toplam {_tl_sayi(sgk_havuz)} ₺)",
                                       "not": "personel gideriyle aynı oranda — SGK'nın ödendiği şirket vergisel, dağıtım anahtarı değil"})
    elif sgk_havuz:
        ORTAK["toplam"] += sgk_havuz
        ORTAK["satirlar"] += sgk_kayit
    # 2) DÜKKÂN KÜÇÜK GİDERLERİ (Kasa'daki 'dukkan_gideri' ödemeleri) + patron şahsi ayrımı
    cekisler = []
    from evvel_yeni_kasa_api import dukkan_giderleri   # Kasa'nın tek okuyucusu (Kaçırılan #1 — süzgeç iki yerdeydi)
    for g in dukkan_giderleri(cur, bas_i, son_i, kayit=kayit, C=C):
        sid = g["sube_id"]
        ref = g["ref"] or g["id"]
        sn = sinif.get(ref)
        satir = {"gun": g["tarih"], "tur": "dukkan", "aciklama": g["aciklama"], "adet": None, "birim": None,
                 "tutar": g["tutar"], "kaynak_ref": ref,
                 "oneri_cekis": any(k in (g["aciklama"] or "").lower() for k in ("sigara",))}
        if sn and sn["tur"] == "cekis":
            cekisler.append({**satir, "kim": sn.get("kimin") or "Patron", "sube": subeler.get(sid, {}).get("kisa")})
            continue
        nt, elle_ = nitelik(ref, "dukkan")
        satir.update(nitelik=nt, nitelik_elle=elle_)
        if nt == "disi":
            DISI["toplam"] += g["kr"]
            DISI["satirlar"].append({**satir, "sube": subeler.get(sid, {}).get("kisa")})
            continue
        if sid in S:
            S[sid]["dukkan"] += g["kr"]
            S[sid]["tek"] += g["kr"] if nt == "tek" else 0
            S[sid]["satirlar"].append(satir)
    # 2b) KASA AÇIĞI (adım 183 · Fable): dükkân nakdinde "elden harcanmış" / "kayıp" diye kapatılan fark gerçek giderdir — hiçbir gidere girmiyordu
    for h in kayit:
        v = h["veri"]
        if h["tur"] != "cozum" or v.get("sebep") not in ("harcandi", "kayip") or not (bas_i <= h["is_gunu"] <= son_i) or int(v.get("f") or 0) <= 0:
            continue
        sid = str(v.get("cep") or "").replace("sube:", "", 1)
        if (sinif.get(h["id"]) or {}).get("tur") == "cekis":   # merkez bu açığı patrona ayırdıysa şube gideri değil
            cekisler.append({"gun": h["is_gunu"], "tur": "dukkan", "aciklama": "Kasa açığı", "tutar": _tl_sayi(int(v["f"])), "kaynak_ref": h["id"],
                             "kim": sinif[h["id"]].get("kimin") or "Patron", "sube": subeler.get(sid, {}).get("kisa")})
            continue
        if sid in S:
            t = int(v["f"])
            S[sid]["dukkan"] += t
            S[sid]["tek"] += t
            S[sid]["satirlar"].append({"gun": h["is_gunu"], "tur": "dukkan", "adet": None, "birim": None, "tutar": _tl_sayi(t), "nitelik": "tek", "nitelik_elle": True,
                                       "kaynak_ref": h["id"], "aciklama": "Kasa açığı · " + ("elden harcanmış" if v["sebep"] == "harcandi" else "kayıp")
                                       + (f" — {v['not'][:60]}" if v.get("not") else ""), "not": "kasa farkı böyle kapatıldı"})
    # 3) KOMİSYON (kapanıştaki POS/online × şube oranı — tahmini; gerçek kesinti belgesi gelince değişir)
    for h in kayit:
        if h["tur"] != "kapanis" or not (bas_i <= h["is_gunu"] <= son_i):
            continue
        sid = (C.get(h["cep"]) or {}).get("sube_id")
        if sid not in S:
            continue
        _, pos, onl, _ = _kapanis_kanallari(h)
        po, oo = oranlar.get(str(sid)) or (0, 0)
        po, oo = gunun_orani(oran_gec, sid, "pos", h["is_gunu"], po), gunun_orani(oran_gec, sid, "online", h["is_gunu"], oo)
        from evvel_yeni_kasa_api import komisyon   # TEK komisyon kuralı — günlük, kanal kanal (T1-12)
        k = komisyon(pos, po) + komisyon(onl, oo)
        if k:
            S[sid]["komisyon"] += k
            S[sid]["satirlar"].append({"gun": h["is_gunu"], "tur": "komisyon", "aciklama": f"POS %{po} · online %{oo} (tahmini)",
                                       "adet": None, "birim": None, "tutar": _tl_sayi(k)})
    # 4) PARA ÇIKIŞI (bilgi — kazanç DEĞİL; sahip "gerçekte şu anda harcanan" · Fable + Codex): bu ay ceplerden fiilen çıkan. Kartla harcama
    # çıkış değildir (kart borcu ödenince sayılır); cepler arası taşıma ve para hareketsiz devir yok.
    from evvel_yeni_odeme_api import KONULAR
    cikis = {}
    for h in kayit:
        v = h["veri"]
        if h["tur"] != "odeme" or not (bas_i <= h["is_gunu"] <= ay_son.isoformat()):
            continue
        t = sum(int(p.get("tutar") or 0) for p in v.get("parcalar") or [])
        if not t and v.get("kaynak") in ("dukkan_gideri", "musteri_iadesi", "sube_avansi"):
            t = int(h["tutar"])
        if t:
            tip = (v.get("konu") or {}).get("tip")
            ad = "Patron" if v.get("kimin_kod") == "patron" and tip not in ("kredi", "kart_borcu") else {
                "dukkan_gideri": "Dükkân kasasından", "musteri_iadesi": "Müşteri iadesi", "sube_avansi": "Personel"}.get(v.get("kaynak")) or KONULAR.get(tip, KONULAR["diger"])["ad"]
            cikis[ad] = cikis.get(ad, 0) + t
    sgk_ay = {}
    for h in kayit:   # SGK ertesi ay ödenir → Kazanç, kaydı henüz olmayan ayı en son kayıtlı ayla TAHMİN eder (ayrı etiketle)
        v = h["veri"]
        if h["tur"] == "odeme" and v.get("kaynak") == "odeme_formu" and (v.get("konu") or {}).get("tip") == "sgk":
            _a = v.get("ait_ay") or h["is_gunu"][:7]
            sgk_ay[_a] = sgk_ay.get(_a, 0) + int(v.get("toplam", h["tutar"]))
    _sa = max((x for x, t in sgk_ay.items() if x < a_ and t > 0), default=None)
    out = []
    for sid, s in S.items():
        top = sum(s[k] for k in KALEMLER)
        if str(sid) in pasif_sube and not top and not s["sevk"] and not s["satirlar"] and not s["sevk_satir"]:
            continue   # F3.13 (sim 26 Eki): PASİF şube bu ay boşsa "0 ₺ gider yok" kartı çıkmaz (Kasam B13 ile aynı; harcaması varsa görünür)
        out.append({"sube_id": sid, "cep": sube_cep[sid], "ad": subeler[sid]["kisa"], "depo_mu": sid == depo,
                    "toplam": _tl_sayi(top), **{k: _tl_sayi(s[k]) for k in KALEMLER},
                    "mal_kdv": _tl_sayi(s["mal_kdv"]), "kdv_varsayilan": s["kdv_varsayilan"],
                    "tek": _tl_sayi(s["tek"]), "fatura_kdvsiz": _tl_sayi(s["fatura_kdvsiz"]), "fatura_tek": _tl_sayi(s["fatura_tek"]), "personel_yedek": yedek_kisi if per.get(sid) and yeni else 0,
                    "depo_sayim_farki": _tl_sayi(sayim_farki.get(sid, 0)), "pasif": str(sid) in pasif_sube, "kapanis_var": sid in son_kap,
                    "fiyat_eksik": s["fiyat_eksik"], "katalog_fiyatli": s["katalog"], "kesin_olmayan_gun": sorted(s["kesin_degil"]),
                    "kira_durum": s.get("kira_durum"),
                    "sevk_bedeli": _tl_sayi(s["sevk"]), "sevk_fiyat_eksik": s["sevk_eksik"],
                    "rafta_fark": _tl_sayi(s["sevk"] - s["mal"]),
                    "sevk_satirlar": sorted(s["sevk_satir"], key=lambda x: x["gun"]),
                    "satirlar": sorted(s["satirlar"], key=lambda x: (x["gun"], x["tur"]))})
    T = {k: sum(_kurus(x[k]) for x in out) for k in KALEMLER}
    sube_top = sum(T.values())
    return {"ay": a_, "ay_basi": bas_i, "ay_sonu": son_i, "ay_bitti": ay_son < bugun, "depo_sube_id": depo,
            "evren": "yeni" if yeni else "eski", "depo_kapali": depo_kapali,
            "turler": TURLER, "toplam": _tl_sayi(sube_top + ORTAK["toplam"]), "sube_toplam": _tl_sayi(sube_top),
            **{k: _tl_sayi(v) for k, v in T.items()},
            "sgk_son": {"ay": _sa, "toplam": _tl_sayi(sgk_ay[_sa])} if _sa else None,
            "para_cikisi": {"toplam": _tl_sayi(sum(cikis.values())), "satirlar": [{"ad": k, "tutar": _tl_sayi(t)} for k, t in sorted(cikis.items(), key=lambda x: -x[1])]},
            "okunamadi": okunamadi, "isletme_disi": {"toplam": _tl_sayi(DISI["toplam"]), "satirlar": sorted(DISI["satirlar"], key=lambda x: x["gun"])},
            "personel_anahtar": {k: float(v) for k, v in anahtar.items()}, "yoklama_yok": cs is None,
            "ortak": {"toplam": _tl_sayi(ORTAK["toplam"]), "tek": _tl_sayi(ORTAK["tek"]), "satirlar": sorted(ORTAK["satirlar"], key=lambda x: x["gun"])},
            "personel_kisiler": {"toplam": _tl_sayi(havuz), "satirlar": havuz_kisi, "norm": {k: float(v) for k, v in norm.items()},
                                 "not": "Herkesin kendi hak edişi, QR / panel / vardiya planına göre çalıştığı şubelere yazılır; izi olmayan kişi kadro yedeğiyle"},
            "sgk_kayitlar": {"toplam": _tl_sayi(sgk_havuz), "satirlar": sgk_kayit,
                             "not": "Ödeme › SGK kayıtları (bilgi) — şubelere personel gideriyle aynı oranda yüklenir"},
            "sevk_bedeli": _tl_sayi(sum(_kurus(x["sevk_bedeli"]) for x in out)),
            "subeler": out, "cekisler": cekisler, "cekis_toplam": _tl_sayi(sum(_kurus(x["tutar"]) for x in cekisler)),
            "fiyat_eksik_toplam": sum(x["fiyat_eksik"] for x in out), "sube_disi_satir": disarida,
            "kapsam_notu": "Mal gideri = tezgahta sayılan ürünlerde (bardak, süt, su…) akşam bar sayımından çıkan kullanım, diğerlerinde ÜRÜN AÇ ile açılan; "
                           "pasta girişte; fire / ikram / personel kullanımı ayrıca — × o günkü son alış fiyatı (KDV dahil). "
                           "Depodan sevk bedeli AYRI gösterilir, gidere eklenmez; fark şubenin rafında bekleyen maldır. "
                           "Kira / fatura / personel / anlık gider: Ödeme formundan, ait olduğu aya."}


class SinifBody(BaseModel):
    kaynak_ref: str
    tur: str          # 'cekis' (patron şahsi) | 'gider' (şube gideri — geri al)
    kimin: Optional[str] = None


# 🩹 ÜRÜN AÇ DÜZELTMESİ (sahip onayıyla) — yeni panelin depo hareketinde yanlış adet (kapak / pipet "100" tane = 1–2 paket).
# 1 Kasım kesimi: eski operasyon_defter bölümü SİLİNDİ (31 Eki koşusu yapıldı; eski tablo artık okunmaz). Her satır KENDİ izini taşır —
# daha önce düzeltilen satır "zaten" sayılır, ikinci koşu hiçbir şey yazmaz. Eşleşme Depo PUBLIC ac_adet_duzelt (şube + gün + ad + YANLIŞ adet).
URUN_AC_DUZELTME_YENI = (   # (şube, gün, ürün adı, bugünkü YANLIŞ adet, doğru adet, iz)
    ("sube-koycegiz", "2026-10-29", "14oz Kapak", 100, 2, "DUZELTME 31.10 sahip onayı"),
    ("sube-koycegiz", "2026-10-30", "8oz Kapak", 100, 2, "DUZELTME 31.10 sahip onayı"),
    ("sube-koycegiz", "2026-10-30", "14oz Kapak", 100, 2, "DUZELTME 31.10 sahip onayı"),
    ("sube-tema", "2026-10-31", "14oz Kapak", 100, 2, "DUZELTME 31.10 sahip onayı"),
    ("sube-tema", "2026-10-31", "Plastik Kapak", 100, 1, "DUZELTME 31.10 sahip onayı"),
    ("sube-zafer", "2026-10-31", "14oz Kapak", 100, 2, "DUZELTME 03.11 sahip onayı"),        # sahip 3 Kas "düzelt" (5.700 → 114 ₺)
    ("sube-koycegiz", "2026-11-02", "Plastik Kapak", 100, 1, "DUZELTME 03.11 sahip onayı"),  # sahip 3 Kas "düzelt" (7.560 → 75,6 ₺)
    # sahip 19 Ara "gerekli bütün düzenlemeleri yap" — Tema 13.12 "100 tane" Eldiven = 1 KUTU (defter 11 → ertesi gün sayım 10; 15.797 → 157,97 ₺)
    ("sube-tema", "2026-12-13", "Eldiven", 100, 1, "DUZELTME 19.12 sahip onayı", "fab7454d-0029-4bda-9750-66636bbb71da"),
)
# Yanlış Ürün Aç eksiye düşürdükten SONRA yapılan sayım farkı (Fable L6 adım 148): düzeltilmezse bakiye çift şişer — canlı izle doğrulandı
URUN_AC_SAYIM_DUZELTME = (   # (konum, gün, ürün adı, bugünkü YANLIŞ fark, doğru fark, iz)
    ("depo:sube-zafer", "2026-11-01", "14oz Kapak", 100, 2, "DUZELTME 03.11 sahip onayı"),   # "defter −100, sayılan 0" → defter −2
    ("depo:sube-tema", "2026-12-14", "Eldiven", 99, 0, "DUZELTME 19.12 sahip onayı", "fab7454d-0029-4bda-9750-66636bbb71da"),   # "defter −89, sayılan 10" (+99) → defter 10, sayılan 10 (fark 0)
)


@router.post("/urun-ac-duzelt")
def urun_ac_duzelt(kuru: bool = True, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Kuru (varsayılan) yalnız gösterir · eşleşmeyen satır varsa HİÇBİR ŞEY yazılmaz · iz hareket açıklamasına + arşive (koşu günüyle)."""
    from evvel_yeni_cekirdek import arsiv_yaz, is_gunu as _bugun
    from evvel_yeni_depo_api import ac_adet_duzelt, sayim_adet_duzelt, konum_kilitle
    _7 = lambda t: tuple(t) + (None,) * (7 - len(t))   # 7. alan: ürün kimliği (adım 180 · Codex 7. tur P1-2 — eski satırlarda yok)
    isler = [(ac_adet_duzelt, "ürün aç", *_7(t)) for t in URUN_AC_DUZELTME_YENI] + \
            [(sayim_adet_duzelt, "sayım farkı", *_7(t)) for t in URUN_AC_SAYIM_DUZELTME]
    with db() as (conn, cur):
        kim = _aktor(cur, x_evvel_oturum)
        # Codex 7. tur P2-1: planlama ile yazma arasında defter değişmesin — ilgili depo konumları ÖNCE kilitlenir (Depo'nun kilit sırası)
        konum_kilitle(cur, *sorted({(y if str(y).startswith("depo:") else f"depo:{y}") for _f, _t, y, *_r in isler}))
        plan, eksik, yapilmis = [], [], []
        for fn, tur, yer, gun, ad, eski, yeni, iz, uid in isler:
            d = fn(cur, yer, gun, ad, eski, yeni, iz, yaz=False, urun_id=uid)
            if d["durum"] == "zaten":
                yapilmis.append(f"{yer} {gun} {ad} ({tur})")
            elif d["durum"] != "bulundu":
                eksik.append(f"{yer} {gun} {ad} {eski} ({tur}): {d['durum']} ({d['sayi']})")
            else:
                plan.append((fn, tur, yer, gun, ad, eski, yeni, iz, uid))
        rapor = [{"yer": p[2], "gun": p[3], "urun": p[4], "tur": p[1], "eski": p[5], "yeni": p[6]} for p in plan]
        if eksik:
            raise HTTPException(409, "Eşleşme tutmadı — hiçbir şey yazılmadı: " + " · ".join(eksik))
        if kuru or not plan:
            return {"ok": True, "kuru": kuru, "duzeltilecek": rapor, "zaten_duzeltilmis": yapilmis}
        for fn, _tur, yer, gun, ad, eski, yeni, iz, uid in plan:
            if fn(cur, yer, gun, ad, eski, yeni, iz, yaz=True, urun_id=uid)["durum"] != "bulundu":   # işlem geri alınır — yarım düzeltme yok
                raise HTTPException(409, f"{yer} {gun} {ad}: yazarken eşleşme değişti — hiçbir şey yazılmadı, yeniden dene")
        arsiv_yaz(cur, "gider", f"duzeltme:urun_ac:yeni:{_bugun().isoformat()}", {"duzeltilen": rapor}, kim)
    return {"ok": True, "kuru": False, "duzeltilen": rapor, "zaten_duzeltilmis": yapilmis}


@router.post("/siniflandir")
def siniflandir(body: SinifBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Dükkân giderini PATRON ŞAHSİ (çekiş) olarak ayır ya da geri al. Para hareketine dokunmaz
    (çekmeceden çıkış gerçek); yalnız şube kazancındaki yeri değişir."""
    if body.tur not in ("cekis", "gider"):
        raise HTTPException(400, "tur: cekis | gider")
    with db() as (conn, cur):
        _sinif_tablosu(cur)
        _kilit(cur)
        kim = _aktor(cur, x_evvel_oturum)
        sinif_yaz(cur, body.kaynak_ref, body.tur, body.kimin or ("Patron" if body.tur == "cekis" else None), kim)
    return {"ok": True}


class NitelikBody(BaseModel):
    kaynak_ref: str
    nitelik: Optional[str] = None     # olagan (her ay olur) | tek (bir kerelik) | disi (işletme gideri değil) | None = işareti kaldır


@router.post("/nitelik")
def nitelik_isaretle(body: NitelikBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Gideri 'her ay olur / bir kerelik / işletme gideri değil' diye işaretle. Para, ödeme ve patron ayrımı DEĞİŞMEZ."""
    if body.nitelik is not None and body.nitelik not in NITELIKLER:
        raise HTTPException(400, "nitelik: olagan | tek | disi")
    ref = (body.kaynak_ref or "").strip()
    with db() as (conn, cur):
        _sinif_tablosu(cur)
        _kilit(cur)
        kim = _aktor(cur, x_evvel_oturum)
        kayit = _yukle(cur, tum_donemler=True)[2]
        if not any(h["tur"] == "odeme" and ref and ref in (h.get("kaynak_ref"), h["id"]) for h in kayit):
            raise HTTPException(404, "Gider bulunamadı (iptal edilmiş olabilir) — sayfayı yenile")
        cur.execute("""INSERT INTO ey_gider_sinif (kaynak_ref, tur, nitelik, degistiren) VALUES (%s,'gider',%s,%s)
                       ON CONFLICT (kaynak_ref) DO UPDATE SET nitelik=EXCLUDED.nitelik, degistiren=EXCLUDED.degistiren, zaman=NOW()""",
                    (ref, body.nitelik, kim))
    return {"ok": True}


def sinif_yaz(cur, kaynak_ref: str, tur: str, kimin: Optional[str], kim: Optional[str]) -> None:
    """PUBLIC — dükkân giderini patron çekişi / gider olarak sınıfla (Ödeme formu da BUNU çağırır). Silinmez, son karar üstüne yazılır."""
    _sinif_tablosu(cur)
    cur.execute("""INSERT INTO ey_gider_sinif (kaynak_ref, tur, kimin, degistiren) VALUES (%s,%s,%s,%s)
                   ON CONFLICT (kaynak_ref) DO UPDATE SET tur=EXCLUDED.tur, kimin=EXCLUDED.kimin, degistiren=EXCLUDED.degistiren, zaman=NOW()""",
                (kaynak_ref, tur, kimin, kim))


# ── AÇIK KAPILAR (sök-tak): başka modüller iç '_' fonksiyonu değil BU adları kullanır — içerik aynı, kapı tek ──
sinif_tablosu = _sinif_tablosu
dagit = _dagit


# ✂️ 1 KASIM SON AKTARIM (KESIM_1KASIM_ENVANTERI ⚖️ · manifest 'kesim') — çekirdek (evvel_yeni_moduller /kesim) çağırır, kendi
# savepoint'inde; kuru denemede sonra geri alınır. Modül YALNIZ kendi arşiv anahtarını yazar. Kesim yayınında eski okuyucularla birlikte silinir.
def kesim_dondur(cur, yazan: str, ay: str) -> dict:
    """Gider: Ekim'in şube gideri (mal sevk × fiyat eski köprüden)."""
    from evvel_yeni_cekirdek import arsiv_yaz, tablo_var
    # eski okuyucular bölüm bölüm hatayı yutar (ekran açılsın diye) — son aktarımda eksik tablo = eksik arşiv; önce hepsi var mı
    eksik = [t for t in ("stok_yolda", "siparis_talep", "urun_alis_fiyat", "merkez_stok_sevk", "operasyon_defter", "siparis_urun",
                         "sube_operasyon_event") if not tablo_var(cur, t)]
    if eksik:
        raise RuntimeError("eski tablo okunamıyor: " + ", ".join(eksik) + " — arşiv yazılmadı")
    # Fable L4b A: yalnız eski kaynağın HAM satırları (maaş / kira / kredi örüntüsü) — hesap canlı kalır
    bas = date.fromisoformat(ay + "-01")
    son = (bas.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    depo = _depo_id(cur)
    mal = _tuketim_satirlari(cur, bas, son)
    sevk = _mal_satirlari(cur, bas, son, depo)
    arsiv_yaz(cur, "gider", f"eski_mal:{ay}", {"depo": depo, "mal": mal, "sevk": sevk}, yazan)
    return {"mal_satir": len(mal), "sevk_satir": len(sevk), "depo": depo}
