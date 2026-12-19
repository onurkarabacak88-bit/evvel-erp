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
const SENARYO = { liste: 200, dosya: 200, mime: 'image/jpeg', belge_gorur: true };
globalThis.fetch = async (u) => { istek.push(u);
  if (u.includes('/gecmis')) return new Response(JSON.stringify({ ...IZ, belge_gorur: SENARYO.belge_gorur }), { status: 200, headers: { 'Content-Type': 'application/json' } });
  if (u.includes('/belgeler')) { if (SENARYO.liste === 'ag') throw new TypeError('ağa ulaşılamadı'); if (SENARYO.liste !== 200) return new Response(JSON.stringify({ detail: 'Bu işlem için iznin yok (Toptancılar) — merkeze sor' }), { status: SENARYO.liste, headers: { 'Content-Type': 'application/json' } }); return new Response(JSON.stringify({ sayfalar: SENARYO.sayfalar || [{ id: 'b1', sayfa: 1, mime: SENARYO.mime }, { id: 'b2', sayfa: 2, mime: 'image/jpeg' }] }), { status: 200, headers: { 'Content-Type': 'application/json' } }); }
  if (u.includes('/belge/')) return SENARYO.dosya === 200 ? new Response(new Uint8Array([1, 2, 3]), { status: 200 }) : new Response('{}', { status: SENARYO.dosya });
  return new Response('{}', { status: 404 }); };
const { React, createRoot, act, FiyatIzi, Pencere, Cekmece, escYiginBoyu } = await import('/tmp/t2_bundle.mjs');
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
t('F12 belge 1/2 ve görsel', document.body.textContent.includes('Belge 1/2') && !!document.querySelector('img[alt="Fatura sayfa 1"]'));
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

// ── Codex 1. tur kabul kriterleri ───────────────────────────────────────────────────────────────────────────────────────
const h = React.createElement;
const metin = () => document.body.textContent;
async function ac(senaryo) {   // yeni kök: dış pencere + fiyat izi → ilk "faturayı gör"
  Object.assign(SENARYO, { liste: 200, dosya: 200, mime: 'image/jpeg', belge_gorur: true, sayfalar: null }, senaryo);
  await act(async () => root.render(null)); await bekle();
  await act(async () => root.render(h(Pencere, { baslik: 'Soda', onKapat: () => {} }, h(FiyatIzi, { uid: 'u' + Math.random(), birim: 'adet' })))); await bekle();
  const d = dugmeler()[0]; if (d) { await act(async () => d.click()); await bekle(); }
  return !!d;
}
t('X1 belge izni yoksa düğme ve bağlantı yok, "🧾 fatura" yazısı kalır', !(await ac({ belge_gorur: false })) && !document.querySelector('a[href="#fatura"]') && metin().includes('🧾 fatura'));
await ac({ liste: 403 });
t('X2 belge listesi 403 → izin mesajı, "eklenmemiş" yazmaz, yeniden dene yok', metin().includes('Faturayı görme iznin yok') && !metin().includes('eklenmemiş') && ![...document.querySelectorAll('button')].some((b) => b.textContent === 'Yeniden dene'));
await ac({ liste: 'ag' });
const yd = () => [...document.querySelectorAll('button')].find((b) => b.textContent === 'Yeniden dene');
t('X3a ağ hatası → hata + yeniden dene', metin().includes('⚠') && !!yd() && !metin().includes('eklenmemiş'));
SENARYO.liste = 200; await act(async () => yd().click()); await bekle();
t('X3b yeniden dene → fatura geldi', metin().includes('Belge 1/2') && !!document.querySelector('img[alt="Fatura sayfa 1"]'));
await ac({ dosya: 404 });
t('X4a liste var, dosya 404 → "yükleniyor"da kalmaz, mesaj + listeyi yenile', !metin().includes('Sayfa yükleniyor') && metin().includes('Belge bulunamadı') && [...document.querySelectorAll('button')].some((b) => b.textContent === 'Listeyi yenile'));
await ac({ dosya: 500 });
t('X4b dosya 500 → yeniden dene; düzelince görsel', !!yd());
SENARYO.dosya = 200; await act(async () => yd().click()); await bekle();
t('X4c dosya yeniden denendi → görsel açıldı', !!document.querySelector('img[alt="Fatura sayfa 1"]'));
await ac({ dosya: 403 });
t('X4d dosya 403 → izin mesajı, yeniden dene yok', metin().includes('Faturayı görme iznin yok') && !yd());
await ac({ sayfalar: [] });
t('X5 gerçekten boş liste → "fatura fotoğrafı eklenmemiş"', metin().includes('fatura fotoğrafı eklenmemiş'));
await ac({ mime: 'application/pdf' });
const etiket = (x) => [...document.querySelectorAll('button')].some((b) => b.textContent === x);
t('X7 PDF seçili → yakınlaştır / döndür yok, "Yeni sekmede aç" var, "Belge 1/2 · PDF"', !!document.querySelector('iframe[title="fatura"]') && !etiket('+') && !etiket('⟳') && etiket('↗ Yeni sekmede aç') && metin().includes('Belge 1/2 · PDF'));
await act(async () => [...document.querySelectorAll('button')].find((b) => b.textContent === '›').click()); await bekle();
t('X8a ileri → 2. belge görsel, yakınlaştır geri geldi', !!document.querySelector('img[alt="Fatura sayfa 2"]') && etiket('+') && metin().includes('Belge 2/2'));
await ac({ sayfalar: [1, 2, 3, 4, 5, 6].map((n) => ({ id: 'b' + n, sayfa: n, mime: n === 1 ? 'application/pdf' : 'image/jpeg' })) });
for (let n = 0; n < 5; n++) { await act(async () => [...document.querySelectorAll('button')].find((b) => b.textContent === '›').click()); await bekle(); }
const ileri = [...document.querySelectorAll('button')].find((b) => b.textContent === '›');
t('X8b 6 belge: sona kadar gidildi, ileri kapalı, istenen dosya yalnız gösterilenler', metin().includes('Belge 6/6') && ileri.disabled && !!document.querySelector('img[alt="Fatura sayfa 6"]'));
// X6 · Esc yığını: Pencere ↔ Çekmece iki açılış sırasıyla
await act(async () => root.render(null)); await bekle();
const kapanan = [];
function Sahne({ once }) {
  const [p, setP] = React.useState(once === 'pencere');
  const [c, setC] = React.useState(once === 'cekmece' ? { tip: 't', baslik: 'Çekmece' } : null);
  React.useEffect(() => { const z = setTimeout(() => { if (once === 'pencere') setC({ tip: 't', baslik: 'Çekmece' }); else setP(true); }, 1); return () => clearTimeout(z); }, []);
  return h(React.Fragment, null,
    c && h(Cekmece, { v: c, onKapat: () => { kapanan.push('cekmece'); setC(null); } }),
    p && h(Pencere, { baslik: 'P', onKapat: () => { kapanan.push('pencere'); setP(false); } }, 'x'));
}
const esc = async () => { await act(async () => window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))); await bekle(); };
for (const [once, beklenen] of [['cekmece', ['pencere', 'cekmece']], ['pencere', ['cekmece', 'pencere']]]) {
  kapanan.length = 0;
  await act(async () => root.render(h(Sahne, { once, key: once }))); await bekle();
  await esc();
  const bir = [...kapanan];
  await esc();
  t(`X6 ${once} önce açıldı → 1. Esc yalnız son açılan (${beklenen[0]}), 2. Esc ötekisi`, JSON.stringify(bir) === JSON.stringify([beklenen[0]]) && JSON.stringify(kapanan) === JSON.stringify(beklenen), JSON.stringify(kapanan));
  await act(async () => root.render(null)); await bekle();
}
t('X6c hepsi kapanınca yığın boş (sızıntı yok)', escYiginBoyu() === 0, String(escYiginBoyu()));
console.log('SONUÇ:', T.every(Boolean) ? `HEPSİ GEÇTİ (${T.length})` : `${T.filter((x) => !x).length} BAŞARISIZ`);
process.exit(0);
