"""📦 EVVEL YENİ · DEPO TAKİBİ (2026-10-17) — sahip + Codex + Fable kurgusu.

Eski Evvel'de aynı stok 7 yerde hesaplanıyordu (bakiye tablosu, defter, merkez stok kartı, teorik bar stoğu...), sayım iz
bırakmıyor, yetmeyen stok sıfıra kırpılıp "bulundu" yazılıyordu (90 günde 509 karşılıksız sevk). Burada:

  · TEK HAREKET DEFTERİ `ey_stok_hareket`: ürün · ADET · kaynak konum → hedef konum · tür · gün · kim. Bakiye = defter toplamı;
    ayrı saklanan bakiye YOK. Düzeltme silmeyle değil iptal/ters kayıtla. `kaynak_ref` UNIQUE → aynı olay iki kez yazılmaz.
  · KONUMLAR: depo:<şube> (her şubenin deposu; Tema = merkez depo + Tema kafe — sahip "2 olsun": Tema'da ürün aç depodan düşer),
    yolda (sevk edildi, kabul bekliyor), dışarı:toptanci / dışarı:tuketim (ürün aç) / dışarı:fire / dışarı:sayim (sayım farkı).
  · KAYNAK: panelin kendi kayıtları KÖPRÜYLE okunur (panel akışına dokunulmaz): Ürün Teslim Al (URUN_SEVK, geri alınan iptal),
    stok_yolda (sevk + kabul), Ürün Aç (URUN_AC/URUN_KULLANIMA_AL, [BİTTİ] hariç), fire bildirimi. 1 Ekim'den itibaren.
  · EKSİ KIRPILMAZ: eksiye düşen kırmızı "kayıt eksik olabilir". Uydurma "bulundu" yok.
  · SAYIM: kör sayım; sayılan − o anki defter = FARK hareketi (çıpa). Sayılmayan ürün 0 sayılmaz. Konumdaki ilk sayım = açılış.
  · Her şey ADET (fiyatlar gibi).
"""

import json
import logging
import re
import uuid
from datetime import date, timedelta
from typing import List, Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from database import db, savepoint
from evvel_yeni_cekirdek import adet_oku, kalem_topla, merkez_aktor
from evvel_yeni_cekirdek import bekleyen_is_kaydet, deneme_mi, is_gunu as _is_gunu   # K1/F#23: Depo'da tek gün = İŞ GÜNÜ

router = APIRouter(prefix="/api/evvel-yeni/depo", tags=["evvel-yeni-depo"])
log = logging.getLogger(__name__)

BASLANGIC = date(2026, 10, 1)
GEC_KABUL_GUN = 2
_HAZIR = False
DISARI = {"dışarı:toptanci": "Toptancı", "dışarı:tuketim": "Ürün aç (tüketim)", "dışarı:fire": "Fire",
          "dışarı:sayim": "Sayım farkı", "dışarı:bilinmeyen": "Kaynağı belirsiz", "dışarı:kayip": "Kayıp (yolda)",
          "dışarı:ikram": "İkram", "dışarı:personel": "Personel kullanımı", "dışarı:iade": "Müşteri iadesi"}
# PUBLIC — gidere AYRI satır yazılan fire türü çıkışlar ve gider etiketleri (TEK yer; Gider buradan okur). 'dışarı:sayim' YOK (gidere girmez).
FIRE_GIDER_ETIKET = {"dışarı:fire": "fire", "dışarı:ikram": "ikram", "dışarı:personel": "personel kullanımı", "dışarı:iade": "müşteri iadesi"}


def depo_hazirla(cur=None) -> None:
    """Depo tabloları + kimlik evreni göçü — KENDİ kısa işleminde (Fable: çağıranın işlemine kilit / lock_timeout taşınmaz;
    işçiler sırayla, önce lock_timeout sonra kilit; _HAZIR yalnız commit'ten sonra). Başarısızsa 503 (sonraki istek yeniden dener)."""
    global _HAZIR
    if _HAZIR:
        return
    try:
        with db() as (_c, k):
            k.execute("SET LOCAL lock_timeout = '3s'")
            k.execute("SELECT pg_advisory_xact_lock(7012061)")
            k.execute("""CREATE TABLE IF NOT EXISTS ey_stok_hareket (
                id TEXT PRIMARY KEY, kaynak_ref TEXT UNIQUE NOT NULL, tur TEXT NOT NULL, urun_id TEXT NOT NULL, urun_ad TEXT,
                adet INT NOT NULL, kaynak TEXT NOT NULL, hedef TEXT NOT NULL, is_gunu DATE NOT NULL, olay_zaman TIMESTAMPTZ,
                kim TEXT, aciklama TEXT, bag TEXT, iptal BOOLEAN NOT NULL DEFAULT FALSE, iptal_sebep TEXT,
                zaman TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
            k.execute("CREATE INDEX IF NOT EXISTS idx_ey_stok_h_urun ON ey_stok_hareket (urun_id, is_gunu)")
            k.execute("""CREATE TABLE IF NOT EXISTS ey_stok_sayim (
                id TEXT PRIMARY KEY, konum TEXT NOT NULL, is_gunu DATE NOT NULL, kim TEXT, acilis BOOLEAN NOT NULL DEFAULT FALSE,
                satirlar JSONB NOT NULL DEFAULT '[]'::jsonb, zaman TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
            # Fable (altyapı denetimi): İKİ KİMLİK EVRENİ aynı defterde olmasın → her satır evrenini taşır. Okuyucular 1 Kasım'dan
            # (panel_baslangic) itibaren YALNIZ yeni evreni okur; eski aktarım satırları arşiv olarak kalır (silinmez, karışmaz).
            k.execute("ALTER TABLE ey_stok_hareket ADD COLUMN IF NOT EXISTS yeni BOOLEAN NOT NULL DEFAULT FALSE")
            k.execute("ALTER TABLE ey_stok_sayim ADD COLUMN IF NOT EXISTS yeni BOOLEAN NOT NULL DEFAULT FALSE")
            # 📋 SAYIM ONAYI (8 Ara · sahip "toplu olarak onaylayarak sayıma güncellense" · Codex L4b B): merkezin İSTEDİĞİ sayım
            # artık anında stoğa işlemez — merkez yan yana görüp onaylayınca işlenir. Var olan satırlar zaten işlenmiştir → 'onaylandi'.
            k.execute("ALTER TABLE ey_stok_sayim ADD COLUMN IF NOT EXISTS durum TEXT NOT NULL DEFAULT 'onaylandi'")
            k.execute("ALTER TABLE ey_stok_sayim ADD COLUMN IF NOT EXISTS onaylayan TEXT")
            k.execute("ALTER TABLE ey_stok_sayim ADD COLUMN IF NOT EXISTS onay_zaman TIMESTAMPTZ")
            k.execute("ALTER TABLE ey_stok_sayim ADD COLUMN IF NOT EXISTS red_sebep TEXT")
            k.execute("CREATE INDEX IF NOT EXISTS idx_ey_stok_sayim_durum ON ey_stok_sayim (durum, konum)")
            # 📋 adım 167 (sahip 14 Ara): sayımın TÜRÜ saklanır — panelin her gün yazdığı açılış/kapanış tezgah sayımı ('gunluk':
            # düşüş = tüketim) "Sayım gün gün" ekranında KAYIP gibi görünüyordu. Eski satırlar bir kez doldurulur (tur NULL olanlar).
            k.execute("ALTER TABLE ey_stok_sayim ADD COLUMN IF NOT EXISTS tur TEXT")
            k.execute("""UPDATE ey_stok_sayim SET tur = CASE
                             WHEN konum LIKE 'bar:%%' AND COALESCE(kim, '') NOT LIKE '%%merkez istedi%%'
                                  AND (COALESCE(kim, '') LIKE 'şube paneli%%' OR COALESCE(kim, '') LIKE 'merkez (geç kapanış)%%') THEN 'gunluk'
                             WHEN acilis THEN 'acilis' ELSE 'sayim' END
                           WHERE tur IS NULL""")
            k.execute("CREATE INDEX IF NOT EXISTS idx_ey_stok_h_kaynak ON ey_stok_hareket (yeni, kaynak, is_gunu)")
            k.execute("CREATE INDEX IF NOT EXISTS idx_ey_stok_h_hedef ON ey_stok_hareket (yeni, hedef, is_gunu)")
            k.execute("CREATE INDEX IF NOT EXISTS idx_ey_stok_h_bag ON ey_stok_hareket (bag)")
            if __import__("evvel_yeni_cekirdek").tablo_var(k, "ey_urun"):   # yeni katalog kimliğiyle yazılmış satırlar yeni evrene
                ids = __import__("evvel_yeni_urun_api").urun_idleri(k)   # Ürün'ün PUBLIC kapısı (Codex P2: ey_urun JOIN'i kalktı)
                k.execute("""UPDATE ey_stok_hareket SET yeni=TRUE WHERE NOT yeni AND urun_id = ANY(%s)""", (ids,))
                k.execute("""UPDATE ey_stok_sayim s SET yeni=TRUE WHERE NOT yeni AND (
                               id IN (SELECT DISTINCT bag FROM ey_stok_hareket WHERE yeni AND bag IS NOT NULL)
                               OR EXISTS (SELECT 1 FROM jsonb_array_elements(s.satirlar) e WHERE e->>'urun_id' = ANY(%s)))""", (ids,))
    except Exception:  # noqa: BLE001
        log.warning("depo hazırlanamadı — sonraki istekte yeniden", exc_info=True)
        raise HTTPException(503, "Depo hazırlanıyor — birkaç saniye sonra tekrar dene")
    _HAZIR = True


def evren_yeni(cur) -> bool:
    """PUBLIC: okuma evreni — panel_baslangic (1 Kasım) ve sonrası YENİ katalog (ey_urun), öncesi eski aktarım (geçiş).
    Kural çekirdekte (yeni_donem) — modüller birbirine değil çekirdeğe bağlı."""
    from evvel_yeni_cekirdek import yeni_donem
    return yeni_donem(cur)


def _ey_urun_dogrula(cur, idler) -> dict:
    """Yeni evrene YALNIZ yeni katalog (ey_urun) kimliği yazılır — eski kimlik / kod / ad gelirse 400."""
    from evvel_yeni_urun_api import urun_bilgi
    idler = sorted({str(i) for i in idler if i})
    b = urun_bilgi(cur, idler)
    yok = [i for i in idler if i not in b]
    if yok:
        raise HTTPException(400, f"Ürün yeni katalogda yok ({len(yok)}) — listeyi yenileyin")
    return b


from evvel_yeni_cekirdek import simdi_tr as _simdi_tr, tr_gun as _tr_gun_c   # Dalga 4 (F#4): saat biçimi TEK yerde — çekirdek


from evvel_yeni_cekirdek import ad_anahtari as _n  # noqa: E402 — ad anahtarı TEK yerde (F#6)


def _urun_haritasi(cur):
    """siparis_urun: id / depo kalem kodu / ad → (urun_id, ad). Bulunamayan kod 'kod:<kod>' olarak izlenir (kaybolmaz)."""
    cur.execute("SELECT id::text AS id, ad, depo_stok_kalem_kodu FROM siparis_urun")
    by_kod, by_ad, ad = {}, {}, {}
    for r in cur.fetchall() or []:
        r = dict(r)
        by_kod[r["id"]] = r["id"]
        ad[r["id"]] = r["ad"]
        if r.get("depo_stok_kalem_kodu"):
            by_kod.setdefault(str(r["depo_stok_kalem_kodu"]), r["id"])
        by_ad.setdefault(_n(r["ad"]), r["id"])

    def coz(kod, adi=None):
        kod = str(kod or "").strip()
        if kod in by_kod:
            u = by_kod[kod]
            return u, ad.get(u) or adi
        if adi and _n(adi) in by_ad:
            u = by_ad[_n(adi)]
            return u, ad.get(u)
        return ("kod:" + kod if kod else "ad:" + _n(adi)), (adi or kod)
    return coz


def _depo_sube(cur) -> str:
    """Merkez depo = Tanım'daki şube 'depo' bayrağı (PUBLIC). Eski tablolardan tahmin YOK."""
    from evvel_yeni_tanim_api import depo_sube_id
    d = depo_sube_id(cur)   # TEK kural Tanımlar'da (Fable T1: burada ayrı "sube-tema" yedeği vardı — panel None görürken Depo Tema sanıyordu)
    if not d:
        raise HTTPException(409, "Merkez depo şubesi tanımlı değil — Tanımlar › Şubeler'de depoyu işaretle")
    return d


def _yaz(cur, rows: List[tuple], yeni: bool = False) -> int:
    n = 0
    for r in rows:
        cur.execute("""INSERT INTO ey_stok_hareket (id, kaynak_ref, tur, urun_id, urun_ad, adet, kaynak, hedef, is_gunu, olay_zaman, kim, aciklama, bag, yeni, zaman)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s, clock_timestamp()) ON CONFLICT (kaynak_ref) DO NOTHING""",
                    ("sh-" + uuid.uuid4().hex[:16],) + r + (yeni,))
        n += cur.rowcount
    return n


def _tr_gun(ts) -> date:
    """Codex: DB oturumu zaten İstanbul; +3 saat eklemek 21:00 sonrasını ertesi güne kaydırıyordu. Çekirdek tr_gun (hata → iş günü)."""
    try:
        return _tr_gun_c(ts) if ts is not None else _is_gunu()
    except Exception:  # noqa: BLE001
        return _is_gunu()


def _yaz_guncel(cur, row: tuple) -> int:
    """Kaynak satırı SONRADAN değişebilen olaylar (sevk/kabul adedi — merkez uzlaşması) için: aynı tabandaki etkin kayıt
    aynı adetse dokunma; farklıysa eskisini İPTAL (iz kalır) edip yenisini yaz. Hiç yoksa tabanla yaz."""
    taban, adet, kaynak, hedef = row[0], row[4], row[5], row[6]
    cur.execute("""SELECT id, adet, kaynak, hedef FROM ey_stok_hareket WHERE (kaynak_ref=%s OR kaynak_ref LIKE %s) AND NOT iptal""", (taban, taban + ":r%"))
    etkin = [dict(x) for x in cur.fetchall() or []]
    if any(e["adet"] == adet and e["kaynak"] == kaynak and e["hedef"] == hedef for e in etkin):
        return 0
    for e in etkin:
        cur.execute("UPDATE ey_stok_hareket SET iptal=TRUE, iptal_sebep='kaynak kayıt değişti (uzlaşma/düzeltme)' WHERE id=%s", (e["id"],))
    cur.execute("SELECT 1 FROM ey_stok_hareket WHERE kaynak_ref=%s", (taban,))
    ref = taban if not cur.fetchone() else f"{taban}:r{uuid.uuid4().hex[:6]}"
    return _yaz(cur, [(ref,) + row[1:]])


def _json_parca(acik: str, on: str) -> dict:
    s = acik or ""
    if not s.startswith(on):
        return {}
    try:
        return json.JSONDecoder().raw_decode(s[len(on):])[0]
    except Exception:  # noqa: BLE001
        return {"_okunamadi": True}   # Codex: eski defter 2000 karakterde kesiyor → sessiz kayıp olmasın, raporda say


SENKRON_KESIM_GUN = 0   # Opus karar 4 (27 Eki): köprü 1 Kasım'da DURUR — geç düşen son kayıtları 1 Kasım son aktarımı bir kez alır


def senkron(cur, son_aktarim: bool = False) -> dict:
    """Panel kayıtlarını deftere aktar (idempotent). Her kaynak kendi savepoint'inde — biri bozulursa diğerleri yazılır.
    KÖPRÜ (eski sistem → eski evren). panel_baslangic + 2 günden sonra ÇALIŞMAZ (Fable: geçiş günü çift sayım olmasın)."""
    depo_hazirla(cur)
    if evren_yeni(cur) and not son_aktarim:
        from evvel_yeni_cekirdek import panel_baslangic
        if (_is_gunu() - panel_baslangic(cur)).days >= SENKRON_KESIM_GUN:
            return {"kesildi": True, "not": "Eski sistem köprüsü kapalı (1 Kasım kesimi)"}
    coz = _urun_haritasi(cur)
    depo = _depo_sube(cur)
    rapor = {}

    # 1) GİRİŞ — Ürün Teslim Al (toptancıdan)
    try:
        with savepoint(cur, "sp_dp_giris"):
            _ust = __import__("evvel_yeni_cekirdek").panel_baslangic(cur)   # 🟡 E2: eski kayıt yalnız yeni panel başlangıcından önce
            cur.execute("""SELECT id, sube_id::text AS sid, tarih, olay_ts, aciklama, ref_event_id, etiket FROM operasyon_defter
                            WHERE etiket IN ('URUN_SEVK','URUN_SEVK_IPTAL') AND tarih >= %s AND tarih < %s ORDER BY olay_ts""", (BASLANGIC, _ust))
            rs = [dict(x) for x in cur.fetchall() or []]
            rows, iptaller, okunamayan = [], [], 0
            for r in rs:
                if r["etiket"] == "URUN_SEVK_IPTAL":
                    if r.get("ref_event_id"):
                        iptaller.append(str(r["ref_event_id"]))
                    continue
                p = _json_parca(r["aciklama"], "URUN_SEVK_JSON:")
                if p.get("_okunamadi"):
                    okunamayan += 1
                for i, k in enumerate(p.get("kalemler") or []):
                    try:
                        adet = int(k.get("adet") or 0)
                    except (TypeError, ValueError):
                        adet = 0
                    if adet <= 0:
                        continue
                    uid, uad = coz(k.get("urun_id"), k.get("urun_ad"))
                    rows.append((f"urun_sevk:{r['id']}:{i}", "giris", uid, uad, adet, "dışarı:toptanci", f"depo:{r['sid']}",
                                 r["tarih"], r["olay_ts"], None, f"Ürün teslim al · {p.get('tedarikci') or 'toptancı'}", None))
            rapor["giris"] = _yaz(cur, rows)
            if okunamayan:
                rapor["okunamayan_teslim"] = okunamayan
            for did in iptaller:
                cur.execute("""UPDATE ey_stok_hareket SET iptal=TRUE, iptal_sebep='panelde geri alındı'
                                WHERE kaynak_ref LIKE %s AND NOT iptal""", (f"urun_sevk:{did}:%",))
    except Exception as e:  # noqa: BLE001
        log.warning("depo senkron giriş: %s", str(e)[:200])
        rapor.setdefault("hatalar", []).append("giriş: " + str(e)[:120])

    # 2) SEVK + KABUL — stok_yolda  (Codex + Fable denetimi sonrası)
    #    · sevk/kabul adedi sonradan değişebilir (merkez uzlaşması) → _yaz_guncel
    #    · kabul_adet = 0 da KABULDÜR ("hiç gelmedi"), bekleyen sayılmaz
    #    · FAZLA kabul şube stoğuna değil ASKIDA konumuna (doğrulanana kadar kullanılamaz)
    #    · şube gerçek kabul ederse "merkez adına kabul" iptal olur, gerçek adet yazılır
    #    · eski sistemde silinen (iptal edilen) sevk → defterde de iptal
    try:
        with savepoint(cur, "sp_dp_yolda"):
            cur.execute("""SELECT y.id, y.sube_id::text AS hedef, y.kalem_kodu, y.kalem_adi, y.sevk_adet, y.sevk_ts, y.kabul_ts, y.kabul_adet, y.durum,
                                  COALESCE(y.sevk_kaynak_depo_sube_id, %s) AS kaynak
                             FROM stok_yolda y WHERE y.sevk_ts >= %s
                              AND (y.sevk_ts AT TIME ZONE 'Europe/Istanbul') < (%s::date + TIME '02:00')
                            ORDER BY y.sevk_ts""", (depo, BASLANGIC, __import__("evvel_yeni_cekirdek").panel_baslangic(cur)))   # 🟡 E2: iş günü 02:00'de döner
            yrs = [dict(x) for x in cur.fetchall() or []]
            n = 0
            for r in yrs:
                if str(r["kaynak"]) == str(r["hedef"]):
                    continue   # kendinden kendine (Tema → Tema): net sıfır
                uid, uad = coz(r["kalem_kodu"], r["kalem_adi"])
                sv = int(r["sevk_adet"] or 0)
                gun = _tr_gun(r["sevk_ts"])
                if sv > 0:
                    n += _yaz_guncel(cur, (f"yolda:{r['id']}:sevk", "sevk", uid, uad, sv, f"depo:{r['kaynak']}", "yolda", gun, r["sevk_ts"],
                                           None, "Depodan sevk", r["id"]))
                if r.get("kabul_ts") is not None and r.get("kabul_adet") is not None:
                    kb = int(r["kabul_adet"] or 0)
                    kgun = _tr_gun(r["kabul_ts"])
                    # şube gerçekten kabul etti → merkez adına kabul (varsa) iptal
                    cur.execute("""UPDATE ey_stok_hareket SET iptal=TRUE, iptal_sebep='şube kendisi kabul etti'
                                    WHERE kaynak_ref=%s AND NOT iptal""", (f"yolda:{r['id']}:merkez_kabul",))
                    n += _yaz_guncel(cur, (f"yolda:{r['id']}:kabul", "kabul", uid, uad, min(kb, sv), "yolda", f"depo:{r['hedef']}", kgun,
                                           r["kabul_ts"], None,
                                           "Şube kabulü" + (f" (sevk {sv}, kabul {kb})" if kb != sv else "") + (" — HİÇ GELMEDİ" if kb == 0 else ""), r["id"]))
                    if kb > sv:
                        n += _yaz_guncel(cur, (f"yolda:{r['id']}:fazla", "fazla_kabul", uid, uad, kb - sv, "dışarı:bilinmeyen", "askida", kgun,
                                               r["kabul_ts"], None, f"Sevkten FAZLA kabul (sevk {sv}, kabul {kb}) — doğrulanana kadar ASKIDA",
                                               r["id"]))
            rapor["yolda"] = n
            # eski sistemde silinen sevk (iptal) → defterde iptal (yolda hayalet stok kalmasın)
            mevcut = [r["id"] for r in yrs]
            cur.execute("""UPDATE ey_stok_hareket SET iptal=TRUE, iptal_sebep='sevk eski sistemde iptal edildi'
                            WHERE kaynak_ref LIKE 'yolda:%%' AND NOT iptal AND bag IS NOT NULL AND tur IN ('sevk','kabul','fazla_kabul')
                              AND NOT (bag = ANY(%s)) AND kaynak_ref NOT LIKE '%%:coz%%'""", (mevcut,))
            rapor["iptal_sevk"] = cur.rowcount
    except Exception as e:  # noqa: BLE001
        log.warning("depo senkron yolda: %s", str(e)[:200])
        rapor.setdefault("hatalar", []).append("yolda: " + str(e)[:120])

    # 3) ÜRÜN AÇ — tüketim
    try:
        with savepoint(cur, "sp_dp_ac"):
            from evvel_yeni_kopru import urun_ac_parcala as _urun_ac_parcala   # Fable: depo artık Gider'e bağlı değil
            cur.execute("""SELECT id, sube_id::text AS sid, tarih, olay_ts, aciklama, etiket FROM operasyon_defter
                            WHERE etiket IN ('URUN_AC','URUN_KULLANIMA_AL') AND tarih >= %s AND tarih < %s
                              AND NOT (etiket='URUN_AC' AND aciklama LIKE '%%[BİTTİ]%%')""", (BASLANGIC, __import__("evvel_yeni_cekirdek").panel_baslangic(cur)))
            rows = []
            for r in [dict(x) for x in cur.fetchall() or []]:
                for i, (u, ad, adet) in enumerate(_urun_ac_parcala(r["aciklama"])):
                    uid, uad = coz(u, ad)
                    rows.append((f"ac:{r['id']}:{i}", "ac", uid, uad, int(adet), f"depo:{r['sid']}", "dışarı:tuketim", r["tarih"], r["olay_ts"],
                                 None, "Ürün aç" if r["etiket"] == "URUN_AC" else "Kullanıma al", None))
            rapor["ac"] = _yaz(cur, rows)
    except Exception as e:  # noqa: BLE001
        log.warning("depo senkron ürün aç: %s", str(e)[:200])
        rapor.setdefault("hatalar", []).append("ürün aç: " + str(e)[:120])

    # 4) FİRE
    try:
        with savepoint(cur, "sp_dp_fire"):
            cur.execute("""SELECT id, sube_id::text AS sid, tarih, olusturma, kalemler, sebep_label, personel_ad FROM sube_fire_bildirim
                            WHERE tarih >= %s AND tarih < %s""", (BASLANGIC, __import__("evvel_yeni_cekirdek").panel_baslangic(cur)))
            rows = []
            for r in [dict(x) for x in cur.fetchall() or []]:
                kal = __import__("evvel_yeni_cekirdek").json_ac(r["kalemler"], [])
                for i, k in enumerate(kal):
                    try:
                        adet = int(float(k.get("miktar") or 0))
                    except (TypeError, ValueError):
                        adet = 0
                    if adet <= 0:
                        continue
                    uid, uad = coz(k.get("kalem_kodu"), k.get("label"))
                    rows.append((f"fire:{r['id']}:{i}", "fire", uid, uad, adet, f"depo:{r['sid']}", "dışarı:fire", r["tarih"], r["olusturma"],
                                 r.get("personel_ad"), f"Fire · {r.get('sebep_label') or ''}", None))
            rapor["fire"] = _yaz(cur, rows)
    except Exception as e:  # noqa: BLE001
        log.warning("depo senkron fire: %s", str(e)[:200])
        rapor.setdefault("hatalar", []).append("fire: " + str(e)[:120])
    return rapor


def otomatik_senkron_gorevi() -> dict:
    """Depo'nun ARKA PLAN görevi (manifest 'depo_senkron', 5 dk) — çekirdeğin zamanlayıcısı koşturur, sonucu ey_gorev_kosu'ya yazar.
    IS 5c (sim 26 Eki · Opus + Codex + Fable): eskiden Nerede / Yoldakiler ekranı açılınca çalışıyordu. Kesim kuralı senkron() içinde."""
    with db() as (conn, cur):
        return senkron(cur)


def _eksi_baslangic(cur, eksi: dict) -> dict:
    """{(urun, konum): gün} — eksi bakiyenin SON KEZ sıfırın altına düştüğü iş günü (yeni evren, iptalsiz hareketler, gün + kayıt sırası)."""
    out = {}
    for k, urunler in eksi.items():
        cur.execute("""SELECT urun_id, is_gunu, SUM(d) AS d FROM (
                         SELECT urun_id, is_gunu, zaman, adet AS d FROM ey_stok_hareket WHERE NOT iptal AND yeni AND hedef=%s AND urun_id = ANY(%s)
                         UNION ALL SELECT urun_id, is_gunu, zaman, -adet AS d FROM ey_stok_hareket WHERE NOT iptal AND yeni AND kaynak=%s AND urun_id = ANY(%s)) x
                        GROUP BY urun_id, is_gunu ORDER BY urun_id, is_gunu""", (k, list(urunler), k, list(urunler)))
        bak = {}
        for r in cur.fetchall() or []:
            r = dict(r)
            u = r["urun_id"]
            onceki = bak.get(u, 0)
            bak[u] = onceki + int(r["d"] or 0)
            if onceki >= 0 and bak[u] < 0:
                out[(u, k)] = r["is_gunu"]
    return out


def _bakiyeler(cur, yeni: Optional[bool] = None) -> dict:
    """{(urun_id, konum): adet} — iptal olmayan hareketlerden. yeni=True/False: yalnız o kimlik evreni; None: hepsi."""
    q = "" if yeni is None else (" AND yeni" if yeni else " AND NOT yeni")
    cur.execute(f"""SELECT urun_id, konum, SUM(d) AS adet FROM (
                     SELECT urun_id, hedef AS konum, adet AS d FROM ey_stok_hareket WHERE NOT iptal{q}
                     UNION ALL SELECT urun_id, kaynak AS konum, -adet AS d FROM ey_stok_hareket WHERE NOT iptal{q}) x
                   GROUP BY urun_id, konum""")
    return {(dict(r)["urun_id"], dict(r)["konum"]): int(dict(r)["adet"] or 0) for r in cur.fetchall() or []}


# ─────────────────────────── PUBLIC SERVİSLER (yeni şube paneli + merkez aynı kapıdan yazar) ───────────────────────────
TURLER = {"giris", "sevk", "kabul", "fazla_kabul", "ac", "tuketim", "fire", "sayim", "acilis_sayim", "iade", "kayip", "hasar"}


def _konum_gecerli(k: str) -> bool:
    # bar:{şube} — sahip (2026-10-19): personel açılış/kapanışta YALNIZ tezgahtakini sayar (arkadaki kapalı koli sayılmaz) →
    # panelde sayılan ürün (panel_sayim) açılınca depo:{şube} → bar:{şube} TAŞINIR (gider değil); tüketim = bar sayım farkı.
    return bool(k) and (k.startswith("depo:") or k.startswith("bar:") or k.startswith("dışarı:") or k in ("yolda", "askida"))


def _konum_kilidi(cur, *konumlar) -> None:
    """Depo konumu kilidi — sayım, hareket ve iptal AYNI kilidi alır; birden çok konum SABİT sırayla (kilitlenme olmasın)."""
    for k in sorted({k for k in konumlar if k and (k.startswith("depo:") or k.startswith("bar:"))}):
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("ey_depo_sayim:" + k,))


def konum_kilitle(cur, *konumlar) -> None:
    """PUBLIC — Depo konum kilidi (aynı dize, aynı sabit sıra). Başka modül Depo'ya yazmadan ÖNCE kendi kilidini almadan çağırır
    (TEK kilit sırası: önce Depo konumu, sonra modülün kendi kilidi — Fable S9: Sipariş 'Yola çıkar' ters sıra kilitlenme yapıyordu)."""
    _konum_kilidi(cur, *konumlar)


def hareket_yaz(cur, *, kaynak_ref: str, tur: str, urun_id: str, adet: int, kaynak: str, hedef: str, kim: str,
                urun_ad: Optional[str] = None, aciklama: Optional[str] = None, bag: Optional[str] = None,
                gun: Optional[date] = None) -> bool:
    """PUBLIC: tek stok hareketi. kaynak_ref ile BİR KEZ (tekrar gönderim ikinci kez yazılmaz → False döner).
    Adet tam sayı > 0 (yön kaynak → hedef ile verilir). Eksi bakiye ENGELLENMEZ (Fable: sevk sorgulanmaz, eksi = merkeze iş)."""
    depo_hazirla(cur)
    if tur not in TURLER:
        raise HTTPException(400, f"Bilinmeyen hareket türü: {tur}")
    if not isinstance(adet, int) or isinstance(adet, bool) or adet <= 0:
        raise HTTPException(400, "Adet 1 ya da daha fazla tam sayı olmalı")
    if not (_konum_gecerli(kaynak) and _konum_gecerli(hedef)) or kaynak == hedef:
        raise HTTPException(400, "Geçersiz konum")
    if not kaynak_ref or not urun_id:
        raise HTTPException(400, "kaynak_ref ve ürün gerekli")
    b = _ey_urun_dogrula(cur, [urun_id])   # Fable: yeni evrene yalnız ey_urun kimliği
    _konum_kilidi(cur, kaynak, hedef)   # Codex: sayımla eşzamanlı hareket fark hesabını bozmasın
    ad = urun_ad or b[str(urun_id)]["ad"]
    n = _yaz(cur, [(kaynak_ref, tur, str(urun_id), ad, adet, kaynak, hedef, gun or _is_gunu(), _simdi_tr(), kim, aciklama, bag)], yeni=True)
    if n and tur in ("giris", "kabul"):
        _gununde_tuket(cur, b[str(urun_id)], kaynak_ref=kaynak_ref, urun_id=str(urun_id), urun_ad=ad, adet=adet, konum=hedef,
                       kim=kim, bag=bag, gun=gun or _is_gunu())
    return n == 1


def _gununde_tuket(cur, bilgi: dict, *, kaynak_ref: str, urun_id: str, urun_ad: str, adet: int, konum: str, kim: str,
                   bag: Optional[str], gun: date) -> None:
    """🍰 Sahip P1 (2026-10-20, Fable): takip='gununde' ürün (pasta) depoya GİRDİĞİ AN tüketilir → depo bakiyesi hep 0,
    Gider = alınan × fiyat; vitrindeki pasta Bar'ın pasta sayımıyla izlenir (defterde ikinci sayım yok). AYNI bag → iptal birlikte."""
    if not __import__("evvel_yeni_urun_api").gununde_tuketilir(bilgi) or adet <= 0 or not konum.startswith("depo:"):
        return
    _yaz(cur, [(f"{kaynak_ref}:gununde", "tuketim", urun_id, urun_ad, adet, konum, "dışarı:tuketim", gun, _simdi_tr(), kim,
                "Gününde tüketilir (pasta) — girişte gider", bag)], yeni=True)


def bag_durumu(cur, bag: str) -> dict:
    """PUBLIC (adım 180): bir işlemin (bag) hareket özeti — {'aktif': n iptal edilmemiş, 'iptal_ac': n iptal edilmiş 'ac' satırı}.
    Bar 'ürün aç düzeltmesi' yeniden düşüm kuşağını ve 'Sayım hatası' ile çakışmayı buradan okur (Depo tablosuna kendi SQL'iyle uzanmaz)."""
    depo_hazirla(cur)
    cur.execute("""SELECT COUNT(*) FILTER (WHERE NOT iptal) AS aktif, COUNT(*) FILTER (WHERE iptal AND tur='ac') AS iptal_ac
                     FROM ey_stok_hareket WHERE yeni AND bag=%s""", (bag,))
    r = dict(cur.fetchone() or {})
    return {"aktif": int(r.get("aktif") or 0), "iptal_ac": int(r.get("iptal_ac") or 0)}


def hareket_iptal(cur, *, bag: str, sebep: str, hepsi_ya_hic: bool = False, net_konum: bool = False) -> dict:
    """PUBLIC: bir işlemin (bag) hareketlerini iptal eder (iz kalır). Fable S3 + Codex: ÜRÜN BAZINDA — o ürün o konumda hareketten
    SONRA sayıldıysa (sıra = kilit altındaki clock_timestamp) o satır kalır (stok sayımla kesinleşti); diğerleri iptal edilir.
    Dönüş {'iptal': n, 'sayimli': bool, 'kalan': [ad…]}.
    hepsi_ya_hic=True (adım 180 · Codex 6. tur): satırlardan BİRİ bile sayımla kesinleşmişse HİÇBİRİ iptal edilmez (iptal 0, sayimli True) —
    birbirine bağlı üçlü (depo→bar · sayım · tüketim) yarım geri alınırsa bakiye bozulur.
    net_konum=True (adım 180 · canlıda görüldü: panelin günlük tezgâh sayımı her gün bar konumunu sayar; yalnız hepsi_ya_hic ile): bag'in
    bir konumdaki NET etkisi sıfırsa (ör. bar: +12 −3 −9) o konumun sonraki sayımı bu iptalle değişmez → o konumda sayım engel değildir;
    net etkisi olan konumda (ör. depo −12) sonradan onaylı sayım varsa hiçbiri iptal edilmez. Varsayılan (False) eski kural aynen."""
    depo_hazirla(cur)
    cur.execute("SELECT kaynak, hedef FROM ey_stok_hareket WHERE bag=%s AND NOT iptal AND yeni", (bag,))
    k0 = [dict(x) for x in cur.fetchall() or []]
    if not k0:
        return {"iptal": 0, "sayimli": False, "kalan": []}
    _konum_kilidi(cur, *{k for r in k0 for k in (r["kaynak"], r["hedef"]) if k.startswith("depo:") or k.startswith("bar:")})
    cur.execute("SELECT id, urun_id, urun_ad, kaynak, hedef, zaman, adet FROM ey_stok_hareket WHERE bag=%s AND NOT iptal AND yeni FOR UPDATE", (bag,))
    rows = [dict(x) for x in cur.fetchall() or []]   # Codex: kilit ALTINDA yeniden oku
    if net_konum and not hepsi_ya_hic:
        raise ValueError("net_konum yalnız hepsi_ya_hic ile")   # yarım iptalde net hesabı geçersiz olur
    net = {}
    for r in rows:   # konum × ürün net etkisi (bu bag'in iptal edilecek satırları)
        u = str(r["urun_id"])
        net[(r["hedef"], u)] = net.get((r["hedef"], u), 0) + int(r["adet"])
        net[(r["kaynak"], u)] = net.get((r["kaynak"], u), 0) - int(r["adet"])
    n, kalan, sil = 0, [], []
    for r in rows:
        kon = [k for k in (r["kaynak"], r["hedef"]) if (k.startswith("depo:") or k.startswith("bar:"))
               and (not net_konum or net.get((k, str(r["urun_id"])), 0) != 0)]
        if not kon:
            sil.append(r["id"])
            continue
        cur.execute("""SELECT 1 FROM ey_stok_sayim WHERE yeni AND durum='onaylandi' AND konum = ANY(%s) AND zaman > %s
                         AND satirlar @> %s::jsonb LIMIT 1""", (kon, r["zaman"], json.dumps([{"urun_id": str(r["urun_id"])}])))
        if cur.fetchone():   # bu ürün o konumda sonradan SAYILDI → stok kesinleşti, satır kalır
            kalan.append(r["urun_ad"] or r["urun_id"])
            continue
        sil.append(r["id"])
    if hepsi_ya_hic and kalan:
        return {"iptal": 0, "sayimli": True, "kalan": kalan}
    for i in sil:
        cur.execute("UPDATE ey_stok_hareket SET iptal=TRUE, iptal_sebep=%s WHERE id=%s", ((sebep or "iptal")[:200], i))
        n += 1
    return {"iptal": n, "sayimli": bool(kalan), "kalan": kalan}


def hareketler(cur, *, turler, bas, son, hedefler=None, hedef_onek=None, kaynak_onek=None, urun_idler=None) -> List[dict]:
    """PUBLIC — yeni evren stok hareketleri (iptaller hariç), is_gunu bas..son. Süzgeçler: hedefler (tam ad listesi), hedef_onek /
    kaynak_onek (önek listesi, ör. ['depo:','bar:']), urun_idler. Gider ve Bar bu tabloya kendi SQL'iyle uzanıyordu (F#34/F#36)."""
    kos, prm = ["yeni", "NOT iptal", "tur = ANY(%s)", "is_gunu BETWEEN %s AND %s"], [list(turler), bas, son]
    if hedefler is not None:
        kos.append("hedef = ANY(%s)")
        prm.append(list(hedefler))
    for alan, oner in (("hedef", hedef_onek), ("kaynak", kaynak_onek)):
        if oner:
            kos.append("(" + " OR ".join(f"{alan} LIKE %s" for _ in oner) + ")")
            prm += [o.replace("%", r"\%").replace("_", r"\_") + "%" for o in oner]
    if urun_idler is not None:
        kos.append("urun_id = ANY(%s)")
        prm.append([str(x) for x in urun_idler])
    cur.execute(f"""SELECT tur, urun_id, urun_ad, adet, kaynak, hedef, is_gunu, olay_zaman, bag, kaynak_ref FROM ey_stok_hareket
                     WHERE {' AND '.join(kos)}""", tuple(prm))
    return [dict(x) for x in cur.fetchall() or []]


def _adet_duzelt(cur, eski: int, yeni: int, iz: str, yaz: bool) -> dict:
    """Ortak gövde (Fable L6 adım 148): çağıranın SELECT'i (id, adet, aciklama) imleçte — YANLIŞ adette ve izsiz TEK satır düzeltilir."""
    rs = [dict(r) for r in cur.fetchall() or []]
    hedef = [r for r in rs if int(r["adet"]) == int(eski) and iz not in r["aciklama"]]
    if not hedef:
        zaten = any(iz in r["aciklama"] and int(r["adet"]) == int(yeni) for r in rs)
        return {"durum": "zaten" if zaten else "yok", "sayi": 0}
    if len(hedef) > 1:
        return {"durum": "cok", "sayi": len(hedef)}
    if yaz:
        cur.execute("UPDATE ey_stok_hareket SET adet=%s, aciklama=%s WHERE id=%s",
                    (int(yeni), (hedef[0]["aciklama"] + " | " if hedef[0]["aciklama"] else "") + f"{iz} {eski}→{yeni}", hedef[0]["id"]))
    return {"durum": "bulundu", "sayi": 1}

def ac_adet_duzelt(cur, sube_id: str, gun: str, urun_ad: str, eski: int, yeni: int, iz: str, yaz: bool, urun_id: Optional[str] = None) -> dict:
    """PUBLIC — Gider 'urun-ac-duzelt' (sahip onayıyla, satır satır listeli): yeni panelin ÜRÜN AÇ hareketinde (tur 'ac', depo:şube →
    dışarı:tuketim) yanlış girilen adedi düzeltir. Eşleşme şube + gün + ürün adı + bugünkü yanlış adet; iz açıklamaya eklenir. Dönüş
    {"durum": "bulundu" | "zaten" | "yok" | "cok", "sayi": n}. yaz=False yalnız sayar. Sonraki sayım farkını DÜZELTMEZ (çağıran önce bakar)."""
    depo_hazirla(cur)
    cur.execute("""SELECT id, adet, COALESCE(aciklama, '') AS aciklama FROM ey_stok_hareket
                    WHERE yeni AND NOT iptal AND tur='ac' AND kaynak=%s AND hedef='dışarı:tuketim' AND is_gunu=%s
                      AND lower(urun_ad)=lower(%s) AND (%s::text IS NULL OR urun_id=%s) FOR UPDATE""",
                (f"depo:{sube_id}", gun, urun_ad, urun_id, urun_id))   # Codex 7. tur P1-2: kimlik verilmişse AYNI ürün
    return _adet_duzelt(cur, eski, yeni, iz, yaz)



def sayim_adet_duzelt(cur, konum: str, gun: str, urun_ad: str, eski: int, yeni: int, iz: str, yaz: bool, urun_id: Optional[str] = None) -> dict:
    """PUBLIC — ac_adet_duzelt'in eşi (Fable L6 adım 148): yanlış Ürün Aç'tan SONRA yapılan sayım, eksiye düşmüş defteri farkla sıfırladıysa
    (ör. defter −100, sayılan 0 → +100) Ürün Aç düzeltilince bu fark da düzelmeli; yoksa bakiye çift şişer. Eşleşme konum + gün + ad +
    YANLIŞ fark adedi (sayim / acilis_sayim); iz açıklamaya. Dönüş ac_adet_duzelt ile aynı biçim."""
    depo_hazirla(cur)
    cur.execute("""SELECT id, adet, COALESCE(aciklama, '') AS aciklama FROM ey_stok_hareket
                    WHERE yeni AND NOT iptal AND tur IN ('sayim', 'acilis_sayim') AND kaynak='dışarı:sayim' AND hedef=%s AND is_gunu=%s
                      AND lower(urun_ad)=lower(%s) AND (%s::text IS NULL OR urun_id=%s) FOR UPDATE""",
                (konum, gun, urun_ad, urun_id, urun_id))   # Codex 7. tur P1-2: yalnız eksi defteri sıfırlayan GİRİŞ yönü (dışarı:sayim → konum)
    return _adet_duzelt(cur, eski, yeni, iz, yaz)


def sevk_kalem_duzelt(cur, parti_id: str, sira: int, urun_ad: str, eski: dict, yeni: dict, iz: str, yaz: bool) -> dict:
    """PUBLIC — birim düzeltmesi (sahip 4 Kas: şube TANE girdi, sistem PAKET sandı — Plastik Kapak "300" = 3 paket): bir sevk kaleminin
    (bag sevk:<parti>:<sıra>) sevk / kabul / iade_geri satırlarını TÜR TÜR bugünkü YANLIŞ adetle eşler; hepsi tutarsa adet + iz yazılır ve
    ey_sevk_parti.kalemler[sıra].adet yeni sevk adedi olur. Satır hareketten SONRA sayılmış konumdaysa (hareket_iptal kuralı) durur — o sayım
    farkı ayrıca sayim_adet_duzelt ile listeye eklenmeli (Fable L4b). Dönüş {"durum": bulundu|zaten|yok|cok|sayimli, "sayi", "neden"}."""
    depo_hazirla(cur)
    _sevk_hazirla(cur)
    i = int(sira)
    bag = f"sevk:{parti_id}:{i}"
    cur.execute("SELECT kaynak, hedef, kalemler FROM ey_sevk_parti WHERE id=%s AND NOT iptal", (parti_id,))
    p = cur.fetchone()
    if not p:
        return {"durum": "yok", "sayi": 0, "neden": "paket yok ya da iptal"}
    p = dict(p)
    kal = list(p["kalemler"] or [])
    if i >= len(kal) or (kal[i].get("ad") or "").lower() != urun_ad.lower():
        return {"durum": "yok", "sayi": 0, "neden": "kalem adı tutmuyor"}
    _konum_kilidi(cur, f"depo:{p['kaynak']}", f"depo:{p['hedef']}")   # F2: konum ÖNCE
    _bag_kilidi(cur, bag)                                               # F2: kalem SONRA
    cur.execute("""SELECT id, tur, adet, urun_id, kaynak, hedef, zaman, COALESCE(aciklama, '') AS aciklama FROM ey_stok_hareket
                    WHERE yeni AND NOT iptal AND bag=%s AND tur = ANY(%s) FOR UPDATE""", (bag, list(eski)))
    rs = [dict(r) for r in cur.fetchall() or []]
    if rs and all(iz in r["aciklama"] for r in rs) and \
            sorted((r["tur"], int(r["adet"])) for r in rs) == sorted((t, int(a)) for t, a in yeni.items()):
        return {"durum": "zaten", "sayi": 0, "neden": ""}
    hedef = []
    for t, a in eski.items():
        m = [r for r in rs if r["tur"] == t and int(r["adet"]) == int(a) and iz not in r["aciklama"]]
        if len(m) != 1:
            return {"durum": "yok" if not m else "cok", "sayi": len(m), "neden": f"{t} {a}"}
        hedef.append((m[0], int(yeni[t])))
    for r, _y in hedef:   # sonradan sayıldıysa stok kesinleşti → dokunma (hareket_iptal / kabul_yaz ile aynı kural)
        kon = [k for k in (r["kaynak"], r["hedef"]) if k.startswith("depo:") or k.startswith("bar:")]
        cur.execute("""SELECT konum, zaman FROM ey_stok_sayim WHERE yeni AND durum='onaylandi' AND konum = ANY(%s) AND zaman > %s
                         AND satirlar @> %s::jsonb ORDER BY zaman LIMIT 1""", (kon, r["zaman"], json.dumps([{"urun_id": str(r["urun_id"])}])))
        s = cur.fetchone()
        if s:
            return {"durum": "sayimli", "sayi": 0, "neden": f"{r['tur']} sonrası {dict(s)['konum']} {str(dict(s)['zaman'])[:16]} sayıldı"}
    if yaz:
        for r, y in hedef:
            cur.execute("UPDATE ey_stok_hareket SET adet=%s, aciklama=%s WHERE id=%s",
                        (y, (r["aciklama"] + " | " if r["aciklama"] else "") + f"{iz} {r['adet']}→{y}", r["id"]))
        if "sevk" in yeni:
            kal[i] = {**kal[i], "adet": int(yeni["sevk"])}
            cur.execute("UPDATE ey_sevk_parti SET kalemler=%s::jsonb WHERE id=%s", (json.dumps(kal, ensure_ascii=False), parti_id))
    return {"durum": "bulundu", "sayi": len(hedef), "neden": ""}


def urun_hareketi_var(cur, urun_id: str) -> bool:
    """PUBLIC: ürünün YENİ evrende (ey_urun kimliğiyle) stok hareketi var mı — Ürün kataloğu birim kilidi bunu sorar."""
    depo_hazirla(cur)
    cur.execute("SELECT 1 FROM ey_stok_hareket WHERE urun_id=%s AND yeni LIMIT 1", (str(urun_id),))
    return cur.fetchone() is not None


def bakiye(cur, konum: Optional[str] = None, urun_id: Optional[str] = None) -> dict:
    """PUBLIC: {(urun_id, konum): adet} — YENİ evren (ey_urun kimliği), iptal olmayan hareketlerden (ayrı saklanan bakiye yok)."""
    depo_hazirla(cur)
    return {k: v for k, v in _bakiyeler(cur, yeni=True).items()
            if (konum is None or k[1] == konum) and (urun_id is None or k[0] == str(urun_id))}


def sayim_yaz(cur, *, konum: str, satirlar: List[dict], kim: str, tur: str = "sayim", kaynak_ref: Optional[str] = None,
              ad_coz=None, gun: Optional[date] = None, eski_evren: bool = False, kismi: bool = False,
              onay_bekle: bool = False) -> dict:
    """PUBLIC: kör sayım → her sayılan ürün için FARK hareketi (sayılan − o anki defter). Boş bırakılan SAYILMAZ (0 sayılmaz).
    tur: 'sayim' (merkez) · 'acilis' (konumdaki açılış) · 'gunluk' (şube paneli: fark<0 = 'tuketim' (bardak satışı),
    fark>0 = 'sayim'). kaynak_ref verilirse aynı sayım ikinci kez yazılmaz ({'tekrar': True}) — kaynak_ref KONUMU içermeli
    (ör. panel:kapanis:{şube}:{gün}; kilit konum bazlı). gun: İŞ GÜNÜ (panel c['gun'] — gece 00:00–02:00 kapanışı dünün)
    — verilmezse bugün. Yeni evren (varsayılan): yalnız ey_urun kimliği; eski_evren=True yalnız geçişte merkezin eski-katalog sayımı.
    kismi=True (merkezin birkaç ürün için istediği sayım — Fable L4b 10 Kas): konumun ilk sayımı olsa da AÇILIŞ sayılmaz.
    onay_bekle=True (8 Ara · sahip "toplu olarak onaylayarak sayıma güncellense" · Codex L4b B): sayım KAYDEDİLİR ama stoğa
    İŞLENMEZ — defter ve fark sayım anında SABİTLENİR, merkez `sayim_onayla` deyince o FARK güncel stoğa eklenir (arada mal
    girdiyse gelen mal silinmez: sistem 10 · sayılan 8 · arada +3 → onayda −2, sonuç 11)."""
    depo_hazirla(cur)
    if not (konum.startswith("depo:") or konum.startswith("bar:")):
        raise HTTPException(400, "Sayım yalnız bir şube deposunda ya da barında yapılır")
    if tur not in ("sayim", "acilis", "gunluk"):
        raise HTTPException(400, "Sayım türü: sayim / acilis / gunluk")
    _konum_kilidi(cur, konum)   # hareketle AYNI kilit — dize tek yerde (F#37)
    if kaynak_ref:
        import hashlib
        sid = "ss-" + hashlib.md5(kaynak_ref.encode("utf-8")).hexdigest()[:12]
        cur.execute("SELECT 1 FROM ey_stok_sayim WHERE id=%s", (sid,))
        if cur.fetchone():   # Codex L6 (154): tekrarda özgün sayımın satırları döner (onay yeniden işlenirse sonuç 'fark yok' sanılmasın)
            cur.execute("SELECT satirlar FROM ey_stok_sayim WHERE id=%s", (sid,))
            k_ = __import__("evvel_yeni_cekirdek").json_ac(dict(cur.fetchone() or {}).get("satirlar"), []) or []
            return {"sayim_id": sid, "tekrar": True, "kayit": k_, "farklar": [x for x in k_ if x.get("fark")]}
    else:
        sid = "ss-" + uuid.uuid4().hex[:12]
    B = _bakiyeler(cur, yeni=not eski_evren)
    gun = gun or _is_gunu()
    if not eski_evren and any(isinstance(x, dict) and x.get("miktar") is not None for x in satirlar):
        # adım 181 — BİRİMLİ SAYIM: her sayım yolu (merkez · şube · telefon) buradan geçer → çevrim TEK yer (urun_api.miktar_cevir).
        # Sayılan sayım biriminde saklanır; personelin yazdığı hâli 'giris' iz olarak satırda kalır.
        from evvel_yeni_urun_api import urun_bilgi as _ub, satir_miktari as _sm
        _bil = _ub(cur, [x.get("urun_id") for x in satirlar if x.get("miktar") is not None], kilit=True)   # Codex P1-3
        yeni_s = []
        for x in satirlar:
            if x.get("miktar") is None:
                yeni_s.append(x)
                continue
            u_ = _bil.get(str(x.get("urun_id")))
            if not u_:
                raise HTTPException(400, "Sayılan ürün katalogda yok — sayfayı yenile")
            yeni_s.append({**{k: v for k, v in x.items() if k != "miktar"}, "sayilan": _sm(u_, x, "sayilan"),
                           "giris": x.get("miktar")})
        satirlar = yeni_s
    if not eski_evren:
        _b = _ey_urun_dogrula(cur, [x.get("urun_id") for x in satirlar if x.get("sayilan") not in (None, "")])
        _p = [v["ad"] for v in _b.values() if __import__("evvel_yeni_urun_api").gununde_tuketilir(v)]
        if _p:   # sahip P1: pasta girişte tüketildi — sayılırsa hayali stok doğar
            raise HTTPException(400, f"Gününde tüketilen ürün (pasta) sayılmaz: {', '.join(_p[:3])}")
        if ad_coz is None:
            def ad_coz(u):   # noqa: E306
                return (_b.get(str(u)) or {}).get("ad")
    rows, kayit, gorulen = [], [], set()
    _koli_an = {}
    if not eski_evren and tur == "sayim" and str(konum).startswith("depo:"):   # adım 175 / Codex P1.7
        _koli_an = {k_: v_.get("koli_ici") for k_, v_ in (__import__("evvel_yeni_urun_api").urun_bilgi(
            cur, sorted({str(x.get("urun_id")) for x in satirlar if x.get("urun_id")})) or {}).items() if v_.get("koli_ici")}
    for s in satirlar:
        v = s.get("sayilan")
        if v in (None, ""):
            continue
        say = adet_oku(v, f"Sayılan ({(ad_coz(s.get('urun_id')) if ad_coz else None) or s.get('urun_id')})")   # Codex: 1.9 sessizce 1 olmasın — TEK adet kuralı (F#17)
        if not s.get("urun_id"):
            raise HTTPException(400, "Ürün kimliği eksik — listeyi yenileyin")
        uid = str(s["urun_id"])
        if uid in gorulen:   # Codex: aynı ürün iki satırda → biri sessizce atlanıyordu
            raise HTTPException(400, f"Aynı ürün iki kez sayıldı: {uid}")
        gorulen.add(uid)
        onceki = B.get((uid, konum), 0)
        f_ = say - onceki
        kayit.append({"urun_id": uid, "sayilan": say, "defter": onceki, "fark": f_,
                      **({"koli_ici": _koli_an.get(uid)} if _koli_an.get(uid) else {}),   # Codex P1.7: koli içi sayım anında sabit
                      **({"giris": s.get("giris")} if s.get("giris") else {})})   # adım 181: personelin yazdığı birimli hâl (iz)
        if f_:
            uad = ad_coz(uid) if ad_coz else s.get("urun_ad")
            if tur == "gunluk" and f_ < 0:
                ht, kaynak, hedef, acik = "tuketim", konum, "dışarı:tuketim", f"Günlük sayım — dün/defter {onceki}, bugün {say} (kullanılan)"
            else:
                ht = "acilis_sayim" if tur == "acilis" else "sayim"
                kaynak, hedef = ("dışarı:sayim", konum) if f_ > 0 else (konum, "dışarı:sayim")
                acik = ("Açılış sayımı" if tur == "acilis" else "Sayım") + f" — defter {onceki}, sayılan {say}"
            rows.append((f"sayim:{sid}:{uid}", ht, uid, uad, abs(f_), kaynak, hedef, gun, _simdi_tr(), kim, acik, sid))
    if not kayit:
        raise HTTPException(400, "Hiç ürün sayılmadı")
    ilk = False
    if not eski_evren and tur == "sayim" and not kismi:   # Fable: yeni evrende konumun İLK merkez sayımı = açılış sayımı (panel günlük sayımı değil)
        cur.execute("""SELECT 1 FROM ey_stok_sayim WHERE konum=%s AND yeni AND durum='onaylandi'
                         AND NOT (satirlar @> '[{"kismi": true}]'::jsonb) LIMIT 1""", (konum,))
        ilk = cur.fetchone() is None
    if kismi:   # Codex L6: kısmi sayım satırları işaretli — konumun sonraki ilk TAM merkez sayımı hâlâ açılış sayılır
        for k_ in kayit:
            k_["kismi"] = True
    if onay_bekle:   # Codex L4b B: aynı konumda ikinci BEKLEYEN sayım açılmaz (iki sabitlenmiş fark üst üste binerdi)
        cur.execute("SELECT id FROM ey_stok_sayim WHERE konum=%s AND durum='bekliyor' LIMIT 1", (konum,))
        v_ = cur.fetchone()
        if v_:
            raise HTTPException(409, "Bu konumda onay bekleyen bir sayım var — önce onu onayla ya da reddet")
    cur.execute("""INSERT INTO ey_stok_sayim (id, konum, is_gunu, kim, acilis, satirlar, yeni, zaman, durum, tur)
                   VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s, clock_timestamp(), %s, %s)""",
                (sid, konum, gun, kim, tur == "acilis" or ilk, json.dumps(kayit, ensure_ascii=False), not eski_evren,
                 "bekliyor" if onay_bekle else "onaylandi", "acilis" if (tur == "acilis" or ilk) else tur))
    if not onay_bekle:
        if tur == "sayim" and not ilk and not eski_evren and str(konum).startswith("depo:"):
            # adım 175 C: doğrudan işlenen sayımda da TEK kural (koli_tuketim_satirlari — onay yolu ile aynı)
            kmap = {str(k_["urun_id"]): k_ for k_ in kayit}
            yeni_rows = []
            for r_ in rows:
                k_ = kmap.get(str(r_[2])) or {}
                kr = koli_tuketim_satirlari(cur, sid=sid, konum=konum, uid=str(r_[2]), uad=r_[3], fark=int(k_.get("fark") or 0), gun=gun,
                                            kim=kim, acik=r_[10], koli_ici=k_.get("koli_ici"))
                yeni_rows += kr if kr else [r_]
            rows = yeni_rows
        _yaz(cur, rows, yeni=not eski_evren)
    return {"sayim_id": sid, "tekrar": False, "kayit": kayit, "farklar": [k for k in kayit if k["fark"]],
            "onay_bekliyor": bool(onay_bekle)}


def koli_eksigi(u: Optional[dict], konum: str, fark: int) -> int:
    """PUBLIC (adım 175 C · sahip 14 Ara "bazen girişi yapılan ürün sisteme girmese bile yakalanmayabilir"): depo sayımında eksik
    TAM KOLİ katıysa (Redbull 24, su 12, bardak 50…) kaç koli — açılıp satılmış, Ürün Aç girilmemiş sayılır (kayıp değil). Değilse 0."""
    k = int((u or {}).get("koli_ici") or 0)
    if fark >= 0 or k <= 1 or not str(konum).startswith("depo:"):
        return 0
    n = round(-fark / k)
    # Codex P2.3: tolerans koli sayısıyla büyür — 10 koliden fazlası otomatik sınıflanmaz (gerçek kayıp / sevk olabilir)
    return n if 1 <= n <= 10 and abs(-fark - n * k) <= koli_payi(k) * n else 0


def acilis_birimi(k) -> str:
    """PUBLIC (sahip 14 Ara "ürün açta koli olarak değil fişekte 50 adet vardır"): açılan birimin adı — bardak fişeği (≥50 tane) 'fişek',
    Redbull / su / süt 'koli'. Yalnız yazı; hesap koli_ici ile."""
    k = int(k or 0)
    return "fişek" if k >= 50 else "paket" if 1 < k <= 6 else "koli"   # sahip 14 Ara: soda bara 6'lı (paket) girer


def koli_payi(k) -> int:
    """PUBLIC (sahip 14 Ara "bardak açılışta her zaman 50'dir ya da 49, 48, 51 çıkar"): tane sayılan büyük kolide (≥50) koli başına
    ±2 tolerans; sayılı kolide (Redbull 24, su 12) 0."""
    return 2 if int(k or 0) >= 50 else 0


def _bar_fazla_acik(cur, sube_id: str, uid: str, bas, son) -> int:
    """Codex P1.4 (adım 175): (bas, son] aralığında bar günlük sayımının yazdığı, henüz geri alınmamış 'fazla' (dışarı:sayim → bar).
    Ürün Aç girilmeyen kolinin bara geçen kısmı bu sahte fazla olarak görünür — depo koli eksiğinden düşülmezse gider şişer."""
    bar = f"bar:{sube_id}"
    cur.execute("""SELECT COALESCE(SUM(CASE WHEN kaynak='dışarı:sayim' AND hedef=%s THEN adet ELSE 0 END),0)
                        - COALESCE(SUM(CASE WHEN kaynak=%s AND hedef='dışarı:sayim'
                                             AND (kaynak_ref LIKE 'ac_eksik:%%' OR kaynak_ref LIKE '%%:barfazla_geri') THEN adet ELSE 0 END),0) AS n
                     FROM ey_stok_hareket WHERE yeni AND NOT iptal AND tur='sayim' AND urun_id=%s AND is_gunu > %s AND is_gunu <= %s""",
                (bar, bar, uid, bas, son))
    return max(0, int(dict(cur.fetchone() or {}).get("n") or 0))


def koli_tuketim_satirlari(cur, *, sid: str, konum: str, uid: str, uad, fark: int, koli_ici, gun, kim: str, acik: str,
                           ref_ek: str = "") -> Optional[list]:
    """PUBLIC — adım 175 C TEK kural (onay ve doğrudan işlem aynı yoldan): şube DEPOSUNDA (merkez depo HARİÇ — sahip 14 Ara 'merkez depoda
    bardak 100'ü geçer', Codex P1.3: orada tam koli eksiği sevk hatası olabilir) tam koli eksik → açılıp satılmış. Barın o arada yazdığı
    sahte fazla (F) depo→bar taşınıp geri alınır; gider = eksik − F. Uygulanmazsa None (çağıran normal sayım satırını yazar)."""
    if not str(konum).startswith("depo:") or konum == f"depo:{_depo_sube(cur)}":
        return None
    n = koli_eksigi({"koli_ici": koli_ici}, konum, fark)
    if not n:
        return None
    sube = konum.split(":", 1)[1]
    cur.execute("""SELECT MAX(is_gunu) AS g FROM ey_stok_sayim WHERE konum=%s AND yeni AND durum='onaylandi' AND id<>%s
                     AND COALESCE(tur,'sayim') IN ('sayim','acilis') AND is_gunu < %s
                     AND EXISTS (SELECT 1 FROM jsonb_array_elements(satirlar) e WHERE e->>'urun_id' = %s)""", (konum, sid, gun, uid))
    onceki = dict(cur.fetchone() or {}).get("g") or (gun - timedelta(days=45) if isinstance(gun, date) else date.fromisoformat(str(gun)[:10]) - timedelta(days=45))
    X = -int(fark)
    F = min(X, _bar_fazla_acik(cur, sube, uid, onceki, gun))
    ek = f" · {n} {acilis_birimi(koli_ici)} eksik — Ürün Aç girilmemiş" + (f"; {F} adedi barda sahte fazla olarak görünmüştü (bara taşındı, geri alındı)" if F else "")
    rows = []
    if X - F > 0:
        rows.append((f"sayim:{sid}:{uid}{ref_ek}", "tuketim", uid, uad, X - F, konum, "dışarı:tuketim", gun, _simdi_tr(), kim, acik + ek + " — tüketime yazıldı", sid))
    if F:
        rows.append((f"sayim:{sid}:{uid}{ref_ek}:barfazla_ac", "ac", uid, uad, F, konum, f"bar:{sube}", gun, _simdi_tr(), kim, acik + ek, sid))
        rows.append((f"sayim:{sid}:{uid}{ref_ek}:barfazla_geri", "sayim", uid, uad, F, f"bar:{sube}", "dışarı:sayim", gun, _simdi_tr(), kim, acik + ek, sid))
    return rows


def _cevrilebilir(cur, r: dict) -> dict:
    """{urun_id: 'cevrilebilir' | 'cevrildi'} — onaylı şube depo sayımında tam koli eksiği KAYIP (dışarı:sayim) yazılmış satırlar
    (adım 176: kural canlıya çıkmadan önce onaylananlar)."""
    if r.get("durum") != "onaylandi" or r.get("acilis") or not str(r.get("konum") or "").startswith("depo:"):
        return {}
    cur.execute("""SELECT urun_id, kaynak_ref, tur, hedef FROM ey_stok_hareket WHERE NOT iptal AND kaynak_ref LIKE %s""", (f"sayim:{r['id']}:%",))
    hs = [dict(x) for x in cur.fetchall() or []]
    out = {}
    for h in hs:
        if h["kaynak_ref"].endswith(":cevir_geri"):
            out[str(h["urun_id"])] = "cevrildi"
    for h in hs:
        if h["kaynak_ref"] == f"sayim:{r['id']}:{h['urun_id']}" and h["tur"] == "sayim" and h["hedef"] == "dışarı:sayim":
            out.setdefault(str(h["urun_id"]), "cevrilebilir")
    return out


def sayim_tuketime_cevir(cur, sayim_id: str, urun_id: str, kim: str) -> dict:
    """PUBLIC (adım 176 · sahip 14 Ara "en uygunu nasılsa onu yap"): ONAYLI şube depo sayımında tam koli / fişek eksiği KAYIP yazılmışsa
    tüketime çevirir — kayıp geri alınır (dışarı:sayim → depo) + C'nin TEK kuralı (koli_tuketim_satirlari: bar sahte fazlası mahsup)
    aynı bag'de. Depo bakiyesi DEĞİŞMEZ; kayıp gidere geçer. İkinci kez yazmaz."""
    cur.execute("SELECT * FROM ey_stok_sayim WHERE id=%s FOR UPDATE", (sayim_id,))
    r = cur.fetchone()
    if not r:
        raise HTTPException(404, "Sayım bulunamadı")
    r = dict(r)
    _konum_kilidi(cur, r["konum"], "bar:" + r["konum"].split(":", 1)[1])
    durum = _cevrilebilir(cur, r).get(str(urun_id))
    if durum == "cevrildi":
        return {"ok": True, "tekrar": True, "mesaj": "Bu satır zaten tüketime çevrilmiş"}
    if durum != "cevrilebilir":
        raise HTTPException(409, "Bu satır çevrilemez — onaylı şube depo sayımında KAYIP yazılmış satır değil")
    kayit = __import__("evvel_yeni_cekirdek").json_ac(r["satirlar"], []) or []
    k = next((x for x in kayit if str(x.get("urun_id")) == str(urun_id)), None)
    u = (__import__("evvel_yeni_urun_api").urun_bilgi(cur, [str(urun_id)]) or {}).get(str(urun_id)) or {}
    acik = f"Sayım {r['is_gunu']} — kayıp değil: Ürün Aç girilmemiş (merkez çevirdi)"
    kr = koli_tuketim_satirlari(cur, sid=sayim_id, konum=r["konum"], uid=str(urun_id), uad=u.get("ad"), fark=int((k or {}).get("fark") or 0),
                                koli_ici=(k or {}).get("koli_ici") or u.get("koli_ici"), gun=r["is_gunu"], kim=kim, acik=acik, ref_ek=":cevir")
    if not kr:
        raise HTTPException(409, "Eksik tam koli / fişek katı değil ya da merkez depo — çevrilmez")
    X = -int(k["fark"])
    rows = [(f"sayim:{sayim_id}:{urun_id}:cevir_geri", "sayim", str(urun_id), u.get("ad"), X, "dışarı:sayim", r["konum"], r["is_gunu"],
             _simdi_tr(), kim, acik + " — kayıp geri alındı", sayim_id)] + kr
    _yaz(cur, rows, yeni=True)
    tuk = sum(x[4] for x in kr if x[1] == "tuketim")
    return {"ok": True, "mesaj": f"{u.get('ad')}: {X} adet kayıp → tüketime çevrildi ({tuk} adet gidere girdi)"}


def son_depo_sayimlari(cur) -> dict:
    """PUBLIC (adım 175): {(konum, urun_id): en son depo sayım günü} — merkez/şube depo sayımı (onaylı ya da bekleyen; tezgah günlük hariç)."""
    depo_hazirla(cur)
    cur.execute("""SELECT s.konum, e->>'urun_id' AS uid, MAX(s.is_gunu) AS g FROM ey_stok_sayim s, jsonb_array_elements(s.satirlar) e
                    WHERE s.yeni AND s.konum LIKE 'depo:%%' AND COALESCE(s.tur,'sayim') IN ('sayim','acilis')
                      AND s.durum IN ('onaylandi','bekliyor') GROUP BY 1, 2""")
    return {(r["konum"], r["uid"]): r["g"] for r in (dict(x) for x in cur.fetchall() or [])}


def _sayim_hareketleri(cur, sid: str, konum: str, kayit: list, gun, kim: str, acilis: bool, yeni: bool) -> list:
    """Sabitlenmiş farktan stok hareketi satırları (onayda yazılır). Fark 0 olan satır hareket üretmez."""
    B = _bakiyeler(cur, yeni=yeni)
    _ad = _ey_urun_dogrula(cur, [k["urun_id"] for k in kayit]) if yeni else {}
    _bil = (__import__("evvel_yeni_urun_api").urun_bilgi(cur, sorted({str(k["urun_id"]) for k in kayit})) or {}) if (yeni and not acilis) else {}
    rows = []
    for k in kayit:
        f_ = int(k.get("fark") or 0)
        if not f_:
            continue
        uid = str(k["urun_id"])
        uad = (_ad.get(uid) or {}).get("ad")
        ht = "acilis_sayim" if acilis else "sayim"
        kaynak, hedef = ("dışarı:sayim", konum) if f_ > 0 else (konum, "dışarı:sayim")
        acik = (("Açılış sayımı" if acilis else "Sayım") + f" — sayım anında defter {k.get('defter')}, sayılan {k.get('sayilan')}"
                + f" (onay anında defter {B.get((uid, konum), 0)})")
        if yeni and not acilis:   # adım 175 C — koli içi SAYIM ANINDA sabitlenmişse o (Codex P1.7), yoksa güncel
            kr = koli_tuketim_satirlari(cur, sid=sid, konum=konum, uid=uid, uad=uad, fark=f_, gun=gun, kim=kim, acik=acik,
                                        koli_ici=k.get("koli_ici") if "koli_ici" in k else (_bil.get(uid) or {}).get("koli_ici"))
            if kr:
                rows += kr
                continue
        rows.append((f"sayim:{sid}:{uid}", ht, uid, uad, abs(f_), kaynak, hedef, gun, _simdi_tr(), kim, acik, sid))
    return rows


def _sayim_gecerli_mi(cur, r: dict, kayit: list) -> Optional[str]:
    """Sabitlenmiş farkın DAYANAĞI hâlâ duruyor mu? (Codex L6 adım 163 — iki gerçek çakışma)

    1) SAYIMDAN SONRA aynı yerde başka bir sayım işlendi (ör. kapanış bar sayımı stoğu zaten sayılan değere çekti) →
       eski fark ikinci kez uygulanırsa stok YANLIŞ olur. Örnek: defter 10 · sayılan 8 · bekleyen fark −2; kapanış 8 sayıp
       stoğu 8 yapar; eski sayım onaylanınca 6 olurdu.
    2) Sayımdan ÖNCEKİ bir hareket sonradan İPTAL edildi (ya da düzeltildi) → sayım anındaki defter artık o değil;
       fark başka bir tabana oturur. Sayım anına göre defter YENİDEN hesaplanır, sabitlenenle kıyaslanır.
    Dönüş: engel metni ya da None. Engel hâlinde sayım REDDEDİLİP yeniden istenir (sessizce yanlış yazmaktansa durur).
    """
    uidler = sorted({str(k.get("urun_id")) for k in kayit if k.get("urun_id")})
    if not uidler:
        return None
    cur.execute("""SELECT 1 FROM ey_stok_sayim WHERE konum=%s AND durum='onaylandi' AND id <> %s AND zaman >= %s
                     AND satirlar::text <> '[]' AND EXISTS (
                       SELECT 1 FROM jsonb_array_elements(satirlar) e WHERE e->>'urun_id' = ANY(%s)) LIMIT 1""",
                (r["konum"], r["id"], r["zaman"], uidler))   # Codex L6: >= + kendini dışla (aynı damgalı sayım kaçmasın)
    if cur.fetchone():
        return ("Bu sayımdan SONRA aynı yerde başka bir sayım işlendi (ör. kapanış sayımı) — eski fark ikinci kez "
                "uygulanırsa stok yanlış olur. Bu sayımı reddet ve yeniden iste.")
    # 2) sayım ANINA göre defteri yeniden hesapla (o andan önceki, iptal olmayan hareketler). adım 184: ikinci sayımı geçerli satırın
    #    dayanağı İKİNCİ sayım anıdır (Fable) — her satır kendi anına göre sınanır.
    anlar = {}
    for k in kayit:
        anlar.setdefault(k.get("ikinci_zaman") if k.get("ikinci_gecerli") else r["zaman"], []).append(k)
    for an, ks in anlar.items():
        simdiki = _defter_ani(cur, r, [str(k.get("urun_id")) for k in ks], an)
        if any(int(k.get("defter") or 0) != simdiki.get(str(k.get("urun_id")), 0) for k in ks):
            return ("Sayım anındaki kayıtlar sonradan değişti (bir hareket iptal edilmiş ya da düzeltilmiş) — "
                    "sabitlenen fark artık doğru tabana oturmuyor. Bu sayımı reddet ve yeniden iste.")
    return None


def _defter_ani(cur, r: dict, uidler: list, an) -> dict:
    """{urun_id: adet} — konumun verilen ANDAKİ defteri (iptaller hariç)."""
    cur.execute("""SELECT urun_id, SUM(d) AS adet FROM (
                     SELECT urun_id, adet AS d FROM ey_stok_hareket
                      WHERE NOT iptal AND yeni = %s AND hedef = %s AND urun_id = ANY(%s) AND zaman <= %s
                     UNION ALL
                     SELECT urun_id, -adet AS d FROM ey_stok_hareket
                      WHERE NOT iptal AND yeni = %s AND kaynak = %s AND urun_id = ANY(%s) AND zaman <= %s) x
                   GROUP BY urun_id""",
                (bool(r["yeni"]), r["konum"], uidler, an, bool(r["yeni"]), r["konum"], uidler, an))
    return {dict(x)["urun_id"]: int(dict(x)["adet"] or 0) for x in cur.fetchall() or []}


def sayim_onayla(cur, sayim_id: str, kim: str) -> dict:
    """PUBLIC — merkez onayı: SABİTLENMİŞ fark güncel stoğa işlenir (Codex L4b B). İki kez çağrılırsa ikinci kez yazmaz."""
    cur.execute("SELECT * FROM ey_stok_sayim WHERE id=%s FOR UPDATE", (sayim_id,))
    r = cur.fetchone()
    if not r:
        raise HTTPException(404, "Sayım bulunamadı")
    r = dict(r)
    if r["durum"] == "onaylandi":
        return {"sayim_id": sayim_id, "tekrar": True, "mesaj": "Bu sayım zaten onaylanmış"}
    if r["durum"] == "reddedildi":
        raise HTTPException(409, "Bu sayım reddedilmiş — yeniden sayım iste")
    _konum_kilidi(cur, r["konum"])
    kayit = __import__("evvel_yeni_cekirdek").json_ac(r["satirlar"], []) or []
    engel = _sayim_gecerli_mi(cur, r, kayit)   # Codex L6: sessizce yanlış yazmaktansa DUR
    if engel:
        raise HTTPException(409, engel)
    rows = _sayim_hareketleri(cur, sayim_id, r["konum"], kayit, r["is_gunu"], kim, bool(r["acilis"]), bool(r["yeni"]))
    _yaz(cur, rows, yeni=bool(r["yeni"]))
    cur.execute("UPDATE ey_stok_sayim SET durum='onaylandi', onaylayan=%s, onay_zaman=NOW() WHERE id=%s", (kim, sayim_id))
    return {"sayim_id": sayim_id, "tekrar": False, "islenen": len(rows),
            "mesaj": f"{len(rows)} üründe fark stoğa işlendi" if rows else "Fark yoktu — sayım onaylandı"}


def sayim_ikinci(cur, sayim_id: str, satirlar: List[dict], kim: str, gun) -> dict:
    """PUBLIC (adım 184): bekleyen sayımın büyük farklı ürünleri BAŞKA biri tarafından yeniden sayıldı → ilk sayımın satırına yazılır
    (ikinci = sayılan, ikinci_fark = sayılan − O ANKİ defter). Stok ve ilk fark DEĞİŞMEZ; hangisinin geçerli olduğuna merkez karar verir."""
    cur.execute("SELECT * FROM ey_stok_sayim WHERE id=%s FOR UPDATE", (sayim_id,))
    r = cur.fetchone()
    if not r or dict(r)["durum"] != "bekliyor":
        return {"mesaj": "Bu sayım merkezde zaten sonuçlanmış — teşekkürler", "sayim_id": sayim_id}
    r = dict(r)
    _konum_kilidi(cur, r["konum"])
    from evvel_yeni_urun_api import satir_miktari, urun_bilgi
    bil = urun_bilgi(cur, [x["urun_id"] for x in satirlar], kilit=True)
    B, say = _bakiyeler(cur, yeni=True), {}
    for x in satirlar:
        uid = str(x["urun_id"])
        if uid not in bil:
            raise HTTPException(400, "Sayılan ürün katalogda yok — sayfayı yenile")
        say[uid] = satir_miktari(bil[uid], x, "sayilan") if x.get("miktar") is not None else adet_oku(x.get("sayilan"), "Sayılan")
    cur.execute("SELECT clock_timestamp()::text AS t")
    an = dict(cur.fetchone())["t"]
    kayit = __import__("evvel_yeni_cekirdek").json_ac(r["satirlar"], []) or []
    for k in kayit:
        uid = str(k["urun_id"])
        if uid in say:
            df = B.get((uid, r["konum"]), 0)
            k.update(ikinci=say[uid], ikinci_defter=df, ikinci_fark=say[uid] - df, ikinci_kim=kim, ikinci_gun=str(gun), ikinci_zaman=an)
    cur.execute("UPDATE ey_stok_sayim SET satirlar=%s::jsonb WHERE id=%s", (json.dumps(kayit, ensure_ascii=False), sayim_id))
    return {"mesaj": f"{len(say)} ürünün ikinci sayımı merkeze gitti ✓", "sayim_id": sayim_id}


def sayim_ikinci_kullan(cur, sayim_id: str, urun_id: str, ikinci: bool, kim: str) -> dict:
    """PUBLIC: bekleyen sayımda bir ürün için ikinci (ya da yeniden ilk) sayımın farkı geçerli olsun. Stok onaya kadar DEĞİŞMEZ."""
    cur.execute("SELECT * FROM ey_stok_sayim WHERE id=%s FOR UPDATE", (sayim_id,))
    r = cur.fetchone()
    if not r or dict(r)["durum"] != "bekliyor":
        raise HTTPException(409, "Bu sayım artık onay beklemiyor — sayfayı yenile")
    kayit = __import__("evvel_yeni_cekirdek").json_ac(dict(r)["satirlar"], []) or []
    k = next((x for x in kayit if str(x["urun_id"]) == str(urun_id) and x.get("ikinci") is not None), None)
    if not k:
        raise HTTPException(404, "Bu ürünün ikinci sayımı yok")
    k.setdefault("ilk", {"sayilan": k["sayilan"], "fark": k["fark"], "defter": k["defter"]})
    k.update({"sayilan": k["ikinci"], "fark": k["ikinci_fark"], "defter": k["ikinci_defter"]} if ikinci else k["ilk"])
    k.update(ikinci_gecerli=ikinci, secen=kim)
    cur.execute("UPDATE ey_stok_sayim SET satirlar=%s::jsonb WHERE id=%s", (json.dumps(kayit, ensure_ascii=False), sayim_id))
    return {"ok": True, "mesaj": ("İkinci" if ikinci else "İlk") + " sayım geçerli"}


def sayim_reddet(cur, sayim_id: str, kim: str, sebep: str) -> dict:
    """PUBLIC — merkez reddi: stok DEĞİŞMEZ, sayım kaydı iz olarak kalır (silinmez)."""
    cur.execute("SELECT durum FROM ey_stok_sayim WHERE id=%s FOR UPDATE", (sayim_id,))
    r = cur.fetchone()
    if not r:
        raise HTTPException(404, "Sayım bulunamadı")
    if dict(r)["durum"] != "bekliyor":
        raise HTTPException(409, "Yalnız onay bekleyen sayım reddedilir")
    if len((sebep or "").strip()) < 5:
        raise HTTPException(400, "Red sebebi yaz (en az 5 harf)")
    cur.execute("UPDATE ey_stok_sayim SET durum='reddedildi', onaylayan=%s, onay_zaman=NOW(), red_sebep=%s WHERE id=%s",
                (kim, sebep.strip()[:200], sayim_id))
    return {"sayim_id": sayim_id, "mesaj": "Sayım reddedildi — stok değişmedi"}


def _konumlar(cur) -> list:
    from evvel_yeni_tanim_api import subeler as _ey_subeler
    depo = _depo_sube(cur)
    out = []
    for s in sorted(_ey_subeler(cur), key=lambda x: (x["id"] != depo, x["ad"])):
        out.append({"id": f"depo:{s['id']}", "ad": s["ad"] + (" (merkez depo + kafe)" if s["id"] == depo else ""), "merkez": s["id"] == depo,
                    "sube_id": s["id"]})
    for s in sorted(_ey_subeler(cur), key=lambda x: (x["id"] != depo, x["ad"])):   # tezgah (açılış/kapanış sayımının yeri)
        out.append({"id": f"bar:{s['id']}", "ad": s["ad"] + " · bar", "merkez": False, "sube_id": s["id"], "bar": True})
    out.append({"id": "yolda", "ad": "Yolda", "merkez": False, "sube_id": None})
    out.append({"id": "askida", "ad": "Askıda (fazla / hasarlı)", "merkez": False, "sube_id": None})
    return out


ESLESMEYEN_GRUP = "❔ Katalogda eşleşmeyen"   # hareketi olan ama katalogda hiç olmayan (eski kod)
PASIF_GRUP = "⏸ Pasif ürün (stok bitince listeden çıkar)"   # katalogda pasif, stoğu duran


@router.get("/ozet")
def depo_ozet(evren: Optional[str] = None):
    """📦 NEREDE? — ürün × konum (kategori sırasıyla). 1 Kasım'dan itibaren YENİ katalog (ey_urun) ve yalnız yeni evren;
    öncesinde eski aktarım (geçiş) — ?evren=yeni ile yeni katalog ön izlenir. Eski sistemin bakiyesi yalnız KARŞILAŞTIRMA için."""
    with db() as (conn, cur):
        depo_hazirla(cur)
        varsayilan_yeni = evren_yeni(cur)
        yeni = evren == "yeni" if evren in ("yeni", "eski") else varsayilan_yeni
        konumlar = _konumlar(cur)
        B = _bakiyeler(cur, yeni=yeni)
        if yeni:
            from evvel_yeni_urun_api import katalog as _ey_katalog
            katalog = [{"kid": str(k["id"]), "kat": k["ad"], "emoji": k.get("emoji"), "id": str(u["id"]), "ad": u["ad"],
                        "takip": u.get("takip"), "koli_ici": u.get("koli_ici"), "birim": u.get("birim"), "sayim_ici": u.get("sayim_ici"),
                        "koli_ad": u.get("koli_ad"), "girisler": u.get("girisler"), "birim_teyit": u.get("birim_teyit")}   # adım 181: birimli giriş
                       for k in _ey_katalog(cur) for u in k["urunler"]]
            # F2 R4-9 (sim 26 Eki): pasif ürün (Süt 1L) stokta "Katalogda eşleşmeyen" görünüyordu — katalogda VAR, yalnız pasif
            pasif = {str(u["id"]): u["ad"] for k in _ey_katalog(cur, hepsi=True) for u in k["urunler"]
                     if not u["aktif"] or not k["aktif"]}   # Fable: pasif KATEGORİDEKİ aktif ürün de aktif katalogda yok
        else:
            pasif = {}
            cur.execute("""SELECT k.id::text AS kid, k.ad AS kat, k.emoji, k.sira AS ks, u.id::text AS id, u.ad, u.sira
                             FROM siparis_urun u JOIN siparis_kategori k ON k.id = u.kategori_id
                            WHERE u.aktif AND k.aktif ORDER BY k.sira, k.ad, u.sira, u.ad""")
            katalog = [dict(r) for r in cur.fetchall() or []]
        cur.execute("SELECT DISTINCT urun_id, urun_ad FROM ey_stok_hareket WHERE yeni = %s", (yeni,))
        hareketli = {dict(r)["urun_id"]: dict(r)["urun_ad"] for r in cur.fetchall() or []}
        eski = {}
        if not yeni:   # yalnız geçiş evreninde (eski sistem bakiyesiyle karşılaştırma)
            try:
                with savepoint(cur, "sp_dp_eski"):
                    coz_e = _urun_haritasi(cur)
                    cur.execute("SELECT sube_id::text AS sid, kalem_kodu, mevcut_adet FROM sube_depo_stok")
                    for r in cur.fetchall() or []:
                        r = dict(r)
                        k_ = (coz_e(r["kalem_kodu"])[0], f"depo:{r['sid']}")   # Fable: havuz kodlu (su, süt, bardak) da eşleşsin
                        eski[k_] = eski.get(k_, 0) + int(r["mevcut_adet"] or 0)
            except Exception:  # noqa: BLE001
                pass
        cur.execute("SELECT konum, MAX(is_gunu) AS son, BOOL_OR(acilis) AS acilis FROM ey_stok_sayim "
                    "WHERE yeni = %s AND durum='onaylandi' GROUP BY konum", (yeni,))   # onaylanmamış sayım açılış saymaz
        sayimlar = {dict(r)["konum"]: dict(r) for r in cur.fetchall() or []}
    kat_ad = {}
    satirlar = []
    goruldu = set()
    for u in katalog:
        goruldu.add(u["id"])
        kat_ad[u["kid"]] = f"{u['emoji'] or ''} {u['kat']}".strip()
        satirlar.append({"urun_id": u["id"], "ad": u["ad"], "kategori": kat_ad[u["kid"]], "takip": u.get("takip"), "koli_ici": u.get("koli_ici"),
                         "birim": u.get("birim"), "sayim_ici": u.get("sayim_ici"), "koli_ad": u.get("koli_ad"), "girisler": u.get("girisler"),
                         "birim_teyit": u.get("birim_teyit")})   # adım 149 / 181
    ek = [{"urun_id": uid, "ad": pasif.get(uid) or uad or uid, "kategori": PASIF_GRUP if uid in pasif else ESLESMEYEN_GRUP,
           "katalog_disi": "pasif" if uid in pasif else "eslesmeyen"}   # Codex: ekran süzgeci kategori METNİNE değil bu alana bakar
          for uid, uad in hareketli.items() if uid not in goruldu]   # katalogda olmayan ama hareketi olan (eski kod) — kaybolmasın
    satirlar.extend(sorted(ek, key=lambda s: (s["kategori"], str(s["ad"]))))   # Fable: grup başlığı bir kez (Nerede tablosu)
    eksi = 0
    for s in satirlar:
        s["bakiye"] = {k["id"]: B.get((s["urun_id"], k["id"]), 0) for k in konumlar}
        s["eski"] = {k["id"]: eski.get((s["urun_id"], k["id"])) for k in konumlar}
        s["eksi"] = [k for k, v in s["bakiye"].items() if v < 0]
        # adım 168 (sahip 14 Ara "kalmamış yani 0 olan ürün nokta olarak gözüküyor"): bu konumda hiç hareketi OLMUŞ ürün 0'a
        # inince ekran "0" yazar (bitti); hiç girmemişse "·" kalır. B yalnız hareketi olan (ürün, konum) çiftlerini taşır.
        s["hareketli"] = [k["id"] for k in konumlar if (s["urun_id"], k["id"]) in B]
        eksi += len(s["eksi"])
    satirlar = [s for s in satirlar if any(s["bakiye"].values()) or s["kategori"] not in (ESLESMEYEN_GRUP, PASIF_GRUP)]
    return {"konumlar": [{**k, "son_sayim": (sayimlar.get(k["id"]) or {}).get("son").isoformat() if (sayimlar.get(k["id"]) or {}).get("son") else None,
                          # adım 167: tezgah (bar) her açılış/kapanışta sayılıyor — onaylı herhangi bir sayımı başlangıç sayılır
                          # (bar sayımları 'gunluk' türünde, açılış bayrağı hiç TRUE olmadığı için üç bar hep "açılış sayımı YOK" görünüyordu)
                          "acilis_sayimi": bool((sayimlar.get(k["id"]) or {}).get("acilis")) or bool(k.get("bar") and sayimlar.get(k["id"]))}
                         for k in konumlar],
            "satirlar": satirlar, "eksi_sayi": eksi, "senkron": _senkron_son(), "evren": "yeni" if yeni else "eski",
            "varsayilan_evren": "yeni" if varsayilan_yeni else "eski",
            "baslangic": BASLANGIC.isoformat(),
            "not": "Stok = 1 Ekim'den bu yana panel kayıtlarının toplamı (Ürün Teslim Al + kabul − sevk − ürün aç − fire ± sayım). "
                   "Konumda AÇILIŞ SAYIMI yapılana kadar rakamlar başlangıç stoğunu içermez. Tema'da ürün aç depodan düşer."}


@router.get("/iz")
def depo_iz(urun_id: str, konum: str):
    """Bir ürünün bir konumdaki izi: ne geldi/gitti, nereden/nereye, ne zaman, kalan."""
    with db() as (conn, cur):
        depo_hazirla(cur)
        cur.execute("""SELECT * FROM ey_stok_hareket WHERE urun_id=%s AND (kaynak=%s OR hedef=%s)
                        ORDER BY yeni, is_gunu, olay_zaman NULLS LAST, zaman""", (urun_id, konum, konum))
        rs = [dict(r) for r in cur.fetchall() or []]
        konum_ad = {k["id"]: k["ad"] for k in _konumlar(cur)}
    konum_ad.update(DISARI)
    kalan, out = 0, []
    for r in rs:
        d = r["adet"] if r["hedef"] == konum else -r["adet"]
        if not r["iptal"]:
            kalan += d
        karsi = r["kaynak"] if r["hedef"] == konum else r["hedef"]
        out.append({"gun": r["is_gunu"].isoformat(), "tur": r["tur"], "aciklama": r["aciklama"], "d": d,
                    "karsi": ("← " if d > 0 else "→ ") + konum_ad.get(karsi, karsi), "kim": r.get("kim"),
                    "iptal": r["iptal"], "iptal_sebep": r.get("iptal_sebep"), "kalan": kalan})
    return {"urun_id": urun_id, "konum": konum, "konum_ad": konum_ad.get(konum, konum), "iz": out[::-1], "kalan": kalan}


def yolda_listesi(cur, yeni_mi: bool):
    """(bekleyen, fark) — Yoldakiler / Sevk farkları ekranı ile Bekleyen işler satırı AYNI hesabı kullanır (Y11, sim 24 Eki).
    Çağıranın imleciyle çalışır (ayrı bağlantı açmaz)."""
    bugun = _is_gunu()
    cur.execute("""SELECT bag, MAX(urun_ad) AS urun_ad, MAX(urun_id) AS urun_id,
                          SUM(CASE WHEN tur='sevk' THEN adet ELSE 0 END) AS sevk,
                          SUM(CASE WHEN tur='kabul' THEN adet ELSE 0 END) AS kabul,
                          COUNT(*) FILTER (WHERE tur='kabul') AS kabul_kayit,
                          BOOL_OR(tur='kabul' AND kaynak_ref LIKE '%%:merkez_kabul') AS merkez,
                          SUM(CASE WHEN tur IN ('kayip','iade_geri') THEN adet ELSE 0 END) AS cozulen,
                          SUM(CASE WHEN tur='hasar' THEN adet WHEN tur IN ('hasar_fire','hasar_iade') THEN -adet ELSE 0 END) AS hasar,
                          SUM(CASE WHEN tur='hasar' THEN adet ELSE 0 END) AS hasar_top,
                          SUM(CASE WHEN tur='fazla_kabul' THEN adet WHEN tur IN ('fazla_onay','fazla_ret') THEN -adet ELSE 0 END) AS fazla,
                          SUM(CASE WHEN tur='kayip' THEN adet ELSE 0 END) AS c_kayip,
                          SUM(CASE WHEN tur='iade_geri' THEN adet ELSE 0 END) AS c_iade,
                          SUM(CASE WHEN tur='kabul' AND kaynak_ref LIKE '%%:coz:sube_saydi:%%' THEN adet ELSE 0 END) AS c_sube_saydi,
                          SUM(CASE WHEN tur='hasar_fire' THEN adet ELSE 0 END) AS c_hasar_fire,
                          -- Codex L6-165 🔴: sevki AŞAN hasarlı kaynaktan hiç çıkmamıştır, iadesi kaynağa değil dışarıya yazılır
                          -- (fark_coz hasar_iade dalı). Tek toplam "N hasarlı kaynağa geri yazıldı" derse ekran YANLIŞ söyler.
                          SUM(CASE WHEN tur='hasar_iade' AND hedef <> 'dışarı:bilinmeyen' THEN adet ELSE 0 END) AS c_hasar_iade,
                          SUM(CASE WHEN tur='hasar_iade' AND hedef = 'dışarı:bilinmeyen' THEN adet ELSE 0 END) AS c_hasar_disari,
                          SUM(CASE WHEN tur='fazla_onay' THEN adet ELSE 0 END) AS c_fazla_onay,
                          SUM(CASE WHEN tur='fazla_ret' THEN adet ELSE 0 END) AS c_fazla_ret,
                          MIN(CASE WHEN tur='sevk' THEN is_gunu END) AS sevk_gunu,
                          MAX(CASE WHEN tur IN ('kabul','fazla_kabul','hasar') THEN is_gunu END) AS kabul_gunu,
                          MAX(CASE WHEN tur='sevk' THEN kaynak END) AS kaynak,
                          MAX(CASE WHEN tur IN ('kabul','fazla_kabul') THEN hedef END) AS hedef_k,
                          MAX(kim) FILTER (WHERE tur='sevk') AS sevk_kim,
                          MAX(kim) FILTER (WHERE tur='kabul') AS kabul_kim
                     FROM ey_stok_hareket WHERE bag IS NOT NULL AND NOT iptal AND yeni = %s
                      AND bag IN (SELECT bag FROM ey_stok_hareket WHERE tur='sevk' AND NOT iptal AND bag IS NOT NULL)
                    GROUP BY bag""", (yeni_mi,))
    rs = [dict(r) for r in cur.fetchall() or []]
    hedefler = _parti_hedefleri(cur)   # yeni sevk: hedef parti başlığında (kimlik kaynakta)
    eski_kisi = {}
    if not yeni_mi:   # eski aktarım (geçiş) — hedef eski stok_yolda'da; kesimde bu dal silinir
        try:
            with savepoint(cur, "sp_dp_yolda_eski"):
                cur.execute("SELECT id, sube_id::text AS hedef FROM stok_yolda WHERE sevk_ts >= %s", (BASLANGIC,))
                hedefler.update({dict(r)["id"]: dict(r)["hedef"] for r in cur.fetchall() or []})
            with savepoint(cur, "sp_dp_yolda_eski_kisi"):
                # sahip 21 Eki + Fable P1: Ekim sevklerinde kişi = eski olay defteri (SEVK_CIKTI → gönderen, KABUL_TAM/EKSIK → kabul eden;
                # ref_event_id = sipariş). Bir siparişte birden çok sevk olabilir → o kalemin sevk/kabul SAATİNE en yakın olay (±10 dk — olay ve kalem AYNI işlemde yazılır; Codex 22 Eki: en yakın olayın adı boşsa '—', başka sevkin kişisi atanmaz).
                cur.execute("""SELECT y.id,
                                  (SELECT d.personel_ad FROM operasyon_defter d WHERE d.ref_event_id = y.siparis_talep_id AND d.etiket = 'SEVK_CIKTI'
                                      AND ABS(EXTRACT(EPOCH FROM d.olay_ts - y.sevk_ts::timestamp)) < 600
                                    ORDER BY ABS(EXTRACT(EPOCH FROM d.olay_ts - y.sevk_ts::timestamp)) LIMIT 1) AS gonderen,
                                  (SELECT d.personel_ad FROM operasyon_defter d WHERE d.ref_event_id = y.siparis_talep_id
                                      AND d.etiket IN ('KABUL_TAM','KABUL_EKSIK') AND y.kabul_ts IS NOT NULL
                                      AND ABS(EXTRACT(EPOCH FROM d.olay_ts - y.kabul_ts::timestamp)) < 600
                                    ORDER BY ABS(EXTRACT(EPOCH FROM d.olay_ts - y.kabul_ts::timestamp)) LIMIT 1) AS kabul_eden
                             FROM stok_yolda y WHERE y.sevk_ts >= %s AND y.siparis_talep_id IS NOT NULL""", (BASLANGIC,))
                eski_kisi = {dict(r)["id"]: (dict(r)["gonderen"], dict(r)["kabul_eden"]) for r in cur.fetchall() or []}
        except Exception:  # noqa: BLE001
            log.warning("depo yolda: eski hedefler / kişiler okunamadı", exc_info=True)
    konum_ad = {k["id"]: k["ad"] for k in _konumlar(cur)}
    kisi = _kisi_adi
    bekleyen, fark = [], []
    from evvel_yeni_urun_api import urun_bilgi as _ub   # adım 149: farklarda birim ("+100 paket fazla" birim hatasını gösterir)
    _bil = _ub(cur, sorted({str(r["urun_id"]) for r in rs if r.get("urun_id")}))
    for r in rs:
        hedef = r.get("hedef_k") or (f"depo:{hedefler.get(r['bag'])}" if hedefler.get(r["bag"]) else None)
        x = {"id": r["bag"], "urun": r["urun_ad"], "urun_id": r["urun_id"], "sevk": int(r["sevk"] or 0), "kabul": int(r["kabul"] or 0),
             "fazla": int(r["fazla"] or 0), "cozulen": int(r["cozulen"] or 0), "merkez_kabul": bool(r.get("merkez")), "sevk_gunu": r["sevk_gunu"].isoformat() if r["sevk_gunu"] else None,
             "kabul_gunu": r["kabul_gunu"].isoformat() if r.get("kabul_gunu") else None,
             "hasar": int(r["hasar"] or 0), "nereden": konum_ad.get(r["kaynak"], r["kaynak"]), "nereye": konum_ad.get(hedef, hedef), "hedef": hedef,
             "birim": (_bil.get(str(r.get("urun_id"))) or {}).get("birim"), "sayim_ici": (_bil.get(str(r.get("urun_id"))) or {}).get("sayim_ici")}
        # sahip 21 Eki: farkta gönderen + kabul eden personel adı (yoksa None → ekran '—')
        ek = eski_kisi.get(r["bag"], (None, None))
        x["sevk_eden"] = kisi(r.get("sevk_kim")) or ek[0]
        x["kabul_eden"] = kisi(r.get("kabul_kim")) or ek[1]
        x["gun"] = (bugun - r["sevk_gunu"]).days if r["sevk_gunu"] else None
        x["eksik"] = max(0, x["sevk"] - x["kabul"] - x["cozulen"] - int(r["hasar_top"] or 0))
        x["parti"] = _parti_id(r["bag"])   # adım 165: ekran paketi tek satırda gösterebilsin (kalem kalem değil)
        # adım 165 (sahip "kafası karışıyor" · Codex L4b a): kalemin BÜTÜN farkları aynı anda görünür; KAPANAN parça ✓ olarak kalır.
        # ✓ bilgisi hareketlerden TÜRETİLİR (ekran belleğinde tutulmaz) — sayfa yenilense de aynı şeyi söyler.
        x["stoga_giren"] = x["kabul"] + int(r["c_fazla_onay"] or 0)   # fazla onayı da şube stoğuna girer (kabul türünde değil)
        x["cozum"] = [m for m, n in (("{} eksik KAYIP yazıldı", r["c_kayip"]), ("{} eksik kaynağa geri yazıldı", r["c_iade"]),
                                     ("{} eksik: şube yanlış saymış, stoğa eklendi", r["c_sube_saydi"]),
                                     ("{} hasarlı FİRE yazıldı", r["c_hasar_fire"]), ("{} hasarlı kaynağa geri yazıldı", r["c_hasar_iade"]),
                                     ("{} sevki aşan hasarlı dışarı yazıldı (kaynaktan hiç çıkmamıştı)", r["c_hasar_disari"]),
                                     ("{} fazla onaylandı, stoğa eklendi", r["c_fazla_onay"]), ("{} fazla reddedildi", r["c_fazla_ret"]))
                      for m in [m.format(int(n or 0))] if int(n or 0) > 0]
        if x["sevk"] and not r.get("kabul_kayit"):
            x["gec"] = bool(x["gun"] is not None and x["gun"] >= GEC_KABUL_GUN)
            bekleyen.append(x)
        elif x["sevk"] and (x["eksik"] or x["fazla"] > 0 or x["hasar"] > 0):
            fark.append(x)
    bekleyen.sort(key=lambda z: z["sevk_gunu"] or "")
    fark.sort(key=lambda z: z["sevk_gunu"] or "", reverse=True)
    return bekleyen, fark


@router.get("/yolda")
def depo_yolda(evren: Optional[str] = None):
    """Yoldakiler (sevk edildi, kabul edilmedi) + sevk ≠ kabul olanlar. GEC_KABUL_GUN'den eski olan kırmızı.
    ?evren=eski|yeni (Fable #3): 31 Ekim akşamı eski açık sevkler 1 Kasım sabahı da kapatılabilsin; deneme sevkleri önceden görülsün."""
    with db() as (conn, cur):
        depo_hazirla(cur)
        yeni_mi = evren == "yeni" if evren in ("yeni", "eski") else evren_yeni(cur)
        bekleyen, fark = yolda_listesi(cur, yeni_mi)
    return {"bekleyen": bekleyen, "fark": fark, "gec_sayi": sum(1 for x in bekleyen if x["gec"]), "gec_gun": GEC_KABUL_GUN,
            "evren": "yeni" if yeni_mi else "eski"}


class SayimBody(BaseModel):
    konum: str
    satirlar: List[dict]          # [{urun_id, sayilan}] — boş bırakılan ürün SAYILMAZ (0 sayılmaz)
    acilis: bool = False
    gun: Optional[str] = None
    evren: Optional[str] = None   # 'yeni' | 'eski' — ekran hangi katalogla sayıyorsa (ozet.evren)


@router.post("/sayim")
def depo_sayim(body: SayimBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Kör sayım → her sayılan ürün için FARK hareketi (sayılan − defter). Defter sayım ANINDAKİ haliyle karşılaştırılır."""
    with db() as (conn, cur):   # Fable/Codex: sayım ANINDAKİ defterle karşılaştırılır — geçmiş tarihli sayım yok (sayim_yaz bugün yazar)
        depo_hazirla(cur)
        if body.konum not in {k["id"] for k in _konumlar(cur)} or body.konum == "yolda":
            raise HTTPException(400, "Sayım yalnız bir şube deposunda yapılır")
        kim = merkez_aktor(cur, x_evvel_oturum)   # Codex I-1 (24 Eki): oturumsuz stok yazımı kapandı (sevk et / geri al ile aynı kapı)
        yeni = body.evren == "yeni" if body.evren in ("yeni", "eski") else evren_yeni(cur)
        if not yeni and evren_yeni(cur):
            raise HTTPException(400, "1 Kasım'dan sonra eski katalogla sayım yapılmaz — ekranda 'Yeni katalog'a geç")
        if yeni:   # Fable: merkez sayımı yeni katalog kimliğiyle (panel sayımıyla AYNI ürün kimliği)
            r = sayim_yaz(cur, konum=body.konum, satirlar=body.satirlar, kim=kim, tur="acilis" if body.acilis else "sayim")
        else:
            senkron(cur)   # Codex: aktarılmamış son kayıtlar farka girip sonra İKİNCİ kez yazılmasın
            coz = _urun_haritasi(cur)
            r = sayim_yaz(cur, konum=body.konum, satirlar=body.satirlar, kim=kim, tur="acilis" if body.acilis else "sayim",
                          ad_coz=lambda u: coz(u)[1], eski_evren=True)
    kayit = r["kayit"]
    return {"ok": True, "mesaj": f"{len(kayit)} ürün sayıldı · {sum(1 for k in kayit if k['fark'])} üründe fark yazıldı", "sayim_id": r["sayim_id"],
            "farklar": r["farklar"]}


class KabulBody(BaseModel):
    sebep: Optional[str] = None


# ── 📋 SAYIM ONAYI (8 Ara · sahip "yan yana getirse · tek tek bakılabilse · toplu onaylayarak güncellense" · Codex L4b B) ──
class SayimRedBody(BaseModel):
    sebep: str = ""


def _sayim_satir_zengin(cur, r: dict) -> dict:
    """Sayım kaydını ekranın okuyabileceği hâle getirir: ürün adı + birim + sayım anındaki defter + sayılan + fark."""
    kayit = __import__("evvel_yeni_cekirdek").json_ac(r.get("satirlar"), []) or []
    from evvel_yeni_urun_api import urun_bilgi
    _b = urun_bilgi(cur, sorted({str(k.get("urun_id")) for k in kayit if k.get("urun_id")})) if kayit else {}   # gösterim: yoksa 400 ATMAZ
    from evvel_yeni_panel_api import konum_paket_esik   # TEK kural (sayım ekranıyla aynı; merkez depoda 10 katı — adım 175d)
    satir = []
    try:
        _merkez_konum = f"depo:{_depo_sube(cur)}"   # adım 175: merkez depoda koli kuralı yok
    except HTTPException:
        _merkez_konum = None
    _f = {}
    if r.get("durum") == "bekliyor":   # adım 184: farkın ₺ karşılığı yalnız onay ekranında (uzun fark listesinde sorgu çoğalmasın)
        _f = __import__("evvel_yeni_panel_api")._fiyatlar_guvenli(cur, [str(k["urun_id"]) for k in kayit if k.get("urun_id")], r.get("is_gunu"))
    for k in kayit:
        u = _b.get(str(k.get("urun_id"))) or {}
        esik = konum_paket_esik(cur, r.get("konum") or "", u.get("birim"), u.get("sayim_ici"))
        say = k.get("sayilan")
        # 📋 adım 167 (Zafer 4 Ara: 8oz Kapak 'sayılan 12.000' paket birimli üründe TANE yazılmıştı): paket içi tane kadar ya da
        # fazlası sayıldıysa satır ŞÜPHELİ — onay ekranı kırmızı gösterir, onaylamadan önce ayrıca sorar.
        supheli = bool(esik and isinstance(say, (int, float)) and say >= esik and (k.get("fark") or 0) > 0)
        satir.append({"urun_id": k.get("urun_id"), "ad": u.get("ad") or "❔ katalogda yok", "birim": u.get("birim"),
                      "sayim_ici": u.get("sayim_ici"), "defter": k.get("defter"), "sayilan": say, "fark": k.get("fark") or 0,
                      "kismi": bool(k.get("kismi")), "supheli": supheli,
                      "tl": round((k.get("fark") or 0) * int(_f[str(k.get("urun_id"))]) / 100, 2) if _f.get(str(k.get("urun_id"))) else None,
                      "ikinci": k.get("ikinci"), "ikinci_fark": k.get("ikinci_fark"), "ikinci_kim": k.get("ikinci_kim"), "ikinci_gecerli": bool(k.get("ikinci_gecerli")),
                      "ilk": k.get("ilk"),
                      "koli_eksik": (koli_eksigi({"koli_ici": k.get("koli_ici", u.get("koli_ici"))}, r.get("konum") or "", int(k.get("fark") or 0))
                                     if not r.get("acilis") and r.get("konum") != _merkez_konum else 0),
                      "koli_ici": u.get("koli_ici")})
    satir.sort(key=lambda x: (not x["supheli"], x["fark"] == 0, -abs(x["tl"] or 0), -abs(x["fark"]), x["ad"]))   # şüpheli en üstte, sonra büyük fark
    try:
        cv = _cevrilebilir(cur, r)   # adım 176
    except Exception:  # noqa: BLE001
        cv = {}
    for x in satir:
        x["cevir"] = cv.get(str(x["urun_id"])) if x.get("koli_eksik") else None
    kon = {k["id"]: k["ad"] for k in _konumlar(cur)}
    return {"id": r["id"], "konum": r["konum"], "konum_ad": kon.get(r["konum"], r["konum"]), "is_gunu": str(r["is_gunu"]),
            "kim": r.get("kim"), "acilis": bool(r.get("acilis")), "durum": r.get("durum"), "zaman": r.get("zaman"),
            "onaylayan": r.get("onaylayan"), "onay_zaman": r.get("onay_zaman"), "red_sebep": r.get("red_sebep"),
            "tur": r.get("tur"), "satirlar": satir, "fark_adet": sum(1 for x in satir if x["fark"]), "urun_adet": len(satir),
            "supheli_adet": sum(1 for x in satir if x["supheli"]),
            "net_tl": round(sum(x["tl"] or 0 for x in satir), 2) if _f else None, "fiyatsiz": sum(1 for x in satir if x["fark"] and x["tl"] is None) if _f else 0}


def _sayim_engeli(cur, r: dict) -> Optional[str]:
    """📋 adım 167: bekleyen sayım hâlâ onaylanabilir mi? (onaylamadan ÖNCE ekranda söylensin — merkez 409'u düğmeye basınca öğreniyordu).
    Kural aynı: _sayim_gecerli_mi (tek yer). Yalnız okur."""
    if r.get("durum") != "bekliyor":
        return None
    return _sayim_gecerli_mi(cur, r, __import__("evvel_yeni_cekirdek").json_ac(r.get("satirlar"), []) or [])


@router.get("/sayim/bekleyenler")
def sayim_bekleyenler(x_evvel_oturum: Optional[str] = Header(default=None)):
    """Merkez onayı bekleyen sayımlar — ÜRÜN ÜRÜN sayılan ↔ sistem ↔ fark (sahip: "yan yana getirse ve tek tek bakılabilse")."""
    with db() as (conn, cur):
        depo_hazirla(cur)
        merkez_aktor(cur, x_evvel_oturum)
        cur.execute("SELECT * FROM ey_stok_sayim WHERE durum='bekliyor' ORDER BY zaman DESC LIMIT 40")
        return {"sayimlar": [{**_sayim_satir_zengin(cur, r), "engel": _sayim_engeli(cur, r)}
                             for r in [dict(x) for x in cur.fetchall() or []]]}


@router.get("/sayim/{sid}")
def sayim_ayrinti(sid: str, x_evvel_oturum: Optional[str] = Header(default=None)):
    with db() as (conn, cur):
        depo_hazirla(cur)
        merkez_aktor(cur, x_evvel_oturum)
        cur.execute("SELECT * FROM ey_stok_sayim WHERE id=%s", (sid,))
        r = cur.fetchone()
        if not r:
            raise HTTPException(404, "Sayım bulunamadı")
        return {**_sayim_satir_zengin(cur, dict(r)), "engel": _sayim_engeli(cur, dict(r))}


@router.post("/sayim/{sid}/onayla")
def sayim_onayla_uc(sid: str, x_evvel_oturum: Optional[str] = Header(default=None)):
    """TOPLU ONAY: sayımın bütün farkları TEK işlemde stoğa işlenir (sabitlenmiş fark — arada gelen mal silinmez)."""
    with db() as (conn, cur):
        depo_hazirla(cur)
        kim = merkez_aktor(cur, x_evvel_oturum)   # yetki kapısı yolu zaten süzer (evvel_yeni_yetki.istek_karari) — tek kapı
        return sayim_onayla(cur, sid, kim)


class CevirBody(BaseModel):
    urun_id: str


@router.post("/sayim/{sid}/tuketime-cevir")
def sayim_tuketime_cevir_uc(sid: str, body: CevirBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    with db() as (conn, cur):
        depo_hazirla(cur)
        kim = merkez_aktor(cur, x_evvel_oturum)
        return sayim_tuketime_cevir(cur, sid, body.urun_id, kim)


class IkinciBody(BaseModel):
    urun_id: str
    ikinci: bool = True


@router.post("/sayim/{sid}/ikinci-kullan")
def sayim_ikinci_kullan_uc(sid: str, body: IkinciBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    with db() as (conn, cur):
        depo_hazirla(cur)
        kim = merkez_aktor(cur, x_evvel_oturum)
        return sayim_ikinci_kullan(cur, sid, body.urun_id, body.ikinci, kim)


@router.post("/sayim/{sid}/reddet")
def sayim_reddet_uc(sid: str, body: SayimRedBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    with db() as (conn, cur):
        depo_hazirla(cur)
        kim = merkez_aktor(cur, x_evvel_oturum)   # yetki kapısı yolu zaten süzer (evvel_yeni_yetki.istek_karari) — tek kapı
        return sayim_reddet(cur, sid, kim, body.sebep)


@router.get("/sayim-farklari")
def sayim_farklari(ay: Optional[str] = None, konum: Optional[str] = None, x_evvel_oturum: Optional[str] = Header(default=None)):
    """GÜN GÜN SAYIM FARKLARI (sahip: "bir alanda sayım farklarını gün gün listelese") — iş günü → konum → ürün.
    Yalnız ONAYLANAN farklar toplamlara girer; bekleyen / reddedilen ayrı sayılır (Codex L4b 4)."""
    with db() as (conn, cur):
        depo_hazirla(cur)
        merkez_aktor(cur, x_evvel_oturum)
        ay = (ay or "")[:7]
        if not __import__("re").match(r"^\d{4}-\d{2}$", ay):
            ay = _is_gunu().strftime("%Y-%m")
        # 📋 adım 167: panelin günlük açılış/kapanış tezgah sayımı (düşüş = TÜKETİM) burada değil — "eksik" diye görünüyordu
        kos, par = ["yeni", "to_char(is_gunu, 'YYYY-MM') = %s", "COALESCE(tur, '') <> 'gunluk'"], [ay]
        if konum:
            kos.append("konum = %s")
            par.append(konum)
        cur.execute("SELECT * FROM ey_stok_sayim WHERE " + " AND ".join(kos) + " ORDER BY is_gunu DESC, zaman DESC LIMIT 400", par)
        hepsi = [{**_sayim_satir_zengin(cur, r), "engel": _sayim_engeli(cur, r)} for r in [dict(x) for x in cur.fetchall() or []]]
        gunler = {}
        for x in hepsi:
            g = gunler.setdefault(x["is_gunu"], {"gun": x["is_gunu"], "sayimlar": [], "arti": 0, "eksi": 0, "bekleyen": 0})
            g["sayimlar"].append(x)
            if x["durum"] == "bekliyor":
                g["bekleyen"] += 1
            elif x["durum"] == "onaylandi":
                g["arti"] += sum(y["fark"] for y in x["satirlar"] if y["fark"] > 0)
                g["eksi"] += sum(-y["fark"] for y in x["satirlar"] if y["fark"] < 0)
        return {"ay": ay, "gunler": sorted(gunler.values(), key=lambda x: x["gun"], reverse=True),
                "konumlar": [{"id": k["id"], "ad": k["ad"]} for k in _konumlar(cur) if k["id"].startswith(("depo:", "bar:"))]}


def _merkez_kabul_bir(cur, yid: str, kim: str, sebep: Optional[str], *, hedef_sube: Optional[str] = None) -> str:
    """Bir sevk kalemini merkez adına kabul eder. Dönen: 'yazildi' | 'zaten_sube' | 'zaten_merkez'.
    Çağıran konum kilidini ALMIŞ olmalı (F2: konum ÖNCE, kalem SONRA); kalem kilidini bu fonksiyon alır."""
    on = _on_ek(yid)
    hedef_sube = hedef_sube or _hedef_sube(cur, yid)
    if not hedef_sube:
        raise HTTPException(404, "Sevkin hedef şubesi bulunamadı")
    _bag_kilidi(cur, yid)
    cur.execute("SELECT * FROM ey_stok_hareket WHERE kaynak_ref=%s AND NOT iptal", (f"{on}:sevk",))
    sv = cur.fetchone()
    if not sv:
        raise HTTPException(404, "Sevk bulunamadı")
    sv = dict(sv)
    cur.execute("SELECT 1 FROM ey_stok_hareket WHERE kaynak_ref=%s AND NOT iptal", (f"{on}:kabul",))
    if cur.fetchone():
        return "zaten_sube"
    n = _yaz(cur, [(f"{on}:merkez_kabul", "kabul", sv["urun_id"], sv["urun_ad"], sv["adet"], "yolda", f"depo:{hedef_sube}",
                    _is_gunu(), _simdi_tr(), kim, "Merkez adına kabul (şube kabul ederse onun adedi geçer)"
                    + (f" · {sebep}" if sebep else ""), yid)], yeni=bool(sv.get("yeni")))   # Fable: sevkin evreni
    if not n:
        return "zaten_merkez"
    if sv.get("yeni"):
        _gununde_tuket(cur, _urun_bilgi1(cur, sv["urun_id"]), kaynak_ref=f"{on}:merkez_kabul", urun_id=sv["urun_id"], urun_ad=sv["urun_ad"],
                       adet=int(sv["adet"]), konum=f"depo:{hedef_sube}", kim=kim, bag=yid, gun=_is_gunu())
    return "yazildi"


@router.post("/yolda/{yid}/merkez-kabul")
def merkez_kabul(yid: str, body: KabulBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Fable: şube kabulü unutursa sevk sonsuza dek 'yolda' kalmasın — merkez, sevk adediyle kabul eder (iz: merkez adına).
    Şube sonradan kabul ederse aynı kayıt kimliği olduğu için İKİNCİ kez yazılmaz."""
    with db() as (conn, cur):
        depo_hazirla(cur)
        kim = merkez_aktor(cur, x_evvel_oturum)   # Codex I-1 (24 Eki): oturumsuz stok yazımı kapandı (sevk et / geri al ile aynı kapı)
        hedef_sube = _hedef_sube(cur, yid)
        if not hedef_sube:
            raise HTTPException(404, "Sevkin hedef şubesi bulunamadı")
        _konum_kilidi(cur, f"depo:{hedef_sube}")   # Fable F2: konum kilidi ÖNCE, sevk kilidi SONRA (her uçta aynı sıra)
        if _parti_id(yid):
            cur.execute("SELECT iptal FROM ey_sevk_parti WHERE id=%s", (_parti_id(yid),))
            if dict(cur.fetchone() or {"iptal": True})["iptal"]:
                raise HTTPException(409, "Bu paket geri alınmış")
        d = _merkez_kabul_bir(cur, yid, kim, body.sebep, hedef_sube=hedef_sube)
    if d == "zaten_sube":
        raise HTTPException(409, "Şube bu sevki zaten kabul etmiş")
    if d == "zaten_merkez":
        raise HTTPException(409, "Bu sevk zaten merkez adına kabul edilmiş")
    return {"ok": True, "mesaj": "Merkez adına kabul edildi"}


@router.post("/sevk/{parti_id}/merkez-kabul")
def merkez_kabul_paket(parti_id: str, body: KabulBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    """adım 165 (sahip "kafası karışıyor" · Codex L4b b): PAKETİN tamamını merkez adına kabul eder — 20 ürünlük pakette
    20 ayrı tıklama + 20 onay penceresi yerine TEK karar. Şubenin bu arada kendisi kabul ettiği kalem HATA DEĞİL: atlanır
    ve sonuçta sayısı söylenir. Gerçek hatada (paket iptali · sevk satırı yok) işlemin tamamı geri alınır (tek işlem)."""
    with db() as (conn, cur):
        depo_hazirla(cur)
        kim = merkez_aktor(cur, x_evvel_oturum)
        _sevk_hazirla(cur)
        cur.execute("SELECT hedef, iptal, kalemler FROM ey_sevk_parti WHERE id=%s", (parti_id,))
        p = cur.fetchone()
        if not p:
            raise HTTPException(404, "Paket bulunamadı")
        p = dict(p)
        if p["iptal"]:
            raise HTTPException(409, "Bu paket geri alınmış")
        _konum_kilidi(cur, f"depo:{p['hedef']}")   # F2: konum ÖNCE (paketin tamamı aynı hedefe gider)
        cur.execute("SELECT iptal FROM ey_sevk_parti WHERE id=%s", (parti_id,))   # Codex L6-165 🟡: kilitten SONRA tekrar bak —
        if dict(cur.fetchone() or {"iptal": True})["iptal"]:   # arada iptal tamamlandıysa 404 değil doğru 409 dönsün
            raise HTTPException(409, "Bu paket geri alınmış")
        say = {"yazildi": 0, "zaten_sube": 0, "zaten_merkez": 0}
        for i in range(len(p["kalemler"] or [])):   # kalem İNDEKS sırası (sevk_iptal · panel depodan_kabul ile AYNI sıra → kilit sırası tek)
            say[_merkez_kabul_bir(cur, f"sevk:{parti_id}:{i}", kim, body.sebep, hedef_sube=p["hedef"])] += 1
    parca = [m for m, n in (("{} ürün merkez adına kabul edildi", say["yazildi"]),
                            ("{} ürünü şube zaten kabul etmişti", say["zaten_sube"]),
                            ("{} ürün zaten merkez adına kabul edilmişti", say["zaten_merkez"]))
             for m in [m.format(n)] if n]
    return {"ok": True, "yazildi": say["yazildi"], "atlanan": say["zaten_sube"] + say["zaten_merkez"],
            "mesaj": " · ".join(parca) or "Kabul edilecek kalem yok"}


class FarkCozBody(BaseModel):
    karar: str                 # eksik: 'kayip' | 'iade' | 'sube_saydi' (B26) · fazla: 'fazla_onay' | 'fazla_ret' · hasarlı: 'hasar_fire' | 'hasar_iade'
    not_: Optional[str] = None


def _fark_hesapla(satirlar) -> dict:
    """adım 165 — KARAR BEKLEYEN fark TEK KURAL {eksik, hasar, fazla}. Girdi: kalemin iptal olmayan hareketleri
    [{tur, adet}]. fark_coz'un kendi kapıları ve kapanış mesajı bunu kullanır; yolda_listesi aynı formülü BÜTÜN
    kalemler için tek SQL'de toplar (Codex L6-165 🟡: formül iki yerde — ikisi de bu tanımı izler)."""
    def t(*turler):
        return sum(int(h["adet"]) for h in satirlar if h["tur"] in turler)
    return {"eksik": max(0, t("sevk") - t("kabul") - t("kayip", "iade_geri") - t("hasar")),
            "hasar": max(0, t("hasar") - t("hasar_fire", "hasar_iade")),
            "fazla": max(0, t("fazla_kabul") - t("fazla_onay", "fazla_ret"))}


def _kalem_fark(cur, bag: str) -> dict:
    """_fark_hesapla'nın veritabanından okuyan hâli (karar yazıldıktan SONRA kalanı söylemek için)."""
    cur.execute("SELECT tur, adet FROM ey_stok_hareket WHERE bag=%s AND NOT iptal", (bag,))
    return _fark_hesapla([dict(r) for r in cur.fetchall() or []])


@router.post("/yolda/{yid}/fark-coz")
def fark_coz(yid: str, body: FarkCozBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Sevk ≠ kabul çözümü (Fable): EKSİK (yolda kalan) → kayıp ya da kaynağa iade; FAZLA (askıda) → onay (şubeye) ya da ret."""
    with db() as (conn, cur):
        depo_hazirla(cur)
        kim = merkez_aktor(cur, x_evvel_oturum)   # Codex I-1 (24 Eki): oturumsuz stok yazımı kapandı (sevk et / geri al ile aynı kapı)
        cur.execute("SELECT DISTINCT kaynak, hedef FROM ey_stok_hareket WHERE bag=%s AND NOT iptal", (yid,))
        _konum_kilidi(cur, *{k for r in cur.fetchall() or [] for k in (dict(r)["kaynak"], dict(r)["hedef"])})   # F2 sıra
        _bag_kilidi(cur, yid)   # Codex #5: aynı anda iki çözüm çift yazmasın — kilit altında yeniden hesaplanır
        cur.execute("""SELECT tur, urun_id, urun_ad, adet, kaynak, hedef, yeni FROM ey_stok_hareket WHERE bag=%s AND NOT iptal""", (yid,))
        hs = [dict(x) for x in cur.fetchall() or []]
        if not hs:
            raise HTTPException(404, "Sevk bulunamadı")
        sev = next((h for h in hs if h["tur"] == "sevk"), None)
        F = _fark_hesapla(hs)   # adım 165: açık fark TEK KURALDAN (eksik / hasar / fazla) — üç ayrı hesap yoktu artık
        hasar, fazla = F["hasar"], F["fazla"]
        on = _on_ek(yid)
        hedef = next((h["hedef"] for h in hs if h["tur"] == "kabul"), None)
        u, ua = hs[0]["urun_id"], hs[0]["urun_ad"]
        ek = f" · {body.not_}" if body.not_ else ""
        if body.karar in ("kayip", "iade"):
            if not any(h["tur"] == "kabul" for h in hs):   # Codex S1 #4: önce kabul (şube ya da merkez adına) — sonra kalan eksik kapanır
                raise HTTPException(400, "Önce kabul edilmeli (şube ya da merkez adına) — sonra eksik kapatılır")
            kalan = F["eksik"]
            if kalan <= 0:
                raise HTTPException(400, "Yolda kalan eksik yok")
            row = (f"{on}:coz:{body.karar}:{uuid.uuid4().hex[:6]}", "kayip" if body.karar == "kayip" else "iade_geri", u, ua, kalan, "yolda",
                   "dışarı:kayip" if body.karar == "kayip" else (sev or {}).get("kaynak"), _is_gunu(), _simdi_tr(), kim,
                   ("Eksik geldi → KAYIP" if body.karar == "kayip" else "Eksik geldi → kaynağa geri") + ek, yid)
        elif body.karar == "sube_saydi":   # B26 (Fable 22 Eki): şube eksik saydı, gerçekte TAM geldi → kalan şube stoğuna (kabul satırı)
            if not hedef:
                raise HTTPException(400, "Önce kabul edilmeli (şube ya da merkez adına)")
            kalan = F["eksik"]
            if kalan <= 0:
                raise HTTPException(400, "Yolda kalan eksik yok")
            row = (f"{on}:coz:sube_saydi:{uuid.uuid4().hex[:6]}", "kabul", u, ua, kalan, "yolda", hedef, _is_gunu(), _simdi_tr(), kim,
                   "Eksik geldi → ŞUBE YANLIŞ SAYDI (merkez: tam geldi)" + ek, yid)
        elif body.karar in ("fazla_onay", "fazla_ret"):
            if fazla <= 0 or not hedef:
                raise HTTPException(400, "Askıda fazla yok")
            row = (f"{on}:coz:{body.karar}:{uuid.uuid4().hex[:6]}", body.karar, u, ua, fazla, "askida",
                   hedef if body.karar == "fazla_onay" else "dışarı:bilinmeyen", _is_gunu(), _simdi_tr(), kim,
                   ("Fazla kabul ONAYLANDI → şube stoğuna" if body.karar == "fazla_onay" else "Fazla kabul REDDEDİLDİ (birim hatası)") + ek, yid)
        elif body.karar in ("hasar_fire", "hasar_iade"):   # sahip P3: hasarlı gelen askıda → merkez karar verir
            if hasar <= 0:
                raise HTTPException(400, "Askıda hasarlı yok")
            row = (f"{on}:coz:{body.karar}:{uuid.uuid4().hex[:6]}", body.karar, u, ua, hasar, "askida",
                   "dışarı:fire" if body.karar == "hasar_fire" else (sev or {}).get("kaynak"), _is_gunu(), _simdi_tr(), kim,
                   ("Hasarlı geldi → FİRE" if body.karar == "hasar_fire" else "Hasarlı geldi → kaynağa geri") + ek, yid)
        else:
            raise HTTPException(400, "karar: kayip | iade | sube_saydi | fazla_onay | fazla_ret | hasar_fire | hasar_iade")
        if not row[6]:
            raise HTTPException(400, "Sevkin kaynağı bulunamadı")
        satirlar = [row]
        if body.karar == "hasar_iade":   # Fable 2.tur #1: sevki AŞAN hasarlı kaynaktan hiç çıkmadı → o kısım kaynağa değil dışarıya
            hy = sum(h["adet"] for h in hs if h["tur"] == "hasar" and h["kaynak"] == "yolda")
            once = sum(h["adet"] for h in hs if h["tur"] in ("hasar_fire", "hasar_iade"))
            kp = max(0, min(hasar, hy - once))
            satirlar = ([row[:4] + (kp,) + row[5:]] if kp else []) +                 ([(row[0] + ":fazla", row[1], u, ua, hasar - kp, "askida", "dışarı:bilinmeyen") + row[7:]] if hasar - kp else [])
        _yaz(cur, satirlar, yeni=bool(hs[0].get("yeni")))   # Fable: çözüm sevkin evreninde (aksi hâlde yeni evrende sevk hep 'yolda')
        if body.karar in ("fazla_onay", "sube_saydi") and hs[0].get("yeni"):   # B26: şubeye giren kabul ile aynı kural
            _gununde_tuket(cur, _urun_bilgi1(cur, u), kaynak_ref=row[0], urun_id=u, urun_ad=ua, adet=row[4], konum=hedef, kim=kim, bag=yid,
                           gun=_is_gunu())
        # adım 165 (Codex L4b a): "Fark çözüldü" demek yetmiyordu — aynı kalemin BAŞKA farkı varsa iş bitmemiştir, söylensin
        k = _kalem_fark(cur, yid)
        kalanlar = [m for m, n in (("{} eksik", k["eksik"]), ("{} hasarlı", k["hasar"]), ("{} fazla", k["fazla"]))
                    for m in [m.format(n)] if n > 0]
    KAPANAN = {"kayip": "Eksik kayıp yazıldı", "iade": "Eksik kaynak stoğuna geri yazıldı", "sube_saydi": "Eksik kapandı (şube yanlış saymış)",
               "fazla_onay": "Fazla onaylandı", "fazla_ret": "Fazla reddedildi", "hasar_fire": "Hasar fire yazıldı",
               "hasar_iade": "Hasar kaynak stoğuna geri yazıldı"}
    return {"ok": True, "mesaj": KAPANAN.get(body.karar, "Fark çözüldü")
            + (f" · bu üründe hâlâ {' · '.join(kalanlar)} için karar bekleniyor" if kalanlar else " · bu üründe fark kalmadı ✓")}


# ═══════════════════════ 🚚 SEVK ET ⇄ DEPODAN GELEN (Basamak 5 — sahip P1–P4 + Fable/Codex 20 Eki) ═══════════════════════
# Başlık = Depo'nun KENDİ küçük tablosu `ey_sevk_parti` (merkez sevki bir şube olayı değil; Sipariş sonra parti_id'ye bağlanır).
# Satırlar = mevcut ey_stok_hareket: her ÜRÜN ayrı satır, bag = sevk:{parti}:{i} (/yolda, fark çöz, merkez kabul tek-ürün varsayar).
# Ref ailesi `sevk:` — eski köprünün `yolda:` ailesinden ayrı (Codex #4 / Fable F1: köprü iptali yeni satıra dokunmasın).
def _sevk_hazirla(cur) -> None:
    """Çağıranın işleminde, savepoint + lock_timeout; YALNIZ eksikse kurar (19 Eki dersi: ayrı bağlantıda DDL yok).
    Codex S1 #2: süreç bayrağı TUTULMAZ — aynı işlemde kurulup 4xx ile geri alınan tablo bayrağı yalan söyletirdi; her çağrı to_regclass."""
    depo_hazirla(cur)
    if not __import__("evvel_yeni_cekirdek").tablo_var(cur, "ey_sevk_parti"):
        try:
            with savepoint(cur, "sp_ey_sevk_hazirla"):
                _onceki_lt = __import__("evvel_yeni_cekirdek").lock_timeout_ayarla(cur, "3s")
                cur.execute("""CREATE TABLE IF NOT EXISTS ey_sevk_parti (
                    id TEXT PRIMARY KEY, kaynak TEXT NOT NULL, hedef TEXT NOT NULL, kim TEXT, istek_id TEXT UNIQUE, notu TEXT,
                    is_gunu DATE NOT NULL, kalemler JSONB NOT NULL DEFAULT '[]'::jsonb, iptal BOOLEAN NOT NULL DEFAULT FALSE,
                    iptal_kim TEXT, iptal_zaman TIMESTAMPTZ, iptal_sebep TEXT, zaman TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
                cur.execute("CREATE INDEX IF NOT EXISTS idx_ey_sevk_parti_hedef ON ey_sevk_parti (hedef, iptal)")
                __import__("evvel_yeni_cekirdek").lock_timeout_ayarla(cur, _onceki_lt)   # çağıranın değeri geri (Fable D4-4)
        except Exception:  # noqa: BLE001
            log.warning("sevk partisi tablosu kurulamadı", exc_info=True)
            raise HTTPException(503, "Depo hazırlanıyor — birkaç saniye sonra tekrar dene")


def _var_tablo(cur, ad: str) -> bool:
    return __import__("evvel_yeni_cekirdek").tablo_var(cur, ad)   # çekirdek (F#14)


def _on_ek(bag: str) -> str:
    """Satır ref öneki: yeni sevk = bag'in kendisi (sevk:{parti}:{i}); eski aktarım = yolda:{stok_yolda id}."""
    return bag if str(bag).startswith("sevk:") else f"yolda:{bag}"


def _parti_id(bag: str) -> Optional[str]:
    p = str(bag).split(":")
    return p[1] if len(p) >= 3 and p[0] == "sevk" else None


def _parti_hedefleri(cur) -> dict:
    """{bag: hedef_sube} — yeni sevkler parti başlığından (tablo yoksa boş)."""
    if not _var_tablo(cur, "ey_sevk_parti"):
        return {}
    cur.execute("""SELECT h.bag, p.hedef FROM ey_stok_hareket h JOIN ey_sevk_parti p ON h.bag LIKE 'sevk:' || p.id || ':%'
                    WHERE h.tur='sevk' AND h.bag LIKE 'sevk:%'""")
    return {dict(r)["bag"]: dict(r)["hedef"] for r in cur.fetchall() or []}


def _hedef_sube(cur, bag: str) -> Optional[str]:
    pid = _parti_id(bag)
    if pid:
        if not _var_tablo(cur, "ey_sevk_parti"):
            return None
        cur.execute("SELECT hedef FROM ey_sevk_parti WHERE id=%s", (pid,))
        r = cur.fetchone()
        return dict(r)["hedef"] if r else None
    ar = __import__("evvel_yeni_cekirdek").arsiv_oku(cur, "depo", "eski_hedef")   # D5: 1 Kasım son aktarımından sonra arşivden
    if ar is not None:
        return ar.get(bag)
    try:   # eski aktarım (kesimde silinir)
        with savepoint(cur, "sp_dp_hedef_eski"):
            cur.execute("SELECT sube_id::text AS hedef FROM stok_yolda WHERE id=%s", (bag,))
            r = cur.fetchone()
            return dict(r)["hedef"] if r else None
    except Exception:  # noqa: BLE001
        return None


def _bag_kilidi(cur, bag: str) -> None:
    """Sevk kalemi kilidi — Fable F2: HER uçta konum kilidinden SONRA alınır."""
    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("ey_sevk_bag:" + str(bag),))


def _urun_bilgi1(cur, urun_id) -> dict:
    from evvel_yeni_urun_api import urun_bilgi
    return urun_bilgi(cur, [str(urun_id)]).get(str(urun_id)) or {}



def _not_denetle(notu: Optional[str]) -> None:
    """B48 (Fable 22 Eki): sevk notu şube panelinde görünür → adet/sayı yazılamaz (kör sayım delinmesin). Tarih (22.10) serbest."""
    t = re.sub(r"\b\d{1,2}\.\d{1,2}(\.\d{2,4})?\b", "", notu or "")
    if re.search(r"\d", t):
        raise HTTPException(400, "Nota adet/sayı yazma — şube görür (kör sayım). Tarih (22.10) yazılabilir.")


def sevk_istekle(cur, istek_id: str) -> Optional[dict]:
    """PUBLIC (Codex I-3, 24 Eki): bu istek kimliğiyle yazılmış paket — {parti_id, kalem, iptal} ya da None. 'Yola çıkar' tekrarı önceki
    başarıyı döndürebilsin (sipariş Depo tablosuna uzanmasın)."""
    if not _var_tablo(cur, "ey_sevk_parti"):
        return None
    cur.execute("SELECT id, kalemler, iptal FROM ey_sevk_parti WHERE istek_id=%s", (str(istek_id),))
    r = cur.fetchone()
    return {"parti_id": dict(r)["id"], "kalem": len(dict(r)["kalemler"] or []), "iptal": bool(dict(r)["iptal"])} if r else None


def sevk_yaz(cur, *, kaynak_sube: str, hedef_sube: str, kalemler: List[dict], kim: str, istek_id: str,
             notu: Optional[str] = None, gun: Optional[date] = None) -> dict:
    """PUBLIC (merkez Sevk et · ileride Tema paneli 'Yola çıkar'): bir paket (parti) sevk eder. kalemler [{urun_id, adet}].
    Aynı istek_id + aynı içerik → tekrar (ikinci kez yazılmaz); aynı istek_id farklı içerik → 409.
    Eksi bakiye ENGELLENMEZ (sahip P2) — sonuçta 'eksi' listesi döner, Bekleyen işler'de türetilir."""
    _sevk_hazirla(cur)
    from evvel_yeni_tanim_api import subeler as _ey_subeler
    aktif = {s["id"] for s in _ey_subeler(cur)}
    if kaynak_sube not in aktif or hedef_sube not in aktif:
        raise HTTPException(400, "Şube bulunamadı")
    if kaynak_sube == hedef_sube:
        raise HTTPException(400, "Kaynak ile hedef aynı şube olamaz")
    _not_denetle(notu)
    istek_id = __import__("evvel_yeni_cekirdek").istek_dogrula(istek_id)   # TEK kural (F#15)
    if any(isinstance(k, dict) and k.get("miktar") is not None for k in kalemler or []):
        # adım 181: birimli sevk ("3 koli + 4 adet") → sayım birimi TEK çevrimde (urun_api.miktar_cevir); ekran hesaplamaz
        from evvel_yeni_urun_api import urun_bilgi as _ub, satir_miktari as _sm
        _bil = _ub(cur, [k.get("urun_id") for k in kalemler if k.get("miktar") is not None], kilit=True)   # Codex P1-3
        # Codex P2-1: orijinal satır gider — eski 'adet' ile birimli miktar çelişirse 400 (eskiden adet silinip yok sayılıyordu)
        kalemler = [({k_: v for k_, v in k.items() if k_ != "miktar"} | {"adet": _sm(_bil[str(k["urun_id"])], k, "adet")})
                    if k.get("miktar") is not None and str(k.get("urun_id")) in _bil else k for k in kalemler]
        if any(isinstance(k, dict) and k.get("miktar") is not None for k in kalemler):
            raise HTTPException(400, "Sevk edilen ürün katalogda yok — sayfayı yenile")
    top, _ = kalem_topla(kalemler, birim="pakette")   # Sipariş ile TEK kalem kuralı (F#22) — adet kabul üst sınırıyla aynı
    b = _ey_urun_dogrula(cur, list(top))
    pasta = [b[u]["ad"] for u in top if __import__("evvel_yeni_urun_api").gununde_tuketilir(b[u])]
    if pasta:   # sahip (20 Eki): pastane her şubeye DOĞRUDAN getirir — pasta sevk edilmez (girişte tüketildi; çift gider olmasın)
        raise HTTPException(400, f"Pasta sevk edilmez — pastane şubeye doğrudan getirir: {', '.join(pasta[:3])}")
    sira = sorted(top.items(), key=lambda kv: b[kv[0]]["ad"])
    ozet = [{"urun_id": u, "ad": b[u]["ad"], "adet": a} for u, a in sira]
    _konum_kilidi(cur, f"depo:{kaynak_sube}")
    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("ey_sevk_istek:" + str(istek_id),))
    cur.execute("SELECT id, kaynak, hedef, kalemler, iptal FROM ey_sevk_parti WHERE istek_id=%s", (str(istek_id),))
    r = cur.fetchone()
    if r:
        r = dict(r)
        ayni = r["kaynak"] == kaynak_sube and r["hedef"] == hedef_sube and \
            sorted((k["urun_id"], k["adet"]) for k in (r["kalemler"] or [])) == sorted((k["urun_id"], k["adet"]) for k in ozet)
        if not ayni:
            raise HTTPException(409, "Bu istek başka içerikle zaten gönderilmiş — sayfayı yenile")
        return {"parti_id": r["id"], "tekrar": True, "kalem": len(ozet), "eksi": [], "kalemler": r["kalemler"] or []}
    pid = uuid.uuid4().hex[:12]
    g = gun or _is_gunu()
    cur.execute("""INSERT INTO ey_sevk_parti (id, kaynak, hedef, kim, istek_id, notu, is_gunu, kalemler)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s::jsonb)""",
                (pid, kaynak_sube, hedef_sube, kim, str(istek_id), (notu or "").strip()[:300] or None, g, json.dumps(ozet, ensure_ascii=False)))
    for i, x in enumerate(ozet):
        bag = f"sevk:{pid}:{i}"
        hareket_yaz(cur, kaynak_ref=f"{bag}:sevk", tur="sevk", urun_id=x["urun_id"], urun_ad=x["ad"], adet=x["adet"],
                    kaynak=f"depo:{kaynak_sube}", hedef="yolda", kim=kim, bag=bag, gun=g,
                    aciklama=(notu or "").strip()[:200] or None)
    B = _bakiyeler(cur, yeni=True)
    eksi = [x["ad"] for x in ozet if B.get((x["urun_id"], f"depo:{kaynak_sube}"), 0) < 0]
    return {"parti_id": pid, "tekrar": False, "kalem": len(ozet), "eksi": eksi, "kalemler": ozet}   # sıralı — i = paket kalem indeksi


def _giris_izi_yaz(izi: Optional[dict]) -> str:
    """'3 koli × 12 + 0' — personelin yazdığı HÂLİ (hesabı değil). Bozuk / eksik iz sessizce atlanır, kabul durmaz."""
    try:
        if not isinstance(izi, dict):
            return ""
        if isinstance(izi.get("giris"), list):   # adım 181: birimli giriş [{birim, adet}] — "2 koli + 3 adet"
            p_ = [f"{int(x['adet'])} {str(x['birim'])[:12]}" for x in izi["giris"][:4]
                  if isinstance(x, dict) and isinstance(x.get("adet"), int) and not isinstance(x.get("adet"), bool) and x["adet"] >= 0]
            return f" · giriş: {' + '.join(p_)}" if p_ else ""
        ham = [izi.get("koli"), izi.get("koli_ici"), izi.get("tek") or 0]
        # L6 P2 (Codex): eksi / kesirli / metin değer "geçerli iz" gibi yazılmasın — incelemenin kanıtı bozulur
        if any(isinstance(x, bool) or not isinstance(x, (int, float)) or float(x) != int(x) or int(x) < 0 for x in ham):
            return ""
        k, ki, tek = int(ham[0]), int(ham[1]), int(ham[2])
        if k <= 0 or ki <= 1 or k > 99999 or ki > 99999 or tek > 99999:
            return ""
        return f" · giriş: {k} koli × {ki}" + (f" + {tek}" if tek else "")
    except Exception:  # noqa: BLE001 — iz yazılamazsa kabul yine yazılır
        return ""


def kabul_yaz(cur, *, bag: str, sayilan: int, hasarli: int = 0, kim: str, gun: Optional[date] = None,
              beklenen_hedef: Optional[str] = None, giris_izi: Optional[dict] = None) -> dict:
    """PUBLIC (panel Depodan gelen): bir sevk kaleminin KÖR sayımla kabulü. sayılan = sağlam gelen; 0 da GERÇEK kayıttır ("hiç gelmedi").
    · kabul = min(sağlam, sevk − hasarlı) yolda → depo:hedef · fazlası → askıda (fazla_kabul) · hasarlı (sahip P3) → askıda (hasar)
    · merkez daha önce adına kabul ettiyse o iptal edilir (şubenin adedi geçer) · aynı adet ikinci kez → tekrar; farklı → 409."""
    _sevk_hazirla(cur)
    if not str(bag).startswith("sevk:"):
        raise HTTPException(400, "Bu paket eski sistemden — merkez Yoldakiler'den kapatır")
    sayilan, hasarli = adet_oku(sayilan, "Sayılan"), adet_oku(hasarli, "Hasarlı")   # sevkle AYNI üst sınır (F#17: 99.999 ↔ 100.000)
    pid = _parti_id(bag)
    cur.execute("SELECT hedef, iptal FROM ey_sevk_parti WHERE id=%s", (pid,))
    p = cur.fetchone()
    if not p or dict(p)["iptal"]:
        raise HTTPException(404, "Paket bulunamadı ya da merkez iptal etti")
    hedef = dict(p)["hedef"]
    if beklenen_hedef and beklenen_hedef != hedef:
        raise HTTPException(403, "Bu paket başka şubeye gönderilmiş")
    _konum_kilidi(cur, f"depo:{hedef}")   # F2: konum ÖNCE
    _bag_kilidi(cur, bag)                  # F2: kalem SONRA
    cur.execute("SELECT * FROM ey_stok_hareket WHERE kaynak_ref=%s AND NOT iptal", (f"{bag}:sevk",))
    sv = cur.fetchone()
    if not sv:
        raise HTTPException(404, "Sevk satırı bulunamadı")
    sv = dict(sv)
    S = int(sv["adet"])
    h = min(hasarli, S)            # sevkten karşılanan hasarlı
    hf = hasarli - h               # sevki aşan hasarlı → yine HASAR (askıda; sağlam fazlaya karışmaz)
    kab = min(sayilan, S - h)
    fazla = sayilan - kab          # yalnız SAĞLAM fazla
    sonuc = {"kabul": kab, "eksik": max(0, S - kab - h), "hasar": h + hf, "fazla": fazla}
    cur.execute("""SELECT kaynak_ref, adet FROM ey_stok_hareket WHERE kaynak_ref = ANY(%s) AND NOT iptal""",
                ([f"{bag}:kabul", f"{bag}:hasar", f"{bag}:hasar_fazla", f"{bag}:fazla"],))
    var = {dict(r)["kaynak_ref"]: int(dict(r)["adet"]) for r in cur.fetchall() or []}
    if f"{bag}:kabul" in var:   # tekrar mı? adetlerden türet (açıklama metnine bakılmaz)
        if (var[f"{bag}:kabul"], var.get(f"{bag}:hasar", 0) + var.get(f"{bag}:hasar_fazla", 0), var.get(f"{bag}:fazla", 0)) == (kab, h + hf, fazla):
            return {"tekrar": True, **sonuc}
        raise HTTPException(409, "Bu ürün zaten kabul edildi — düzeltme merkezde (fark çöz)")
    cur.execute("SELECT 1 FROM ey_stok_hareket WHERE bag=%s AND NOT iptal AND tur IN ('kayip','iade_geri') LIMIT 1", (bag,))
    if cur.fetchone():
        raise HTTPException(409, "Merkez bu kalemi kapattı — düzeltme merkezde")
    g = gun or _is_gunu()
    ts = _simdi_tr()
    cur.execute("SELECT zaman FROM ey_stok_hareket WHERE kaynak_ref=%s AND NOT iptal", (f"{bag}:merkez_kabul",))
    mk = cur.fetchone()
    if mk:   # Codex 2.tur: merkez adına kabulden SONRA şube deposu bu ürünle sayıldıysa stok kesinleşti — şube adedi geçmez
        cur.execute("""SELECT 1 FROM ey_stok_sayim WHERE yeni AND konum=%s AND zaman > %s AND satirlar @> %s::jsonb LIMIT 1""",
                    (f"depo:{hedef}", dict(mk)["zaman"], json.dumps([{"urun_id": str(sv["urun_id"])}])))
        if cur.fetchone():
            raise HTTPException(409, "Merkez bu ürünü adına kabul etti ve depo sayıldı — fark varsa merkez çözer")
    cur.execute("""UPDATE ey_stok_hareket SET iptal=TRUE, iptal_sebep='şube kendisi kabul etti (onun adedi geçer)'
                    WHERE kaynak_ref=%s AND NOT iptal""", (f"{bag}:merkez_kabul",))
    if cur.rowcount:   # merkez adına kabulün gününde tüketimi de geri alınır
        cur.execute("UPDATE ey_stok_hareket SET iptal=TRUE, iptal_sebep='merkez kabulü geri alındı' WHERE kaynak_ref=%s AND NOT iptal",
                    (f"{bag}:merkez_kabul:gununde",))
    # adım 179 (Codex L4b): personelin NE SAYDIĞI kaybolmasın — "3 koli × 12 + 0" girişi hesaplanan adetle birlikte ize yazılır.
    # Fark incelenirken "36 mı yazdı, 3 koli mi saydı" sorusu bir daha sorulmaz. Yeni tablo yok; defterdeki açıklama alanı.
    satir = [(f"{bag}:kabul", "kabul", sv["urun_id"], sv["urun_ad"], kab, "yolda", f"depo:{hedef}", g, ts, kim,
              f"Şube kör sayımla kabul [sayılan {sayilan} · hasarlı {hasarli}]" + _giris_izi_yaz(giris_izi), bag)]
    if h:
        satir.append((f"{bag}:hasar", "hasar", sv["urun_id"], sv["urun_ad"], h, "yolda", "askida", g, ts, kim,
                      "Hasarlı geldi — merkez karar verecek (fire / iade)", bag))
    if hf:
        satir.append((f"{bag}:hasar_fazla", "hasar", sv["urun_id"], sv["urun_ad"], hf, "dışarı:bilinmeyen", "askida", g, ts, kim,
                      f"Sevkten fazla HASARLI geldi ({hf}) — merkez karar verecek", bag))
    if fazla:
        satir.append((f"{bag}:fazla", "fazla_kabul", sv["urun_id"], sv["urun_ad"], fazla, "dışarı:bilinmeyen", "askida", g, ts, kim,
                      f"Sevkten fazla geldi ({fazla}) — merkez doğrular", bag))
    _yaz(cur, satir, yeni=True)   # 0 kabul de yazılır (hareket_yaz adet>0 ister — bilerek _yaz)
    if kab:
        _gununde_tuket(cur, _urun_bilgi1(cur, sv["urun_id"]), kaynak_ref=f"{bag}:kabul", urun_id=sv["urun_id"], urun_ad=sv["urun_ad"],
                       adet=kab, konum=f"depo:{hedef}", kim=kim, bag=bag, gun=g)
    return {"tekrar": False, **sonuc}


def sevk_iptal(cur, *, parti_id: str, kim: str, sebep: str) -> dict:
    """PUBLIC (merkez): paketin tamamını geri alır. Fable F5: herhangi bir kalem kabul/hasar/fazla aldıysa 409 (yarım iptal yok →
    fark çöz). hareket_iptal'in 'sonradan sayıldıysa satır kalır' kuralı geçerli — kalan ürünler döner."""
    _sevk_hazirla(cur)
    cur.execute("SELECT kaynak, hedef, iptal, kalemler FROM ey_sevk_parti WHERE id=%s", (parti_id,))
    p = cur.fetchone()
    if not p:
        raise HTTPException(404, "Paket bulunamadı")
    p = dict(p)
    if p["iptal"]:
        return {"tekrar": True, "kalan": []}
    _konum_kilidi(cur, f"depo:{p['kaynak']}", f"depo:{p['hedef']}")
    baglar = [f"sevk:{parti_id}:{i}" for i in range(len(p["kalemler"] or []))]   # İNDEKS sırası (panel kabulü de böyle kilitler)
    for bg in baglar:
        _bag_kilidi(cur, bg)
    cur.execute("""SELECT 1 FROM ey_stok_hareket WHERE bag = ANY(%s) AND NOT iptal AND tur <> 'sevk' LIMIT 1""", (baglar,))
    if cur.fetchone():
        raise HTTPException(409, "Şube bu paketi (bir kısmını) kabul etmiş — geri alınamaz; farkı Sevk farkları'ndan çöz")
    kalan = []
    try:
        with savepoint(cur, "sp_sevk_iptal"):
            for bg in baglar:
                kalan += hareket_iptal(cur, bag=bg, sebep=f"sevk geri alındı · {kim} · {sebep}"[:200])["kalan"]
            if kalan:
                raise _Kuru()
    except _Kuru:
        raise HTTPException(409, f"Merkez depoda sonradan sayılmış: {', '.join(kalan[:5])} — geri alınamaz; şube kabul eder ya da "
                                 "Sevk farkları'ndan kayıp / kaynağa geri çöz")
    cur.execute("UPDATE ey_sevk_parti SET iptal=TRUE, iptal_kim=%s, iptal_zaman=NOW(), iptal_sebep=%s WHERE id=%s",
                (kim, (sebep or "")[:200], parti_id))
    return {"tekrar": False, "kalan": []}


def yoldakiler(cur, hedef_sube: str) -> list:
    """PUBLIC (panel Depodan gelen): bu şubeye gelen, şubenin henüz KENDİSİ kabul etmediği paketler. ADET DÖNMEZ (kör sayım).
    30 günden eski kabul edilmemiş paket panelden düşer (Fable #9) — merkez Yoldakiler'den kapatır.
    Merkez adına kabul edilmiş kalem de listede kalır (şube sayınca onun adedi geçer). Yeni evren (1 Kasım öncesi deneme sevkleri dahil)."""
    if not _var_tablo(cur, "ey_sevk_parti"):
        return []
    cur.execute("""SELECT p.id, p.kaynak, p.is_gunu, p.notu, p.zaman, p.kalemler FROM ey_sevk_parti p
                    WHERE p.hedef=%s AND NOT p.iptal AND p.zaman > NOW() - INTERVAL '30 days' ORDER BY p.zaman""", (hedef_sube,))
    partiler = [dict(r) for r in cur.fetchall() or []]
    if not partiler:
        return []
    cur.execute("""SELECT bag FROM ey_stok_hareket WHERE NOT iptal AND tur='kabul' AND kaynak_ref LIKE 'sevk:%%:kabul'
                    AND bag LIKE ANY(%s)""", ([f"sevk:{p['id']}:%" for p in partiler],))
    kabul = {dict(r)["bag"] for r in cur.fetchall() or []}
    # adım 165 (Codex L4b d): merkez adına kaydedilmiş paket panelde sıradan "Aç ve say" kartı gibi duruyordu.
    # Yalnız BAYRAK döner — adet DÖNMEZ (kör sayım delinmez); şube sayınca onun adedi yine geçer.
    cur.execute("""SELECT bag FROM ey_stok_hareket WHERE NOT iptal AND tur='kabul' AND kaynak_ref LIKE 'sevk:%%:merkez_kabul'
                    AND bag LIKE ANY(%s)""", ([f"sevk:{p['id']}:%" for p in partiler],))
    merkez = {dict(r)["bag"] for r in cur.fetchall() or []}
    ad = __import__("evvel_yeni_tanim_api").adlar(cur, "ey_sube")
    out = []
    for p in partiler:
        kal = [{"bag": f"sevk:{p['id']}:{i}", "urun_id": k["urun_id"], "ad": k["ad"]} for i, k in enumerate(p["kalemler"] or [])
               if f"sevk:{p['id']}:{i}" not in kabul]
        if kal:
            # adım 179 (Codex L4b): sevk NOTU kabulden ÖNCE şubeye GİTMEZ — serbest metin "3 koli su" diyebilir, kör sayım delinir.
            # Not kabul YANITINDA döner (sevk_notu) — personel yine görür, ama saydıktan SONRA.
            out.append({"parti_id": p["id"], "nereden": ad.get(p["kaynak"], p["kaynak"]), "gun": p["is_gunu"].isoformat(),
                        "zaman": p["zaman"].isoformat(), "kalemler": kal, "toplam_kalem": len(p["kalemler"] or []),
                        "merkez_yazdi": any(k["bag"] in merkez for k in kal)})
    return out


def sevk_notu(cur, parti_id: str) -> Optional[str]:
    """PUBLIC (panel · kabul YANITI) — sevkin serbest notu. Kabulden ÖNCE verilmez (kör sayım delinmesin); sonra gösterilir."""
    if not _var_tablo(cur, "ey_sevk_parti"):
        return None
    cur.execute("SELECT notu FROM ey_sevk_parti WHERE id = %s", (str(parti_id),))
    r = cur.fetchone()
    return (dict(r)["notu"] or None) if r else None


def sevk_kalem_durumlari(cur, baglar: List[str]) -> dict:
    """PUBLIC — sevk kalemi durumu TEK hesap (merkez 'Son paketler' + Sipariş takibi): {bag: {iptal, kabul (None = kabul yok), hasar, fazla, acik}}.
    iptal = paket merkezce geri alındı. Kabul = şubenin ya da merkez adına kabul satırı (iptal olmayan).
    acik (Codex H/I-2, 24 Eki) = kabul var ama fark (yolda kalan eksik · askıdaki hasarlı · askıdaki fazla) henüz merkezce ÇÖZÜLMEDİ —
    fark_coz ile aynı hesap; sipariş tarafı eksiği ancak çözülünce 'gerçek eksik' sayar."""
    baglar = sorted({b for b in baglar or [] if str(b).startswith("sevk:")})
    if not baglar or not _var_tablo(cur, "ey_sevk_parti"):
        return {}
    cur.execute("SELECT id, iptal FROM ey_sevk_parti WHERE id = ANY(%s)", (sorted({_parti_id(b) for b in baglar}),))
    piptal = {dict(r)["id"]: dict(r)["iptal"] for r in cur.fetchall() or []}
    cur.execute("""SELECT bag, tur, SUM(adet) AS a, COUNT(*) AS n FROM ey_stok_hareket WHERE NOT iptal AND bag = ANY(%s) GROUP BY bag, tur""",
                (baglar,))
    T = {}
    for r in cur.fetchall() or []:
        r = dict(r)
        T.setdefault(r["bag"], {})[r["tur"]] = (int(r["a"] or 0), int(r["n"] or 0))
    out = {}
    for b in baglar:
        t = T.get(b, {})
        a = lambda *turler: sum(t.get(x, (0, 0))[0] for x in turler)   # noqa: E731
        kabul_var = bool(t.get("kabul", (0, 0))[1])
        eksik_kalan = a("sevk") - a("kabul") - a("kayip", "iade_geri") - a("hasar")   # fark_coz 'kalan' ile aynı
        hasar_askida = a("hasar") - a("hasar_fire", "hasar_iade")
        fazla_askida = a("fazla_kabul") - a("fazla_onay", "fazla_ret")
        out[b] = {"iptal": piptal.get(_parti_id(b), True), "kabul": t["kabul"][0] if kabul_var else None,
                  "hasar": t.get("hasar", (0, 0))[0], "fazla": t.get("fazla_kabul", (0, 0))[0],
                  "acik": kabul_var and (eksik_kalan > 0 or hasar_askida > 0 or fazla_askida > 0)}
    return out


def _kisi_adi(k):
    """'şube paneli · Ayşe' → 'Ayşe' · ortak giriş → 'merkez (ortak giriş)' · Fable P2: 'oturumsuz' / 'bilinmiyor' kişi değil → None (TEK kural)."""
    k = (str(k).rsplit(" · ", 1)[-1].strip() if k else "") or None
    if k in ("oturumsuz", "bilinmiyor"):
        return None
    return "merkez (ortak giriş)" if k and k.startswith("yönetim") else k


def sevk_kabul_alanlari(cur, baglar: List[str]) -> dict:
    """PUBLIC (Sipariş kartı · E26): {bag: {kim, zaman 'GG.AA SS:DD'}} — sevk kaleminin GERÇEK kabulü (şubenin '…:kabul' satırı; ilk olan).
    Fable L6-116: merkez fark çözümü ('…:coz:sube_saydi') kabul eden sayılmaz; yalnız merkez adına kabul varsa kim = 'merkez adına'."""
    baglar = sorted({b for b in baglar or [] if str(b).startswith("sevk:")})
    if not baglar or not _var_tablo(cur, "ey_stok_hareket"):
        return {}
    from evvel_yeni_cekirdek import tr_tarih_saat
    cur.execute("""SELECT DISTINCT ON (bag) bag, kim, zaman, (kaynak_ref LIKE '%%:merkez_kabul') AS merkez FROM ey_stok_hareket
                    WHERE NOT iptal AND tur='kabul' AND bag = ANY(%s) AND (kaynak_ref LIKE '%%:kabul' OR kaynak_ref LIKE '%%:merkez_kabul')
                    ORDER BY bag, (kaynak_ref LIKE '%%:merkez_kabul'), zaman""", (baglar,))
    return {dict(r)["bag"]: {"kim": "merkez adına" if dict(r)["merkez"] else _kisi_adi(dict(r)["kim"]),
                             "zaman": tr_tarih_saat(dict(r)["zaman"])} for r in cur.fetchall() or []}


from evvel_yeni_cekirdek import KuruGeriAl as _Kuru  # noqa: E402 — 1 Kasım öncesi merkez sevki DENEME: yazılır, okunur, geri alınır (F#21)


class SevkBody(BaseModel):
    hedef: str
    kalemler: List[dict]          # [{urun_id, adet}]
    istek_id: str
    not_: Optional[str] = None
    kaynak: Optional[str] = None  # boşsa merkez depo (Tanım'daki depo şubesi)


@router.post("/sevk")
def sevk_et(body: SevkBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    """🚚 Merkez 'Sevk et'. 1 Kasım (panel_baslangic) öncesi DENEME: kaydedilmez, sonuç gösterilir (gerçek sevk eski sistemden)."""
    with db() as (conn, cur):
        _sevk_hazirla(cur)
        kim = merkez_aktor(cur, x_evvel_oturum)   # çekirdek kapısı (F#2)
        kaynak = body.kaynak or _depo_sube(cur)
        kuru = deneme_mi(cur, sube_id=body.hedef)   # panelle AYNI tek kural (çekirdek) · 🧪 pilot şubeye sevk 1 Kasım'dan önce de gerçek
        sonuc = {}
        try:
            with savepoint(cur, "sp_sevk_et"):
                sonuc = sevk_yaz(cur, kaynak_sube=kaynak, hedef_sube=body.hedef, kalemler=body.kalemler, kim=kim,
                                 istek_id=body.istek_id, notu=body.not_)
                if kuru:
                    raise _Kuru()
        except _Kuru:
            pass
    sonuc["kuru"] = kuru
    sonuc["mesaj"] = ("🧪 DENEME — kaydedilmedi (1 Kasım'a kadar gerçek sevk eski sistemden). " if kuru else "") + \
        (f"Paket zaten gönderilmişti ({sonuc['kalem']} ürün)" if sonuc.get("tekrar") else f"{sonuc['kalem']} ürün yola çıktı") + \
        (f" · ⚠ depoda görünmeyen: {', '.join(sonuc['eksi'][:5])}" if sonuc.get("eksi") else "")
    return sonuc


# 🩹 BİRİM DÜZELTMESİ (sahip 4 Kas onayı): 1–3 Kasım'da şube TANE girdi, sistem PAKET sandı; merkez depo (Tema) "VAR" ile siparişteki sayıyı
# aynen sevk etti. Gider /urun-ac-duzelt ile aynı desen — sabit liste, kuru varsayılan, biri tutmazsa HİÇBİRİ yazılmaz, her satır kendi izi.
BIRIM_IZ = "DUZELTME 04.11 sahip onayı (tane→paket)"
BIRIM_SEVK_DUZELTME = (   # (parti, kalem sırası, ürün, {tür: bugünkü YANLIŞ adet}, {tür: doğru adet})
    ("4198667577c3", 16, "Plastik Kapak", {"sevk": 300, "kabul": 200, "iade_geri": 100}, {"sevk": 3, "kabul": 2, "iade_geri": 1}),   # Tema → Zafer
    ("61d5e6606b7c", 3, "Plastik Kapak", {"sevk": 100, "kabul": 100}, {"sevk": 1, "kabul": 1}),                                        # Tema → Alsancak
    ("61d5e6606b7c", 1, "14oz Kapak", {"sevk": 100, "kabul": 100}, {"sevk": 2, "kabul": 2}),                                           # Tema → Alsancak
)
BIRIM_SAYIM_DUZELTME = (   # (konum, gün, ürün, bugünkü YANLIŞ fark, doğru fark) — açılış sayımı 260 TANE = 5 paket
    ("depo:sube-zafer", "2026-11-01", "8oz Kapak", 256, 1),
)


@router.post("/birim-duzelt")
def birim_duzelt(kuru: bool = True, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Kuru (varsayılan) yalnız gösterir · eşleşmeyen / sonradan sayılmış satır varsa HİÇBİR ŞEY yazılmaz · iz hareket açıklamasına + arşive."""
    from evvel_yeni_cekirdek import arsiv_yaz
    with db() as (conn, cur):
        depo_hazirla(cur)
        kim = merkez_aktor(cur, x_evvel_oturum)   # çekirdek kapısı (F#2)
        isler = [("sevk", p, s, ad, e, y) for p, s, ad, e, y in BIRIM_SEVK_DUZELTME] + [("sayim", k, g, ad, e, y) for k, g, ad, e, y in BIRIM_SAYIM_DUZELTME]
        plan, eksik, yapilmis = [], [], []
        for tur, a, b, ad, e, y in isler:
            d = sevk_kalem_duzelt(cur, a, b, ad, e, y, BIRIM_IZ, yaz=False) if tur == "sevk" else sayim_adet_duzelt(cur, a, b, ad, e, y, BIRIM_IZ, yaz=False)
            yer = f"{a} {b} {ad}"
            if d["durum"] == "zaten":
                yapilmis.append(yer)
            elif d["durum"] != "bulundu":
                eksik.append(f"{yer}: {d['durum']} {d.get('neden') or d.get('sayi', '')}")
            else:
                plan.append((tur, a, b, ad, e, y))
        rapor = [{"tur": t, "yer": f"{a} {b}", "urun": ad, "eski": e, "yeni": y} for t, a, b, ad, e, y in plan]
        if eksik:
            raise HTTPException(409, "Eşleşme tutmadı — hiçbir şey yazılmadı: " + " · ".join(eksik))
        if kuru or not plan:
            return {"ok": True, "kuru": kuru, "duzeltilecek": rapor, "zaten_duzeltilmis": yapilmis}
        for tur, a, b, ad, e, y in plan:
            (sevk_kalem_duzelt if tur == "sevk" else sayim_adet_duzelt)(cur, a, b, ad, e, y, BIRIM_IZ, yaz=True)
        arsiv_yaz(cur, "depo", f"duzeltme:birim:{_is_gunu().isoformat()}", {"duzeltilen": rapor}, kim)
    return {"ok": True, "kuru": False, "duzeltilen": rapor, "zaten_duzeltilmis": yapilmis}


class SevkIptalBody(BaseModel):
    sebep: str


@router.post("/sevk/{parti_id}/iptal")
def sevk_geri_al(parti_id: str, body: SevkIptalBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    if len((body.sebep or "").strip()) < 3:
        raise HTTPException(400, "Sebep yaz")
    with db() as (conn, cur):
        _sevk_hazirla(cur)
        kim = merkez_aktor(cur, x_evvel_oturum)   # çekirdek kapısı (F#2)
        r = sevk_iptal(cur, parti_id=parti_id, kim=kim, sebep=body.sebep.strip())
    return {"ok": True, "mesaj": "Sevk geri alındı" + (f" · sayımla kesinleşen kaldı: {', '.join(r['kalan'])}" if r["kalan"] else ""), **r}


@router.get("/sevkler")
def sevkler(gun_sayisi: int = 14):
    """Merkez: son paketler (başlık + kalem durumları) — Sevk et ekranının alt listesi."""
    with db() as (conn, cur):
        _sevk_hazirla(cur)
        deneme = deneme_mi(cur)   # ekran bandı kayıt kapısıyla AYNI tek kural
        if not _var_tablo(cur, "ey_sevk_parti"):
            return {"partiler": [], "deneme": deneme}
        cur.execute("""SELECT id, kaynak, hedef, kim, notu, is_gunu, kalemler, iptal, iptal_sebep, zaman FROM ey_sevk_parti
                        WHERE zaman > NOW() - make_interval(days => %s) ORDER BY zaman DESC LIMIT 200""", (max(1, min(gun_sayisi, 90)),))
        ps = [dict(r) for r in cur.fetchall() or []]
        T = sevk_kalem_durumlari(cur, [f"sevk:{p['id']}:{i}" for p in ps for i in range(len(p["kalemler"] or []))])
        ad = __import__("evvel_yeni_tanim_api").adlar(cur, "ey_sube")
    out = []
    for p in ps:
        kal = []
        for i, k in enumerate(p["kalemler"] or []):
            t = T.get(f"sevk:{p['id']}:{i}", {})
            kal.append({**k, "bag": f"sevk:{p['id']}:{i}", "kabul": t.get("kabul"), "hasar": t.get("hasar", 0), "fazla": t.get("fazla", 0),
                        "acik": bool(t.get("acik"))})   # adım 165 (Codex L4b d): fark sürerken "✓ kabul edildi" demek yanlış
        durum = "iptal" if p["iptal"] else ("kabul" if all(x["kabul"] is not None for x in kal) else
                                          ("kismi" if any(x["kabul"] is not None for x in kal) else "yolda"))
        if durum == "kabul" and any(x["acik"] for x in kal):   # kabul tamam ama merkez farkı henüz çözmedi
            durum = "fark"
        out.append({"id": p["id"], "nereden": ad.get(p["kaynak"], p["kaynak"]), "nereye": ad.get(p["hedef"], p["hedef"]), "kim": p["kim"],
                    "not": p["notu"], "gun": p["is_gunu"].isoformat(), "zaman": p["zaman"].isoformat(), "durum": durum,
                    "iptal_sebep": p["iptal_sebep"], "kalemler": kal})
    return {"partiler": out, "deneme": deneme}


@router.post("/senkron")
def depo_senkron_simdi():
    """Elle aktarım — çekirdeğin görev kapısından (zamanlayıcıyla aynı kilit, koşu kaydı düşer)."""
    from evvel_yeni_moduller import gorev_calistir
    r = gorev_calistir("depo_senkron", elle=True)
    return {"ok": r.get("ok", False), "rapor": r.get("ozet"), "hata": r.get("hata") or r.get("mesaj")}


def _senkron_son() -> Optional[dict]:
    """Son aktarımın raporu (okur, KENDİ kısa bağlantısında — Codex P1: depo_ozet'in imleci bu noktada kapanmış) —
    eskiden süreç içi sözlükteydi, yeniden başlatmada kayboluyordu."""
    from evvel_yeni_moduller import gorev_durumu
    with db() as (conn, cur):
        son = gorev_durumu(cur, "depo_senkron").get("son")
    return {**(son.get("ozet") or {}), "zaman": son["bitir"], "hata": son.get("hata")} if son else None


def depo_isleri(cur) -> list:
    """Bekleyen işler: GEC_KABUL_GUN'den uzun süredir yolda olan sevkler."""
    depo_hazirla(cur)
    cur.execute("""SELECT bag, MAX(urun_ad) AS urun, MIN(is_gunu) AS gun FROM ey_stok_hareket WHERE bag IS NOT NULL AND NOT iptal
                      AND yeni = %s
                    GROUP BY bag HAVING SUM(CASE WHEN tur='sevk' THEN 1 ELSE 0 END) > 0
                       AND SUM(CASE WHEN tur='kabul' THEN 1 ELSE 0 END) = 0
                       AND MIN(is_gunu) <= %s""", (evren_yeni(cur), _is_gunu() - timedelta(days=GEC_KABUL_GUN)))
    rs = [dict(r) for r in cur.fetchall() or []]
    out = []
    if rs:
        out.append({"tur": "depo_yolda", "grup": "tedarik", "id": "dy", "tarih": min(r["gun"] for r in rs).isoformat(), "ad": f"{len(rs)} sevk kalemi",
                    "sayi": len(rs), "ornek": ", ".join(str(r["urun"]) for r in rs[:3])})
    if evren_yeni(cur):   # Y11 (sim 24 Eki): kabul farkı (eksik / hasarlı / fazla) Bekleyen işler'e hiç düşmüyordu — 2 günlük fark kimsenin önüne çıkmadı
        _, fark = yolda_listesi(cur, True)
        sube = {}
        for x in fark:   # Codex H: anahtar şube KİMLİĞİ (ad değil)
            sube.setdefault(x.get("hedef") or x["nereye"] or "—", []).append(x)
        for hid, xs in sorted(sube.items()):
            ad = xs[0]["nereye"] or "—"
            parca = [f"{x['urun']} " + " · ".join(p for p in (f"{x['eksik']} eksik" if x["eksik"] else "", f"{x['hasar']} hasarlı" if x["hasar"] else "",
                                                               f"{x['fazla']} fazla" if x["fazla"] > 0 else "") if p) for x in xs]
            # R4-4 (sim 25 Eki · Opus): süre farkın DOĞDUĞU kabul gününden (sevk günü sahte aciliyet veriyordu); sevk tarihi küçük bilgi
            fark_g = min(x.get("kabul_gunu") or x["sevk_gunu"] or _is_gunu().isoformat() for x in xs)
            sevk_g = min(x["sevk_gunu"] or fark_g for x in xs)
            out.append({"genel": True, "tur": "depo_fark", "grup": "tedarik", "id": f"df-{hid}", "tarih": fark_g,
                        "etiket": "📦 Sevk farkı", "ad": f"{ad} · {len(xs)} kalem", "alt": ", ".join(parca[:3]) + (" …" if len(parca) > 3 else "")
                        + (f" · sevk {sevk_g[8:10]}.{sevk_g[5:7]}" if sevk_g != fark_g else "")
                        + " — kayıp mı, depo mu az koydu, hasar kimde? karar ver", "sayfa": "depo_fark", "dugme": "Çöz"})
    if evren_yeni(cur):   # sahip P2 + Fable F4: sevk eksiye yazılabilir → saklanmaz, bakiyeden TÜRETİLİR (sayımla düzelince kendiliğinden kalkar)
        eksi = {}
        for (u, k), a in _bakiyeler(cur, yeni=True).items():
            if a < 0 and k.startswith("depo:"):
                eksi.setdefault(k, []).append(u)
        if eksi:
            ad = {x["id"]: x["ad"] for x in _konumlar(cur)}
            bas = _eksi_baslangic(cur, eksi)   # F5.3 S-2 (sim 27 Eki): "bekleyen iş kendini anlatsın" — ne zamandan beri eksi
            en_eski = min(bas.values()) if bas else _is_gunu()
            gun = (_is_gunu() - en_eski).days
            out.append({"tur": "depo_eksi", "grup": "tedarik", "id": "de", "tarih": en_eski.isoformat(),
                        "ad": " · ".join(f"{ad.get(k, k)}: {len(v)} ürün" for k, v in sorted(eksi.items())),
                        "sure": (f"en eskisi {gun} gündür eksi" if gun > 0 else "bugün eksiye düştü"),
                        "sayi": sum(len(v) for v in eksi.values())})
    return out


# 🧩 Bekleyen işler kayıt defterine (Kasa bu modülü tanımaz; modül kapanınca satırları da kalkar)
bekleyen_is_kaydet("depo", lambda cur, b: depo_isleri(cur))


# ✂️ 1 KASIM SON AKTARIM (Opus karar 4 · manifest 'kesim') — eski panel kayıtlarının SON senkronu (kesim sınırını bir kez aşar) + eski
# sevklerin hedef şubesi (stok_yolda) arşive (D5). Sonra köprü durur (SENKRON_KESIM_GUN = 0), eski tablo okunmaz.
def kesim_dondur(cur, yazan: str, ay: str) -> dict:
    from evvel_yeni_cekirdek import arsiv_yaz, tablo_var
    if not tablo_var(cur, "operasyon_defter", "stok_yolda"):
        raise RuntimeError("eski depo tabloları okunamıyor — son senkron yapılmadı")
    rapor = senkron(cur, son_aktarim=True)
    if rapor.get("hatalar"):   # Fable 3. parti 🔴: bölüm hatası listede kalıp adım "yazıldı" işaretlenmesin
        raise RuntimeError("son senkron tamamlanmadı — " + " · ".join(rapor["hatalar"]))
    cur.execute("SELECT DISTINCT bag FROM ey_stok_hareket WHERE bag IS NOT NULL AND bag NOT LIKE 'sevk:%%'")
    baglar = [dict(r)["bag"] for r in cur.fetchall() or []]
    cur.execute("SELECT id::text AS id, sube_id::text AS hedef FROM stok_yolda WHERE id::text = ANY(%s)", (baglar,))
    hedef = {dict(r)["id"]: dict(r)["hedef"] for r in cur.fetchall() or []}
    arsiv_yaz(cur, "depo", "eski_hedef", hedef, yazan)
    yazilan = {k: v for k, v in rapor.items() if isinstance(v, int)}
    return {**yazilan, "eski_sevk_hedef": len(hedef)}
