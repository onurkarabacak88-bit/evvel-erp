// ADIM 181 · ortak panel yardımcıları GERÇEK kodla (esbuild paketi) — Codex 3. tur P1-1: birimAciklama yorum satırı hatası (tam is not defined)
// Çalıştır: npx esbuild src/pages/subepanel/ortak.jsx --bundle --format=esm --platform=node --outfile=/tmp/ortak_test.mjs --loader:.jpg=empty --loader:.png=empty --jsx=automatic --define:import.meta.env={\"VITE_API_URL\":\"\"} && node _inceleme_adim181/t6_js.mjs
const O = await import('/tmp/ortak_test.mjs');
let ok = 0, bad = 0;
const t = (ad, k, b = '') => { if (k) { ok++; console.log('✅', ad, b); } else { bad++; console.log('❌', ad, b); } };
const dene = (f) => { try { return f(); } catch (e) { return `HATA ${e.message}`; } };
const su = { birim: 'adet', koli_ici: 12, koli_ad: 'koli' };
t('Z1 su 1 adet: hata yok, boş', dene(() => O.birimAciklama(su, 1)) === '', dene(() => O.birimAciklama(su, 1)));
t('Z2 su 12 = 1 koli', dene(() => O.birimAciklama(su, 12)) === '12 adet = 1 koli', dene(() => O.birimAciklama(su, 12)));
t('Z3 su 14 = 1 koli + 2 tane', dene(() => O.birimAciklama(su, 14)) === '14 adet = 1 koli + 2 tane');
t('Z4 şeker k5000 koli', dene(() => O.birimAciklama({ birim: 'adet', koli_ici: 5000, koli_ad: 'koli' }, 5000)) === '5000 adet = 1 koli');
t('Z5 maden suyu k6 koli', dene(() => O.birimAciklama({ birim: 'adet', koli_ici: 6, koli_ad: 'koli' }, 6)) === '6 adet = 1 koli');
t('Z6 bardak k50 fişek', dene(() => O.birimAciklama({ birim: 'adet', koli_ici: 50, koli_ad: 'fişek' }, 50)) === '50 adet = 1 fişek');
t('Z15 Z Peçete 12 paket', dene(() => O.birimAciklama({ birim: 'paket', koli_ici: 12, koli_ad: 'koli' }, 12)) === '12 paket = 1 koli');
t('Z16 Z Peçete 14 paket', dene(() => O.birimAciklama({ birim: 'paket', koli_ici: 12, koli_ad: 'koli' }, 14)) === '14 paket = 1 koli + 2 paket');
t('paket ×50: 3 paket = 150 tane', dene(() => O.birimAciklama({ birim: 'paket', sayim_ici: 50 }, 3)) === '3 paket = 150 tane');
const pec = { id: 'p', birim: 'paket', girisler: [{ kod: 'paket', ad: 'paket', carpan: 1, bolen: 1 }, { kod: 'tane', ad: 'tane', carpan: 1, bolen: 50 }] };
t('secilenBirim: seçilmemiş → sayım birimi · kayıp → null', O.secilenBirim(pec) === 'paket' && O.secilenBirim(pec, 'koli') === null && O.birimKayip(pec, 'koli'));
t('kalemSatir: 100 tane', JSON.stringify(O.kalemSatir(pec, 100, 'tane')) === JSON.stringify({ urun_id: 'p', miktar: [{ birim: 'tane', adet: 100 }] }));
t('sayimKarsiligi: 100 tane = 2 · 30 tane = null', O.sayimKarsiligi(pec, 100, 'tane') === 2 && O.sayimKarsiligi(pec, 30, 'tane') === null);
console.log(`SONUÇ: ${bad ? `${bad} BAŞARISIZ` : 'HEPSİ GEÇTİ'} (${ok})`);
