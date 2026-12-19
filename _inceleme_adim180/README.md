# Adım 180 — Ürün Aç / "ürün aç girilmemiş" simülasyonları (yalnız inceleme dalı)

Gerçek fonksiyonlar (`_bar_yeni`, `ac_eksik_listesi`, `_ac_eksik_isleri`, `ac_eksik_dus_yaz`, `ac_eksik_yoksay`, `urun_ac`,
`urun_ac_retleri`) sahte veritabanıyla çalıştırılır; her senaryo ESKİ (5b1443ae) ↔ YENİ kodla yan yana.

```bash
pip install fastapi pydantic psycopg2-binary
mkdir -p /tmp/eski && for f in evvel_yeni_bar_api.py evvel_yeni_panel_api.py; do git show 5b1443ae:$f > /tmp/eski/$f; done
python3 _inceleme_adim180/tam_sim.py                 # A: bar hesabı 18 senaryo · B: merkez listesi/öneri/soru · D: ay taraması
python3 _inceleme_adim180/tam_sim2.py                # B6-B7: Bekleyen işler, 'Kontrol ettim' / 'Sayım hatası' anahtarları, düşüm ucu
PANEL=eski python3 _inceleme_adim180/senaryo_urunac2.py ; python3 _inceleme_adim180/senaryo_urunac2.py   # C: Ürün Aç ucu, 13 yol
# E: gerçek PostgreSQL gerekir (PGHOST/PGPORT, varsayılan /tmp/pgsim:55432, kullanıcı postgres)
python3 -I _inceleme_adim180/sim_pg_retler.py
```
Bu klasör `main`'e gitmez.

## 2. tur (Codex 2. tur bulguları)
```bash
python3 _inceleme_adim180/tur2_sim.py      # X1 (gece kayıp + doğrulanmış düşüm), X7, X8, X14b/c, P2-4 karma metin, P1-1 yetki
python3 -I _inceleme_adim180/tur2_pg.py    # X18–X27 + savepoint (personel tablosu yokken işlem zehirlenmez) — gerçek PostgreSQL
node _inceleme_adim180/tur2_js.mjs         # X28: koli düğmesi GERÇEK adetAyarla ile (npm ci gerekir)
```

## 3.–4. tur → 5. turda SADELEŞTİRİLDİ
"Sabah sayımı doğruydu" işareti (3. tur) ve karar tablosu (4. tur) her Codex turunda yeni altyapı riski açtı (5. tur: tablo hazırlığı
rollback, okunamazsa stok yazımı, işaret sonrası ayrı bağlantı). KALDIRILDI. Sabah sayımı şüphesi yalnız BİLGİ kartı ("Kontrol ettim");
gerçek gece kaybı + girilmemiş koli → fark sahibin kuralıyla depo sayımında (Codex 4. tur 6.1: B7 uzlaşıyor). tur3/tur4 testleri silindi.

## 5. tur (sade sürüm)
- Kararlar (Sayım hatası · 'ss:' Kontrol ettim) ortak ayar listesinde: okuma savepoint içinde, okunamazsa 503 (eksik kararla stok yazılmaz);
  yazma ayar başına işlem kilidi + kilit altında yeniden okuma (eşzamanlı kayıp yok); temizlik TARİHLE (120 gün), alfabetik kesme yok.
- Düşüm ucu korumaları: beklenen_eksik / beklenen_oneri (eski ekran 409), kaldırılan tur='sayim' 409, eski ':ss' hareketi 'yapıldı'.
- YENİ: POST /bar/ac-eksik/dus-geri-al {sube_id, gun, urun_id, sebep} — merkezin ürün aç düzeltmesini aynı bag ile iptal (iz kalır,
  sonradan sayılan satır kalır). Yetki depo.sayim.islem. Zafer su 17.12 (eski kodun '3 fazla → 12 düş' kararı) yayından sonra bununla geri alınacak.
```bash
python3 _inceleme_adim180/tur5_sim.py      # S1–S4 + Z1–Z4 (Zafer su 17.12: geri al → gün 'sabah sayımı eksik?' kartı, düşüm önerisi yok)
python3 -I _inceleme_adim180/tur5_pg.py    # gerçek PostgreSQL: ayar listesi (2500 karar, eşzamanlı, tarih temizliği, 503) + gerçek hareket_iptal
python3 -I _inceleme_adim180/tur6_pg.py    # gerçek PostgreSQL: tutar eşiği (toplu fiyat) + Tema Eldiven düzeltmesi (ac 100→1, sayım +99→0)
python3 -I _inceleme_adim180/tur6b_pg.py   # gerçek PostgreSQL: geri al sonrası yeniden düşüm (kuşak g1/g2), düş ↔ Sayım hatası yarışı, bozuk karar tipi 503
```
