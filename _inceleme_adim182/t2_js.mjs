// ADIM 182 — fiyat izinde "🧾 faturayı gör": GERÇEK FiyatIzi + ortak Pencere, jsdom'da (sahte sunucu).
// derle: npx esbuild _inceleme_adim182/t2_giris.jsx --bundle --format=esm --platform=node --outfile=/tmp/t2_bundle.mjs --loader:.jpg=empty --loader:.png=empty --jsx=automatic --define:import.meta.env='{"VITE_API_URL":""}' --define:process.env.NODE_ENV='"development"'
// çalıştır: NODE_PATH=/tmp/domtest/node_modules node _inceleme_adim182/t2_js.mjs
import { createRequire } from 'module';
const require = createRequire('/tmp/domtest/');
const { JSDOM } = require('jsdom');
const dom = new JSDOM('<!doctype html><div id="k"></div>', { url: 'http://x/' });
Object.assign(globalThis, { window: dom.window, document: dom.window.document, HTMLElement: dom.window.HTMLElement,
  localStorage: dom.window.localStorage, KeyboardEvent: dom.window.KeyboardEvent, IS_REACT_ACT_ENVIRONMENT: true });
URL.createObjectURL = () => 'blob:x'; URL.revokeObjectURL = () => {};
const istek = [];
const IZ = { urun_id: 'u1', guncel: 12.01, guncel_kaynak: 'toptancı', guncel_tarih: '2026-11-13',
  degisimler: [
    { tarih: '2026-10-01', seri: 'elle', onceki: null, yeni: 12.2, fark: null, yuzde: null, kaynak: 'ilk kopya', teslim_id: null, belge_sayi: 0 },
    { tarih: '2026-11-13', seri: 'fethi', onceki: 12.2, yeni: 12.01, fark: -0.19, yuzde: -1.6, kaynak: 'fatura · teslim tt-bbb · Metro', teslim_id: 'tt-bbb', belge_sayi: 2 },
    { tarih: '2026-12-01', seri: 'fethi', onceki: 12.01, yeni: 12.5, fark: 0.49, yuzde: 4.1, kaynak: 'fatura · teslim tt-ccc', teslim_id: 'tt-ccc', belge_sayi: 0 }],
  satirlar: [{ tarih: '2026-11-13', birim: 12.01, tur: 'toptanci', kaynak: 'fatura · teslim tt-bbb', toptanci: 'fethi', zaman: 'z', iptal: null, teslim_id: 'tt-bbb', belge_sayi: 2 }],
  toptancilar: [] };
globalThis.fetch = async (u) => { istek.push(u);
  if (u.includes('/gecmis')) return new Response(JSON.stringify(IZ), { status: 200, headers: { 'Content-Type': 'application/json' } });
  if (u.includes('/belgeler')) return new Response(JSON.stringify({ sayfalar: [{ id: 'b1', sayfa: 1, mime: 'image/jpeg' }, { id: 'b2', sayfa: 2, mime: 'image/jpeg' }] }), { status: 200, headers: { 'Content-Type': 'application/json' } });
  if (u.includes('/belge/')) return new Response(new Uint8Array([1, 2, 3]), { status: 200 });
  return new Response('{}', { status: 404 }); };
const { React, createRoot, act, FiyatIzi, Pencere } = await import('/tmp/t2_bundle.mjs');
const T = []; const t = (ad, k, b = '') => { T.push(!!k); console.log(`${k ? '✅' : '❌'} ${ad}${b ? ' | ' + b : ''}`); };
const bekle = () => act(async () => { for (let i = 0; i < 8; i++) await new Promise((r) => setTimeout(r, 5)); });
let disKapandi = 0;
const root = createRoot(document.getElementById('k'));
await act(async () => root.render(React.createElement(Pencere, { baslik: 'Soda', onKapat: () => { disKapandi++; } }, React.createElement(FiyatIzi, { uid: 'u1', birim: 'adet' }))));
await bekle();
const dugmeler = () => [...document.querySelectorAll('button')].filter((b) => b.textContent.includes('faturayı gör'));
t('F8 yalnız faturası olan satırda düğme (2 sayfalı: 1 düğme)', dugmeler().length === 1, String(dugmeler().length));
t('F9 faturası iptal olan satırda yalnız "🧾 fatura" yazısı', document.body.textContent.includes('fethi · 🧾 fatura'));
await act(async () => dugmeler()[0].click()); await bekle();
const dlg = () => [...document.querySelectorAll('[role="dialog"]')];
t('F10 tıklayınca fatura penceresi açıldı (2. pencere)', dlg().length === 2 && document.body.textContent.includes('Fatura · fethi'));
t('F11 doğru teslimin sayfaları istendi', istek.some((u) => u.includes('/teslim/tt-bbb/belgeler')) && istek.some((u) => u.includes('/belge/b1')), istek.filter((u) => u.includes('belge')).join(' '));
t('F12 sayfa 1/2 ve görsel', document.body.textContent.includes('Sayfa 1/2') && !!document.querySelector('img[alt="Fatura sayfa 1"]'));
await act(async () => window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))); await bekle();
t('F13 Esc yalnız fatura penceresini kapattı (fiyat izi açık kaldı)', dlg().length === 1 && disKapandi === 0, `pencere ${dlg().length} dış kapandı ${disKapandi}`);
await act(async () => window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))); await bekle();
t('F14 ikinci Esc dış pencereyi kapatır', disKapandi === 1);
// "Bütün kayıtlar" içindeki bağlantı
await act(async () => [...document.querySelectorAll('button')].find((b) => b.textContent.includes('Bütün kayıtlar')).click()); await bekle();
const a = document.querySelector('a[href="#fatura"]');
t('F15 bütün kayıtlarda bağlantı var', !!a);
await act(async () => a.click()); await bekle();
t('F16 bağlantı da faturayı açar', dlg().length === 2);
await act(async () => [...document.querySelectorAll('[role="dialog"]')].pop().querySelector('button:last-of-type') && [...dlg().pop().querySelectorAll('button')].find((b) => b.textContent === 'Kapat').click()); await bekle();
t('F17 "Kapat" düğmesi yalnız faturayı kapatır', dlg().length === 1 && disKapandi === 1);
console.log('SONUÇ:', T.every(Boolean) ? `HEPSİ GEÇTİ (${T.length})` : `${T.filter((x) => !x).length} BAŞARISIZ`);
process.exit(0);
