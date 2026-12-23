"""🚪 EVVEL YENİ · KAPI (adım 185) — her /api isteği buradan geçer. Eski kilit_gozlem + main.py ara katmanları yerine sıfırdan yazıldı.

  · /api/evvel-yeni dışındaki /api yolu YOKTUR (404).
  · Merkez uçları geçerli oturum ister; istisnalar kendi imzasını denetleyenlerdir: şube paneli (tablet imzası), telefon (cihaz imzası).
  · Oturumlu istek kişinin iznine bakar (evvel_yeni_yetki — yol sözlüğü tek yerde).
Yeni eklenen uç kendiliğinden KAPALI doğar; açmak için aşağıdaki listeye yazılması gerekir."""
import logging
import re

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from evvel_yeni_oturum import jeton_gecerli

log = logging.getLogger(__name__)
ONEK = "/api/evvel-yeni/"
_OTURUMSUZ_ONEK = (ONEK + "panel/", ONEK + "yoklama/")
_OTURUMSUZ = {("POST", ONEK + "oturum/giris"), ("GET", ONEK + "oturum/durum"), ("POST", ONEK + "basvuru/gonder")}
_BELGE_TELEFON = re.compile(r"^/api/evvel-yeni/toptanci/teslim/[^/]+/belge-telefon/?$")


def oturumsuz_gecer(yontem: str, yol: str) -> bool:
    return yol.startswith(_OTURUMSUZ_ONEK) or (yontem.upper(), yol.rstrip("/")) in _OTURUMSUZ or bool(_BELGE_TELEFON.match(yol))


async def kapi(request: Request, call_next):
    yol = request.url.path
    if not (yol == "/api" or yol.startswith("/api/")):
        return await call_next(request)
    if not yol.startswith(ONEK):
        return JSONResponse({"detail": "Bulunamadı"}, status_code=404)
    jeton = request.headers.get("X-Evvel-Oturum") or ""
    if not oturumsuz_gecer(request.method, yol) and not jeton_gecerli(jeton):
        return JSONResponse({"detail": "Merkez oturumu gerekli"}, status_code=401)
    if jeton and not yol.startswith(ONEK + "oturum/"):
        try:
            from evvel_yeni_yetki import istek_karari
            karar = await run_in_threadpool(istek_karari, request.method, yol, jeton)
        except Exception:  # noqa: BLE001 — karar verilemezse kapı AÇILMAZ
            log.warning("yetki kapısı karar veremedi", exc_info=True)
            karar = (503, "İzinler şu an okunamadı — biraz sonra yeniden dene")
        if karar and karar[0] == 401 and oturumsuz_gecer(request.method, yol):
            karar = None   # şube paneli / telefon kendi imzasıyla çalışır; tarayıcıda kalmış eski oturum onu durdurmaz
        if karar:
            return JSONResponse({"detail": karar[1]}, status_code=karar[0])
    return await call_next(request)
