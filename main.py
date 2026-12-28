"""EVVEL YENİ — sunucu girişi (adım 185: eski Evvel ve EVO kaldırıldı, sahip 23 Ara 2026).

Bütün iş evvel_yeni_* modüllerinde; bu dosya yalnız uygulamayı kurar: kapı, modüller, arka plan görevleri, ekran dosyaları.
Yayın öncesi: python scripts/kapi_kontrol.py"""
import logging
import pathlib
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware

import evvel_yeni_kapi
import evvel_yeni_mcp
import evvel_yeni_moduller
import evvel_yeni_oturum
import evvel_yeni_vt

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("evvel")


@asynccontextmanager
async def _omur(_app):
    try:   # hesap tablosu ilk istekten önce hazır olsun; veritabanı o an yoksa ilk giriş yeniden dener
        with evvel_yeni_vt.db() as (_c, cur):
            evvel_yeni_oturum.hesap_hazirla(cur)
    except Exception:  # noqa: BLE001
        log.warning("hesap tablosu hazırlanamadı — ilk girişte yeniden denenecek", exc_info=True)
    evvel_yeni_moduller.gorevleri_baslat()
    yield
    evvel_yeni_moduller.gorevleri_durdur()


app = FastAPI(title="Evvel", docs_url=None, redoc_url=None, openapi_url=None, lifespan=_omur)
app.add_middleware(GZipMiddleware, minimum_size=2000)


@app.middleware("http")
async def _istek(request: Request, call_next):
    """Kapı + istek kaydı + tarayıcı güvenlik başlıkları."""
    t0 = time.monotonic()
    r = await evvel_yeni_kapi.kapi(request, call_next)
    yol = request.url.path
    if yol.startswith("/api/"):
        r.headers["Cache-Control"] = r.headers.get("Cache-Control") or "no-store"
        log.info("%s %s → %s (%d ms)", request.method, yol, r.status_code, (time.monotonic() - t0) * 1000)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "SAMEORIGIN"
    r.headers["Referrer-Policy"] = "same-origin"
    r.headers["Strict-Transport-Security"] = "max-age=31536000"
    return r


@app.exception_handler(Exception)
async def _hata(request: Request, exc: Exception):
    """Ayrıntı yalnız sunucu günlüğünde; ekrana kısa bir hata numarası gider (günlükte bununla aranır)."""
    no = uuid.uuid4().hex[:8]
    log.error("HATA %s %s %s", no, request.method, request.url.path, exc_info=exc)
    return JSONResponse({"detail": f"Beklenmeyen hata (no {no}) — yeniden dene, sürerse merkeze bu numarayı söyle"}, status_code=500)


@app.get("/saglik")
def saglik():
    """Railway yeni sürümü buna bakarak devreye alır: veritabanı cevap vermiyorsa ya da bir modül yüklenmediyse eski sürüm çalışmaya devam eder."""
    bozuk = [k for k, d in evvel_yeni_moduller.DURUM.items() if d not in ("yuklendi", "kapali")]
    try:
        vt = evvel_yeni_vt.saglik()
    except Exception:  # noqa: BLE001
        vt = False
    return JSONResponse({"ok": vt and not bozuk, "bozuk_modul": len(bozuk)}, status_code=200 if vt and not bozuk else 503)


app.include_router(evvel_yeni_oturum.router)
app.include_router(evvel_yeni_mcp.router)   # Claude kapısı: MCP_ANAHTAR + MCP_HESAP_ID yoksa 404
evvel_yeni_moduller.modulleri_yukle(app)


# ───────────── Şubelerde basılı / kayıtlı ESKİ adresler → yenisi ─────────────
@app.get("/sube-panel/{sube_id}")
def _eski_panel(sube_id: str):
    return RedirectResponse(f"/panel/{sube_id}")


@app.get("/gorev-giris/{sube_id}")
@app.get("/gorev-pin")
def _eski_qr(sube_id: str = ""):
    return RedirectResponse("/q?eski=1")


@app.get("/tv")
@app.get("/tv-portre")
@app.get("/tv-menu")
def _kapali_sayfa():
    """Eski Evvel'in halka açık sayfaları: ziyaretçi merkez giriş ekranına düşmesin."""
    return HTMLResponse("<!doctype html><html lang=tr><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Tulipi</title>"
                        "<body style='font:18px system-ui;display:grid;place-content:center;min-height:90vh;text-align:center;padding:24px'>"
                        "<p><b>Bu sayfa artık kullanılmıyor.</b></p><p>Bilgi için şubelerimize uğrayabilirsiniz.</p>", status_code=410)


# ───────────── EKRAN (tek sayfa uygulaması) ─────────────
_STATIK = pathlib.Path(__file__).resolve().parent / "static"
if (_STATIK / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=_STATIK / "assets"), name="assets")


@app.get("/{yol:path}")
def _ekran(yol: str):
    if yol.startswith(("api/", "assets/")) or not (_STATIK / "index.html").is_file():
        return JSONResponse({"detail": "Bulunamadı"}, status_code=404)
    return FileResponse(_STATIK / "index.html", headers={"Cache-Control": "no-cache, no-store, must-revalidate"})
