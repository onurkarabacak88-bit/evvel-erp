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
