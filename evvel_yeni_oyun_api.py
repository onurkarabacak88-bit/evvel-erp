"""🎮 EVVEL YENİ · TULİPİ OYUNU (sahip 25 Ara 2026: "kod ya da izleme alanlarını Evvel'de ayrı bir sekmeye koy, sürekli link istemeyeyim").

Oyun ayrı bir sunucudur (OYUN_ADRES); Evvel onun yönetim sayfalarını çerçevede gösterir, oyunun verisini tutmaz.
  · Yönetim anahtarı KODDA YAZMAZ: oyunun rapor sayfasındaki "Evvel'e bağla" düğmesi bir kez getirir, oyuna sorulup doğrulanır,
    ey_ayar 'oyun_anahtar' satırında durur. Anahtar değişirse aynı düğmeye yeniden basmak yeter.
  · Şube panelindeki "Oyun kahvesi" kutusu da oyuna buradan sorar (sube_kodu): kodun tek kaydı oyundadır, iki şubede geçmez.
  · Kapatmak = evvel_yeni_moduller.py'de acik=False. Para / depo defterlerine dokunmaz.
"""

import json
import re
import urllib.error
import urllib.request
from typing import Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from evvel_yeni_cekirdek import aktor, ayar_oku, ayar_yaz
from evvel_yeni_vt import db

router = APIRouter(prefix="/api/evvel-yeni/oyun", tags=["evvel-yeni-oyun"])
OYUN_ADRES = "https://oyun.tulipicoffee.com"
AYAR = "oyun_anahtar"


class BaglaBody(BaseModel):
    anahtar: str


@router.get("/baglanti")
def baglanti():
    with db() as (_c, cur):
        a = ayar_oku(cur, AYAR)
    return {"bagli": bool(a), "adres": OYUN_ADRES, "anahtar": a}


def _dogru_mu(anahtar: str) -> bool:
    istek = urllib.request.Request(f"{OYUN_ADRES}/api/izle?anahtar={anahtar}", headers={"User-Agent": "Evvel"})
    try:
        with urllib.request.urlopen(istek, timeout=8) as r:
            return r.status == 200
    except urllib.error.HTTPError:
        return False
    except OSError as e:
        raise HTTPException(502, "Oyun sunucusuna ulaşılamadı, biraz sonra yeniden dene") from e


@router.post("/bagla")
def bagla(body: BaglaBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    a = body.anahtar.strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,64}", a) or not _dogru_mu(a):
        raise HTTPException(400, "Bu bağlantı geçerli değil. Oyunun rapor sayfasındaki düğmeye yeniden bas.")
    with db() as (_c, cur):
        ayar_yaz(cur, AYAR, a, aktor(cur, x_evvel_oturum))
    return {"tamam": True, "mesaj": "Oyun Evvel'e bağlandı"}


def sube_kodu(cur, kod: str, istek: str = "", sube: str = "", veren: str = "", ver: bool = False) -> dict:
    """PUBLIC — şube paneli: hediye kahve kodunu oyuna sorar; ver=True ise 'verildi' yazdırır. Dönüş {durum, ad?, t?, sube?}:
    gecerli · tamam · verildi (daha önce) · para (LALE: şubede verilmez) · yok. Aynı istek no'su ikinci kez 'tamam' döner."""
    a = ayar_oku(cur, AYAR)
    if not a:
        raise HTTPException(503, "Oyun Evvel'e bağlı değil — merkeze haber ver")
    govde = json.dumps({"kod": kod, "ver": ver, "istek": istek, "sube": sube, "veren": veren}).encode("utf-8")
    r = urllib.request.Request(f"{OYUN_ADRES}/api/sube-kod", data=govde, method="POST",
                               headers={"User-Agent": "Evvel", "Content-Type": "application/json", "X-Anahtar": str(a)})
    try:
        with urllib.request.urlopen(r, timeout=8) as y:
            return json.loads(y.read().decode("utf-8"))
    except (OSError, ValueError) as e:   # HTTPError de OSError'dır
        raise HTTPException(502, "Oyuna ulaşılamadı, kod işlenmedi. Biraz sonra yeniden dene.") from e
