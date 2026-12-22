"""📋 EVVEL YENİ · DÜZENLİ DEPO SAYIMI (adım 184 · sahip 22 Ara "her ay sonunda sayım güncellemesi sistematik yapılmalı" + "sürekli kontrol
edilmesi iyi olacak" · Fable + Codex tasarım görüşü).
  · AY SONU   : ayın SON günü, şube açıldıktan sonra her şubenin DEPOSUNDA tam sayım (telefonda) kendiliğinden istenir.
  · HAFTALIK  : salı, 10 ürün (panelde) — farkı çıkanlar · değerli · eksi · uzun süredir sayılmayan · 1 RASTGELE. Ayın son 7 günü atlanır.
  · İKİNCİ SAYIM: otomatik sayımda farkı BUYUK_FARK_TL'yi geçen ürünler, BAŞKA biri tarafından yeniden saydırılır (merkez ikisini yan yana görür).
Yeni sayım ekranı / tablosu YOK: görev = panelin 'urun_sayim' satırı (govde.oto), kayıt = Depo sayim_yaz(onay_bekle) → merkez onayı olmadan
stok DEĞİŞMEZ. Otomatik istek kapanışı ve kasa işlemlerini HİÇ, stok işlemlerini yalnız sayım SÜRERKEN durdurur;
sayılmazsa kapanışta 'yapilmadi' (ay sonu sayımı Bekleyen işler'e düşer, diğerleri Depo › Nerede? şeridinde görünür). Bar burada YOK (kapanış sayıyor).
"""
import json
import logging
import secrets
import uuid
from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter

from database import db, savepoint
from evvel_yeni_cekirdek import bekleyen_is_kaydet, deneme_mi, is_gunu, json_ac, simdi_tr, tablo_var

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/evvel-yeni/sayimplan", tags=["evvel-yeni-sayimplan"])

AY_SONU_BAS = date(2026, 12, 31)
HAFTALIK_BAS = date(2027, 1, 5)
HAFTALIK_GUN = 1            # salı (pazartesi = 0)
HAFTALIK_ADET = 10
SON_SAAT = 16               # bu saatten sonra yeni otomatik istek açılmaz (kapanışa sıkışmasın)
HATIRLATMA_GUN = 3
BUYUK_FARK_TL = 1000
IKINCI_GUN = 2              # ikinci sayım ilk sayımdan en çok bu kadar gün sonraya kadar istenir
IKINCI_ADET = 12


def ay_sonu(g: date) -> date:
    return (g.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def ay_oid(gun: date, sid: str) -> str:
    return f"us-ay-{gun:%Y-%m}-{sid}"


def haftalik_mi(g: date) -> bool:
    return g >= HAFTALIK_BAS and g.weekday() == HAFTALIK_GUN and (ay_sonu(g) - g).days >= 7


def _subeler(cur) -> list:
    from evvel_yeni_tanim_api import subeler
    return [s for s in subeler(cur) if s.get("aktif", True)]


def _fiyat(cur, idler, gun: Optional[date] = None) -> dict:
    from evvel_yeni_panel_api import _fiyatlar_guvenli
    return _fiyatlar_guvenli(cur, idler, gun)


def haftalik_sec(cur, sid: str, bugun: date, urunler: list) -> list:
    """Haftalık 10 ürün: 3 en büyük ₺ fark (35 gün) · 2 eksi stok · 2 en değerli · 2 en uzun süredir sayılmayan · 1 RASTGELE; boş kalan yer
    değer sırasıyla dolar. Son iki sayımı da tutan ürün 28 gün dinlenir (rastgele hariç — liste tahmin edilemesin)."""
    from evvel_yeni_depo_api import _bakiyeler
    konum = f"depo:{sid}"
    by = {str(u["id"]): u for u in urunler}
    stok = {u: a for (u, k), a in _bakiyeler(cur, yeni=True).items() if k == konum and str(u) in by}
    f = _fiyat(cur, list(by), bugun)
    cur.execute("""SELECT is_gunu, satirlar FROM ey_stok_sayim WHERE konum=%s AND yeni AND durum='onaylandi'
                     AND COALESCE(tur,'sayim') IN ('sayim','acilis') ORDER BY is_gunu DESC, zaman DESC LIMIT 60""", (konum,))
    gecmis = {}
    for r in cur.fetchall() or []:
        r = dict(r)
        for x in json_ac(r["satirlar"], []) or []:
            gecmis.setdefault(str(x.get("urun_id")), []).append((r["is_gunu"], int(x.get("fark") or 0)))
    dinlenen = {u for u, v in gecmis.items() if len(v) >= 2 and not v[0][1] and not v[1][1] and (bugun - v[0][0]).days < 28}
    deger = {u: max(0, int(stok.get(u) or 0)) * int(f.get(u) or 0) for u in by}
    farkli = {u: max((abs(d) * int(f.get(u) or 1) for g, d in v if (bugun - g).days <= 35), default=0) for u, v in gecmis.items() if u in by}
    secilen = []

    def al(sirali, n):
        for u in sirali:
            if n <= 0 or len(secilen) >= HAFTALIK_ADET:
                return
            if u not in secilen:
                secilen.append(u)
                n -= 1
    uygun = [u for u in by if u not in dinlenen]
    canli = [u for u in uygun if stok.get(u) or u in gecmis]   # hiç uğramamış ürünü sormak boşa iş
    al(sorted((u for u in farkli if farkli[u] and u in uygun), key=lambda u: -farkli[u]), 3)
    al(sorted((u for u in by if (stok.get(u) or 0) < 0), key=lambda u: stok[u]), 2)
    al(sorted(canli, key=lambda u: -deger[u]), 2)
    al(sorted(canli, key=lambda u: (gecmis[u][0][0] if u in gecmis else date.min, -deger[u])), 2)
    kalan = [u for u in by if u not in secilen and (stok.get(u) or u in gecmis)]
    if kalan and len(secilen) < HAFTALIK_ADET:
        secilen.append(secrets.choice(kalan))
    al(sorted(canli, key=lambda u: -deger[u]), HAFTALIK_ADET)
    secrets.SystemRandom().shuffle(secilen)   # sıra da ipucu vermesin
    return [by[u] for u in secilen]


def _bekleyen_sayim(cur, konum: str) -> bool:
    cur.execute("SELECT 1 FROM ey_stok_sayim WHERE konum=%s AND durum='bekliyor' LIMIT 1", (konum,))
    return cur.fetchone() is not None


def _ikinci_adaylar(cur, sid: str, bugun: date) -> Optional[dict]:
    """Merkez onayı bekleyen OTOMATİK sayımda farkı büyük, henüz ikinci kez sayılmamış ürünler → {sayim_id, haric, urunler}."""
    cur.execute("SELECT * FROM ey_stok_sayim WHERE konum=%s AND durum='bekliyor' AND is_gunu >= %s LIMIT 1", (f"depo:{sid}", bugun - timedelta(days=IKINCI_GUN)))
    s = cur.fetchone()
    if not s:
        return None
    s = dict(s)
    cur.execute("""SELECT personel_id FROM ey_panel_onay WHERE sube_id=%s AND tur='urun_sayim' AND durum='onaylandi'
                     AND sonuc->>'sayim_id' = %s AND govde ? 'oto' LIMIT 1""", (sid, s["id"]))
    r = cur.fetchone()
    cur.execute("SELECT 1 FROM ey_panel_onay WHERE govde->>'tekrar_sid' = %s AND durum='iptal' LIMIT 1", (s["id"],))
    if cur.fetchone():   # merkez ikinci kontrolü iptal etti → yeniden açma
        return None
    satir = [x for x in json_ac(s["satirlar"], []) or [] if x.get("fark") and x.get("ikinci") is None]
    if not r or not satir:
        return None
    f = _fiyat(cur, [x["urun_id"] for x in satir], s["is_gunu"])
    buyuk = sorted(((abs(int(x["fark"])) * int(f.get(str(x["urun_id"])) or 0), str(x["urun_id"])) for x in satir), reverse=True)
    ids = [u for t, u in buyuk if t >= BUYUK_FARK_TL * 100][:IKINCI_ADET]
    return {"sayim_id": s["id"], "haric": dict(r)["personel_id"], "ids": ids} if ids else None


def planla(cur, bugun: date, saat: int) -> dict:
    """Bugün açılması gereken otomatik istekleri açar (idempotent: kimlik dönem + şube). Şube AÇILMAMIŞSA ya da kapandıysa dokunmaz."""
    from evvel_yeni_olay import panel_olaylari
    from evvel_yeni_panel_api import _gun_kapali, _urun_sayim_satir, oto_sayim_ac, sayim_urunleri
    acilan, atlanan, hatalar = [], {}, []
    if saat >= SON_SAAT:
        return {"acilan": [], "atlanan": {}}
    for s in _subeler(cur):
        sid = str(s["id"])
        try:
            with savepoint(cur, "sp_sayimplan"):
                if deneme_mi(cur, bugun, sid) or _gun_kapali(cur, sid, bugun) or not panel_olaylari(cur, sube_id=sid, bas=bugun, son=bugun, turler={"acilis"}):
                    continue
                cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"ey_panel_onay:{sid}:urun_sayim",))
                if _urun_sayim_satir(cur, sid):
                    atlanan[sid] = "açık sayım isteği var"
                    continue
                konum = f"depo:{sid}"
                ik = _ikinci_adaylar(cur, sid, bugun)
                if ik:
                    ur = {str(u["id"]): u for u in sayim_urunleri(cur, konum)}
                    liste = [ur[u] for u in ik["ids"] if u in ur]
                    if liste and oto_sayim_ac(cur, sid=sid, konum=konum, kapsam="kirmizi", urunler=liste, gun=bugun, oto="ikinci",
                                              oid=f"us-ik-{uuid.uuid5(uuid.NAMESPACE_URL, ik['sayim_id'] + bugun.isoformat()).hex[:16]}",
                                              not_="İkinci kontrol — ilk sayımı yapan DEĞİL, başka biri saysın", ek={"tekrar_sid": ik["sayim_id"], "haric_id": ik["haric"]}):
                        acilan.append(f"{sid}:ikinci")
                        continue
                tur = "ay" if bugun >= AY_SONU_BAS and bugun == ay_sonu(bugun) else "hafta" if haftalik_mi(bugun) else None
                if not tur:
                    continue
                oid = ay_oid(bugun, sid) if tur == "ay" else f"us-hf-{bugun.isoformat()}-{sid}"
                cur.execute("SELECT 1 FROM ey_panel_onay WHERE id=%s", (oid,))
                if cur.fetchone():
                    continue
                if _bekleyen_sayim(cur, konum):   # Fable + Codex: istek açılırsa personel sayar, BİTİR'de 409 yer
                    atlanan[sid] = "merkez onayı bekleyen sayım var"
                    continue
                urunler = sayim_urunleri(cur, konum)
                if tur == "hafta":
                    urunler = haftalik_sec(cur, sid, bugun, urunler)
                if urunler and oto_sayim_ac(cur, sid=sid, konum=konum, kapsam="tam" if tur == "ay" else "kirmizi", urunler=urunler, gun=bugun, oto=tur, oid=oid,
                                            not_=("Ay sonu sayımı" if tur == "ay" else "Haftalık kontrol") + " — önce gelen sevkleri teslim al, sonra say"):
                    acilan.append(f"{sid}:{tur}")
        except Exception as e:  # noqa: BLE001 — bir şube diğerini durdurmasın; 10 dk sonra yeniden denenir
            log.warning("sayım planı %s: %s", sid, str(e)[:200], exc_info=True)
            hatalar.append(f"{sid}: {str(e)[:120]}")
    return {"acilan": acilan, "atlanan": atlanan, **({"hatalar": hatalar} if hatalar else {})}


def _hazirla() -> None:
    from evvel_yeni_depo_api import depo_hazirla
    from evvel_yeni_panel_api import _onay_hazirla
    from evvel_yeni_toptanci_api import toptanci_hazirla
    _onay_hazirla()
    with db() as (_c, cur):
        depo_hazirla(cur)
        toptanci_hazirla(cur)


def gorev() -> dict:
    """ARKA PLAN (manifest 'sayim_plani', 10 dk): bkz. planla."""
    _hazirla()
    with db() as (_c, cur):
        s = simdi_tr()
        b = is_gunu()
        return planla(cur, b, s.hour if s.date() == b else 24)


def ay_sonu_durumu(cur, ay: str) -> dict:
    """PUBLIC (Şube kazancı): {şube: 'onaylandi' | 'bekliyor' | None} — ayın son 2 gününde yapılmış TAM depo sayımı."""
    if not tablo_var(cur, "ey_stok_sayim"):
        return {}
    son = ay_sonu(date.fromisoformat(ay + "-01"))
    cur.execute("""SELECT konum, durum FROM ey_stok_sayim WHERE yeni AND konum LIKE 'depo:%%' AND is_gunu BETWEEN %s AND %s
                     AND durum IN ('onaylandi','bekliyor') AND COALESCE(tur,'sayim') IN ('sayim','acilis')
                     AND NOT (satirlar @> '[{"kismi": true}]'::jsonb)""", (son - timedelta(days=1), son))
    out = {}
    for r in cur.fetchall() or []:
        r = dict(r)
        k = r["konum"].split(":", 1)[1]
        out[k] = "onaylandi" if "onaylandi" in (r["durum"], out.get(k)) else "bekliyor"
    return out


def panel_haberi(cur, sube_id: str, bugun: Optional[date] = None) -> Optional[str]:
    """PUBLIC (Panel /durum): ay sonu sayımından önceki günlerde kısa haber."""
    b = bugun or is_gunu()
    son = ay_sonu(b)
    if son < AY_SONU_BAS or not 0 < (son - b).days <= HATIRLATMA_GUN:
        return None
    return f"📋 {son:%d.%m} sabahı deponun tamamı sayılacak — o güne kadar gelen sevkleri teslim alın, açtığınız ürünleri 'Ürün Aç'tan girin"


def _isler(cur, baglam: dict) -> list:
    """Bekleyen işler: onay bekleyen sayım · ay sonu hatırlatması · yapılmamış ay sonu sayımı."""
    if not tablo_var(cur, "ey_stok_sayim", "ey_panel_onay"):
        return []
    b, out = is_gunu(), []
    ad = {str(s["id"]): s["ad"] for s in _subeler(cur)}
    cur.execute("SELECT id, konum, is_gunu, satirlar FROM ey_stok_sayim WHERE durum='bekliyor' AND yeni ORDER BY is_gunu")
    bek = [dict(x) for x in cur.fetchall() or []]
    for r in bek:
        fk = [x for x in json_ac(r["satirlar"], []) or [] if x.get("fark")]
        f = _fiyat(cur, [x["urun_id"] for x in fk], r["is_gunu"])
        net = sum(int(x["fark"]) * int(f.get(str(x["urun_id"])) or 0) for x in fk) / 100
        yer, _, sid = r["konum"].partition(":")
        out.append({"genel": True, "grup": "tedarik", "tur": "sayim_onay", "id": f"so-{r['id']}", "tarih": r["is_gunu"].isoformat(), "etiket": "📋 Sayım onay bekliyor",
                    "ad": f"{ad.get(sid, sid)} · {'bar' if yer == 'bar' else 'depo'}", "alt": f"{len(fk)} üründe fark · net {net:+,.0f} ₺".replace(",", "."), "sayfa": "depo_nerede", "dugme": "İncele"})
    son = ay_sonu(b)
    if son >= AY_SONU_BAS and 0 < (son - b).days <= HATIRLATMA_GUN:
        out.append({"genel": True, "grup": "tedarik", "tur": "sayim_hatirlat", "id": f"sh-{son:%Y-%m}", "tarih": b.isoformat(), "etiket": "📋 Ay sonu sayımı yaklaşıyor",
                    "ad": f"{son:%d.%m} sabahı bütün depolar", "alt": "önce yoldaki sevkler kabul edilsin" + (f" · {len(bek)} bekleyen sayımı onayla / reddet (yoksa istek açılamaz)" if bek else ""),
                    "sayfa": "depo_yolda", "dugme": "Yoldakiler"})
    vade = b if b == son else b.replace(day=1) - timedelta(days=1)
    if vade >= AY_SONU_BAS and (b - vade).days <= 10 and (b > vade or simdi_tr().hour >= SON_SAAT):
        d = ay_sonu_durumu(cur, f"{vade:%Y-%m}")
        cur.execute("""SELECT konum FROM ey_stok_sayim WHERE yeni AND konum LIKE 'depo:%%' AND is_gunu > %s AND durum IN ('onaylandi','bekliyor')
                         AND COALESCE(tur,'sayim') IN ('sayim','acilis') AND NOT (satirlar @> '[{"kismi": true}]'::jsonb)""", (vade,))
        gec = {dict(x)["konum"].split(":", 1)[1] for x in cur.fetchall() or []}
        cur.execute("SELECT DISTINCT sube_id FROM ey_panel_onay WHERE tur='urun_sayim' AND durum IN ('bekliyor','hata','isleniyor') AND son > NOW()")
        suren = {str(dict(x)["sube_id"]) for x in cur.fetchall() or []}   # sayım isteği hâlâ açıksa "yapılmadı" deme
        for sid, a in ad.items():
            if d.get(sid) or sid in gec or sid in suren or deneme_mi(cur, vade, sid):
                continue
            out.append({"genel": True, "grup": "tedarik", "tur": "sayim_yapilmadi", "id": f"sy-{vade:%Y-%m}-{sid}", "tarih": vade.isoformat(), "etiket": "📋 Ay sonu sayımı yapılmadı",
                        "ad": a, "alt": "Depo › Nerede?'den 'Bütün ürünleri say' ile iste", "sayfa": "depo_nerede", "dugme": "Sayım iste"})
    return out


bekleyen_is_kaydet("sayimplan", _isler)
