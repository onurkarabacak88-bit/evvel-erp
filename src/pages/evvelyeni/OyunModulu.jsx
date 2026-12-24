// 🎮 TULİPİ OYUNU — tak-çıkar modül (sunucu: evvel_yeni_oyun_api.py). Oyunun kendi yönetim sayfaları çerçevede açılır.
// Sahip (25 Ara 2026): "Evvel'de ayrı bir sekme yap, oradan bakayım; sürekli link isterim ben yoksa."
import React, { useEffect, useState } from 'react';
import { api } from '../../utils/api';
import { PI_CSS, R, kart } from './KasaModulu';

export const OYUN_SAYFALAR = [
  { id: 'oyun_takip', ad: 'Oyuncular ve kodlar', alt: 'Kim nerede, kazanan, kahve kodu' },
  { id: 'oyun_canli', ad: 'Kayıp Çini canlı', alt: 'Şehri canlı izle' },
  { id: 'oyun_canli2', ad: 'Sahipsiz Kahve canlı', alt: 'İkinci oyunu izle' },
];
const YOL = { oyun_takip: '/rapor', oyun_canli: '/izle', oyun_canli2: '/izle2' };

export default function OyunModulu({ gorunum, onToast }) {
  const [v, setV] = useState(null);
  const [hata, setHata] = useState('');
  useEffect(() => {
    let kaldi = true;
    (async () => {
      try {
        // Oyunun "Evvel'e bağla" düğmesi anahtarı adresin # parçasında getirir (sunucu günlüğüne düşmez); okununca silinir
        const m = window.location.hash.match(/^#bagla=([\w-]+)$/);
        if (m) {
          window.history.replaceState(null, '', window.location.pathname);
          const d = await api('/evvel-yeni/oyun/bagla', { method: 'POST', body: { anahtar: m[1] } });
          onToast?.(d.mesaj);
        }
      } catch (e) { if (kaldi) setHata(e?.message || 'Bağlanamadı'); }
      try { const d = await api('/evvel-yeni/oyun/baglanti'); if (kaldi) setV(d); }
      catch (e) { if (kaldi) setHata(e?.message || 'Bağlantı okunamadı'); }
    })();
    return () => { kaldi = false; };
  }, []);   // eslint-disable-line react-hooks/exhaustive-deps
  const s = OYUN_SAYFALAR.find((x) => x.id === gorunum) || OYUN_SAYFALAR[0];
  return (
    <div className="pi" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <style>{PI_CSS}</style>
      <div><div className="pi-eyebrow">Evvel Yeni · Oyun</div><h1 style={{ fontSize: 30 }}>{s.ad}</h1></div>
      {hata && <div role="alert" style={{ color: R.kirmizi }}>{hata}</div>}
      {!v && !hata && <div style={{ color: R.not }}>Hazırlanıyor…</div>}
      {v && !v.bagli && <div style={{ ...kart, padding: 16 }}>Oyun henüz bağlı değil. Oyunun rapor sayfasını bir kez aç, <b>Evvel’e bağla</b> düğmesine bas.</div>}
      {v?.bagli && (
        <iframe key={s.id} title={s.ad} src={`${v.adres}${YOL[s.id]}?anahtar=${v.anahtar}`} referrerPolicy="no-referrer"
          allow="fullscreen; clipboard-write" style={{ width: '100%', height: 'calc(100dvh - 150px)', minHeight: 480, border: `1px solid ${R.cizgi}`, borderRadius: 14, background: '#f6f1e7' }} />
      )}
    </div>
  );
}
