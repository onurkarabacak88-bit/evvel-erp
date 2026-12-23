"""👥 EVVEL YENİ · MAAŞLAR (2026-10-16) — kişi × ÇALIŞMA AYI: hak ediş − avans − ödenen = kalan.

Ortak karar (sahip + Codex + Claude):
  · TEK hesap, TEK ekran. Satır = kişi × çalışma ayı (ödeme ayı DEĞİL: Ekim maaşı Kasım'da ödenir, ait_ay=Ekim).
  · Tam zamanlı: taban = maaş/30 × geçen gün (tam ay 30; ay ortası giriş/çıkışta takvim günü, en çok 30)
                 mesai = mesai saati × maaş/(30 × 9,5) · bayram = saat × maaş/285 × 2 · yol = yol/30 × gün
                 − (eksik gün [+ raporlu gün, kesinti seçiliyse]) × maaş/30 · ± gerekçeli düzeltme
  · Yarı zamanlı: saat × saatlik ücret (+ bayram ×2). Eksik gün kesintisi YOK. Saatlik ücret yoksa "ücret tanımsız" —
    99 ₺ varsayımı YOK (Codex).
  · Yemek (sahip: Kasım'dan): aylık sabit yemek × geçen gün/30 — mola kontrolü ücretten ayrı.
  · Gün/mesai/saat ÖNERİSİ Vardiya modülünün planından (PUBLIC gun_plani — B44; 26 Eki öncesi eski plan yalnız tablo varsa);
    elle girilen değer öneriyi ezer.
  · Avans: o ayın avansı + önceki aydan devreden → hak ediş kadar MAHSUP; karşılanamayan ertesi aya DEVİR.
    Şubenin elden verdiği avans da (anlik_giderler → Kasa) kişinin avansı sayılır.
  · GİDER hak edişten (çalışma ayına) BİR KEZ yazılır; maaş/avans ödemeleri yalnız kasadan düşer.
  · EKİM (geçiş): eski sistemin hesabıyla kapanır (personel_aylik: hesaplanan_net avans düşülmüş + avans_mahsup).
"""

import json
import logging
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

from evvel_yeni_cekirdek import TrTutar   # para alanı: Türkçe tutar kuralı (TEK yer)
from evvel_yeni_cekirdek import tl as _tl_tr   # Türkçe para biçimi TEK yer (f-string içinde iç içe tırnak YOK — canlı Python 3.11)
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from evvel_yeni_cekirdek import kurus_yuvarla as _kurus_yuvarla, tl_sayi as _tl_sayi
from evvel_yeni_vt import db, savepoint

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/evvel-yeni/maas", tags=["evvel-yeni-maas"])

AY_GUN = 30
GUNLUK_SAAT = Decimal("9.5")
BAYRAM_KAT = 2
def _yeni_hesap(cur) -> str:
    """Yeni maaş hesabının ilk ayı = panel_baslangic'ın ayı (tekrar denetimi "dört ayrı başlangıç": sabit "2026-11" ayardan kopuktu).
    Öncesi (Ekim) eski sistemin hesabıyla."""
    from evvel_yeni_cekirdek import panel_baslangic
    return panel_baslangic(cur).strftime("%Y-%m")
KAPALI_SON_AY = "2026-09"            # Sahip (2026-10-16): "Eylül'ü Eylül sonu/Ekim başı ödüyoruz" → Evvel Yeni
                                     # (1 Ekim) öncesi çalışma ayları ÖDENMİŞ ve KAPANMIŞ sayılır
ODENEN_KALEMLER = ("Maaş", "Yemek ücreti", "Prim")   # SGK/vergi kişinin bakiyesini kapatmaz
_HAZIR = False


def _kurus(x) -> int:
    """Hesaplanan / eski tablodan gelen tutar → kuruş (yuvarlayarak) — çekirdeğin TEK kuralı (Dalga 4, F#5)."""
    return _kurus_yuvarla(x or 0)


_tl = _tl_sayi   # kuruş → ₺ (çekirdek)


def _ay_sinir(ay: str):
    b = date.fromisoformat(ay[:7] + "-01")
    s = (b.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    return b, s


from evvel_yeni_cekirdek import ay_kaydir as _ay_kaydir  # noqa: E402 — ay aritmetiği TEK yerde (Codex T1-22)


def _hazirla(cur):
    global _HAZIR
    if _HAZIR:
        return
    from evvel_yeni_tanim_api import tanim_hazirla
    from evvel_yeni_cekirdek import ddl_bu_islemde, ddl_kur, tablo_var
    tanim_hazirla(cur)
    # Codex P2: tablolar yokken kuran çağrı sonra 404 ile geri alınırsa bayrak açık kalıp sonraki çağrı UndefinedTable/500 veriyordu →
    # bayrak YALNIZ tablolar + iptal kolonu GÖRÜLÜNCE ve KURAN işlemde DEĞİLKEN (Codex #19); DDL TEK model
    from evvel_yeni_cekirdek import kolon_var
    if tablo_var(cur, "ey_maas_ay", "ey_personel_yoklama_karar") and kolon_var(cur, "ey_personel_yoklama_karar", "iptal_zaman"):
        if not ddl_bu_islemde(cur):
            _HAZIR = True
        return
    try:
        ddl_kur(cur, "sp_ey_maas_ddl", _maas_ddl)
    except Exception:  # noqa: BLE001 — Fable son denetim S-2: kilit beklerken düşerse 500 değil 503 (vardiya ile aynı)
        log.warning("maaş tabloları kurulamadı", exc_info=True)
        raise HTTPException(503, "Personel hazırlanıyor — birkaç saniye sonra tekrar dene")


def _maas_ddl(cur) -> None:
    cur.execute("""CREATE TABLE IF NOT EXISTS ey_maas_ay (
        personel_id TEXT NOT NULL, ay TEXT NOT NULL,
        eksik_gun NUMERIC(5,2) NOT NULL DEFAULT 0, rapor_gun NUMERIC(5,2) NOT NULL DEFAULT 0, rapor_kesinti BOOLEAN NOT NULL DEFAULT FALSE,
        bayram_saat NUMERIC(6,2) NOT NULL DEFAULT 0, mesai_saat NUMERIC(6,2), calisma_saat NUMERIC(7,2),
        duzeltme BIGINT NOT NULL DEFAULT 0, aciklama TEXT,
        onay BOOLEAN NOT NULL DEFAULT FALSE, onaylayan TEXT, onay_zaman TIMESTAMPTZ, kalemler JSONB,
        degistiren TEXT, zaman TIMESTAMPTZ NOT NULL DEFAULT NOW(), PRIMARY KEY (personel_id, ay))""")
    # Sahip: "arka arkaya iki gün QR yoksa sistem SORSUN: ayrıldı mı, yıllık izinde mi, devam mı" — cevap izi
    cur.execute("""CREATE TABLE IF NOT EXISTS ey_personel_yoklama_karar (
        id TEXT PRIMARY KEY, personel_id TEXT NOT NULL, tarih DATE NOT NULL, karar TEXT NOT NULL,
        izin_bitis DATE, aciklama TEXT, degistiren TEXT, zaman TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
    # İzin kaldırma izli (silinmez): Vardiya planı izni buraya yazar/kaldırır — izin TEK gerçek burada (sahip 20 Eki)
    cur.execute("ALTER TABLE ey_personel_yoklama_karar ADD COLUMN IF NOT EXISTS iptal_zaman TIMESTAMPTZ")
    cur.execute("ALTER TABLE ey_personel_yoklama_karar ADD COLUMN IF NOT EXISTS iptal_kim TEXT")
    cur.execute("DELETE FROM ey_maas_ay WHERE personel_id='takvim' AND ay='karar'")   # gölgelenme artığı (2026-10-16)


FM_GUNLUK_ESIK = 9.5   # günlük fazla mesai eşiği (eski vardiya_takip'in varsayılanı — fm_gunluk_esik)


PLAN_YOK = "__plan_yok__"   # _yeni_oneri sözlüğünde kişi değil BAYRAK anahtarı


_ESKI_PLAN_SQL = """SELECT a.tarih, a.personel_id::text AS pid, s.sube_id::text AS sid, a.baslangic_saat, a.bitis_saat, s.ad AS slot
                       FROM vardiya_atama a JOIN vardiya_slot s ON s.id = a.slot_id
                      WHERE a.tarih BETWEEN %s AND %s AND a.tarih < %s AND COALESCE(a.durum,'') <> 'iptal'"""
_ESKI_QR_SQL = """SELECT tarih, personel_id::text AS pid, sube_id::text AS sid, vardiya_tip, giris_ts, {cikis} AS cikis_ts, vardiya_disi
                     FROM gorev_yoklama WHERE tarih BETWEEN %s AND %s AND tarih < %s ORDER BY giris_ts"""
_ESKI_PANEL_SQL = ("""SELECT personel_id::text AS pid, personel_ad AS ad, tarih, sube_id::text AS sid, cevap_ts AS ts, tip
                        FROM sube_operasyon_event WHERE tarih BETWEEN %s AND %s AND tarih < %s AND durum='tamamlandi'
                         AND tip IN ('ACILIS','KAPANIS')""",
                   """SELECT teslim_eden_personel_id::text AS pid, teslim_eden_ad AS ad, tarih, sube_id::text AS sid, olusturma AS ts, 'TESLIM' AS tip
                        FROM kasa_teslim WHERE tarih BETWEEN %s AND %s AND tarih < %s""")


def _iz_tur(r: dict) -> dict:
    """Arşivden (JSON) dönen eski iz satırının tarih / saat alanlarını türüne geri çevirir — ekran hesabı canlı satırla aynı çalışsın."""
    from datetime import datetime as _dt, time as _time
    out = dict(r)
    for k, v in r.items():
        if v is None or not isinstance(v, str):
            continue
        if k == "tarih":
            out[k] = date.fromisoformat(v[:10])
        elif k == "ts" or k.endswith("_ts"):
            out[k] = _dt.fromisoformat(v)
        elif k.endswith("_saat"):
            out[k] = _time.fromisoformat(v)
    return out


def _eski_iz(cur, kaynak: str, bas: date, son: date):
    """F6.3 (Fable 3. parti 🟡 M1/M4/M6–M8 · Opus sıra 5): 1 Kasım son aktarımından sonra Ekim'in eski QR / panel izi / plan satırları
    ARŞİVDEN (ham satır — izin kararları gibi sonradan değişen şeyler ekran hesabında canlı kalır). Arşiv yoksa None → çağıran eskiyi okur."""
    ar = __import__("evvel_yeni_cekirdek").arsiv_oku(cur, "maas", f"iz:{kaynak}")
    if ar is None:
        return None
    if kaynak == "ad":
        return ar
    return [x for x in (_iz_tur(r) for r in ar) if bas <= x["tarih"] <= son]


def _plan_satirlari(cur, bas: date, son: date) -> tuple:
    """B44 (Fable 22 Eki) — vardiya planının TEK okuyucusu (Maaş saat önerisi + Günlük yoklama): yeni Vardiya PUBLIC gun_plani
    (yalnız geçerli = yayınlanmış ya da günü gelmiş satır); plan_baslangic öncesi günler için ESKİ vardiya_atama yalnız tablo varsa
    (köprü, bağımlılık değil — kesimde bu dal silinir). Dönüş (satırlar, durum) · durum: ok | kapali (Vardiya modülü kapalı) | hata.
    satır: {tarih: date, pid, sid, baslangic_saat: time, bitis_saat: time, slot, saat}."""
    from datetime import time as _time
    from evvel_yeni_moduller import acik as _acik
    if not _acik("vardiya"):
        return [], "kapali"
    out = []
    try:
        from evvel_yeni_vardiya_api import gun_plani, plan_baslangic
        pb = plan_baslangic()
        with savepoint(cur, "sp_ey_plan_yeni"):
            for r in gun_plani(cur, bas, son):   # yeni plan TÜM aralıkta; eski yalnız yeni planın boş olduğu (kişi, gün) için
                out.append({"tarih": date.fromisoformat(r["gun"]), "pid": str(r["personel_id"]), "sid": str(r.get("sube_id") or ""),
                            "baslangic_saat": _time.fromisoformat(r["bas"]), "bitis_saat": _time.fromisoformat(r["bit"]),
                            "slot": r.get("etiket") or "", "saat": float(r.get("saat") or 0),
                            "sonradan": r.get("kaynak") == "sonradan"})   # IS 4l (Codex): gün geçtikten sonra yazılan plan — geç ölçülmez (R4)
        ar_plan = _eski_iz(cur, "plan", bas, min(son, pb - timedelta(days=1))) if bas < pb else None
        if bas < pb and (ar_plan is not None or __import__("evvel_yeni_cekirdek").tablo_var(cur, "vardiya_atama", "vardiya_slot")):
            try:
                with savepoint(cur, "sp_ey_plan_eski"):
                    if ar_plan is None:
                        cur.execute(_ESKI_PLAN_SQL, (bas, son, pb))
                    yeni_var = {(x["pid"], x["tarih"]) for x in out}
                    for x in (ar_plan if ar_plan is not None else cur.fetchall() or []):
                        x = dict(x)
                        if (x["pid"], x["tarih"]) in yeni_var:
                            continue
                        b_, e_ = x["baslangic_saat"], x["bitis_saat"]
                        f_ = ((e_.hour * 60 + e_.minute) - (b_.hour * 60 + b_.minute)) / 60.0 if (b_ and e_) else 0.0
                        out.append({**x, "saat": f_ + 24 if f_ <= 0 else f_})
            except Exception as e:  # noqa: BLE001
                log.warning("plan: eski vardiya okunamadı: %s", str(e)[:150])
        return out, "ok"
    except Exception as e:  # noqa: BLE001
        log.warning("plan: vardiya planı okunamadı: %s", str(e)[:160])
        return [], "hata"


def _yeni_oneri(cur, ay: str, kesim: Optional[date] = None) -> dict:
    """YENİ DÖNEM öneri (tekrar denetimi C-T3-13: eski vardiya_takip eski QR'ı okuyordu). Sahip (2026-10-20): saat ÖNCE vardiya
    PLANINDAN; o gün plan yoksa QR giriş–çıkışından; çıkışı okutulmamış / gece sistemin kapattığı gün GÜVENİLMEZ → sayılmaz, uyarı.
    {pid: {calisma_saat, planli_gun, mesai_saat, guvenilmez_gun}} · mesai = PLANLANAN saat − FM_GUNLUK_ESIK (30 Eki sahip kuralı / Codex: plansız geç çıkış mesai değil)."""
    y_, m_ = int(ay[:4]), int(ay[5:7])
    bas = date(y_, m_, 1)
    son = (date(y_ + (m_ == 12), m_ % 12 + 1, 1) - timedelta(days=1))
    plan = {}
    from evvel_yeni_cekirdek import is_gunu as _ig
    # Codex P1: yalnız BUGÜNE KADARKİ plan (gelecek vardiya hak edişe / avans tavanına girmesin); gece vardiyası saat tek kural (Vardiya)
    if kesim:   # adım 183 (Şube kazancı): plan da QR da yalnız kesim gününe kadar
        son = min(son, kesim)
    satirlar, durum = _plan_satirlari(cur, bas, min(son, _ig()))
    plan_yok = durum != "ok"   # B44: kapalı/okunamadı → uyarı (sessizce "yalnız QR"a düşmesin — Fable O-4)
    for x in satirlar:
        k = (x["pid"], x["tarih"])
        plan[k] = plan.get(k, 0.0) + float(x["saat"] or 0)
    _, rows = _yeni_yoklama(cur, bas, son)
    qr, bozuk = {}, set()
    for x in rows or []:
        k = (x["pid"], x["tarih"])
        if not x.get("cikis_ts") or x.get("cikis_tur") == "gece_otomatik":
            bozuk.add(k)   # çıkış okutulmamış → süre bilinmiyor
            continue
        qr[k] = qr.get(k, 0.0) + max(0.0, (x["cikis_ts"] - x["giris_ts"]).total_seconds() / 3600.0)
    out = {}
    for k in set(plan) | set(qr) | bozuk:
        pid, _g = k
        o = out.setdefault(pid, {"calisma_saat": 0.0, "planli_gun": 0, "mesai_saat": 0.0, "guvenilmez_gun": 0, "gun_saat": {}, "mesai_gun": {}})
        gk = _g.isoformat()
        if k in plan:
            o["calisma_saat"] += plan[k]
            o["planli_gun"] += 1
            o["gun_saat"][gk] = plan[k]
        elif k in qr and k not in bozuk:
            o["calisma_saat"] += qr[k]
            o["planli_gun"] += 1
            o["gun_saat"][gk] = qr[k]
        else:
            o["guvenilmez_gun"] += 1
        if k in plan:   # 30 Eki (Codex · sahip kuralı): fazla mesai PLANLANAN 9,5 saatin üstü — QR'dan değil (plansız geç çıkış mesai değil)
            o["mesai_saat"] += max(0.0, plan[k] - FM_GUNLUK_ESIK)
            if plan[k] > FM_GUNLUK_ESIK:
                o["mesai_gun"][gk] = plan[k] - FM_GUNLUK_ESIK
    for o in out.values():
        o["calisma_saat"] = round(o["calisma_saat"], 2)
        o["mesai_saat"] = round(o["mesai_saat"], 2)
        o["plan_yok"] = plan_yok
    out[PLAN_YOK] = plan_yok
    out["_plan_durum"] = durum   # Fable: kapalı / okunamadı ayrı metin   # Codex P1: hiç QR/plan satırı olmayan kişiye de uyarı ulaşsın (kişi kaydı yoksa bayrak buradan)
    return out


def _odemeler(cur) -> dict:
    """(personel_id, ait_ay) → {kalem: kuruş} — Evvel Yeni ödeme formu + şubenin elden avansı (iptaller hariç)."""
    from evvel_yeni_odeme_api import konu_odemeleri   # Ödeme'nin tek okuyucusu (Kaçırılan #1)
    out = {}
    for x in konu_odemeleri(cur, "personel"):
        if not x["personel_id"]:
            continue
        anah = (str(x["personel_id"]), x["ay"])
        kal = x["kalem"] or "Maaş"
        if kal == "Avans" and x["kaynak"] == "sube_avansi" and str(x.get("ref") or "").startswith("anlik_gider:"):
            # YALNIZ eski köprü (eski panelin avansı, Kasa _aktar 'anlik_gider:') — eski sistem Ekim netinde ZATEN düşülü → Ekim'de
            # ayrıca düşülmez. Evvel Yeni elden avansı ('avans:av-…') eski sistemde yok → düz 'Avans', Ekim'de de düşülür
            # (matris AV-2 · Fable L4b: pilot şube 28–31 Eki + 1 Kasım sonrası Ekim dönemli elden teslim çift ödenirdi)
            kal = "Avans (şube)"
        out.setdefault(anah, {})
        out[anah][kal] = out[anah].get(kal, 0) + x["toplam"]
    return out


def _eski_ekim(cur, ay: str, arsivden: bool = True) -> dict:
    """Eski sistemin ay kaydı: hesaplanan_net (avans DÜŞÜLMÜŞ) + avans_mahsup → hak ediş.
    1 Kasım kesimi (Opus karar 1): son aktarım 1 Kas 02:00 SONRASI eski bordroyu son kez hesaplayıp buraya DONDURUR; sonra arşivden."""
    if arsivden:
        from evvel_yeni_cekirdek import arsiv_oku
        ar = arsiv_oku(cur, "maas", f"eski_ay:{ay}")
        if ar is not None:
            if ar and not any("devir" in (v or {}) for v in ar.values()):   # Fable L6 (E1): eski kodla dondurulmuş arşiv → devir sessizce 0 olmasın
                log.warning("maaş: %s arşivinde avans devri yok (eski kodla dondurulmuş) — son aktarım Maaş adımını yeniden çalıştır", ay)
            return ar
    out = {}
    try:
        with savepoint(cur, "sp_ey_maas_eski"):
            # 1 Kasım E2E (🔴 E1, 28 Eki): eski bordronun karşılanamayan avansı (mahsup_devir) da dondurulur — yoksa Kasım'a devretmez, kaybolur
            cur.execute("""SELECT personel_id::text AS pid, hesaplanan_net, avans_mahsup, mahsup_devir, durum FROM personel_aylik
                            WHERE yil=%s AND ay=%s""", (int(ay[:4]), int(ay[5:7])))
            for r in cur.fetchall() or []:
                r = dict(r)
                net = _kurus(r.get("hesaplanan_net") or 0)
                mah = _kurus(r.get("avans_mahsup") or 0)
                out[r["pid"]] = {"net": net, "mahsup": mah, "hak": net + mah, "devir": max(0, _kurus(r.get("mahsup_devir") or 0)),
                                 "durum": r.get("durum")}
    except Exception as e:  # noqa: BLE001
        if not arsivden:   # son aktarım: hata YUTULMAZ (boş arşiv yazılmasın)
            raise
        log.info("evvel-yeni maaş: eski personel_aylik okunamadı: %s", str(e)[:120])
    return out


def _eski_odenen(cur, ay: str, arsivden: bool = True) -> dict:
    """Eski sistemden ÖDENMİŞ maaş: odeme_plani kaynak_tablo='personel', referans_ay = ÖDEME ayı (çalışma ayı + 1).
    1 Kasım kesimi: son aktarımda dondurulur (M3); sonra arşivden."""
    if arsivden:
        from evvel_yeni_cekirdek import arsiv_oku
        ar = arsiv_oku(cur, "maas", f"eski_odenen:{ay}")
        if ar is not None:
            return ar
    out = {}
    try:
        with savepoint(cur, "sp_ey_maas_eski_od"):
            cur.execute("""SELECT kaynak_id::text AS pid, SUM(COALESCE(odenen_tutar, odenecek_tutar)) AS t FROM odeme_plani
                            WHERE kaynak_tablo='personel' AND durum='odendi' AND referans_ay = %s::date GROUP BY 1""",
                        (_ay_kaydir(ay, 1) + "-01",))
            for r in cur.fetchall() or []:
                out[dict(r)["pid"]] = _kurus(dict(r)["t"] or 0)
    except Exception as e:  # noqa: BLE001
        if not arsivden:   # son aktarım: hata YUTULMAZ (boş arşiv yazılmasın)
            raise
        log.info("evvel-yeni maaş: eski ödeme planı okunamadı: %s", str(e)[:120])
    return out


def _ucretler(cur, ay: str) -> dict:
    from evvel_yeni_tanim_api import ay_ucretleri   # ücret tablosu Tanımlar'ın (C-T2-10)
    return ay_ucretleri(cur, ay)


def _yemek_kaynagi(cur, ay: str, ay_bas: date, ay_son: date):
    """F4 — VAR OLAN yemek kalemi okuyucusunun KAYNAĞI: panel başlangıç ayından (1 Kasım) itibaren yoklama modülünün
    PUBLIC yemek_ozet'i (K7/K8). Öncesi: eski formül (None). Modül kapalıysa {'kapali': True} → tam + uyarı."""
    from evvel_yeni_moduller import acik as _acik
    from evvel_yeni_cekirdek import panel_baslangic
    bas = panel_baslangic(cur).isoformat()   # Fable: tek yerde ayrıştırılır
    if ay < bas[:7]:
        return None
    if not _acik("yoklama"):
        return {"kapali": True}
    import evvel_yeni_yoklama_api as yoklama
    return yoklama.yemek_ozet(cur, max(ay_bas, date.fromisoformat(bas)), ay_son)


def _yemek_kalemi(k, pid: str, aylik: int, gun: int, uyari: list) -> dict:
    """Yemek tek POZİTİF kalem (kesinti satırı yok): aylık × gün/30 × hak_gün/çalışılan_gün. Müdür tam (F1b)."""
    tam = {"kod": "yemek", "ad": f"Yemek: aylık × {gun}/30", "tutar": _tl(aylik * gun // AY_GUN)}
    if k is None:
        return tam
    if k.get("kapali"):
        uyari.append("Yoklama modülü kapalı — yemek tam sayıldı")
        return tam
    if pid in k["mudur"]:
        return {**tam, "ad": tam["ad"] + " (müdür — tam)"}
    h = k["kisi"].get(pid) or {"calisilan_gun": 0, "hak_gun": 0, "dusen": []}
    payda, hak = h["calisilan_gun"], h["hak_gun"]
    if not payda:
        uyari.append("Bu ay yoklama kaydı yok — yemek tam sayıldı")
        return tam
    kurus = (Decimal(aylik) * gun * hak / (AY_GUN * payda)).quantize(Decimal(1), rounding=ROUND_HALF_UP)   # Codex: kesme değil yuvarlama
    return {"kod": "yemek", "ad": f"Yemek: {gun} gün çalıştı · molası {k.get('limit_dk', 60)} dk'yı geçmeyen {hak}/{payda} gün",   # F4.3 M-4 (sim 27 Eki): formül sahip dilinde
            "tutar": _tl(int(kurus)), "dusen": h["dusen"], "dusen_sayi": max(0, payda - hak)}   # telefon: hakkı oluşmayan gün sayısı (Codex L6)


def _gecen_gun(giris, cikis, ay_bas, ay_son, bugun):
    if ay_bas > bugun:
        return 0, True
    bas = max(ay_bas, giris) if giris else ay_bas
    son = min(ay_son, cikis) if cikis else ay_son
    acik = son >= bugun and ay_bas <= bugun <= ay_son
    if acik:
        son = min(son, bugun)
    if son < bas:
        return 0, acik
    if bas == ay_bas and son == ay_son:
        return AY_GUN, acik
    return min(AY_GUN, (son - bas).days + 1), acik


def hesapla(cur, ay: str, sadece: Optional[str] = None, odemeler: Optional[dict] = None, _devir_cache=None,
            kesim: Optional[date] = None) -> list:
    """Ayın bütün personel satırları. Avans devri için önceki ayları yeni hesap başlangıcından zincirler.
    kesim (adım 183, yalnız Şube kazancı): hak ediş bu GÜN dahil hesaplanır (gelir düne kadarken personel bugünü saymasın)."""
    from evvel_yeni_cekirdek import bugun as _bugun
    _hazirla(cur)
    bugun = min(kesim, _bugun()) if kesim else _bugun()
    ay_bas, ay_son = _ay_sinir(ay)
    odemeler = odemeler if odemeler is not None else _odemeler(cur)
    from evvel_yeni_tanim_api import tanim_listesi   # personel tablosu Tanımlar'ın (C-T2-10)
    from evvel_yeni_tanim_api import calisma_turleri
    turler = calisma_turleri(cur, ay)   # 23 Ara: tür sonradan değiştiyse o ayın kendi türü
    kisiler = [{**k, "calisma_turu": turler.get(k["id"], k["calisma_turu"])} for k in
               tanim_listesi(cur, "ey_personel", ("ad", "sube_id", "gorev", "giris", "cikis", "calisma_turu", "aktif", "kaynak"))]
    cur.execute("SELECT * FROM ey_maas_ay WHERE ay=%s", (ay,))
    elle = {dict(r)["personel_id"]: dict(r) for r in cur.fetchall() or []}
    yh = _yeni_hesap(cur)
    eski_mod = ay < yh
    eski = _eski_ekim(cur, ay) if eski_mod else {}
    from evvel_yeni_cekirdek import ad_anahtari as _ad_anahtari
    eski_adlar = {_ad_anahtari(k["ad"]) for k in kisiler if k["id"] in eski} if eski_mod else set()
    eski_od = _eski_odenen(cur, ay) if eski_mod else {}
    ucret = _ucretler(cur, ay)
    oneri = _yeni_oneri(cur, ay, kesim) if not eski_mod else {}   # C-T3-13: yeni dönem plan > QR (eski vardiya_takip değil)
    yemek_k = _yemek_kaynagi(cur, ay, ay_bas, ay_son) if not eski_mod else None
    # ⏰ Geç kalma (sahip 28 Eki · Fable L4b A): uyarı + gün başına kes / tam kararı (ey_personel_yoklama_karar gec_kes | gec_tam)
    gec_map, gec_uyari, gec_karar, yok_r = {}, None, {}, {"gunler": []}
    if not eski_mod and min(ay_son, bugun) >= ay_bas:
        try:
            with savepoint(cur, "sp_ey_maas_gec"):
                yok_r = _yoklama_hesap(cur, ay_bas, min(ay_son, bugun))   # Fable L6: geç + gelmedi AYNI sonuçtan (K7)
                gec_map, gec_uyari = _gec_gunler(yok_r)
                cur.execute("""SELECT DISTINCT ON (personel_id, tarih) personel_id, tarih, karar FROM ey_personel_yoklama_karar
                                WHERE karar IN ('gec_kes', 'gec_tam') AND iptal_zaman IS NULL AND tarih BETWEEN %s AND %s
                                ORDER BY personel_id, tarih, zaman DESC""", (ay_bas, ay_son))
                gec_karar = {(str(r["personel_id"]), r["tarih"].isoformat()): r["karar"] for r in [dict(x) for x in cur.fetchall() or []]}
        except Exception:  # noqa: BLE001 — geç kalma okunamazsa maaş yine hesaplanır, satırda uyarı
            log.warning("maaş: geç kalma okunamadı", exc_info=True)
            gec_map, gec_uyari = {}, "Geç kalma okunamadı"
    # 🚫 Gelmeyen gün (sahip 30 Eki · Codex + Fable L4b): aynı desen — gelmedi_kes | gelmedi_tam
    gel_map, gel_karar, gel_izin, gel_panel, gel_uyari, gel_okunamadi = {}, {}, {}, set(), None, False
    if not eski_mod and min(ay_son, bugun) >= ay_bas and not gec_uyari:   # yoklama kapalı / okunamadı → herkes "okutmadı" görünür, gelmedi ÜRETİLMEZ
        try:
            with savepoint(cur, "sp_ey_maas_gelmedi"):
                gel_map = _gelmedi_gunler(cur, yok_r)
                if gel_map:
                    cur.execute("""SELECT DISTINCT ON (personel_id, tarih) personel_id, tarih, karar FROM ey_personel_yoklama_karar
                                    WHERE karar IN ('gelmedi_kes', 'gelmedi_tam') AND iptal_zaman IS NULL AND tarih BETWEEN %s AND %s
                                    ORDER BY personel_id, tarih, zaman DESC""", (ay_bas, ay_son))
                    gel_karar = {(str(r["personel_id"]), r["tarih"].isoformat()): r["karar"] for r in [dict(x) for x in cur.fetchall() or []]}
                    for z in izin_araliklari(cur, ay_bas, ay_son):
                        gel_izin.setdefault(str(z["personel_id"]), []).append((z["bas"], z["bit"] or date(2999, 12, 31)))
                    from evvel_yeni_cekirdek import panel_baslangic as _pbas
                    gel_panel = {(x["pid"], x["tarih"].isoformat()) for x in _yeni_panel_izi(cur, ay_bas, ay_son, _pbas(cur), hata_firlat=True)}
        except Exception:  # noqa: BLE001 — okunamazsa maaş yine hesaplanır, satırda uyarı
            log.warning("maaş: gelmeyen gün okunamadı", exc_info=True)
            gel_map, gel_uyari, gel_okunamadi = {}, "Gelmeyen gün okunamadı", True
    if gec_uyari and not eski_mod:
        gel_uyari = "Gelmeyen gün ölçülemedi (yoklama / vardiya okunamadı) — elle kontrol et"
        gel_okunamadi = True   # Codex L6 3. tur: kapalı / hatalı ayrımı güvenilmez → ölçülemeyen ay onaylanmaz
    # önceki aydan avans devri (yeni hesap başlangıcından itibaren zincir)
    devir_in = {}
    if not eski_mod and ay >= yh:   # 🔴 E1: ilk yeni ay (Kasım) devri eski Ekim satırından (avans_devir_sonraki = eski mahsup_devir + aşan form avansı)
        onceki = _ay_kaydir(ay, -1)
        for r in hesapla(cur, onceki, sadece, odemeler):
            devir_in[r["personel_id"]] = _kurus(r["avans_devir_sonraki"])
    satir = []
    for p in kisiler:
        pid = p["id"]
        if sadece and pid != sadece:
            continue
        if p.get("giris") and p["giris"] > ay_son:
            continue
        od = odemeler.get((pid, ay), {})
        ayrildi = bool(p.get("cikis") and p["cikis"] < ay_bas)
        if ayrildi and (eski_mod or not (devir_in.get(pid) or any(od.get(k) for k in ("Avans", "Avans (şube)") + ODENEN_KALEMLER))):
            continue
        avans = od.get("Avans", 0) + (0 if eski_mod else od.get("Avans (şube)", 0))
        odenen = sum(od.get(k, 0) for k in ODENEN_KALEMLER)
        e = elle.get(pid) or {}
        if ayrildi:   # 23 Ara: ayrılanın kapanmamış avansı / ayrıldıktan sonra yazılan ödeme listeden kayboluyordu
            din, prim = devir_in.get(pid, 0), od.get("Prim", 0)
            kalemler = _prim_kalemi(prim) + ([{"kod": "duzeltme", "ad": "Düzeltme" + (f" — {e['aciklama']}" if e.get("aciklama") else ""), "tutar": _tl(e["duzeltme"])}]
                                             if e.get("duzeltme") else [])
            hak = sum(_kurus(k["tutar"]) for k in kalemler)
            mahsup = min(avans + din, max(hak - prim, 0))
            borc = avans + din - mahsup
            satir.append(_satir(p, ay, hak, kalemler, mahsup, avans, din, odenen, od, e, None, "evvel_yeni",
                                {"gun": 0, "ay_acik": ay_bas <= bugun <= ay_son, "avans_devir_onceki": _tl(din), "ayrildi_once": True,
                                 "uyari": [f"{p['cikis'].strftime('%d.%m')} ayrıldı — kapanmamış {_tl_tr(borc)} avansı var. Geri aldıysan ya da vazgeçtiysen "
                                           "Düzeltme alanına bu tutarı gerekçesiyle yaz, kapanır"] if borc else []},
                                (p.get("calisma_turu") or "tam") == "yari"))
            continue
        if eski_mod:
            x = eski.get(pid)
            # 🟡 E2E E8 (Fable L4b A): eski bordroda OLMAYAN ama o ay çalışmış Evvel Yeni personeli — Ekim'in tek kaynağı eski bordro, bu kişinin
            # hak edişi ELLE girilir (Maaşlar › elle › Düzeltme alanı); girilmeden satır uyarı taşır (eksi bakiye "hak girilmedi" demektir)
            ey_only = (not x and p.get("kaynak") == "evvel_yeni" and ay > KAPALI_SON_AY   # kapalı aylarda (Eylül-) sorulmaz
                       and (p.get("aktif", True) or p.get("cikis")))   # pasif + çıkışsız (deneme / test kaydı) gürültü yapmasın
            cift_ad = ey_only and _ad_anahtari(p["ad"]) in eski_adlar   # hafıza "aynı ad iki kayıt": eski kimlikle bordroda — çift ödeme olmasın
            if not x and not od and not ey_only:
                continue
            if x:
                hak = x["hak"]
                # Eski net avansı zaten düşmüş; Evvel Yeni formundan girilen Ekim avansı eskide YOK → ayrıca düş
                kalemler = [{"kod": "eski", "ad": "Eski sistem hak edişi (Ekim kapanışı)", "tutar": _tl(hak)}]
            else:
                hak = max(0, int(e.get("duzeltme") or 0)) if ey_only else 0
                kalemler = [{"kod": "elle_hak", "ad": "Elle girilen hak edişi (eski bordroda yok)", "tutar": _tl(hak)}]
            # Eski net avansı zaten düşmüş; formdan girilen Ekim avansı kalan hakka kadar düşülür, aşanı eski devirle birlikte sonraki aya (🔴 E1)
            eski_mah = x["mahsup"] if x else 0
            ey_mah = min(avans, max(0, hak - eski_mah))
            mahsup = eski_mah + ey_mah
            devir_eski = ((x.get("devir", 0) if x else 0) + (avans - ey_mah)) if ay > KAPALI_SON_AY else 0   # Eylül: Ekim eski bordrosu zaten taşıdı
            eo = eski_od.get(pid, 0)
            if ay <= KAPALI_SON_AY:
                # Evvel Yeni öncesi: maaş ödenmiş kabul — kalan sıfırlanır (iz: "ödendi sayıldı")
                eo = max(eo, hak - mahsup - odenen)
                od = {**od, "Ödendi sayıldı (Evvel Yeni öncesi)": eo}
            elif eo:
                od = {**od, "Eski sistemde ödenen": eo}
            if ay <= KAPALI_SON_AY:
                odenen += eo   # "ödendi sayıldı" TAMAMLAYICI (kalan 0) — gerçek ödeme değil, toplanır
            else:
                from evvel_yeni_kopru import gecis_odenen
                odenen, iki_yerde = gecis_odenen(odenen, eo)   # T1-08: gerçek eski ödeme — Kira/Kredi/Kart ile AYNI kural, toplanmaz
                if iki_yerde:
                    od = {**od, "⚠ iki sistemde de ödeme (toplanmadı, büyüğü)": 0}
            satir.append(_satir(p, ay, hak, kalemler, mahsup, avans, 0, odenen, od, e, ucret.get(pid), "eski_sistem",
                                {"eski_durum": (x or {}).get("durum"), "eski_avans_mahsup": _tl((x or {}).get("mahsup", 0)),
                                 "elle_hak_acik": bool(ey_only and not cift_ad),   # ekran: yalnız bu satırda "Ekim hak edişi" formu
                                 **({"uyari": ["Aynı adlı eski kayıt bu ay bordroda — çift kayıt olabilir: hak edişi GİRME, önce Tanımlar'da kimliği birleştir"]}
                                    if cift_ad else
                                    {"uyari": ["Bu ayın hak edişi eski bordroda yok — aşağıya Ekim hak edişini gir"]}
                                    if ey_only and not hak else {})}, (p.get("calisma_turu") or "tam") == "yari",   # 30 Eki: Ekim satırı yarıyı "tam" gösteriyordu
                                devir_eski=devir_eski))
            continue
        u = ucret.get(pid) or {"maas": 0, "yemek": 0, "saatlik": 0, "yol": 0}
        gun, acik = _gecen_gun(p.get("giris"), p.get("cikis"), ay_bas, ay_son, bugun)
        o = oneri.get(pid) or {}
        uyari = []
        if not p.get("aktif", True) and not p.get("cikis"):
            uyari.append("Pasif ama ayrılış günü yok — maaşı işlemeye devam ediyor; Tanımlar › Personel'de son çalıştığı günü yaz")
        if (o.get("plan_yok") or oneri.get(PLAN_YOK)) and e.get("calisma_saat") is None and (p.get("calisma_turu") or "tam") == "yari":
            uyari.append("Vardiya modülü kapalı — saat yalnız QR giriş–çıkışından, elle kontrol et" if oneri.get("_plan_durum") == "kapali"
                         else "Vardiya planı okunamadı — saat yalnız QR giriş–çıkışından, elle kontrol et")
        if o.get("guvenilmez_gun") and e.get("calisma_saat") is None:
            uyari.append(f"{o['guvenilmez_gun']} günde plan yok ve QR çıkışı okutulmamış — o günlerin saati sayılmadı, elle kontrol et")
        yari = (p.get("calisma_turu") or "tam") == "yari"
        maas = int(u["maas"] or 0)
        kalemler = []
        gel_gunler, gel_kararsiz, gel_kes_gun, gel_kes_saat = [], 0, 0, 0.0
        kesilen = set()
        if gel_map and not (yari and e.get("calisma_saat") is not None) and not __import__("evvel_yeni_tanim_api").mudur_mu(p.get("gorev")):
            g_bas = date.fromisoformat(str(p["giris"])[:10]) if p.get("giris") else None
            g_son = date.fromisoformat(str(p["cikis"])[:10]) if p.get("cikis") else None
            for (gp, gg), gsaat in sorted(gel_map.items(), key=lambda z: z[0][1]):
                if gp != pid:
                    continue
                gd = date.fromisoformat(gg)
                if (pid, gg) in gel_panel or any(b_ <= gd <= s_ for b_, s_ in gel_izin.get(pid, [])) \
                        or (g_bas and gd < g_bas) or (g_son and gd > g_son):
                    continue   # izinli / panelde çalışmış / işe girmeden ya da ayrıldıktan sonra → gelmedi sayılmaz
                if yari:
                    oran_g = u.get("saatlik_oran") or Decimal(int(u.get("saatlik") or 0))
                    gt = int((Decimal(str(gsaat)) * oran_g).quantize(Decimal(1), rounding=ROUND_HALF_UP))
                else:
                    gt = maas // AY_GUN
                gk = {"gelmedi_kes": "kes", "gelmedi_tam": "tam"}.get(gel_karar.get((pid, gg)))
                gel_gunler.append({"gun": gg, "saat": round(gsaat, 2), "tutar": _tl(gt), "karar": gk})
                if gk == "kes":
                    gel_kes_gun, gel_kes_saat = gel_kes_gun + 1, gel_kes_saat + gsaat
                    kesilen.add(gg)
                elif gk is None:
                    gel_kararsiz += 1
                    if not e.get("onay"):
                        uyari.append(f"{gg[8:10]}.{gg[5:7]} planlıydı, gelmedi — kes → {_tl_tr(gt)} ya da tam al (karar ver)")
        if gel_uyari and not e.get("onay"):
            uyari.append(gel_uyari)
        if kesilen and (o.get("mesai_gun") or {}).keys() & kesilen:   # 23 Ara: gelmediği (kesilen) günün planlı fazla mesaisi ödeniyordu
            mg = {g: s for g, s in o["mesai_gun"].items() if g not in kesilen}
            o = {**o, "mesai_gun": mg, "mesai_saat": round(sum(mg.values()), 2)}
        if yari:
            saat = float(e["calisma_saat"]) if e.get("calisma_saat") is not None else o.get("calisma_saat", 0)
            sat = int(u.get("saatlik") or 0)
            oran = u.get("saatlik_oran") or Decimal(sat)   # Kasım'dan otomatik: tam taban ÷ 285 (Tanımlar ay_ucretleri — TEK yer)
            if not saat and e.get("calisma_saat") is None and gun > 0 and not (o.get("plan_yok") or oneri.get(PLAN_YOK))                     and not o.get("guvenilmez_gun"):   # Fable: çıkışı okutulmamış girişte "QR girişi yok" demesin (üstteki uyarı söylüyor)
                uyari.append("Bu ay vardiya da QR girişi de yok — ödenecek 0 ₺; doğruysa geç, değilse Vardiya planına yaz ya da elle saat gir")   # F4.3 M-1
            if not sat:
                uyari.append("Saatlik ücret tanımsız — Tanımlar → Personel")
            kalemler.append({"kod": "saat", "ad": f"Çalışma {saat:g} saat × {str((oran / 100).quantize(Decimal('0.01'))).replace('.', ',')} ₺"
                             + (" (asgari ÷ 285)" if u.get("saatlik_otomatik") else "") + (" (elle)" if e.get("calisma_saat") is not None else " (plan / QR)"),
                             "tutar": _tl(int((Decimal(str(saat)) * oran).quantize(Decimal(1), rounding=ROUND_HALF_UP)))})
            if gel_kes_gun:   # yarı: saat plandan ödendi → kes dendiyse o günün plan saati düşer
                kalemler.append({"kod": "gelmedi", "ad": f"Gelmedi {gel_kes_gun} gün · {gel_kes_saat:g} saat (kes dendi)",
                                 "tutar": -_tl(int((Decimal(str(gel_kes_saat)) * oran).quantize(Decimal(1), rounding=ROUND_HALF_UP)))})
            if e.get("bayram_saat"):
                kalemler.append({"kod": "bayram", "ad": f"Bayram {float(e['bayram_saat']):g} saat × 2",
                                 "tutar": _tl(int((Decimal(str(e["bayram_saat"])) * oran * BAYRAM_KAT).quantize(Decimal(1), rounding=ROUND_HALF_UP)))})
        else:
            if not maas:
                uyari.append("Maaş tanımsız (0) — Tanımlar → Personel")
            kalemler.append({"kod": "taban", "ad": f"Taban: maaş/30 × {gun} gün", "tutar": _tl(maas * gun // AY_GUN)})
            mesai = float(e["mesai_saat"]) if e.get("mesai_saat") is not None else o.get("mesai_saat", 0)
            if mesai:
                kalemler.append({"kod": "mesai", "ad": f"Fazla mesai {mesai:g} saat" + (" (elle)" if e.get("mesai_saat") is not None else " (vardiya planı)"),
                                 "tutar": _tl(int(Decimal(str(mesai)) * maas / (AY_GUN * GUNLUK_SAAT)))})
            if e.get("bayram_saat"):
                kalemler.append({"kod": "bayram", "ad": f"Bayram {float(e['bayram_saat']):g} saat × 2",
                                 "tutar": _tl(int(Decimal(str(e["bayram_saat"])) * maas / (AY_GUN * GUNLUK_SAAT) * BAYRAM_KAT))})
            kes_gun = Decimal(str(e.get("eksik_gun") or 0)) + (Decimal(str(e.get("rapor_gun") or 0)) if e.get("rapor_kesinti") else 0)
            if gel_kes_gun and kes_gun:
                uyari.append(f"Elle eksik gün {kes_gun.normalize():f} + gelmedi kes {gel_kes_gun} gün — aynı gün iki kez kesilmiş olabilir, kontrol et")
            gel_kes = Decimal(gel_kes_gun)
            if kes_gun + gel_kes > gun:   # MA-2 kırpma ikisinin TOPLAMINA (Fable)
                gel_kes = max(Decimal(0), Decimal(gun) - min(kes_gun, Decimal(gun)))
            if gel_kes:
                kalemler.append({"kod": "gelmedi", "ad": f"Gelmedi {gel_kes:g} gün × maaş/30 (kes dendi)", "tutar": -_tl(int(gel_kes * maas / AY_GUN))})
            if kes_gun > gun:   # matris MA-2 (Fable L4b A): çalışılan günden fazla kesinti hak edişi eksiye düşürürdü — kırp + uyar
                uyari.append(f"Eksik gün {kes_gun.normalize():f} çalışılan {gun} günden fazla — {gun} gün sayıldı")
                kes_gun = Decimal(gun)
            if kes_gun:
                kalemler.append({"kod": "eksik", "ad": f"Eksik gün {kes_gun:g} × maaş/30", "tutar": -_tl(int(kes_gun * maas / AY_GUN))})
        yemek_dusen, yemek_dusen_sayi = [], 0
        if u.get("yemek"):
            yk = _yemek_kalemi(yemek_k, pid, int(u["yemek"]), gun, uyari)
            yemek_dusen = yk.pop("dusen", [])
            yemek_dusen_sayi = yk.pop("dusen_sayi", 0)
            kalemler.append(yk)
        if u.get("yol"):
            kalemler.append({"kod": "yol", "ad": f"Yol: aylık × {gun}/30", "tutar": _tl(int(u["yol"]) * gun // AY_GUN)})
        # ⏰ geç kalma: kes → dakika × dakika ücreti (tam: maaş/30/9,5/60 — mesai ile AYNI birim · yarı: saatlik/60), ₺ tam sayı
        dk_ucret = ((u.get("saatlik_oran") or Decimal(int(u.get("saatlik") or 0))) / 60) if yari else (Decimal(maas) / (AY_GUN * GUNLUK_SAAT * 60))   # kuruş / dk
        gec_gunler, gec_kararsiz, kes_top, kes_dk, kes_n = [], 0, 0, 0, 0
        for (gp, gg), gdk in sorted(gec_map.items(), key=lambda z: z[0][1]):
            if gp != pid:
                continue
            gt = int((Decimal(gdk) * dk_ucret / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP)) * 100
            gk = {"gec_kes": "kes", "gec_tam": "tam"}.get(gec_karar.get((pid, gg)))
            gec_gunler.append({"gun": gg, "dk": gdk, "tutar": _tl(gt), "karar": gk})
            if gk == "kes":
                kes_top, kes_dk, kes_n = kes_top + gt, kes_dk + gdk, kes_n + 1
            elif gk is None:
                gec_kararsiz += 1
                if not e.get("onay"):
                    uyari.append(f"{gg[8:10]}.{gg[5:7]} · {gdk} dk geç — kes → {_tl_tr(gt)} ya da tam al (karar ver)")
        if gec_gunler and not dk_ucret:
            uyari.append("Ücret tanımsız — geç kalma tutarı hesaplanamadı")
        if gec_uyari and not e.get("onay"):
            uyari.append(f"Geç kalma ölçülemedi — {gec_uyari.replace('⚠', '').strip()}")
        if kes_top:
            pozitif = max(0, sum(_kurus(k["tutar"]) for k in kalemler))
            if kes_top > pozitif:
                uyari.append("Geç kalma kesintisi kalan hak edişi aşıyordu — kalan kadar kesildi")
                kes_top = pozitif
        if kes_top:
            kalemler.append({"kod": "gec", "ad": f"Geç kalma {kes_n} gün · {kes_dk} dk (kes dendi)", "tutar": -_tl(kes_top)})
        if e.get("duzeltme"):
            kalemler.append({"kod": "duzeltme", "ad": "Düzeltme" + (f" — {e.get('aciklama')}" if e.get("aciklama") else ""), "tutar": _tl(e["duzeltme"])})
        # Onaylı ay: kalemler dondurulur (sonradan değişen ücret/vardiya geçmişi bozmaz)
        if e.get("onay") and e.get("kalemler"):
            kalemler = __import__("evvel_yeni_cekirdek").json_ac(e["kalemler"], [])
        # 23 Ara: verilen prim hak edişe de yazılır — önce yalnız 'ödenen'e giriyordu: kişinin maaşından düşüyor, gidere hiç girmiyordu.
        # Onaydan sonra verilen prim de sayılsın diye dondurulmuş kalemde değil, ödemeden okunur.
        prim = od.get("Prim", 0)
        kalemler = [k for k in kalemler if k.get("kod") != "prim"] + _prim_kalemi(prim)
        hak = sum(_kurus(k["tutar"]) for k in kalemler)
        gunluk, yemek_kaybi = (_gunluk_dokum(p, ay_bas, ay_son, bugun, gun, yari, maas, u, o, e, kalemler, gec_gunler, gel_gunler, hak)
                               if sadece and not e.get("onay") else (None, 0))   # Codex L6: onaylı ay dondurulmuş kalemlerle gösterilir, canlı dağıtım yok
        din = devir_in.get(pid, 0)
        mahsup = min(avans + din, max(hak - prim, 0))   # prim elden verildi — avans ondan düşülmez
        ek = {"gun": gun, "ay_acik": acik, "uyari": uyari, "avans_devir_onceki": _tl(din),
              "hesap_saat": saat if yari else None,   # avans tavanı bunu okur (Fable O-3: _yeni_oneri ikinci kez çalışmasın)
              "yemek_hak": next((k["tutar"] for k in kalemler if k["kod"] == "yemek"), 0), "yemek_dusen": yemek_dusen,
              "gec_gunler": gec_gunler, "gec_kararsiz": gec_kararsiz, "gelmedi_gunler": gel_gunler, "gelmedi_kararsiz": gel_kararsiz, "gelmedi_okunamadi": gel_okunamadi,
              **({"gunluk": gunluk, "yemek_kaybi": _tl(yemek_kaybi), "dokum_bugun": bugun.isoformat(), "yemek_dusen_sayi": yemek_dusen_sayi} if gunluk is not None else {})}
        satir.append(_satir(p, ay, hak, kalemler, mahsup, avans, din, odenen, od, e, u, "evvel_yeni", ek, yari))
    satir.sort(key=lambda x: (not x["aktif"], x["ad"]))
    return satir


def _prim_kalemi(prim: int) -> list:
    return [{"kod": "prim", "ad": "Prim (verildi)", "tutar": _tl(prim)}] if prim else []


def ucreti_isleyen_pasifler(cur) -> list:
    """PUBLIC (Tanımlar › bekleyen iş) — pasif, ayrılış günü yok ama aylık / saatlik ücreti olan kişiler."""
    from evvel_yeni_cekirdek import bugun as _bugun
    from evvel_yeni_tanim_api import tanim_listesi
    u = _ucretler(cur, _bugun().strftime("%Y-%m"))
    return [p for p in tanim_listesi(cur, "ey_personel", ("ad", "aktif", "cikis")) if not p["aktif"] and not p.get("cikis")
            and any(int((u.get(p["id"]) or {}).get(k) or 0) for k in ("maas", "yemek", "saatlik", "yol"))]


def _satir(p, ay, hak, kalemler, mahsup, avans, din, odenen, od, e, u, kaynak, ek, yari, devir_eski=0):
    kalan = hak - mahsup - odenen
    devir = max(0, avans + din - mahsup) if kaynak == "evvel_yeni" else max(0, devir_eski)
    yemek_hak = _kurus(ek.get("yemek_hak") or 0)
    yemek_kalan = max(0, yemek_hak - od.get("Yemek ücreti", 0))
    return {
        "personel_id": p["id"], "ad": p["ad"], "sube_id": p.get("sube_id"), "gorev": p.get("gorev"), "aktif": bool(p.get("aktif", True)),
        "cikis": p["cikis"].isoformat() if p.get("cikis") else None, "calisma_turu": "yari" if yari else "tam", "ay": ay, "kaynak": kaynak,
        "kalemler": kalemler, "hak_edis": _tl(hak), "avans": _tl(avans), "avans_mahsup": _tl(mahsup), "odenen": _tl(odenen),
        "odeme_kalemleri": {k: _tl(v) for k, v in od.items()}, "kalan": _tl(kalan), "avans_devir_sonraki": _tl(devir),
        "oneri": {"Maaş": _tl(max(0, kalan - yemek_kalan)), "Yemek ücreti": _tl(min(yemek_kalan, max(kalan, 0)))},
        "onay": bool(e.get("onay")), "onaylayan": e.get("onaylayan"),
        "elle": {k: (float(e[k]) if isinstance(e.get(k), Decimal) else e.get(k)) for k in
                 ("eksik_gun", "rapor_gun", "rapor_kesinti", "bayram_saat", "mesai_saat", "calisma_saat", "aciklama")} | {"duzeltme": _tl(e.get("duzeltme") or 0)},
        **ek,
    }


AVANS_SABIT_TAVAN = 2_000_000   # 20.000 ₺ (kuruş) — eski avans_service ile AYNI kural (sahip 20 Eki: "eski oran")
AVANS_HAKEDIS_ORAN = 0.50       # bugüne kadarki hak edişin %50'si
AVANS_NET_ORAN = 0.30           # ay sonu beklenen netin %30'u


def avans_tavani(cur, personel_id: str, gun: Optional[date] = None) -> dict:
    """PUBLIC (Avans modülü) — hak edişin sahibi Maaş: tavan = min(20.000 ₺, bugüne kadarki hak ediş × %50, beklenen net × %30);
    ikisi de ölçülemiyorsa 0 (hak ediş oluşmadan avans açılmaz — eski kural). Kuruş. Beklenen: tam zamanlı maaş+yemek+yol,
    yarı zamanlı (ayın vardiya planı / güvenilir QR saati) × saatlik."""
    from evvel_yeni_cekirdek import is_gunu as _ig
    ay = (gun or _ig()).strftime("%Y-%m")
    _hazirla(cur)
    r = next(iter(hesapla(cur, ay, sadece=str(personel_id))), None)
    prim = next((_kurus(k["tutar"]) for k in (r or {}).get("kalemler") or [] if k.get("kod") == "prim"), 0)
    hak = _kurus(r["hak_edis"]) - prim if r else 0
    u = _ucretler(cur, ay).get(str(personel_id)) or {}
    if r and r.get("calisma_turu") == "yari":
        saat = r.get("hesap_saat")
        if saat is None:   # eski dönem satırı (1 Kasım öncesi) — hesapla saat üretmedi
            saat = (_yeni_oneri(cur, ay).get(str(personel_id)) or {}).get("calisma_saat", 0)
        bek = int((Decimal(str(saat)) * (u.get("saatlik_oran") or Decimal(int(u.get("saatlik") or 0)))).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    else:
        bek = int(u.get("maas") or 0) + int(u.get("yemek") or 0) + int(u.get("yol") or 0)
    aday = [AVANS_SABIT_TAVAN] + ([int(hak * AVANS_HAKEDIS_ORAN)] if hak > 0 else []) + ([int(bek * AVANS_NET_ORAN)] if bek > 0 else [])
    # 23 Ara: hak ediş oluşmadan avans açılmaz (hak 0 iken beklenen maaşın %30'u kadar tavan görünüyordu)
    return {"ay": ay, "tavan": 0 if hak <= 0 else min(aday), "hakedis": hak, "beklenen": bek, "onay": bool(r and r.get("onay")),
            "avans_toplam": _kurus(r["avans"]) if r else 0, "maas_odendi": bool(r and (r.get("odeme_kalemleri") or {}).get("Maaş"))}


def _gunluk_dokum(p, ay_bas, ay_son, bugun, gun, yari, maas, u, o, e, kalemler, gec_gunler, gel_gunler, hak) -> tuple:
    """📅 Telefon gün gün döküm (sahip 30 Eki "bugün … ₺ hak kazandın · toplam · yemek molası kaybın · gün gün liste" · Codex B):
    AYNI hesabın günlere dağılımı — tam: maaş/30 + yemek/30 (kuruş artığı son güne, ay toplamıyla kuruşu kuruşuna) + o günün planlı mesaisi;
    yarı: o günün saati × saatlik oran (+ yemek/30). Kes dendiyse geç / gelmedi o günden düşer. Yemek molası kaybı AYRI (tam yemek −
    hak edilen yemek). Elle girilen / ay geneli kalan (düzeltme, bayram, eksik gün, kırpma) tek "ay geneli" satırı — toplam = hak ediş.
    Dönüş (kuruş): ([{gun, tutar}], yemek_kaybi)."""
    bas = max(ay_bas, p["giris"]) if p.get("giris") else ay_bas
    yemek = int(u.get("yemek") or 0)
    gunler = {}
    if yari:
        oran = u.get("saatlik_oran") or Decimal(int(u.get("saatlik") or 0))
        if e.get("calisma_saat") is None:
            for g, sa in (o.get("gun_saat") or {}).items():
                gunler[g] = int((Decimal(str(sa)) * oran).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    # Codex L6: ücret günü (≤30) TAKVİM günlerine yayılır (31 / 28 günlük ay) — ay toplamı aynı, kuruş artığı son güne
    son = min(x for x in (ay_son, bugun, p.get("cikis")) if x)   # Codex L6: hesapla'nın gün sayısıyla AYNI "bugün"
    takvim = [(bas + timedelta(days=i)).isoformat() for i in range((son - bas).days + 1)] if son >= bas else []
    toplam = (yemek * gun // AY_GUN) + (0 if yari else maas * gun // AY_GUN)
    if takvim:
        sabit, artik = divmod(toplam, len(takvim))
        for i, g in enumerate(takvim):
            gunler[g] = gunler.get(g, 0) + sabit + (artik if i == len(takvim) - 1 else 0)
    if not yari and e.get("mesai_saat") is None:
        for g, ms in (o.get("mesai_gun") or {}).items():
            if g in gunler:
                gunler[g] += int(Decimal(str(ms)) * maas / (AY_GUN * GUNLUK_SAAT))
    notlar = {}
    for x, ad in [(x, "geç kaldın") for x in gec_gunler] + [(x, "gelmedin") for x in gel_gunler]:
        if x.get("karar") == "kes" and x["gun"] in gunler:
            gunler[x["gun"]] -= _kurus(x["tutar"])
            notlar[x["gun"]] = ad
    yemek_hak = next((_kurus(k["tutar"]) for k in kalemler if k.get("kod") == "yemek"), 0)
    yemek_kaybi = max(0, (yemek * gun // AY_GUN if yemek else 0) - yemek_hak)
    liste = [{"gun": g, "tutar": t, "not": notlar.get(g)} for g, t in sorted(gunler.items())]
    kalan = hak - sum(gunler.values()) + yemek_kaybi
    if liste and abs(kalan) < 100:   # kuruş yuvarlaması → son güne
        liste[-1]["tutar"] += kalan
    elif kalan:
        liste.append({"gun": None, "tutar": kalan, "not": None})   # ay geneli (elle düzeltme / bayram / eksik gün / kırpma)
    return liste, yemek_kaybi


def kisi_ozet(cur, personel_id: str, gun: Optional[date] = None) -> dict:
    """PUBLIC (telefon · T4 · sahip 21 Eki K1 "canlı tahmin görünsün" + 30 Eki "1 Kasım'dan itibaren doğru gösterilsin"): kişinin BU AYKİ
    tahmini hak edişi — Maaşlar ekranıyla AYNI hesap (hesapla, sadece=pid; ikinci hesap yok). Yalnız kendi rakamı: döküm, avans düşülen,
    ödenen, kalan. Merkezin uyarıları / başkasının rakamı / ücret tablosu dönmez. Kuruş değil ₺ (ekran biçimi)."""
    from evvel_yeni_cekirdek import is_gunu as _ig
    ay = (gun or _ig()).strftime("%Y-%m")
    _hazirla(cur)
    r = next(iter(hesapla(cur, ay, sadece=str(personel_id))), None)
    if not r:
        return {"ay": ay, "yok": True}
    saat = r.get("hesap_saat")
    # sahip 30 Eki: "telefonlarında günlük hak ediş yazsın yeterli, saatlik ücretin yazmasına gerek yok" → ücret / formül dönmez, sade ad
    AD = {"taban": "Maaş", "saat": f"Çalışma ({saat:g} saat)" if saat else "Çalışma", "yemek": "Yemek", "yol": "Yol",
          "mesai": "Fazla mesai", "bayram": "Bayram çalışması", "eksik": "Eksik gün", "gec": "Geç kalma kesintisi", "gelmedi": "Gelmediğin gün", "duzeltme": "Düzeltme", "prim": "Prim"}
    bugun_g = r.get("dokum_bugun") or (gun or _ig()).isoformat()   # döküm ile aynı gün (Codex L6)
    gl = r.get("gunluk") or []
    return {"ay": ay, "calisma_turu": r.get("calisma_turu"), "hak_edis": r["hak_edis"], "onay": bool(r.get("onay")),
            "bugun": _tl(next((x["tutar"] for x in gl if x["gun"] == bugun_g), 0)), "yemek_kaybi": r.get("yemek_kaybi", 0),
            "yemek_dusen_sayi": r.get("yemek_dusen_sayi", 0),   # Fable: yalnız sayı (formül / dakika yok) · çalışılan − hak günü (Codex)
            "gunluk": [{"gun": x["gun"], "tutar": _tl(x["tutar"]), "not": x.get("not")} for x in reversed(gl)],
            "kalemler": [{"ad": AD.get(k.get("kod"), "Diğer"), "tutar": k["tutar"]} for k in r.get("kalemler") or [] if k.get("tutar")],
            "avans_mahsup": r["avans_mahsup"], "odenen": r["odenen"], "kalan": r["kalan"]}


def calisilan_subeler(cur, bas: date, son: date) -> dict:
    """PUBLIC (adım 183 · sahip 22 Ara "qr girişin sayılması mantıklı" · Fable + Codex): {pid: {"gun": {şube: gün payı}, "saat": {şube: saat}}}.
    Şube ÖNCE QR'dan; QR yoksa panel izi, o da yoksa vardiya planı (unutulan okutma). Aynı gün iki şube → saat oranında bölünür.
    Çıkışı okutulmamış / gece kapatılmış QR'ın süresi güvenilmez → planın saati, o da yoksa 8 saat. Yeni panel başlangıcından (1 Kasım) önce boş.
    Yoklama modülü kapalı / okunamadı → None (çağıran kadro yedeğine düşer ve bunu söyler)."""
    from evvel_yeni_cekirdek import panel_baslangic
    pb = panel_baslangic(cur)
    bas = max(bas, pb)
    if son < bas:
        return {}
    _, qr = _yeni_yoklama(cur, bas, son)
    if qr is None:
        return None
    plan, _d = _plan_satirlari(cur, bas, son)
    P, G = {}, {}
    for x in plan:
        if x.get("sid"):
            k = (x["pid"], x["tarih"])
            P.setdefault(k, {})
            P[k][x["sid"]] = P[k].get(x["sid"], 0.0) + float(x.get("saat") or 0)
    for x in qr:
        k = (x["pid"], x["tarih"])
        guvenilir = x.get("cikis_ts") and x.get("cikis_tur") != "gece_otomatik"
        s = (x["cikis_ts"] - x["giris_ts"]).total_seconds() / 3600.0 if guvenilir else (P.get(k, {}).get(x["sid"]) or 8.0)
        G.setdefault(k, {})
        G[k][x["sid"]] = G[k].get(x["sid"], 0.0) + max(0.0, s)
    for x in _yeni_panel_izi(cur, bas, son, pb):
        k = (x["pid"], x["tarih"])
        if k not in G:
            G[k] = {x["sid"]: P.get(k, {}).get(x["sid"]) or 8.0}
    for k, v in P.items():
        G.setdefault(k, v)
    out = {}
    for (pid, _g), v in G.items():
        top = sum(v.values())
        if top <= 0:
            continue
        o = out.setdefault(pid, {"gun": {}, "saat": {}})
        for sid, s in v.items():
            o["gun"][sid] = o["gun"].get(sid, 0.0) + s / top
            o["saat"][sid] = o["saat"].get(sid, 0.0) + s
    return out


def personel_giderleri(cur, ay: str, kesim: Optional[date] = None) -> list:
    """GİDER için: [(sube_id|None, hak kuruş, ad, tahmini)] — hak edişten, çalışma ayına, BİR KEZ. kesim: hesapla ile aynı (Şube kazancı)."""
    out = []
    ay_gun = (_ay_sinir(ay)[1] - _ay_sinir(ay)[0]).days + 1
    for r in hesapla(cur, ay, kesim=kesim):
        h = _kurus(r["hak_edis"])
        if kesim and not (r.get("cikis") and str(r["cikis"])[:10] <= kesim.isoformat()):   # ay içinde ayrılanın hak edişi kesindir (Fable) · aylık sabitler gelirle aynı paydada: maaş/30 değil maaş/ayın günü (31 çeken ayda ay sonuna doğru fazla yazılıyordu)
            h -= sum(int(_kurus(k["tutar"]) * (1 - Decimal(AY_GUN) / ay_gun)) for k in r.get("kalemler") or [] if k["kod"] in ("taban", "yol"))
        if h:
            out.append({"sube_id": r["sube_id"], "tutar": h, "ad": r["ad"], "tahmini": not r["onay"] and r["kaynak"] == "evvel_yeni",
                        "kaynak": r["kaynak"], "pid": r["personel_id"], "yari": (r.get("calisma_turu") == "yari")})
    return out


@router.get("/liste")
def maas_liste(ay: Optional[str] = None):
    from evvel_yeni_cekirdek import bugun as _bugun
    a_ = (ay or _ay_kaydir(_bugun().strftime("%Y-%m"), -1))[:7]   # varsayılan: ödenecek ay = geçen ay
    with db() as (conn, cur):
        _hazirla(cur)
        sube_ad = __import__("evvel_yeni_tanim_api").adlar(cur, "ey_sube")
        rows = hesapla(cur, a_)
        yh = _yeni_hesap(cur)
    for r in rows:
        r["sube_ad"] = sube_ad.get(r["sube_id"]) or "Ortak"
    T = lambda k: round(sum(r[k] for r in rows), 2)  # noqa: E731
    return {"ay": a_, "eski_mod": a_ < yh, "personel": rows,
            # kalan = ödenecekler; fazla ödenen ayrı durur (biri fazla almışsa öbürünün alacağını küçültmesin)
            "toplam": {"hak_edis": T("hak_edis"), "avans_mahsup": T("avans_mahsup"), "odenen": T("odenen"),
                       "kalan": round(sum(max(0, r["kalan"]) for r in rows), 2), "fazla": round(sum(max(0, -r["kalan"]) for r in rows), 2)},
            "kapali": a_ <= KAPALI_SON_AY,
            "not": ("Evvel Yeni (1 Ekim) öncesi ay: maaşlar ödenmiş ve kapanmış sayılır. " if a_ <= KAPALI_SON_AY else "")
            + ("Ekim ve öncesi eski sistemin hesabıyla (avans düşülmüş net + mahsup). " if a_ < yh else "")
            + "Kalan = hak ediş − avans mahsubu − ödenen (maaş, yemek, prim). SGK/vergi kişinin bakiyesini kapatmaz."}


class GecKararBody(BaseModel):
    karar: str                       # kes | tam
    gun: Optional[str] = None        # tek gün (YYYY-AA-GG); hepsi=True ise kararsız bütün geç günler
    hepsi: bool = False
    tur: str = "gec"                 # gec | gelmedi (aynı uç, aynı karar tablosu)


@router.post("/{pid}/{ay}/gec-karar")
def gec_karar(pid: str, ay: str, b: GecKararBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    """⏰ Geç kalma kararı (sahip 28 Eki · Fable L4b A): gün başına kes | tam — ey_personel_yoklama_karar (izin ile aynı örüntü:
    yeni karar eskisini iptal_zaman ile kapatır, silme yok). Yalnız o gün HÂLÂ 'geç' ise geçerli; onaylı ayda değişmez (409)."""
    import uuid as _uuid
    from evvel_yeni_cekirdek import aktor as _aktor
    if b.karar not in ("kes", "tam"):
        raise HTTPException(400, "Karar 'kes' ya da 'tam' olmalı")
    if b.tur not in ("gec", "gelmedi"):
        raise HTTPException(400, "Tür 'gec' ya da 'gelmedi' olmalı")
    with db() as (conn, cur):
        _hazirla(cur)
        _kisi_ay_dogrula(cur, pid, ay)
        if ay[:7] < _yeni_hesap(cur):
            raise HTTPException(400, "Ekim ve öncesi eski sistemin hesabıyla kapanır")
        kim = _aktor(cur, x_evvel_oturum)
        _ay_kilidi(cur, pid, ay)
        cur.execute("SELECT onay FROM ey_maas_ay WHERE personel_id=%s AND ay=%s", (pid, ay[:7]))
        r = cur.fetchone()
        if r and dict(r)["onay"]:
            raise HTTPException(409, "Bu ay onaylanmış — önce onayı kaldır")
        s = next(iter(hesapla(cur, ay[:7], sadece=pid)), None) or {}
        gunler = [g["gun"] for g in s.get(f"{b.tur}_gunler") or []
                  if (b.hepsi and not g["karar"]) or (not b.hepsi and g["gun"] == (b.gun or "")[:10])]
        if not gunler:
            raise HTTPException(409, "Bu gün " + ("geç kalma" if b.tur == "gec" else "gelmeyen gün") + " listesinde yok — sayfayı yenile")
        for g in gunler:
            cur.execute("""UPDATE ey_personel_yoklama_karar SET iptal_zaman=NOW(), iptal_kim=%s
                            WHERE personel_id=%s AND tarih=%s AND karar IN (%s, %s) AND iptal_zaman IS NULL""",
                        (kim, pid, g, b.tur + "_kes", b.tur + "_tam"))
            cur.execute("""INSERT INTO ey_personel_yoklama_karar (id, personel_id, tarih, karar, izin_bitis, aciklama, degistiren)
                           VALUES (%s,%s,%s,%s,NULL,%s,%s)""", (str(_uuid.uuid4()), pid, g, b.tur + "_" + b.karar,
                           "maaş · " + ("geç kalma" if b.tur == "gec" else "gelmeyen gün") + " kararı", kim))
    return {"ok": True, "mesaj": f"{len(gunler)} {'geç' if b.tur == 'gec' else 'gelmeyen'} gün: " + ("maaştan kesilecek" if b.karar == "kes" else "tam alınacak (kesilmez)")}


class ElleBody(BaseModel):
    eksik_gun: Optional[Decimal] = None
    rapor_gun: Optional[Decimal] = None
    rapor_kesinti: Optional[bool] = None
    bayram_saat: Optional[Decimal] = None
    mesai_saat: Optional[Decimal] = None        # boş gönderilirse vardiya önerisi
    calisma_saat: Optional[Decimal] = None
    duzeltme: Optional[TrTutar] = None
    aciklama: Optional[str] = None
    mesai_oneriye_don: bool = False
    saat_oneriye_don: bool = False


def _kisi_ay_dogrula(cur, pid: str, ay: str) -> None:
    """Sim 26 Eki: POST /maas/takvim/karar yanlış yolu bu uca düşüp personel 'takvim' · ay 'karar' satırı YAZDI — kişi gerçek, ay YYYY-AA olmalı."""
    import re as _re
    gecerli = bool(_re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", str(ay)))
    if not gecerli and len(str(ay)) == 10:
        try:
            date.fromisoformat(str(ay))
            gecerli = True
        except ValueError:
            gecerli = False
    if not gecerli:
        raise HTTPException(400, "Ay biçimi YYYY-AA olmalı")
    from evvel_yeni_tanim_api import tanim_oku
    if not tanim_oku(cur, "ey_personel", pid, ("ad",)):
        raise HTTPException(404, "Personel bulunamadı")


@router.post("/{pid}/{ay}")
def maas_elle(pid: str, ay: str, b: ElleBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    from evvel_yeni_cekirdek import aktor as _aktor
    eski_hak = False
    with db() as (_c0, _k0):
        _kisi_ay_dogrula(_k0, pid, ay)
        if ay[:7] < _yeni_hesap(_k0):
            # 🟡 E8: eski bordroda OLMAYAN Evvel Yeni personelinin hak edişi elle girilir — yalnız o satır, yalnız hak (duzeltme) + gerekçe
            satir_ = next((x for x in hesapla(_k0, ay[:7], sadece=pid) if x["personel_id"] == pid), None)
            diger = any(getattr(b, k) not in (None, 0, False) for k in ("eksik_gun", "rapor_gun", "rapor_kesinti", "bayram_saat", "mesai_saat", "calisma_saat"))
            if not (satir_ and satir_.get("elle_hak_acik")) or diger or b.mesai_oneriye_don or b.saat_oneriye_don:
                raise HTTPException(400, "Ekim ve öncesi eski sistemin hesabıyla kapanır")
            if b.duzeltme is not None and _kurus(b.duzeltme) < 0:
                raise HTTPException(400, "Hak ediş eksi olamaz")
            eski_hak = True
    if b.duzeltme and not (b.aciklama or "").strip():
        raise HTTPException(400, "Düzeltmenin gerekçesini yaz")
    for k, ad in (("eksik_gun", "Eksik gün"), ("rapor_gun", "Rapor günü"), ("bayram_saat", "Bayram saati"), ("mesai_saat", "Mesai saati"),
                  ("calisma_saat", "Çalışma saati")):   # matris MA-1 (Fable L4b A): eksi gün / saat gizli ek ya da kesinti olurdu — o iş Düzeltme'nin
        if getattr(b, k) is not None and getattr(b, k) < 0:
            raise HTTPException(400, f"{ad} eksi olamaz — ek ödeme / kesinti için Düzeltme'yi gerekçesiyle kullan")
    with db() as (conn, cur):
        _hazirla(cur)
        kim = _aktor(cur, x_evvel_oturum)
        _ay_kilidi(cur, pid, ay)   # Codex 5. tur: onay ile elle yazım yarışmasın (onay okumasından ÖNCE)
        cur.execute("SELECT onay FROM ey_maas_ay WHERE personel_id=%s AND ay=%s", (pid, ay[:7]))
        r = cur.fetchone()
        if r and dict(r)["onay"]:
            raise HTTPException(409, "Bu ay onaylanmış — önce onayı kaldır")
        cur.execute("INSERT INTO ey_maas_ay (personel_id, ay, degistiren) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (pid, ay[:7], kim))
        set_, prm = [], []
        for k in (("aciklama",) if eski_hak else ("eksik_gun", "rapor_gun", "rapor_kesinti", "bayram_saat", "aciklama")):
            v = getattr(b, k)
            if v is not None:
                set_.append(f"{k}=%s")
                prm.append(v.strip()[:200] if isinstance(v, str) else v)
        if b.duzeltme is not None:
            set_.append("duzeltme=%s")
            prm.append(_kurus(b.duzeltme))
        if b.mesai_oneriye_don:
            set_.append("mesai_saat=NULL")
        elif b.mesai_saat is not None:
            set_.append("mesai_saat=%s")
            prm.append(b.mesai_saat)
        if b.saat_oneriye_don:
            set_.append("calisma_saat=NULL")
        elif b.calisma_saat is not None:
            set_.append("calisma_saat=%s")
            prm.append(b.calisma_saat)
        if set_:
            cur.execute(f"UPDATE ey_maas_ay SET {', '.join(set_)}, degistiren=%s, zaman=NOW() WHERE personel_id=%s AND ay=%s",
                        prm + [kim, pid, ay[:7]])
    return {"ok": True, "mesaj": "Kaydedildi"}


@router.post("/{pid}/{ay}/onay")
def maas_onay(pid: str, ay: str, kaldir: bool = False, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Onay: ayın kalemleri DONDURULUR (ücret/vardiya sonradan değişse de bu ay bozulmaz); gider 'kesin' olur."""
    from evvel_yeni_cekirdek import aktor as _aktor
    with db() as (_c0, _k0):
        _kisi_ay_dogrula(_k0, pid, ay)
        if ay[:7] < _yeni_hesap(_k0):
            raise HTTPException(400, "Ekim ve öncesi eski sistemin hesabıyla kapanır")
    with db() as (conn, cur):
        _hazirla(cur)
        kim = _aktor(cur, x_evvel_oturum)
        _ay_kilidi(cur, pid, ay)   # vardiya yazması bu kişi-ayda sürüyorsa bitmesini bekle (hesap güncel planla donar)
        if kaldir:
            cur.execute("UPDATE ey_maas_ay SET onay=FALSE, kalemler=NULL, onaylayan=%s, onay_zaman=NOW() WHERE personel_id=%s AND ay=%s",
                        (kim, pid, ay[:7]))
            return {"ok": True, "mesaj": "Onay kaldırıldı — yeniden hesaplanır"}
        r = next(iter(hesapla(cur, ay[:7], sadece=pid)), None)
        if not r:
            raise HTTPException(404, "Bu ay için personel satırı yok")
        from evvel_yeni_cekirdek import is_gunu as _ig
        if r.get("ay_acik") or _ig().strftime("%Y-%m") <= ay[:7]:   # Codex L6: 00:00–02:00 ayın son iş günü hâlâ açık
            raise HTTPException(400, "Ay bitmeden onaylanamaz")
        if r.get("gec_kararsiz"):   # Fable L4b K5: karar verilmeden 'tam' sessizce kalıplaşmasın
            raise HTTPException(409, f"{r['gec_kararsiz']} geç gün kararsız — kişi penceresinde 'Kes' ya da 'Tam al' de (ya da 'Hepsine tam')")
        if r.get("gelmedi_okunamadi"):
            raise HTTPException(409, "Gelmeyen günler ölçülemedi (yoklama / vardiya kapalı ya da okunamadı) — açılınca ya da sayfayı yenileyince onaylanır")
        if r.get("gelmedi_kararsiz"):
            raise HTTPException(409, f"{r['gelmedi_kararsiz']} gelmeyen gün kararsız — kişi penceresinde 'Kes' ya da 'Tam al' de (ya da 'Hepsine tam')")
        cur.execute("INSERT INTO ey_maas_ay (personel_id, ay, degistiren) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (pid, ay[:7], kim))
        cur.execute("""UPDATE ey_maas_ay SET onay=TRUE, kalemler=%s::jsonb, onaylayan=%s, onay_zaman=NOW()
                        WHERE personel_id=%s AND ay=%s""", (json.dumps(r["kalemler"], ensure_ascii=False), kim, pid, ay[:7]))
    return {"ok": True, "mesaj": f"{r['ad']} · {ay[:7]} onaylandı · hak ediş {_tl_tr(int(round(r['hak_edis'] * 100)))}"}


from evvel_yeni_cekirdek import tr_saat as _tr_saat   # Dalga 4 (F#4): saat biçimi TEK yerde — çekirdek


@router.get("/takvim")
def personel_takvim(ay: Optional[str] = None):
    """👥 PERSONEL TAKVİMİ (sahip 2026-10-16): "personellerin panel verilerinden bulundukları şubeler gün gün;
    panelde QR girişi olmadıysa izinlidir." Kaynak: 1 Kasım'dan önce eski panel QR'ı (gorev_yoklama), sonra yeni yoklama (Y3). Okurken yoklamanın gece kapatması çalışır.
    Gün: QR girişi varsa şube(ler) + giriş saati; yoksa 'izinli'; işe girişinden önce / ayrılışından sonra '—'."""
    from evvel_yeni_cekirdek import bugun as _bugun
    bugun = _bugun()
    a_ = (ay or bugun.strftime("%Y-%m"))[:7]
    ay_bas, ay_son = _ay_sinir(a_)
    with db() as (conn, cur):
        _hazirla(cur)
        sube_ad = __import__("evvel_yeni_tanim_api").adlar(cur, "ey_sube")
        from evvel_yeni_tanim_api import tanim_listesi
        kisiler = tanim_listesi(cur, "ey_personel", ("ad", "sube_id", "gorev", "giris", "cikis", "calisma_turu", "aktif"))
        cur.execute("SELECT personel_id, tarih, karar, izin_bitis FROM ey_personel_yoklama_karar WHERE iptal_zaman IS NULL ORDER BY zaman")
        kararlar = {}
        for r in cur.fetchall() or []:
            r = dict(r)
            kararlar.setdefault(r["personel_id"], []).append(r)
        yok = {}
        pb, yeni_qr = _yeni_yoklama(cur, ay_bas, ay_son)   # 1 Kasım'dan itibaren YENİ QR (Y3); öncesi eski panel QR'ı
        yoklama_kapali = yeni_qr is None
        yeni_qr = yeni_qr or []
        ar_qr = _eski_iz(cur, "qr", ay_bas, min(ay_son, pb - timedelta(days=1))) if ay_bas < pb else []   # Fable: Kasım+ arşivi boşuna okuma
        try:
            with savepoint(cur, "sp_ey_takvim"):
                if ar_qr is None:
                    cur.execute("""SELECT personel_id::text AS pid, tarih, sube_id::text AS sid, vardiya_tip, giris_ts, vardiya_disi
                                     FROM gorev_yoklama WHERE tarih BETWEEN %s AND %s AND tarih < %s ORDER BY giris_ts""", (ay_bas, ay_son, pb))
                for r in (ar_qr if ar_qr is not None else cur.fetchall() or []):
                    r = dict(r)
                    yok.setdefault((r["pid"], r["tarih"].isoformat()), []).append(r)
        except Exception as e:  # noqa: BLE001
            log.warning("personel takvim: yoklama okunamadı: %s", str(e)[:150])
        for r in yeni_qr:
            yok.setdefault((r["pid"], r["tarih"].isoformat()), []).append(
                {"pid": r["pid"], "tarih": r["tarih"], "sid": r["sid"], "vardiya_tip": "QR", "giris_ts": r["giris_ts"], "vardiya_disi": False})
        # Sahip (2026-10-16): "QR okutarak giriş yaptığı BÜTÜN şubeleri tara" —
        # (1) başka kimlikle (aynı kişinin ikinci kaydı) yazılmış QR'lar ADA göre kişiye bağlanır;
        # (2) QR okutmadan panelde açılış/kapanış/teslim yaptıysa o gün o şubede ÇALIŞTI sayılır (panel izi).
        from evvel_yeni_cekirdek import ad_anahtari as _n   # ad anahtarı TEK yerde (F#6)
        ey_ids = {p["id"] for p in kisiler}
        ad_kimlik = {}
        for p in kisiler:
            ad_kimlik.setdefault(_n(p["ad"]), p["id"])
        yabanci = {k[0] for k in yok if k[0] not in ey_ids}
        eslesmeyen = []
        if yabanci:
            eski_ad = _eski_iz(cur, "ad", ay_bas, ay_son)
            try:
                if eski_ad is None:
                    with savepoint(cur, "sp_ey_takvim_ad"):
                        cur.execute("SELECT id::text AS id, ad_soyad FROM personel WHERE id::text = ANY(%s)", (list(yabanci),))
                        eski_ad = {dict(r)["id"]: dict(r)["ad_soyad"] for r in cur.fetchall() or []}
            except Exception:  # noqa: BLE001
                eski_ad = {}
            for k in list(yok):
                if k[0] not in yabanci:
                    continue
                hedef = ad_kimlik.get(_n(eski_ad.get(k[0])))
                rows = yok.pop(k)
                if hedef:
                    yok.setdefault((hedef, k[1]), []).extend(rows)
                else:
                    eslesmeyen.append({"ad": eski_ad.get(k[0]) or k[0], "gun": k[1], "sube": sube_ad.get(rows[0]["sid"], rows[0]["sid"])})
        ar_panel = _eski_iz(cur, "panel", ay_bas, min(ay_son, pb - timedelta(days=1))) if ay_bas < pb else []
        panel = list(ar_panel or [])
        try:
            if ar_panel is None:
                with savepoint(cur, "sp_ey_takvim_panel"):
                    for sql in _ESKI_PANEL_SQL:
                        cur.execute(sql, (ay_bas, ay_son, pb))
                        panel += [dict(r) for r in cur.fetchall() or []]
        except Exception as e:  # noqa: BLE001
            log.warning("personel takvim: panel izi okunamadı: %s", str(e)[:150])
        panel += [{**r, "tip": r["tip_ad"]} for r in _yeni_panel_izi(cur, ay_bas, ay_son, pb)]   # yeni dönem panel izi
        for r in panel:
            pid = r["pid"] if r["pid"] in ey_ids else ad_kimlik.get(_n(r.get("ad")))
            if not pid or not r.get("tarih"):
                continue
            key = (pid, r["tarih"].isoformat())
            if any(x["sid"] == r["sid"] for x in yok.get(key, [])):
                continue
            yok.setdefault(key, []).append({"pid": pid, "tarih": r["tarih"], "sid": r["sid"], "giris_ts": r["ts"], "vardiya_disi": False,
                                            "vardiya_tip": {"ACILIS": "panel: açılış", "KAPANIS": "panel: kapanış", "TESLIM": "panel: teslim"}.get(r["tip"], r["tip"]),
                                            "panel": True})
    # Sahip: Alsancak QR kullanmıyor → o ay HİÇ QR girişi olmayan şubenin personeline soru sorulmaz
    qr_sube = {r["sid"] for rows in yok.values() for r in rows if not r.get("panel")}
    gunler = []
    g = ay_bas
    while g <= ay_son:
        gunler.append(g.isoformat())
        g += timedelta(days=1)
    out = []
    for p in kisiler:
        pid = p["id"]
        calisti = any((pid, d) in yok for d in gunler)
        # Fable: ay içinde ayrılan (pasif ama çıkışı bu ay) kişi maaş listesinde vardı, takvimde yoktu → yalnız çıkışı AYDAN ÖNCE olan / çıkışsız pasif elenir
        if not calisti and ((p.get("giris") and p["giris"] > ay_son) or (p.get("cikis") and p["cikis"] < ay_bas)
                            or (not p.get("aktif", True) and not p.get("cikis"))):
            continue
        satir, say = [], {}
        mudur = __import__("evvel_yeni_tanim_api").mudur_mu(p.get("gorev"))   # TEK müdür kuralı (F#10)
        for d in gunler:
            dd = date.fromisoformat(d)
            rows = yok.get((pid, d)) or []
            if rows:
                subeler_g = []
                for r in rows:
                    ad = sube_ad.get(r["sid"], r["sid"])
                    if ad not in subeler_g:
                        subeler_g.append(ad)
                for ad in subeler_g:
                    say[ad] = say.get(ad, 0) + 1 / len(subeler_g)
                rows = sorted(rows, key=lambda r: (r.get("panel", False), str(r["giris_ts"] or "")))
                ilk = rows[0]["giris_ts"]
                girisler = []
                for r in rows:
                    girisler.append({"sube": sube_ad.get(r["sid"], r["sid"]), "saat": _tr_saat(r["giris_ts"]), "vardiya": r["vardiya_tip"],
                                     "panel": bool(r.get("panel"))})
                satir.append({"gun": d, "durum": "calisti", "subeler": subeler_g, "girisler": girisler,
                              "saat": _tr_saat(ilk),
                              "vardiya": sorted({r["vardiya_tip"] for r in rows}), "disi": any(r.get("vardiya_disi") for r in rows),
                              "qrsiz": all(r.get("panel") for r in rows)})
            elif dd > bugun:
                satir.append({"gun": d, "durum": "gelecek"})
            elif (p.get("giris") and dd < p["giris"]) or (p.get("cikis") and dd > p["cikis"]):
                satir.append({"gun": d, "durum": "yok"})
            elif mudur:
                satir.append({"gun": d, "durum": "mudur"})   # sahip: "müdürlerde QR aranmasın"
            else:
                satir.append({"gun": d, "durum": "izinli"})
        en_cok = max(say.items(), key=lambda x: x[1])[0] if say else None
        # İKİ GÜN KURALI: dünden geriye aralıksız ≥2 gün QR yok (ve kişi aktif) → SOR; verilen cevap o dönemi kapatır
        seri, son_qr = [], None
        for x in satir:
            if x["durum"] == "calisti":
                seri, son_qr = [], x["gun"]
            elif x["durum"] == "izinli":
                seri.append(x["gun"])
        dun = (bugun - timedelta(days=1)).isoformat()
        bugun_qr = any(x["gun"] == bugun.isoformat() and x["durum"] == "calisti" for x in satir)
        seri = [d for d in seri if d <= dun]
        soru = None
        qr_yok_sube = bool(p.get("sube_id")) and p["sube_id"] not in qr_sube
        if p.get("aktif", True) and not mudur and not qr_yok_sube and not yoklama_kapali and not bugun_qr and len(seri) >= 2 and seri[-1] == dun:
            cevapli = any(k["tarih"].isoformat() >= seri[0] and (k["karar"] in ("devam", "ayrildi") or
                          (k["karar"] == "izin" and (not k.get("izin_bitis") or k["izin_bitis"] >= bugun)))
                          for k in kararlar.get(pid, []))
            if not cevapli:
                soru = {"gun_sayisi": len(seri), "ilk_gun": seri[0], "son_qr": son_qr}
        izinde = next((k for k in reversed(kararlar.get(pid, [])) if k["karar"] == "izin" and (not k.get("izin_bitis") or k["izin_bitis"] >= bugun)), None)
        kayitli = sube_ad.get(p.get("sube_id")) if p.get("sube_id") else "Ortak"
        out.append({"personel_id": pid, "ad": p["ad"], "kayitli_sube": kayitli, "aktif": bool(p.get("aktif", True)),
                    "cikis": p["cikis"].isoformat() if p.get("cikis") else None, "calisma_turu": p.get("calisma_turu") or "tam",
                    "gunler": satir, "sube_gun": {k: round(v, 1) for k, v in sorted(say.items(), key=lambda x: -x[1])},
                    "calisti_gun": sum(1 for x in satir if x["durum"] == "calisti"),
                    "qrsiz_gun": sum(1 for x in satir if x["durum"] == "calisti" and x.get("qrsiz")), "izinli_gun": sum(1 for x in satir if x["durum"] == "izinli"),
                    "en_cok_sube": en_cok, "uyusmaz": bool(en_cok and kayitli != "Ortak" and en_cok != kayitli),
                    "soru": soru, "yillik_izinde": bool(izinde), "mudur": mudur, "sube_qr_yok": qr_yok_sube,
                    "izin_bitis": izinde["izin_bitis"].isoformat() if izinde and izinde.get("izin_bitis") else None})
    out.sort(key=lambda x: (not x["aktif"], x["kayitli_sube"] or "", x["ad"]))
    return {"ay": a_, "gunler": gunler, "personel": out, "subeler": sorted({s["ad"] for s in _ey_subeler_aktif()}),
            "sorulacak": [{"personel_id": x["personel_id"], "ad": x["ad"], **x["soru"]} for x in out if x.get("soru")],
            "uyari": "⚠ Yoklama modülü kapalı ya da okunamadı — 1 Kasım sonrası günler 'izinli' görünebilir, soru üretilmedi" if yoklama_kapali else None,
            "eslesmeyen": eslesmeyen,
            "not": "Kaynak: şube panelindeki QR girişi (bütün şubeler) + panel izi (QR okutmadan açılış/kapanış/teslim yaptıysa, çizgili kutu). "
                   "Hiçbiri yoksa 'izinli'. Bir günde iki şubeye girdiyse ikisi de yazılır."}



class YoklamaKararBody(BaseModel):
    personel_id: str
    karar: str                       # ayrildi | izin | devam
    tarih: Optional[str] = None      # sorunun başladığı gün
    izin_bitis: Optional[str] = None
    cikis: Optional[str] = None      # ayrildi: son çalıştığı gün (boşsa sistem bulur)
    vardiyalari_kaldir: bool = False
    aciklama: Optional[str] = None


def _son_calistigi_gun(cur, pid: str, soru_gunu: date) -> date:
    """Ayrılış önerisi: son QR girişi · son panel işi · biten izninin son günü — en geç olanı (soru gününden önce). Hiçbiri yoksa sorudan önceki gün."""
    from evvel_yeni_cekirdek import panel_baslangic, tablo_var
    dun = soru_gunu - timedelta(days=1)
    aday = []
    if tablo_var(cur, "gorev_yoklama"):
        try:
            with savepoint(cur, "sp_ey_son_qr"):
                cur.execute("SELECT MAX(tarih) AS t FROM gorev_yoklama WHERE personel_id::text=%s", (pid,))
                aday.append((dict(cur.fetchone() or {}) or {}).get("t"))
        except Exception:  # noqa: BLE001
            pass
    try:
        with savepoint(cur, "sp_ey_son_qr_yeni"):   # yeni dönem QR'ı da (Y3) — Yoklama'nın kapısı (F#36)
            from evvel_yeni_yoklama_api import son_yoklama_gunu
            aday.append(son_yoklama_gunu(cur, pid))
    except Exception:  # noqa: BLE001
        pass
    from evvel_yeni_cekirdek import is_gunu as _ig
    pb = panel_baslangic(cur)
    aday += [x["tarih"] for x in _yeni_panel_izi(cur, pb, _ig(), pb) if x["pid"] == pid]
    aday += [z["bit"] for z in izin_araliklari(cur, dun - timedelta(days=62), dun, pid) if z["bit"] and z["bit"] <= dun]
    return max([x for x in aday if x], default=None) or dun


@router.post("/takvim-karar")   # ⚠ "/takvim/karar" → "/{pid}/{ay}" kalıbına takılıyordu (rota gölgelenmesi)
def takvim_karar(b: YoklamaKararBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    """İki gün QR yok sorusunun cevabı. 'ayrildi' → personel pasif, ayrılış = son QR günü (yoksa sorunun ilk günü − 1)."""
    import uuid as _uuid
    from evvel_yeni_cekirdek import aktor as _aktor, bugun as _bugun
    if b.karar not in ("ayrildi", "izin", "devam"):
        raise HTTPException(400, "karar: ayrildi | izin | devam")
    with db() as (conn, cur):
        _hazirla(cur)
        kim = _aktor(cur, x_evvel_oturum)
        t = (b.tarih or _bugun().isoformat())[:10]
        if b.karar == "izin":   # TEK izin kapısı (çakışan izin 409 · maaşı onaylı ay 409 — Codex IS 4k 4. tur)
            try:
                ibas = date.fromisoformat(t)
                ibit = date.fromisoformat(str(b.izin_bitis)[:10]) if b.izin_bitis else None
            except ValueError:
                raise HTTPException(400, "Tarih biçimi YYYY-AA-GG olmalı")
            from evvel_yeni_moduller import acik as _acik
            if _acik("vardiya"):
                from evvel_yeni_vardiya_api import izin_icin_bosalt
                s = izin_icin_bosalt(cur, b.personel_id, ibas, ibit, kim, b.vardiyalari_kaldir)
                if s:
                    return {"ok": False, "soru": s}
            izin_yaz(cur, personel_id=b.personel_id, bas=ibas, bit=ibit, kim=kim, aciklama=b.aciklama or "yoklama sorusu")
        else:
            cur.execute("""INSERT INTO ey_personel_yoklama_karar (id, personel_id, tarih, karar, izin_bitis, aciklama, degistiren)
                           VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                        (str(_uuid.uuid4()), b.personel_id, t, b.karar, None, (b.aciklama or None), kim))
        mesaj = {"izin": "Yıllık izin olarak işaretlendi", "devam": "Devam ediyor — soru kapandı"}.get(b.karar)
        if b.karar == "ayrildi":
            try:
                cikis = date.fromisoformat(b.cikis[:10]) if b.cikis else _son_calistigi_gun(cur, b.personel_id, date.fromisoformat(t))
            except ValueError:
                raise HTTPException(400, "Tarih biçimi YYYY-AA-GG olmalı")
            if cikis > _bugun():
                raise HTTPException(400, "Ayrılış günü ileride olamaz")
            from evvel_yeni_tanim_api import tanim_guncelle, tanim_oku
            p_ = tanim_oku(cur, "ey_personel", b.personel_id, ("giris",)) or {}
            if p_.get("giris") and cikis < p_["giris"]:
                raise HTTPException(400, "Ayrılış günü işe girişten önce olamaz")
            tanim_guncelle(cur, "ey_personel", b.personel_id, {"aktif": False, **({"cikis": cikis} if b.cikis else {})},
                           bos_ise={} if b.cikis else {"cikis": cikis}, kim=kim)   # Tanımlar'ın kapısı (C-T2-07)
            mesaj = f"Ayrıldı olarak işaretlendi — ayrılış {cikis}"
    return {"ok": True, "mesaj": mesaj}


# ─────────── 🏖 İZİN — TEK gerçek (sahip 20 Eki: vardiyadaki gri 'izinli' hücre = bu kayıt; iki ayrı izin defteri YOK) ───────────
def izin_araliklari(cur, bas: date, son: date, personel_id: Optional[str] = None) -> list:
    """PUBLIC — [bas, son] ile kesişen izinler [{id, personel_id, bas, bit (None = bitişi belli değil), aciklama, degistiren}].
    Kaynak: takvim kararı 'izin' (2 gün QR yok sorusu) + Vardiya planı izin hücresi — ikisi de AYNI kayıt."""
    _hazirla(cur)
    kos, prm = ["karar='izin'", "iptal_zaman IS NULL", "tarih <= %s", "(izin_bitis IS NULL OR izin_bitis >= %s)"], [son, bas]
    if personel_id:
        kos.append("personel_id=%s")
        prm.append(str(personel_id))
    cur.execute(f"""SELECT id, personel_id, tarih AS bas, izin_bitis AS bit, aciklama, degistiren FROM ey_personel_yoklama_karar
                     WHERE {' AND '.join(kos)} ORDER BY tarih""", tuple(prm))
    return [dict(r) for r in cur.fetchall() or []]


def izin_yaz(cur, *, personel_id: str, bas: date, bit: Optional[date], kim: str, aciklama: Optional[str] = None) -> str:
    """PUBLIC — izin aralığı yaz (çakışan açık izin varsa 409). Kaldırma izin_kaldir ile (silinmez, izli)."""
    import uuid as _uuid
    if bit and bit < bas:
        raise HTTPException(400, "İzin bitişi başlangıçtan önce olamaz")
    from evvel_yeni_cekirdek import is_gunu as _ig
    _izin_kilidi(cur, personel_id, bas, bit or max(bas, _ig()))   # açık uçlu izin bugüne kadarki ayların hepsine değer (Fable 3. tur)
    if izin_araliklari(cur, bas, bit or date(2999, 12, 31), personel_id):
        raise HTTPException(409, "Bu tarihlerde zaten izin var — önce onu kaldır")
    kid = str(_uuid.uuid4())
    cur.execute("""INSERT INTO ey_personel_yoklama_karar (id, personel_id, tarih, karar, izin_bitis, aciklama, degistiren)
                   VALUES (%s,%s,%s,'izin',%s,%s,%s)""", (kid, str(personel_id), bas, bit, (aciklama or "vardiya planı")[:200], kim))
    return kid


def _ay_kilidi(cur, personel_id: str, ay: str) -> None:
    """Kişi × ay işlem kilidi — maaş onayı / onay kaldırma ile vardiya yazması TEK sırada (Codex IS 4k P1). Önce KİŞİ kilidi
    (Codex 4. tur: farklı sırayla iki ay kilidi alan işlemler kilitlenmesin — aynı kişiye giren işlemler kişi kilidinde sıralanır)."""
    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"ey_maas_kisi:{personel_id}",))
    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"ey_maas_ay:{personel_id}:{str(ay)[:7]}",))


def ay_kilitli(cur, personel_id: str, ay: str) -> bool:
    """PUBLIC (IS 4k · Opus + Fable + Codex 26 Eki) — kişinin o ayki maaşı kilitli mi (bugün: onaylı). Vardiya planı kilitli ayın gününe
    yazmaz (iz maaşla tutsun). Kararın sahibi Maaş: kural değişirse (ör. ödendi) yalnız burası değişir.
    Codex P1: kişi × ay kilidi ALINIR (işlem sonuna kadar) — onay aynı kilidi bekler; 'kilitsiz' cevabından sonra onay araya girip
    eski planı donduramaz."""
    _hazirla(cur)
    _ay_kilidi(cur, personel_id, ay)
    cur.execute("SELECT onay FROM ey_maas_ay WHERE personel_id=%s AND ay=%s", (str(personel_id), str(ay)[:7]))
    r = cur.fetchone()
    return bool(r and dict(r)["onay"])


def _izin_kilidi(cur, personel_id: str, bas: date, bit: date) -> None:
    """İzin aralığının değdiği her ay için ay_kilitli (Fable IS 4k 2. tur): onaylı ayın iznini değiştirmek iz bozar."""
    y, a = bas.year, bas.month
    while (y, a) <= (bit.year, bit.month):
        ay = f"{y:04d}-{a:02d}"
        if ay_kilitli(cur, personel_id, ay):
            raise HTTPException(409, f"Bu kişinin {ay} maaşı onaylı — izin değişirse maaşla iz tutmaz; önce Maaş'ta onayı kaldır")
        y, a = (y + 1, 1) if a == 12 else (y, a + 1)


def izin_kaldir(cur, izin_id: str, kim: str) -> None:
    """PUBLIC — izni kaldır (satır silinmez: iptal_zaman + iptal_kim)."""
    _hazirla(cur)
    cur.execute("SELECT personel_id, tarih, izin_bitis FROM ey_personel_yoklama_karar WHERE id=%s AND karar='izin'", (izin_id,))
    o = cur.fetchone()
    if o:
        o = dict(o)
        from evvel_yeni_cekirdek import is_gunu as _ig
        _izin_kilidi(cur, o["personel_id"], o["tarih"], o["izin_bitis"] or max(o["tarih"], _ig()))   # gün kaynağı TEK: is_gunu
    cur.execute("""UPDATE ey_personel_yoklama_karar SET iptal_zaman=NOW(), iptal_kim=%s
                    WHERE id=%s AND karar='izin' AND iptal_zaman IS NULL RETURNING id""", (kim, izin_id))
    if not cur.fetchone():
        raise HTTPException(409, "İzin bulunamadı ya da kaldırılmış — sayfayı yenile")


def _tolerans(cur) -> int:
    """Planlanan başlangıçtan kaç dk sonrasına kadar 'zamanında' — TEK ayar Vardiya › Ayar'da (burada ayrıca sabit 5 yazılıydı)."""
    from evvel_yeni_vardiya_api import gec_tolerans
    return gec_tolerans(cur)


@router.get("/yoklama")
def gunluk_yoklama(gun: Optional[str] = None, gun_sayisi: int = 1):
    """📋 GÜNLÜK YOKLAMA (sahip 2026-10-16): "personel hangi gün hangi şubede QR okutmuş, kim okutmamış,
    okutan geç mi kalmış — bunu görmek dert." Panelin VARDİYA PLANI (vardiya_atama) × QR girişi (gorev_yoklama).
    Durum: zamaninda · gec (dk) · okutmadi (planlı, QR yok) · plansiz (planda yok, QR var). 1 Kasım'dan itibaren QR = yeni yoklama (Y3)."""
    from evvel_yeni_cekirdek import bugun as _bugun
    son = date.fromisoformat(gun[:10]) if gun else _bugun()
    gun_sayisi = max(1, min(int(gun_sayisi or 1), 31))
    bas = son - timedelta(days=gun_sayisi - 1)
    with db() as (conn, cur):
        return _yoklama_hesap(cur, bas, son)


def _yoklama_hesap(cur, bas: date, son: date) -> dict:
    """Günlük yoklamanın TEK hesabı (plan × QR → zamanında / geç / okutmadı / plansız / bekleniyor / sonradan). Maaş geç kalma
    uyarısı da buradan okur (Fable L4b K7 — ikinci hesap yok). Çağıranın işleminde çalışır."""
    from evvel_yeni_cekirdek import bugun as _bugun
    from evvel_yeni_tanim_api import subeler as _ey_subeler
    from zoneinfo import ZoneInfo
    TR = ZoneInfo("Europe/Istanbul")
    _hazirla(cur)
    sube_ad = __import__("evvel_yeni_tanim_api").adlar(cur, "ey_sube")
    aktif_sube = {s["id"] for s in _ey_subeler(cur)}
    from evvel_yeni_tanim_api import tanim_listesi
    pad = {r["id"]: r for r in tanim_listesi(cur, "ey_personel", ("ad", "gorev"))}
    tol = _tolerans(cur)
    plan, qr = [], []
    plan, plan_durum = _plan_satirlari(cur, bas, son)   # B44: yeni Vardiya planı (Vardiya PUBLIC) — eski tablo yalnız 26 Eki öncesi
    pb, yeni_qr = _yeni_yoklama(cur, bas, son)   # 1 Kasım'dan itibaren YENİ QR (Y3)
    yoklama_kapali = yeni_qr is None
    yeni_qr = yeni_qr or []
    qr = []
    # B42 (Fable 22 Eki): ESKİ QR yalnız yeni dönemden önceki günler için ve tablo varsa — yoksa sessiz boş (kesimde bu blok silinir)
    ar_qr = _eski_iz(cur, "qr", bas, min(son, pb - timedelta(days=1))) if bas < pb else None
    if ar_qr is not None:
        qr = [{k: r.get(k) for k in ("tarih", "pid", "sid", "giris_ts", "cikis_ts", "vardiya_tip")} for r in ar_qr]
    elif bas < pb and __import__("evvel_yeni_cekirdek").tablo_var(cur, "gorev_yoklama"):
        try:
            with savepoint(cur, "sp_ey_yok_qr"):
                cur.execute("""SELECT tarih, personel_id::text AS pid, sube_id::text AS sid, giris_ts, cikis_ts, vardiya_tip
                                 FROM gorev_yoklama WHERE tarih BETWEEN %s AND %s AND tarih < %s ORDER BY giris_ts""", (bas, son, pb))
                qr = [dict(r) for r in cur.fetchall() or []]
        except Exception:  # noqa: BLE001
            try:
                with savepoint(cur, "sp_ey_yok_qr2"):
                    cur.execute("""SELECT tarih, personel_id::text AS pid, sube_id::text AS sid, giris_ts, NULL AS cikis_ts, vardiya_tip
                                     FROM gorev_yoklama WHERE tarih BETWEEN %s AND %s AND tarih < %s ORDER BY giris_ts""", (bas, son, pb))
                    qr = [dict(r) for r in cur.fetchall() or []]
            except Exception as e:  # noqa: BLE001
                log.warning("yoklama: eski QR okunamadı: %s", str(e)[:150])
    qr += [{"tarih": r["tarih"], "pid": r["pid"], "sid": r["sid"], "giris_ts": r["giris_ts"],
            "cikis_ts": None if r.get("cikis_tur") == "gece_otomatik" else r["cikis_ts"],   # Fable: sistem kapattı → giriş saati çıkış SANILMASIN
            "sistem_kapatti": r.get("cikis_tur") == "gece_otomatik", "vardiya_tip": "QR"} for r in yeni_qr]
    qr.sort(key=lambda x: str(x["giris_ts"] or ""))

    def tr(ts):
        if not ts:
            return None
        return ts.astimezone(TR).replace(tzinfo=None) if getattr(ts, "tzinfo", None) else ts

    def ad(pid):
        return (pad.get(pid) or {}).get("ad") or pid
    gunler = []
    g = son
    while g >= bas:
        gi = g
        satirlar = {}
        qr_g = [q for q in qr if q["tarih"] == gi]
        kullanildi = set()
        for p in sorted([p for p in plan if p["tarih"] == gi], key=lambda x: str(x["baslangic_saat"])):
            q = next((i for i, x in enumerate(qr_g) if i not in kullanildi and x["pid"] == p["pid"] and x["sid"] == p["sid"]), None)
            if q is None:   # başka şubede okuttuysa onu da göster
                q = next((i for i, x in enumerate(qr_g) if i not in kullanildi and x["pid"] == p["pid"]), None)
            plan_bas = p["baslangic_saat"].strftime("%H:%M") if p.get("baslangic_saat") else None
            s = {"personel_id": p["pid"], "ad": ad(p["pid"]), "plan": f"{plan_bas}–{p['bitis_saat'].strftime('%H:%M') if p.get('bitis_saat') else ''}",
                 "slot": p.get("slot"), "qr": None, "qr_sube": None, "durum": "okutmadi", "gec_dk": None,
                 "sonradan": bool(p.get("sonradan")), "plan_saat": float(p.get("saat") or 0)}
            if q is not None:
                kullanildi.add(q)
                x = qr_g[q]
                t = tr(x["giris_ts"])
                s.update(qr=t.strftime("%H:%M") if t else None, qr_sube=sube_ad.get(x["sid"], x["sid"]), cikis=(tr(x.get("cikis_ts")) or None) and tr(x["cikis_ts"]).strftime("%H:%M"))
                if p.get("sonradan"):   # IS 4l · R4: plan güne SONRADAN yazıldı → bilinmeyen saate göre geç sayılmaz
                    s["durum"] = "sonradan"
                elif t and p.get("baslangic_saat"):
                    from datetime import datetime as _dt
                    dk = (t - _dt.combine(gi, p["baslangic_saat"])).total_seconds() / 60
                    s["gec_dk"] = int(round(dk)) if dk > tol else 0
                    s["durum"] = "gec" if dk > tol else "zamaninda"
                else:
                    s["durum"] = "zamaninda"
            elif gi >= _bugun() and p.get("baslangic_saat"):   # 23 Ara: ileri günün planı 'okutmadı' görünüyordu
                from datetime import datetime as _dt
                if _dt.now(TR).replace(tzinfo=None) < _dt.combine(gi, p["baslangic_saat"]):
                    s["durum"] = "bekleniyor"
            satirlar.setdefault(p["sid"], []).append(s)
        for i, x in enumerate(qr_g):
            if i in kullanildi:
                continue
            t = tr(x["giris_ts"])
            satirlar.setdefault(x["sid"], []).append({"personel_id": x["pid"], "ad": ad(x["pid"]), "plan": None, "slot": None,
                                                      "qr": t.strftime("%H:%M") if t else None, "qr_sube": sube_ad.get(x["sid"], x["sid"]),
                                                      "durum": "plansiz", "gec_dk": None,
                                                      "cikis": tr(x.get("cikis_ts")).strftime("%H:%M") if x.get("cikis_ts") else None})
        subeler_out = []
        for sid, ad_ in sorted(sube_ad.items(), key=lambda z: z[1]):
            ss = satirlar.get(sid, [])
            if sid not in aktif_sube and not ss:
                continue   # Fable: pasif şube (MERKEZ) boşken listelenmesin
            subeler_out.append({"sube_id": sid, "ad": ad_, "kisiler": ss,
                                "ozet": {k: sum(1 for x in ss if x["durum"] == k) for k in ("zamaninda", "gec", "okutmadi", "plansiz", "bekleniyor", "sonradan")}})
        gunler.append({"gun": gi.isoformat(), "subeler": subeler_out, "plan_var": any(p["tarih"] == gi for p in plan)})
        g -= timedelta(days=1)
    return {"son": son.isoformat(), "gunler": gunler, "tolerans_dk": tol,
            "uyari": " · ".join(x for x in (
                "⚠ Yoklama modülü kapalı ya da okunamadı — 1 Kasım sonrası QR görünmüyor" if yoklama_kapali else None,
                "⚠ Vardiya modülü kapalı — plan yok, yalnız QR görünüyor" if plan_durum == "kapali" else
                ("⚠ Vardiya planı okunamadı — yalnız QR görünüyor" if plan_durum == "hata" else None)) if x) or None,
            "not": f"Plan: Vardiya planı (Personel › Vardiya; yayınlanmış ya da günü gelmiş satırlar) · QR: panelde okutulan giriş (1 Kasım'dan itibaren telefon QR'ı). Çıkış yapılmayan gün gece sistem kapatır (çıkış '—'). Başlangıçtan {tol} dk sonrasına kadar zamanında sayılır."}



def _gec_gunler(r: dict) -> tuple:
    """Maaş geç kalma uyarısı (sahip 28 Eki "maaş hesabında uyarıcı olarak dursun, kes ya da tam diyebilelim" · Fable L4b A):
    {(personel_id, gün ISO): geç dakika} — YALNIZ yoklamanın 'gec' saydığı günler (okutmadı / plansız / sonradan / bekleniyor girmez;
    tolerans içi gün 'zamaninda'). İkinci değer: yoklama ya da vardiya kapalı / okunamadı uyarısı (o zaman geç ölçülemez).
    r = _yoklama_hesap sonucu (hesapla bir kez çalıştırır, geç + gelmedi aynı sonucu okur — K7)."""
    gec = {}
    for g in r["gunler"]:
        for s in g["subeler"]:
            for k in s["kisiler"]:
                if k["durum"] == "gec" and k.get("gec_dk"):
                    gec[(str(k["personel_id"]), g["gun"])] = max(gec.get((str(k["personel_id"]), g["gun"]), 0), int(k["gec_dk"]))
    return gec, r.get("uyari")


def _gelmedi_gunler(cur, r: dict) -> dict:
    """🚫 Gelmeyen gün (sahip 30 Eki "başla" · Codex + Fable L4b): {(personel_id, gün ISO): o günün plan saati} — planlı günün
    BÜTÜN dilimleri yoklamada 'okutmadi' ise (biri okutulduysa / sonradan yazılmış plan / bekleniyor → gelmedi değil). Yalnız iş günü
    KAPANMIŞ günler (gün < is_gunu) ve yeni dönem (panel_baslangic). İzin / panel izi / müdür / giriş–çıkış dışı süzmesi hesapla'da."""
    from evvel_yeni_cekirdek import is_gunu as _ig, panel_baslangic
    son, bas = (_ig() - timedelta(days=1)).isoformat(), panel_baslangic(cur).isoformat()
    durum, saat = {}, {}
    for g in r["gunler"]:
        if not (bas <= g["gun"] <= son):
            continue
        for s in g["subeler"]:
            for k in s["kisiler"]:
                if not k.get("plan"):
                    continue   # plansız QR satırı
                key = (str(k["personel_id"]), g["gun"])
                durum.setdefault(key, []).append(k["durum"] == "okutmadi" and not k.get("sonradan"))
                saat[key] = saat.get(key, 0.0) + float(k.get("plan_saat") or 0)
    return {k: saat[k] for k, d in durum.items() if d and all(d)}


def _yeni_yoklama(cur, bas: date, son: date):
    """1 Kasım (panel_baslangic) sınırı + yeni dönem QR satırları (yoklama modülünün PUBLIC servisi; Y3 planı).
    Dönüş (sinir, satirlar). Yoklama modülü kapalıysa satırlar boş (tak-çıkar)."""
    from evvel_yeni_cekirdek import panel_baslangic
    from evvel_yeni_moduller import acik as _acik
    pb = panel_baslangic(cur)
    if son < pb:
        return pb, []
    if not _acik("yoklama"):
        return pb, None   # Fable: yeni dönem + modül kapalı → None (okuyucu uyarı verir, "herkes izinli" sanılmasın)
    import evvel_yeni_yoklama_api as y
    try:
        with savepoint(cur, "sp_ey_maas_yoklama"):
            return pb, y.yoklama_satirlari(cur, max(bas, pb), son)
    except Exception:  # noqa: BLE001
        log.warning("maaş: yeni yoklama okunamadı", exc_info=True)
        return pb, None


def _yeni_panel_izi(cur, bas: date, son: date, pb: date, hata_firlat: bool = False) -> list:
    """Yeni dönem panel izi: QR okutmadan yeni panelde açılış / kapanış / teslim yapan o gün o şubede ÇALIŞTI sayılır."""
    if son < pb:
        return []
    try:
        from evvel_yeni_olay import panel_olaylari   # F#12
    except Exception:  # noqa: BLE001
        if hata_firlat:
            raise
        return []
    ad = {"acilis": "panel: açılış", "kapanis": "panel: kapanış", "teslim": "panel: teslim", "teslim_al": "panel: teslim al"}
    out = []
    try:
        with savepoint(cur, "sp_ey_maas_panel_izi"):
            ol = panel_olaylari(cur, bas=max(bas, pb), son=son, turler=set(ad))
    except Exception:  # noqa: BLE001
        log.warning("maaş: panel izi okunamadı", exc_info=True)
        if hata_firlat:   # gelmedi: panel izi okunamazsa çalışan "gelmedi" sanılmasın (Codex L6 2. tur)
            raise
        return []
    for o in ol:
        if not o.get("personel_id"):
            continue
        out.append({"pid": str(o["personel_id"]), "ad": o.get("personel_ad"), "tarih": o["is_gunu"], "sid": str(o["sube_id"]),
                    "ts": o["olay_zamani"], "tip_ad": ad[o["tur"]]})
    return out


def _ey_subeler_aktif():
    from evvel_yeni_tanim_api import subeler as _s
    with db() as (conn, cur):
        return _s(cur)


# ✂️ 1 KASIM SON AKTARIM (KESIM_1KASIM_ENVANTERI ⚖️ · manifest 'kesim') — çekirdek (evvel_yeni_moduller /kesim) çağırır, kendi
# savepoint'inde; kuru denemede sonra geri alınır. Modül YALNIZ kendi arşiv anahtarını yazar. Kesim yayınında eski okuyucularla birlikte silinir.
def kesim_dondur(cur, yazan: str, ay: str) -> dict:
    """Maaş: eski bordro YENİDEN HESAPLANMAZ (adım 185: eski servis kalktı; ödemeler bu rakamlara göre yapıldı) — eski
    sistemin bütün ay kayıtları (personel_aylik) ve ödenmiş maaşları (odeme_plani) dondurulur — EY Maaş eski ayları buradan okur."""
    from evvel_yeni_cekirdek import arsiv_yaz, ay_kaydir
    cur.execute("SELECT DISTINCT yil, ay FROM personel_aylik ORDER BY 1, 2")
    aylar = [f"{dict(r)['yil']:04d}-{dict(r)['ay']:02d}" for r in cur.fetchall() or []]
    kisi_ay, net_top, ekim_v = 0, 0, {}
    for x in aylar:
        v = _eski_ekim(cur, x, arsivden=False)
        arsiv_yaz(cur, "maas", f"eski_ay:{x}", v, yazan)
        if x == ay:
            ekim_v = v
        kisi_ay += len(v)
        net_top += sum(k["net"] for k in v.values())
    cur.execute("""SELECT DISTINCT to_char(referans_ay, 'YYYY-MM') AS r FROM odeme_plani
                    WHERE kaynak_tablo='personel' AND durum='odendi' AND referans_ay IS NOT NULL""")
    od_aylar = sorted(ay_kaydir(dict(r)["r"], -1) for r in cur.fetchall() or [])
    od_top = 0
    for x in od_aylar:
        v = _eski_odenen(cur, x, arsivden=False)
        arsiv_yaz(cur, "maas", f"eski_odenen:{x}", v, yazan)
        od_top += sum(v.values())
    # Fable 3. parti 🟡 (Opus sıra 5): Ekim (ve bir önceki ay) eski QR / panel izi / plan / eski adlar — ham satır, hata YUTULMAZ
    from evvel_yeni_cekirdek import panel_baslangic, arsiv_yaz as _ay
    pb = panel_baslangic(cur)
    bas_iz = date.fromisoformat(ay_kaydir(ay, -1) + "-01")
    son_iz = pb - timedelta(days=1)
    try:
        with savepoint(cur, "sp_ey_maas_kesim_qr"):
            cur.execute(_ESKI_QR_SQL.format(cikis="cikis_ts"), (bas_iz, son_iz, pb))
            qr = [dict(r) for r in cur.fetchall() or []]
    except Exception:  # noqa: BLE001 — eski tabloda çıkış sütunu yoksa günlük yoklama da NULL okuyordu (aynı yedek)
        cur.execute(_ESKI_QR_SQL.format(cikis="NULL"), (bas_iz, son_iz, pb))
        qr = [dict(r) for r in cur.fetchall() or []]
    panel = []
    for sql in _ESKI_PANEL_SQL:
        cur.execute(sql, (bas_iz, son_iz, pb))
        panel += [dict(r) for r in cur.fetchall() or []]
    cur.execute(_ESKI_PLAN_SQL, (bas_iz, son_iz, pb))
    plan = [dict(r) for r in cur.fetchall() or []]
    cur.execute("SELECT id::text AS id, ad_soyad FROM personel")
    adlar_ = {dict(r)["id"]: dict(r)["ad_soyad"] for r in cur.fetchall() or []}
    for k, v in (("qr", qr), ("panel", panel), ("plan", plan), ("ad", adlar_)):
        _ay(cur, "maas", f"iz:{k}", v, yazan)
    # 🟡 E2E E8 (Fable L4b A): o ay çalışmış ama eski bordroda olmayan Evvel Yeni personeli — hak edişi elle girilir
    from evvel_yeni_tanim_api import tanim_listesi
    ay_bas_, ay_son_ = date.fromisoformat(ay + "-01"), pb - timedelta(days=1)
    from evvel_yeni_cekirdek import ad_anahtari as _n
    _per = [k for k in tanim_listesi(cur, "ey_personel", ("ad", "giris", "cikis", "kaynak", "aktif")) if k.get("aktif", True) or k.get("cikis")]
    _eski_ad = {_n(k["ad"]) for k in _per if str(k["id"]) in ekim_v} | {_n(a) for i, a in adlar_.items() if i in ekim_v}
    _ey = [k["ad"] for k in _per if k.get("kaynak") == "evvel_yeni" and str(k["id"]) not in ekim_v
           and (not k.get("giris") or k["giris"] <= ay_son_) and (not k.get("cikis") or k["cikis"] >= ay_bas_)]
    ey_only = sorted(a for a in _ey if _n(a) not in _eski_ad)
    cift = sorted(a for a in _ey if _n(a) in _eski_ad)
    return {"iz_qr": len(qr), "iz_panel": len(panel), "iz_plan": len(plan),
            "eski_bordroda_olmayan": len(ey_only), "ayni_ad_cift_kayit": len(cift),
            "uyari": " · ".join(u for u in [
                f"{len(ey_only)} kişi eski bordroda yok: {', '.join(ey_only[:8])}{' …' if len(ey_only) > 8 else ''} — Personel › Maaşlar › {ay} › kişi › 'Ekim hak edişi' kutusuna gir" if ey_only else "",
                f"{len(cift)} kişinin aynı adlı eski kaydı bordroda: {', '.join(cift[:8])} — çift kayıt olabilir, hak edişi girme, Tanımlar'da birleştir" if cift else ""] if u) or None,
            "ay": len(aylar), "kisi_ay": kisi_ay, "net_toplam_tl": net_top / 100,
            "odenen_ay": len(od_aylar), "odenen_toplam_tl": od_top / 100}
