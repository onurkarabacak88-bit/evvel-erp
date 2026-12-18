import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_REPO = _os.environ.get("EVVEL_REPO", _os.path.dirname(_HERE))
_ESKI = _os.environ.get("ESKI_DIR", "/tmp/eski")   # eski sürüm: git show 5b1443ae:<dosya> > $ESKI_DIR/<dosya>
import sys; sys.path.insert(0, _HERE)
from sim_urunac import *
gonder("0 · Normal gönderim")
gonder("1 · Tablet dünden açık (gün değişti)", istemci_gunu="2026-12-15")
gonder("2 · Gün kapanmış", kapali=True)
gonder("3 · Ara kasa sayımı bekliyor", ara={"durum": "bekliyor"})
gonder("4 · Merkez ürün sayımı istemiş", urun_sayim={"id": "x", "govde": "{}"})
gonder("5 · PIN yanlış", pin_ok=False)
gonder("6 · QR girişi yok", qr=False)
gonder("7 · Olağandışı adet, onaysız", olagan=1)
gonder("7b· Olağandışı adet, onaylı", olagan=1, emin=True)
gonder("8 · Panel DENEME modu", kuru=True)
gonder("9 · Pasif ürün", lak_aktif=False)
gonder("10a· Tekrar gönderim — ilk", istek="ayni-istek")
gonder("10b· Tekrar gönderim — AYNI istek ikinci kez", istek="ayni-istek", sifirla=False)
