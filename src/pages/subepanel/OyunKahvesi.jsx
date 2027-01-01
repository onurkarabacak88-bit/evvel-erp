// 🎁 OYUN KAHVESİ (sahip 1 Oca 2027): oyunu bitiren müşteri KAHVE- ile başlayan kodunu söyler → kod sorulur → bardak + kişi + PIN → kod kapanır, bardak ikram yazılır.
// Para ödülü (LALE-) şubede verilmez; sunucu söyler. Kodun tek kaydı oyundadır: aynı kod ikinci kez, başka şubede de geçmez.
// Sunucu: evvel_yeni_panel_api.oyun_kod_sor / oyun_kahve_ver (bardak = Fire › İkram kaydı; fincanda bardak gitmez). Para yazmaz.
import React, { useState } from 'react';
import { C, KisiPin, Modal, panelHata, panelYaz, yeniIstek } from './ortak';

const duzelt = (s) => String(s || '').toLocaleUpperCase('tr-TR').replace(/İ/g, 'I').replace(/[^A-Z0-9-]/g, '').slice(0, 14);

export default function OyunKahvesi({ d, subeId, adaylar, kapat, bitti }) {
  const [kod, setKod] = useState('');
  const [oyuncu, setOyuncu] = useState(null);   // null: kod adımı · dolu: kişi + PIN adımı
  const [bardak, setBardak] = useState(null);   // ürün kimliği · '' = fincan · null = seçilmedi
  const bardaklar = (d.sayilan || []).flatMap((k) => k.urunler.filter((u) => u.bardak));
  const [kisi, setKisi] = useState('');
  const [pin, setPin] = useState('');
  const [istek, setIstek] = useState(yeniIstek);
  const [mesgul, setMesgul] = useState(false);
  const [hata, setHata] = useState('');
  const yol = `/evvel-yeni/panel/${encodeURIComponent(subeId)}`;
  const calis = async (is) => {
    if (mesgul) return;
    setMesgul(true); setHata('');
    await is();
    setMesgul(false);
  };
  const sor = () => calis(async () => {
    if (kod.replace(/-/g, '').length < 5) { setHata('Kodu yaz'); return; }
    try { setOyuncu((await panelYaz(`${yol}/oyun-kod`, 'POST', { kod })).ad || 'Oyuncu'); } catch (e) { panelHata(e, { setHata }); }
  });
  const ver = () => calis(async () => {
    if (bardak === null) { setHata('Kahveyi hangi bardakta verdiğini seç'); return; }
    try {
      const r = await panelYaz(`${yol}/oyun-kahve`, 'POST', { kod, bardak_id: bardak || null, personel_id: kisi, pin, istek_id: istek, istemci_gunu: d.gun });
      bitti(r.kuru ? 'DENEME: kod kapanmadı, kahve verilmedi' : `🎁 ${r.mesaj}`, !!r.kuru);
    } catch (e) { panelHata(e, { setHata, pinSifirla: () => setPin(''), yeniIstekVer: () => setIstek(yeniIstek()) }); }
  });
  return (
    <Modal baslik="🎁 Oyun kahvesi" kapat={kapat}>
      {oyuncu === null ? (<>
        <label style={{ display: 'grid', gap: 4 }}><span style={{ color: C.soluk, fontSize: 13 }}>Müşterinin kodu</span>
          <input className="sp-in" style={{ textAlign: 'center', letterSpacing: 4 }} value={kod} autoComplete="off" autoCapitalize="characters" spellCheck={false}
            placeholder="KAHVE-" onChange={(e) => { setKod(duzelt(e.target.value)); setHata(''); }} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); sor(); } }} /></label>
        <div style={{ color: C.soluk, fontSize: 13 }}>Kod müşterinin telefonunda, oyunun ekranında yazar. Yalnız son 5 harfi yazman yeter.</div>
        {hata && <div role="alert" style={{ color: C.kirmizi, fontWeight: 700 }}>{hata}</div>}
        <button className="sp-btn sp-yesil" disabled={mesgul} onClick={sor}>{mesgul ? 'Bakılıyor…' : 'Kodu kontrol et'}</button>
      </>) : (<>
        <div style={{ background: 'rgba(34,197,94,.15)', borderRadius: 10, padding: 12, display: 'grid', gap: 2 }}>
          <b style={{ color: C.yesil, fontSize: 18 }}>✓ Kod geçerli: bir kahve hediye</b>
          <span>{oyuncu} · {kod}</span>
        </div>
        <button type="button" className="sp-btn sp-orta" style={{ justifySelf: 'start' }} disabled={mesgul} onClick={() => { setOyuncu(null); setHata(''); setPin(''); }}>« Kodu değiştir</button>
        <b>Hangi bardakta?</b>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(110px,1fr))', gap: 8 }}>
          {[...bardaklar, { id: '', ad: 'Fincan' }].map((u) => (
            <button key={u.id} type="button" aria-pressed={bardak === u.id} className={'sp-btn sp-orta' + (bardak === u.id ? ' sp-ana' : '')} disabled={mesgul}
              onClick={() => { setBardak(u.id); setHata(''); }}>{u.ad}</button>))}
        </div>
        <KisiPin adaylar={adaylar} kisi={kisi} setKisi={setKisi} pin={pin} setPin={setPin} hata={hata} soru="Kahveyi kim veriyor?"
          devam={ver} devamYazi="🎁 Kahveyi ver, kodu kapat" mesgul={mesgul} />
      </>)}
    </Modal>
  );
}
