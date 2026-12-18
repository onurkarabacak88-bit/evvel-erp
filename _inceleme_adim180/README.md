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

## 3. tur (Codex 3. tur — ikinci düşüm yolu kaldırıldı)
"Personel doğruladı · N düş" (':ss' bag) KALDIRILDI. Yerine "Sabah sayımı doğruydu" = stoka DOKUNMAYAN işaret ('ssd:' anahtarı);
işaretli gün/üründe sabah sayımı kuralı uygulanmaz → fark NORMAL 'Ürün aç girilmemiş' satırına döner → TEK düşüm yolu
(depo sayımı koruması, yapıldı kontrolü, koli kuralı). O gün düşüm zaten yapıldıysa işaret verilmez (kilit altında 409).
Düşümde `beklenen_eksik`: ekranın gördüğü eksik değiştiyse 409 (eski ekran kararı yazılmaz; göndermeyen eski istemci yine çalışır).
```bash
python3 _inceleme_adim180/tur3_sim.py      # Y1–Y18 + N1/N2: her işlemden sonra hareket deftere eklenir, hesap yenilenir, TOPLAMLAR doğrulanır
```

## 4. tur (Codex 4. tur — kararlar ayrı satır)
Merkez kararları (Sayım hatası · Kontrol ettim · Sabah sayımı doğruydu) artık `ey_bar_ac_karar` tablosunda TEK SATIR (PK, ON CONFLICT):
2000 kesmesi ve eşzamanlı kayıp yok; eski ayar listesi okunmaya devam eder. "Sabah sayımı işaretini geri al" (düşüm yoksa).
Sayım hatası ile kapatılmış satırda sabah işareti açıkça 409. Kaldırılan tur='sayim' düşüm isteği 409. `beklenen_oneri`. Eski ':ss' hareketi 'yapıldı'.
```bash
python3 _inceleme_adim180/tur4_sim.py        # Z4, Z5, Z5b, P3-2, Z10, Z14, Z8/Z9
python3 -I _inceleme_adim180/tur4_pg.py      # gerçek PostgreSQL: 2000 eski karar, eşzamanlı yazım (iki bağlantı), geri al / yeniden, savepoint
```
