// EVVEL — adres → ekran (adım 185: eski Evvel ekranları kaldırıldı, sahip 23 Ara 2026).
//   /panel/{şube} şube paneli · /q… personel telefonu · /is-basvurusu aday formu · geri kalan her adres merkez (Evvel Yeni; /cep dahil)
// Dört uygulama ayrı paket: telefon yalnız telefon sayfasını indirir.
import React, { Suspense, lazy } from 'react';

const EvvelYeniApp = lazy(() => import('./pages/evvelyeni/EvvelYeniApp'));
const SubePaneli = lazy(() => import('./pages/subepanel/SubePaneli'));
const BasvuruFormu = lazy(() => import('./pages/basvuru/BasvuruFormu'));
const TelefonSayfasi = lazy(() => import('./pages/telefon/TelefonSayfasi'));

const coz = (s) => { try { return decodeURIComponent(s); } catch { return s; } };

// Render DIŞINDA, main.jsx çağırır: kök adres ve kaldırılan eski adresler /evvel-yeni olur (soru parçası kaybolmaz).
export function kokAdresiDuzelt() {
  const y = window.location.pathname;
  if (/^\/(evvel-yeni|cep|panel|q|is-basvurusu)(\/|$)/.test(y)) return;
  window.history.replaceState(null, '', `/evvel-yeni${window.location.search}`);
}

// Ekranda beklenmeyen hata: beyaz sayfa yerine ne yapılacağını söyler. Yazılmış kayıtlar sunucuda durur.
// Yayından sonra eski paket adı bulunamazsa (sekme günlerdir açık) bir kez kendiliğinden yeniler.
class HataSiniri extends React.Component {
  constructor(p) { super(p); this.state = { hata: null }; }
  static getDerivedStateFromError(hata) { return { hata }; }
  componentDidCatch(hata) {
    if (!/dynamically imported module|module script failed|Loading chunk/i.test(String(hata?.message))) return;
    try {
      if (Date.now() - Number(sessionStorage.getItem('evvel_paket_yenile') || 0) < 60000) return;
      sessionStorage.setItem('evvel_paket_yenile', String(Date.now()));
      window.location.reload();
    } catch { /* depo kapalı: elle yenilenir */ }
  }
  render() {
    if (!this.state.hata) return this.props.children;
    return (
      <div role="alert" style={{ minHeight: '100vh', display: 'grid', placeContent: 'center', gap: 14, padding: 24, textAlign: 'center' }}>
        <b style={{ fontSize: 20 }}>Ekran açılamadı</b>
        <div>Kaydedilmiş bilgiler duruyor. Sayfayı yenile; yine olursa merkeze haber ver.</div>
        <div style={{ color: 'var(--text3)', fontSize: 12 }}>{String(this.state.hata?.message || '').slice(0, 160)}</div>
        <button type="button" onClick={() => window.location.reload()} style={{ font: 'inherit', fontWeight: 700, padding: '12px 20px', borderRadius: 10, border: 0, background: 'var(--accent)', cursor: 'pointer', justifySelf: 'center' }}>Yenile</button>
      </div>
    );
  }
}

function Ekran() {
  const y = window.location.pathname;
  const panel = y.match(/^\/panel\/([^/]+)\/?$/);
  if (panel) return <SubePaneli subeId={coz(panel[1])} />;
  const bagla = y.match(/^\/q\/bagla\/([^/]+)\/?$/);
  if (bagla) return <TelefonSayfasi mod="bagla" davet={coz(bagla[1])} />;
  const okut = y.match(/^\/q\/([^/]+)\/([^/]+)\/?$/);
  if (okut) return <TelefonSayfasi mod="qr" sube={coz(okut[1])} jeton={coz(okut[2])} />;
  if (/^\/q(\/|$)/.test(y)) return <TelefonSayfasi mod="durum" />;
  if (/^\/is-basvurusu\/?$/.test(y)) return <BasvuruFormu />;
  return <EvvelYeniApp />;
}

export default function App() {
  return (
    <HataSiniri>
      <Suspense fallback={<div style={{ padding: 40, color: 'var(--text3)' }}>Açılıyor…</div>}><Ekran /></Suspense>
    </HataSiniri>
  );
}
