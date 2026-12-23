"""🏠 EVVEL YENİ · KİRALAR (2026-10-16).

Sahip: "Sistemden kiraları al; şube eklendiğinde kira ekleme alanı da kur; ödemelerde sadece kira seçilince
otomatik gelsin; ay ay ödenen kiraların listesi yıllıkta ay ay tutulsun — takvim mantığı!" ·
"Kira artış periyotları takvimde ayı farklı renk olsun."

  · ey_sube_kira: şube × "hangi aydan geçerli" × aylık tutar (artış = yeni satır; eski aylar bozulmaz).
  · ey_sube.kira_artis_ayi (1–12) · ey_sube.kira_odeme_gunu (1–31).
  · İlk tanım eski sistemin sabit giderlerinden (kategori Kira, AKTİF satır) — yalnız boş şubelere.
  · Ödenen: Evvel Yeni ödeme formu (konu=kira, ait_ay) + eski sistemde ödenmiş kira planları (Ekim öncesi).
"""

from datetime import date

from evvel_yeni_cekirdek import TrTutar   # para alanı: Türkçe tutar kuralı (TEK yer)
from typing import Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from evvel_yeni_vt import db, savepoint
from evvel_yeni_kasa_api import kasa_hazirla as _hazirla
from evvel_yeni_cekirdek import aktor as _aktor, bugun as _bugun, kurus as _kurus, tl_sayi as _tl_sayi
from evvel_yeni_cekirdek import takvim_durumu
from evvel_yeni_kopru import gecis_odenen

router = APIRouter(prefix="/api/evvel-yeni/kira", tags=["evvel-yeni-kira"])
_HAZIR = False


def kira_hazirla(cur) -> None:
    global _HAZIR
    if _HAZIR:
        return
    from evvel_yeni_tanim_api import tanim_hazirla
    tanim_hazirla(cur)
    cur.execute("""CREATE TABLE IF NOT EXISTS ey_sube_kira (
        sube_id TEXT NOT NULL, gecerli_ay TEXT NOT NULL, tutar BIGINT NOT NULL,
        degistiren TEXT, zaman TIMESTAMPTZ NOT NULL DEFAULT NOW(), PRIMARY KEY (sube_id, gecerli_ay))""")
    # kira kolonları (kira_artis_ayi / kira_odeme_gunu / kira_yok) Tanımlar'da tanımlı — tek şema sahibi (Dalga 3)
    try:
        _eski_kira_kopyala(cur)
    except Exception:  # noqa: BLE001
        pass
    _HAZIR = True


def _eski_kira_kopyala(cur) -> int:
    """Eski sabit_giderler kira satırını kirası TANIMSIZ şubeye bir kez kopyalar (var olana dokunmaz). Hata yükseltir (çağıran yutar / raporlar).
    🟡 E2E E3 (28 Eki): yalnız ilk okumada çalışıyordu — son aktarım da açıkça çağırır, eski tablo kalkmadan önce."""
    from evvel_yeni_tanim_api import tanim_guncelle, tanim_listesi
    kira_yok = {str(s["id"]) for s in tanim_listesi(cur, "ey_sube", ("kira_yok",)) if s.get("kira_yok")}
    n = 0
    with savepoint(cur, "sp_ey_kira_es"):
        cur.execute("""SELECT sube_id::text AS sid, tutar, odeme_gunu, baslangic_tarihi FROM sabit_giderler
                        WHERE aktif AND sube_id IS NOT NULL AND (kategori ILIKE '%%kira%%' OR gider_adi ILIKE '%%kira%%')""")
        for r in cur.fetchall() or []:
            r = dict(r)
            if r["sid"] in kira_yok:   # Fable L6: sahip "kira yok" dediyse eski satır kopyalanmaz
                continue
            cur.execute("SELECT 1 FROM ey_sube_kira WHERE sube_id=%s", (r["sid"],))
            if cur.fetchone():
                continue
            ay = (r["baslangic_tarihi"] or date(2026, 1, 1)).strftime("%Y-%m")
            cur.execute("INSERT INTO ey_sube_kira (sube_id, gecerli_ay, tutar, degistiren) VALUES (%s,%s,%s,'eski sistem kopyası') ON CONFLICT DO NOTHING",
                        (r["sid"], ay, _kurus(r["tutar"])))
            n += 1
            if r["odeme_gunu"] is not None:   # Tanımlar'ın kapısı (F#31 — ham UPDATE değil)
                tanim_guncelle(cur, "ey_sube", r["sid"], bos_ise={"kira_odeme_gunu": r["odeme_gunu"]})
    return n


def kira_tutari(cur, sube_id: str, ay: str) -> Optional[int]:
    """O ay geçerli aylık kira (kuruş) — o aya kadar girilmiş EN SON tanım."""
    kira_hazirla(cur)
    cur.execute("SELECT tutar FROM ey_sube_kira WHERE sube_id=%s AND gecerli_ay <= %s ORDER BY gecerli_ay DESC LIMIT 1", (sube_id, ay[:7]))
    r = cur.fetchone()
    return int(dict(r)["tutar"]) if r else None


def kira_tanimlari(cur) -> dict:
    """{sube_id: {"kira": tl (bugün geçerli), "artis_ayi", "odeme_gunu", "gecmis": [...]}} — Tanımlar listesi için."""
    kira_hazirla(cur)
    ay = _bugun().strftime("%Y-%m")
    from evvel_yeni_tanim_api import tanim_listesi   # şube kira kolonları Tanımlar'ın (F#31)
    out = {r["id"]: {"artis_ayi": r["kira_artis_ayi"], "odeme_gunu": r["kira_odeme_gunu"], "kira": None, "gecmis": [],
                     "kira_yok": bool(r["kira_yok"])}
           for r in tanim_listesi(cur, "ey_sube", ("kira_artis_ayi", "kira_odeme_gunu", "kira_yok"))}
    cur.execute("SELECT sube_id, gecerli_ay, tutar FROM ey_sube_kira ORDER BY gecerli_ay")
    for r in cur.fetchall() or []:
        r = dict(r)
        o = out.setdefault(r["sube_id"], {"artis_ayi": None, "odeme_gunu": None, "kira": None, "gecmis": [], "kira_yok": False})
        o["gecmis"].append({"ay": r["gecerli_ay"], "tutar": _tl_sayi(int(r["tutar"]))})
        if r["gecerli_ay"] <= ay:
            o["kira"] = _tl_sayi(int(r["tutar"]))
    return out


def kira_yaz(cur, sube_id: str, kim: str, tutar=None, gecerli_ay=None, artis_ayi=None, odeme_gunu=None, kira_yok=None) -> None:
    kira_hazirla(cur)
    if kira_yok is not None:
        from evvel_yeni_tanim_api import tanim_guncelle
        tanim_guncelle(cur, "ey_sube", sube_id, {"kira_yok": bool(kira_yok)})
    for g, ad in ((artis_ayi, "Artış ayı 1–12"), (odeme_gunu, "Kira ödeme günü 1–31")):
        if g is not None and not 1 <= int(g) <= (12 if ad.startswith("Artış") else 31):
            raise HTTPException(400, f"{ad} olmalı")
    if tutar is not None and _kurus(tutar) < 0:
        raise HTTPException(400, "Kira eksi olamaz")   # E2E #8: −100 ₺ şube giderine eksi yazılıyordu
    if tutar is not None:
        ay = (gecerli_ay or _bugun().strftime("%Y-%m"))[:7]
        try:
            date.fromisoformat(ay + "-01")
        except ValueError:
            raise HTTPException(400, "Kira hangi aydan geçerli: YYYY-AA")
        if not gecerli_ay and kira_tutari(cur, sube_id, ay) == _kurus(tutar):
            tutar = None   # adım 155 (Codex L6): Tanımlar'da başka alan (POS ücreti) düzeltilince aynı kira yeniden sürüm açmasın
    if tutar is not None:
        cur.execute("""INSERT INTO ey_sube_kira (sube_id, gecerli_ay, tutar, degistiren) VALUES (%s,%s,%s,%s)
                       ON CONFLICT (sube_id, gecerli_ay) DO UPDATE SET tutar=EXCLUDED.tutar, degistiren=EXCLUDED.degistiren, zaman=NOW()""",
                    (sube_id, ay, _kurus(tutar), kim))
    if artis_ayi is not None or odeme_gunu is not None:
        from evvel_yeni_tanim_api import tanim_guncelle
        tanim_guncelle(cur, "ey_sube", sube_id, {k: v for k, v in (("kira_artis_ayi", artis_ayi), ("kira_odeme_gunu", odeme_gunu)) if v is not None})


def _eski_odenenler(cur, arsivden: bool = True) -> dict:
    """Eski sistemde ödenmiş kiralar: {(sube_id, 'YYYY-MM'): kuruş}. Plan + elden (çift sayım elenir). 1 Kasım son aktarımından sonra arşivden."""
    if arsivden:
        ar = __import__("evvel_yeni_cekirdek").arsiv_cift_oku(cur, "kira", "eski_odenen")
        if ar is not None:
            return ar
    out = {}
    try:
        with savepoint(cur, "sp_ey_kira_eski"):
            cur.execute("""
                SELECT sg.sube_id::text AS sid, TO_CHAR(COALESCE(op.referans_ay, op.tarih), 'YYYY-MM') AS ay,
                       SUM(COALESCE(op.odenen_tutar, op.odenecek_tutar)) AS t
                  FROM odeme_plani op JOIN sabit_giderler sg ON sg.id = op.kaynak_id
                 WHERE op.durum='odendi' AND op.kaynak_tablo='sabit_giderler'
                   AND (sg.kategori ILIKE '%%kira%%' OR sg.gider_adi ILIKE '%%kira%%') AND sg.sube_id IS NOT NULL
                 GROUP BY 1, 2
                UNION ALL
                SELECT sg.sube_id::text, TO_CHAR(kh.tarih, 'YYYY-MM'), SUM(ABS(kh.tutar))
                  FROM kasa_hareketleri kh JOIN sabit_giderler sg ON sg.id = kh.kaynak_id
                 WHERE kh.islem_turu='SABIT_GIDER' AND kh.kasa_etkisi = true AND kh.durum='aktif' AND kh.kaynak_tablo='sabit_giderler'
                   AND (sg.kategori ILIKE '%%kira%%' OR sg.gider_adi ILIKE '%%kira%%') AND sg.sube_id IS NOT NULL
                   AND NOT EXISTS (SELECT 1 FROM odeme_plani op2 WHERE op2.kaynak_tablo='sabit_giderler' AND op2.kaynak_id=kh.kaynak_id
                                     AND op2.durum='odendi' AND op2.referans_ay = DATE_TRUNC('month', kh.tarih))
                 GROUP BY 1, 2""")
            for r in cur.fetchall() or []:
                r = dict(r)
                k = (r["sid"], r["ay"])
                out[k] = out.get(k, 0) + _kurus(r["t"] or 0)
    except Exception:  # noqa: BLE001
        if not arsivden:   # son aktarım: hata YUTULMAZ (boş arşiv yazılmasın)
            raise
    return out


@router.get("/tutar")
def kira_tutar(sube_id: str, ay: str):
    """Ödeme formu: kira + şube + ait ay seçilince o ayın kirası ve ne kadarı ödendi."""
    _hazirla()
    with db() as (conn, cur):
        t = kira_tutari(cur, sube_id, ay)
        from evvel_yeni_odeme_api import konu_odemeleri   # Ödeme'nin tek okuyucusu — takvimle AYNI 'ay' kuralı (önce ait_ay'sız ödeme burada sayılmıyordu)
        od = konu_odemeleri(cur, "kira")
        eski = _eski_odenenler(cur).get((sube_id, ay[:7]), 0)
    yeni = sum(x["toplam"] for x in od if x["sube_id"] == sube_id and x["ay"] == ay[:7])
    odenen, iki_yerde = gecis_odenen(yeni, eski)   # C-T1-08: toplanmaz — Kart/Kredi ile aynı kural
    return {"sube_id": sube_id, "ay": ay[:7], "kira": _tl_sayi(t) if t is not None else None, "odenen": _tl_sayi(odenen), "iki_yerde": iki_yerde,
            "kalan": _tl_sayi(max(0, t - odenen)) if t is not None else None, "tanimli": t is not None}


@router.get("/takvim")
def kira_takvimi(yil: Optional[int] = None):
    """Şube × 12 ay: beklenen kira, ödenen, durum; artış ayı ve gerçekleşen artış işaretli."""
    _hazirla()
    bugun = _bugun()
    yil = yil or bugun.year
    with db() as (conn, cur):
        out = kira_aylari(cur, yil, bugun)
    return {"yil": yil, "bugun": bugun.isoformat(), "subeler": out}


def kira_aylari(cur, yil: int, bugun: date) -> list:
    """Şube × 12 ay kira durumu (takvim ekranı + Kasa'nın 'yaklaşan ödemeler' kutusu aynı hesabı kullanır)."""
    kira_hazirla(cur)
    from evvel_yeni_tanim_api import subeler as _ey_subeler
    tan = kira_tanimlari(cur)
    # 23 Ara: kapanan şube takvimden düşünce ödenmemiş kirası da kayboluyordu → kirası tanımlı kapalı şube de gelir
    # (sahip 23 Ara, Alsancak): kapalı şubenin kirası BİTİRİLDİYSE (bugün geçerli kira 0) takvimden ve uyarılardan tamamen çıkar — gider etkilenmez
    subeler = [s for s in _ey_subeler(cur, hepsi=True) if s.get("aktif", True) or (tan.get(s["id"]) or {}).get("kira")]
    from evvel_yeni_odeme_api import konu_odemeleri   # Ödeme'nin tek okuyucusu (Kaçırılan #1)
    eski = _eski_odenenler(cur)
    bas_ay = __import__("evvel_yeni_cekirdek").borc_baslangici(cur)   # sahip: "geçmiş aylar ödenmişti" — Evvel Yeni öncesi 'gecikti' DENMEZ
    yeni = {}
    for x in konu_odemeleri(cur, "kira"):
        if not x["sube_id"]:
            continue
        yeni.setdefault((x["sube_id"], x["ay"]), []).append({"id": x["id"], "tarih": x["tarih"], "tutar": _tl_sayi(x["toplam"]),
                                                             "kr": x["toplam"], "aciklama": x["aciklama"]})
    out = []
    for s in subeler:
        sid = s["id"]
        t = tan.get(sid) or {"gecmis": [], "artis_ayi": None, "odeme_gunu": None, "kira": None, "kira_yok": False}
        aylar = []
        onceki = next((g["tutar"] for g in reversed(t["gecmis"]) if g["ay"] < f"{yil}-01"), None)   # Ocak'taki artış da görünsün
        for m in range(1, 13):
            ay = f"{yil}-{m:02d}"
            gec = [g for g in t["gecmis"] if g["ay"] <= ay]
            bek = gec[-1]["tutar"] if gec else None
            yn = yeni.get((sid, ay), [])
            od_k, iki_yerde = gecis_odenen(sum(x["kr"] for x in yn), eski.get((sid, ay), 0))   # C-T1-08: toplanmaz
            od = _tl_sayi(od_k)
            vade = __import__("evvel_yeni_cekirdek").ay_gunu(yil, m, t["odeme_gunu"] or 1)   # T1-10: 28'e değil AY SONUNA kırpılır
            if t.get("kira_yok"):
                bek, durum = None, "mulk"
            elif bek == 0:   # kira bu aydan önce bitmiş (0 yazılmış)
                durum = "yok" if od == 0 else "odendi"
            elif bek is None:
                durum = "tanimsiz" if od == 0 else "odendi"
            else:   # TEK kural (çekirdek takvim_durumu — C-T1-11); TL biriminde tolerans 1
                durum = takvim_durumu(bek, od, vade, bugun, once=ay < bas_ay, tolerans=1)
            aylar.append({"ay": ay, "beklenen": bek, "odenen": od, "kalan": round(max(0, (bek or 0) - od), 2), "durum": durum, "iki_yerde": iki_yerde,
                          "artis_ayi": t["artis_ayi"] == m, "artis": bool(onceki is not None and bek is not None and bek != onceki),
                          "onceki_tutar": onceki if (onceki is not None and bek is not None and bek != onceki) else None,
                          "yeni_kayitlar": yn, "eski_sistem": _tl_sayi(eski.get((sid, ay), 0)), "vade": vade.isoformat()})
            onceki = bek if bek is not None else onceki
        out.append({"sube_id": sid, "ad": s["ad"], "kapali": not s.get("aktif", True), "kira": t["kira"], "artis_ayi": t["artis_ayi"], "odeme_gunu": t["odeme_gunu"],
                    "kira_yok": bool(t.get("kira_yok")),
                    "aylar": aylar, "yil_beklenen": round(sum(a["beklenen"] or 0 for a in aylar), 2),
                    "yil_odenen": round(sum(a["odenen"] for a in aylar), 2)})
    return out


class KiraBody(BaseModel):
    tutar: Optional[TrTutar] = None
    gecerli_ay: Optional[str] = None
    artis_ayi: Optional[int] = None
    odeme_gunu: Optional[int] = None


@router.post("/{sube_id}")
def kira_tanimla(sube_id: str, body: KiraBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    _hazirla()
    with db() as (conn, cur):
        kira_hazirla(cur)
        if not __import__("evvel_yeni_tanim_api").tanim_oku(cur, "ey_sube", sube_id, ("ad",)):
            raise HTTPException(404, "Şube bulunamadı")
        kira_yaz(cur, sube_id, _aktor(cur, x_evvel_oturum), body.tutar, body.gecerli_ay, body.artis_ayi, body.odeme_gunu)
    return {"ok": True, "mesaj": "Kira kaydedildi"}



def kira_tahakkuk(cur, ay: str) -> dict:
    """GİDER için: {sube_id: kuruş | None (tanımsız) | 'yok' (mülk bizim)} — o ayın tanımlı kirası."""
    kira_hazirla(cur)
    from evvel_yeni_tanim_api import tanim_listesi
    out = {}
    for r in tanim_listesi(cur, "ey_sube", ("kira_yok",)):
        out[r["id"]] = "yok" if r["kira_yok"] else kira_tutari(cur, r["id"], ay)
    return out


_AY_AD = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık")


def _bekleyen(cur, baglam: dict) -> list:
    """Bekleyen işler › Ödemeler (B86): son günü geçmiş, kalanı olan ŞUBE kirası — şube başına TEK satır, son 12 ay
    (yıl sınırını aşar; 3 aydan eski borç listeden düşüyordu). Ödeme girilince takvim_durumu değişir, satır kendiliğinden düşer (Gördüm / kalıcı kayıt yok)."""
    from evvel_yeni_cekirdek import ay_kaydir
    bugun = _bugun()
    son3 = {ay_kaydir(bugun.strftime("%Y-%m"), -i) for i in range(12)}
    subeler = {}
    with savepoint(cur, "sp_ey_kira_bekleyen"):   # okuma hatası ortak işlemi bozmasın
        for yil in sorted({int(a[:4]) for a in son3}):
            for s in kira_aylari(cur, yil, bugun):
                subeler.setdefault(s["sube_id"], {"ad": s["ad"], "kapali": s["kapali"], "gec": []})["gec"] += [
                    a for a in s["aylar"] if a["ay"] in son3 and a["durum"] == "gecikti" and a["kalan"] > 0]
    out = []
    for sid, s in subeler.items():
        if not s["gec"]:
            continue
        g = sorted(s["gec"], key=lambda a: a["ay"])
        top = sum(a["kalan"] for a in g)
        aylar = ", ".join(_AY_AD[int(a["ay"][5:7]) - 1] for a in g)
        v = g[0]["vade"]
        out.append({"tur": "sube_kira_gecikti", "genel": True, "grup": "odeme", "id": f"sube_kira:{sid}", "tarih": v, "gecikti": True,   # rozet 🔴 (genelge: vadesi geçti)
                    "etiket": "🏠 Şube kirası ödenmedi", "ad": s["ad"],
                    "alt": f"{aylar} · {f'{top:,.0f}'.replace(',', '.')} ₺ kalan · son gün {v[8:10]}.{v[5:7]}"
                           + (" · şube kapalı: kira bittiyse Kira takviminden bitir, uyarı da kalkar" if s["kapali"] else ""),
                    "sayfa": "kira_takvimi", "dugme": "Kira takvimi"})
    return out


from evvel_yeni_cekirdek import bekleyen_is_kaydet  # noqa: E402
bekleyen_is_kaydet("kira_sube", _bekleyen)


# ✂️ 1 KASIM SON AKTARIM (manifest 'kesim') — eski "Öde" ekranında ödenmişler BİR KEZ arşive; sonra takvim eski tabloyu okumaz.
def kesim_dondur(cur, yazan: str, ay: str) -> dict:
    if not __import__("evvel_yeni_cekirdek").tablo_var(cur, "odeme_plani"):   # eski okuyucu hatayı yutup {} döner — boş arşiv yazılmasın
        raise RuntimeError("eski odeme_plani okunamıyor — arşiv yazılmadı")
    n = __import__("evvel_yeni_cekirdek").arsiv_cift_yaz(cur, "kira", "eski_odenen", _eski_odenenler(cur, arsivden=False), yazan)
    kira_hazirla(cur)
    kopya = _eski_kira_kopyala(cur) if __import__("evvel_yeni_cekirdek").tablo_var(cur, "sabit_giderler") else 0   # 🟡 E3: eski tablo kalkmadan
    aktif = {s["id"]: s["ad"] for s in __import__("evvel_yeni_tanim_api").subeler(cur)}   # yalnız aktif şube (pasif gürültü yapmasın)
    tanimsiz = [aktif[sid] for sid, x in kira_tanimlari(cur).items() if sid in aktif and x.get("kira") is None and not x.get("kira_yok")]
    uyari = [] if n else ["0 satır — eski ödenen bulunamadı, kontrol et"]   # Fable: HTTP 200 ≠ yazıldı
    if tanimsiz:
        uyari.append(f"kirası tanımsız şube: {', '.join(tanimsiz)} — Tanımlar › Şubeler'den kira gir ya da 'kira yok' işaretle")
    return {"sube_ay": n, "kira_tanimi_kopyalanan": kopya, "uyari": " · ".join(uyari) or None}
