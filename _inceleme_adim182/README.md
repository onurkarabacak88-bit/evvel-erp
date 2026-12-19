# ADIM 182 — Ürün fiyatlarında "🧾 faturayı gör" (sahip 19 Ara)
Sahip: "ürün fiyatlarında ürüne bastığımda son fiyatları görüyorum, orada fatura işareti var ama tıklattığımda faturayı göstermeli".

Değişen:
- evvel_yeni_toptanci_api.py · fiyat_izi: her değişim ve kayıt satırına `teslim_id` (kaynak metninden — 'fatura · teslim …' / 'kesin tutar · teslim …',
  tek regex `_kaynak_teslim`) ve `belge_sayi` (o teslimin iptal edilmemiş fatura sayfası). Fiyat değerleri değişmez; yalnız okuma.
- ToptanciModulu.jsx · FiyatIzi: faturası olan satırda "🧾 faturayı gör" → mevcut FaturaGorsel (sayfa / yakınlaştır / döndür) ayrı pencerede.
  Faturası yoksa eski "🧾 fatura" yazısı kalır. "Bütün kayıtlar"da da bağlantı.
- AyTakvim.jsx · ortak Pencere: iç içe pencerede Esc yalnız EN ÜSTTEKİNİ kapatır.
- Yetki: mevcut uçlar (fiyat geçmişi, teslim/belgeler, belge) — hepsi merkez_aktor; yeni uç yok.

Testler:
python3 -I _inceleme_adim182/t1_pg.py      # F1–F7 sunucu (gerçek PostgreSQL)
npx esbuild _inceleme_adim182/t2_giris.jsx --bundle --format=esm --platform=node --outfile=/tmp/t2_bundle.mjs --loader:.jpg=empty --loader:.png=empty --jsx=automatic --define:import.meta.env='{"VITE_API_URL":""}' --define:process.env.NODE_ENV='"development"' && node _inceleme_adim182/t2_js.mjs   # F8–F17 GERÇEK FiyatIzi + Pencere, jsdom (npm i jsdom@24 /tmp/domtest)
Adım 181 ve 180 takımları aynen geçer.

## 2. TUR — Codex 1. tur (477d7502) bulguları
P1-1 fatura uçları ayrı izin (toptanci.liste): yetki.yol_izinli (istek_karari ile AYNI _karar, gözlem sayacına yazmaz) → fiyat izi
     `belge_gorur`; izni yoksa düğme / bağlantı yok, "🧾 fatura" yazısı kalır; okunamazsa False · t1 X1a–X1i
P2-1 FaturaGorsel: liste ve dosya için ayrı durum — 403 "görme iznin yok" (yeniden dene yok), ağ / 5xx "yeniden dene", dosya 404
     "listeyi yenile"; boş liste yalnız GERÇEKTEN boşsa "eklenmemiş" · apiBlob hata kodunu taşır · t2 X2–X5
P2-2 Esc: TEK yığın (utils/escYigini · useEscKapat) — Pencere VE Çekmece açılış sırasıyla; Esc yalnız en son açılanı kapatır;
     sor() yakalama evresinde önce (değişmedi) · t2 X6 (iki sıra) + yığın sızıntısı
P2-3 PDF: yakınlaştır / döndür gizli (PDF'in kendi araçları), "↗ Yeni sekmede aç" · t2 X7
P3-1 "Belge i/n" (dosya sayısı; PDF içi sayfa değil) · t2 X8 (6 belge, PDF + görsel)
t1 16 · t2 25 · adım 181 (82) ve 180 takımı aynen — ❌ 0
