// 💼 İŞ BAŞVURULARI (sunucu: evvel_yeni_basvuru_api) — adım 185: eski ekran Evvel Yeni diliyle yeniden yazıldı.
// Adayın bütün cevapları tek sözlükten okunur (pages/basvuru/etiket.js). Durum · öncelik · arşiv birbirinden bağımsızdır.
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { api, apiBlob } from '../../utils/api';
import { bugunTR } from '../../utils/trTarih';
import { PI_CSS, R, kart, num, ALAN, Dugme, Cip, soruOnay, sayiTR } from './KasaModulu';
import { Pencere } from './AyTakvim';
import { DURUM_ETIKET, SIRALAMA_SECENEKLERI, basvuruBloklari, basvuruMetinBloklari, basvuruSatirOzeti, basvuruSirala, okunmadi } from '../basvuru/etiket';

export const BASVURU_SAYFALAR = [{ id: 'is_basvurulari', ad: 'İş başvuruları', alt: 'Adaylar · puan · işe al' }];

const DURUM_RENK = { bekliyor: 'sari', gorusme: undefined, olumlu: 'yesil', olumsuz: 'kirmizi' };
const PUAN_RENK = { guclu: R.yesil, iyi: R.yesil, orta: R.amber, zayif: R.kirmizi };
const tarih = (t) => (t ? new Date(t).toLocaleString('tr-TR', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—');
const baslik = { fontSize: 11.5, fontWeight: 700, letterSpacing: '.06em', textTransform: 'uppercase', color: R.not, margin: '10px 0 4px' };

function Puan({ skor }) {
  return (
    <div style={{ ...kart, padding: 12 }}>
      <div style={{ display: 'flex', gap: 10, alignItems: 'baseline' }}>
        <b style={{ ...num, fontSize: 26, color: PUAN_RENK[skor.genel] }}>{skor.toplam}</b><span style={{ color: R.not }}>/ 100</span><b>{skor.genel_label}</b>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(150px,1fr))', gap: 8, marginTop: 8 }}>
        {Object.entries(skor.boyutlar).map(([k, b]) => (
          <div key={k} style={{ fontSize: 12.5 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between' }}><span>{b.label}</span><b style={num}>{b.puan}/20</b></div>
            <div style={{ height: 5, borderRadius: 9, background: R.cizgi, marginTop: 3 }}>
              <div style={{ height: 5, borderRadius: 9, width: `${b.puan * 5}%`, background: b.puan >= 12 ? R.yesil : b.puan >= 8 ? R.amber : R.kirmizi }} /></div>
          </div>
        ))}
      </div>
      {skor.sinyaller.length > 0 && (
        <details style={{ marginTop: 10, fontSize: 13 }}><summary style={{ cursor: 'pointer' }}>Mülakat notları ({skor.sinyaller.length})</summary>
          {['olumlu', 'dikkat', 'tutarsizlik'].flatMap((t) => skor.sinyaller.filter((s) => s.tip === t)).map((s, i) => (
            <div key={i} style={{ padding: '3px 0', color: s.tip === 'olumlu' ? R.metin2 : R.amber }}>{s.mesaj}</div>))}
        </details>)}
      <div style={{ fontSize: 11.5, color: R.not, marginTop: 8 }}>Puan cevaplardan otomatik çıkar; yalnız sıralamaya ve görüşmeye yardım eder.</div>
    </div>
  );
}

function IseAl({ b, onKapat, onBitti }) {
  const [subeler, setSubeler] = useState(null);
  const [v, setV] = useState({ sube_id: '', giris: bugunTR(), calisma_turu: b.calisma_tercihi === 'yari' ? 'yari' : 'tam', maas: '', gorev: '' });
  const [hata, setHata] = useState('');
  const [mesgul, setMesgul] = useState(false);
  useEffect(() => { api('/evvel-yeni/tanim/liste').then((d) => setSubeler((d.subeler || []).filter((s) => s.aktif))).catch(() => setHata('Şubeler okunamadı — sayfayı yenile')); }, []);
  const al = (k) => ({ value: v[k], onChange: (e) => setV((o) => ({ ...o, [k]: e.target.value })), style: { ...ALAN, width: '100%' } });
  const kaydet = async () => {
    const maas = v.maas === '' ? null : sayiTR(v.maas, null);
    if (v.calisma_turu === 'tam' && !(maas >= 0 && maas !== null)) { setHata('Aylık maaşı yaz'); return; }
    setMesgul(true); setHata('');
    try { const r = await api(`/evvel-yeni/basvuru/${encodeURIComponent(b.id)}/ise-al`, { method: 'POST', body: { ...v, sube_id: v.sube_id || null, maas, gorev: v.gorev || null } }); onBitti(r.mesaj); }
    catch (e) { setHata(e?.message || 'Kaydedilemedi'); setMesgul(false); }
  };
  return (
    <Pencere baslik={`İşe al — ${b.ad_soyad}`} onKapat={onKapat} mesgul={mesgul}>
      <label>Şube<select {...al('sube_id')}><option value="">Ortak (belli bir şubesi yok)</option>{(subeler || []).map((s) => <option key={s.id} value={s.id}>{s.ad}</option>)}</select></label>
      <label>İşe giriş<input type="date" {...al('giris')} /></label>
      <label>Çalışma türü<select {...al('calisma_turu')}><option value="tam">Tam zamanlı</option><option value="yari">Yarı zamanlı (saatlik)</option></select></label>
      {v.calisma_turu === 'tam' && <label>Aylık maaş (₺)<input inputMode="decimal" {...al('maas')} /></label>}
      <label>Görevi<input maxLength={40} placeholder="isteğe bağlı" {...al('gorev')} /></label>
      {hata && <div role="alert" style={{ color: R.kirmizi }}>{hata}</div>}
      <Dugme ana disabled={mesgul || !subeler} onClick={kaydet}>{mesgul ? 'Kaydediliyor…' : 'Personele ekle'}</Dugme>
    </Pencere>
  );
}

function Detay({ b, onKapat, yaz, onSilindi, onIseAlindi }) {
  const [mesgul, setMesgul] = useState(false);
  const [iseAl, setIseAl] = useState(false);
  const [hata, setHata] = useState('');
  const yap = async (f) => { setMesgul(true); setHata(''); try { await f(); } catch (e) { setHata(e?.message || 'Olmadı'); } setMesgul(false); };
  const sil = async () => {
    if (!(await soruOnay(`${b.ad_soyad} başvurusu kalıcı silinsin mi? Geri getirilemez.`, 'Evet, sil'))) return;
    yap(async () => { const r = await api(`/evvel-yeni/basvuru/${encodeURIComponent(b.id)}/sil`, { method: 'POST' }); onSilindi(r.mesaj); });
  };
  return (
    <Pencere baslik={b.ad_soyad} onKapat={onKapat} mesgul={mesgul} genislik={720}>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', fontSize: 13 }}>
        <a href={`tel:${b.telefon}`} style={{ color: R.bakirAcik, fontWeight: 700 }}>{b.telefon}</a><span style={{ color: R.not }}>{tarih(b.olusturma_ts)}{b.kaynak_sube ? ` · ${b.kaynak_sube}` : ''}</span>
        {b.ise_alindi && <Cip tur="yesil">işe alındı</Cip>}{b.arsivli && <Cip>arşivde</Cip>}
      </div>
      {hata && <div role="alert" style={{ color: R.kirmizi }}>{hata}</div>}
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
        {Object.entries(DURUM_ETIKET).map(([k, ad]) => <Dugme key={k} kucuk ana={b.durum === k} disabled={mesgul || b.durum === k} onClick={() => yap(() => yaz([b.id], { durum: k }))}>{ad}</Dugme>)}
        <span style={{ width: 8 }} />
        {[1, 2].map((o) => <Dugme key={o} kucuk ana={b.oncelik === o} disabled={mesgul} onClick={() => yap(() => yaz([b.id], { oncelik: b.oncelik === o ? 0 : o }))}>{o}. öncelik</Dugme>)}
      </div>
      <Puan skor={b.skor} />
      <div>
        {basvuruBloklari(b).map((x) => (
          <div key={x.baslik}><div style={baslik}>{x.baslik}</div>
            {x.satirlar.map(([k, d]) => <div key={k} style={{ display: 'flex', gap: 10, padding: '4px 0', borderBottom: `1px solid ${R.cizgi}`, fontSize: 13.5 }}><span style={{ flex: '0 0 170px', color: R.not }}>{k}</span><span style={{ flex: 1, overflowWrap: 'anywhere' }}>{d}</span></div>)}
          </div>))}
        {basvuruMetinBloklari(b).map(([k, d]) => <div key={k}><div style={baslik}>{k}</div><div style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', fontSize: 14 }}>{d}</div></div>)}
      </div>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', borderTop: `1px solid ${R.cizgi}`, paddingTop: 10 }}>
        {!b.ise_alindi && <Dugme ana disabled={mesgul} onClick={() => setIseAl(true)}>İşe al</Dugme>}
        <Dugme disabled={mesgul} onClick={() => yap(() => yaz([b.id], { arsivli: !b.arsivli }))}>{b.arsivli ? 'Arşivden çıkar' : 'Arşivle'}</Dugme>
        {!b.ise_alindi && <Dugme disabled={mesgul} onClick={sil}>Kalıcı sil</Dugme>}
      </div>
      {iseAl && <IseAl b={b} onKapat={() => setIseAl(false)} onBitti={(m) => { setIseAl(false); onIseAlindi(m); }} />}
    </Pencere>
  );
}

function Qr() {
  const [u, setU] = useState('');
  useEffect(() => { let a = ''; let canli = true; apiBlob('/evvel-yeni/basvuru/qr.png').then((x) => { a = x; if (canli) setU(x); else URL.revokeObjectURL(x); }).catch(() => {}); return () => { canli = false; if (a) URL.revokeObjectURL(a); }; }, []);
  return (
    <div style={{ ...kart, padding: 12, display: 'flex', gap: 14, alignItems: 'center', flexWrap: 'wrap' }}>
      {u && <img src={u} alt="İş başvurusu QR kodu" style={{ width: 96, height: 96, borderRadius: 8 }} />}
      <div style={{ fontSize: 13.5 }}><b>Aday bu kodu okutunca form açılır</b><div style={{ color: R.not }}>{window.location.origin}/is-basvurusu</div>
        <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>{u && <a href={u} download="is-basvurusu-qr.png" style={{ color: R.bakirAcik, fontWeight: 700 }}>QR'ı indir</a>}<a href="/is-basvurusu" target="_blank" rel="noreferrer" style={{ color: R.bakirAcik, fontWeight: 700 }}>Formu gör</a></div></div>
    </div>
  );
}

export default function BasvuruModulu({ onToast, onVeri }) {
  const [v, setV] = useState(null);
  const [hata, setHata] = useState('');
  const [arsiv, setArsiv] = useState(false);
  const [filtre, setFiltre] = useState('hepsi');
  const [sira, setSira] = useState('oncelik');
  const [ara, setAra] = useState('');
  const [acik, setAcik] = useState(null);
  const [sec, setSec] = useState(() => new Set());
  const [qr, setQr] = useState(false);
  const yukle = useCallback(async () => {
    try { setV(await api(`/evvel-yeni/basvuru/liste?arsivli=${arsiv}`)); setHata(''); } catch (e) { setHata(e?.message || 'Başvurular okunamadı'); }
  }, [arsiv]);
  useEffect(() => { setV(null); setSec(new Set()); yukle(); }, [yukle]);
  const L = v?.basvurular || [];
  const yama = (idler, p) => setV((o) => o && { ...o, basvurular: o.basvurular.map((x) => (idler.includes(x.id) ? { ...x, ...p, goruldu_ts: x.goruldu_ts || new Date().toISOString() } : x)) });
  const yaz = async (idler, p) => { await api('/evvel-yeni/basvuru/duzelt', { method: 'POST', body: { idler, ...p } }); yama(idler, p); onVeri?.(); };
  const ac = (b) => {
    setAcik(b.id);
    if (okunmadi(b)) api('/evvel-yeni/basvuru/goruldu', { method: 'POST', body: { id: b.id } }).then(() => { yama([b.id], {}); onVeri?.(); }).catch(() => { /* açıldığında yeniden denenir */ });
  };
  const FILTRE = [['hepsi', 'Tümü', () => true], ['yeni', 'Yeni', okunmadi], ['o1', '1. öncelik', (b) => b.oncelik === 1], ['o2', '2. öncelik', (b) => b.oncelik === 2],
    ...Object.entries(DURUM_ETIKET).map(([k, ad]) => [k, ad, (b) => b.durum === k]), ['ise', 'İşe alınan', (b) => b.ise_alindi]];
  const liste = useMemo(() => {
    const q = ara.trim().toLocaleLowerCase('tr'); const tel = q.replace(/\D/g, '');
    const f = FILTRE.find(([k]) => k === filtre)[2];
    return basvuruSirala(L.filter((b) => f(b) && (!q || b.ad_soyad.toLocaleLowerCase('tr').includes(q) || (tel.length > 2 && String(b.telefon).replace(/\D/g, '').includes(tel)))), sira);
  }, [v, ara, filtre, sira]);   // eslint-disable-line react-hooks/exhaustive-deps
  const toplu = async () => {
    try { await yaz([...sec], { arsivli: !arsiv }); onToast?.(`${sec.size} başvuru ${arsiv ? 'arşivden çıkarıldı' : 'arşivlendi'}`); setSec(new Set()); yukle(); } catch (e) { setHata(e?.message || 'Olmadı'); }
  };
  const secili = L.find((b) => b.id === acik);
  return (
    <div className="pi" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <style>{PI_CSS}</style>
      <div style={{ display: 'flex', gap: 10, alignItems: 'end', flexWrap: 'wrap' }}>
        <div><div className="pi-eyebrow">Evvel Yeni · Personel</div><h1 style={{ fontSize: 30 }}>İş başvuruları</h1></div>
        <span style={{ marginLeft: 'auto', display: 'flex', gap: 6 }}>
          <Dugme kucuk ana={!arsiv} onClick={() => setArsiv(false)}>Güncel{v ? ` ${v.aktif}` : ''}</Dugme><Dugme kucuk ana={arsiv} onClick={() => setArsiv(true)}>Arşiv{v ? ` ${v.arsiv}` : ''}</Dugme>
          <Dugme kucuk onClick={() => setQr((x) => !x)}>{qr ? "QR'ı gizle" : 'QR kodu'}</Dugme></span>
      </div>
      {qr && <Qr />}
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
        {FILTRE.map(([k, ad, f]) => { const n = L.filter(f).length; return (n > 0 || k === 'hepsi' || k === filtre) && <Dugme key={k} kucuk ana={filtre === k} onClick={() => setFiltre(k)}>{ad} {v ? n : ''}</Dugme>; })}
      </div>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <input aria-label="Ad ya da telefon ara" placeholder="Ad ya da telefon ara" value={ara} onChange={(e) => setAra(e.target.value)} style={{ ...ALAN, flex: '1 1 200px' }} />
        <select aria-label="Sıralama" value={sira} onChange={(e) => setSira(e.target.value)} style={ALAN}>{SIRALAMA_SECENEKLERI.map((x) => <option key={x.id} value={x.id}>{x.ad}</option>)}</select>
        {sec.size > 0 && <Dugme onClick={toplu}>{sec.size} başvuruyu {arsiv ? 'arşivden çıkar' : 'arşivle'}</Dugme>}
      </div>
      {hata && <div role="alert" style={{ color: R.kirmizi }}>{hata} <Dugme kucuk onClick={yukle}>Yeniden dene</Dugme></div>}
      {!v && !hata && <div style={{ color: R.not }}>Okunuyor…</div>}
      {v && !liste.length && <div style={{ ...kart, padding: 18, color: R.not }}>{L.length ? 'Bu süzgeçte başvuru yok.' : arsiv ? 'Arşiv boş.' : 'Henüz başvuru yok.'}</div>}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill,minmax(290px,1fr))', gap: 10 }}>
        {liste.map((b) => (
          <div key={b.id} style={{ ...kart, padding: 12, display: 'flex', gap: 10, borderLeft: `4px solid ${okunmadi(b) ? R.bakirAcik : R.cizgi}` }}>
            <input type="checkbox" aria-label={`${b.ad_soyad} seç`} checked={sec.has(b.id)} onChange={() => setSec((o) => { const s = new Set(o); if (!s.delete(b.id)) s.add(b.id); return s; })} style={{ marginTop: 4, width: 18, height: 18 }} />
            <button type="button" onClick={() => ac(b)} style={{ flex: 1, minWidth: 0, border: 0, background: 'none', font: 'inherit', color: 'inherit', textAlign: 'left', cursor: 'pointer', padding: 0 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}><b>{b.ad_soyad}</b><b style={{ ...num, color: PUAN_RENK[b.skor.genel] }}>{b.skor.toplam}</b></div>
              <div style={{ fontSize: 12.5, color: R.not, margin: '3px 0 6px' }}>{basvuruSatirOzeti(b)}</div>
              <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap', alignItems: 'center' }}>
                {okunmadi(b) && <Cip tur="sari">yeni</Cip>}<Cip tur={DURUM_RENK[b.durum]}>{DURUM_ETIKET[b.durum]}</Cip>{b.oncelik > 0 && <Cip tur="sari">{b.oncelik}. öncelik</Cip>}
                <span style={{ marginLeft: 'auto', fontSize: 11.5, color: R.not }}>{tarih(b.olusturma_ts)}</span></div>
            </button>
          </div>))}
      </div>
      {secili && <Detay b={secili} onKapat={() => setAcik(null)} yaz={yaz} onSilindi={(m) => { setAcik(null); onToast?.(m); onVeri?.(); yukle(); }} onIseAlindi={(m) => { onToast?.(m); onVeri?.(); yukle(); }} />}
    </div>
  );
}
