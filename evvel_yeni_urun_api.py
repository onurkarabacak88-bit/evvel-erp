"""📚 EVVEL YENİ · ÜRÜN KATALOĞU — tak-çıkar modül "urun" (sektor genel, gerekir []).

SIFIRDAN KURULUM (sahip 2026-10-18): "Hataları tespit ettik; bunu sıfırdan kuruyoruz, uçları da sıfırdan yazacağız —
kopyalayıp oradan tekrar bağlayıp Evvel'in ilk versiyonu gibi olmasın."
  · Eski sisteme HİÇBİR bağ yok: eski kimlik, eski depo kodu / takma ad, eski kataloğa geri yazma YOK. Eski tablolar okunmaz.
  · Başlangıç listesi: 2026-10-17/18 akşamı sahiple temizlenen liste (mükerrerler ayıklanmış, birim / koli / KDV düzeltilmiş) — YENİ kimliklerle,
    bir kez yazılır (sürüm 2). İlk denemenin tabloları silinmez, *_v1_yedek adıyla saklanır (sürümleri sakla).
  · DEĞİŞİKLİK İZİ: ürünün güncel kartı + her değişiklik bir kayıt (alan, eski → yeni, kim, zaman). Silme yok: pasif + iz.
  · ÜÇ ÖLÇÜ (sahip 2026-10-18: "biz bunları koli değil PAKET olarak saydırıyoruz; faturada adet var, pakette 50"):
      sayım birimi (birim: personelin saydığı — adet/paket/kutu/şişe/rulo, hep TAM SAYI) · koli (1 koli kaç sayım birimi) ·
      fatura birimi (faturada nasıl geliyor) + çevrim: 1 sayım birimi = sayim_ici fatura adedi (peçete: 1 paket = 50 adet)
      YA DA 1 fatura birimi = fatura_ici sayım birimi (Z peçete: 1 koli = 12 paket). Maliyet çevrimi TEK yerde: birim_maliyet().
  · TAKİP (sahip 2026-10-18: "kapak sayımı önemli değil ama bardak günlük sayılır"; "ürün aç sistemi olduğu için her açtığı pakette maliyet var"):
      'sayim' = düzenli sayılır · 'acilinca' = sayılmaz, gideri ürün açılınca (ürün aç) yazılır — sayım listesine çıkmaz.
  · PANEL SAYIMI (sahip 2026-10-18: "açılış listesi eskiden ne varsa onun gösterilmesi"): panel_sayim = şube açılış/kapanışında
      sayılan ürün (eski panel: bardaklar, su, süt, Redbull, soda, cookie, pastalar). Diğer 'sayim' ürünleri depo sayımında.
  · KDV ürün kartında. FİYAT katalogda değil.
  · PUBLIC servis: urun_haritasi(cur) · katalog(cur) · urun_bilgi(cur, idler) · urun_ad(cur, id) · urun_olustur(cur, …).
"""

import json
import logging
import re
import uuid
from decimal import Decimal
from typing import Dict, List, Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from evvel_yeni_vt import db
from evvel_yeni_cekirdek import aktor as _aktor, bekleyen_is_kaydet

router = APIRouter(prefix="/api/evvel-yeni/urun", tags=["evvel-yeni-urun"])
log = logging.getLogger(__name__)
BIRIMLER = ("adet", "paket", "fişek", "kutu", "şişe", "rulo", "dilim", "bidon", "koli")   # fişek: adım 175f (sahip 14 Ara "kapakları fişek olarak say")      # sayım birimi (tam sayı); kg / lt miktar zinciri ondalığa geçince
FATURA_BIRIMLER = ("adet", "paket", "fişek", "kutu", "koli", "şişe", "rulo")
TAKIPLER = ("sayim", "acilinca", "gununde")
KOLI_ADLARI = ("koli", "fişek", "paket", "kutu")   # adım 181: ambalajın adı (girişte '+1 koli' / '+1 fişek')   # gununde (pasta, sahip P1 20 Eki): depoya girdiği an tüketilir — sayılmaz, açılmaz
KDV_ORANLARI = (Decimal("0"), Decimal("0.01"), Decimal("0.10"), Decimal("0.20"))
SURUM = 6
_HAZIR = False


from evvel_yeni_cekirdek import ad_anahtari as _n  # noqa: E402 — ad anahtarı TEK yerde (F#6)


def _tablo_var(cur, ad: str) -> bool:
    return __import__("evvel_yeni_cekirdek").tablo_var(cur, ad)   # çekirdek (F#14)


def _hazirla():
    global _HAZIR
    if _HAZIR:
        return
    with db() as (conn, cur):
        cur.execute("SELECT pg_advisory_xact_lock(7012041)")   # kurulum çok işçide bir kez
        cur.execute("SET LOCAL lock_timeout = '3s'")
        cur.execute("CREATE TABLE IF NOT EXISTS ey_urun_surum (surum INT NOT NULL)")
        cur.execute("SELECT MAX(surum) AS s FROM ey_urun_surum")
        s = dict(cur.fetchone())["s"] or 0
        if s < 2:
            _surum2(cur)
        if s < 3:      # fatura birimi + çevrim
            cur.execute("ALTER TABLE ey_urun ADD COLUMN IF NOT EXISTS fatura_birim TEXT")
            cur.execute("ALTER TABLE ey_urun ADD COLUMN IF NOT EXISTS sayim_ici INT")    # 1 sayım birimi = N fatura adedi
            cur.execute("ALTER TABLE ey_urun ADD COLUMN IF NOT EXISTS fatura_ici INT")   # 1 fatura birimi = N sayım birimi
        if s < 4:      # takip biçimi
            cur.execute("ALTER TABLE ey_urun ADD COLUMN IF NOT EXISTS takip TEXT NOT NULL DEFAULT 'sayim'")
        if s < 5:      # açılış / kapanışta sayılır
            cur.execute("ALTER TABLE ey_urun ADD COLUMN IF NOT EXISTS panel_sayim BOOLEAN NOT NULL DEFAULT FALSE")
        if s < 6:      # adım 181: ambalajın ADI (koli / fişek / paket / kutu) — sayıdan tahmin edilmez (koli_ici 50 = fişek? koli?)
            cur.execute("ALTER TABLE ey_urun ADD COLUMN IF NOT EXISTS koli_ad TEXT")
            # geçiş: eski ekran kuralının (acilisAd) bugünkü sonucunu yaz — sahip ürün ürün düzeltir; bardaklar fişek, gerisi koli
            cur.execute("""UPDATE ey_urun SET koli_ad = CASE WHEN birim='adet' AND koli_ici >= 50 AND ad ILIKE '%%bardak%%'
                                                             AND ad NOT ILIKE '%%bardak su%%' THEN 'fişek' ELSE 'koli' END
                           WHERE koli_ici IS NOT NULL AND koli_ad IS NULL""")
        if s < SURUM:
            cur.execute("INSERT INTO ey_urun_surum (surum) VALUES (%s)", (SURUM,))
    _HAZIR = True


def _tablolar(cur):
    cur.execute("""CREATE TABLE IF NOT EXISTS ey_urun_kategori (
        id TEXT PRIMARY KEY, ad TEXT NOT NULL, emoji TEXT, sira INT NOT NULL DEFAULT 0, aktif BOOLEAN NOT NULL DEFAULT TRUE)""")
    cur.execute("""CREATE TABLE IF NOT EXISTS ey_urun (
        id TEXT PRIMARY KEY, ad TEXT NOT NULL, kategori_id TEXT NOT NULL, birim TEXT NOT NULL DEFAULT 'adet', birim_teyit BOOLEAN NOT NULL DEFAULT FALSE,
        koli_ici INT, kdv_oran NUMERIC(5,4), aktif BOOLEAN NOT NULL DEFAULT TRUE, sira INT NOT NULL DEFAULT 0,
        olusturma TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
    cur.execute("""CREATE TABLE IF NOT EXISTS ey_urun_iz (
        id TEXT PRIMARY KEY, urun_id TEXT NOT NULL, alan TEXT NOT NULL, eski TEXT, yeni TEXT, kim TEXT,
        zaman TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_ey_urun_iz_urun ON ey_urun_iz (urun_id, zaman)")


def _surum2(cur):
    """İlk deneme (sürüm 1: eski sistemden kopya + köprü) varsa yedeğe kaldırılır; temizlenmiş liste YENİ kimliklerle yazılır.
    İlk deneme yoksa (yeni kurulum / başka iş kolu) katalog boş başlar."""
    eski = _tablo_var(cur, "ey_urun") and not _tablo_var(cur, "ey_urun_v1_yedek")
    if eski:
        for t in ("ey_urun", "ey_urun_kategori", "ey_urun_iz", "ey_urun_takma"):
            if _tablo_var(cur, t):
                cur.execute(f"ALTER TABLE {t} RENAME TO {t}_v1_yedek")
        # Fable: yedeğe kalkan tabloların BÜTÜN indeksleri (adı bilinmeyen dahil) yeniden adlandırılır → yeni tablolarla çakışmaz
        cur.execute("""SELECT indexname FROM pg_indexes WHERE schemaname = current_schema()
                        AND tablename IN ('ey_urun_v1_yedek', 'ey_urun_kategori_v1_yedek', 'ey_urun_iz_v1_yedek', 'ey_urun_takma_v1_yedek')""")
        for i in [dict(x)["indexname"] for x in cur.fetchall() or []]:
            if not i.startswith("v1y_"):
                cur.execute(f'ALTER INDEX "{i}" RENAME TO "{("v1y_" + i)[:63]}"')
    _tablolar(cur)
    if not eski:
        return
    # Başlangıç listesi = sahiple temizlenen kullanımdaki ürünler (mükerrer / pasif / birleştirilmiş HARİÇ), yeni kimlik, eski bağ YOK
    cur.execute("SELECT id, ad, emoji, sira FROM ey_urun_kategori_v1_yedek WHERE aktif ORDER BY sira, ad")
    kat = {}
    for r in [dict(x) for x in cur.fetchall() or []]:
        kat[r["id"]] = str(uuid.uuid4())
        cur.execute("INSERT INTO ey_urun_kategori (id, ad, emoji, sira, aktif) VALUES (%s,%s,%s,%s,TRUE)",
                    (kat[r["id"]], r["ad"], r["emoji"], int(r["sira"] or 0)))
    cur.execute("ALTER TABLE ey_urun_v1_yedek ADD COLUMN IF NOT EXISTS birlesti TEXT")   # Codex: en eski v1 şemasında yok
    cur.execute("""SELECT ad, kategori_id, birim_teyit, koli_ici, kdv_oran, sira FROM ey_urun_v1_yedek
                    WHERE aktif AND birlesti IS NULL ORDER BY sira, ad""")
    n, atlanan = 0, []
    for r in [dict(x) for x in cur.fetchall() or []]:
        if r["kategori_id"] not in kat:
            atlanan.append(r["ad"])     # Fable: kategorisiz / pasif kategorideki ürün sessiz kaybolmasın
            continue
        uid = str(uuid.uuid4())
        cur.execute("""INSERT INTO ey_urun (id, ad, kategori_id, birim, birim_teyit, koli_ici, kdv_oran, aktif, sira)
                       VALUES (%s,%s,%s,'adet',%s,%s,%s,TRUE,%s)""",
                    (uid, r["ad"].strip(), kat[r["kategori_id"]], bool(r["birim_teyit"]), r["koli_ici"], r["kdv_oran"], int(r["sira"] or 0)))
        cur.execute("INSERT INTO ey_urun_iz (id, urun_id, alan, eski, yeni, kim) VALUES (%s,%s,'olusturma',NULL,%s,%s)",
                    (str(uuid.uuid4()), uid, r["ad"].strip(), "başlangıç listesi (2026-10-18, sahiple temizlendi)"))
        n += 1
    log.info("ürün kataloğu: sıfırdan kuruldu, başlangıç listesi %s ürün", n)
    if atlanan:
        log.warning("ürün kataloğu: kategorisi olmadığı için başlangıç listesine alınmayan %s ürün: %s", len(atlanan), ", ".join(atlanan)[:500])


# ─────────────────────────── PUBLIC SERVİSLER ───────────────────────────
def urun_haritasi(cur):
    """Kimlik ya da ad → (urun_id, ad). Bulunamayan 'ad:<ad>' / 'kod:<kod>' döner (kaybolmaz, okuyan modül Bekleyen işlere yazar)."""
    _hazirla()
    cur.execute("SELECT id, ad FROM ey_urun ORDER BY aktif DESC, sira, ad")
    ad = {dict(r)["id"]: dict(r)["ad"] for r in cur.fetchall() or []}
    by_ad: Dict[str, str] = {}
    for uid, a in ad.items():
        by_ad.setdefault(_n(a), uid)

    def coz(kod, adi=None):
        kod = str(kod or "").strip()
        if kod in ad:
            return kod, ad[kod]
        if adi and _n(adi) in by_ad:
            u = by_ad[_n(adi)]
            return u, ad[u]
        return ("kod:" + kod if kod else "ad:" + _n(adi)), (adi or kod)
    return coz


def urun_idleri(cur) -> List[str]:
    """PUBLIC — yeni katalogdaki BÜTÜN ürün kimlikleri (pasifler dahil). Depo/Toptancı göçleri ey_urun'a JOIN atıyordu (Codex P2).
    Hazırlık ÇAĞIRMAZ (Fable D4-3: ayrı bağlantıda DDL olmasın) — çağıran ey_urun'un var olduğunu tablo_var ile bilir."""
    cur.execute("SELECT id::text AS id FROM ey_urun")
    return [dict(r)["id"] for r in cur.fetchall() or []]


def katalog(cur, hepsi: bool = False) -> List[dict]:
    """Kategori → ürünler (birim, koli, KDV, aktif). Fiyat YOK."""
    _hazirla()
    cur.execute("SELECT * FROM ey_urun_kategori" + ("" if hepsi else " WHERE aktif") + " ORDER BY sira, ad")
    kats = [dict(r) for r in cur.fetchall() or []]
    cur.execute("SELECT * FROM ey_urun" + ("" if hepsi else " WHERE aktif") + " ORDER BY sira, ad")
    by_k: Dict[str, list] = {}
    for u in [dict(r) for r in cur.fetchall() or []]:
        by_k.setdefault(u["kategori_id"], []).append({
            "id": u["id"], "ad": u["ad"], "birim": u["birim"], "birim_teyit": u["birim_teyit"], "koli_ici": u.get("koli_ici"),
            "kdv_oran": float(u["kdv_oran"]) if u.get("kdv_oran") is not None else None, "aktif": u["aktif"],
            "fatura_birim": u.get("fatura_birim") or u["birim"], "sayim_ici": u.get("sayim_ici"), "fatura_ici": u.get("fatura_ici"),
            "takip": u.get("takip") or "sayim", "panel_sayim": bool(u.get("panel_sayim")), "koli_ad": u.get("koli_ad"),
            "girisler": girdi_birimleri(u), "fiyat_birimleri": fiyat_birimleri(u)})
    return [{"id": k["id"], "ad": k["ad"], "emoji": k.get("emoji"), "aktif": k["aktif"], "urunler": by_k.get(k["id"], [])} for k in kats]


def urun_bilgi(cur, idler, kilit: bool = False) -> Dict[str, dict]:
    """{urun_id: {ad, birim, koli_ici, kdv_oran, aktif}} — okuyucular için toplu bilgi."""
    _hazirla()
    idler = [str(i) for i in (idler or []) if i]
    if not idler:
        return {}
    # kilit=True (adım 181 · Codex P1-3): miktar çevrimi için okunan katalog satırı işlem sonuna dek DEĞİŞMESİN — ürün düzeltme
    # (FOR UPDATE) bekler; çevrilen katsayı ile yazılan stok aynı katalogdan. Sabit sıra (id) → kilitlenme yok.
    cur.execute("""SELECT id, ad, birim, birim_teyit, koli_ici, koli_ad, kdv_oran, aktif, fatura_birim, sayim_ici, fatura_ici, takip, panel_sayim
                   FROM ey_urun WHERE id = ANY(%s)""" + (" ORDER BY id FOR SHARE" if kilit else ""), (idler,))
    out = {}
    for r in cur.fetchall() or []:
        d = dict(r)
        out[d["id"]] = {**d, "kdv_oran": float(d["kdv_oran"]) if d["kdv_oran"] is not None else None,
                        "fatura_birim": d["fatura_birim"] or d["birim"], "girisler": girdi_birimleri(d)}
    return out


# ─────────────────────────── MİKTAR ÇEVRİMİ — TEK YER (adım 181) ───────────────────────────
# Sahip 19 Ara: "birim karışıklığına semptom yaması değil kök çözüm". Kök: ekran yalnız SAYI gönderiyordu, sunucu o sayıyı her
# zaman sayım birimi sanıyordu (merkez sayım kutusunda her üründe 'adet' yazıyordu → Tema 18.12 Plastik Kapak 17.400 'fişek').
# Artık her miktar BİRİMİYLE gelir ({birim, adet} parçaları) ve YALNIZ burada sayım birimine çevrilir; ekran hesap yapmaz.
#   · sayım birimi (u.birim)            ×1
#   · 'tane'  (u.sayim_ici ≥ 2 ise)       ÷ sayim_ici — tam sayım birimi çıkmazsa HATA (sessiz yuvarlama yok)
#   · ambalaj (u.koli_ad, koli_ici ≥ 2)   × koli_ici
TANE = "tane"


def girdi_birimleri(u: dict) -> List[dict]:
    """PUBLIC — ürünün kabul ettiği giriş birimleri: [{kod, ad, carpan, bolen}] (adet = sayı × carpan ÷ bolen). İlk = sayım birimi."""
    b = (u or {}).get("birim") or "adet"
    out = [{"kod": b, "ad": b, "carpan": 1, "bolen": 1}]
    si = int((u or {}).get("sayim_ici") or 0)
    if si >= 2 and b != "adet":
        out.append({"kod": TANE, "ad": TANE, "carpan": 1, "bolen": si})
    ki = int((u or {}).get("koli_ici") or 0)
    if ki >= 2:
        ka = (u or {}).get("koli_ad") or "koli"
        if ka not in (b, TANE):
            out.append({"kod": ka, "ad": ka, "carpan": ki, "bolen": 1})
    return out


def fiyat_birimleri(u: dict) -> List[dict]:
    """PUBLIC — fiyatın yazılabileceği birimler: giriş birimleri + faturadaki birim (katalogdaki TEK katsayıyla). Fiyat öğrenme ve ekran
    seçicisi BUNU kullanır (Codex 2. tur P1-2: miktar ve fiyat aynı ambalaj için farklı katsayı kullanmasın)."""
    out = list(girdi_birimleri(u))
    fb = (u or {}).get("fatura_birim")
    if fb and fb not in {g["kod"] for g in out} and fb != (u or {}).get("birim"):
        if fb == "adet":
            pass   # tane faturası = giriş birimlerindeki 'tane' (Codex 3. tur P3-1: ikinci "1 tane" seçeneği yok; sunucu 'adet'i tane sayar)
        elif (u or {}).get("fatura_ici"):
            out.append({"kod": fb, "ad": fb, "carpan": int(u["fatura_ici"]), "bolen": 1})
    return out


def miktar_cevir(u: dict, parcalar, *, izin_negatif: bool = False) -> int:
    """PUBLIC — TEK ÇEVRİM: [{birim, adet}, …] → sayım birimi (tam sayı). Bilinmeyen birim / tam karşılığı olmayan tane → 400.
    Örn. Plastik Kapak (fişek, 1 fişek = 100 tane, fişek 10'lu koli yok): [{fişek,3},{tane,200}] → 5 · [{tane,250}] → 400 (2,5 fişek)."""
    if not isinstance(parcalar, list) or not parcalar:
        raise HTTPException(400, f"{u.get('ad', 'Ürün')}: miktar birimiyle gelmeli")
    tanim = {g["kod"]: g for g in girdi_birimleri(u)}
    if (u.get("birim") or "adet") == "adet":
        tanim.setdefault(TANE, tanim["adet"])   # adet biriminde 'tane' = adet (eş anlam)
    pay, payda = 0, 1
    for p in parcalar:
        p = p if isinstance(p, dict) else {}
        kod = str(p.get("birim") or "").strip()
        g = tanim.get(kod)
        if not g:
            raise HTTPException(400, f"{u.get('ad', 'Ürün')}: '{kod or '?'}' bu ürünün birimi değil — " + " / ".join(tanim))
        # Codex P1-1: 1,9 → 1 · True → 1 · "abc" sızmasın — TEK adet kuralı (çekirdek adet_oku: kesir / bool / boş red). Ham tane sayısı
        # sayım biriminden büyük olabilir (100.000 tane = 1.000 kutu) → parça sınırı geniş, TOPLAM aşağıda MAKS_ADET ile sınırlanır.
        from evvel_yeni_cekirdek import adet_oku as _ao
        n = _ao(p.get("adet"), f"{u.get('ad', 'Ürün')} · {kod}", en_az=-10_000_000 if izin_negatif else 0, en_cok=10_000_000)
        # pay/payda toplamı (kesirli ara sonuç yok): pay/payda + n·c/b
        pay, payda = pay * g["bolen"] + n * g["carpan"] * payda, payda * g["bolen"]
    if pay % payda:
        b = u.get("birim") or "adet"
        k = f"{Decimal(pay) / Decimal(payda):.2f}".rstrip("0").rstrip(".").replace(".", ",")
        raise HTTPException(400, f"{u.get('ad', 'Ürün')}: bu miktar {k} {b} ediyor — tam {b} değil. {b.capitalize()} sayısını yaz.")
    toplam = pay // payda
    from evvel_yeni_cekirdek import MAKS_ADET as _MAKS
    if abs(toplam) > _MAKS:   # Codex P2-2: sınır ÇEVRİLMİŞ miktara — QR / telefon satırında hemen (son onayda değil)
        raise HTTPException(400, f"{u.get('ad', 'Ürün')}: {toplam:,} {u.get('birim') or 'adet'} çok fazla (en çok {_MAKS:,})".replace(",", "."))
    return toplam


def satir_miktari(u: dict, satir: dict, alan: str) -> Optional[int]:
    """PUBLIC — bir giriş satırından sayım birimi miktarı. Yeni biçim: satir['miktar'] = [{birim, adet}] (TEK çevrimden geçer).
    Eski biçim (yalnız satir[alan] sayısı) = sayım biriminde kabul edilir (geçiş: eski istemci); ikisi birden gelir ve tutmazsa 400."""
    from evvel_yeni_cekirdek import adet_oku as _ao
    if satir.get("miktar") is not None:
        n = miktar_cevir(u, satir.get("miktar"))
        if satir.get(alan) not in (None, "") and _ao(satir.get(alan), u.get("ad") or "Adet") != n:
            raise HTTPException(400, f"{u.get('ad', 'Ürün')}: ekran {satir.get(alan)} dedi, birimli miktar {n} — sayfayı yenile")
        return n
    v = satir.get(alan)
    return None if v in (None, "") else _ao(v, u.get("ad") or "Adet")


def tezgahta_sayilir(u: dict) -> bool:
    """PUBLIC — TEK kural: ürün tezgahta (panel açılış/kapanış/devir sayımında) sayılır mı = takip 'sayim' VE 'panelde sayılır'.
    Dalga 4 (F#7): Panel 5 yer, Bar, Yoklama, Gider ayrı yazıyordu; bir kısmı takibe bakmıyordu (ayrışma)."""
    return (u.get("takip") or "sayim") == "sayim" and bool(u.get("panel_sayim"))


_BARDAK_DISI = re.compile(r"kapa[kğ]|çanta|tutucu", re.I)


def bardak_mi(ad) -> bool:
    """PUBLIC — TEK bardak kuralı (sayım formlarında bardaklar ayrı adım): adında 'bardak' var, kapak / çanta / tutucu değil.
    Dalga 4 (F#9): Yoklama devir + panel açılış/kapanış sihirbazı ayrı yazıyordu; panel artık sunucudan 'bardak' bayrağını alır."""
    return bool(re.search("bardak", str(ad or ""), re.I)) and not _BARDAK_DISI.search(str(ad or ""))


def gununde_tuketilir(u: dict) -> bool:
    """PUBLIC — TEK pasta kuralı (sahip P1): katalogda 'gününde tüketilir' işaretli ürün girişte tüketilir — açılmaz, sevk edilmez,
    sayılmaz. Dalga 4 (F#8): Bar ayrıca ADDAN tahmin ediyordu (ikinci kural) — kaldırıldı."""
    return (u or {}).get("takip") == "gununde"


def urun_ad(cur, uid: str) -> Optional[str]:
    return (urun_bilgi(cur, [uid]).get(str(uid)) or {}).get("ad")


def birim_maliyet(urun: dict, fatura_birim_fiyat) -> Optional[Decimal]:
    """PUBLIC: faturadaki birim fiyat → 1 SAYIM biriminin maliyeti (peçete: 0,21 ₺/adet × 50 = 10,50 ₺/paket;
    Z peçete: 917,50 ₺/koli ÷ 12 = 76,46 ₺/paket). Çevrim kuralının TEK yeri."""
    if fatura_birim_fiyat is None:
        return None
    f = Decimal(str(fatura_birim_fiyat))
    if (urun.get("fatura_birim") or urun.get("birim")) == urun.get("birim"):
        return f   # adım 181: fatura sayım biriminde — sayim_ici yalnız giriş çevrimi (tane)
    if urun.get("fatura_ici"):   # 1 fatura birimi (koli …) = N sayım birimi
        return f / int(urun["fatura_ici"])
    return f * int(urun.get("sayim_ici") or 1)   # fatura TANE fiyatı × 1 sayım birimindeki tane


def faturadan_sayima(urun: dict, fatura_adet) -> Decimal:
    """PUBLIC: faturadaki miktar → sayım birimi (60.000 adet peçete = 1.200 paket; 3 koli Z peçete = 36 paket)."""
    if (urun.get("fatura_birim") or urun.get("birim")) == urun.get("birim"):
        return Decimal(str(fatura_adet or 0))
    if urun.get("fatura_ici"):
        return Decimal(str(fatura_adet or 0)) * int(urun["fatura_ici"])
    return Decimal(str(fatura_adet or 0)) / int(urun.get("sayim_ici") or 1)


def _ayni_ad(cur, kategori_id: str, ad: str, haric: Optional[str]) -> None:
    """Aynı kategoride aynı adlı KULLANIMDAKİ ürün (büyük/küçük harf, Türkçe İ/I, boşluk farkı dahil) → 409."""
    cur.execute("SELECT id, ad FROM ey_urun WHERE kategori_id=%s AND aktif", (kategori_id,))
    for r in cur.fetchall() or []:
        if dict(r)["id"] != haric and _n(dict(r)["ad"]) == _n(ad):
            raise HTTPException(409, f"Bu kategoride aynı adlı ürün var: {dict(r)['ad']}")


def _cevrim(birim: str, koli_ici, fatura_birim, sayim_ici, fatura_ici, koli_ad: Optional[str] = None):
    """Sayım / fatura birimi kuralı (tek yer). Döner: (fatura_birim, sayim_ici, fatura_ici).
    adım 181 (Codex 2. tur P1-2/P2-3) — HER fatura birimi için TEK katsayı:
      · fatura = sayım birimi → çevrim yok · fatura = 'adet' (tane faturası) → çevrim = sayim_ici (1 sayım biriminde kaç tane) ŞART
      · fatura = ürünün ambalajı (koli_ad; boşsa 'koli') → çevrim = koli_ici (ayrı fatura_ici girilip farklıysa 400 — iki katsayı olmaz)
      · başka ambalaj → fatura_ici ŞART (fiziksel tane içi onun yerine geçmez)
    sayim_ici her durumda yalnız '1 sayım biriminde kaç tane' (giriş çevrimi) olarak da tutulur."""
    if birim not in BIRIMLER:
        raise HTTPException(400, "Sayım birimi: " + " / ".join(BIRIMLER))
    for v, ad in ((sayim_ici, "1 birimde kaç tane"), (fatura_ici, "Fatura çevrimi")):
        if v is not None and not 2 <= int(v) <= 100000:
            raise HTTPException(400, f"{ad}: 2 ya da daha fazla")
    tane = int(sayim_ici) if sayim_ici and birim != "adet" else None
    if fatura_birim in (None, "", birim):
        return None, tane, None
    if fatura_birim not in FATURA_BIRIMLER:
        raise HTTPException(400, "Faturadaki birim: " + " / ".join(FATURA_BIRIMLER))
    if fatura_birim == "adet":   # fatura TANE fiyatı → 1 sayım biriminde kaç tane ŞART
        if not tane:
            raise HTTPException(400, f"Faturada tane geliyor — '1 {birim} kaç tane' yaz")
        return "adet", tane, None
    if koli_ici and fatura_birim == (koli_ad or "koli"):   # ürünün kendi ambalajı — katsayı koli_ici'den (TEK)
        if fatura_ici and int(fatura_ici) != int(koli_ici):
            raise HTTPException(400, f"Faturadaki {fatura_birim} {fatura_ici} {birim} diyorsun, ambalaj {koli_ici} {birim} — ikisi aynı olmalı")
        return fatura_birim, tane, int(koli_ici)
    if fatura_birim == "koli" and not fatura_ici:
        raise HTTPException(400, f"Faturada koli geliyor — '1 koli kaç {birim}' yaz")
    if not fatura_ici:
        raise HTTPException(400, f"Faturada '{fatura_birim}' geliyor: '1 {fatura_birim} kaç {birim}' yaz")
    return fatura_birim, tane, int(fatura_ici)


def _kdv_koli(kdv_oran, koli_ici) -> None:
    """Codex: HTTP ucu da PUBLIC servis de aynı sınır — KDV yalnız %0/%1/%10/%20, koli 2–10000."""
    if kdv_oran is not None and Decimal(str(kdv_oran)).quantize(Decimal("0.01")) not in KDV_ORANLARI:
        raise HTTPException(400, "KDV oranı: %0 · %1 · %10 · %20")
    if koli_ici is not None and not 2 <= int(koli_ici) <= 10000:
        raise HTTPException(400, "1 koli kaç? (2 ya da daha fazla; koliyle gelmiyorsa boş bırak)")


def _koli_ad_norm(koli_ad) -> Optional[str]:
    """Codex 4. tur P1-1 — ambalaj adı TEK biçim: gönderilmedi / null / boş metin / boşluk = None (hepsi aynı kurala tabi)."""
    if koli_ad is None:
        return None
    return str(koli_ad).strip() or None


def _koli_ad_dogrula(birim: str, koli_ici, koli_ad) -> Optional[str]:
    """adım 181 — ambalaj adı TEK kural (oluşturma + düzeltme): koli içi yoksa ad yok; ad KOLI_ADLARI'ndan ve sayım biriminden farklı."""
    if not koli_ici:
        return None
    ka = koli_ad or "koli"
    if ka not in KOLI_ADLARI:
        raise HTTPException(400, "Ambalaj adı: " + " / ".join(KOLI_ADLARI))
    if ka == birim:
        raise HTTPException(400, f"Ambalaj adı sayım birimiyle aynı olamaz ({birim}) — örn. 1 koli = 12 {birim}")
    return ka


def urun_olustur(cur, kategori_id: str, ad: str, kim: str, koli_ici: Optional[int] = None, kdv_oran=None,
                 aktif: bool = True, birim_teyit: bool = False, birim: str = "adet", fatura_birim: Optional[str] = None,
                 sayim_ici: Optional[int] = None, fatura_ici: Optional[int] = None, takip: str = "sayim",
                 koli_ad: Optional[str] = None) -> dict:
    """PUBLIC servis: yeni ürün + iz. Çağıranın işleminde çalışır (ya tam ya hiç)."""
    _hazirla()
    ad = " ".join(str(ad or "").split())[:120]
    if len(ad) < 2:
        raise HTTPException(400, "Ürün adı en az 2 harf")
    koli_ad = _koli_ad_norm(koli_ad)
    fatura_birim, sayim_ici, fatura_ici = _cevrim(birim, koli_ici, fatura_birim, sayim_ici, fatura_ici, koli_ad)
    if takip not in TAKIPLER:
        raise HTTPException(400, "Takip: " + " / ".join(TAKIPLER))
    _kdv_koli(kdv_oran, koli_ici)
    koli_ad = _koli_ad_dogrula(birim, koli_ici, koli_ad)
    cur.execute("SELECT 1 FROM ey_urun_kategori WHERE id=%s AND aktif FOR SHARE", (kategori_id,))
    if not kategori_id or not cur.fetchone():
        raise HTTPException(400, "Kategori seç")
    cur.execute("SELECT pg_advisory_xact_lock(7012042)")   # eşzamanlı iki ekleme çift ürün açmasın
    _ayni_ad(cur, kategori_id, ad, None)
    cur.execute("SELECT COALESCE(MAX(sira), 0) + 10 AS s FROM ey_urun WHERE kategori_id=%s", (kategori_id,))
    sira = int(dict(cur.fetchone())["s"])
    uid = str(uuid.uuid4())
    cur.execute("""INSERT INTO ey_urun (id, ad, kategori_id, birim, birim_teyit, koli_ici, kdv_oran, aktif, sira, fatura_birim, sayim_ici, fatura_ici, takip, koli_ad)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (uid, ad, kategori_id, birim, bool(birim_teyit), koli_ici, kdv_oran, bool(aktif), sira,
                 fatura_birim, sayim_ici, fatura_ici, takip, koli_ad))
    cur.execute("INSERT INTO ey_urun_iz (id, urun_id, alan, eski, yeni, kim) VALUES (%s,%s,'olusturma',NULL,%s,%s)",
                (str(uuid.uuid4()), uid, json.dumps({"ad": ad, "birim": birim, "koli_ici": koli_ici, "fatura_birim": fatura_birim, "sayim_ici": sayim_ici, "fatura_ici": fatura_ici, "takip": takip, "kdv_oran": None if kdv_oran is None else str(kdv_oran),
                                                     "aktif": bool(aktif)}, ensure_ascii=False), kim))
    return {"id": uid, "ad": ad, "kategori_id": kategori_id}


# ─────────────────────────── UÇLAR ───────────────────────────
@router.get("/katalog")
def katalog_ucu(hepsi: bool = True):
    with db() as (conn, cur):
        k = katalog(cur, hepsi=hepsi)
        cur.execute("SELECT COUNT(*) AS n FROM ey_urun WHERE aktif AND NOT birim_teyit")
        belirsiz = int(dict(cur.fetchone())["n"])
    return {"kategoriler": k, "birim_belirsiz": belirsiz, "birimler": list(BIRIMLER), "fatura_birimleri": list(FATURA_BIRIMLER)}


class KategoriBody(BaseModel):
    ad: str
    emoji: Optional[str] = None
    aktif: bool = True


def _kategori_dogrula(cur, b: KategoriBody, haric: Optional[str]) -> str:
    ad = " ".join(b.ad.split())[:60]
    if len(ad) < 2:
        raise HTTPException(400, "Kategori adı en az 2 harf")
    cur.execute("SELECT id, ad FROM ey_urun_kategori WHERE aktif")
    for r in cur.fetchall() or []:
        if dict(r)["id"] != haric and _n(dict(r)["ad"]) == _n(ad):
            raise HTTPException(409, f"Bu adla kategori var: {dict(r)['ad']}")
    return ad


@router.post("/kategori")
def kategori_ekle(b: KategoriBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    _hazirla()
    with db() as (conn, cur):
        _aktor(cur, x_evvel_oturum)
        cur.execute("SELECT pg_advisory_xact_lock(7012043)")
        ad = _kategori_dogrula(cur, b, None)
        cur.execute("SELECT COALESCE(MAX(sira), 0) + 10 AS s FROM ey_urun_kategori")
        kid = str(uuid.uuid4())
        cur.execute("INSERT INTO ey_urun_kategori (id, ad, emoji, sira, aktif) VALUES (%s,%s,%s,%s,TRUE)",
                    (kid, ad, (b.emoji or "").strip()[:4] or None, int(dict(cur.fetchone())["s"])))
    return {"ok": True, "id": kid, "mesaj": f"{ad} kategorisi eklendi"}


@router.post("/kategori/{kid}")
def kategori_duzelt(kid: str, b: KategoriBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    _hazirla()
    with db() as (conn, cur):
        _aktor(cur, x_evvel_oturum)
        cur.execute("SELECT pg_advisory_xact_lock(7012043)")   # Codex: ekleme ile aynı kilit — iki kategori aynı ada dönmesin
        cur.execute("SELECT 1 FROM ey_urun_kategori WHERE id=%s FOR UPDATE", (kid,))
        if not cur.fetchone():
            raise HTTPException(404, "Kategori bulunamadı")
        ad = _kategori_dogrula(cur, b, kid) if b.aktif else " ".join(b.ad.split())[:60]
        if len(ad) < 2:
            raise HTTPException(400, "Kategori adı en az 2 harf")
        if not b.aktif:
            cur.execute("SELECT COUNT(*) AS n FROM ey_urun WHERE kategori_id=%s AND aktif", (kid,))
            if int(dict(cur.fetchone())["n"]):
                raise HTTPException(409, "Kategoride kullanımdaki ürün var — önce ürünleri taşı ya da pasif yap")
        cur.execute("UPDATE ey_urun_kategori SET ad=%s, emoji=%s, aktif=%s WHERE id=%s", (ad, (b.emoji or "").strip()[:4] or None, b.aktif, kid))
    return {"ok": True, "mesaj": "Kaydedildi"}


class UrunBody(BaseModel):
    ad: str
    kategori_id: str
    birim: str = "adet"
    koli_ici: Optional[int] = None
    kdv_oran: Optional[Decimal] = None     # 0.01 · 0.10 · 0.20
    aktif: bool = True
    fatura_birim: Optional[str] = None     # boş = sayım birimiyle aynı
    sayim_ici: Optional[int] = None        # 1 sayım birimi = N fatura adedi (peçete 1 paket = 50 adet)
    fatura_ici: Optional[int] = None       # 1 fatura birimi = N sayım birimi (Z peçete 1 koli = 12 paket)
    takip: str = "sayim"                   # sayim · acilinca
    panel_sayim: Optional[bool] = None     # açılış / kapanışta sayılır — boş = değiştirme (eski istemciler sıfırlamasın)
    koli_ad: Optional[str] = None          # adım 181: ambalajın adı (koli / fişek / paket / kutu) — boş = değiştirme
    teyit: Optional[bool] = None           # adım 181: "fiziksel birimi gördüm" — yalnız açıkça True gelince teyitli olur
    etiket_duzelt: bool = False            # adım 181: hareketli üründe birim ADINI düzelt (defter zaten bu birimde: Eldiven 'adet' → kutu)
    sebep: Optional[str] = None


def _dogrula(b: UrunBody) -> None:
    if not b.ad.strip():
        raise HTTPException(400, "Ürünün adını yaz")
    if b.birim not in BIRIMLER:
        raise HTTPException(400, "Sayım birimi: " + " / ".join(BIRIMLER))
    if b.koli_ici is not None and not 2 <= int(b.koli_ici) <= 10000:
        raise HTTPException(400, "1 koli kaç adet? (2 ya da daha fazla; koliyle gelmiyorsa boş bırak)")
    _kdv_koli(b.kdv_oran, b.koli_ici)
    b.koli_ad = _koli_ad_norm(b.koli_ad)
    b.fatura_birim, b.sayim_ici, b.fatura_ici = _cevrim(b.birim, b.koli_ici, b.fatura_birim, b.sayim_ici, b.fatura_ici, b.koli_ad)
    if b.takip not in TAKIPLER:
        raise HTTPException(400, "Takip: " + " / ".join(TAKIPLER))


@router.post("")
def urun_ekle(b: UrunBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    _hazirla()
    _dogrula(b)
    with db() as (conn, cur):
        kim = _aktor(cur, x_evvel_oturum)
        r = urun_olustur(cur, b.kategori_id, b.ad, kim, koli_ici=b.koli_ici, kdv_oran=b.kdv_oran, aktif=b.aktif, birim=b.birim,
                         fatura_birim=b.fatura_birim, sayim_ici=b.sayim_ici, fatura_ici=b.fatura_ici, takip=b.takip,
                         birim_teyit=b.teyit is True, koli_ad=b.koli_ad)   # adım 181: yeni ürün yalnız "fiziksel birimi gördüm" ile teyitli
        if b.panel_sayim and b.takip == "sayim":
            cur.execute("UPDATE ey_urun SET panel_sayim=TRUE WHERE id=%s", (r["id"],))
    return {"ok": True, "id": r["id"], "mesaj": f"{r['ad']} eklendi"}


@router.post("/{uid}")
def urun_duzelt(uid: str, b: UrunBody, x_evvel_oturum: Optional[str] = Header(default=None)):
    """Değişen her alan ayrı iz kaydı. Birim teyidi yalnız açık 'teyit' ile (adım 181)."""
    _hazirla()
    with db() as (conn, cur):
        kim = _aktor(cur, x_evvel_oturum)
        cur.execute("SELECT * FROM ey_urun WHERE id=%s FOR UPDATE", (uid,))
        e = cur.fetchone()
        if not e:
            raise HTTPException(404, "Ürün bulunamadı")
        e = dict(e)
        # Codex 3. tur P1-2: istekte ambalaj adı yoksa MEVCUT kayıttan tamamlanır ve tek katsayı kuralı NİHAİ tanım üzerinden yeniden
        # çalışır (yoksa doğrulanan ad ile kaydedilen ad ayrışıyor, aynı fişek için 12 ve 24 kaydedilebiliyordu)
        b.koli_ad = _koli_ad_norm(b.koli_ad)   # Codex 4. tur P1-1: "" de "gönderilmedi" sayılır
        if b.koli_ad is None and b.koli_ici:
            b.koli_ad = e.get("koli_ad")
        _dogrula(b)   # doğrulama NİHAİ tanım üzerinden (ambalaj adı tamamlandıktan sonra)
        cur.execute("SELECT 1 FROM ey_urun_kategori WHERE id=%s AND aktif FOR SHARE", (b.kategori_id,))
        if not cur.fetchone():
            raise HTTPException(400, "Kategori seç")
        koli_ad = _koli_ad_dogrula(b.birim, b.koli_ici, b.koli_ad)   # doğrulanan ad = kaydedilen ad
        yeni = {"ad": " ".join(b.ad.split())[:120], "kategori_id": b.kategori_id, "birim": b.birim, "koli_ici": b.koli_ici,
                "kdv_oran": b.kdv_oran, "aktif": b.aktif, "fatura_birim": b.fatura_birim, "sayim_ici": b.sayim_ici, "fatura_ici": b.fatura_ici, "takip": b.takip,
                "panel_sayim": b.takip == "sayim" and (bool(e.get("panel_sayim")) if b.panel_sayim is None else bool(b.panel_sayim)),
                "koli_ad": koli_ad}

        def _es(a, b_):
            if a is None or b_ is None:
                return a is None and b_ is None
            if isinstance(a, (Decimal, float)) or isinstance(b_, (Decimal, float)):
                return Decimal(str(a)).quantize(Decimal("0.0001")) == Decimal(str(b_)).quantize(Decimal("0.0001"))
            return str(a) == str(b_)
        degisen = [k for k, v in yeni.items() if not _es(e.get(k), v)]
        if b.aktif and ("ad" in degisen or "kategori_id" in degisen or "aktif" in degisen):
            cur.execute("SELECT pg_advisory_xact_lock(7012042)")
            _ayni_ad(cur, b.kategori_id, yeni["ad"], uid)
        # Fable (altyapı #6): BİRİM KİLİDİ — yeni panel ey_urun kimliğiyle hareket yazıyor; hareket görmüş ürünün birim/çevrim
        # alanları değişirse eski adetlerin anlamı kayar → 409. Depo kapalıysa (tak-çıkar) kilit uygulanamaz, sessiz geçilir.
        # sahip 8 Kas ("8oz / 14oz kapak 1 paket = 100 adet, katalogda 50") · Codex L4b: sayim_ici kilit DIŞI — hareketler sayım
        # biriminde (paket) saklanır, sayim_ici gösterimde ("3 paket (300 tane)") ve panel uyarı eşiğinde okunur; birim_maliyet /
        # faturadan_sayima da okur ama çağrısı yok (Codex L6) — çağrı eklenirse bu kilit yeniden düşünülür. Eski adet kaymaz.
        # degisen = _dogrula SONRASI gerçek fark → aynı istekte birim / koli / fatura alanı değişirse kilit yine çalışır. İz ey_urun_iz'de.
        # adım 175 (sahip 14 Ara "bardak 50, su 12"): koli_ici de kilit DIŞI — hareketler sayım biriminde (adet) saklanır, koli içi
        # yalnız ekran yardımcısı (sipariş / teslim '+1 koli') ve unutulan ürün aç önerisi; eski adetlerin anlamı değişmez.
        birim_alanlari = {"birim", "fatura_ici", "fatura_birim"}
        # fatura ürünün AMBALAJIYSA (koli · ya da koli_ad: fişek / paket / kutu) koli_ici fiyat çevrimidir (_cevrim) → kilitli kalır
        # (Codex 3. tur N8: fatura 'fişek' = ambalaj iken hareketli üründe koli içi 12 → 10 değişebiliyordu)
        if {"koli", e.get("koli_ad"), yeni.get("koli_ad")} & ({e.get("fatura_birim"), yeni.get("fatura_birim")} - {None}):
            birim_alanlari.add("koli_ici")
        # adım 175f: paket ↔ fişek YALNIZ AD değişikliği (aynı paket içi tane) — eski adetlerin anlamı aynı, kilit dışı
        if {e.get("birim"), yeni["birim"]} == {"paket", "fişek"} and "sayim_ici" not in degisen:
            birim_alanlari.discard("birim")
            if {e.get("fatura_birim"), yeni.get("fatura_birim")} <= {"paket", "fişek", None}:
                birim_alanlari.discard("fatura_birim")
        # adım 181 (sahip 19 Ara): ETİKET DÜZELTME — defterdeki sayılar zaten yeni birimde (Eldiven: '1 adet' hep 1 KUTU idi; fiyat kutu
        # fiyatı). Yalnız birimin ADI değişir, sayı değişmez → eski adetlerin anlamı kaymaz. Sebep zorunlu, iz yazılır.
        etiket = bool(b.etiket_duzelt) and "birim" in degisen
        if etiket:
            if len((b.sebep or "").strip()) < 5:
                raise HTTPException(400, "Etiket düzeltme: sebep yaz (örn. 'defter zaten kutu sayıyordu')")
            if {"fatura_ici"} & set(degisen):
                raise HTTPException(409, "Etiket düzeltmede fatura çevrimi aynı istekte değişmez — önce birimi, sonra çevrimi düzelt")
            birim_alanlari.discard("birim")
            # Codex P2-5: fatura YALNIZ "sayım birimiyle aynı" hâlini koruyorsa (eski fatura = eski birim → yeni fatura = yeni birim) serbest;
            # fatura çevrimini değiştiren istek ayrı işlem (kilit aynen)
            if e.get("fatura_birim") in (None, e.get("birim")) and yeni.get("fatura_birim") in (None, b.birim):
                birim_alanlari.discard("fatura_birim")
        if birim_alanlari & set(degisen):
            try:
                from evvel_yeni_moduller import acik as _acik
                hareketli = False
                if _acik("depo"):   # Fable: depo kapalıysa (tak-çıkar) gerçekten atla
                    from evvel_yeni_depo_api import urun_hareketi_var
                    hareketli = urun_hareketi_var(cur, uid)
            except HTTPException:
                raise
            except Exception:  # noqa: BLE001 — adım 181: doğrulanamıyorsa KAPALI kal (eskiden sessizce izin veriyordu)
                log.warning("urun: hareket kontrolü okunamadı — birim değişikliği engellendi", exc_info=True)
                raise HTTPException(503, "Ürünün stok hareketi doğrulanamadı — birim şu an değiştirilemez, sonra dene")
            if hareketli:
                raise HTTPException(409, "Bu ürünün stok hareketi var — birimi / koli içeriği değiştirilemez. Yeni ürün aç, bunu pasifleştir.")
        # adım 181: birim teyidi GERÇEK — yalnız "fiziksel birimi gördüm" (teyit=True) ile; birim / çevrim değişince teyit düşer
        if b.teyit is not None:
            teyit = bool(b.teyit)
        elif {"birim", "sayim_ici", "koli_ici", "koli_ad", "fatura_birim", "fatura_ici"} & set(degisen):
            teyit = False
        else:
            teyit = bool(e["birim_teyit"])
        if not degisen and teyit == bool(e["birim_teyit"]):
            return {"ok": True, "mesaj": "Değişiklik yok"}
        cur.execute("""UPDATE ey_urun SET ad=%s, kategori_id=%s, birim=%s, birim_teyit=%s, koli_ici=%s, kdv_oran=%s, aktif=%s,
                              fatura_birim=%s, sayim_ici=%s, fatura_ici=%s, takip=%s, panel_sayim=%s, koli_ad=%s WHERE id=%s""",
                    (yeni["ad"], b.kategori_id, b.birim, teyit, b.koli_ici, b.kdv_oran, b.aktif, b.fatura_birim, b.sayim_ici, b.fatura_ici, b.takip,
                     yeni["panel_sayim"], koli_ad, uid))
        if etiket:
            cur.execute("INSERT INTO ey_urun_iz (id, urun_id, alan, eski, yeni, kim) VALUES (%s,%s,'etiket_duzelt',%s,%s,%s)",
                        (str(uuid.uuid4()), uid, e.get("birim"), f"{b.birim} · {(b.sebep or '').strip()[:200]}", kim))
        for k in degisen + (["birim_teyit"] if teyit != bool(e["birim_teyit"]) else []):
            cur.execute("INSERT INTO ey_urun_iz (id, urun_id, alan, eski, yeni, kim) VALUES (%s,%s,%s,%s,%s,%s)",
                        (str(uuid.uuid4()), uid, k, None if e.get(k) is None else str(e.get(k)),
                         str(teyit).upper() if k == "birim_teyit" else (None if yeni.get(k) is None else str(yeni.get(k))), kim))
    return {"ok": True, "mesaj": "Kaydedildi" + (" (birim teyit edildi)" if teyit and not e["birim_teyit"] else
                                                   " — birim teyidi bekliyor" if not teyit else "")}


@router.get("/{uid}/iz")
def urun_iz(uid: str):
    _hazirla()
    with db() as (conn, cur):
        cur.execute("SELECT alan, eski, yeni, kim, zaman FROM ey_urun_iz WHERE urun_id=%s ORDER BY zaman DESC, alan", (uid,))
        return {"iz": [{**dict(r), "zaman": str(dict(r)["zaman"])[:16]} for r in cur.fetchall() or []]}


def _bekleyen(cur, baglam: dict) -> list:
    """Bekleyen işler › Tedarik & depo: birimi teyit edilmemiş aktif ürünler (tek satır)."""
    _hazirla()
    cur.execute("SELECT COUNT(*) AS n FROM ey_urun WHERE aktif AND NOT birim_teyit")
    n = int(dict(cur.fetchone())["n"])
    if not n:
        return []
    from evvel_yeni_cekirdek import bugun
    return [{"tur": "urun_birim", "genel": True, "grup": "tedarik", "id": "urun_birim", "tarih": bugun().isoformat(),
             "etiket": "📚 Birim teyidi", "ad": f"{n} üründe birim teyit edilmedi",
             "alt": "Ürünler'de ürünü aç: personel neyi sayar (tane / paket / kutu), 1 pakette kaç tane, koli adı — 'gördüm, doğru' işaretle",
             "sayfa": "urunler", "dugme": "Ürünler"}]


bekleyen_is_kaydet("urun_birim", _bekleyen)
