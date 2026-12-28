"""🤖 EVVEL YENİ · CLAUDE KAPISI (MCP) — telefondan / bilgisayardan Claude'un Evvel'e bağlanması.

Nasıl çalışır:
  · Railway'de iki değişken: MCP_ANAHTAR (uzun rastgele metin) ve MCP_HESAP_KULLANICI (Claude hesabının kullanıcı adı;
    kimlik biliniyorsa onun yerine MCP_HESAP_ID). Eksikse kapı HİÇ AÇILMAZ (404).
  · Claude bu adresi özel bağlayıcı olarak ekler:  https://<alan>/mcp/<MCP_ANAHTAR>
  · Kapı kendi başına iş yapmaz: istekleri Evvel'in KENDİ /api/evvel-yeni uçlarına, o Claude hesabının oturumuyla iletir.
    Yani kapı (evvel_yeni_kapi), izinler (evvel_yeni_yetki), uçların doğrulamaları ve "değiştiren" kayıtları AYNEN işler.
    Claude'un neye yetkisi olduğunu merkez, Evvel'deki hesap izinlerinden belirler; kapatmak için hesabı pasife almak yeter.
  · Hesap / oturum uçları (oturum/…) bu kapıdan GEÇMEZ.
"""
import hmac
import json
import logging
import os

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from evvel_yeni_oturum import jeton_uret

log = logging.getLogger(__name__)
router = APIRouter()
ONEK = "/api/evvel-yeni/"
YASAK = ("oturum/",)
YONTEMLER = ("GET", "POST", "PUT", "PATCH", "DELETE")

ARACLAR = [
    {"name": "evvel_yollar",
     "description": "Evvel'in uç listesi (yöntem + yol). Hangi işlemin hangi uçtan yapıldığını bulmak için önce bunu çağır; ad parçasıyla süzülür.",
     "inputSchema": {"type": "object", "properties": {"ara": {"type": "string", "description": "yolda geçen kelime, örn. toptanci"}}}},
    {"name": "evvel_api",
     "description": "Evvel'in kendi API'sini Claude hesabının izinleriyle çağırır. GET okur; POST/PUT/PATCH/DELETE kayıt DEĞİŞTİRİR — "
                    "yazmadan önce kullanıcıya ne yapılacağını söyleyip onay al. yol: /api/evvel-yeni/ ile başlar.",
     "inputSchema": {"type": "object", "properties": {
         "yontem": {"type": "string", "enum": list(YONTEMLER)},
         "yol": {"type": "string", "description": "örn. /api/evvel-yeni/kasa/ozet?gun=2026-12-28"},
         "govde": {"type": "object", "description": "POST/PUT/PATCH için JSON gövde"},
         "alanlar": {"type": "array", "items": {"type": "string"},
                     "description": "BÜYÜK cevaplarda yalnız bu alanları döndür (cevap 60.000 karakterde kesilmesin). Noktalı yol, dizi için []: "
                                    "örn. [\"veri.toptancilar[].ad\", \"veri.toptancilar[].bakiye\", \"veri.ozet.toplam\"]. Sonuç {yol: değer(ler)}."},
         "sinir": {"type": "integer", "description": "alanlar ile birlikte: her yoldan en çok kaç değer (varsayılan 200)"}},
         "required": ["yontem", "yol"]}},
]


def _acik() -> bool:
    return bool(os.environ.get("MCP_ANAHTAR")) and bool(os.environ.get("MCP_HESAP_ID") or os.environ.get("MCP_HESAP_KULLANICI"))


def _hesap_id() -> str:
    """MCP_HESAP_ID verilmişse o; yoksa MCP_HESAP_KULLANICI (hesabın kullanıcı adı) ile ey_hesap'tan bulunur — kimliği elle aramaya gerek kalmaz."""
    if os.environ.get("MCP_HESAP_ID"):
        return os.environ["MCP_HESAP_ID"]
    from evvel_yeni_oturum import hesap_hazirla
    from evvel_yeni_vt import db
    with db() as (_c, cur):
        hesap_hazirla(cur)
        cur.execute("SELECT id FROM ey_hesap WHERE LOWER(kullanici_adi)=LOWER(%s) AND aktif", (os.environ["MCP_HESAP_KULLANICI"].strip(),))
        r = cur.fetchone()
    if not r:
        raise RuntimeError("MCP_HESAP_KULLANICI ile açık hesap bulunamadı")
    return str(dict(r)["id"])


def _yollar(request: Request, ara: str):
    """Uç listesi FastAPI'nin kendi şemasından (openapi_url kapalı, ama app.openapi() çalışır) — iç yapıya bağlı değil."""
    cikti = []
    for yol, yontemler in (request.app.openapi().get("paths") or {}).items():
        if not yol.startswith(ONEK) or any(yol.startswith(ONEK + y) for y in YASAK):
            continue
        if ara and ara.lower() not in yol.lower():
            continue
        cikti += [f"{y.upper()} {yol}" for y in yontemler if y.upper() in YONTEMLER]
    return sorted(cikti)[:300]


def _topla(v, parcalar):
    """Noktalı yoldaki değerleri toplar: 'a.b[].c' → a.b dizisindeki her öğenin c'si."""
    if not parcalar:
        return [v]
    t, geri = parcalar[0], parcalar[1:]
    if t.endswith("[]"):
        anahtar = t[:-2]
        if anahtar:
            v = v.get(anahtar) if isinstance(v, dict) else None
        if not isinstance(v, list):
            return []
        cikti = []
        for oge in v:
            cikti += _topla(oge, geri)
        return cikti
    if isinstance(v, dict) and t in v:
        return _topla(v[t], geri)
    return []


def _sec(veri, alanlar, sinir=200):
    """Büyük cevaptan yalnız istenen alanları alır — kesilmeden önce uygulanır."""
    if isinstance(veri, dict) and isinstance(veri.get("veri"), str):
        try:
            veri = {**veri, "veri": json.loads(veri["veri"])}
        except ValueError:
            pass
    sonuc = {}
    for yol in alanlar[:40]:
        ps = [p for p in str(yol).split(".") if p]
        bulunan = _topla(veri, ps)
        sonuc[yol] = bulunan[:sinir] if any(p.endswith("[]") for p in ps) else (bulunan[0] if bulunan else None)
    return sonuc


async def _api(request: Request, a: dict):
    import httpx
    yontem = str(a.get("yontem", "")).upper()
    yol = str(a.get("yol", ""))
    if yontem not in YONTEMLER:
        return {"hata": "yöntem geçersiz"}
    if not yol.startswith(ONEK) or ".." in yol or any(yol.startswith(ONEK + y) for y in YASAK):
        return {"hata": "yol /api/evvel-yeni/ ile başlamalı (oturum/hesap uçları kapalı)"}
    jeton = jeton_uret(_hesap_id(), gun=1)
    if yontem != "GET":
        log.warning("CLAUDE KAPISI yazma: %s %s %s", yontem, yol, json.dumps(a.get("govde"), ensure_ascii=False, default=str)[:500])
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=request.app), base_url="http://evvel.ic", timeout=60) as c:
        r = await c.request(yontem, yol, headers={"X-Evvel-Oturum": jeton}, json=a.get("govde") if yontem != "GET" else None)
    try:
        veri = r.json()
    except Exception:  # noqa: BLE001
        veri = r.text[:2000]
    if a.get("alanlar") and r.status_code == 200 and isinstance(a["alanlar"], list):
        try:
            veri = _sec(veri, a["alanlar"], int(a.get("sinir") or 200))
        except Exception as e:  # noqa: BLE001
            return {"durum": r.status_code, "hata": f"alanlar uygulanamadı: {e}"}
    metin = json.dumps(veri, ensure_ascii=False, default=str)
    if len(metin) > 60000:
        metin = metin[:60000] + " …(kesildi, daha dar sorgula)"
    return {"durum": r.status_code, "veri": json.loads(metin) if len(metin) <= 60000 else metin}


@router.post("/mcp/{anahtar}")
async def mcp_kapi(anahtar: str, request: Request):
    if not _acik() or not hmac.compare_digest(anahtar, os.environ["MCP_ANAHTAR"]):
        raise HTTPException(404)
    m = await request.json()
    mid, yontem = m.get("id"), m.get("method", "")
    if mid is None:
        return JSONResponse({}, status_code=202)
    if yontem == "initialize":
        sonuc = {"protocolVersion": (m.get("params") or {}).get("protocolVersion", "2025-03-26"),
                 "capabilities": {"tools": {}}, "serverInfo": {"name": "evvel", "version": "1"}}
    elif yontem == "tools/list":
        sonuc = {"tools": ARACLAR}
    elif yontem == "tools/call":
        p = m.get("params") or {}
        try:
            ad, a = p.get("name"), p.get("arguments") or {}
            veri = _yollar(request, str(a.get("ara", ""))) if ad == "evvel_yollar" else await _api(request, a) if ad == "evvel_api" else {"hata": "bilinmeyen araç"}
            sonuc = {"content": [{"type": "text", "text": json.dumps(veri, ensure_ascii=False, default=str)}]}
        except Exception as e:  # noqa: BLE001
            log.error("CLAUDE KAPISI hata", exc_info=True)
            sonuc = {"isError": True, "content": [{"type": "text", "text": f"Hata: {e}"}]}
    elif yontem == "ping":
        sonuc = {}
    else:
        return JSONResponse({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "yok"}})
    return JSONResponse({"jsonrpc": "2.0", "id": mid, "result": sonuc})
