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
