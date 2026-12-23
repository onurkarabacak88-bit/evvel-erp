"""🧾 EVVEL YENİ · ANLIK GİDER FİŞ KONTROLÜ (2026-10-17) — tak-çıkar modül (sayfası Gider altında).

Sahip: "Fiş kontrol olsun; fiş olmazsa personelle beraber girişi yapan yazsın; ayrı bir sekmede bulunsun. Hem yeniye hem
eskiye yazsın, eski kalkınca kargaşa kalmasın. PANELDEN girişlerde fiş kontrol olması yeterli; BİZİM girişlerimizde gerek yok."
  · Liste = Kasa'nın PUBLIC `dukkan_giderleri` servisi (yalnız şube panelinden gelen dükkân giderleri; avans hariç).
    Merkezin Ödeme formundan girdikleri bu listeye hiç girmez.
  · Durum: bekliyor · geldi · gelmedi · muaf. Kayıt Evvel Yeni'nin KENDİ tablosunda (ey_fis_kontrol) + eski anlik_giderler'e
    aynı işaret (eski ekranlar da görsün). Eski sistem kalkınca yalnız EY tablosu kalır — hiçbir şey bozulmaz.
  · Fiş "gelmedi" → satır girişi yapan personelin adıyla görünür; sayfada personel başına özet.
  · İş yükü yok: Bekleyen işler'e düşmez, onay istemez; yalnız bu sekmede durur.
KÖPRÜ (eski sistem kalkınca SİL — KESIM_LISTESI): `_eski_bilgi` eski satırların personel adını ve eski fiş işaretini okur;
`_eskiye_yaz` eski tabloya işaret basar. İkisi de savepoint'li ve hatada sessizce atlanır.
"""

import logging
from datetime import date, timedelta
from typing import Dict, List, Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from evvel_yeni_vt import db, savepoint
from evvel_yeni_cekirdek import aktor as _aktor, bugun as _bugun

router = APIRouter(prefix="/api/evvel-yeni/fis", tags=["evvel-yeni-fis"])
log = logging.getLogger(__name__)
DURUMLAR = ("geldi", "gelmedi", "muaf")
_HAZIR = False


def _hazirla():
    global _HAZIR
    if _HAZIR:
        return
    with db() as (conn, cur):
        cur.execute("SET LOCAL lock_timeout = '3s'")
        cur.execute("""CREATE TABLE IF NOT EXISTS ey_fis_kontrol (
            ref TEXT PRIMARY KEY, durum TEXT NOT NULL, notu TEXT, kim TEXT, zaman TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            giren TEXT, sube TEXT, tarih DATE, tutar NUMERIC(14,2), aciklama TEXT)""")
        from evvel_yeni_cekirdek import kolon_var
        if not kolon_var(cur, "ey_fis_kontrol", "iz"):
            cur.execute("ALTER TABLE ey_fis_kontrol ADD COLUMN IF NOT EXISTS iz JSONB NOT NULL DEFAULT '[]'::jsonb")
    _HAZIR = True


def _eski_bilgi(cur, refler: List[str], arsivden: bool = True) -> Dict[str, dict]:
    """KÖPRÜ: eski anlik_giderler'den personel adı + eski fiş işareti (panelin 'fiş gönderildi' bilgisi dahil).
    1 Kasım son aktarımından sonra arşivden (G2 — eski tablo okunmaz)."""
    idler = [r.split(":", 1)[1] for r in refler if r and r.startswith("anlik_gider:")]
    if not idler:
        return {}
    if arsivden:
        ar = __import__("evvel_yeni_cekirdek").arsiv_oku(cur, "fis", "eski_bilgi")
        if ar is not None:
            return {r: ar[r] for r in refler if r in ar}
    try:
        with savepoint(cur, "sp_ey_fis_eski"):
            cur.execute("""SELECT g.id::text AS id, COALESCE(p.ad_soyad, u.ad) AS giren, g.personel_id::text AS personel_id,
                                  COALESCE(g.fis_gonderildi, FALSE) AS gonderildi,
                                  NULLIF(TRIM(g.fis_kontrol_durumu), '') AS durum, g.fis_kontrol_notu AS notu
                             FROM anlik_giderler g
                             LEFT JOIN personel p ON p.id::text = g.personel_id::text
                             LEFT JOIN sube_panel_kullanici u ON u.id::text = g.personel_id::text
                            WHERE g.id::text = ANY(%s)""", (idler,))
            return {"anlik_gider:" + dict(x)["id"]: dict(x) for x in cur.fetchall() or []}
    except Exception as e:  # noqa: BLE001
        if not arsivden:   # son aktarım: hata YUTULMAZ (boş arşiv yazılmasın)
            raise
        log.info("fiş kontrol: eski bilgi okunamadı (eski sistem kalkmış olabilir): %s", str(e)[:120])
        return {}


def _eskiye_yaz(cur, ref: str, durum: str, notu: Optional[str]) -> bool:
    """KÖPRÜ: aynı işareti eski tabloya da bas (eski ekranlar aynı şeyi görsün)."""
    if not ref.startswith("anlik_gider:") or __import__("evvel_yeni_cekirdek").yeni_donem(cur):   # G3: 1 Kasım'dan sonra eskiye YAZILMAZ
        return False
    try:
        with savepoint(cur, "sp_ey_fis_eskiye"):
            cur.execute("""UPDATE anlik_giderler SET fis_kontrol_durumu=%s, fis_kontrol_tarihi=NOW(), fis_kontrol_notu=%s
                            WHERE id::text=%s""", (durum, notu, ref.split(":", 1)[1]))
            return cur.rowcount > 0
    except Exception as e:  # noqa: BLE001
        log.info("fiş kontrol: eskiye yazılamadı: %s", str(e)[:120])
        return False


def _eski_panel_kart_giderleri(cur, bas: str, arsivden: bool = True) -> list:
    """KÖPRÜ: panelden KART/HAVALE ile girilen giderler Kasa defterine girmez (dükkân nakdi değil) ama fiş kontrolüne girer
    (Fable A6). Eski sistem kalkınca panel bunları doğrudan Evvel Yeni'ye yazacak (KESIM_LISTESI). 1 Kasım son aktarımından sonra arşivden (G4)."""
    if arsivden:
        ar = __import__("evvel_yeni_cekirdek").arsiv_oku(cur, "fis", "eski_kart")
        if ar is not None:
            return [x for x in ar if x["tarih"] >= str(bas)[:10]]
    try:
        with savepoint(cur, "sp_ey_fis_kart"):
            cur.execute("""SELECT g.id::text AS id, g.tarih, g.tutar, COALESCE(s.ad, g.sube::text) AS sube,
                                  TRIM(CONCAT_WS(' · ', NULLIF(TRIM(g.kategori),''), NULLIF(TRIM(g.aciklama),''))) AS aciklama
                             FROM anlik_giderler g LEFT JOIN subeler s ON s.id::text = g.sube::text
                            WHERE g.tarih >= %s AND g.personel_id IS NOT NULL AND g.sube IS NOT NULL
                              AND COALESCE(g.durum,'aktif') IN ('aktif','onay_bekliyor')
                              AND LOWER(COALESCE(NULLIF(TRIM(g.odeme_yontemi),''),'nakit')) <> 'nakit'""", (bas,))
            return [{"ref": "anlik_gider:" + dict(r)["id"], "tarih": str(dict(r)["tarih"])[:10], "sube": dict(r)["sube"],
                     "tutar": float(dict(r)["tutar"] or 0), "aciklama": dict(r)["aciklama"], "giren": None, "giren_id": None, "kart": True}
                    for r in cur.fetchall() or []]
    except Exception:  # noqa: BLE001
        if not arsivden:
            raise
        return []


@router.get("/liste")
def liste(gun: int = 45, durum: str = "bekliyor"):
    """Panelden girilen dükkân giderleri + fiş durumu. durum: bekliyor | gelmedi | hepsi."""
    _hazirla()
    import evvel_yeni_kasa_api as kasa
    bas = (_bugun() - timedelta(days=max(1, min(int(gun or 45), 400)))).isoformat()
    with db() as (conn, cur):
        if durum != "hepsi":   # fişi gelmemiş gider 45 gün sonra listeden düşmesin: Evvel Yeni'nin başından beri
            bas = min(bas, __import__("evvel_yeni_cekirdek").panel_baslangic(cur).isoformat())
        satirlar = kasa.dukkan_giderleri(cur, bas) + _eski_panel_kart_giderleri(cur, bas)
        refler = [x["ref"] for x in satirlar if x.get("ref")]
        cur.execute("SELECT ref, durum, notu, kim, zaman FROM ey_fis_kontrol WHERE ref = ANY(%s)", (refler,))
        ey = {dict(r)["ref"]: dict(r) for r in cur.fetchall() or []}
        eski = _eski_bilgi(cur, refler)
    out = []
    for x in satirlar:
        if not x.get("ref"):
            continue
        e, o = ey.get(x["ref"]), eski.get(x["ref"]) or {}
        if not (x.get("giren_id") or o.get("personel_id") or (e or {}).get("giren")):
            continue   # Codex: yalnız PANEL girişleri (girişi yapan personeli olan); merkez girişlerinde fiş kontrolü yok
        d = (e or {}).get("durum") or (o.get("durum") if o.get("durum") in DURUMLAR else None) or "bekliyor"
        gec = (_bugun() - date.fromisoformat(x["tarih"])).days
        out.append({**x, "giren": x.get("giren") or o.get("giren") or "—", "durum": d,
                    "notu": (e or {}).get("notu") or o.get("notu"), "isaretleyen": (e or {}).get("kim"),
                    "panel_gonderildi": bool(o.get("gonderildi") or x.get("fis_gonderildi")), "gecikme_gun": gec,
                    "panel_fis_yok": x.get("fis_gonderildi") is False})   # G-1 (F1.6): panelde açıkça "fiş alınmadı (HAYIR)" dendi — merkezde görünsün   # yeni panel: veri.fis_gonderildi
    tum = out
    if durum in ("bekliyor", "gelmedi"):
        out = [x for x in out if x["durum"] == durum]
    out.sort(key=lambda x: (x["tarih"], x["sube"] or ""), reverse=(durum != "bekliyor"))
    # fişi gelmeyenler — girişi yapan personel başına
    kisi: Dict[str, dict] = {}
    for x in tum:
        if x["durum"] == "gelmedi":
            k = kisi.setdefault(x["giren"], {"giren": x["giren"], "adet": 0, "tutar": 0.0})
            k["adet"] += 1
            k["tutar"] = round(k["tutar"] + x["tutar"], 2)
    return {"satirlar": out, "bekliyor": sum(1 for x in tum if x["durum"] == "bekliyor"),
            "gelmedi": sum(1 for x in tum if x["durum"] == "gelmedi"),
            "kisi_ozet": sorted(kisi.values(), key=lambda k: -k["tutar"]), "gun": gun}


class IsaretBody(BaseModel):
    ref: str
    durum: str
    notu: Optional[str] = None


@router.post("/isaretle")
def isaretle(body: IsaretBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Fiş geldi / gelmedi / muaf — Evvel Yeni'ye + (köprü) eski sisteme. Geri almak için durum 'bekliyor'."""
    _hazirla()
    if body.durum not in DURUMLAR + ("bekliyor",):
        raise HTTPException(400, "Durum: geldi / gelmedi / muaf")
    import evvel_yeni_kasa_api as kasa
    notu = (body.notu or "").strip()[:300] or None
    with db() as (conn, cur):
        kim = _aktor(cur, x_evvel_oturum)
        x = next((s for s in kasa.dukkan_giderleri(cur, "2000-01-01") + _eski_panel_kart_giderleri(cur, "2000-01-01")
                  if s.get("ref") == body.ref), None)
        if not x:
            raise HTTPException(404, "Gider bulunamadı")
        if body.durum == "bekliyor":
            cur.execute("""UPDATE ey_fis_kontrol SET iz = iz || jsonb_build_array(jsonb_build_object('durum', durum, 'notu', notu, 'kim', kim, 'zaman', zaman, 'geri_alan', %s::text)),
                                  durum='bekliyor', notu=NULL, kim=%s, zaman=NOW() WHERE ref=%s""", (kim, kim, body.ref))   # silinmez: kim ne demişti izde kalır
            _eskiye_yaz(cur, body.ref, "bekliyor", None)   # eski sütun NOT NULL DEFAULT 'bekliyor' (Fable+Codex)
        else:
            giren = x.get("giren") or (_eski_bilgi(cur, [body.ref]).get(body.ref) or {}).get("giren")
            cur.execute("""INSERT INTO ey_fis_kontrol (ref, durum, notu, kim, giren, sube, tarih, tutar, aciklama)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                           ON CONFLICT (ref) DO UPDATE SET durum=EXCLUDED.durum, notu=EXCLUDED.notu, kim=EXCLUDED.kim, zaman=NOW(),
                                                           iz = ey_fis_kontrol.iz || jsonb_build_array(jsonb_build_object('durum', ey_fis_kontrol.durum, 'notu', ey_fis_kontrol.notu,
                                                                'kim', ey_fis_kontrol.kim, 'zaman', ey_fis_kontrol.zaman)),
                                                           giren=COALESCE(EXCLUDED.giren, ey_fis_kontrol.giren)""",
                        (body.ref, body.durum, notu, kim, giren, x.get("sube"), x["tarih"], x["tutar"], (x.get("aciklama") or "")[:200]))
            _eskiye_yaz(cur, body.ref, body.durum, notu)
    return {"ok": True, "mesaj": {"geldi": "Fiş geldi", "gelmedi": "Fiş gelmedi — girişi yapan adıyla kaydedildi",
                                  "muaf": "Fiş gerekmez", "bekliyor": "Geri alındı"}[body.durum]}


# ✂️ 1 KASIM SON AKTARIM (manifest 'kesim' · Fable 3. parti 🔴 G2–G4) — eski panel giderlerinin personel adı + fiş işareti ve panelden
# KART / HAVALE ile girilmiş giderler BİR KEZ arşive; sonra fiş kontrolü eski tabloyu okumaz, eskiye yazmaz. Kesim yayınında köprü silinir.
def kesim_dondur(cur, yazan: str, ay: str) -> dict:
    import evvel_yeni_kasa_api as kasa
    from evvel_yeni_cekirdek import arsiv_yaz
    _hazirla()
    bas = __import__("evvel_yeni_cekirdek").ay_kaydir(ay, -1) + "-01"   # Fable 🟢: liste 45 gün geriye bakar — bir önceki ay da
    kart = _eski_panel_kart_giderleri(cur, bas, arsivden=False)
    refler = [x["ref"] for x in kasa.dukkan_giderleri(cur, bas) + kart if x.get("ref")]
    bilgi = _eski_bilgi(cur, refler, arsivden=False)
    arsiv_yaz(cur, "fis", "eski_bilgi", bilgi, yazan)
    arsiv_yaz(cur, "fis", "eski_kart", kart, yazan)
    return {"eski_gider_bilgi": len(bilgi), "kart_havale_gider": len(kart), "uyari": None if bilgi else "eski bilgi 0 satır — kontrol et"}
