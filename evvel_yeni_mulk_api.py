"""🏠 EVVEL YENİ · KİRA HESABI (ev kiraları + işletmelerin kira hesabına borcu) — 2026-10-17, İŞLETMEYE ÖZEL tak-çıkar modül.

Sahip: "İşlerimiz düşük olduğu için bu paradan sürekli alıyoruz. Hem kiraları takip etmek hem de buradan işletmelerin
BORÇLANMALARINI görmek için 'Fatma kira hesabı' diye bir alan kurduk. Basit ama işlevsel kur." · "Kasım'da sıfır olarak başlasın."
Codex + Fable kurgusu:
  · Tek "kira kalemi" (ev adı, kiracı, ödeme günü, artış ayı, başlangıç/bitiş ayı) + aydan geçerli tutar (zam geçmişi bozmaz).
  · Tahsilat = Kasa'nın KENDİ dış girişi (alt=kira, Fatma'nın kira hesabına) + bağ {modul: mulk, id, ay}. Modül para defteri tutmaz.
  · İşletmelerin borcu = Kasa kayıtlarından TÜRETİLİR (yeni para kaydı yok → çift sayım yok), BORC_BAS'tan (1 Kasım) itibaren:
      + kira hesabından işletme adına ödeme (Ödeme formu, kira hesabı parçası; şube = ödemenin şubesi, yoksa Ortak)
      + kira hesabından işletme cebine aktarım (Taşı/Yatır; şube = hedef bankanın şubesi)
      − işletme cebinden kira hesabına aktarım (geri ödeme)
      Kira hesabından ŞAHSİ (patron) harcama borç sayılmaz.
Tak-çıkar: Kasa'nın PUBLIC `defter_ozeti`, `donem_baslangici`, `hareket_ekle` uçlarını kullanır; Kasa bu modülü tanımaz.
"""

import logging
import uuid
from datetime import date

from evvel_yeni_cekirdek import TrTutar   # para alanı: Türkçe tutar kuralı (TEK yer)
from typing import Dict, Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from evvel_yeni_vt import db, savepoint
from evvel_yeni_cekirdek import aktor as _aktor, ay_kaydir, bekleyen_is_kaydet, bugun as _bugun, kurus as _kurus, tl_sayi as _tl_sayi
from evvel_yeni_cekirdek import takvim_durumu

router = APIRouter(prefix="/api/evvel-yeni/mulk", tags=["evvel-yeni-mulk"])
log = logging.getLogger(__name__)
KIRA_CEP = "banka:fatma_kira"
BORC_BAS = "2026-11-01"      # sahip: "Kasım'da sıfır olarak başlasın"
_HAZIR = False


def _hazirla():
    global _HAZIR
    if _HAZIR:
        return
    with db() as (conn, cur):
        cur.execute("SET LOCAL lock_timeout = '3s'")
        cur.execute("""CREATE TABLE IF NOT EXISTS ey_mulk (
            id TEXT PRIMARY KEY, ad TEXT NOT NULL, kiraci TEXT, odeme_gunu INT NOT NULL DEFAULT 1, artis_ayi INT,
            baslangic_ay TEXT NOT NULL, bitis_ay TEXT, aktif BOOLEAN NOT NULL DEFAULT TRUE, not_ TEXT, kim TEXT,
            olusturma TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
        cur.execute("""CREATE TABLE IF NOT EXISTS ey_mulk_karar (
            hareket_id TEXT PRIMARY KEY, karar TEXT NOT NULL, kim TEXT, zaman TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
        cur.execute("""CREATE TABLE IF NOT EXISTS ey_mulk_kira (
            mulk_id TEXT NOT NULL, gecerli_ay TEXT NOT NULL, tutar BIGINT NOT NULL, PRIMARY KEY (mulk_id, gecerli_ay))""")
    _HAZIR = True


from evvel_yeni_cekirdek import ay_gunu as _gun  # noqa: E402 — vade günü TEK kural (T1-10)


def _kalemler(cur, hepsi: bool = True) -> list:
    cur.execute("SELECT * FROM ey_mulk" + ("" if hepsi else " WHERE aktif") + " ORDER BY aktif DESC, ad")
    ks = [dict(r) for r in cur.fetchall() or []]
    cur.execute("SELECT mulk_id, gecerli_ay, tutar FROM ey_mulk_kira ORDER BY gecerli_ay")
    gec = {}
    for r in cur.fetchall() or []:
        gec.setdefault(dict(r)["mulk_id"], []).append((dict(r)["gecerli_ay"], int(dict(r)["tutar"])))
    for k in ks:
        k["gecmis"] = gec.get(k["id"], [])
    return ks


def _tutar(k: dict, ay: str) -> int:
    t = 0
    for g, v in k["gecmis"]:
        if g <= ay:
            t = v
    return t


DAGILIM_EN_COK = 4   # bir kira girişi en çok 4 aya dağılır (bağ metni Kasa'nın 80 karakter sınırına sığar — Fable L4b)


def _dagilim_yaz(d: dict) -> Optional[str]:
    """{ay: kuruş} → bağ metni "2026-10:400000,2026-11:1600000" (tek ay → None: eski biçim). TEK yazıcı."""
    d = {a: int(t) for a, t in d.items() if int(t) > 0}
    if len(d) < 2:
        return None
    s = ",".join(f"{a}:{d[a]}" for a in sorted(d))
    if len(d) > DAGILIM_EN_COK or len(s) > 80:
        raise HTTPException(400, f"Bir kira girişi en çok {DAGILIM_EN_COK} aya dağıtılabilir")
    return s


def _dagilim_oku(bag: dict, tutar: int) -> Optional[dict]:
    """Bağ metni → {ay: kuruş}; bozuksa ya da toplam girişin tutarını tutmuyorsa None (savunma: tamamı bag.ay'a). TEK okuyucu."""
    s = (bag or {}).get("dagilim")
    if not s:
        return None
    try:
        d = {}
        for p in str(s).split(","):
            a, t = p.split(":")
            _ay_dogrula(a, "Ay")
            d[a] = d.get(a, 0) + int(t)
    except (ValueError, HTTPException):
        return None
    return d if sum(d.values()) == int(tutar) and all(t > 0 for t in d.values()) else None


def _gelenler(defter: dict) -> dict:
    """Kasa dış girişlerinden (alt=kira, bağ modul=mulk): {(mulk_id, ay): kuruş}. Bağda dağılım varsa aylara bölünür (sahip 10 Kas)."""
    out = {}
    for h in defter["kayitlar"]:
        if h["tur"] != "dis" or (h["veri"] or {}).get("alt") != "kira":
            continue
        bag = (h["veri"] or {}).get("bag") or {}
        if bag.get("modul") != "mulk" or not bag.get("id"):
            continue
        dag = _dagilim_oku(bag, h["tutar"]) or {(bag.get("ay") or h["is_gunu"])[:7]: int(h["tutar"])}
        for a, t in dag.items():
            out[(bag["id"], a)] = out.get((bag["id"], a), 0) + t
    return out


def _kalanlar(cur, geri: int = 3, ileri: int = 3) -> dict:
    """{ev: [{ay, kalan}]} — bugünden geri / ileri ayların kalanı, YIL SINIRINI AŞAR (Fable L6 B3/B4: dağılım "gelecek aya"
    sonraki ayın kirasını bilsin, Ocak'taki fazla Kasım / Aralık borcunu görsün). Kalanı 0 olan ay da döner (dolu ay atlanır)."""
    bu = _bugun().strftime("%Y-%m")
    aylar = {ay_kaydir(bu, i) for i in range(-geri, ileri + 1)}
    out = {}
    for yil in sorted({int(a[:4]) for a in aylar}):
        for e in _takvim(cur, yil)["evler"]:
            out.setdefault(e["id"], []).extend({"ay": a["ay"], "kalan": a["kalan"]} for a in e["aylar"] if a["ay"] in aylar and a["beklenen"] > 0)
    return {k: sorted(v, key=lambda x: x["ay"]) for k, v in out.items()}


def _dagilim_dogrula(cur, mulk_id: str, ana_ay: str, dagilim: Optional[dict], toplam: int) -> Optional[str]:
    """Formdan gelen {ay: tutar} → doğrulanmış bağ metni. Kurallar (Fable L4b + L6 B1): her ay evin başlangıç/bitiş
    aralığında ve bugünden ±12 ay · her parça > 0 · Σ parça == girişin toplamı (kuruş) · en çok 4 ay. Boş / tek ay → None."""
    if not dagilim:
        return None
    d = {}
    for a, t in dagilim.items():
        a = _ay_dogrula(a, "Dağılım ayı")
        k = _kurus(t)
        if k <= 0:
            raise HTTPException(400, "Dağılımdaki her ayın tutarı 0'dan büyük olmalı")
        d[a] = d.get(a, 0) + k
    # Fable L6 B1: birikmiş borç ana aya pay bırakmayabilir (Eylül + Ekim açık, Kasım'a 20.000) — ana ay yalnız formun ayı (bilgi)
    if sum(d.values()) != toplam:
        raise HTTPException(400, "Dağılımın toplamı girilen tutarı tutmuyor — sayfayı yenile")
    cur.execute("SELECT baslangic_ay, bitis_ay FROM ey_mulk WHERE id=%s", (mulk_id,))
    e = dict(cur.fetchone() or {})
    bu = _bugun().strftime("%Y-%m")
    for a in d:
        if a < (e.get("baslangic_ay") or a) or (e.get("bitis_ay") and a > e["bitis_ay"]):
            raise HTTPException(400, f"{a}: ev o ay kirada değil")
        if not ay_kaydir(bu, -12) <= a <= ay_kaydir(bu, 12):
            raise HTTPException(400, f"{a}: en çok 12 ay geri / ileri dağıtılır")
    return _dagilim_yaz(d)


def _takvim(cur, yil: int) -> dict:
    import evvel_yeni_kasa_api as kasa
    bugun = _bugun()
    ks = _kalemler(cur)
    defter = kasa.defter_ozeti(cur)
    donem_ay = __import__("evvel_yeni_cekirdek").borc_baslangici(cur)
    gelen = _gelenler(defter)
    aylar = [f"{yil}-{m:02d}" for m in range(1, 13)]
    out = []
    for k in ks:
        satir = []
        for a in aylar:
            aktif_ay = a >= k["baslangic_ay"] and (not k.get("bitis_ay") or a <= k["bitis_ay"])
            bek = _tutar(k, a) if aktif_ay else 0
            g = gelen.get((k["id"], a), 0)
            vade = _gun(int(a[:4]), int(a[5:7]), k["odeme_gunu"])
            if not aktif_ay or bek == 0:
                durum = "yok" if g == 0 else "odendi"
            else:   # TEK kural (çekirdek takvim_durumu — C-T1-11)
                durum = takvim_durumu(bek, g, vade, bugun, once=a < donem_ay)
            satir.append({"ay": a, "beklenen": _tl_sayi(bek), "odenen": _tl_sayi(g), "kalan": _tl_sayi(max(0, bek - g)),
                          "fazla": _tl_sayi(max(0, g - bek)) if bek > 0 else 0.0,   # B80: beklenenden fazla gelen (durum yine 'odendi')
                          "durum": durum, "vade": vade.isoformat(), "artis_ayi": bool(k.get("artis_ayi")) and int(a[5:7]) == k["artis_ayi"]})
        out.append({"id": k["id"], "ad": k["ad"], "kiraci": k.get("kiraci"), "odeme_gunu": k["odeme_gunu"], "artis_ayi": k.get("artis_ayi"),
                    "baslangic_ay": k["baslangic_ay"], "bitis_ay": k.get("bitis_ay"), "aktif": k["aktif"], "not": k.get("not_"),
                    "kira": _tl_sayi(_tutar(k, bugun.strftime("%Y-%m"))), "aylar": satir,
                    "yil_beklenen": round(sum(x["beklenen"] for x in satir), 2), "yil_gelen": round(sum(x["odenen"] for x in satir), 2)})
    return {"yil": yil, "bugun": bugun.isoformat(), "evler": out}


@router.get("/takvim")
def takvim(yil: Optional[int] = None):
    _hazirla()
    with db() as (conn, cur):
        return _takvim(cur, yil or _bugun().year)


@router.get("/borc")
def borc(yil: Optional[int] = None):
    """İşletmelerin kira hesabına borcu — şube × ay: alınan / geri ödenen / kapanış borcu (BORC_BAS'tan itibaren, devirli)."""
    _hazirla()
    with db() as (conn, cur):
        return _borc(cur, yil or _bugun().year)


def _borc(cur, yil: int) -> dict:
    import evvel_yeni_kasa_api as kasa
    defter = kasa.defter_ozeti(cur)
    cur.execute("SELECT hareket_id, karar FROM ey_mulk_karar")
    karar = {dict(r)["hareket_id"]: dict(r)["karar"] for r in cur.fetchall() or []}
    C = defter["cepler"]
    sor, kararli = [], []   # sahip (2026-10-17): kira hesabı ↔ ev / Fethi hesabı aktarımı "şahsi mi borç mu" diye SORULSUN
    kiralar = {c for c, x in C.items() if x["kira"]} | {KIRA_CEP}
    sube_ad = {x["sube_id"]: x["kisa"] or x["ad"] for x in C.values() if x["tur"] == "sube" and x.get("sube_id")}
    hareket, sahsi = [], 0
    for h in defter["kayitlar"]:
        if h["is_gunu"] < BORC_BAS:
            continue
        v = h["veri"] or {}
        if h["tur"] == "odeme":
            kira_parca = sum(int(p["tutar"]) for p in v.get("parcalar", []) if p.get("cep") in kiralar)
            if not kira_parca:
                continue
            tip = (v.get("konu") or {}).get("tip")
            if v.get("kimin_kod") == "patron" and tip in ("anlik", "diger"):
                sahsi += kira_parca      # patronun ŞAHSİ harcaması işletme borcu değil (kredi/kart borcu 'patron' kodlansa da işletmenin)
                continue
            kisa_sube = {ad_: sid for sid, ad_ in sube_ad.items()}
            s = v.get("kimin_kod") if v.get("kimin_kod") in sube_ad else kisa_sube.get(v.get("kimin"), "ortak")   # Fable: Kasa formu yalnız kısa ad yazar
            hareket.append({"gun": h["is_gunu"], "sube": s, "alinan": kira_parca, "geri": 0, "aciklama": v.get("aciklama") or "Ödeme", "id": h["id"]})
        elif h["tur"] == "tasima" and (h.get("kaynak") in kiralar) != (h.get("hedef") in kiralar):
            karsi = h.get("hedef") if h.get("kaynak") in kiralar else h.get("kaynak")
            if (C.get(karsi) or {}).get("tur") in ("ev", "hesap"):
                k_ = karar.get(h["id"])
                yon = "cikis" if h.get("kaynak") in kiralar else "giris"
                satir_ = {"id": h["id"], "gun": h["is_gunu"], "tutar": _tl_sayi(h["tutar"]), "yon": yon,
                          "karsi": (C.get(karsi) or {}).get("ad", karsi), "karar": k_}
                if k_ is None:
                    sor.append(satir_)
                    continue
                kararli.append(satir_)   # Codex: verilen karar görünsün, değiştirilebilsin
                if k_ == "sahsi":
                    sahsi += h["tutar"] if yon == "cikis" else 0
                    continue
                # k_ == "borc" → Ortak işletme borcu (çıkış artırır, giriş = geri ödeme azaltır)
            if h.get("kaynak") in kiralar:
                hc = C.get(h.get("hedef")) or {}
                s = hc.get("sube_id") if hc.get("sube_id") in sube_ad else "ortak"
                hareket.append({"gun": h["is_gunu"], "sube": s, "alinan": h["tutar"], "geri": 0, "aciklama": f"Aktarım → {hc.get('ad', h.get('hedef'))}", "id": h["id"]})
            else:
                kc = C.get(h.get("kaynak")) or {}
                s = kc.get("sube_id") if kc.get("sube_id") in sube_ad else "ortak"
                # B79 (Fable 22 Eki): geri ödeme HANGİ şubenin borcunu kapatır — para hangi bankadan çıktıysa o değil (kasa tek havuz);
                # merkez seçer (karar 'sube:<id>' | 'ortak', aynı karar defteri). Seçilmediyse kaynak bankanın şubesi varsayılır.
                kk = karar.get("sube:" + h["id"]) or ""   # Fable: şube seçimi AYRI anahtarda — şahsi/borç kararını ezmez
                secili = kk.startswith("sube:") and kk[5:] in sube_ad
                if secili:
                    s = kk[5:]
                elif kk == "ortak":
                    s, secili = "ortak", True
                hareket.append({"gun": h["is_gunu"], "sube": s, "alinan": 0, "geri": h["tutar"], "aciklama": f"Geri ödeme ← {kc.get('ad', h.get('kaynak'))}",
                                "id": h["id"], "sube_secilebilir": (C.get(h.get("kaynak")) or {}).get("tur") not in ("ev", "hesap"),
                                "sube_secili": secili})
    # B79: varsayılan şubede borç yokken düşülen geri ödeme yanıltır (sim: Zafer −1.000) → merkez sorulur
    _net = {}
    for x in hareket:
        _net[x["sube"]] = _net.get(x["sube"], 0) + x["alinan"] - x["geri"]
    sube_sor = [{"id": x["id"], "gun": x["gun"], "tutar": _tl_sayi(x["geri"]), "aciklama": x["aciklama"], "varsayilan": x["sube"]}
                for x in hareket if x.get("sube_secilebilir") and not x.get("sube_secili") and _net.get(x["sube"], 0) < 0]
    aylar = [f"{yil}-{m:02d}" for m in range(1, 13)]
    subeler = sorted({x["sube"] for x in hareket} | set(sube_ad), key=lambda s: (s == "ortak", sube_ad.get(s, "Ortak")))
    out = []
    for s in subeler:
        devir = sum(x["alinan"] - x["geri"] for x in hareket if x["sube"] == s and x["gun"][:7] < aylar[0])
        satir, b = [], devir
        for a in aylar:
            al = sum(x["alinan"] for x in hareket if x["sube"] == s and x["gun"][:7] == a)
            ge = sum(x["geri"] for x in hareket if x["sube"] == s and x["gun"][:7] == a)
            b += al - ge
            satir.append({"ay": a, "alinan": _tl_sayi(al), "geri": _tl_sayi(ge), "borc": _tl_sayi(b), "baslamadi": a < BORC_BAS[:7]})
        out.append({"sube": s, "ad": sube_ad.get(s, "Ortak (şubesiz)"), "devir": _tl_sayi(devir), "aylar": satir, "borc": _tl_sayi(b)})
    return {"yil": yil, "baslangic": BORC_BAS, "subeler": out, "toplam_borc": round(sum(x["borc"] for x in out), 2), "karar_bekleyen": sor, "sube_sor": sube_sor, "kararli": sorted(kararli, key=lambda x: x["gun"], reverse=True),
            "sahsi": _tl_sayi(sahsi), "hareketler": [{**x, "alinan": _tl_sayi(x["alinan"]), "geri": _tl_sayi(x["geri"])}
                                                     for x in sorted(hareket, key=lambda x: x["gun"], reverse=True)[:200]]}


class KalemBody(BaseModel):
    ad: str
    kiraci: Optional[str] = None
    tutar: TrTutar
    gecerli_ay: Optional[str] = None     # bu tutar hangi aydan geçerli (zam)
    odeme_gunu: int = 1
    artis_ayi: Optional[int] = None
    baslangic_ay: Optional[str] = None
    bitis_ay: Optional[str] = None
    aktif: bool = True
    not_: Optional[str] = None


def _ay_dogrula(a: Optional[str], ad: str) -> Optional[str]:
    if not a:
        return None
    try:
        date.fromisoformat(a[:7] + "-01")
    except ValueError:
        raise HTTPException(400, f"{ad} YYYY-AA olmalı")
    return a[:7]


@router.post("")
def kalem_kaydet(b: KalemBody, mid: Optional[str] = None, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Yeni ev (mid yok) ya da düzeltme (mid). Tutar 'gecerli_ay'dan itibaren geçerli — geçmiş aylar bozulmaz."""
    _hazirla()
    if not b.ad.strip():
        raise HTTPException(400, "Evin adını yaz")
    if not 1 <= int(b.odeme_gunu) <= 31:
        raise HTTPException(400, "Ödeme günü 1–31")
    if b.artis_ayi is not None and not 1 <= int(b.artis_ayi) <= 12:
        raise HTTPException(400, "Artış ayı 1–12")
    t = _kurus(b.tutar)
    if t <= 0:
        raise HTTPException(400, "Aylık kirayı gir")
    bugun_ay = _bugun().strftime("%Y-%m")
    bas = _ay_dogrula(b.baslangic_ay, "Başlangıç ayı") or bugun_ay
    bit = _ay_dogrula(b.bitis_ay, "Bitiş ayı")
    if not b.aktif and not bit:
        bit = bugun_ay          # Codex: "kiralama bitti" → bu aydan sonra kira beklenmez, uyarı üretmez
    gec = _ay_dogrula(b.gecerli_ay, "Geçerli ay") or (max(bas, bugun_ay) if mid else bas)   # düzeltmede ay yazılmadıysa geçmiş aylar değişmez
    with db() as (conn, cur):
        kim = _aktor(cur, x_evvel_oturum)
        if mid:
            cur.execute("""UPDATE ey_mulk SET ad=%s, kiraci=%s, odeme_gunu=%s, artis_ayi=%s, baslangic_ay=%s, bitis_ay=%s, aktif=%s, not_=%s, kim=%s
                           WHERE id=%s""", (b.ad.strip()[:120], (b.kiraci or "").strip()[:120] or None, int(b.odeme_gunu), b.artis_ayi, bas, bit,
                                            b.aktif, (b.not_ or "").strip()[:300] or None, kim, mid))
            if not cur.rowcount:
                raise HTTPException(404, "Ev bulunamadı")
        else:
            mid = str(uuid.uuid4())
            cur.execute("""INSERT INTO ey_mulk (id, ad, kiraci, odeme_gunu, artis_ayi, baslangic_ay, bitis_ay, aktif, not_, kim)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (mid, b.ad.strip()[:120], (b.kiraci or "").strip()[:120] or None, int(b.odeme_gunu), b.artis_ayi, bas, bit, b.aktif,
                         (b.not_ or "").strip()[:300] or None, kim))
        # Fable: düzeltmede tutar DEĞİŞMEDİYSE yeni zam satırı açılmaz (kiracı adı düzeltmek geçmişi kirletmesin)
        cur.execute("SELECT gecerli_ay, tutar FROM ey_mulk_kira WHERE mulk_id=%s AND gecerli_ay <= %s ORDER BY gecerli_ay DESC LIMIT 1", (mid, gec))
        onceki = cur.fetchone()
        if not onceki or int(dict(onceki)["tutar"]) != t:
            cur.execute("""INSERT INTO ey_mulk_kira (mulk_id, gecerli_ay, tutar) VALUES (%s,%s,%s)
                           ON CONFLICT (mulk_id, gecerli_ay) DO UPDATE SET tutar=EXCLUDED.tutar""", (mid, gec, t))
        # başlangıç geriye alındıysa aradaki aylar tutarsız ('kira yok') kalmasın: ilk bilinen kira başlangıçtan itibaren geçerli
        cur.execute("""INSERT INTO ey_mulk_kira (mulk_id, gecerli_ay, tutar)
                       SELECT mulk_id, %s, tutar FROM ey_mulk_kira WHERE mulk_id=%s AND gecerli_ay = (SELECT MIN(gecerli_ay) FROM ey_mulk_kira WHERE mulk_id=%s)
                          AND gecerli_ay > %s ON CONFLICT DO NOTHING""", (bas, mid, mid, bas))
    return {"ok": True, "id": mid, "mesaj": "Kaydedildi"}


class TahsilatBody(BaseModel):
    mulk_id: str
    ay: str
    tutar: Optional[TrTutar] = None   # eski istemci: tamamı bankaya
    havale: Optional[TrTutar] = None  # sahip 1 Kas: bankaya (Fatma'nın kira hesabı) gelen
    elden: Optional[TrTutar] = None   # elden alınan → Fatma'nın elindeki kira (Mülk nakdi, işletmeye karışmaz)
    tarih: Optional[str] = None
    istek_id: Optional[str] = None
    tekrar_onay: bool = False         # tek kapının BENZER KAYIT uyarısını bilerek geç (IS 5ds)
    ay_dagilim: Optional[Dict[str, TrTutar]] = None   # sahip 10 Kas: {ay: tutar} — fazla geçmiş borca / gelecek aya (Para girişi ile aynı kural)


@router.post("/tahsilat")
def tahsilat(b: TahsilatBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    """'Kira geldi' → Kasa'nın KENDİ dış girişi (alt=kira) Fatma'nın kira hesabına + bağ (modul=mulk, ev, ay)."""
    _hazirla()
    ay = _ay_dogrula(b.ay, "Ay")
    with db() as (conn, cur):
        cur.execute("SELECT ad, kiraci FROM ey_mulk WHERE id=%s", (b.mulk_id,))
        k = cur.fetchone()
        hucre = None
        if k:   # B80: fazla geleni reddetme (para gerçekten geldi) — mesajda söyle
            ev = next((e for e in _takvim(cur, int(ay[:4]))["evler"] if e["id"] == b.mulk_id), None)
            hucre = next((a for a in (ev or {}).get("aylar", []) if a["ay"] == ay), None)
    if not k:
        raise HTTPException(404, "Ev bulunamadı")
    k = dict(k)
    import evvel_yeni_kasa_api as kasa
    hv = b.havale if (b.havale is not None or b.elden is not None) else b.tutar
    parcalar = [kasa.Parca(cep=c, tutar=t) for c, t in ((KIRA_CEP, hv), ("nakit:kira", b.elden)) if t is not None and _kurus(t) > 0]
    if not parcalar:
        raise HTTPException(400, "Tutar gir")
    toplam_tl = _tl_sayi(sum(_kurus(p.tutar) for p in parcalar))   # mesajdaki fazla / kalan hesabı toplamla
    # sahip 2 Kas (IS 5ds, Codex L4b): eski kapı da TEK yazıcıya delege — kira kuralları (ev + ay bağı, kira cepleri) giris_yaz'da
    kasa.kasa_hazirla()
    with db() as (conn, cur):
        r = kasa.giris_yaz(cur, kasa.GirisBody(konu="kira", is_gunu=(b.tarih or _bugun().isoformat())[:10], parcalar=parcalar,
                                               mulk_id=b.mulk_id, ay=ay, ay_dagilim=b.ay_dagilim, istek_id=b.istek_id,
                                               tekrar_onay=b.tekrar_onay),
                           _aktor(cur, x_evvel_oturum))
    nereye = " + ".join(("kira hesabına" if p.cep == KIRA_CEP else "elden (elindeki kira)") for p in parcalar)
    msj = (r.get("mesaj") if r.get("tekrar") else None) or f"{k['ad']} · {_AY[int(ay[5:7]) - 1]} kirası girdi — {nereye}"
    if hucre and hucre["beklenen"] and not r.get("tekrar") and not b.ay_dagilim:
        fz = round(toplam_tl - hucre["kalan"], 2)
        if fz >= 1:
            msj += f" · ⚠ {hucre['kalan']:,.0f} ₺ bekleniyordu, {fz:,.0f} ₺ FAZLA geldi (Uyarılar'da görünür)".replace(",", ".")
    return {"ok": True, "tekrar": bool(r.get("tekrar")), "mesaj": msj}


# 💰 PARA GİRİŞİ sağlayıcısı (tak-çıkar · IS 5ds): "Ev kirası" konusu yalnız bu modül yüklüyken var — ev + ay doğrulaması burada.
def _giris_kira_dogrula(cur, b) -> dict:
    ay = _ay_dogrula(b.ay, "Ay")
    if not b.mulk_id or not ay:
        raise HTTPException(400, "Ev ve kiranın ait olduğu ayı seç")
    cur.execute("SELECT ad, kiraci FROM ey_mulk WHERE id=%s", (b.mulk_id,))
    k = cur.fetchone()
    if not k:
        raise HTTPException(404, "Ev bulunamadı")
    k = dict(k)
    bag = {"modul": "mulk", "id": b.mulk_id, "ay": ay}
    dag = _dagilim_dogrula(cur, b.mulk_id, ay, getattr(b, "ay_dagilim", None), sum(_kurus(p.tutar) for p in b.parcalar or []))
    if dag:   # sahip 10 Kas: fazla geçmiş borca / gelecek aya sayılır
        bag["dagilim"] = dag
    return {"bag": bag, "kimden": (k.get("kiraci") or k["ad"])[:80], "not": f"{k['ad']} · {ay} kirası" + (" (aylara dağıtıldı)" if dag else "")}


def _giris_kira_secenek(cur) -> dict:
    """Formun ev listesi + her evin kalanı olan ayları (son 12 ay; 'Kira gelmedi' birden çok ay olabilir → ay sorulur)."""
    bugun = _bugun()
    aylar = {ay_kaydir(bugun.strftime("%Y-%m"), -i) for i in range(12)}
    evler = {}
    for yil in sorted({int(a[:4]) for a in aylar}):
        for e in _takvim(cur, yil)["evler"]:
            if not e["aktif"]:
                continue
            x = evler.setdefault(e["id"], {"id": e["id"], "ad": e["ad"], "kiraci": e.get("kiraci"), "kira": e["kira"], "acik_aylar": []})
            x["acik_aylar"] += [{"ay": a["ay"], "kalan": a["kalan"]} for a in e["aylar"] if a["ay"] in aylar and a["kalan"] > 0]
    # IS 5ds parça 3 (Codex): Mülk'ün "Bunu bağla" listesi Para girişi formuna taşındı — yeni tahsilat yazmadan eski girişi eve bağlar
    try:   # Fable L6-140: bağlanmamış listesi okunamazsa ev listesi kaybolmasın
        with savepoint(cur, "sp_mulk_bagsiz"):
            bagsiz = _baglanmamis(cur)
    except Exception:  # noqa: BLE001
        log.warning("mülk: bağlanmamış kira girişleri okunamadı", exc_info=True)
        bagsiz = []
    kal = _kalanlar(cur)   # dağılım için geri / ileri ayların kalanı (Para girişi "Fazla nereye sayılsın?")
    for x in evler.values():
        x["kalanlar"] = kal.get(x["id"], [])
    return {"evler": sorted(evler.values(), key=lambda x: x["ad"]), "baglanmamis": bagsiz}


try:   # Kasa yüklü değilse (modül kapalı) konu kaydı yapılmaz — Para girişi'nde 'Ev kirası' görünmez
    import evvel_yeni_kasa_api as _kasa_giris
    _kasa_giris.giris_konusu_kaydet("kira", _giris_kira_dogrula, _giris_kira_secenek)
except Exception:  # noqa: BLE001
    log.warning("mülk: para girişi konusu kaydedilemedi", exc_info=True)


_AY = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık")


def _gecikenler(cur) -> list:
    """Ödeme günü geçmiş, eksik kalan kira — son 12 ay (yıl sınırını aşar; 3 aydan eski alacak listeden düşüyordu)."""
    bugun = _bugun()
    son3 = {ay_kaydir(bugun.strftime("%Y-%m"), -i) for i in range(12)}
    evler = {}
    for yil in sorted({int(a[:4]) for a in son3}):
        for e in _takvim(cur, yil)["evler"]:
            evler.setdefault(e["id"], {**e, "gec": []})
            evler[e["id"]]["gec"] += [a for a in e["aylar"] if a["ay"] in son3 and a["durum"] == "gecikti" and a["kalan"] > 0]
    return [e for e in evler.values() if e["gec"]]


def _bekleyen(cur, baglam: dict) -> list:
    """Bekleyen işler (Kira hesabı alt sekmesi): ödeme günü geçmiş, gelmemiş kira — ev başına tek satır."""
    _hazirla()
    out = []
    try:
        with savepoint(cur, "sp_ey_mulk_borc"):   # Codex: SQL hatası ortak işlemi bozmasın
            _b = _borc(cur, _bugun().year)
            kb, ss = _b["karar_bekleyen"], _b.get("sube_sor") or []
    except Exception as e:  # noqa: BLE001 — Codex: sessizce kaybolmasın
        log.warning("kira hesabı borcu okunamadı: %s", str(e)[:150])
        return [{"tur": "mulk_hata", "genel": True, "grup": "kira", "id": "mulk_hata", "tarih": _bugun().isoformat(),
                 "etiket": "⚠ Kira hesabı okunamadı", "ad": "İşletmelerin borcu hesaplanamadı", "alt": "sayfayı açıp tekrar dene",
                 "sayfa": "mulk_borc", "dugme": "İşletmelerin borcu"}]
    if ss:
        out.append({"tur": "mulk_sube", "genel": True, "grup": "kira", "id": "mulk_sube", "tarih": ss[0]["gun"],
                    "etiket": "🏠 Hangi şubenin borcu?", "ad": f"{len(ss)} geri ödeme kira hesabına",
                    "alt": "borcu olmayan şubeden düşüldü — hangi şubenin borcunu kapattığını seç", "sayfa": "mulk_borc", "dugme": "İşletmelerin borcu"})
    if kb:
        out.append({"tur": "mulk_karar", "genel": True, "grup": "kira", "id": "mulk_karar", "tarih": kb[0]["gun"],
                    "etiket": "🏠 Şahsi mi borç mu?", "ad": f"{len(kb)} aktarım kira hesabı ↔ ev / hesap",
                    "alt": "işletme borcu mu, şahsi mi — karar ver", "sayfa": "mulk_borc", "dugme": "İşletmelerin borcu"})
    for e in _gecikenler(cur):
        top = sum(a["kalan"] for a in e["gec"])
        out.append({"tur": "mulk_kira", "genel": True, "grup": "kira", "id": f"mulk:{e['id']}", "tarih": e["gec"][0]["vade"], "gecikti": True,   # rozet 🔴 (genelge: kira gecikti)
                    "etiket": "🏠 Kira gelmedi", "ad": f"{e['ad']}{(' · ' + e['kiraci']) if e.get('kiraci') else ''}",
                    "alt": f"{len(e['gec'])} ay · {top:,.0f} ₺ — geldiyse 'Kira geldi →'".replace(",", "."),
                    # IS 5ds parça 3: doğrudan Para girişi formu, ev seçili (birden çok ay açıksa form ayı sorar)
                    "sayfa": "para_girisi", "dugme": "Kira geldi →",
                    "on": {"anahtar": "ey_giris_on", "deger": {"konu": "kira", "mulk_id": e["id"],
                                                                "ay": e["gec"][0]["ay"] if len(e["gec"]) == 1 else ""}}})
    return out


class KararBody(BaseModel):
    hareket_id: str
    karar: str          # sahsi | borc | sube:<id> | ortak | (boş = kararı geri al)
    alan: Optional[str] = None   # 'sube' → geri ödemenin şube seçimi (ayrı anahtar: "sube:"+hareket_id)


@router.post("/karar")
def karar_ver(b: KararBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Kira hesabı ↔ ev / Fethi hesabı aktarımı: ŞAHSİ (borç değil) mi, İŞLETME BORCU mu (sahip karar verir)."""
    _hazirla()
    with db() as (conn, cur):
        if b.karar.startswith("sube:"):   # B79: geri ödemenin şubesi — yalnız bilinen şube
            from evvel_yeni_tanim_api import subeler as _sb
            if b.karar[5:] not in {x["id"] for x in _sb(cur, hepsi=True)}:   # kapanan şubenin borcu da kapatılabilir
                raise HTTPException(400, "Şube bulunamadı")
        sube_alani = b.alan == "sube" or b.karar == "ortak" or b.karar.startswith("sube:")
        anahtar = ("sube:" + b.hareket_id) if sube_alani else b.hareket_id
        if b.karar in ("sahsi", "borc", "ortak") or b.karar.startswith("sube:"):
            cur.execute("""INSERT INTO ey_mulk_karar (hareket_id, karar, kim) VALUES (%s,%s,%s)
                           ON CONFLICT (hareket_id) DO UPDATE SET karar=EXCLUDED.karar, kim=EXCLUDED.kim, zaman=NOW()""",
                        (anahtar, b.karar, _aktor(cur, x_evvel_oturum)))
        else:
            cur.execute("DELETE FROM ey_mulk_karar WHERE hareket_id=%s", (anahtar,))
    return {"ok": True, "mesaj": {"sahsi": "Şahsi — borca katılmadı", "borc": "İşletme borcu olarak sayıldı"}.get(b.karar, "Şube seçildi — borç kırılımı güncellendi" if (b.karar.startswith("sube:") or b.karar == "ortak") else "Karar geri alındı")}


@router.get("/uyarilar")
def uyarilar():
    _hazirla()
    bugun = _bugun()
    with db() as (conn, cur):
        gec = _gecikenler(cur)
        evler = _kalemler(cur)
        bu_ay = bugun.strftime("%Y-%m")
        son3 = {ay_kaydir(bu_ay, -i) for i in range(3)} | {ay_kaydir(bu_ay, 1)}
        fazla = [{"id": e["id"], "ad": e["ad"], "kiraci": e.get("kiraci"), "ay": a["ay"], "fazla": a["fazla"], "beklenen": a["beklenen"], "odenen": a["odenen"]}
                 for y in sorted({int(x[:4]) for x in son3}) for e in _takvim(cur, y)["evler"] for a in e["aylar"]
                 if a["ay"] in son3 and a.get("fazla", 0) >= 1]
        if fazla:   # Fable L4b: "Nereye sayılsın?" hangi girişi düzelttiğini bilsin — o evin o aya düşen kira girişleri
            gir, kal = _ay_girisleri(cur), _kalanlar(cur)
            for f in fazla:
                f["girisler"] = gir.get((f["id"], f["ay"]), [])
                f["kalanlar"] = [x for x in kal.get(f["id"], []) if x["ay"] != f["ay"]]   # o ay FazlaDagit'te girişsiz kalanla eklenir
        sonraki_ay = ay_kaydir(bu_ay, 1)
        cur.execute("SELECT mulk_id, gecerli_ay FROM ey_mulk_kira WHERE gecerli_ay IN (%s, %s)", (bu_ay, sonraki_ay))
        artmis = {(dict(r)["mulk_id"], dict(r)["gecerli_ay"]) for r in cur.fetchall() or []}   # yeni tutarı girilmiş ev için uyarı durmaz
    artis_ay = {int(bu_ay[5:]): bu_ay, int(sonraki_ay[5:]): sonraki_ay}
    return {"geciken": [{"id": e["id"], "ad": e["ad"], "kiraci": e.get("kiraci"), "ay": a["ay"], "kalan": a["kalan"]} for e in gec for a in e["gec"]],
            "artis": [{"id": k["id"], "ad": k["ad"], "artis_ayi": k["artis_ayi"]} for k in evler
                      if k["aktif"] and k.get("artis_ayi") in artis_ay and (k["id"], artis_ay[k["artis_ayi"]]) not in artmis
                      and k["baslangic_ay"] < artis_ay[k["artis_ayi"]]],
            "fazla": fazla}


def _baglanmamis(cur) -> list:
    """Kasa'ya daha önce (bu modül dışında) girilmiş, hiçbir eve bağlanmamış kira girişleri — 'Kira geldi' yerine BAĞLANIR (Codex)."""
    import evvel_yeni_kasa_api as kasa
    d = kasa.defter_ozeti(cur)
    return [{"id": h["id"], "gun": h["is_gunu"], "tutar": _tl_sayi(h["tutar"]), "kimden": (h["veri"] or {}).get("kimden"),
             "not": (h["veri"] or {}).get("not")}
            for h in d["kayitlar"] if h["tur"] == "dis" and (h["veri"] or {}).get("alt") == "kira" and not (h["veri"] or {}).get("bag")][-60:]



class BaglaBody(BaseModel):
    hareket_id: str
    mulk_id: str
    ay: str


@router.post("/bagla")
def bagla(b: BaglaBody):
    _hazirla()
    ay = _ay_dogrula(b.ay, "Ay")
    import evvel_yeni_kasa_api as kasa
    with db() as (conn, cur):
        cur.execute("SELECT 1 FROM ey_mulk WHERE id=%s", (b.mulk_id,))
        if not cur.fetchone():
            raise HTTPException(404, "Ev bulunamadı")
        if not kasa.dis_giris_bagla(cur, b.hareket_id, {"modul": "mulk", "id": b.mulk_id, "ay": ay}, "kira"):
            raise HTTPException(409, "Bu giriş bulunamadı ya da zaten bir eve bağlı")
    return {"ok": True, "mesaj": "Giriş eve bağlandı (para değişmedi)"}


def _ay_girisleri(cur) -> dict:
    """{(ev, ay): [{id, gun, tutar, dagitilmis}]} — iptal edilmemiş, eve bağlı kira girişleri (dağılımlı giriş her ayında görünür)."""
    import evvel_yeni_kasa_api as kasa
    out = {}
    for h in kasa.defter_ozeti(cur)["kayitlar"]:
        v = h["veri"] or {}
        bag = v.get("bag") or {}
        if h["tur"] != "dis" or v.get("alt") != "kira" or bag.get("modul") != "mulk" or not bag.get("id"):
            continue
        dag = _dagilim_oku(bag, h["tutar"])
        for a in (dag or {(bag.get("ay") or h["is_gunu"])[:7]: 0}):
            out.setdefault((bag["id"], a), []).append({"id": h["id"], "gun": h["is_gunu"], "tutar": _tl_sayi(h["tutar"]), "ay": (bag.get("ay") or h["is_gunu"])[:7],
                                                      "dagitilmis": bool(dag)})
    return out


class DagitBody(BaseModel):
    hareket_id: str
    dagilim: Dict[str, TrTutar]   # {ay: tutar} — toplam girişin tutarı (Türkçe tutar kuralı — Fable L6 B2)


@router.post("/dagit")
def dagit(b: DagitBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Sahip 10 Kas: daha önce girilmiş kira girişinin hangi aylara sayılacağını DEĞİŞTİRİR (para değişmez, aynı ev).
    İptal + yeniden giriş yerine (Fable L4b: sayılmış cep iptali reddeder, kasa izi 3 satır olur) Kasa'nın bağ güncelleme kapısı."""
    _hazirla()
    import evvel_yeni_kasa_api as kasa
    with db() as (conn, cur):
        h = next((x for x in kasa.defter_ozeti(cur)["kayitlar"] if x["id"] == b.hareket_id and x["tur"] == "dis"
                  and (x["veri"] or {}).get("alt") == "kira"), None)
        bag = ((h or {}).get("veri") or {}).get("bag") or {}
        if not h or bag.get("modul") != "mulk" or not bag.get("id"):
            raise HTTPException(404, "Kira girişi bulunamadı (iptal edilmiş ya da eve bağlı değil)")
        ana = bag.get("ay") or h["is_gunu"][:7]
        dag = _dagilim_dogrula(cur, bag["id"], ana, b.dagilim, int(h["tutar"]))
        yeni = {"modul": "mulk", "id": bag["id"], "ay": ana, **({"dagilim": dag} if dag else {})}
        if not kasa.dis_giris_bag_guncelle(cur, b.hareket_id, "kira", bag, yeni, _aktor(cur, x_evvel_oturum)):
            raise HTTPException(409, "Giriş değişmiş — sayfayı yenile")
    return {"ok": True, "mesaj": "Kira aylara dağıtıldı (para değişmedi)" if dag else "Kira tek aya sayıldı (para değişmedi)"}


bekleyen_is_kaydet("mulk_kira", _bekleyen)
