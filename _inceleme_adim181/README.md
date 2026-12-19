# Adım 181 — Birim karışıklığının kök çözümü (sahip 19 Ara 2026)

Sahip: "bütün birim karışıklığına semptom yaması değil kök çözüm; çoğu üründe sorun yok, sorunlu olanları bulalım."

## Kök sebep (Claude + Codex bağımsız, aynı sonuç)
1. Ekran yalnız SAYI gönderiyordu, sunucu o sayıyı her zaman sayım birimi sanıyordu. Merkez Depo sayım kutusunda her üründe "adet" yazıyordu
   (Tema 18.12 Plastik Kapak 17.400 TANE → 17.400 FİŞEK).
2. Katalogdaki çevrim bilgisi (sayim_ici, birim_maliyet, faturadan_sayima) hiçbir giriş yolunda kullanılmıyordu; fatura fiyatı çevrilmeden öğreniliyordu
   (Baskılı Peçete 0,25 ₺ tane ↔ 12,60 ₺ paket; Pipet 0,60 ↔ 51 ₺).
3. "birim_teyit" hiçbir şeyi denetlemiyordu (kaydedince kendiliğinden TRUE).
4. Ambalaj adı sayıdan tahmin ediliyordu (koli_ici 50 → "fişek", 6 → "paket").

## Çözüm
- **TEK çevrim** `evvel_yeni_urun_api.miktar_cevir(u, [{birim, adet}])` — sayım birimi ×1 · `tane` ÷ sayim_ici · ambalaj (koli_ad) × koli_ici.
  Tam sayım birimi etmeyen giriş 400 (sessiz yuvarlama yok). `girdi_birimleri(u)` ürünün kabul ettiği birimler (ekrana sunucudan gider).
- **Bütün giriş yolları birimli**: merkez sayım/açılış + şube istenen sayım + telefon tam sayım (hepsi `sayim_yaz` ya da gönderimde çevrim),
  Ürün Aç / Fire / Tedarikçi teslim (`_kalemler`), Depodan Gelen, Sipariş (`_birimli`), merkez Sevk (`sevk_yaz`), fatura fiyatı (`kalem_fiyat_yaz.fiyat_birimi`).
  Eski istemci (yalnız sayı) = sayım birimi (geçiş); ikisi birden gelip tutmazsa 400. Personelin yazdığı hâl `giris` olarak iz kalır.
- **Katalog**: `koli_ad` (ambalajın adı, sürüm 6 geçişi bardaklar → fişek), `sayim_ici` = 1 sayım biriminde kaç TANE (fatura aynı birimde olsa da),
  gerçek teyit ("gördüm, doğru" ile; birim/çevrim değişince düşer; yeni ürün teyitsiz), **etiket düzeltme** (hareketli üründe yalnız birimin ADI —
  defter zaten o birimdeyse; sebep zorunlu, iz), birim kilidi artık doğrulanamazsa KAPALI (503).
- **Ekranlar**: `components/MiktarGir.jsx` (her kutunun yanında birim adı) · panel `BirimSecici` (fişek | tane · koli | adet) · Ürünler formu.

## Simülasyon (gerçek PostgreSQL 16)
```
python3 -I _inceleme_adim181/t1_pg.py   # katalog (teyit, koli_ad geçişi, etiket düzeltme, kilit) + birimli sayım (Tema 17.400 tane → 174)
python3 -I _inceleme_adim181/t2_pg.py   # Ürün Aç/Fire kalemleri, sipariş, sevk, fatura fiyatı tane/koli → paket
python3 -I _inceleme_adim181/t4_pg.py   # Codex 1. tur: kesir/bool, üst sınır, çelişen ikili, katalog kilidi (iki bağlantı), son yazım girişten, fatura/tane, teyit
python3 -I _inceleme_adim181/t5_pg.py   # Codex 2. tur: tek katsayı (ambalaj = fatura), başka ambalaj faturası, fiyat yazımı kilidi, açık görev güncel katalog
python3 -I _inceleme_adim181/t7_pg.py   # Codex 3. tur: eksik alanlı güncellemede tek katsayı, hareketli üründe ambalaj = fatura kilidi, tek 'tane'
npx esbuild src/pages/subepanel/ortak.jsx --bundle --format=esm --platform=node --outfile=/tmp/ortak_test.mjs --loader:.jpg=empty --loader:.png=empty --jsx=automatic --define:import.meta.env='{"VITE_API_URL":""}' && node _inceleme_adim181/t6_js.mjs   # ortak panel yardımcıları GERÇEK kodla
node _inceleme_adim181/t3_js.mjs        # ekran yardımcıları
```
Adım 180 takımı da yeniden koştu (gerileme yok).

## Sahip cevapları (ambalaj)
Pipet: PAKET girilir (iç adet yazılmadı) · Filtre Kağıdı: PAKET, 1 paket = 250 · Baskılı Şeker: tane, koli 5000 (açık koli tam sayılamaz) ·
Zımba Teli: kutu · Z Peçete: paket (koli önemsiz) · Elmalı Tart / Çember Cookie: dilim · 8oz Bardak: fişek 50 doğru · Limonata: adet (koli 12) ·
Sade Maden Suyu: koli 6 · Köpük Sabun: bazen bidon bazen şişe · Melisa: farklı paket boyları. Cevapsız: Bardak Çantası, POS Kağıdı, Tuvalet Kağıdı,
Ahşap Karıştırıcı, Kalem.
