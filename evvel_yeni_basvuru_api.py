"""💼 EVVEL YENİ · İŞ BAŞVURULARI (adım 185, sahip 23 Ara: "iş başvuru formunu bu sisteme taşı").

  · Aday formu halka açık: /is-basvurusu (şubede asılı QR aynı adres) → POST /gonder. Yalnız bu uç oturumsuzdur.
  · Merkez: Personel › İş başvuruları — liste, puan, durum, öncelik, arşiv, işe al.
  · Kayıtlar ey_basvuru'da; eski is_basvuru satırları aynı kimlikle BİR KEZ kopyalanır (eski tabloya dokunulmaz).
  · İşe al = Tanımlar'ın personel ekleme kapısı (ikinci yazıcı yok): şube, işe giriş ve ücret sorulur."""
import hashlib
import io
import json
import logging
import re
import threading
import time
import uuid
from typing import List, Optional

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from evvel_yeni_basvuru_skor import skor
from evvel_yeni_cekirdek import bekleyen_is_kaydet, ddl_bu_islemde, ddl_kur, merkez_aktor, tablo_var
from evvel_yeni_vt import db

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/evvel-yeni/basvuru", tags=["evvel-yeni-basvuru"])
DURUMLAR = ("bekliyor", "gorusme", "olumlu", "olumsuz")
TEKRAR_GUN = 30          # aynı telefondan bu süre içinde ikinci başvuru yazılmaz
SAATLIK_ADRES = 10       # aynı internet adresinden saatte en çok (şubenin ortak wifi'sinden birkaç aday başvurabilsin)
_ESKI_SUTUN_DISI = ("id", "ad_soyad", "telefon", "telefon_norm", "basvuru_ip", "durum", "oncelik", "arsivli", "ise_alindi", "personel_id",
                    "goruldu_ts", "olusturma_ts", "guncelleme_ts")
_HAZIR = False


def basvuru_hazirla(cur) -> None:
    global _HAZIR
    if _HAZIR:
        return
    if tablo_var(cur, "ey_basvuru"):
        if not ddl_bu_islemde(cur):
            _HAZIR = True
        return

    def _kur(c):
        c.execute("SELECT pg_advisory_xact_lock(7012186)")
        c.execute("""CREATE TABLE IF NOT EXISTS ey_basvuru (
            id TEXT PRIMARY KEY, ad_soyad TEXT NOT NULL, telefon TEXT NOT NULL, telefon_norm TEXT, cevap JSONB NOT NULL DEFAULT '{}'::jsonb,
            durum TEXT NOT NULL DEFAULT 'bekliyor', oncelik INTEGER NOT NULL DEFAULT 0, arsivli BOOLEAN NOT NULL DEFAULT FALSE,
            ise_alindi BOOLEAN NOT NULL DEFAULT FALSE, personel_id TEXT, goruldu_ts TIMESTAMPTZ, degistiren TEXT,
            olusturma_ts TIMESTAMPTZ NOT NULL DEFAULT NOW(), guncelleme_ts TIMESTAMPTZ)""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_ey_basvuru_tel ON ey_basvuru (telefon_norm, olusturma_ts)")
        if tablo_var(c, "is_basvuru"):
            c.execute("SELECT to_jsonb(b) AS b FROM is_basvuru b")
            for r in c.fetchall() or []:
                b = dict(r)["b"]
                b = json.loads(b) if isinstance(b, str) else b
                eski = b.get("durum") or "bekliyor"   # çok eski satırlarda öncelik / arşiv durum alanının içindeydi
                c.execute("""INSERT INTO ey_basvuru (id, ad_soyad, telefon, telefon_norm, cevap, durum, oncelik, arsivli, ise_alindi, personel_id,
                                                     goruldu_ts, degistiren, olusturma_ts, guncelleme_ts)
                             VALUES (%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s,%s,'eski sistemden',%s,%s) ON CONFLICT (id) DO NOTHING""",
                          (b["id"], b["ad_soyad"], b["telefon"], b.get("telefon_norm") or telefon_norm(b["telefon"]) or None,
                           json.dumps({k: v for k, v in b.items() if k not in _ESKI_SUTUN_DISI and v not in (None, "", [])}, ensure_ascii=False),
                           eski if eski in DURUMLAR else "gorusme" if "oncelik" in eski else "bekliyor",
                           int(b.get("oncelik") or 0) or {"birinci_oncelik": 1, "ikinci_oncelik": 2}.get(eski, 0),
                           bool(b.get("arsivli")) or eski == "arsiv", bool(b.get("ise_alindi")), b.get("personel_id"),
                           b.get("goruldu_ts"), b["olusturma_ts"], b.get("guncelleme_ts")))
    ddl_kur(cur, "sp_ey_basvuru", _kur)


def telefon_norm(ham) -> str:
    """90XXXXXXXXXX; cep telefonu olarak okunamazsa boş."""
    d = re.sub(r"\D", "", str(ham or ""))
    d = d[2:] if d.startswith("00") else d
    d = "9" + d if len(d) == 11 and d.startswith("0") else "90" + d if len(d) == 10 and d.startswith("5") else d
    return d if len(d) == 12 and d.startswith("905") else ""


# ───────────────────────── ADAY FORMU (halka açık) ─────────────────────────
_Sec = Optional[str]


def _s(n: int = 40):
    return Field(None, max_length=n)


class BasvuruBody(BaseModel):
    ad_soyad: str = Field(..., max_length=120)
    telefon: str = Field(..., max_length=32)
    dogum_yili: Optional[int] = Field(None, ge=1940, le=2015)
    ilce: _Sec = _s(80)
    yasam_durumu: _Sec = _s()
    egitim_durumu: _Sec = _s()
    universite_bol: _Sec = _s(120)
    en_erken_saat: _Sec = _s()
    ulasim: _Sec = _s()
    pozisyon: _Sec = _s()
    calisma_tercihi: _Sec = _s()
    musait_gunler: Optional[List[str]] = Field(None, max_length=7)
    baslangic: _Sec = _s()
    ek_not: _Sec = _s(2000)
    kahve_deneyim: _Sec = _s()
    nerede_calistim: _Sec = _s()
    is_ogrenilen: _Sec = _s()
    isten_en_iyi: _Sec = _s()
    isten_en_zor: _Sec = _s()
    makine_sonrasi: _Sec = _s()
    yogun_duzen: _Sec = _s()
    gun_planlama: _Sec = _s()
    arkadaslar_tanim: _Sec = _s()
    sosyal_yaklasim: _Sec = _s()
    musteri_bagli: _Sec = _s()
    sabah_hazirlik: _Sec = _s()
    yorucu_an: _Sec = _s()
    neden_bu_is: _Sec = _s()
    tempo_tercihi: _Sec = _s()
    tanitim: _Sec = _s(500)
    referans_ad: _Sec = _s(120)
    referans_tel: _Sec = _s(32)
    kaynak_sube: _Sec = _s(60)


_ADRES: dict = {}
_ADRES_KILIT = threading.Lock()


def _hiz_siniri(request: Request) -> None:
    from evvel_yeni_oturum import istemci_adresi
    a, simdi = istemci_adresi(request), time.time()
    with _ADRES_KILIT:
        for k in [k for k, ts in _ADRES.items() if simdi - ts[-1] > 3600]:
            del _ADRES[k]
        ts = [t for t in _ADRES.get(a, []) if simdi - t <= 3600]
        if len(ts) >= SAATLIK_ADRES:
            raise HTTPException(429, "Bu bağlantıdan çok fazla başvuru geldi — bir saat sonra yeniden dene")
        _ADRES[a] = ts + [simdi]


@router.post("/gonder")
def gonder(b: BasvuruBody, request: Request):
    """Aday formu. Oturum istemez; yalnız ekler, hiçbir kaydı geri okutmaz."""
    ad, tel = " ".join(b.ad_soyad.split()), telefon_norm(b.telefon)
    if len(ad) < 3:
        raise HTTPException(400, "Adını ve soyadını yaz")
    if not tel:
        raise HTTPException(400, "Telefon numarası anlaşılamadı — 05XX XXX XX XX biçiminde yaz")
    _hiz_siniri(request)
    c = {k: (v.strip() if isinstance(v, str) else [str(x)[:12] for x in v] if isinstance(v, list) else v)
         for k, v in b.model_dump(exclude={"ad_soyad", "telefon", "kaynak_sube"}).items()}
    with db() as (_c, cur):
        basvuru_hazirla(cur)
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("ey_basvuru:" + tel,))   # çift dokunuş iki kayıt açmasın
        cur.execute("SELECT 1 FROM ey_basvuru WHERE telefon_norm=%s AND olusturma_ts >= NOW() - make_interval(days => %s) LIMIT 1", (tel, TEKRAR_GUN))
        if cur.fetchone():
            raise HTTPException(409, f"Bu telefonla son {TEKRAR_GUN} günde başvuru alınmış. Başvurun sırada, yeniden göndermene gerek yok.")
        if b.kaynak_sube:   # QR'daki şube: yalnız gerçek şube adı saklanır, tutmazsa boş kalır
            from evvel_yeni_tanim_api import subeler
            h = b.kaynak_sube.strip().lower()
            c["kaynak_sube"] = next((s["ad"] for s in subeler(cur, hepsi=True) if h in (str(s["id"]).lower(), str(s["ad"]).lower())), None)
        c["pozisyon"] = c.get("pozisyon") or "barista"
        cur.execute("INSERT INTO ey_basvuru (id, ad_soyad, telefon, telefon_norm, cevap) VALUES (%s,%s,%s,%s,%s::jsonb)",
                    ("bv-" + uuid.uuid4().hex, ad, b.telefon.strip(), tel, json.dumps({k: v for k, v in c.items() if v not in (None, "", [])}, ensure_ascii=False)))
    return {"ok": True}


# ───────────────────────── MERKEZ ─────────────────────────
def _satir(r) -> dict:
    d = dict(r)
    c = d.pop("cevap")
    c = json.loads(c) if isinstance(c, str) else c
    for k in ("telefon_norm",):
        d.pop(k, None)
    d = {**c, **d}
    for k in ("goruldu_ts", "olusturma_ts", "guncelleme_ts"):
        d[k] = d[k].isoformat() if d.get(k) else None
    return {**d, "skor": skor(d)}


@router.get("/liste")
def liste(arsivli: bool = False, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Öncelikliler üstte, sonra yeniden eskiye."""
    with db() as (_c, cur):
        basvuru_hazirla(cur)
        merkez_aktor(cur, x_evvel_oturum)
        cur.execute("""SELECT * FROM ey_basvuru WHERE arsivli=%s
                        ORDER BY CASE WHEN oncelik IN (1,2) THEN oncelik ELSE 9 END, olusturma_ts DESC LIMIT 1000""", (arsivli,))
        satir = [_satir(r) for r in cur.fetchall() or []]
        cur.execute("SELECT COUNT(*) FILTER (WHERE arsivli) AS arsiv, COUNT(*) FILTER (WHERE NOT arsivli) AS aktif FROM ey_basvuru")
        return {"basvurular": satir, **{k: int(v) for k, v in dict(cur.fetchone()).items()}}


class DuzeltBody(BaseModel):
    idler: List[str] = Field(..., min_length=1, max_length=1000)
    durum: Optional[str] = None
    oncelik: Optional[int] = Field(None, ge=0, le=2)
    arsivli: Optional[bool] = None


class GorBody(BaseModel):
    id: str


@router.post("/goruldu")
def goruldu(b: GorBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Başvuru açıldı → 'yeni' işareti düşer (ilk açılış zamanı kalır)."""
    with db() as (_c, cur):
        basvuru_hazirla(cur)
        merkez_aktor(cur, x_evvel_oturum)
        cur.execute("UPDATE ey_basvuru SET goruldu_ts=NOW() WHERE id=%s AND goruldu_ts IS NULL", (b.id,))
    return {"ok": True}


@router.post("/duzelt")
def duzelt(b: DuzeltBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Durum · öncelik · arşiv birbirinden bağımsızdır: biri değişince öteki silinmez. Toplu işlem de bu kapıdan."""
    if b.durum is not None and b.durum not in DURUMLAR:
        raise HTTPException(400, "Durum geçersiz")
    with db() as (_c, cur):
        basvuru_hazirla(cur)
        kim = merkez_aktor(cur, x_evvel_oturum)
        if b.durum and b.durum != "olumlu":
            cur.execute("SELECT ad_soyad FROM ey_basvuru WHERE id = ANY(%s) AND ise_alindi LIMIT 1", (b.idler,))
            r = cur.fetchone()
            if r:
                raise HTTPException(409, f"{dict(r)['ad_soyad']} işe alındı — durumu 'olumlu' kalır. Ayrıldıysa Tanımlar › Personel'den işaretle.")
        cur.execute("""UPDATE ey_basvuru SET durum=COALESCE(%s, durum), oncelik=COALESCE(%s, oncelik), arsivli=COALESCE(%s, arsivli),
                              goruldu_ts=COALESCE(goruldu_ts, NOW()), degistiren=%s, guncelleme_ts=NOW() WHERE id = ANY(%s)""",
                    (b.durum, b.oncelik, b.arsivli, kim, b.idler))
        if not cur.rowcount:
            raise HTTPException(404, "Başvuru bulunamadı — sayfayı yenile")
        return {"ok": True, "sayi": cur.rowcount}


class IseAlBody(BaseModel):
    sube_id: Optional[str] = None
    giris: str
    calisma_turu: str = "tam"
    maas: Optional[float] = None
    gorev: Optional[str] = Field(None, max_length=40)


@router.post("/{bid}/ise-al")
def ise_al(bid: str, b: IseAlBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    from evvel_yeni_tanim_api import TanimBody, ekle
    with db() as (_c, cur):
        basvuru_hazirla(cur)
        kim = merkez_aktor(cur, x_evvel_oturum)
        cur.execute("SELECT * FROM ey_basvuru WHERE id=%s FOR UPDATE", (bid,))   # çift tık ikinci personel açmasın
        r = cur.fetchone()
        if not r:
            raise HTTPException(404, "Başvuru bulunamadı")
        r = dict(r)
        if r["ise_alindi"]:
            raise HTTPException(409, f"{r['ad_soyad']} zaten işe alınmış")
        p = ekle("personel", TanimBody(ad=r["ad_soyad"], sube_id=b.sube_id or None, giris=b.giris, calisma_turu=b.calisma_turu, maas=b.maas,
                                       gorev=(b.gorev or "").strip() or None), x_evvel_oturum)
        cur.execute("""UPDATE ey_basvuru SET ise_alindi=TRUE, personel_id=%s, durum='olumlu', goruldu_ts=COALESCE(goruldu_ts, NOW()),
                              degistiren=%s, guncelleme_ts=NOW() WHERE id=%s""", (p["id"], kim, bid))
    return {"ok": True, "personel_id": p["id"], "mesaj": f"{r['ad_soyad']} personele eklendi — PIN'ini Tanımlar › Personel'den ver"}


@router.post("/{bid}/sil")
def sil(bid: str, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Kalıcı silme (aday isterse bilgileri tutulmaz). İşe alınanın başvurusu silinmez, arşivlenir."""
    with db() as (_c, cur):
        basvuru_hazirla(cur)
        kim = merkez_aktor(cur, x_evvel_oturum)
        cur.execute("DELETE FROM ey_basvuru WHERE id=%s AND NOT ise_alindi RETURNING id", (bid,))
        if not cur.fetchone():
            raise HTTPException(409, "Silinemedi — işe alınmış başvuru yalnız arşivlenir (ya da kayıt zaten yok)")
        log.info("iş başvurusu silindi: %s · %s", hashlib.sha256(bid.encode()).hexdigest()[:10], kim)
    return {"ok": True, "mesaj": "Başvuru kalıcı olarak silindi"}


@router.get("/qr.png")
def qr(request: Request, sube: Optional[str] = None):
    """Şubeye asılacak QR — sitenin o an açık olduğu adrese gider; sube verilirse başvurunun nereden geldiği yazılır."""
    import qrcode
    taban = (request.headers.get("x-forwarded-proto") or request.url.scheme) + "://" + (request.headers.get("x-forwarded-host") or request.url.netloc)
    ek = f"?sube={sube}" if sube and re.fullmatch(r"[A-Za-z0-9_-]{1,60}", sube) else ""
    q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=4)
    q.add_data(taban + "/is-basvurusu" + ek)
    q.make(fit=True)
    buf = io.BytesIO()
    q.make_image(fill_color="black", back_color="white").save(buf, format="PNG")
    return Response(buf.getvalue(), media_type="image/png")


def _bekleyen(cur, _b: dict) -> list:
    """Okunmamış başvurular tek satır."""
    basvuru_hazirla(cur)
    cur.execute("SELECT COUNT(*) AS n, MIN(olusturma_ts) AS ilk FROM ey_basvuru WHERE goruldu_ts IS NULL AND NOT arsivli")
    r = dict(cur.fetchone())
    if not r["n"]:
        return []
    return [{"tur": "is_basvuru", "genel": True, "grup": "personel", "id": "basvuru", "tarih": r["ilk"].date().isoformat(), "etiket": "💼 İş başvurusu",
             "ad": f"{r['n']} yeni başvuru", "alt": "okunmadı", "sayfa": "is_basvurulari", "dugme": "Başvurular"}]


bekleyen_is_kaydet("basvuru", _bekleyen)
