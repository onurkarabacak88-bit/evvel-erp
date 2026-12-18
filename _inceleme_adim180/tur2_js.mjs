// ADIM 180 · 2. TUR — Codex X28: koli hatırlatma düğmesi GERÇEK adetAyarla ile (ortak.jsx'ten esbuild ile çıkarılır)
import { build } from 'esbuild';
import path from 'node:path'; import { fileURLToPath } from 'node:url';
const kok = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const r = await build({ stdin: { contents: "export { adetAyarla, acilisAd } from './src/pages/subepanel/ortak.jsx';", resolveDir: kok, loader: 'js' },
  bundle: true, write: false, format: 'esm', platform: 'node', jsx: 'automatic', loader: { '.js': 'jsx' }, logLevel: 'silent',
  external: ['react', 'react-dom', 'react/jsx-runtime'] });
import fs from 'node:fs';
const gecici = path.join(kok, 'node_modules', '.adim180_ortak.mjs');   // react normal yoldan çözülsün
fs.writeFileSync(gecici, r.outputFiles[0].text.replaceAll('import.meta.env.VITE_API_URL', '""'));
const { adetAyarla, acilisAd } = await import(gecici);
fs.unlinkSync(gecici);
let durum = {}; const setAdet = (f) => { durum = f(durum); };
const { art, degis } = adetAyarla(setAdet);
const tamYap = (id, n, k) => degis(id, Math.ceil(n / k) * k);   // UrunAc.jsx onay penceresindeki düğmenin hesabı
const sonuc = [];
const dene = (ad, hazirla, beklenen) => { durum = {}; hazirla(); sonuc.push([ad, durum.x, beklenen, durum.x === beklenen]); };
dene('ESKİ yönlendirme: 1 yaz → +1 koli', () => { degis('x', 1); art('x', 12); }, 13);
dene('YENİ düğme: 1 yaz → "1 koli = 12 yap"', () => { degis('x', 1); tamYap('x', 1, 12); }, 12);
dene('YENİ düğme: 13 → "2 koli = 24 yap"', () => { degis('x', 13); tamYap('x', 13, 12); }, 24);
dene('YENİ düğme: bardak 3 → "1 fişek = 50 yap"', () => { degis('x', 3); tamYap('x', 3, 50); }, 50);
for (const [ad, g, b, ok] of sonuc) console.log(`${ok ? '✅' : '❌'} ${ad}: ${g} (beklenen ${b})`);
console.log('acilisAd:', acilisAd(12), acilisAd(6), acilisAd(50));
