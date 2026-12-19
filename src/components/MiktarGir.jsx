import React from 'react';
import { girisler, toplamGoster } from '../utils/miktar';

// 📦 BİRİMLİ MİKTAR GİRİŞİ — TEK bileşen (adım 181 · sahip 19 Ara "birim karışıklığına kök çözüm").
// Her kutunun yanında BİRİMİN ADI yazar (fişek / tane / koli …). Ekran çevirmez: değerler {kod: '3'} olarak tutulur,
// gönderirken utils/miktar.parcalar(u, deger) → [{birim, adet}] gider, sunucu TEK yerde çevirir.
// u: ürün (girisler sunucudan) · deger: {kod: string} · degis(yeniDeger) · stil: input stili · sinif: input className
// ozet: true → kutuların altına "= 5 fişek" gösterim satırı (tam değilse kırmızı uyarı)
export default function MiktarGir({ u, deger, degis, stil, sinif, ozet = true, yer = '0', kimlik, etiketStil }) {
  const gs = girisler(u);
  const d = deger || {};
  const t = ozet && gs.length > 1 ? toplamGoster(u, d) : null;
  const b = u?.birim || 'adet';
  const fmt = (x) => String(Math.round(x * 100) / 100).replace('.', ',');
  return (
    <span style={{ display: 'inline-flex', flexDirection: 'column', gap: 2, alignItems: 'flex-end' }}>
      <span style={{ display: 'inline-flex', gap: 6, alignItems: 'center', flexWrap: 'wrap', justifyContent: 'flex-end' }}>
        {gs.map((g, i) => (
          <label key={g.kod} style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
            {i > 0 && <span style={{ opacity: 0.6 }}>+</span>}
            <input id={kimlik && i === 0 ? kimlik : undefined} className={sinif} style={stil} inputMode="numeric" autoComplete="off"
              placeholder={yer} value={d[g.kod] ?? ''} aria-label={`${u?.ad || ''} ${g.ad}`}
              onChange={(e) => degis({ ...d, [g.kod]: e.target.value.replace(/[^\d]/g, '') })} />
            <b style={{ fontSize: 13, textTransform: 'uppercase', letterSpacing: 0.3, ...(etiketStil || {}) }}>
              {g.ad}{g.carpan > 1 ? ` (${g.carpan})` : ''}
            </b>
          </label>
        ))}
      </span>
      {t && (t.tam
        ? <span style={{ fontSize: 12, opacity: 0.75 }}>= {fmt(t.deger)} {b}</span>
        : <span style={{ fontSize: 12, color: '#b42318', fontWeight: 700 }}>{fmt(t.deger)} {b} — tam {b} değil, {b} sayısını yaz</span>)}
    </span>
  );
}
