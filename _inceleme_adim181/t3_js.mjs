// ADIM 181 · ekran yardımcıları (utils/miktar.js) — gösterim toplamı sunucu çevrimiyle AYNI sonucu vermeli (kaydedilen sayı sunucunun)
import { parcalar, toplamGoster, gecersizMi, girisler, kayipBirimler } from '../src/utils/miktar.js';
let ok = 0, bad = 0;
const t = (ad, k) => { if (k) { ok++; console.log('✅', ad); } else { bad++; console.log('❌', ad); } };
const kapak = { birim: 'fişek', girisler: [{ kod: 'fişek', ad: 'fişek', carpan: 1, bolen: 1 }, { kod: 'tane', ad: 'tane', carpan: 1, bolen: 100 }] };
const bardak = { birim: 'adet', girisler: [{ kod: 'adet', ad: 'adet', carpan: 1, bolen: 1 }, { kod: 'fişek', ad: 'fişek', carpan: 50, bolen: 1 }] };
t('17400 tane = 174 fişek (tam)', JSON.stringify(toplamGoster(kapak, { tane: '17400' })) === JSON.stringify({ tam: true, deger: 174 }));
t('250 tane = 2,5 (tam değil)', toplamGoster(kapak, { tane: '250' }).tam === false);
t('3 fişek + 12 adet bardak = 162', toplamGoster(bardak, { fişek: '3', adet: '12' }).deger === 162);
t('boş → parça yok', parcalar(bardak, { adet: '' }) === null);
t('0 yazmak sayılır (elde yok)', JSON.stringify(parcalar(bardak, { adet: '0' })) === JSON.stringify([{ birim: 'adet', adet: 0 }]));
t('harf → geçersiz', gecersizMi(bardak, { adet: '1a' }) === true);
t('girisler yoksa yalnız sayım birimi', girisler({ birim: 'kutu' }).length === 1 && girisler({ birim: 'kutu' })[0].kod === 'kutu');
const pecYeni = { birim: 'paket', girisler: [{ kod: 'paket', ad: 'paket', carpan: 1, bolen: 1 }] };   // tane kaldırıldı
t('Codex 2. tur P1-1: eski taslak 1 paket + 100 tane, tane kalktı → kayıp + geçersiz (gönderilmez)', kayipBirimler(pecYeni, { paket: '1', tane: '100' })[0] === 'tane' && gecersizMi(pecYeni, { paket: '1', tane: '100' }));
t('kayıp birimde 0 / boş sorun değil', !gecersizMi(pecYeni, { paket: '1', tane: '' }) && !gecersizMi(pecYeni, { paket: '1', tane: '0' }));
t('P3-1: 10 haneli giriş kırpılmaz, geçersiz', gecersizMi(pecYeni, { paket: '0000000012' }));
console.log(`SONUÇ: ${bad ? `${bad} BAŞARISIZ` : 'HEPSİ GEÇTİ'} (${ok})`);
