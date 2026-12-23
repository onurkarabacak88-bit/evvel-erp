// ─────────────────────────────────────────────────────────────────────────────
// 📦 EVVEL YENİ · DEPO — tek hareket defteri; "Nerede?" ürün × konum; her hücre tıklanır → iz
//
// Sahip (2026-10-17): "depo takip — eski Evvel'in karışıklığını anla, sade ama işlevselliği ve takibi aynı."
// Codex + Fable kurgusu: tek defter, eksi kırpılmaz, kör sayım fark hareketi, Tema'da ürün aç depodan düşer (sahip: 2).
// Bütün rakamlar /api/evvel-yeni/depo'dan; ekran yalnız dizer.
// ─────────────────────────────────────────────────────────────────────────────
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../../utils/api';
import { ALAN, AySecici, Cekmece, Cip, Dugme, kart, num, PI_CSS, R, sor, tKisa } from './KasaModulu';
const adet = (n) => (Number(n) || 0).toLocaleString('tr-TR', { maximumFractionDigits: 2 });   // adet biçimi (num STİL nesnesidir)
import { yeniIstekId as yeniIstek } from '../../utils/cihazImza';
import { miktarYazi, parcalar, gecersizMi, toplamGoster } from '../../utils/miktar';
import { useTaslak } from '../../utils/taslak';
import MiktarGir from '../../components/MiktarGir';   // adım 181: birimli giriş — TEK bileşen   // "3 paket (300 tane)" — TEK yer (adım 149)
import { yapabilir } from './yetki';   // 🔐 işlem düğmesi izni (sunucu da engeller)

export const DEPO_SAYFALAR = [
  { id: 'depo_nerede', ad: 'Depo — Nerede?', alt: 'Ürün × konum · tıkla → iz' },
  { id: 'depo_sevk', ad: 'Sevk et', alt: 'Merkez depodan şubeye paket' },
  { id: 'depo_yolda', ad: 'Yoldakiler', alt: 'Yalnız kabul bekleyen sevkler' },
  { id: 'depo_fark', ad: 'Stok farkları', alt: 'Sevk farkı · sayım farkı (gün gün)' },
  { id: 'depo_sayim', ad: 'Depo sayımı', alt: 'Kör sayım · açılış sayımı' },
];

const alan = { ...ALAN, width: '100%', borderRadius: 9, minWidth: 0 };   // temel stil KasaModulu ALAN (T4-15)

// Kimlik evreni (Fable altyapı denetimi): 1 Kasım'dan itibaren YENİ katalog (sunucu kendisi seçer); öncesinde geçiş (eski aktarım).
// Merkez 1 Kasım'dan önce "Yeni katalog" görünümüne geçip yeni kimlikle açılış sayımı yapabilir. Seçim bu tarayıcıda hatırlanır.
const evrenOku = () => { try { return localStorage.getItem('ey_depo_evren') || ''; } catch { return ''; } };
function useOzet() {
  const [v, setV] = useState(null);
  const [hata, setHata] = useState(null);
  const [evren, setEvrenS] = useState(evrenOku);
  const setEvren = (x) => { try { localStorage.setItem('ey_depo_evren', x); } catch { /* yok */ } setEvrenS(x); setV(null); };
  const yukle = useCallback(async () => {
    try {
      const r = await api('/evvel-yeni/depo/ozet' + (evren ? `?evren=${evren}` : ''));
      if (r.varsayilan_evren === 'yeni' && evren) {   // Fable: 1 Kasım'dan sonra eski seçim yapışık kalmasın
        try { localStorage.removeItem('ey_depo_evren'); } catch { /* yok */ }
        setEvrenS(''); return;
      }
      setV(r); setHata(null);
    } catch (e) { setHata(e?.message || 'okunamadı'); }
  }, [evren]);
  useEffect(() => { yukle(); }, [yukle]);
  return [v, hata, yukle, setEvren];
}

function EvrenSecimi({ v, setEvren }) {
  if (!v) return null;
  const yeni = v.evren === 'yeni';
  return (
    <div style={{ ...kart, padding: '8px 12px', display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', fontSize: 13 }}>
      <span style={{ color: R.not }}>Katalog:</span>
      <b style={{ color: yeni ? R.yesil : R.not }}>{yeni ? '🆕 Yeni katalog (Evvel Yeni ürün kimlikleri)' : '🔁 Geçiş — eski sistemden aktarılan kayıtlar'}</b>
      <span style={{ flex: 1 }} />
      {v.varsayilan_evren !== 'yeni' && <Dugme kucuk onClick={() => setEvren(yeni ? 'eski' : 'yeni')}>{yeni ? 'Geçiş görünümüne dön' : 'Yeni kataloğa geç (1 Kasım açılış sayımı)'}</Dugme>}
    </div>
  );
}

export default function DepoModulu({ gorunum, onToast }) {
  if (gorunum === 'depo_sevk') return <SevkEt onToast={onToast} />;
  if (gorunum === 'depo_yolda') return <Yoldakiler onToast={onToast} mod="yolda" />;
  if (gorunum === 'depo_fark') return <StokFarklari onToast={onToast} />;
  if (gorunum === 'depo_sayim') return <DepoSayim onToast={onToast} />;
  return <Nerede onToast={onToast} />;
}

// 📊 STOK FARKLARI (8 Ara · sahip "bir alanda sayım farklarını gün gün listelese" · Codex L4b 4): var olan "Sevk farkları"
// ekranı iki sekme oldu — Sevk (eksik/fazla gelen) · Sayım (gün gün sayım farkı). Yalnız ONAYLANAN fark toplamlara girer.
function SayimFarklari({ onToast }) {
  const [ay, setAy] = useState(() => new Date().toISOString().slice(0, 7));
  const [konum, setKonum] = useState('');
  const [v, setV] = useState(null);
  const [hata, setHata] = useState('');
  const [acik, setAcik] = useState('');
  const yukle = useCallback(() => {
    setHata('');
    api(`/evvel-yeni/depo/sayim-farklari?ay=${encodeURIComponent(ay)}${konum ? `&konum=${encodeURIComponent(konum)}` : ''}`)
      .then(setV).catch((e) => setHata(e?.message || 'Okunamadı'));
  }, [ay, konum]);
  useEffect(() => { yukle(); }, [yukle]);
  const gunler = v?.gunler || [];
  return (
    <div style={{ display: 'grid', gap: 12 }}>
      <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
        <AySecici ay={ay} setAy={setAy} />
        <select value={konum} onChange={(e) => setKonum(e.target.value)} style={{ ...alan, width: 'auto' }}>
          <option value="">Bütün konumlar</option>
          {(v?.konumlar || []).map((k) => <option key={k.id} value={k.id}>{k.ad}</option>)}
        </select>
        <Dugme kucuk onClick={yukle}>Yenile</Dugme>
      </div>
      {hata && <div style={{ ...kart, padding: 14, color: R.kirmizi }}>{hata}</div>}
      <div style={{ fontSize: 12, color: R.not }}>Merkezin istediği ve merkezde yapılan sayımlar. Şube panelinin her gün yaptığı açılış / kapanış tezgah sayımı burada yok — o düşüş kayıp değil, tüketimdir (Bar / Gider'de görünür).</div>
      {!hata && !gunler.length && <div style={{ ...kart, padding: 14, color: R.not }}>Bu ayda sayım yok.</div>}
      {gunler.map((g) => (
        <div key={g.gun} style={{ ...kart, padding: 12, display: 'grid', gap: 8 }}>
          <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', fontSize: 13 }}>
            <b style={{ fontSize: 15 }}>{tKisa(g.gun)}</b>
            <span style={{ color: R.not }}>{g.sayimlar.length} sayım</span>
            {g.fark ? <span>{g.fark} üründe fark</span> : null}
            {g.arti_tl >= 1 ? <Cip tur="yesil">+{tlKisa(g.arti_tl)} fazla</Cip> : null}
            {g.eksi_tl >= 1 ? <Cip tur="kirmizi">−{tlKisa(g.eksi_tl)} eksik</Cip> : null}
            {g.fiyatsiz ? <span style={{ color: R.not }}>{g.fiyatsiz} ürünün fiyatı yok</span> : null}
            {g.acilis ? <Cip>açılış sayımı</Cip> : null}
            {g.bekleyen ? <Cip tur="sari">{g.bekleyen} onay bekliyor</Cip> : null}
            {!g.fark && !g.acilis && !g.bekleyen ? <Cip tur="yesil">fark yok</Cip> : null}
          </div>
          {g.sayimlar.map((x) => (
            <div key={x.id} style={{ borderTop: `1px solid ${R.cizgi}`, paddingTop: 6, fontSize: 13 }}>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                <b>{x.konum_ad}</b>
                <Cip tur={x.durum === 'onaylandi' ? 'yesil' : x.durum === 'bekliyor' ? 'sari' : 'kirmizi'}>
                  {x.durum === 'onaylandi' ? 'onaylandı' : x.durum === 'bekliyor' ? 'onay bekliyor' : 'reddedildi'}</Cip>
                {x.acilis ? <Cip>açılış sayımı</Cip> : null}
                {x.supheli_adet ? <Cip tur="kirmizi">⚠ {x.supheli_adet} üründe tane/paket şüphesi</Cip> : null}
                <span style={{ color: R.not }}>{x.urun_adet} ürün · {x.fark_adet} fark{x.kim ? ` · ${x.kim}` : ''}</span>
                {x.onay_zaman && <span style={{ color: R.not, fontSize: 11.5 }}>onay {tKisa(String(x.onay_zaman).slice(0, 10))}{x.onaylayan ? ` · ${x.onaylayan}` : ''}</span>}
                {x.fark_adet ? <Dugme kucuk onClick={() => setAcik(acik === x.id ? '' : x.id)}>{acik === x.id ? 'Kapat' : 'Ürünleri gör'}</Dugme> : null}
              </div>
              {x.red_sebep && <div style={{ color: R.kirmizi, fontSize: 12 }}>red: {x.red_sebep}</div>}
              {acik === x.id && (
                <div style={{ marginTop: 6, display: 'grid', gap: 3 }}>
                  {x.satirlar.filter((y) => y.fark).map((y) => (
                    <div key={y.urun_id} style={{ fontSize: 12.5, color: R.metin2, display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                      <span>{y.ad} — sistem <b>{adet(y.defter)}</b> · sayılan <b>{adet(y.sayilan)}</b> ·{' '}
                      <b style={{ color: y.fark > 0 ? R.yesil : R.kirmizi }}>{y.fark > 0 ? '+' : ''}{adet(y.fark)}</b>{y.tl != null && !x.acilis ? ` · ${y.tl < 0 ? '−' : '+'}${tlKisa(Math.abs(y.tl))}` : ''}{y.atlandi ? ` · ${y.atlandi}, işlenmedi` : ''}</span>
                      {/* adım 176: kural canlıya çıkmadan onaylanan tam koli / fişek eksiği KAYIP yazılmış → tüketime çevir */}
                      {y.cevir === 'cevrilebilir' && <>
                        <Cip tur="sari">📦 tam {y.koli_eksik} {y.koli_ici >= 50 ? 'fişek' : 'koli'} — kayıp yazılmış</Cip>
                        <Dugme kucuk ana onClick={async () => {
                          if (!(await sor({ soru: `${y.ad}: ${adet(-y.fark)} adet kayıp değil, Ürün Aç girilmemiş — tüketime (gidere) çevrilsin mi?`,
                            ipucu: 'Depo stoğu değişmez; kayıp gidere geçer. Barda o arada sahte fazla göründüyse o kısım bara taşınıp düşülür.', tamam: 'Tüketime çevir' }))) return;
                          try { const r = await api(`/evvel-yeni/depo/sayim/${encodeURIComponent(x.id)}/tuketime-cevir`, { method: 'POST', body: { urun_id: y.urun_id } }); onToast?.(r?.mesaj || 'Çevrildi'); yukle(); }
                          catch (e) { onToast?.(e.message); }
                        }}>Tüketime çevir</Dugme></>}
                      {y.cevir === 'cevrildi' && <Cip tur="yesil">✓ tüketime çevrildi</Cip>}
                    </div>))}
                </div>)}
            </div>))}
        </div>))}
    </div>
  );
}

function StokFarklari({ onToast }) {
  const [sekme, setSekme] = useState('sevk');
  return (
    <div className="pi" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <style>{PI_CSS}</style>
      <div><div className="pi-eyebrow">Evvel Yeni · Depo</div><h1 style={{ fontSize: 30 }}>Stok farkları</h1></div>
      <div style={{ display: 'flex', gap: 8 }}>
        <Dugme kucuk ana={sekme === 'sevk'} onClick={() => setSekme('sevk')}>🚚 Sevk</Dugme>
        <Dugme kucuk ana={sekme === 'sayim'} onClick={() => setSekme('sayim')}>📋 Sayım (gün gün)</Dugme>
      </div>
      {sekme === 'sevk' ? <Yoldakiler onToast={onToast} mod="fark" baslikYok /> : <SayimFarklari onToast={onToast} />}
    </div>
  );
}

// 📋 SAYIM SONUCU — YAN YANA (8 Ara · sahip "istenilen sayımla sistemin gösterdikleri yan yana getirse ve tek tek bakılabilse
// ve toplu olarak onaylayarak sayıma güncellense" · Codex L4b B). Sistem rakamı SAYIM ANINDAKİ defterdir (sabit); onayda bu FARK
// güncel stoğa eklenir — arada gelen mal silinmez. Personelin kör sayım ekranı DEĞİŞMEZ.
const tlKisa = (x) => `${Number(x).toLocaleString('tr-TR', { maximumFractionDigits: 0 })} ₺`;
function SayimSonucu({ sayim, onBitti, onToast, onSecim }) {
  const [mesgul, setMesgul] = useState('');
  const [hepsi, setHepsi] = useState(false);
  const farkli = (sayim.satirlar || []).filter((x) => x.fark && !x.atlandi);
  const liste = hepsi ? (sayim.satirlar || []) : farkli;
  const supheli = (sayim.satirlar || []).filter((x) => x.supheli);   // adım 167: paket birimli üründe TANE yazılmış olabilir
  const onayla = async () => {
    // adım 167 (Zafer 4 Ara · 8oz Kapak 12.000): şüpheli satır varsa ÖNCE ayrıca sorulur — ana düğme "Vazgeç" (telaşta güvenli taraf)
    if (supheli.length && !(await sor({
      soru: `⚠ ${supheli.length} üründe paket yerine TANE yazılmış olabilir — yine de onaylansın mı?`,
      vurgu: supheli.slice(0, 3).map((x) => `${x.ad}: ${adet(x.sayilan)} ${x.birim || ''}${x.sayim_ici ? ` (1 ${x.birim} = ${x.sayim_ici} tane)` : ''}`).join(' · '),
      ipucu: 'Emin değilsen Reddet de ve şubeden yeniden saymasını iste.', tamam: 'Evet, rakamlar doğru',
    }))) return;
    if (!(await sor({
      soru: `${sayim.konum_ad} · ${sayim.fark_adet} üründe fark — hepsi stoğa işlensin mi?`,
      vurgu: farkli.slice(0, 3).map((x) => `${x.ad} ${x.fark > 0 ? '+' : ''}${x.fark}`).join(' · ') || 'fark yok',
      ipucu: 'Sayım anındaki fark işlenir — sayımdan sonra gelen / çıkan mal silinmez.'
        + ((sayim.satirlar || []).some((x) => x.koli_eksik) ? ` 📦 ${(sayim.satirlar || []).filter((x) => x.koli_eksik).length} üründe tam koli / fişek eksik → kayıp değil tüketim (gider) yazılır.` : ''),
      tamam: '✓ Tümünü onayla',
    }))) return;
    setMesgul('onay');
    try { const r = await api(`/evvel-yeni/depo/sayim/${encodeURIComponent(sayim.id)}/onayla`, { method: 'POST' }); onToast?.(r?.mesaj || 'Onaylandı'); onBitti?.(); }
    catch (e) { onToast?.(e?.message || 'Onaylanamadı'); }
    setMesgul('');
  };
  const sec = async (x, ikinci) => {   // adım 184: iki sayım farklıysa hangisi geçerli — stok onaya kadar değişmez
    setMesgul(x.urun_id);
    try { const r = await api(`/evvel-yeni/depo/sayim/${encodeURIComponent(sayim.id)}/ikinci-kullan`, { method: 'POST', body: { urun_id: x.urun_id, ikinci } }); onToast?.(`${x.ad}: ${r?.mesaj || 'seçildi'}`); onSecim?.(); }
    catch (e) { onToast?.(e?.message || 'Seçilemedi'); }
    setMesgul('');
  };
  const reddet = async () => {
    const sebep = await sor({ soru: `${sayim.konum_ad} sayımı reddedilsin mi? Stok DEĞİŞMEZ.`, giris: true, enAz: 5, ipucu: 'Sebep yaz (en az 5 harf) — kayıt iz olarak kalır.', tamam: 'Reddet' });
    if (!sebep || String(sebep).trim().length < 5) { if (sebep) onToast?.('Red sebebi en az 5 harf olmalı'); return; }
    setMesgul('red');
    try { const r = await api(`/evvel-yeni/depo/sayim/${encodeURIComponent(sayim.id)}/reddet`, { method: 'POST', body: { sebep: String(sebep) } }); onToast?.(r?.mesaj || 'Reddedildi'); onBitti?.(); }
    catch (e) { onToast?.(e?.message || 'Reddedilemedi'); }
    setMesgul('');
  };
  const hucre = { padding: '5px 8px', borderBottom: `1px solid ${R.cizgi}`, whiteSpace: 'nowrap' };
  return (
    <div style={{ border: `1px solid ${R.cizgi}`, borderRadius: 9, padding: 10, display: 'grid', gap: 8, background: 'var(--pi-paper)' }}>
      <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', fontSize: 13 }}>
        <b>{sayim.konum_ad}</b>
        <span style={{ color: R.not }}>{sayim.urun_adet} ürün sayıldı · <b style={{ color: sayim.fark_adet ? R.amber : R.yesil }}>{sayim.fark_adet} üründe fark</b>{sayim.kim ? ` · ${sayim.kim}` : ''}{sayim.net_tl != null && <> · net <b style={{ color: sayim.net_tl < 0 ? R.kirmizi : R.yesil }}>{tlKisa(sayim.net_tl)}</b></>}{sayim.fiyatsiz ? ` · ${sayim.fiyatsiz} ürün fiyatsız` : ''}</span>
        {(sayim.satirlar || []).length > farkli.length && <Dugme kucuk onClick={() => setHepsi((x) => !x)}>{hepsi ? 'Yalnız farklılar' : `Hepsini göster (${(sayim.satirlar || []).length})`}</Dugme>}
      </div>
      <div style={{ overflowX: 'auto' }}>
        <table style={{ borderCollapse: 'collapse', fontSize: 13, width: '100%', minWidth: 380 }}>
          <thead><tr style={{ textAlign: 'left', color: R.not, fontSize: 11.5, textTransform: 'uppercase' }}>
            <th style={hucre}>Ürün</th><th style={{ ...hucre, textAlign: 'right' }}>Sistem</th>
            <th style={{ ...hucre, textAlign: 'right' }}>Sayılan</th><th style={{ ...hucre, textAlign: 'right' }}>Fark</th><th style={{ ...hucre, textAlign: 'right' }}>Tutar</th>
          </tr></thead>
          <tbody>
            {liste.map((x) => (
              <tr key={x.urun_id} style={x.supheli ? { background: 'rgba(200,40,40,.08)' } : undefined}>
                <td style={hucre}>{x.ad}{x.birim ? <span style={{ color: R.not, fontSize: 11.5 }}> · {x.birim}{x.sayim_ici ? ` (1 = ${x.sayim_ici} tane)` : ''}</span> : null}
                  {x.atlandi ? <div style={{ color: R.not, fontSize: 11.5 }}>{x.atlandi} — onayda atlanır</div> : null}
                  {x.supheli ? <div style={{ color: R.kirmizi, fontSize: 11.5, fontWeight: 700 }}>⚠ paket yerine tane yazılmış olabilir</div> : null}
                  {x.ikinci != null ? <div style={{ fontSize: 12, whiteSpace: 'normal', color: R.metin2 }}>
                    👥 ikinci sayım ({x.ikinci_kim}): <b>{adet(x.ikinci)}</b> {x.ikinci_fark === (x.ilk || x).fark ? <b style={{ color: R.yesil }}>iki sayım aynı farkı verdi ✓</b>
                      : <>· fark {x.ikinci_fark > 0 ? '+' : ''}{adet(x.ikinci_fark)}{x.ilk ? ` (ilk ${adet(x.ilk.sayilan)})` : ''} <Dugme kucuk disabled={!!mesgul} onClick={() => sec(x, !x.ikinci_gecerli)}>{x.ikinci_gecerli ? 'İlk sayıma dön' : 'İkinci sayımı kullan'}</Dugme></>}</div> : null}
                  {x.koli_eksik ? <div style={{ color: R.amber, fontSize: 11.5, fontWeight: 700 }}>📦 tam {x.koli_eksik} {x.koli_ici >= 50 ? 'fişek' : 'koli'} ({x.koli_ici}'li) eksik — açılıp satılmış, Ürün Aç girilmemiş: onayda kayıp değil TÜKETİM (gider) yazılır</div> : null}</td>
                <td style={{ ...hucre, textAlign: 'right', color: R.metin2 }}>{adet(x.defter)}</td>
                <td style={{ ...hucre, textAlign: 'right' }}><b>{adet(x.sayilan)}</b></td>
                <td style={{ ...hucre, textAlign: 'right', color: x.fark > 0 ? R.yesil : x.fark < 0 ? R.kirmizi : R.not, fontWeight: x.fark ? 700 : 400 }}>
                  {x.fark > 0 ? '+' : ''}{adet(x.fark)}</td>
                <td style={{ ...hucre, textAlign: 'right', color: R.metin2 }}>{x.tl != null ? tlKisa(x.tl) : x.fark ? 'fiyat yok' : ''}</td>
              </tr>))}
            {!liste.length && <tr><td colSpan={5} style={{ ...hucre, color: R.yesil }}>Fark yok — sayım sistemle birebir tuttu ✓</td></tr>}
          </tbody>
        </table>
      </div>
      <div style={{ fontSize: 11.5, color: R.not }}>“Sistem” sütunu SAYIM ANINDAKİ defterdir. Onaylarsan bu fark güncel stoğa eklenir — sayımdan sonra gelen / çıkan mal silinmez.</div>
      {sayim.bilgi && <div style={{ fontSize: 12.5, color: R.metin2 }}>ℹ️ {sayim.bilgi}</div>}
      {supheli.length > 0 && (
        <div style={{ color: R.kirmizi, fontSize: 12.5, fontWeight: 700 }}>⚠ {supheli.length} üründe sayı paket içi tane kadar ya da fazla — tane yazılmış olabilir. Emin değilsen reddet, şube yeniden saysın.</div>)}
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <Dugme ana disabled={!!mesgul} onClick={onayla}>{mesgul === 'onay' ? 'İşleniyor…' : '✓ Tümünü onayla'}</Dugme>
        <Dugme kucuk disabled={!!mesgul} onClick={reddet}>{mesgul === 'red' ? 'Reddediliyor…' : 'Reddet'}</Dugme>
      </div>
    </div>
  );
}

// 📦 İSTENEN SAYIMLAR (adım 154 · sahip 10 Kas "her kırmızı yanan yere sayım iste" · Fable L4b: sonuç Bekleyen işler'i şişirmez, burada)
// Açık istek (şube paneli sayılana kadar kilitli) + son 7 günün sonucu (sayan · fark). Sunucu: evvel_yeni_panel_api urun_sayim_*.
// 📦 adım 176 (sahip 14 Ara "depodan ben onaylayınca düşmesi lazım"): bar sayımında yakalanan ÜRÜN AÇ GİRİLMEMİŞ satırları Depo'da da —
// Yapılacak işler ile TEK kaynak (/bar/ac-eksik/liste), aynı düğmeler.
function AcEksikListesi({ onToast, onDegisti }) {
  const [l, setL] = useState(null);
  const [n, setN] = useState({});   // adım 178: önerilen (50) hazır gelir, gerekirse elle düzeltilir
  const yukle = useCallback(() => { api('/evvel-yeni/bar/ac-eksik/liste').then((r) => setL(r.satirlar || [])).catch(() => setL([])); }, []);
  useEffect(() => { yukle(); }, [yukle]);
  if (!l || !l.length) return null;
  const yap = async (x, dus) => {
    if (!dus && !(await sor({ soru: `${x.sube} · ${x.urun} · ${tKisa(x.gun)}: sayım hatası mı?`, ipucu: 'Listeden kalkar, stoğa dokunulmaz.', tamam: 'Sayım hatası' }))) return;
    try {
      const k_ = `${x.sube_id}${x.gun}${x.urun_id}`;
      const a = Number(n[k_] ?? x.oneri);
      if (dus && (!a || a < x.eksik)) { onToast?.(`En az ${x.eksik} adet olmalı (akşam sayımı bu kadar fazla)`); return; }
      // adım 180 (Codex P1-2): kanıt görülmeden düşülmesin — depoya / gidere etkisi + o günün Ürün Aç kaydı + reddedilen denemeler
      if (dus && !(await sor({ soru: `${x.sube} · ${x.urun} · ${tKisa(x.gun)}: ${a} adet düşülsün mü?`,
        ipucu: `Depodan ${a} adet bara geçer · ${a - x.eksik > 0 ? `${a - x.eksik} adet tüketim (gider) yazılır` : 'gidere bir şey girmez'}`
          + (x.kayitli ? ` · Bilgi: o gün personel ${x.kayitli} adet Ürün Aç girmiş — ikinci koli mi açıldı, sayım mı yanlış, kontrol et` : '')
          + (x.retler?.length ? ` · ${x.retler.length} REDDEDİLEN deneme var` : ''), tamam: `${a} adet düş` }))) return;
      const r = await api(`/evvel-yeni/bar/ac-eksik/${dus ? 'dus' : 'yoksay'}`, { method: 'POST', body: { sube_id: x.sube_id, gun: x.gun, urun_id: x.urun_id, ...(dus ? { adet: a, beklenen_eksik: x.eksik, beklenen_oneri: x.oneri } : {}) } });   // adım 180 (Codex 3./4. tur): satır değiştiyse sunucu 409
      onToast?.(r?.mesaj || 'Tamam'); yukle(); onDegisti?.();
    } catch (e) { onToast?.(e.message); }
  };
  return (
    <div style={{ ...kart, padding: 12, display: 'grid', gap: 6, border: `2px solid ${R.amber}` }}>
      <b>📦 Ürün aç girilmemiş — {l.length} satır</b>
      <div style={{ fontSize: 12, color: R.not }}>Akşam bar sayımı (sabah + açılan)'dan fazla çıktı: depodan bara koli / fişek geçmiş, Ürün Aç girilmemiş. Düşünce depo azalır, satılan gidere girer.</div>
      {l.map((x) => (
        <div key={`${x.sube_id}${x.gun}${x.urun_id}`} style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', borderTop: `1px solid ${R.cizgi}`, paddingTop: 6, fontSize: 13 }}>
          <span style={{ flex: 1, minWidth: 240 }}><b>{x.sube} · {x.urun} · {tKisa(x.gun)}</b>
            <span style={{ color: R.not }}> — sabah {x.acilis} + açılan {x.acilan} → akşam {x.kapanis}: {x.sayim_suphe ? `${x.ham_fark} fazla (${x.sayim_suphe}'i sabah sayımıyla açıklanıyor, dün akşam ${x.dun_kapanis}) → kalan ${x.eksik}` : `${x.eksik} fazla`} · {x.koli_ici > 1 ? `${x.oneri / x.koli_ici} ${x.birim_adi} (${x.oneri} adet), ${x.satilan} satılmış` : `${x.oneri} adet`}</span>
            {/* adım 180: personel "girdim" diyorsa cevap — sistemin REDDETTİĞİ Ürün Aç denemeleri (saat · kim · sebep) */}
            {(x.retler || []).map((r, i) => <div key={i} style={{ color: R.kirmizi, fontSize: 12, fontWeight: 700 }}>⚠ Reddedilen Ürün Aç: {r.saat} · {r.personel} · {r.adet ?? '?'} adet · {r.sebep}</div>)}</span>
          {yapabilir('depo.sayim.islem') && <>
            <input inputMode="numeric" value={n[`${x.sube_id}${x.gun}${x.urun_id}`] ?? x.oneri} title="Düşülecek adet — gerekirse düzelt"
              onChange={(e) => setN((o) => ({ ...o, [`${x.sube_id}${x.gun}${x.urun_id}`]: e.target.value.replace(/\D/g, '').slice(0, 5) }))}
              style={{ ...ALAN, width: 70, textAlign: 'center', fontWeight: 800 }} />
            <Dugme kucuk ana onClick={() => yap(x, true)}>adet düş</Dugme>
            <Dugme kucuk onClick={() => yap(x, false)}>Sayım hatası</Dugme>
</>}
        </div>))}
    </div>
  );
}

// 📦 adım 180 (sahip 18 Ara Zafer "biz girdik diyor" · Codex): sistemin REDDETTİĞİ Ürün Aç denemeleri — son 14 gün. Ret izi sunucuda
// vardı ama merkezde yalnız kapanış retleri görünüyordu. Uyarı satırı düşülüp kapansa da kanıt burada kalır. Salt okur.
function UrunAcRetleri() {
  const [l, setL] = useState(null);
  const [hata, setHata] = useState('');   // Codex 2. tur P2-5: "okunamadı" ile "ret yok" aynı görünmesin
  const yukle = useCallback(() => { setHata(''); api('/evvel-yeni/panel/urun-ac-retleri?gun=14').then((r) => setL(r.satirlar || [])).catch((e) => { setL(null); setHata(e?.message || 'okunamadı'); }); }, []);
  useEffect(() => { yukle(); }, [yukle]);
  if (hata) return (<div style={{ ...kart, padding: 10, fontSize: 12.5, color: R.amber, display: 'flex', gap: 8, alignItems: 'center' }}>
    ⚠ Reddedilen Ürün Aç denemeleri okunamadı ({hata}) — "ret yok" anlamına gelmez. <Dugme kucuk onClick={yukle}>Yeniden dene</Dugme></div>);
  if (!l || !l.length) return null;
  return (
    <div style={{ ...kart, padding: 12, display: 'grid', gap: 4 }}>
      <b>⚠ Reddedilen Ürün Aç denemeleri — son 14 gün</b>
      <div style={{ fontSize: 12, color: R.not }}>Personel gönderdi, sistem kabul etmedi — stok düşmedi. Personel "girdim" diyorsa sebebi burada.</div>
      {l.map((x) => x.denemeler.map((d, i) => (
        <div key={`${x.sube_id}${x.gun}${x.urun_id}${i}`} style={{ fontSize: 12.5, borderTop: `1px solid ${R.cizgi}`, paddingTop: 4 }}>
          <b>{x.sube_id.replace('sube-', '').toLocaleUpperCase('tr')} · {x.urun} · {tKisa(x.gun)}</b>
          <span style={{ color: R.not }}> — {d.saat} · {d.personel} · {d.adet ?? '?'} adet · </span><span style={{ color: R.kirmizi }}>{d.sebep}</span>
        </div>)))}
    </div>
  );
}

function IstenenSayimlar({ istekler, adlar, yukle, onToast, bekleyenler, onOnay }) {
  const [mesgul, setMesgul] = useState('');
  const [acikId, setAcikId] = useState('');   // 📋 8 Ara: sonucu incele — tek tek bakılabilsin
  const bekleyen = (konum) => (bekleyenler || []).find((b) => b.konum === konum);
  // adım 167: 7 günden eski istekten gelen BEKLEYEN sayım şeritten kayboluyordu (istek listesi son 7 gün) → hem görünmüyor
  // hem de aynı konumda yeni sayımı 409 ile tıkıyordu. Bekleyen sayım varsa şerit HER ZAMAN görünür.
  if (!(istekler || []).length && !(bekleyenler || []).length) return null;
  const yer = (k) => (String(k || '').startsWith('bar:') ? 'bar' : 'depo');
  const iptal = async (x) => {
    if (!(await sor({ soru: `${x.sube} ${yer(x.konum)} sayım isteği iptal edilsin mi? Panel kilidi kalkar.`, tamam: 'Evet, iptal et' }))) return;
    setMesgul(x.id);
    try { const r = await api('/evvel-yeni/panel/urun-sayim-iptal', { method: 'POST', body: { onay_id: x.id } }); onToast?.(r?.mesaj || 'İptal edildi'); yukle(); }
    catch (e) { onToast?.(e?.message || 'İptal edilemedi'); }
    setMesgul('');
  };
  return (
    <div style={{ ...kart, padding: '10px 12px', display: 'grid', gap: 6, fontSize: 13 }}>
      <b>📋 İstenen sayımlar</b>
      {(bekleyenler || []).filter((b) => !(istekler || []).some((x) => x.konum === b.konum)).map((b) => (
        <div key={b.id} style={{ display: 'grid', gap: 6 }}>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <Cip tur="sari">onay bekliyor</Cip>
            <span style={{ flex: 1, minWidth: 220 }}><b>{b.konum_ad}</b> · {b.urun_adet} ürün · <b style={{ color: b.fark_adet ? R.amber : R.yesil }}>{b.fark_adet} fark</b></span>
            <Dugme kucuk ana onClick={() => setAcikId(acikId === b.konum ? '' : b.konum)}>{acikId === b.konum ? 'Kapat' : '🔍 Sonucu incele'}</Dugme>
          </div>
          {acikId === b.konum && <SayimSonucu sayim={b} onToast={onToast} onSecim={() => onOnay?.()} onBitti={() => { setAcikId(''); onOnay?.(); }} />}
        </div>))}
      {(istekler || []).map((x, i, hepsi) => ({ ...x, ilk: hepsi.findIndex((y) => y.konum === x.konum) === i })).map((x) => (
        <div key={x.id} style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <Cip tur={x.kapsam === 'tam' ? undefined : 'kirmizi'}>{x.kapsam === 'tam' ? '📋 tam' : '🔴 kırmızı'}</Cip>
          {x.acik ? <Cip tur="sari">{x.durum === 'isleniyor' ? (x.kapsam === 'tam' ? 'kaydediliyor' : 'onaylanıyor')
            : x.kapsam === 'tam' ? (x.ilerleme?.ustlenen_gecerli ? `${x.ilerleme.ustlenen} sayıyor · ${x.ilerleme.dolu}/${x.ilerleme.toplam}` : `telefonda bekliyor · ${x.ilerleme?.dolu || 0}/${x.ilerleme?.toplam || x.urun_sayi}`)
              : x.gonderildi ? 'sayıldı · onay bekliyor' : x.oto === 'ikinci' ? 'başka birini bekliyor' : x.oto ? 'bekliyor' : 'bekliyor · panel kilitli'}</Cip>
            : x.durum === 'onaylandi' ? <Cip tur={x.kuru ? undefined : 'yesil'}>{x.kuru ? 'deneme — stok yazılmadı' : 'sayıldı'}</Cip>
              : <Cip>{x.durum === 'iptal' ? 'iptal' : x.durum === 'sure_doldu' ? (x.oto ? 'yapılmadı' : 'süresi doldu (30 gün)') : x.durum === 'yapilmadi' ? 'yapılmadı' : x.durum}</Cip>}
          <span style={{ flex: 1, minWidth: 220 }}>
            <b>{x.sube}</b> · {yer(x.konum)} · {x.urun_sayi} ürün{x.oto ? ` · ${{ ay: 'ay sonu', hafta: 'haftalık', ikinci: 'ikinci sayım' }[x.oto] || 'otomatik'} (otomatik)` : x.isteyen ? ` · ${x.isteyen}` : ''}{x.istenme ? ` · ${tKisa(x.istenme.slice(0, 10))} ${x.istenme.slice(11, 16)}` : ''}
            {x.durum === 'onaylandi' && <> · sayan <b>{x.sayan || '?'}</b> · {x.farklar.length ? x.farklar.map((f) => `${adlar[f.urun_id] || 'ürün'} ${f.fark > 0 ? '+' : ''}${f.fark}`).join(', ') : 'fark yok ✓'}</>}
            {x.durum === 'iptal' && x.mesaj ? <span style={{ color: R.not }}> · {x.mesaj}</span> : null}
          </span>
          {x.ilk && bekleyen(x.konum) && <Dugme kucuk ana onClick={() => setAcikId(acikId === x.konum ? '' : x.konum)}>{acikId === x.konum ? 'Kapat' : '🔍 Sonucu incele'}</Dugme>}
          {x.acik && x.durum !== 'isleniyor' && yapabilir('depo.sayim.islem') && <Dugme kucuk disabled={mesgul === x.id} onClick={() => iptal(x)}>İptal</Dugme>}
          {x.ilk && acikId === x.konum && bekleyen(x.konum) && (
            <div style={{ flexBasis: '100%' }}><SayimSonucu sayim={bekleyen(x.konum)} onToast={onToast} onSecim={() => onOnay?.()} onBitti={() => { setAcikId(''); onOnay?.(); }} /></div>)}
        </div>
      ))}
    </div>
  );
}

function Nerede({ onToast }) {
  const [v, hata, yukle, setEvren] = useOzet();
  const [istekler, setIstekler] = useState(null);
  const istekYukle = useCallback(() => api('/evvel-yeni/panel/urun-sayim-istekleri').then((r) => setIstekler(r?.istekler || [])).catch(() => setIstekler([])), []);
  const [bekleyenler, setBekleyenler] = useState([]);   // 📋 8 Ara: merkez onayı bekleyen sayımlar (yan yana tablo)
  const bekYukle = useCallback(() => api('/evvel-yeni/depo/sayim/bekleyenler').then((r) => setBekleyenler(r?.sayimlar || [])).catch(() => setBekleyenler([])), []);
  useEffect(() => { istekYukle(); bekYukle(); }, [istekYukle, bekYukle]);
  const sayimIste = async (k, liste) => {   // 📦 adım 154: kırmızı ürünlerin sayımı şubeden istenir
    const sube = (k.ad || '').replace(' · bar', '');
    if (!(await sor({ soru: `${sube} ${k.id.startsWith('bar:') ? 'bar' : 'depo'} · ${liste.length} ürün sayılsın mı? (${liste.slice(0, 4).map((x) => x.ad).join(', ')}${liste.length > 4 ? '…' : ''}) — şube paneli sayılana kadar kilitlenir.`, tamam: '📦 Sayım iste' }))) return;
    try {
      const r = await api('/evvel-yeni/panel/urun-sayim-istek', { method: 'POST', body: { konum: k.id, urun_idler: liste.map((x) => x.urun_id) } });
      onToast?.(r?.mesaj || 'Sayım istendi'); istekYukle();
    } catch (e) { onToast?.(e?.message || 'Sayım istenemedi'); }
  };
  const tamIste = async (k) => {   // 📋 adım 156: bütün ürünler — sayım personelin telefonunda (Codex karar A)
    const sube = (k.ad || '').replace(' · bar', '');
    const bar = k.id.startsWith('bar:');
    if (!(await sor({ soru: `${sube} ${bar ? 'bar' : 'depo'} · BÜTÜN ürünler sayılsın mı? Şube paneli sayılana kadar kilitlenir · sayım personelin telefonunda.`,
      ipucu: bar ? 'Kapanış bar\'ı zaten sayıyor — gün içi tam bar sayımı yalnız şüphe varsa, boş saatte iste.' : undefined, tamam: '📋 Bütün ürünleri say' }))) return;
    try {
      const r = await api('/evvel-yeni/panel/urun-sayim-istek', { method: 'POST', body: { konum: k.id, kapsam: 'tam' } });
      onToast?.(r?.mesaj || 'Sayım istendi'); istekYukle();
    } catch (e) { onToast?.(e?.message || 'Sayım istenemedi'); }
  };
  const [ara, setAra] = useState('');
  // F5.3 S-1: Bekleyen "Stok eksi › Depo" ?eksi=1 ile gelir → yalnız eksiler süzülü açılır
  const [sadeceEksi, setSadeceEksi] = useState(() => { try { return new window.URLSearchParams(window.location.search).get('eksi') === '1'; } catch { return false; } });
  const [ck, setCk] = useState(null);
  const izAc = async (s, k) => {
    try {
      const r = await api(`/evvel-yeni/depo/iz?urun_id=${encodeURIComponent(s.urun_id)}&konum=${encodeURIComponent(k.id)}`);
      setCk({
        tip: 'DEPO · NEREDE?', baslik: `${s.ad} · ${k.ad}`,
        alt: 'Bu ürünün bu konumdaki bütün hareketleri — en yeni üstte; kalan satır satır yürür.',
        kpi: [{ etiket: 'Kalan', deger: miktarYazi(r.kalan, s), renk: r.kalan < 0 ? R.kirmizi : undefined },
          ...(s.eski?.[k.id] != null ? [{ etiket: 'Eski sistem diyor', deger: miktarYazi(s.eski[k.id], s) }] : [])],
        not: r.kalan < 0 ? 'Eksi: bu konuma giriş (teslim al / kabul) girilmemiş ya da açılış sayımı yapılmamış olabilir.' : null,
        // sahip 19 Ara: "sayımlarda hepsi değil yalnız ilgili ürünü de sayım olarak isteyebilmeliyiz" — eksi olmasa da TEK ürün
        eylem: isteyebilir ? <div><Dugme kucuk ana onClick={() => { setCk(null); sayimIste(k, [s]); }}>📦 Yalnız bu ürünün sayımını şubeden iste</Dugme></div> : null,
        varsayilan: 'iz',
        tablo: {
          ad: 'İz', kolonlar: [{ ad: 'Gün' }, { ad: 'Ne', sar: true }, { ad: 'Nereden / nereye', sar: true }, { ad: 'Kim' }, { ad: 'Adet', sag: true }, { ad: 'Kalan', sag: true }],
          satirlar: r.iz.map((x) => [tKisa(x.gun), `${x.aciklama && x.aciklama !== x.tur ? x.aciklama : (IZ_TUR_AD[x.tur] || x.tur)}${x.iptal ? ` · İPTAL (${x.iptal_sebep || ''})` : ''}`, x.karsi, x.kim || '',
            // B81: kod adı ('ac') yerine Türkçe · iptal satırı kalanı değiştirmez → adet üstü çizili gösterilir (eklendi sanılmasın)
            { t: x.iptal ? `(${x.d > 0 ? '+' : ''}${x.d}) iptal` : `${x.d > 0 ? '+' : ''}${x.d}`, renk: x.iptal ? R.not : x.d > 0 ? R.yesil : R.kirmizi }, { t: String(x.kalan), kalin: true, renk: x.kalan < 0 ? R.kirmizi : undefined }]),
        },
      });
    } catch (e) { setCk({ tip: 'DEPO', baslik: 'İz okunamadı', not: e?.message }); }
  };
  const satirlar = useMemo(() => (v ? v.satirlar.filter((s) => (!ara || s.ad.toLocaleLowerCase('tr').includes(ara.toLocaleLowerCase('tr')))
    && (!sadeceEksi || s.eksi.length)) : []), [v, ara, sadeceEksi]);
  if (hata && !v) return <div className="pi"><style>{PI_CSS}</style><div style={{ ...kart, padding: 16, color: R.kirmizi }}>Depo okunamadı: {hata} <Dugme kucuk onClick={yukle}>Tekrar dene</Dugme></div></div>;
  if (!v) return <div className="pi"><style>{PI_CSS}</style><div style={{ color: R.not }}>Depo hesaplanıyor (ilk açılışta panel kayıtları aktarılıyor)…</div></div>;
  let sonKat = null;
  const hucre = { padding: '5px 8px', borderTop: '1px solid var(--pi-line)', fontSize: 13 };
  const subeK = v.konumlar.filter((k) => k.id.startsWith('depo:') || k.id.startsWith('bar:'));   // sahip: yolda / askıda kendi sekmesinde, burada karışmasın
  const isteyebilir = yapabilir('depo.sayim.islem') && (v.evren || 'yeni') === 'yeni';
  const kirmizi = (k) => v.satirlar.filter((s) => s.bakiye[k.id] < 0);
  const adlar = Object.fromEntries(v.satirlar.map((s) => [s.urun_id, s.ad]));
  return (
    <div className="pi" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <style>{PI_CSS}</style>
      <div style={{ display: 'flex', alignItems: 'flex-end', gap: 10, flexWrap: 'wrap' }}>
        <div><div className="pi-eyebrow">Evvel Yeni · Depo</div><h1 style={{ fontSize: 30 }}>Depo — Nerede?</h1></div>
        <EvrenSecimi v={v} setEvren={setEvren} />
        <span style={{ marginLeft: 'auto', display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          {v.eksi_sayi > 0 && <Cip tur="kirmizi">{v.eksi_sayi} hücre eksi</Cip>}
          <label style={{ fontSize: 13, display: 'flex', gap: 5, alignItems: 'center' }}><input type="checkbox" checked={sadeceEksi} onChange={(e) => setSadeceEksi(e.target.checked)} />yalnız eksiler</label>
          <input placeholder="Ürün ara…" value={ara} onChange={(e) => setAra(e.target.value)} style={{ ...alan, width: 180 }} />
        </span>
      </div>
      <div style={{ fontSize: 12.5, color: R.not }}>{v.not}</div>
      <IstenenSayimlar istekler={istekler} adlar={adlar} yukle={() => { istekYukle(); yukle(); }} onToast={onToast}
        bekleyenler={bekleyenler} onOnay={() => { bekYukle(); istekYukle(); yukle(); }} />
      <AcEksikListesi onToast={onToast} onDegisti={yukle} />
      <UrunAcRetleri />
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
        {v.konumlar.filter((k) => k.id.startsWith('depo:') || k.id.startsWith('bar:')).map((k) => (
          <Cip key={k.id} tur={k.acilis_sayimi ? 'yesil' : 'sari'}>{k.ad}: {k.acilis_sayimi ? `açılış sayımı var${k.son_sayim ? ` · son ${tKisa(k.son_sayim)}` : ''}` : 'açılış sayımı YOK'}</Cip>
        ))}
      </div>
      <div style={{ ...kart, overflowX: 'auto' }}>
        <table style={{ borderCollapse: 'collapse', width: '100%', minWidth: 760 }}>
          <thead><tr style={{ fontSize: 12, color: R.metin2, textAlign: 'right' }}>
            <th style={{ ...hucre, textAlign: 'left', borderTop: 'none' }}>Ürün</th>
            {subeK.map((k) => { const kr = isteyebilir ? kirmizi(k) : []; return (
              <th key={k.id} style={{ ...hucre, borderTop: 'none' }}>{k.ad}
                {kr.length > 0 && <div><Dugme kucuk onClick={() => sayimIste(k, kr)}>📦 Kırmızıları say ({kr.length})</Dugme></div>}
                {isteyebilir && <div><Dugme kucuk onClick={() => tamIste(k)}>📋 Bütün ürünleri say</Dugme></div>}</th>); })}
          </tr></thead>
          <tbody>{satirlar.map((s) => {
            const baslik = s.kategori !== sonKat ? s.kategori : null;
            sonKat = s.kategori;
            return (
              <React.Fragment key={s.urun_id}>
                {baslik && <tr><td colSpan={subeK.length + 1} style={{ ...hucre, fontWeight: 800, background: 'var(--pi-bg)' }}>{baslik}</td></tr>}
                <tr>
                  <td style={{ ...hucre, textAlign: 'left' }}>{s.ad}</td>
                  {subeK.map((k) => {
                    const b = s.bakiye[k.id];
                    // adım 168: hareketi olmuş ürün 0'a indiyse "0" (bitti, amber); bu konuma hiç girmemişse "·"
                    const bitti = !b && (s.hareketli || []).includes(k.id);
                    return (
                      <td key={k.id} style={{ ...hucre, textAlign: 'right', padding: 2 }}>
                        <button type="button" onClick={() => izAc(s, k)} title={s.eski?.[k.id] != null ? `eski sistem: ${s.eski[k.id]}` : bitti ? 'Kalmadı (0) — izi aç' : 'İzi aç'} style={{
                          width: '100%', border: 'none', background: b < 0 ? `color-mix(in srgb, ${R.kirmizi} 14%, transparent)` : 'transparent', cursor: 'pointer',
                          font: 'inherit', ...num, fontWeight: b || bitti ? 700 : 400, color: b < 0 ? R.kirmizi : b ? 'var(--pi-ink)' : bitti ? R.amber : R.not, padding: '4px 6px', borderRadius: 6, textAlign: 'right',
                        }}>{b || (bitti ? '0' : '·')}</button>
                        {b < 0 && isteyebilir && <button type="button" onClick={() => sayimIste(k, [s])} title="Bu ürünün sayımını şubeden iste"
                          style={{ border: 'none', background: 'transparent', color: R.kirmizi, cursor: 'pointer', fontSize: 11, padding: '0 4px', font: 'inherit' }}>📦 Sayım iste</button>}
                      </td>
                    );
                  })}
                </tr>
              </React.Fragment>
            );
          })}</tbody>
        </table>
      </div>
      <Cekmece v={ck} onKapat={() => setCk(null)} />
    </div>
  );
}

function Yoldakiler({ onToast, mod, baslikYok }) {
  const [v, setV] = useState(null);
  const [hata, setHata] = useState(null);
  const [evren, setEvren] = useState('');   // '' = sunucu seçer · 'eski' = geçiş (eski sistemden kalan açık sevkler) · 'yeni'
  const [acikPaket, setAcikPaket] = useState('');   // adım 165: açılmış paketin anahtarı (kalemleri göster)
  const yukle = useCallback(async () => {
    try { setV(await api('/evvel-yeni/depo/yolda' + (evren ? `?evren=${evren}` : ''))); setHata(null); } catch (e) { setHata(e?.message || 'okunamadı'); }
  }, [evren]);
  useEffect(() => { yukle(); }, [yukle]);
  // adım 165: kabul bekleyen KALEMLERİ paketine göre topla (eski sevklerde parti yok → her kalem kendi başına bir "paket")
  const paketle = (satirlar) => {
    const g = [];
    for (const x of satirlar) {
      const anahtar = x.parti ? `p:${x.parti}` : `k:${x.id}`;
      let o = g.find((y) => y.anahtar === anahtar);
      if (!o) { o = { anahtar, parti: x.parti || null, nereden: x.nereden, nereye: x.nereye, sevk_gunu: x.sevk_gunu, gun: x.gun, sevk_eden: x.sevk_eden, gec: false, satirlar: [] }; g.push(o); }
      o.satirlar.push(x); o.gec = o.gec || !!x.gec;
    }
    return g.map((o) => ({ ...o, acik: acikPaket === o.anahtar }));
  };
  const kabul = async (x) => {
    if (!(await sor({ soru: `${x.urun} (${x.sevk} adet) → ${x.nereye}\nŞube kabul etmedi. Merkez adına SEVK ADEDİYLE kabul edilsin mi?`, tamam: 'Merkez adına kabul et' }))) return;
    try { const r = await api(`/evvel-yeni/depo/yolda/${encodeURIComponent(x.id)}/merkez-kabul`, { method: 'POST', body: {} }); onToast?.(r.mesaj); yukle(); }
    catch (e) { onToast?.(e?.message || 'Kaydedilemedi'); }
  };
  const paketKabul = async (g) => {
    if (!(await sor({ soru: `📦 ${g.nereden} → ${g.nereye} · ${g.satirlar.length} ürün\nŞube bu paketi kabul etmedi. Paketin tamamı merkez adına SEVK ADEDİYLE kabul edilsin mi?`,
      vurgu: g.satirlar.slice(0, 4).map((x) => `${x.urun} ${x.sevk}`).join(' · ') + (g.satirlar.length > 4 ? ' …' : ''),
      ipucu: 'Şube sonradan sayarsa onun adedi geçer.', tamam: 'Merkez adına kabul et' }))) return;
    try { const r = await api(`/evvel-yeni/depo/sevk/${encodeURIComponent(g.parti)}/merkez-kabul`, { method: 'POST', body: {} }); onToast?.(r.mesaj); yukle(); }
    catch (e) { onToast?.(e?.message || 'Kaydedilemedi'); }
  };
  const coz = async (x, karar, soru) => {
    if (!(await sor({ soru, tamam: 'Evet, böyle kapat' }))) return;
    try { const r = await api(`/evvel-yeni/depo/yolda/${encodeURIComponent(x.id)}/fark-coz`, { method: 'POST', body: { karar } }); onToast?.(r.mesaj); yukle(); }
    catch (e) { onToast?.(e?.message || 'Kaydedilemedi'); }
  };
  if (hata && !v) return <div className="pi"><style>{PI_CSS}</style><div style={{ ...kart, padding: 16, color: R.kirmizi }}>{hata}</div></div>;
  if (!v) return <div className="pi"><style>{PI_CSS}</style><div style={{ color: R.not }}>Yoldakiler okunuyor…</div></div>;
  const hucre = { padding: '7px 9px', borderTop: '1px solid var(--pi-line)', fontSize: 13 };
  return (
    <div className="pi" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <style>{PI_CSS}</style>
      {!baslikYok && <div><div className="pi-eyebrow">Evvel Yeni · Depo</div><h1 style={{ fontSize: 30 }}>{mod === 'fark' ? 'Sevk farkları' : 'Yoldakiler'}</h1></div>}
      <div style={{ ...kart, padding: '8px 12px', display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', fontSize: 13 }}>
        <span style={{ color: R.not }}>Gösterilen:</span>
        <b>{v.evren === 'yeni' ? '🆕 Yeni sevkler (Sevk et)' : '🔁 Eski sistemden gelen sevkler (geçiş)'}</b>
        <span style={{ flex: 1 }} />
        <Dugme kucuk onClick={() => { setV(null); setEvren(v.evren === 'yeni' ? 'eski' : 'yeni'); }}>{v.evren === 'yeni' ? 'Eski açık sevklere bak' : 'Yeni sevklere bak'}</Dugme>
      </div>
      {/* adım 165 (sahip "kullanıcı ve yönlendirenin kafası karışıyor" · Codex L4b b): PAKET satırı — 5 ürünlük paket şube
          panelinde 1 kart, merkezde 5 satır + 5 ayrı onaydı. Artık paket tek satır, tek karar; "Ürünleri gör" ile açılır. */}
      {mod === 'yolda' && (<div style={{ ...kart, overflow: 'hidden' }}>
        <div style={{ padding: '10px 14px', fontWeight: 700 }}>🚚 Kabul bekleyen paketler {v.gec_sayi > 0 && <Cip tur="kirmizi">{v.gec_sayi} kalem {v.gec_gun}+ gündür yolda</Cip>}</div>
        {v.bekleyen.length === 0 ? <div style={{ padding: '0 14px 14px', color: R.not, fontSize: 13 }}>Yolda mal yok ✓</div> : (
          <table style={{ borderCollapse: 'collapse', width: '100%' }}><tbody>
            {paketle(v.bekleyen).map((g) => (
              <React.Fragment key={g.anahtar}>
                <tr style={{ background: g.gec ? `color-mix(in srgb, ${R.kirmizi} 8%, transparent)` : undefined }}>
                  <td style={{ ...hucre, whiteSpace: 'nowrap', borderBottom: g.acik ? 'none' : undefined }}>{g.sevk_gunu ? tKisa(g.sevk_gunu) : '—'}
                    <div style={{ fontSize: 11.5, color: g.gec ? R.kirmizi : R.not }}>{g.gun} gün</div></td>
                  <td style={{ ...hucre, borderBottom: g.acik ? 'none' : undefined }}><b>📦 {g.nereden} → {g.nereye}</b>
                    <div style={{ fontSize: 11.5, color: R.not }}>📤 Gönderen: <b>{g.sevk_eden || '—'}</b></div></td>
                  <td style={{ ...hucre, textAlign: 'right', ...num, fontWeight: 700, borderBottom: g.acik ? 'none' : undefined }}>{g.satirlar.length} ürün</td>
                  <td style={{ ...hucre, textAlign: 'right', whiteSpace: 'nowrap', borderBottom: g.acik ? 'none' : undefined }}>
                    <Dugme kucuk onClick={() => setAcikPaket(g.acik ? '' : g.anahtar)}>{g.acik ? 'Kapat' : 'Ürünleri gör'}</Dugme>{' '}
                    <Dugme kucuk onClick={() => (g.parti ? paketKabul(g) : kabul(g.satirlar[0]))}>Merkez adına kabul{g.satirlar.length > 1 ? ` (${g.satirlar.length} ürün)` : ''}</Dugme></td>
                </tr>
                {g.acik && (
                  <tr><td colSpan={4} style={{ ...hucre, paddingTop: 0 }}>
                    <div style={{ display: 'grid', gap: 2, fontSize: 12.5, color: R.not }}>
                      {g.satirlar.map((x) => <div key={x.id} style={{ display: 'flex', gap: 8 }}>
                        <span style={{ flex: 1 }}>{x.urun}</span><b style={{ ...num }}>{miktarYazi(x.sevk, x)}</b></div>)}
                    </div></td></tr>
                )}
              </React.Fragment>
            ))}
          </tbody></table>
        )}
      </div>)}
      {/* adım 165 (sahip "kafası karışıyor" · Codex L4b a): ÖNCE tek üçlü koşul vardı — hasar>0 ise yalnız hasar görünür,
          aynı kalemin eksiği HİÇ görünmezdi (Bekleyen işler "2 eksik · 3 hasarlı" derken burası yalnız "3 HASARLI" diyordu).
          Artık kalemin BÜTÜN farkları aynı anda, her biri kendi karar grubuyla; kapanan parça ✓ olarak kalır (hareketlerden
          TÜRETİLİR, ekran belleğinde tutulmaz); satır ancak hepsi kapanınca listeden düşer. */}
      {mod === 'fark' && (<div style={{ ...kart, overflow: 'hidden' }}>
        <div style={{ padding: '10px 14px', fontWeight: 700 }}>⚖️ Sevk ≠ kabul — her fark için ayrı karar ver; kalem ancak bütün farkları kapanınca listeden düşer</div>
        {v.fark.length === 0 ? <div style={{ padding: '0 14px 14px', color: R.not, fontSize: 13 }}>Fark yok ✓</div> : (
          <table style={{ borderCollapse: 'collapse', width: '100%' }}><tbody>
            {v.fark.map((x) => {
              // R4-5 (sim 25 Eki · Opus): karar düğmeleri dar hücrede ürün/şube sütununu eziyor, taşıyordu → aynı kaydın ALTINDA tam genişlik satır
              const gruplar = [
                x.hasar > 0 && { ad: `💔 ${miktarYazi(x.hasar, x)} hasarlı geldi`, kisa: '💔 Hasarlı', renk: R.amber, dugmeler: [
                  ['Fire yaz', 'hasar_fire', `${x.urun}: ${miktarYazi(x.hasar, x)} hasarlı FİRE yazılsın mı?`],
                  ['Kaynak stoğuna geri yaz', 'hasar_iade', `${x.urun}: ${miktarYazi(x.hasar, x)} hasarlı ${x.nereden} deposunun stoğuna GERİ yazılsın mı?`]] },
                x.fazla > 0 && { ad: `📈 +${miktarYazi(x.fazla, x)} fazla geldi (birim karışmış olabilir)`, kisa: '📈 Fazla', renk: R.amber, dugmeler: [
                  ['Gerçekten geldi', 'fazla_onay', `${x.urun}: ${miktarYazi(x.fazla, x)} fazla GERÇEKTEN geldi mi? Şube stoğuna eklensin mi?`],
                  ['Yanlış, reddet', 'fazla_ret', `${x.urun}: ${miktarYazi(x.fazla, x)} fazla yanlış (birim hatası) — reddedilsin mi?`]] },
                x.eksik > 0 && { ad: `📉 ${miktarYazi(x.eksik, x)} eksik geldi (deftere göre hâlâ yolda)`, kisa: '📉 Eksik', renk: R.kirmizi, dugmeler: [
                  ['Kayıp', 'kayip', `${x.urun}: ${miktarYazi(x.eksik, x)} KAYIP olarak kapatılsın mı?`],
                  ['Kaynak stoğuna geri yaz', 'iade', `${x.urun}: ${miktarYazi(x.eksik, x)} ${x.nereden} deposunun stoğuna GERİ yazılsın mı (hiç çıkmamış)?`],
                  ['Şube yanlış saydı', 'sube_saydi', `${x.urun}: gelen TAMMIŞ, şube yanlış saymış — ${miktarYazi(x.eksik, x)} şube stoğuna eklensin mi?`]] },
              ].filter(Boolean);
              return (
                <React.Fragment key={x.id}>
                  <tr>
                    <td style={{ ...hucre, whiteSpace: 'nowrap', borderBottom: 'none' }}>{x.sevk_gunu ? tKisa(x.sevk_gunu) : '—'}</td>
                    <td style={{ ...hucre, borderBottom: 'none' }}><b>{x.urun}</b><div style={{ fontSize: 11.5, color: R.not }}>{x.nereden} → {x.nereye}</div>
                      <div style={{ fontSize: 11.5, color: R.not }}>📤 Gönderen: <b>{x.sevk_eden || '—'}</b> · 📥 Kabul eden: <b>{x.kabul_eden || '—'}</b>{x.merkez_kabul ? ' (merkez adına — şube saymadı)' : ''}</div></td>
                    {/* Codex L4b c: "stoğa giren" ile "karar bekleyen" ayrı kavram — eski sütun çözülmemiş fazlayı kabule katıyordu */}
                    <td style={{ ...hucre, textAlign: 'right', whiteSpace: 'nowrap', ...num, borderBottom: 'none' }}>sevk {x.sevk} · stoğa giren {x.stoga_giren ?? x.kabul}</td>
                    <td style={{ ...hucre, textAlign: 'right', borderBottom: 'none' }}>
                      {gruplar.map((g) => <div key={g.ad} style={{ color: g.renk, fontWeight: 700 }}>{g.ad}</div>)}
                      {(x.cozum || []).map((c) => <div key={c} style={{ color: R.yesil, fontSize: 11.5, fontWeight: 400 }}>✓ {c}</div>)}
                      {gruplar.length > 0 && <div style={{ color: R.not, fontSize: 11.5, fontWeight: 400 }}>merkez kararı bekliyor</div>}
                    </td>
                  </tr>
                  {gruplar.map((g) => (
                    <tr key={g.ad}><td colSpan={4} style={{ ...hucre, paddingTop: 0, borderBottom: 'none' }}>
                      <div style={{ display: 'flex', gap: 6, justifyContent: 'flex-end', flexWrap: 'wrap', alignItems: 'center' }}>
                        <span style={{ color: R.not, fontSize: 12 }}>{g.kisa} →</span>{/* sim 13 Ara: tam cümle hem durumda hem düğme satırında yazıyordu (gürültü) */}
                        {g.dugmeler.map(([yazi, karar, soru]) => <Dugme key={karar} kucuk onClick={() => coz(x, karar, soru)}>{yazi}</Dugme>)}
                      </div></td></tr>
                  ))}
                </React.Fragment>
              );
            })}
          </tbody></table>
        )}
      </div>)}
    </div>
  );
}

// 🚚 SEVK ET (Basamak 5 S2 — sahip P2: depoda görünmese de yazılır + uyarı; pasta seçilemez: pastane şubeye doğrudan getirir)
const IZ_TUR_AD = { giris: 'Giriş', sevk: 'Sevk', kabul: 'Kabul', fazla_kabul: 'Fazla kabul', ac: 'Ürün aç', tuketim: 'Tüketim', fire: 'Fire', sayim: 'Sayım', acilis_sayim: 'Açılış sayımı', iade: 'İade', kayip: 'Kayıp', hasar: 'Hasar' };
// adım 165 (Codex L4b d): fark sürerken yeşil "✓ kabul edildi" demek yanlıştı — kabul alındı ≠ iş bitti
const DURUM_AD = { yolda: ['🚚 yolda', 'sari'], kismi: ['◐ kısmen kabul', 'sari'], kabul: ['✓ kabul edildi', 'yesil'],
  fark: ['⚖️ kabul alındı · fark kararı bekliyor', 'sari'], iptal: ['geri alındı', undefined] };

function SevkEt({ onToast }) {
  const [v, setV] = useState(null);
  const [hata, setHata] = useState(null);
  const [liste, setListe] = useState(null);
  const [deneme, setDeneme] = useState(false);
  const [hedef, setHedef] = useState('');
  const [kaynakSec, setKaynakSec] = useState('');   // boş = merkez depo; kapanan şubede mal kaldıysa o da seçilir
  const [ara, setAra] = useState('');
  const [adet, setAdet] = useTaslak('depo_sevk', {});    // urun_id → {birim_kodu: '3'} (adım 181: birimli; çevrim sunucuda)
  const [notu, setNotu] = useState('');
  const [istek, setIstek] = useState(yeniIstek);
  const [mesgul, setMesgul] = useState(false);
  const [sonuc, setSonuc] = useState(null);
  const yukle = useCallback(async () => {
    try { setV(await api('/evvel-yeni/depo/ozet?evren=yeni')); setHata(null); } catch (e) { setHata(e?.message || 'okunamadı'); }
    try { const l = await api('/evvel-yeni/depo/sevkler'); setListe(l.partiler); setDeneme(!!l.deneme); } catch { setListe([]); }
  }, []);
  useEffect(() => { yukle(); }, [yukle]);
  const urunler = useMemo(() => (v?.satirlar || []).filter((u) => u.takip !== 'gununde' && !u.katalog_disi), [v]);   // eşleşmeyen ve pasif ürün sevk edilmez (F2 R4-9)
  if (hata && !v) return <div className="pi"><style>{PI_CSS}</style><div style={{ ...kart, padding: 16, color: R.kirmizi }}>{hata}</div></div>;
  if (!v) return <div className="pi"><style>{PI_CSS}</style><div style={{ color: R.not }}>Ürünler okunuyor…</div></div>;
  const kapaliSube = [...new Map(v.konumlar.filter((k) => k.kapali).map((k) => [k.sube_id, k])).values()];
  const kapaliAd = (k) => String(k.ad).replace(' · bar', '');
  const kapaliSec = kapaliSube.find((k) => k.sube_id === kaynakSec);
  const merkez = kapaliSec ? { ...kapaliSec, id: `depo:${kapaliSec.sube_id}`, ad: kapaliAd(kapaliSec) } : v.konumlar.find((k) => k.merkez);
  const hedefler = v.konumlar.filter((k) => k.id.startsWith('depo:') && !k.kapali && k.id !== merkez?.id);
  const eldeki = (u) => (merkez ? ((u.bakiye || {})[merkez.id] || 0) + (kapaliSec ? (u.bakiye || {})[`bar:${kapaliSec.sube_id}`] || 0 : 0) : 0);
  const toplam = (u) => { const t = toplamGoster(u, adet[u.urun_id]); return t ? t.deger : 0; };   // YALNIZ gösterim
  const secili = urunler.filter((u) => toplam(u) > 0);
  const gonder = async () => {
    if (!hedef) { onToast?.('Hangi şubeye? Hedef seç'); return; }
    if (!secili.length) { onToast?.('En az bir ürün seç'); return; }
    const bozukS = urunler.filter((u) => gecersizMi(u, adet[u.urun_id]));
    if (bozukS.length) { onToast?.(`Yalnız tam sayı yaz: ${bozukS.slice(0, 3).map((u) => u.ad).join(', ')}`); return; }
    const tamDegil = secili.filter((u) => !toplamGoster(u, adet[u.urun_id])?.tam);
    if (tamDegil.length) { onToast?.(`Tam birim etmiyor: ${tamDegil.slice(0, 3).map((u) => u.ad).join(', ')}`); return; }
    const h = hedefler.find((k) => k.sube_id === hedef);
    if (!(await sor({ soru: `${merkez?.ad || 'Merkez depo'} → ${h?.ad}\n\n${secili.map((u) => `• ${u.ad}: ${miktarYazi(toplam(u), u)}`).join('\n')}\n\nYola çıksın mı?`, tamam: '🚚 Yola çıkar' }))) return;
    setMesgul(true);
    try {
      const r = await api('/evvel-yeni/depo/sevk', { method: 'POST',
        body: { hedef, ...(kapaliSec ? { kaynak: kapaliSec.sube_id } : {}), istek_id: istek, not_: notu.trim() || null, kalemler: secili.map((u) => ({ urun_id: u.urun_id, miktar: parcalar(u, adet[u.urun_id]) })) } });
      setSonuc(r); onToast?.(r.mesaj);
      if (!r.kuru) { setAdet({}); setNotu(''); }
      setIstek(yeniIstek()); yukle();
    } catch (e) { onToast?.(e?.message || 'Gönderilemedi'); } finally { setMesgul(false); }
  };
  const geriAl = async (p) => {
    const sebep = await sor({ soru: `${p.nereye} paketi geri alınsın mı?`, ipucu: 'Şube henüz kabul etmedi. Sebep yaz (en az 3 harf).', giris: true, tamam: 'Paketi geri al' });
    if (!sebep || sebep.trim().length < 3) return;
    const gonderIptal = (sayimda) => api(`/evvel-yeni/depo/sevk/${encodeURIComponent(p.id)}/iptal`, { method: 'POST', body: { sebep: sebep.trim(), sayimda } });
    try { const r = await gonderIptal(); onToast?.(r.mesaj); yukle(); }
    catch (e) {
      if (!/sayılırken depoda mıydı/.test(e?.message || '')) { onToast?.(e?.message || 'Geri alınamadı'); return; }
      const c = await sor({ soru: e.message, ipucu: 'Depodaysa stok sayılan rakamda kalır. Yoldaydı ve geri geldiyse stoğa eklenir.',
        secenekler: [{ deger: 'yolda', ad: 'Yoldaydı, geri geldi' }, { deger: 'depoda', ad: 'Depodaydı, hiç çıkmadı' }] });
      if (!c) return;
      try { const r = await gonderIptal(c); onToast?.(r.mesaj); yukle(); } catch (e2) { onToast?.(e2?.message || 'Geri alınamadı'); }
    }
  };
  const q = ara.trim().toLocaleLowerCase('tr');
  const gorunen = q ? urunler.filter((u) => u.ad.toLocaleLowerCase('tr').includes(q)) : urunler;
  let sonKat = null;
  return (
    <div className="pi" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <style>{PI_CSS}</style>
      <div><div className="pi-eyebrow">Evvel Yeni · Depo</div><h1 style={{ fontSize: 30 }}>Sevk et</h1></div>
      {deneme && <div style={{ ...kart, padding: '8px 12px', fontSize: 13, borderLeft: `5px solid ${R.amber}` }}>
        🧪 <b>DENEME</b> — 1 Kasım'a kadar gönderilen paket KAYDEDİLMEZ (gerçek sevk eski sistemden). Ekranı denemek için kullanabilirsin.</div>}
      <div style={{ fontSize: 12.5, color: R.not }}>{merkez?.ad || 'Merkez depo'} → şube. Şube, paneldeki <b>Depodan gelen</b>'de adetleri GÖRMEDEN sayıp kabul eder;
        eksik / fazla / hasarlı gelen <b>Sevk farkları</b>'na düşer. Depoda görünmeyen ürün de gönderilebilir (uyarı verir). 🍰 Pasta burada yok — pastane şubeye doğrudan getirir.</div>
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
        {kapaliSube.length > 0 && <select value={kaynakSec} onChange={(e) => { setKaynakSec(e.target.value); setAdet({}); setHedef(''); }} style={{ ...alan, width: 'auto' }}>
          <option value="">Merkez depodan</option>
          {kapaliSube.map((k) => <option key={k.sube_id} value={k.sube_id}>{kapaliAd(k)} şubesinden</option>)}
        </select>}
        <select value={hedef} onChange={(e) => setHedef(e.target.value)} style={{ ...alan, width: 'auto' }}>
          <option value="">— Hangi şubeye? —</option>
          {hedefler.map((k) => <option key={k.id} value={k.sube_id}>{k.ad}</option>)}
        </select>
        <input placeholder="Ürün ara…" value={ara} onChange={(e) => setAra(e.target.value)} style={{ ...alan, width: 200 }} />
        <span style={{ marginLeft: 'auto', fontSize: 13, color: R.not }}>{secili.length} ürün · {secili.reduce((t, u) => t + toplam(u), 0)} adet</span>
      </div>
      <div style={{ ...kart, padding: 10, display: 'flex', flexDirection: 'column', gap: 2, maxHeight: '55vh', overflow: 'auto' }}>
        {gorunen.map((u) => {
          const baslik = u.kategori !== sonKat ? u.kategori : null;
          sonKat = u.kategori;
          const dep = eldeki(u);
          if (kapaliSec && dep <= 0) return null;
          const t = toplam(u);
          return (
            <React.Fragment key={u.urun_id}>
              {baslik && <div style={{ fontWeight: 800, padding: '8px 4px 4px' }}>{baslik}</div>}
              <div style={{ display: 'flex', gap: 8, alignItems: 'center', padding: '3px 4px', borderTop: '1px solid var(--pi-line)', flexWrap: 'wrap' }}>
                <span style={{ flex: 1, minWidth: 140, fontSize: 14 }}>{u.ad}<span style={{ fontSize: 11.5, color: dep < t ? R.kirmizi : R.not }}> · depoda {dep}</span>{u.birim && u.birim !== 'adet' && <span style={{ fontSize: 11.5, fontWeight: 700, color: R.amber }}> · 📦 {u.birim} sayısı{u.sayim_ici ? ` (1 ${u.birim} = ${u.sayim_ici} tane)` : ''}</span>}</span>
                <MiktarGir u={u} deger={adet[u.urun_id]} degis={(d) => setAdet((o) => ({ ...o, [u.urun_id]: d }))} stil={{ ...alan, width: 64, textAlign: 'right' }} />
              </div>
            </React.Fragment>
          );
        })}
      </div>
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
        <input placeholder="Not (isteğe bağlı) — adet YAZMA, şube görür (kör sayım)" value={notu} maxLength={300} onChange={(e) => setNotu(e.target.value)} style={{ ...alan, flex: 1, minWidth: 200 }} />
        <Dugme ana onClick={gonder} disabled={mesgul || !hedef || !secili.length}>{mesgul ? 'Gönderiliyor…' : '🚚 Yola çıkar'}</Dugme>
      </div>
      {sonuc && <div style={{ ...kart, padding: 12, borderLeft: `5px solid ${sonuc.kuru ? R.amber : sonuc.eksi?.length ? R.kirmizi : R.yesil}`, fontSize: 13.5 }}>{sonuc.mesaj}</div>}
      <div style={{ ...kart, overflow: 'hidden' }}>
        <div style={{ padding: '10px 14px', fontWeight: 700 }}>📋 Son paketler (14 gün)</div>
        {!liste ? <div style={{ padding: '0 14px 14px', color: R.not }}>Okunuyor…</div>
          : liste.length === 0 ? <div style={{ padding: '0 14px 14px', color: R.not, fontSize: 13 }}>Henüz paket yok.</div>
          : liste.map((p) => (
            <div key={p.id} style={{ padding: '8px 14px', borderTop: '1px solid var(--pi-line)', fontSize: 13, opacity: p.durum === 'iptal' ? 0.55 : 1 }}>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                <b>{tKisa(p.gun)}</b><span>{p.nereden} → <b>{p.nereye}</b></span><Cip tur={DURUM_AD[p.durum][1]}>{DURUM_AD[p.durum][0]}</Cip>
                <span style={{ color: R.not }}>{p.kim}</span><span style={{ flex: 1 }} />
                {p.durum === 'yolda' && <Dugme kucuk onClick={() => geriAl(p)}>Geri al</Dugme>}
              </div>
              <div style={{ color: R.not, marginTop: 2 }}>
                {p.kalemler.map((k) => `${k.ad} ${k.adet}${k.kabul != null ? ` → ${k.kabul}` : ''}${k.hasar ? ` (hasarlı ${k.hasar})` : ''}${k.fazla ? ` (+${k.fazla})` : ''}`).join(' · ')}
                {p.not ? ` · 📝 ${p.not}` : ''}{p.iptal_sebep ? ` · geri alma: ${p.iptal_sebep}` : ''}</div>
            </div>
          ))}
      </div>
    </div>
  );
}

function DepoSayim({ onToast }) {
  const [v, hata, yukle, setEvren] = useOzet();
  const [taslak, setTaslak] = useTaslak('depo_sayim', {});   // {konum, deger, an}: sayfa kapanırsa yarım sayım geri gelir
  const [konum, setKonum] = useState(taslak.konum || '');
  const deger = taslak.konum === konum ? taslak.deger || {} : {};
  const setDeger = (d) => setTaslak(Object.keys(d).length ? { konum, deger: d, an: yazildi.current } : {});
  const [acilis, setAcilis] = useState(false);
  const [mesgul, setMesgul] = useState(false);
  const [sonuc, setSonuc] = useState(null);
  const yazildi = useRef(taslak.an || {});   // ürün → son yazıldığı an; fark o andaki stoğa göre kurulur
  useEffect(() => {
    if (v && (!konum || !v.konumlar.some((x) => x.id === konum))) {
      const k = v.konumlar.find((x) => x.id.startsWith('depo:'));
      if (k) { setKonum(k.id); setAcilis(!k.acilis_sayimi); }
    }
  }, [v, konum]);
  if (hata && !v) return <div className="pi"><style>{PI_CSS}</style><div style={{ ...kart, padding: 16, color: R.kirmizi }}>{hata}</div></div>;
  if (!v) return <div className="pi"><style>{PI_CSS}</style><div style={{ color: R.not }}>Ürünler okunuyor…</div></div>;
  const k = v.konumlar.find((x) => x.id === konum);
  const urunler = v.satirlar.filter((u) => u.takip !== 'gununde');   // Codex: eşleşmeyen (eski kodlu) de sayılır · Fable: pasta sayılmaz
  const kaydet = async () => {
    // adım 181 (sahip 19 Ara · Tema 18.12 Plastik Kapak 17.400 'fişek'): sayı BİRİMİYLE gider, sunucu çevirir
    const byId = Object.fromEntries(urunler.map((u) => [u.urun_id, u]));
    const bozuk = Object.entries(deger).filter(([id, d]) => gecersizMi(byId[id], d)).map(([id]) => byId[id]?.ad);
    if (bozuk.length) { onToast?.(`Yalnız tam sayı yaz: ${bozuk.slice(0, 3).join(', ')}`); return; }
    const tamDegil = Object.entries(deger).filter(([id, d]) => { const t = toplamGoster(byId[id], d); return t && !t.tam; }).map(([id]) => byId[id]?.ad);
    if (tamDegil.length) { onToast?.(`Tam ${tamDegil.length > 1 ? 'birim' : 'paket/fişek'} etmiyor: ${tamDegil.slice(0, 3).join(', ')}`); return; }
    // Codex P3-3: eski katalog (geçiş) sunucuda çevrilmez — orada toplam sayı gider
    const satirlar = Object.entries(deger).map(([urun_id, d]) => (v.evren === 'eski'
      ? { urun_id, sayilan: toplamGoster(byId[urun_id], d)?.deger ?? null, miktar: parcalar(byId[urun_id], d) }
      : { urun_id, miktar: parcalar(byId[urun_id], d) })).filter((x) => x.miktar).map((x) => (v.evren === 'eski' ? { urun_id: x.urun_id, sayilan: x.sayilan } : x));
    const gecen = (id) => (yazildi.current[id] ? Math.max(0, Math.round((Date.now() - yazildi.current[id]) / 1000)) : 0);
    if (!satirlar.length) { onToast?.('En az bir ürün say'); return; }
    const ozetler = satirlar.slice(0, 6).map((x) => `${byId[x.urun_id]?.ad}: ${x.miktar ? x.miktar.map((p) => `${p.adet} ${p.birim}`).join(' + ') : `${x.sayilan} ${byId[x.urun_id]?.birim || ''}`}`);   // Codex 2. tur P2-4: eski katalogda miktar yok
    if (!(await sor({ soru: `${k?.ad} · ${satirlar.length} ürün ${acilis ? 'AÇILIŞ SAYIMI' : 'sayımı'} olarak kaydedilsin mi?`,
      ipucu: ozetler.join(' · ') + (satirlar.length > 6 ? ` · +${satirlar.length - 6} ürün` : ''), tamam: 'Kaydet' }))) return;
    setMesgul(true);
    try {
      const r = await api('/evvel-yeni/depo/sayim', { method: 'POST', body: { konum, satirlar: satirlar.map((x) => ({ ...x, once_sn: gecen(x.urun_id) })), acilis, evren: v.evren } });
      onToast?.(r.mesaj); setSonuc(r); setDeger({}); yazildi.current = {}; yukle();
      try { window.scrollTo({ top: 0, behavior: 'smooth' }); } catch { /* yut */ }   // farklar üstte
    } catch (e) { onToast?.(e?.message || 'Kaydedilemedi'); } finally { setMesgul(false); }
  };
  let sonKat = null;
  return (
    <div className="pi" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <style>{PI_CSS}</style>
      <div><div className="pi-eyebrow">Evvel Yeni · Depo</div><h1 style={{ fontSize: 30 }}>Depo sayımı</h1></div>
      <EvrenSecimi v={v} setEvren={(x) => { setEvren(x); setDeger({}); setKonum(''); }} />
      <div style={{ fontSize: 12.5, color: R.not }}>KÖR SAYIM: sistemin rakamı gösterilmez. Saydığın ürünün adedini yaz; boş bıraktığın ürün sayılmamış sayılır (0 değil).
        Kaydedince her ürün için fark (sayılan − sistem) iz bırakan bir hareket olarak yazılır. Konumdaki ilk sayım AÇILIŞ sayımıdır.</div>
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
        <select value={konum} onChange={(e) => { setKonum(e.target.value); setDeger({}); const kk = v.konumlar.find((x) => x.id === e.target.value); setAcilis(!kk?.acilis_sayimi); }} style={{ ...alan, width: 'auto' }}>
          {v.konumlar.filter((x) => x.id.startsWith('depo:')).map((x) => <option key={x.id} value={x.id}>{x.ad}{x.acilis_sayimi ? '' : ' — açılış sayımı yok'}</option>)}
        </select>
        <label style={{ fontSize: 13, display: 'flex', gap: 5, alignItems: 'center' }}><input type="checkbox" checked={acilis} onChange={(e) => setAcilis(e.target.checked)} />açılış sayımı</label>
        <span style={{ marginLeft: 'auto', fontSize: 13, color: R.not }}>{Object.entries(deger).filter(([id, d]) => parcalar(urunler.find((u) => u.urun_id === id), d)).length} ürün sayıldı</span>
        <Dugme ana onClick={kaydet} disabled={mesgul}>{mesgul ? 'Kaydediliyor…' : 'Sayımı kaydet'}</Dugme>
      </div>
      {sonuc && sonuc.farklar?.length > 0 && (
        <div style={{ ...kart, padding: 12, borderLeft: `5px solid ${R.amber}` }}>
          <b>Sayım farkları</b> (merkez görür)
          {sonuc.farklar.map((f) => {
            const u = urunler.find((x) => x.urun_id === f.urun_id);
            return <div key={f.urun_id} style={{ fontSize: 13 }}>{u?.ad || f.urun_id}: sistem {f.defter} · sayılan {f.sayilan} → <b style={{ color: f.fark < 0 ? R.kirmizi : R.yesil }}>{f.fark > 0 ? '+' : ''}{f.fark}</b></div>;
          })}
        </div>
      )}
      <div style={{ ...kart, padding: 10, display: 'flex', flexDirection: 'column', gap: 2 }}>
        {urunler.map((s) => {
          const baslik = s.kategori !== sonKat ? s.kategori : null;
          sonKat = s.kategori;
          return (
            <React.Fragment key={s.urun_id}>
              {baslik && <div style={{ fontWeight: 800, padding: '8px 4px 4px' }}>{baslik}</div>}
              <div style={{ display: 'flex', gap: 10, alignItems: 'center', padding: '3px 4px', borderTop: '1px solid var(--pi-line)' }}>
                <span style={{ flex: 1, fontSize: 14 }}>{s.ad}
                  {s.birim_teyit === false && <span style={{ fontSize: 11.5, fontWeight: 700, color: R.amber }}> · ⚠ birimi teyit edilmedi</span>}</span>
                <MiktarGir u={s} deger={deger[s.urun_id]} degis={(d) => { yazildi.current[s.urun_id] = Date.now(); setDeger({ ...deger, [s.urun_id]: d }); }} stil={{ ...alan, width: 76, textAlign: 'right' }} />
              </div>
            </React.Fragment>
          );
        })}
      </div>
      <div style={{ ...kart, position: 'sticky', bottom: 0, padding: '8px 12px', display: 'flex', gap: 10, alignItems: 'center', boxShadow: '0 -4px 12px rgba(0,0,0,.08)' }}>
        <span style={{ flex: 1, fontSize: 13, color: R.not }}>{Object.entries(deger).filter(([id, d]) => parcalar(urunler.find((u) => u.urun_id === id), d)).length} ürün sayıldı</span>
        <Dugme ana onClick={kaydet} disabled={mesgul}>{mesgul ? 'Kaydediliyor…' : 'Sayımı kaydet'}</Dugme>
      </div>
    </div>
  );
}
