// 📦 MİKTAR — TEK yer (adım 149, Fable L4b; adım 181 birimli giriş): panel (subepanel/ortak.jsx yeniden dışa verir) ve merkez (Depo)
// aynısını kullanır. ÇEVRİM SUNUCUDA (urun_api.miktar_cevir): ekran yalnız {birim, adet} parçalarını gönderir; buradaki toplam
// YALNIZ göstermek / uyarı eşiğini karşılaştırmak içindir — kaydedilen sayı her zaman sunucunun hesabıdır.

// "2 paket (100 tane)" · adet biriminde "5 adet". u = {birim, sayim_ici} (sunucudan; ekran tahmin etmez).
export const miktarYazi = (n, u) => {
  const b = u?.birim || 'adet';
  if (b === 'adet') return `${n} adet`;
  return `${n} ${b}${u?.sayim_ici ? ` (${n * u.sayim_ici} tane)` : ''}`;
};

// Ürünün kabul ettiği giriş birimleri [{kod, ad, carpan, bolen}] — SUNUCUDAN gelir (urun_api.girdi_birimleri). Eski yanıtlarda
// alan yoksa yalnız sayım birimi (ekran kural uydurmaz; sunucu zaten tek birimi kabul eder).
export const girisler = (u) => (Array.isArray(u?.girisler) && u.girisler.length
  ? u.girisler
  : [{ kod: u?.birim || 'adet', ad: u?.birim || 'adet', carpan: 1, bolen: 1 }]);

const tamSayi = (v) => { const s = String(v ?? '').trim(); return /^\d+$/.test(s) ? Number(s) : null; };

// deger = {kod: '3', tane: '20'} → sunucuya gidecek [{birim, adet}] (boşlar atılır). Hiç dolu yoksa null (= sayılmadı).
export const parcalar = (u, deger) => {
  const p = [];
  for (const g of girisler(u)) {
    const n = tamSayi(deger?.[g.kod]);
    if (n !== null) p.push({ birim: g.kod, adet: n });
  }
  return p.length ? p : null;
};

// Katalogdan kalkmış bir birimde DOLU değer (eski taslak: "1 paket + 100 tane", sonra tane kaldırıldı) — sessizce atılmaz (Codex 2. tur P1-1)
export const kayipBirimler = (u, deger) => {
  const var_ = new Set(girisler(u).map((g) => g.kod));
  return Object.entries(deger || {}).filter(([k, v]) => !var_.has(k) && String(v ?? '').trim() !== '' && String(v).trim() !== '0').map(([k]) => k);
};
// Geçersiz yazım (harf, eksi, kesir, çok uzun) ya da kayıp birim var mı — gönderimden önce yakalanır.
export const gecersizMi = (u, deger) => kayipBirimler(u, deger).length > 0 || girisler(u).some((g) => {
  const s = String(deger?.[g.kod] ?? '').trim();
  return s !== '' && (tamSayi(s) === null || s.length > 9);
});

// GÖSTERİM toplamı (sayım biriminde). Tam karşılığı yoksa {tam: false}. Kaydedilen sayı DEĞİL — sunucu yeniden hesaplar.
export const toplamGoster = (u, deger) => {
  const p = parcalar(u, deger);
  if (!p) return null;
  const tan = Object.fromEntries(girisler(u).map((g) => [g.kod, g]));
  let pay = 0; let payda = 1;
  for (const x of p) { const g = tan[x.birim]; pay = pay * g.bolen + x.adet * g.carpan * payda; payda *= g.bolen; }
  return pay % payda ? { tam: false, deger: pay / payda } : { tam: true, deger: pay / payda };
};

// Tek birimli mi (yalnız sayım birimi) — eski sade kutu yeter.
export const tekBirim = (u) => girisler(u).length === 1;
