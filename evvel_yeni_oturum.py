"""🔐 EVVEL YENİ · GİRİŞ VE HESAPLAR (adım 185) — eski admin_oturum + kullanici_api yerine sıfırdan yazıldı.

Jeton: "<bitiş>.<imza>" (ortak şifre) ya da "<bitiş>.<hesap>.<imza>" (kişisel). İmza anahtarı ADMIN_SIFRE: ortak şifre değişince bütün
oturumlar düşer. Biçim eskisiyle AYNI → açık oturumlar yayında kapanmaz.
  · Hesaplar ey_hesap'ta (eski `kullanici` satırları bir kez kopyalanır, kimlikler aynı → izinler korunur).
  · Şifre özeti scrypt; eski sha256 özeti ilk doğru girişte kendiliğinden yenilenir.
  · Yanlış giriş sınırı: aynı adresten 15 dakikada 8 yanlış → bekle; toplamda çok yanlış gelirse her deneme yavaşlar.
  · ADMIN_SIFRE tanımlı değilse ortak giriş KAPALIDIR (kodda varsayılan şifre yok)."""
import hashlib
import hmac
import logging
import os
import secrets
import threading
import time
from typing import Optional, Tuple

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel

from evvel_yeni_vt import db

log = logging.getLogger(__name__)
OTURUM_GUN = 30
EN_KISA_SIFRE = 8
_GIZ = (os.environ.get("ADMIN_SIFRE") or "").strip()
# Şifre yoksa imza anahtarı rastgele: kimse jeton üretemez (kişisel girişler de sunucu yeniden başlayınca düşer)
_ANAHTAR = (_GIZ or secrets.token_hex(32)).encode("utf-8")


# ───────────────────────── JETON ─────────────────────────
def _imzala(govde: str) -> str:
    return hmac.new(_ANAHTAR, govde.encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def jeton_uret(hesap_id: Optional[str] = None, gun: int = OTURUM_GUN) -> str:
    govde = f"{int(time.time()) + gun * 86400}" + (f".{hesap_id}" if hesap_id else "")
    return f"{govde}.{_imzala(govde)}"


def jeton_coz(jeton: Optional[str]) -> Tuple[bool, int, Optional[str]]:
    """(geçerli mi, kalan saniye, hesap kimliği | None = ortak giriş)."""
    p = (jeton or "").split(".")
    if len(p) not in (2, 3) or not p[0].isdigit():
        return False, 0, None
    govde = ".".join(p[:-1])
    if not hmac.compare_digest(p[-1].encode("utf-8"), _imzala(govde).encode("utf-8")):
        return False, 0, None
    kalan = int(p[0]) - int(time.time())
    return kalan > 0, max(0, kalan), (p[1] if len(p) == 3 and p[1] else None)


def jeton_gecerli(jeton: Optional[str]) -> bool:
    return jeton_coz(jeton)[0]


# ───────────────────────── ŞİFRE ÖZETİ ─────────────────────────
def _scrypt(sifre: str, tuz: bytes) -> bytes:
    return hashlib.scrypt(sifre.encode("utf-8"), salt=tuz, n=2 ** 14, r=8, p=1, dklen=32)


def ozet_uret(sifre: str) -> str:
    t = secrets.token_bytes(16)
    return f"scrypt${t.hex()}${_scrypt(sifre, t).hex()}"


def ozet_dogru(sifre: str, ozet: str, eski_tuz: Optional[str] = None) -> bool:
    try:
        if ozet.startswith("scrypt$"):
            _, t, o = ozet.split("$")
            return hmac.compare_digest(_scrypt(sifre, bytes.fromhex(t)).hex(), o)
        return bool(eski_tuz) and hmac.compare_digest(hashlib.sha256(f"{eski_tuz}:{sifre}".encode()).hexdigest(), ozet)
    except (ValueError, AttributeError):
        return False


# ───────────────────────── YANLIŞ GİRİŞ SINIRI ─────────────────────────
_PENCERE_SN, _ADRES_SINIR, _TOPLAM_SINIR = 900, 8, 60
_YANLIS: dict = {}
_YANLIS_KILIT = threading.Lock()


def istemci_adresi(request: Request) -> str:
    """PUBLIC — isteğin geldiği internet adresi (yalnız kötüye kullanım sınırı için)."""
    # Railway'in ön sunucusu gerçek adresi X-Real-IP'ye kendisi yazar; X-Forwarded-For'un başını istemci uydurabilir (yalnız yedek)
    x = (request.headers.get("x-real-ip") or (request.headers.get("x-forwarded-for") or "").split(",")[0]).strip()
    return (x or (request.client.host if request.client else "?"))[:64]


def _sinir_bak(adres: str) -> None:
    simdi = time.time()
    with _YANLIS_KILIT:
        for a in [a for a, ts in _YANLIS.items() if not ts or simdi - ts[-1] > _PENCERE_SN]:
            del _YANLIS[a]
        ts = [t for t in _YANLIS.get(adres, []) if simdi - t <= _PENCERE_SN]
        toplam = sum(len(v) for v in _YANLIS.values())
    if len(ts) >= _ADRES_SINIR:
        dk = max(1, int((_PENCERE_SN - (simdi - ts[-_ADRES_SINIR])) // 60) + 1)
        raise HTTPException(429, f"Çok fazla yanlış deneme — {dk} dakika sonra yeniden dene")
    if toplam >= _TOPLAM_SINIR:
        time.sleep(1.5)


def _yanlis_yaz(adres: str) -> None:
    with _YANLIS_KILIT:
        _YANLIS.setdefault(adres, []).append(time.time())
        _YANLIS[adres] = _YANLIS[adres][-50:]


# ───────────────────────── HESAPLAR ─────────────────────────
_HAZIR = False


def hesap_hazirla(cur) -> None:
    """ey_hesap — çağıranın işleminde (çekirdeğin TEK DDL modeli). Eski `kullanici` satırları bir kez kopyalanır."""
    global _HAZIR
    if _HAZIR:
        return
    from evvel_yeni_cekirdek import ddl_bu_islemde, ddl_kur, tablo_var
    if tablo_var(cur, "ey_hesap"):
        if not ddl_bu_islemde(cur):
            _HAZIR = True
        return

    def _kur(c):
        c.execute("SELECT pg_advisory_xact_lock(7012185)")
        c.execute("""CREATE TABLE IF NOT EXISTS ey_hesap (
            id TEXT PRIMARY KEY, ad TEXT NOT NULL, kullanici_adi TEXT NOT NULL, sifre_ozet TEXT NOT NULL, eski_tuz TEXT, rol TEXT,
            aktif BOOLEAN NOT NULL DEFAULT TRUE, son_giris TIMESTAMPTZ, olusturan TEXT, olusturma TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            sifre_degisti TIMESTAMPTZ)""")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_ey_hesap_ad ON ey_hesap (LOWER(kullanici_adi))")
        if tablo_var(c, "kullanici"):
            c.execute("""INSERT INTO ey_hesap (id, ad, kullanici_adi, sifre_ozet, eski_tuz, rol, aktif, son_giris, olusturan, olusturma)
                         SELECT id, ad, kullanici_adi, sifre_hash, sifre_salt, rol, aktif, son_giris, 'eski sistemden', olusturma FROM kullanici
                         ON CONFLICT DO NOTHING""")
    ddl_kur(cur, "sp_ey_hesap", _kur)


def hesap_adi(cur, hesap_id: str) -> Optional[str]:
    """PUBLIC — kaydı yapanın adı (yalnız açık hesap)."""
    hesap_hazirla(cur)
    cur.execute("SELECT ad FROM ey_hesap WHERE id=%s", (str(hesap_id),))
    r = cur.fetchone()
    return str(dict(r)["ad"])[:60] if r and dict(r).get("ad") else None


def hesap_acik(cur, jeton: Optional[str]) -> bool:
    """PUBLIC — kişisel oturum hâlâ kullanılabilir mi: hesap açık VE jeton son şifre değişikliğinden sonra alınmış.
    (Telefonu kaybolanın şifresi değişince eski oturum aynı anda düşer.) Ortak giriş için True."""
    gecerli, kalan, kid = jeton_coz(jeton)
    if not gecerli or not kid:
        return gecerli
    hesap_hazirla(cur)
    verilis = int(time.time()) + kalan - OTURUM_GUN * 86400
    cur.execute("SELECT 1 FROM ey_hesap WHERE id=%s AND aktif AND (sifre_degisti IS NULL OR sifre_degisti <= to_timestamp(%s))", (kid, verilis + 1))
    return cur.fetchone() is not None


def oturum_acik(jeton: Optional[str]) -> bool:
    """PUBLIC — kendi bağlantısıyla tam denetim (imza + süre + hesap)."""
    if not jeton_gecerli(jeton):
        return False
    with db() as (_c, cur):
        return hesap_acik(cur, jeton)


router = APIRouter(prefix="/api/evvel-yeni/oturum", tags=["evvel-yeni-oturum"])


class GirisBody(BaseModel):
    kullanici_adi: Optional[str] = None
    sifre: str


@router.post("/giris")
def giris(b: GirisBody, request: Request):
    """Kullanıcı adı doluysa kişisel hesap, boşsa ortak şifre. Hata hangi alanın yanlış olduğunu söylemez."""
    adres = istemci_adresi(request)
    _sinir_bak(adres)
    kadi = (b.kullanici_adi or "").strip()
    sifre = b.sifre or ""
    if len(sifre) > 200 or len(kadi) > 80:
        raise HTTPException(400, "Giriş bilgisi çok uzun")
    if not kadi:
        if not _GIZ or not hmac.compare_digest(sifre.strip().encode("utf-8"), _GIZ.encode("utf-8")):
            _yanlis_yaz(adres)
            raise HTTPException(401, "Şifre yanlış")
        return {"ok": True, "jeton": jeton_uret(), "gecerlilik_gun": OTURUM_GUN}
    with db() as (_c, cur):
        hesap_hazirla(cur)
        cur.execute("SELECT id, sifre_ozet, eski_tuz, aktif FROM ey_hesap WHERE LOWER(kullanici_adi)=LOWER(%s)", (kadi,))
        k = dict(cur.fetchone() or {})
        dogru = ozet_dogru(sifre, k.get("sifre_ozet") or f"scrypt${'00' * 16}${'00' * 32}", k.get("eski_tuz"))
        if dogru and k.get("aktif"):
            cur.execute("UPDATE ey_hesap SET son_giris=NOW() WHERE id=%s", (k["id"],))
            if not k["sifre_ozet"].startswith("scrypt$"):
                cur.execute("UPDATE ey_hesap SET sifre_ozet=%s, eski_tuz=NULL WHERE id=%s", (ozet_uret(sifre), k["id"]))
    if not (dogru and k.get("aktif")):
        _yanlis_yaz(adres)
        raise HTTPException(401, "Kullanıcı adı ya da şifre yanlış")
    return {"ok": True, "jeton": jeton_uret(str(k["id"])), "gecerlilik_gun": OTURUM_GUN}


@router.get("/durum")
def durum(x_evvel_oturum: Optional[str] = Header(default=None)):
    """Saklanan oturum hâlâ geçerli mi (jeton adreste değil başlıkta taşınır). Kapatılan hesabın oturumu düşer."""
    gecerli, kalan, kid = jeton_coz(x_evvel_oturum)
    gecerli = gecerli and (not kid or oturum_acik(x_evvel_oturum))
    return {"gecerli": gecerli, "kalan_gun": round(kalan / 86400, 1) if gecerli else 0}


class HesapBody(BaseModel):
    ad: str
    kullanici_adi: str
    sifre: Optional[str] = None   # yeni hesapta zorunlu; boşsa var olan şifre kalır
    rol: Optional[str] = None
    aktif: bool = True


@router.post("/hesap")
def hesap_ekle(b: HesapBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    return _hesap_yaz(None, b, x_evvel_oturum)


@router.post("/hesap/{hid}")
def hesap_duzelt(hid: str, b: HesapBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    return _hesap_yaz(hid, b, x_evvel_oturum)


def _hesap_yaz(hid: Optional[str], b: HesapBody, jeton: Optional[str]) -> dict:
    """Yalnız sahip / ortak giriş. Hesap silinmez, kapatılır (kayıtlardaki ad kaybolmasın)."""
    from evvel_yeni_cekirdek import aktor
    from evvel_yeni_yetki import sahip_kapisi
    sahip_kapisi(jeton)
    ad, kadi, sifre = " ".join((b.ad or "").split())[:60], (b.kullanici_adi or "").strip()[:80], b.sifre or ""
    if len(ad) < 2 or len(kadi) < 3:
        raise HTTPException(400, "Ad ve en az 3 harfli kullanıcı adı yaz")
    if sifre and not EN_KISA_SIFRE <= len(sifre) <= 200:
        raise HTTPException(400, f"Şifre en az {EN_KISA_SIFRE} karakter olmalı")
    if not hid and not sifre:
        raise HTTPException(400, "Yeni hesap için şifre yaz")
    with db() as (_c, cur):
        hesap_hazirla(cur)
        cur.execute("SELECT pg_advisory_xact_lock(7012121)")   # yetki yazımıyla aynı kilit: son sahip kapatılamasın
        kim = aktor(cur, jeton)
        cur.execute("SELECT 1 FROM ey_hesap WHERE LOWER(kullanici_adi)=LOWER(%s) AND id <> %s", (kadi, hid or ""))
        if cur.fetchone():
            raise HTTPException(409, "Bu kullanıcı adı kullanılıyor")
        if hid:
            if not b.aktif:
                cur.execute("""SELECT 1 FROM ey_yetki WHERE kullanici_id=%s AND sahip AND NOT EXISTS (
                                 SELECT 1 FROM ey_yetki y JOIN ey_hesap h ON h.id=y.kullanici_id WHERE y.sahip AND h.aktif AND h.id<>%s)""", (hid, hid))
                if cur.fetchone():
                    raise HTTPException(409, "Son sahip hesabı kapatılamaz")
            cur.execute("""UPDATE ey_hesap SET ad=%s, kullanici_adi=%s, rol=%s, aktif=%s, sifre_ozet=COALESCE(%s, sifre_ozet),
                                  sifre_degisti=CASE WHEN %s::text IS NULL THEN sifre_degisti ELSE NOW() END,
                                  eski_tuz=CASE WHEN %s::text IS NULL THEN eski_tuz END WHERE id=%s RETURNING id""",
                        (ad, kadi, (b.rol or "").strip()[:40] or None, b.aktif, *([ozet_uret(sifre)] * 3 if sifre else [None] * 3), hid))
            if not cur.fetchone():
                raise HTTPException(404, "Hesap bulunamadı")
        else:
            hid = "hs-" + secrets.token_hex(8)
            cur.execute("INSERT INTO ey_hesap (id, ad, kullanici_adi, sifre_ozet, rol, aktif, olusturan) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                        (hid, ad, kadi, ozet_uret(sifre), (b.rol or "").strip()[:40] or None, b.aktif, kim))
    return {"ok": True, "id": hid, "mesaj": f"{ad} kaydedildi" + ("" if b.aktif else " (hesap kapalı)")}
