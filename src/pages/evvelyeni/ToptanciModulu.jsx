// ─────────────────────────────────────────────────────────────────────────────
// 🚚 EVVEL YENİ · TOPTANCILAR — borç TESLİMDE doğar (şube paneli), tek kayıt
//
// Sahip + Codex + Fable (2026-10-16): fatura gelince AYNI teslimin tutarı kesinleşir (çift sayım yok);
// tutarsız teslimde adet × fiyat TAHMİNİ; ödemeler Ödeme formundan; vadesi geçen ekranda hesaplanır.
// Bütün rakamlar /api/evvel-yeni/toptanci'dan; ekran yalnız dizer.
// ─────────────────────────────────────────────────────────────────────────────
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { api, apiBlob } from '../../utils/api';
import { sayiTR } from '../../utils/trSayi';
import { yeniIstekId } from '../../utils/cihazImza';
import { girisler } from '../../utils/miktar';
import { ALAN, Cekmece, Cip, Dugme, Etiket, fmt, kart, num, PI_CSS, R, sayfayaGit, sor, tKisa } from './KasaModulu';
import { Pencere as OrtakPencere } from './AyTakvim';
import { izinVar } from './yetki';

export const TOPTANCI_SAYFALAR = [
  { id: 'toptancilar', ad: 'Toptancılar', alt: 'Borcumuz · vade · teslimler' },
  { id: 'urun_fiyatlari', ad: 'Ürün fiyatları', alt: 'Fiyatlar · zam takibi' },
];

const alan = { ...ALAN, width: '100%', padding: '10px 12px', fontSize: 15, minWidth: 0 };   // temel stil KasaModulu ALAN (T4-15)
const sayi = (x) => sayiTR(x, null);   // tek kaynak utils/trSayi
// F2.2 T-1: merkezden şube seçilmeden girilen teslim — sunucu bu adla gönderir; ek ('e) almaz
const SUBESIZ = 'Şubesiz (merkez girdi)';
const gelenMal = (s) => (s === SUBESIZ ? 'Şube seçilmeden girilen mal' : `${s}'e gelen mal`);
const gunStr = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
// Sahip: "fiyat yok tıklayınca direkt o alana gitsin — köprü olsun"
const fiyataGit = (urunId) => {
  sayfayaGit('urun_fiyatlari', urunId ? `?urun=${encodeURIComponent(urunId)}` : '?eksik=1');   // TEK sayfa geçişi (T4-13)
};
// ── 📒 TOPTANCI KİTABI (E3, sahip 2026-10-19): her teslimin faturası (foto/PDF) sayfa sayfa — belge teslimin EKİ (E1) ──
const belgeBlob = (id) => apiBlob(`/evvel-yeni/toptanci/belge/${encodeURIComponent(id)}`);   // ortak api.js (T4-12)
const dosyaOku = (f) => new Promise((coz, red) => {   // PDF olduğu gibi; fotoğraf 1600 px JPEG'e küçültülür (telefondaki gibi)
  if (f.type === 'application/pdf' && f.size > 3_500_000) { red(new Error('PDF en çok 3,5 MB olabilir')); return; }
  if (f.type === 'application/pdf') {
    const fr = new window.FileReader();
    fr.onload = () => coz({ veri: fr.result, mime: 'application/pdf' });
    fr.onerror = () => red(new Error('Dosya okunamadı'));
    fr.readAsDataURL(f);
    return;
  }
  const img = new window.Image();
  const u = URL.createObjectURL(f);
  img.onload = () => {
    const o = Math.min(1, 1600 / Math.max(img.width, img.height));
    const cv = document.createElement('canvas');
    cv.width = Math.round(img.width * o); cv.height = Math.round(img.height * o);
    cv.getContext('2d').drawImage(img, 0, 0, cv.width, cv.height);
    URL.revokeObjectURL(u);
    coz({ veri: cv.toDataURL('image/jpeg', 0.75), mime: 'image/jpeg' });
  };
  img.onerror = () => { URL.revokeObjectURL(u); red(new Error('Yalnız fotoğraf ya da PDF')); };
  img.src = u;
});

// 🖼️ FATURA GÖRSELİ (adım 172 · sahip 14 Ara "fotoğrafa bakarken birim fiyatını da girebilmem lazım"): teslimin belge sayfaları,
// sayfa değiştir + yakınlaştır (kaydırarak gez). Kalem fiyatı penceresinde formun YANINDA durur. Yalnız okur.
function FaturaGorsel({ tid, onToast }) {
  // adım 182 · Codex P2-1: liste ve dosya için ayrı durum (yükleniyor / hata / boş) — hata "fatura eklenmemiş" ya da sonsuz
  // "yükleniyor" görünmez; yetki (403) ayrı söylenir; yeniden dene. PDF: tarayıcının kendi araçları (yakınlaştır / döndür ondan).
  const [sayfalar, setSayfalar] = useState(null);
  const [listeHata, setListeHata] = useState(null);
  const [i, setI] = useState(0);
  const [url, setUrl] = useState(null);
  const [dosyaHata, setDosyaHata] = useState(null);
  const [zoom, setZoom] = useState(1);
  const [don, setDon] = useState(0);
  const [tur, setTur] = useState(0);   // yeniden dene sayacı (liste)
  const [dTur, setDTur] = useState(0);   // yeniden dene sayacı (dosya)
  const izinMetni = (e, yedek) => (e?.status === 403 ? 'Faturayı görme iznin yok — merkeze sor' : e?.message || yedek);
  useEffect(() => {
    let canli = true;
    setSayfalar(null); setListeHata(null);
    api(`/evvel-yeni/toptanci/teslim/${encodeURIComponent(tid)}/belgeler`).then((r) => { if (canli) { setSayfalar(r.sayfalar || []); setI(0); } })
      .catch((e) => { if (canli) setListeHata({ mesaj: izinMetni(e, 'Faturanın sayfaları okunamadı'), izin: e?.status === 403 }); });
    return () => { canli = false; };
  }, [tid, tur]);   // eslint-disable-line react-hooks/exhaustive-deps
  const s = sayfalar && sayfalar[i];
  useEffect(() => {
    setUrl(null); setDosyaHata(null);
    if (!s) return undefined;
    let canli = true; let u = null;
    belgeBlob(s.id).then((x) => { u = x; if (canli) setUrl(x); else URL.revokeObjectURL(x); })
      .catch((e) => { if (canli) setDosyaHata({ mesaj: izinMetni(e, 'Sayfa açılamadı'), izin: e?.status === 403, yok: e?.status === 404 }); });
    return () => { canli = false; if (u) URL.revokeObjectURL(u); };
  }, [s?.id, dTur]);   // eslint-disable-line react-hooks/exhaustive-deps
  const kutu = { padding: 18, textAlign: 'center', fontSize: 13, background: 'var(--pi-bg)', borderRadius: 10 };
  if (listeHata) return (
    <div style={{ ...kutu, color: R.kirmizi, display: 'grid', gap: 8, justifyItems: 'center' }}>
      <span>⚠ {listeHata.mesaj}</span>
      {!listeHata.izin && <Dugme kucuk onClick={() => setTur((x) => x + 1)}>Yeniden dene</Dugme>}
    </div>);
  if (sayfalar === null) return <div style={{ color: R.not, fontSize: 13 }}>Fatura yükleniyor…</div>;
  if (!sayfalar.length) return <div style={{ ...kutu, color: R.not }}>📎 Bu teslime fatura fotoğrafı eklenmemiş — fiyatları kâğıttan gir.</div>;
  const pdf = s.mime === 'application/pdf';
  const git = (n) => { setI(n); setZoom(1); setDon(0); };
  return (
    <div style={{ display: 'grid', gap: 6 }}>
      <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap', fontSize: 12.5 }}>
        <Dugme kucuk disabled={i === 0} onClick={() => git(Math.max(0, i - 1))}>‹</Dugme>
        {/* Codex P3-1: yüklenen DOSYA sayısı — bir PDF'in içinde birden çok sayfa olabilir */}
        <b style={num}>{sayfalar.length > 1 || pdf ? `Belge ${i + 1}/${sayfalar.length}` : 'Sayfa 1/1'}{pdf ? ' · PDF' : ''}</b>
        <Dugme kucuk disabled={i >= sayfalar.length - 1} onClick={() => git(Math.min(sayfalar.length - 1, i + 1))}>›</Dugme>
        <span style={{ flex: 1 }} />
        {pdf
          ? url && <Dugme kucuk onClick={() => window.open(url, '_blank', 'noopener')}>↗ Yeni sekmede aç</Dugme>
          : <>
            <Dugme kucuk onClick={() => setZoom((z) => Math.max(1, Math.round((z - 0.5) * 10) / 10))}>−</Dugme>
            <span style={{ ...num, minWidth: 38, textAlign: 'center' }}>{Math.round(zoom * 100)}%</span>
            <Dugme kucuk onClick={() => setZoom((z) => Math.min(4, Math.round((z + 0.5) * 10) / 10))}>+</Dugme>
            <Dugme kucuk onClick={() => setDon((d) => (d + 90) % 360)} title="Döndür">⟳</Dugme>
          </>}
      </div>
      <div style={{ height: '68vh', overflow: 'auto', background: 'var(--pi-bg)', borderRadius: 10, border: `1px solid ${R.cizgi}` }}>
        {dosyaHata
          ? <div style={{ ...kutu, color: R.kirmizi, display: 'grid', gap: 8, justifyItems: 'center' }}>
              <span>⚠ {dosyaHata.mesaj}</span>
              {!dosyaHata.izin && <Dugme kucuk onClick={() => (dosyaHata.yok ? setTur((x) => x + 1) : setDTur((x) => x + 1))}>{dosyaHata.yok ? 'Listeyi yenile' : 'Yeniden dene'}</Dugme>}
            </div>
          : !url ? <div style={{ color: R.not, padding: 20 }}>Sayfa yükleniyor…</div>
          : pdf ? <iframe title="fatura" src={url} style={{ width: '100%', height: '100%', border: 'none' }} />
          : <img src={url} alt={`Fatura sayfa ${s.sayfa}`} onDoubleClick={() => setZoom((z) => (z >= 2 ? 1 : 2))}
              style={{ display: 'block', width: `${zoom * 100}%`, maxWidth: 'none', transform: don ? `rotate(${don}deg)` : undefined, transformOrigin: 'center', cursor: 'zoom-in' }} />}
      </div>
      <div style={{ fontSize: 11.5, color: R.not }}>{pdf ? 'PDF: yakınlaştırma / döndürme PDF\'in kendi araçlarında (ya da yeni sekmede).' : 'Çift tıkla: yakınlaştır · tablo küçükse + ile büyüt, kaydırarak gez.'}</div>
    </div>
  );
}

function BelgeKitap({ h, t, onKapat, onToast, yenile }) {
  const [sayfalar, setSayfalar] = useState(null);
  const [i, setI] = useState(0);
  const [url, setUrl] = useState(null);
  const [mesgul, setMesgul] = useState(false);
  const liste = useCallback(async () => {
    try { const r = await api(`/evvel-yeni/toptanci/teslim/${encodeURIComponent(h.id)}/belgeler`); setSayfalar(r.sayfalar || []); }
    catch (e) { onToast?.(e?.message || 'Belgeler okunamadı'); setSayfalar([]); }
  }, [h.id, onToast]);
  useEffect(() => { liste(); }, [liste]);
  const s = sayfalar && sayfalar[i];
  useEffect(() => {
    setUrl(null);   // Fable: eski (iptal edilmiş) adres bir an kırık görünmesin
    if (!s) return undefined;
    let canli = true; let u = null;
    belgeBlob(s.id).then((x) => { u = x; if (canli) setUrl(x); else URL.revokeObjectURL(x); }).catch((e) => onToast?.(e.message));
    return () => { canli = false; if (u) URL.revokeObjectURL(u); };
  }, [s?.id]);   // eslint-disable-line react-hooks/exhaustive-deps
  const ekle = async (e) => {
    const f = e.target.files?.[0]; e.target.value = '';
    if (!f || mesgul) return;
    setMesgul(true);
    try {
      const d = await dosyaOku(f);
      const r = await api(`/evvel-yeni/toptanci/teslim/${encodeURIComponent(h.id)}/belge`, { method: 'POST', body: d });
      onToast?.(r.mesaj); await liste(); yenile?.();
      if (r.sayfa) setI((sayfalar || []).length);
    } catch (er) { onToast?.(er?.message || 'Eklenemedi'); }
    setMesgul(false);
  };
  const kaldir = async () => {
    if (!s || !(await sor({ soru: `Sayfa ${s.sayfa} kaldırılsın mı?`, ipucu: 'Silinmez — iz kalır.', tamam: 'Kaldır' }))) return;
    try { const r = await api(`/evvel-yeni/toptanci/belge/${encodeURIComponent(s.id)}/kaldir`, { method: 'POST', body: {} }); onToast?.(r.mesaj); setI(0); await liste(); yenile?.(); }
    catch (er) { onToast?.(er?.message || 'Kaldırılamadı'); }
  };
  return (
    <Pencere genis baslik={`📒 ${t.ad} · ${tKisa(h.tarih)} ${h.sube}`} onKapat={onKapat}>
      <div style={{ fontSize: 13, color: R.not }}>{h.fatura_geldi === true ? `faturalı${h.fatura_no ? ` · no ${h.fatura_no}` : ''}` : h.fatura_geldi === false ? 'faturasız' : ''}
        {h.borc != null ? ` · ${fmt(h.borc)} ₺ (${DURUM[h.durum].ad})` : ''}{h.teslim_alan ? ` · ${h.teslim_alan}` : ''}</div>
      {sayfalar === null ? <div style={{ color: R.not }}>Yükleniyor…</div> : sayfalar.length === 0 ? (
        <div style={{ padding: 18, textAlign: 'center', color: h.fatura_geldi ? R.kirmizi : R.not, fontWeight: 700 }}>📎❌ Bu teslimin belgesi yok{h.fatura_geldi ? ' — fatura gelmişti' : ''}</div>
      ) : (<>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', justifyContent: 'center' }}>
          <Dugme kucuk onClick={() => setI((x) => Math.max(0, x - 1))}>‹ Önceki</Dugme>
          <b style={num}>Sayfa {i + 1} / {sayfalar.length}</b>
          <Dugme kucuk onClick={() => setI((x) => Math.min(sayfalar.length - 1, x + 1))}>Sonraki ›</Dugme>
        </div>
        <div style={{ minHeight: 360, display: 'flex', alignItems: 'center', justifyContent: 'center', background: 'var(--pi-bg)', borderRadius: 10, overflow: 'hidden' }}>
          {!url ? <span style={{ color: R.not }}>Sayfa yükleniyor…</span>
            : s.mime === 'application/pdf' ? <iframe title="belge" src={url} style={{ width: '100%', height: '70vh', border: 'none' }} />
            : <img src={url} alt={`Sayfa ${s.sayfa}`} style={{ maxWidth: '100%', maxHeight: '70vh', objectFit: 'contain' }} />}
        </div>
        {s && <div style={{ fontSize: 12, color: R.not, textAlign: 'center' }}>{s.kaynak === 'telefon' ? '📱' : '🖥️'} {s.yukleyen} · {tKisa(s.zaman.slice(0, 10))}</div>}
      </>)}
      <div style={{ display: 'flex', gap: 8, justifyContent: 'space-between', flexWrap: 'wrap' }}>
        <label style={{ ...alan, width: 'auto', cursor: mesgul ? 'default' : 'pointer', fontWeight: 700, opacity: mesgul ? 0.6 : 1 }}>
          {mesgul ? 'Yükleniyor…' : '📎 Belge ekle (PDF / fotoğraf)'}
          <input type="file" accept="application/pdf,image/*" disabled={mesgul} onChange={ekle} style={{ display: 'none' }} />
        </label>
        {s && <Dugme kucuk onClick={kaldir}>Bu sayfayı kaldır</Dugme>}
      </div>
    </Pencere>
  );
}

const DURUM = {
  kesin: { ad: 'kesin', renk: R.yesil },
  tahmini: { ad: 'tahmini', renk: R.amber },
  bilinmiyor: { ad: 'tutar bilinmiyor', renk: R.kirmizi },
  eski: { ad: '📁 eski defterde (Ekim)', renk: R.not },   // 1 Kasım kesimi: borcu açılış bakiyesinde (Fable L4b D)
};

export default function ToptanciModulu({ onToast }) {
  const [v, setV] = useState(null);
  const [hata, setHata] = useState(null);
  const [acik, setAcik] = useState(null);
  const [tutarForm, setTutarForm] = useState(null);   // {h, tutar, fatura_no, sebep}
  const [teslimForm, setTeslimForm] = useState(null); // {t, tutar, tarih, fatura_geldi, fatura_no, aciklama}
  const [mesgul, setMesgul] = useState(false);
  const [ara, setAra] = useState('');
  const [ck, setCk] = useState(null);   // 🔍 "nerede" çekmecesi
  const [kitap, setKitap] = useState(null);   // 📒 {h, t} — teslimin belge sayfaları
  const [kalemFiyat, setKalemFiyat] = useState(null);   // 🧾 adım 169: {h, t} — faturadaki kalem fiyatları
  const donus = useRef(null);           // tutar girildikten sonra hangi toptancının izine dönülecek
  const no = useRef(0);
  const yukle = useCallback(async () => {
    const n = ++no.current;
    try { const r = await api('/evvel-yeni/toptanci/ozet'); if (n === no.current) { setV(r); setHata(null); } } catch (e) { if (n === no.current) setHata(e?.message || 'okunamadı'); }
  }, []);
  useEffect(() => { yukle(); }, [yukle]);
  const izeDon = () => {   // tutar formu kapandı → aynı toptancının izine geri dön (bağlam kaybolmasın)
    const t = v && donus.current && v.toptancilar.find((x) => x.id === donus.current);
    donus.current = null;
    if (t) setCk(toptanciCk(t));
  };
  // kaydedince YENİ veri gelince dönülür (eski tutarlı çekmece açılmasın); vazgeçince hemen
  useEffect(() => { if (v && donus.current && !tutarForm) izeDon(); }, [v]);   // eslint-disable-line react-hooks/exhaustive-deps
  const tutarVazgec = () => { setTutarForm(null); izeDon(); };

  const gonder = async (yol, body, kapat) => {
    setMesgul(true);
    try { const r = await api(yol, { method: 'POST', body }); onToast?.(r.mesaj); kapat?.(); yukle(); }
    catch (e) { onToast?.(e?.message || 'Kaydedilemedi'); } finally { setMesgul(false); }
  };
  const ode = (t) => {
    try { window.sessionStorage.setItem('ey_odeme_on', JSON.stringify({ konu: 'toptanci', toptanci_id: t.id, tutar: t.vadesi_gecen > 0 ? t.vadesi_gecen : 0 })); } catch { /* yut */ }
    sayfayaGit('odemeler');
  };

  if (hata && !v) return <div className="pi"><style>{PI_CSS}</style><div style={{ ...kart, padding: 16, color: R.kirmizi }}>Toptancılar okunamadı: {hata} <Dugme kucuk onClick={yukle}>Tekrar dene</Dugme></div></div>;
  if (!v) return <div className="pi"><style>{PI_CSS}</style><div style={{ color: R.not }}>Toptancılar hazırlanıyor…</div></div>;
  const liste = v.toptancilar.filter((t) => !ara || t.ad.toLocaleLowerCase('tr').includes(ara.toLocaleLowerCase('tr')));
  const T = v.toplam;
  const Kutu = ({ ad, deger, renk, alt, onTikla }) => (
    <button type="button" onClick={onTikla} style={{ ...kart, padding: 12, textAlign: 'left', cursor: 'pointer', font: 'inherit', color: 'var(--pi-ink)' }}>
      <div style={{ fontSize: 12, color: R.not }}>{ad} <span style={{ color: 'var(--pi-accent)' }}>›</span></div>
      <div style={{ ...num, fontSize: 22, fontWeight: 800, color: renk }}>{deger}</div>
      {alt && <div style={{ fontSize: 11.5, color: R.not }}>{alt}</div>}
    </button>
  );

  // ── 🔍 NEREDE? (Evvel'in ilk kurgusu: "neyin nerede olduğunu bulabilelim") — her rakam tıklanır, iz açılır ──
  const tutarAc = (h, t) => { donus.current = t ? t.id : null; setCk(null); setTutarForm({ h, tutar: h.kesin != null ? String(h.kesin) : '', fatura_no: h.fatura_no || '', sebep: '', kaynak: h.fatura_geldi === false ? 'ekstre' : 'fatura' }); };
  const toptanciCk = (t, geri, filtre) => {
    const sirali = [...t.hareketler].sort((a, b) => (a.tarih < b.tarih ? -1 : a.tarih > b.tarih ? 1 : 0));
    const gorunur = (h) => !filtre || (filtre.sube ? (h.tur === 'teslim' && h.sube === filtre.sube) : filtre.odeme ? h.tur === 'odeme' : true);
    const kendi = () => setCk(toptanciCk(t, geri, filtre));
    const tum = () => setCk(toptanciCk(t, geri));
    let kalan = t.acilis;
    const izSatir = [];
    if (t.acilis) izSatir.push(['—', 'Açılış borcu', '', '', { t: fmt(t.acilis), kalin: true }, '', { t: fmt(kalan), kalin: true }, 'açılış']);
    sirali.forEach((h) => {
      const goster = gorunur(h);
      if (h.tur === 'teslim') {
        if (!h.iptal && !h.eski_defter && h.borc != null) kalan += h.borc;
        if (!goster) return;
        const kalemler = (h.kalemler || []).map((k) => `${k.ad} ×${k.adet}`).join(', ');
        izSatir.push([tKisa(h.tarih), `🚚 teslim${kalemler ? ` · ${kalemler}` : ''}${h.fatura_no ? ` · fatura ${h.fatura_no}` : ''}${(h.fatura_tekrar || []).length ? ` · ⚠ aynı fatura no: ${h.fatura_tekrar.map(tKisa).join(', ')}` : ''}`,
          `→ ${h.sube}`, h.teslim_alan || '',
          h.borc != null ? { t: `${h.eski_defter ? '' : '+'}${fmt(h.borc)}`, renk: h.iptal || h.eski_defter ? R.not : R.kirmizi } : { t: '?', renk: h.eski_defter ? R.not : R.kirmizi }, '',
          { t: fmt(kalan), kalin: true }, h.iptal ? { t: `İPTAL · ${h.iptal_sebep || ''}`, renk: R.not } : { t: DURUM[h.durum].ad, renk: DURUM[h.durum].renk }]);
      } else {
        kalan -= h.tutar;
        if (!goster) return;
        izSatir.push([tKisa(h.tarih), `💸 ödeme · ${h.aciklama || ''}`, `← ${(h.nereden || []).map((n) => `${n.tur === 'kart' ? '💳' : '💵'} ${n.ad} ${fmt(n.tutar)}`).join(' + ') || '—'}`,
          h.kim || '', '', { t: `−${fmt(h.tutar)}`, renk: R.yesil }, { t: fmt(kalan), kalin: true }, 'ödendi']);
      }
    });
    const bilinmeyen = t.hareketler.filter((h) => h.tur === 'teslim' && !h.iptal && !h.eski_defter && (h.durum === 'bilinmiyor' || (h.durum === 'tahmini' && h.fiyat_eksik)));
    return {
      tip: filtre ? `TOPTANCI · ${filtre.sube ? (filtre.sube === SUBESIZ ? 'ŞUBESİZ GİRİLEN' : `${filtre.sube}'E GELEN`) : 'ÖDEMELER'}` : 'TOPTANCI · NEREDE?', baslik: t.ad,
      geri: filtre ? { ad: `${t.ad} · tümü`, onTikla: tum } : geri,
      alt: `${t.kategori ? `${t.kategori} · ` : ''}${t.vade_gun != null ? `vade ${t.vade_gun} gün` : 'vade tanımsız (Tanımlar → Toptancılar)'}`,
      kpi: [{ etiket: 'Borcumuz', deger: `${fmt(t.bakiye)} ₺`, renk: t.bakiye > 0 ? R.kirmizi : R.yesil },
        { etiket: 'Kesin', deger: fmt(t.kesin) }, { etiket: 'Tahmini', deger: fmt(t.tahmini) }, { etiket: 'Ödenen', deger: fmt(t.odenen) },
        ...(t.acilis ? [{ etiket: 'Açılış', deger: fmt(t.acilis) }] : []),
        ...(t.vadesi_gecen ? [{ etiket: 'Vadesi geçen', deger: fmt(t.vadesi_gecen), renk: R.kirmizi }] : [])],
      not: [bilinmeyen.length ? `${bilinmeyen.length} teslimin tutarı bilinmiyor ya da eksik tahminli — aşağıdan tıklayıp gir` : null,
        t.vadesi_belirsiz ? `${fmt(t.vadesi_belirsiz)} ₺ borcun vadesi tanımsız (açılış ya da vade günü girilmemiş) — Tanımlar → Toptancılar` : null,
        t.sapma_sayi ? `⚠ ${t.sapma_sayi} teslimde kesin tutar tahminden %5+ farklı` : null].filter(Boolean).join(' · ') || null,
      listeBaslik: 'Mal nereye gitti · ödeme nereden çıktı',
      satirlar: [
        ...(t.sube_dagilim || []).map((d) => ({ ad: `📍 ${gelenMal(d.sube)} (${d.sayi} teslim)`, tutar: `${fmt(d.tutar)} ₺`, detay: 'Tıkla → yalnız bu şubenin teslimleri',
          onTikla: () => setCk(toptanciCk(t, { ad: t.ad, onTikla: kendi }, { sube: d.sube })) })),
        ...(t.odeme_dagilim || []).map((d) => ({ ad: `Ödeme · ${d.nereden}`, tutar: `−${fmt(d.tutar)} ₺`, detay: 'Tıkla → yalnız ödemeler',
          onTikla: () => setCk(toptanciCk(t, { ad: t.ad, onTikla: kendi }, { odeme: true })) })),
        ...bilinmeyen.map((h) => ({ ad: `❓ ${tKisa(h.tarih)} ${h.sube} teslimi — ${h.durum === 'bilinmiyor' ? 'tutar yok' : `${h.fiyat_eksik} kalem fiyatsız, tahmin eksik`}`, tutar: 'tutar gir', detay: 'Tıkla → fatura/ekstredeki tutarı gir', onTikla: () => tutarAc(h, t) })),
      ],
      aksiyonlar: [{ ad: 'Öde', birincil: true, onTikla: () => ode(t) },
        { ad: '+ Teslim (merkezden)', onTikla: () => setTeslimForm({ t, tutar: '', tarih: gunStr(new Date()), fatura_geldi: true, fatura_no: '', aciklama: '', istek_id: yeniIstekId() }) }],
      tablo: { ad: 'İz', kolonlar: [{ ad: 'Gün' }, { ad: 'Ne', sar: true }, { ad: 'Nereye / nereden', sar: true }, { ad: 'Kim' }, { ad: 'Borç +', sag: true }, { ad: 'Ödeme −', sag: true }, { ad: 'Kalan borç', sag: true }, { ad: 'Durum' }],
        satirlar: izSatir.reverse() },
    };
  };
  const listeCk = (baslik, alt, secici, deger) => {
    const xs = v.toptancilar.filter(secici);
    const kendi = () => setCk(listeCk(baslik, alt, secici, deger));
    return {
      tip: 'TOPTANCILAR', baslik, alt,
      kpi: [{ etiket: 'Toplam', deger: `${fmt(xs.reduce((a, t) => a + deger(t), 0))} ₺` }, { etiket: 'Toptancı', deger: xs.length }],
      listeBaslik: 'Kimde? — tıkla, izini aç',
      satirlar: xs.sort((a, b) => deger(b) - deger(a)).map((t) => ({ ad: t.ad, tutar: `${fmt(deger(t))} ₺`, detay: t.vade_gun != null ? `vade ${t.vade_gun} gün` : '',
        onTikla: () => setCk(toptanciCk(t, { ad: baslik, onTikla: kendi })) })),
    };
  };
  const bilinmeyenCk = () => {
    const xs = v.toptancilar.flatMap((t) => t.hareketler.filter((h) => h.tur === 'teslim' && !h.iptal && !h.eski_defter && (h.durum === 'bilinmiyor' || (h.durum === 'tahmini' && h.fiyat_eksik))).map((h) => ({ t, h })));
    return {
      tip: 'TOPTANCILAR', baslik: 'Tutarı bilinmeyen teslimler', alt: 'Fatura gelmemiş, kâğıtta fiyat yok, sistemde de fiyat yok — fatura ya da ekstre gelince tutarı gir',
      kpi: [{ etiket: 'Teslim', deger: xs.length }],
      satirlar: xs.map(({ t, h }) => ({ ad: `${tKisa(h.tarih)} · ${t.ad} → ${h.sube}${h.durum === 'tahmini' ? ` (${h.fiyat_eksik} kalem fiyatsız)` : ''}`, tutar: 'tutar gir', detay: (h.kalemler || []).map((k) => `${k.ad} ×${k.adet}`).join(', '), onTikla: () => tutarAc(h, t) })),
    };
  };
  // 📍 ŞUBE GÖZÜYLE — hangi şubeye hangi toptancıdan ne geldi
  const subeler = {};
  v.toptancilar.forEach((t) => (t.sube_dagilim || []).forEach((d) => {
    const x = (subeler[d.sube] = subeler[d.sube] || { sube: d.sube, tutar: 0, sayi: 0, toptancilar: [] });
    x.tutar += d.tutar; x.sayi += d.sayi; x.toptancilar.push({ t, tutar: d.tutar, sayi: d.sayi });
  }));
  const subeCk = (x) => ({
    tip: 'ŞUBE GÖZÜYLE', baslik: gelenMal(x.sube), alt: 'Toptancılardan teslim alınan (borç doğuran) mal — kesin ya da tahmini tutarla',
    kpi: [{ etiket: 'Toplam', deger: `${fmt(x.tutar)} ₺` }, { etiket: 'Teslim', deger: x.sayi }],
    listeBaslik: 'Hangi toptancıdan?',
    satirlar: x.toptancilar.sort((a, b) => b.tutar - a.tutar).map((y) => ({ ad: `${y.t.ad} (${y.sayi} teslim)`, tutar: `${fmt(y.tutar)} ₺`,
      onTikla: () => setCk(toptanciCk(y.t, { ad: gelenMal(x.sube), onTikla: () => setCk(subeCk(x)) }, { sube: x.sube })) })),
  });

  return (
    <div className="pi" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <style>{PI_CSS}</style>
      <div><div className="pi-eyebrow">Evvel Yeni · Tedarik</div><h1 style={{ fontSize: 30 }}>Toptancılar</h1>
        {(() => { const n = v.toptancilar.reduce((a, t) => a + t.hareketler.filter((h) => h.eski_defter && !h.iptal).length, 0); return n > 0 ? <div style={{ fontSize: 12.5, color: R.not }}>📁 Eski panelin 1 Kasım öncesi {n} teslimi borca sayılmaz — Ekim borcu açılış bakiyesinde (eski cari bakiye)</div> : null; })()}</div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 10 }}>
        <Kutu ad="Öngörülen borcumuz" deger={`${fmt(T.bakiye)} ₺`} renk={R.kirmizi} alt={`${T.borclu_sayi || 0} toptancıya · tahmine dayalı teslimler ${fmt(T.tahmini)}${T.alacak ? ` · ${fmt(T.alacak)} ₺ alacaklıyız` : ''}`}
          onTikla={() => setCk(listeCk('Öngörülen borcumuz', 'Kime ne kadar borcumuz var (kesin + tahmini − ödenen)', (t) => t.bakiye > 0, (t) => t.bakiye))} />
        <Kutu ad="Vadesi geçen" deger={`${fmt(T.vadesi_gecen)} ₺`} renk={T.vadesi_gecen > 0 ? R.kirmizi : R.yesil}
          onTikla={() => setCk(listeCk('Vadesi geçen', 'Ödemeler en eski borçtan düşüldükten sonra vadesi geçmiş kalan', (t) => t.vadesi_gecen > 0, (t) => t.vadesi_gecen))} />
        <Kutu ad="Bu hafta dolan" deger={`${fmt(T.bu_hafta)} ₺`} renk={T.bu_hafta > 0 ? R.amber : undefined}
          onTikla={() => setCk(listeCk('Bu hafta dolan', '7 gün içinde vadesi dolacak borç', (t) => t.bu_hafta > 0, (t) => t.bu_hafta))} />
        <Kutu ad="Tutarı bilinmeyen teslim" deger={T.bilinmeyen_sayi + (T.eksik_tahmin_sayi || 0)} renk={T.bilinmeyen_sayi || T.eksik_tahmin_sayi ? R.kirmizi : R.yesil}
          alt={T.eksik_tahmin_sayi ? `${T.bilinmeyen_sayi} tutarsız · ${T.eksik_tahmin_sayi} eksik tahminli` : 'fatura/ekstre gelince tutarı gir'}
          onTikla={() => setCk(bilinmeyenCk())} />
        {T.vadesi_belirsiz > 0 && <Kutu ad="Vadesi tanımsız" deger={`${fmt(T.vadesi_belirsiz)} ₺`} renk={R.amber} alt="açılış borcu / vade günü girilmemiş"
          onTikla={() => setCk(listeCk('Vadesi tanımsız', 'Vadesi bilinmediği için vadesi geçen/bu hafta hesabına girmeyen borç — Tanımlar → Toptancılar\'dan vade günü gir', (t) => t.vadesi_belirsiz > 0, (t) => t.vadesi_belirsiz))} />}
      </div>
      {Object.keys(subeler).length > 0 && (
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <b style={{ fontSize: 13 }}>📍 Şube gözüyle:</b>
          {Object.values(subeler).sort((a, b) => b.tutar - a.tutar).map((x) => (
            <Dugme key={x.sube} kucuk onClick={() => setCk(subeCk(x))}>{x.sube} · {fmt(x.tutar)} ₺ ({x.sayi})</Dugme>
          ))}
        </div>
      )}
      <div style={{ fontSize: 12.5, color: R.not }}>{v.not} Vade günü ve açılış borcu: Tanımlar → Toptancılar.</div>
      <input placeholder="Toptancı ara…" value={ara} onChange={(e) => setAra(e.target.value)} style={{ ...alan, maxWidth: 320 }} />
      <div style={{ ...kart, overflow: 'hidden' }}>
        {liste.map((t) => (
          <div key={t.id} style={{ borderBottom: '1px solid var(--pi-line)' }}>
            <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', padding: '10px 14px', cursor: 'pointer' }} onClick={() => setAcik(acik === t.id ? null : t.id)}>
              <div style={{ flex: '1 1 200px', minWidth: 0 }}>
                <b>{t.ad}</b>{!t.aktif && <Cip>pasif</Cip>}
                <div style={{ fontSize: 12, color: R.not }}>{[t.kategori, t.vade_gun != null ? `vade ${t.vade_gun} gün` : 'vade tanımsız', t.son_hareket ? `son ${tKisa(t.son_hareket)}` : 'hareket yok'].filter(Boolean).join(' · ')}</div>
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 3 }}>
                  {t.vadesi_gecen > 0 && <Cip tur="kirmizi">vadesi geçen {fmt(t.vadesi_gecen)}</Cip>}
                  {t.bu_hafta > 0 && <Cip tur="sari">bu hafta {fmt(t.bu_hafta)}</Cip>}
                  {t.bilinmeyen_sayi > 0 && <Cip tur="kirmizi">{t.bilinmeyen_sayi} teslimin tutarı yok</Cip>}
                  {t.eksik_tahmin_sayi > 0 && <Cip tur="sari">{t.eksik_tahmin_sayi} teslimde fiyatsız kalem</Cip>}
                  {t.vadesi_belirsiz > 0 && <Cip>vadesi tanımsız {fmt(t.vadesi_belirsiz)}</Cip>}
                  {t.sapma_sayi > 0 && <Cip tur="sari">⚠ {t.sapma_sayi} tutar tahminden %5+ farklı</Cip>}
                  {t.fatura_tekrar_sayi > 0 && <span title="Aynı fatura birden fazla teslimi kapsıyorsa sorun yok; değilse mükerrer ödeme olmasın"><Cip tur="sari">⚠ {t.fatura_tekrar_sayi} teslimde aynı fatura no</Cip></span>}
                  {(() => { const n = t.hareketler.filter((h) => h.tur === 'teslim' && h.belge_eksik).length; return n > 0 ? <Cip tur="kirmizi">📎❌ {n} faturalı teslimin belgesi yok</Cip> : null; })()}
                  {(() => { const n = t.hareketler.filter((h) => h.tur === 'teslim' && !h.iptal && !h.eski_defter && h.kesin_kaynak === 'şube').length; return n > 0 ? <Cip tur="sari">✔ {n} şube tutarı onay bekliyor</Cip> : null; })()}
                </div>
              </div>
              <div style={{ fontSize: 12, color: R.not, textAlign: 'right' }}>açılış {fmt(t.acilis)} · kesin {fmt(t.kesin)} · tahmini {fmt(t.tahmini)}<br />ödenen {fmt(t.odenen)}</div>
              <div style={{ ...num, fontWeight: 800, fontSize: 18, minWidth: 110, textAlign: 'right', color: t.bakiye > 0 ? R.kirmizi : t.bakiye < 0 ? R.amber : R.yesil }}>{fmt(t.bakiye)} ₺</div>
              <span style={{ display: 'flex', gap: 6 }} onClick={(e) => e.stopPropagation()}>
                <Dugme kucuk onClick={() => setCk(toptanciCk(t))}>🔍 Nerede?</Dugme>
                {t.fatura_iste && <FaturaIste t={t} mesgul={mesgul} gonder={gonder} />}
                <Dugme kucuk onClick={() => setTeslimForm({ t, tutar: '', tarih: gunStr(new Date()), fatura_geldi: true, fatura_no: '', aciklama: '', istek_id: yeniIstekId() })}>+ Teslim</Dugme>
                <Dugme ana kucuk onClick={() => ode(t)}>Öde</Dugme>
              </span>
            </div>
            {acik === t.id && (
              <div style={{ padding: '0 14px 12px' }}>
                {t.bakiye < 0 && <div style={{ fontSize: 12.5, color: R.amber, marginBottom: 6 }}>Bakiye eksi: ödenen, borçtan fazla — açılış borcu ya da bir teslim girilmemiş olabilir.</div>}
                {t.hareketler.length === 0 ? <div style={{ fontSize: 13, color: R.not }}>Hareket yok.</div> : (
                  <table style={{ borderCollapse: 'collapse', width: '100%', fontSize: 13 }}><tbody>
                    {t.hareketler.map((h) => {
                      const d = DURUM[h.durum];
                      return (
                        <tr key={h.id} style={{ borderTop: '1px solid var(--pi-line)', opacity: h.iptal || h.eski_defter ? 0.45 : 1, verticalAlign: 'top' }}>
                          <td style={{ padding: '6px 8px', whiteSpace: 'nowrap' }}>{tKisa(h.tarih)}</td>
                          <td style={{ padding: '6px 8px' }}>
                            {h.tur === 'teslim' ? <>
                              🚚 teslim · {h.sube}{h.teslim_alan ? ` · ${h.teslim_alan}` : ''} {h.fatura_geldi === true ? <Cip tur="yesil">faturalı{h.fatura_no ? ` ${h.fatura_no}` : ''}</Cip> : h.fatura_geldi === false ? <Cip>faturasız</Cip> : null}
                              {(h.kalemler || []).length > 0 && <div style={{ fontSize: 11.5, color: R.not }}>{h.kalemler.map((k, i) => (
                                <span key={i}>{i > 0 ? ' · ' : ''}{k.ad} ×{k.adet}{k.birim != null ? ` @${fmt(k.birim)}`
                                  : <button type="button" onClick={() => fiyataGit(k.urun_id)} style={{ border: 'none', background: 'none', padding: 0, font: 'inherit', color: R.kirmizi, textDecoration: 'underline', cursor: 'pointer' }}> (fiyat yok → gir)</button>}</span>))}</div>}
                              {h.tahmini != null && h.kesin != null && <div style={{ fontSize: 11.5, color: h.sapma_uyari ? R.kirmizi : R.not }}>tahmin {fmt(h.tahmini)} → kesin {fmt(h.kesin)}{h.sapma != null ? ` (%${h.sapma})` : ''}{h.sapma_uyari ? ' ⚠ fiyat değişmiş ya da birim karışmış olabilir' : ''}</div>}
                              {h.vade && !h.eski_defter && <div style={{ fontSize: 11.5, color: R.not }}>vade {tKisa(h.vade)}</div>}
                              {h.aciklama && <div style={{ fontSize: 11.5, color: R.not }}>{h.aciklama}</div>}
                              {(h.iz || []).map((z, i) => <div key={i} style={{ fontSize: 11, color: R.not }}>✎ {z.zaman} {z.kim}: {z.eski != null && Number(z.eski) === Number(z.yeni) ? `${fmt(z.yeni)} (tutar aynı)` : `${z.eski != null ? `${fmt(z.eski)} → ` : ''}${fmt(z.yeni)}`} · {z.sebep}</div>)}
                              {h.iptal && <span style={{ color: R.kirmizi }}> · İPTAL ({h.iptal_sebep})</span>}
                              {h.eski_defter && <div style={{ fontSize: 11.5, color: R.not }}>📁 eski panel teslimi (1 Kasım öncesi) — borcu eski defterde, açılış bakiyesine dahil; burada sayılmaz</div>}
                              {!h.iptal && !h.eski_defter && <div style={{ marginTop: 3, display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                                <button type="button" onClick={() => setKitap({ h, t })} style={{ border: 'none', background: 'none', padding: 0, font: 'inherit', cursor: 'pointer' }}>
                                  {h.belge_sayi > 0 ? <Cip tur="yesil">📎 {h.belge_sayi} sayfa — aç</Cip> : h.belge_eksik ? <Cip tur="kirmizi">📎❌ belge yok — ekle</Cip> : <Cip>📎 belge ekle</Cip>}
                                </button>
                                {h.kesin_kaynak === 'şube' && h.kesin != null && <Cip tur="sari">tutarı şube yazdı</Cip>}
                                {h.fatura_fiyatli && <Cip tur="yesil">🧾 fiyatlar faturadan</Cip>}
                                {(h.kalemler || []).length > 0 && (h.sapma_uyari || h.fatura_fiyatli || h.kesin != null) && (   // adım 169
                                  <button type="button" onClick={() => setKalemFiyat({ h, t })} style={{ border: 'none', background: 'none', padding: 0, font: 'inherit', cursor: 'pointer' }}>
                                    <Cip tur={h.sapma_uyari && !h.fatura_fiyatli ? 'kirmizi' : undefined}>🧾 {h.fatura_fiyatli ? 'fatura fiyatlarını düzelt' : 'faturadaki fiyatları gir'}</Cip></button>)}
                              </div>}
                            </> : <>💸 ödeme · {h.aciklama}{h.kartla ? ' · 💳' : ''}</>}
                          </td>
                          <td style={{ padding: '6px 8px', textAlign: 'right', whiteSpace: 'nowrap' }}>
                            {h.tur === 'teslim'
                              ? <><b style={{ ...num, color: d.renk }}>{h.borc != null ? `${h.eski_defter ? '' : '+'}${fmt(h.borc)}` : '?'}</b><div style={{ fontSize: 11, color: d.renk }}>{d.ad}{h.fiyat_eksik ? <button type="button" onClick={() => fiyataGit(null)} style={{ border: 'none', background: 'none', padding: 0, font: 'inherit', color: R.kirmizi, textDecoration: 'underline', cursor: 'pointer' }}> · {h.fiyat_eksik} kalem fiyatsız →</button> : ''}</div></>
                              : <b style={{ ...num, color: R.yesil }}>−{fmt(h.tutar)}</b>}
                          </td>
                          <td style={{ padding: '6px 8px', textAlign: 'right', whiteSpace: 'nowrap' }}>
                            {h.tur === 'teslim' && !h.iptal && !h.eski_defter && <span style={{ display: 'inline-flex', gap: 4 }}>
                              {h.kesin_kaynak === 'şube' && h.kesin != null && (   // E5: şubenin tutarı merkez onaylayınca kesinleşir + fiyat öğrenilir
                                <Dugme kucuk ana disabled={mesgul} onClick={async () => { if (await sor({ soru: `Şubenin yazdığı ${fmt(h.kesin)} ₺ doğru mu?`, ipucu: (h.tahmini > 0 && h.kesin / h.tahmini > 0.86 && h.kesin / h.tahmini < 0.995 ? `⚠ Tahminden (${fmt(h.tahmini)} ₺) %${Math.round((1 - h.kesin / h.tahmini) * 100)} düşük — şube KDV HARİÇ toplamı yazmış olabilir; faturadaki ÖDENECEK tutara bak. ` : h.tahmini > 0 && h.kesin / h.tahmini < 0.2 ? `⚠ Tahminin (${fmt(h.tahmini)} ₺) çok altında — birim fiyat yazılmış olabilir. ` : '') + 'Faturadaki ÖDENECEK (KDV dahil) tutar olmalı.', tamam: '✔ Onayla' })) gonder(`/evvel-yeni/toptanci/teslim/${h.id}/tutar`, { tutar: h.kesin, fatura_geldi: h.fatura_geldi !== false, fatura_no: h.fatura_no || null, sebep: 'şube tutarı merkezce onaylandı' }); }}>✔ Onayla</Dugme>
                              )}
                              <Dugme kucuk ana={h.durum !== 'kesin'} onClick={() => setTutarForm({ h, tutar: h.kesin != null ? String(h.kesin) : '', fatura_no: h.fatura_no || '', sebep: '', kaynak: h.fatura_geldi === false ? 'ekstre' : 'fatura' })}>{h.durum === 'kesin' ? 'Düzelt' : 'Tutar gir'}</Dugme>
                              <Dugme kucuk onClick={async () => { const s = await sor({ soru: 'Bu teslim neden iptal ediliyor?', giris: true, tamam: 'Teslimi iptal et' }); if (s) gonder(`/evvel-yeni/toptanci/teslim/${h.id}/iptal`, { sebep: s }); }}>İptal</Dugme>
                            </span>}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody></table>
                )}
              </div>
            )}
          </div>
        ))}
        {liste.length === 0 && <div style={{ padding: 14, color: R.not }}>Toptancı yok.</div>}
      </div>

      <Cekmece v={ck} onKapat={() => setCk(null)} />
      {kitap && <BelgeKitap h={kitap.h} t={kitap.t} onKapat={() => setKitap(null)} onToast={onToast} yenile={yukle} />}
      {kalemFiyat && <KalemFiyatPencere h={kalemFiyat.h} t={kalemFiyat.t} onKapat={() => setKalemFiyat(null)} onToast={onToast} yenile={yukle} />}
      {tutarForm && (
        <Pencere baslik={`🧾 Tutar — ${tKisa(tutarForm.h.tarih)} ${tutarForm.h.sube}`} onKapat={() => !mesgul && tutarVazgec()}>
          {tutarForm.h.tahmini != null && <div style={{ fontSize: 13, color: R.not }}>Sistemin tahmini: {fmt(tutarForm.h.tahmini)} ₺</div>}
          {(() => {   // adım 170 (sahip 14 Ara "borç mekanizmasını düzenle"): 4 teslimde KDV HARİÇ toplam ("Mal Hizmet Toplamı") yazılmıştı
            const n = sayiTR(tutarForm.tutar, null); const tah = tutarForm.h.tahmini;
            if (!(n > 0) || !(tah > 0)) return null;
            const r = n / tah;
            if (r > 0.86 && r < 0.995) return <div style={{ fontSize: 12.5, color: R.amber }}>⚠ Tahminden %{Math.round((1 - r) * 100)} düşük — KDV HARİÇ toplamı ("Mal Hizmet Toplam Tutarı") yazmış olabilirsin; borç için "Ödenecek Tutar" yazılır.</div>;
            if (r < 0.2) return <div style={{ fontSize: 12.5, color: R.kirmizi }}>⚠ Tahminin çok altında — toplam yerine birim fiyat mı yazıldı?</div>;
            return null;
          })()}
          <Etiket ad="ÖDENECEK TOPLAM — KDV dahil (faturanın en altı) ₺ *"><input style={alan} inputMode="decimal" autoFocus value={tutarForm.tutar} onChange={(e) => setTutarForm({ ...tutarForm, tutar: e.target.value })} /></Etiket>
          <Etiket ad="Bu tutar nereden?"><select style={alan} value={tutarForm.kaynak} onChange={(e) => setTutarForm({ ...tutarForm, kaynak: e.target.value })}>
            <option value="fatura">Fatura geldi</option><option value="ekstre">Fatura yok — ekstre / fiş / toptancıdan öğrenildi</option></select></Etiket>
          {tutarForm.kaynak === 'fatura' && <Etiket ad="Fatura no"><input style={alan} value={tutarForm.fatura_no} onChange={(e) => setTutarForm({ ...tutarForm, fatura_no: e.target.value })} /></Etiket>}
          {tutarForm.h.kesin != null && <Etiket ad="Neden değişiyor? *"><input style={alan} value={tutarForm.sebep} onChange={(e) => setTutarForm({ ...tutarForm, sebep: e.target.value })} /></Etiket>}
          <Butonlar mesgul={mesgul} onVazgec={tutarVazgec} onKaydet={() => {
            const t = sayi(tutarForm.tutar);
            if (!(t > 0)) { onToast?.('Tutar gir'); return; }
            gonder(`/evvel-yeni/toptanci/teslim/${tutarForm.h.id}/tutar`, { tutar: t, fatura_geldi: tutarForm.kaynak === 'fatura', fatura_no: tutarForm.kaynak === 'fatura' ? (tutarForm.fatura_no || null) : null, sebep: tutarForm.sebep || (tutarForm.kaynak === 'fatura' ? null : 'ekstre/fiş') }, () => setTutarForm(null));
          }} />
        </Pencere>
      )}
      {teslimForm && (
        <Pencere baslik={`🚚 ${teslimForm.t.ad} — teslim (merkezden)`} onKapat={() => !mesgul && setTeslimForm(null)}>
          <div style={{ fontSize: 12.5, color: R.not }}>Şubeler teslimi panelden girer. Bu form panel dışı gelen mal ya da unutulan teslim için.</div>
          <Etiket ad="Tutar ₺ (bilinmiyorsa boş)"><input style={alan} inputMode="decimal" autoFocus value={teslimForm.tutar} onChange={(e) => setTeslimForm({ ...teslimForm, tutar: e.target.value })} /></Etiket>
          <Etiket ad="Tarih"><input style={alan} type="date" max={gunStr(new Date())} value={teslimForm.tarih} onChange={(e) => setTeslimForm({ ...teslimForm, tarih: e.target.value })} /></Etiket>
          <Etiket ad="Fatura geldi mi?"><select style={alan} value={teslimForm.fatura_geldi ? '1' : '0'} onChange={(e) => setTeslimForm({ ...teslimForm, fatura_geldi: e.target.value === '1' })}><option value="1">Evet</option><option value="0">Hayır</option></select></Etiket>
          {teslimForm.fatura_geldi && <Etiket ad="Fatura no"><input style={alan} value={teslimForm.fatura_no} onChange={(e) => setTeslimForm({ ...teslimForm, fatura_no: e.target.value })} /></Etiket>}
          <Etiket ad="Açıklama"><input style={alan} value={teslimForm.aciklama} onChange={(e) => setTeslimForm({ ...teslimForm, aciklama: e.target.value })} /></Etiket>
          <Butonlar mesgul={mesgul} onVazgec={() => setTeslimForm(null)} onKaydet={() => {
            const t = sayi(teslimForm.tutar);
            if (Number.isNaN(t) || (t != null && t <= 0)) { onToast?.('Tutar sayı olmalı'); return; }
            gonder('/evvel-yeni/toptanci/teslim', { toptanci_id: teslimForm.t.id, istek_id: teslimForm.istek_id, tarih: teslimForm.tarih, tutar: t, fatura_geldi: teslimForm.fatura_geldi, fatura_no: teslimForm.fatura_no || null, aciklama: teslimForm.aciklama || null }, () => setTeslimForm(null));
          }} />
        </Pencere>
      )}
    </div>
  );
}

// 📲 FATURA İSTE (29 Eki kaçak taraması 5bv-c · L4b Fable): toptancı başına TEK kibar mesaj (wa.me — sistem hattı yok), metin sunucudan,
// fiyatsız; 7+ gündür faturası gelmemiş teslimler. Basınca "istendi" izi (kanıt değil). Telefon yoksa düğme yerine Tanımlar yönlendirmesi.
// 🧾 FATURADAKİ FİYATLAR (adım 169 · sahip 14 Ara): kalem kalem KDV DAHİL birim fiyat → o toptancının fatura tarihli fiyatı.
// Önce "Önizle" (sunucu dene=1: önceki fiyat, % değişim, Σ satır ↔ kesin mutabakatı) — sonra Kaydet. OCR YOK: fiyatı insan okur.
function KalemFiyatPencere({ h, t, onKapat, onToast, yenile }) {
  const kal = (h.kalemler || []).filter((k) => k.urun_id);
  const kayitli = h.fatura_fiyat?.fiyat || {};   // daha önce faturadan girilmiş fiyatlar (yoksa kutu boş: tahmin, fatura fiyatı sanılmasın)
  const [f, setF] = useState(() => Object.fromEntries(kal.map((k) => [k.urun_id, kayitli[k.urun_id] != null ? String(kayitli[k.urun_id]).replace('.', ',') : ''])));
  const [kdv, setKdv] = useState('');
  const [tarih, setTarih] = useState(h.fatura_fiyat?.tarih || h.tarih);
  const [belge, setBelge] = useState(h.fatura_no || '');
  const [onizleme, setOnizleme] = useState(null);
  const [mesgul, setMesgul] = useState(false);
  const [mutYok, setMutYok] = useState(false);
  const [sebep, setSebep] = useState('');
  // adım 181 (Baskılı Peçete fiyatı 0,25 ₺ TANE ↔ 12,60 ₺ PAKET öğrenilmişti): fiyat HANGİ birimin — seçilir, sunucu çevirir
  const [urunler, setUrunler] = useState({});
  const [katDurum, setKatDurum] = useState('');   // '' okunuyor · 'tamam' · 'hata' — birimler gelmeden fiyat kaydedilmez
  const [fb, setFb] = useState({});   // urun_id → fiyat birimi kodu (boş = sayım birimi)
  const katOku = useCallback(() => {
    setKatDurum('');
    api('/evvel-yeni/urun/katalog').then((r) => { setUrunler(Object.fromEntries((r.kategoriler || []).flatMap((x) => x.urunler.map((u) => [u.id, u])))); setKatDurum('tamam'); }).catch(() => setKatDurum('hata'));
  }, []);
  useEffect(() => { katOku(); }, [katOku]);
  const gs = (uid) => (urunler[uid]?.fiyat_birimleri?.length ? urunler[uid].fiyat_birimleri : girisler(urunler[uid]));   // Codex 2. tur P1-2: sunucunun fiyat birimleri (TEK katsayı)
  const birimG = (uid) => gs(uid).find((g) => g.kod === fb[uid]) || gs(uid)[0];
  const fiyat = (uid) => { const n = sayiTR(f[uid], null); const k = sayiTR(kdv, 0) || 0; return n > 0 ? Math.round(n * (1 + k / 100) * 100) / 100 : null; };
  // GÖSTERİM: sayım birimi fiyatı (kaydedilen sunucunun hesabı)
  // Codex P3-2: kuruş TAM SAYI + yarım yukarı (sunucu ROUND_HALF_UP ile aynı) — 20,50 ₺ / 20 = 1,03 ₺
  const sbFiyat = (uid) => { const x = fiyat(uid); const g = birimG(uid); if (!x) return null; const k = Math.round(x * 100);
    return Math.floor((2 * k * g.bolen + g.carpan) / (2 * g.carpan)) / 100; };
  const top = kal.reduce((a, k) => a + (sbFiyat(k.urun_id) || 0) * (k.adet || 0), 0);
  const govde = () => ({ fiyatlar: kal.filter((k) => fiyat(k.urun_id)).map((k) => ({ urun_id: k.urun_id, birim: fiyat(k.urun_id), fiyat_birimi: birimG(k.urun_id).kod })),
    tarih, belge: belge || null, mutabakat_yok: mutYok, sebep: mutYok ? sebep : null });
  const istek = async (dene) => {
    setMesgul(true);
    try {
      const r = await api(`/evvel-yeni/toptanci/teslim/${encodeURIComponent(h.id)}/kalem-fiyat${dene ? '?dene=true' : ''}`, { method: 'POST', body: govde() });
      if (dene) setOnizleme(r); else { onToast?.(r.mesaj); yenile?.(); onKapat(); }
    } catch (e) { onToast?.(e?.message || 'Kaydedilemedi'); setOnizleme(null); }
    setMesgul(false);
  };
  return (
    <Pencere baslik={<>🧾 Faturadaki fiyatlar · {t.ad} · {tKisa(h.tarih)}</>} onKapat={onKapat} genislik={h.belge_sayi > 0 ? 1280 : 600} mesgul={mesgul} aralik={10}>
      <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'flex-start' }}>
      {h.belge_sayi > 0 && <div style={{ flex: '1 1 520px', minWidth: 300, position: 'sticky', top: 0 }}><FaturaGorsel tid={h.id} onToast={onToast} /></div>}
      <div style={{ flex: '1 1 440px', minWidth: 300, display: 'grid', gap: 10 }}>
      <div style={{ fontSize: 12.5, color: R.not }}>Faturadaki <b>birim fiyatı</b> yaz ve fiyatın <b>hangi birimin</b> olduğunu seç (fatura tane fiyatı yazıyorsa «tane»). Sistem stoğun birimine çevirir. Fatura KDV hariç yazıyorsa KDV oranını gir, sistem ekler.</div>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', fontSize: 13 }}>
        <label style={{ display: 'grid', gap: 3 }}>Fatura tarihi<input type="date" value={tarih} onChange={(e) => { setTarih(e.target.value); setOnizleme(null); }} style={{ ...ALAN, width: 150 }} /></label>
        <label style={{ display: 'grid', gap: 3 }}>Fatura no<input value={belge} onChange={(e) => setBelge(e.target.value.slice(0, 60))} style={{ ...ALAN, width: 170 }} /></label>
        <label style={{ display: 'grid', gap: 3 }}>KDV % (fiyatlar hariçse)<input inputMode="decimal" value={kdv} placeholder="dahil" onChange={(e) => { setKdv(e.target.value); setOnizleme(null); }} style={{ ...ALAN, width: 90 }} /></label>
      </div>
      <div style={{ display: 'grid', gap: 4 }}>
        {kal.map((k) => (
          <div key={k.urun_id} style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1fr) 100px 96px 110px', gap: 8, alignItems: 'center', fontSize: 13 }}>
            <span>{k.ad} <span style={{ color: R.not }}>×{k.adet} {urunler[k.urun_id]?.birim || ''}</span>{k.birim != null && <span style={{ color: R.not, fontSize: 11.5 }}> · şimdiki 1 {urunler[k.urun_id]?.birim || 'birim'} @{fmt(k.birim)}</span>}
              {sbFiyat(k.urun_id) && k.birim ? (() => { const y = Math.round((sbFiyat(k.urun_id) - k.birim) * 1000 / k.birim) / 10; return y ? <span style={{ fontSize: 11.5, fontWeight: 700, color: Math.abs(y) >= 50 ? R.kirmizi : y > 0 ? R.kirmizi : R.yesil }}> {y > 0 ? '▲ +' : '▼ '}{y}%{Math.abs(y) >= 50 ? ' — birim doğru mu?' : ''}</span> : null; })() : null}</span>
            <input inputMode="decimal" value={f[k.urun_id] || ''} onChange={(e) => { setF({ ...f, [k.urun_id]: e.target.value }); setOnizleme(null); }} placeholder="₺" style={{ ...ALAN, textAlign: 'right' }} />
            <select value={birimG(k.urun_id).kod} onChange={(e) => { setFb({ ...fb, [k.urun_id]: e.target.value }); setOnizleme(null); }} style={{ ...ALAN, padding: '4px 6px' }} title="fiyat hangi birimin">
              {gs(k.urun_id).map((g) => <option key={g.kod} value={g.kod}>1 {g.ad}</option>)}
            </select>
            <span style={{ ...num, textAlign: 'right', color: R.not }}>{sbFiyat(k.urun_id) ? `${fmt(Math.round(sbFiyat(k.urun_id) * k.adet * 100) / 100)} ₺` : '—'}</span>
          </div>))}
      </div>
      <div style={{ fontSize: 13, display: 'flex', gap: 10, flexWrap: 'wrap' }}>
        <span>Satırların toplamı (KDV dahil): <b style={num}>{fmt(Math.round(top * 100) / 100)} ₺</b></span>
        {h.kesin != null && <span style={{ color: Math.abs(top - h.kesin) <= Math.max(1, h.kesin * 0.005) ? R.yesil : R.kirmizi }}>teslimin kesin tutarı {fmt(h.kesin)} ₺</span>}
      </div>
      <label style={{ fontSize: 12.5, display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={mutYok} onChange={(e) => { setMutYok(e.target.checked); setOnizleme(null); }} />
        Toplam tutmayacak (faturada başka ürünler de var / teslimde eksik kalem var)</label>
      {mutYok && <input value={sebep} onChange={(e) => setSebep(e.target.value)} placeholder="sebep (en az 5 harf)" style={ALAN} />}
      {onizleme && (
        <div style={{ ...kart, padding: 10, display: 'grid', gap: 3, fontSize: 12.5 }}>
          <b>Önizleme · {tKisa(onizleme.tarih)} tarihli fiyat olarak yazılacak</b>
          {onizleme.plan.map((p) => <div key={p.urun_id}>{p.ad}: {p.girilen ? `${fmt(p.girilen.fiyat)} ₺/${p.girilen.birim} → ` : ''}{p.onceki != null ? `${fmt(p.onceki)} → ` : ''}<b>{fmt(p.birim)} ₺/{p.sayim_birimi || 'birim'}</b>
            {p.yuzde != null && p.yuzde !== 0 && <span style={{ color: p.yuzde > 0 ? R.kirmizi : R.yesil, fontWeight: 700 }}> {p.yuzde > 0 ? '▲ +' : '▼ '}{p.yuzde}%</span>}</div>)}
          {onizleme.mutabakat && <div style={{ color: onizleme.mutabakat.tutuyor ? R.yesil : R.kirmizi }}>Σ {fmt(onizleme.mutabakat.satir_toplam)} ↔ kesin {fmt(onizleme.mutabakat.kesin)} · fark {fmt(onizleme.mutabakat.fark)}</div>}
        </div>)}
      <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
        <Dugme kucuk disabled={mesgul} onClick={onKapat}>Vazgeç</Dugme>
        {katDurum === 'hata' && <span style={{ fontSize: 12.5, color: R.kirmizi, marginRight: 'auto' }}>Ürün birimleri okunamadı, kayıt kapalı. <Dugme kucuk onClick={katOku}>Yeniden dene</Dugme></span>}
        <Dugme kucuk disabled={mesgul || katDurum !== 'tamam'} onClick={() => istek(true)}>Önizle</Dugme>
        <Dugme ana disabled={mesgul || !onizleme || katDurum !== 'tamam'} onClick={() => istek(false)}>{mesgul ? 'Kaydediliyor…' : 'Kaydet'}</Dugme>
      </div>
      </div>
      </div>
    </Pencere>
  );
}

// 📈 FİYAT ÇİZELGESİ (adım 185 · sahip 23 Ara): geçerli fiyatın basamaklı çizgisi — fiyat bir sonraki değişime kadar aynı kalır.
// Tek seri, tek eksen; ilk ve son fiyat çizgide yazar, noktanın üstüne gelince / dokununca tarih + fiyat + toptancı. Tablosu alttaki tarih listesi.
function FiyatCizelgesi({ seriler, bugun, birim }) {
  const kutu = useRef(null);
  const [en, setEn] = useState(0);
  const [sec, setSec] = useState(null);
  useEffect(() => {
    const olc = () => setEn(kutu.current?.clientWidth || 0);
    olc();
    window.addEventListener('resize', olc);
    return () => window.removeEventListener('resize', olc);
  }, []);
  const boy = 170; const sol = 52; const sag = 14; const ust = 26; const alt = 24;
  const gun = (t) => new Date(`${t}T12:00:00`).getTime();
  const renkler = ['var(--pi-seri-1)', 'var(--pi-seri-2)', 'var(--pi-seri-3)', 'var(--pi-seri-4)'];   // toptancı sırası sabit
  const cizgi = seriler.flatMap((s, i) => s.cizgi.map((c) => ({ ...c, s: i }))).sort((a, b) => (a.tarih < b.tarih ? -1 : a.tarih > b.tarih ? 1 : 0));
  const dolu = cizgi.filter((c) => c.fiyat != null);
  const t0 = gun(cizgi[0].tarih); const t1 = Math.max(gun(bugun), t0 + 864e5);
  const f = dolu.map((c) => c.fiyat); const enAz = Math.min(...f); const enCok = Math.max(...f);
  const pay = (enCok - enAz) * 0.15 || enCok * 0.1 || 1;
  const y0 = Math.max(0, enAz - pay); const y1 = enCok + pay;
  const X = (t) => sol + ((t - t0) / (t1 - t0)) * Math.max(1, en - sol - sag);
  const Y = (v) => ust + (1 - (v - y0) / (y1 - y0)) * (boy - ust - alt);
  const nk = dolu.map((c) => ({ ...c, x: X(gun(c.tarih)), y: Y(c.fiyat) }));
  const son = nk[nk.length - 1];
  const yollar = seriler.map((s) => {   // fiyat bir sonraki değişime kadar aynı; fiyat kaldırıldıysa çizgi orada biter
    let y = ''; let acik = false;
    s.cizgi.forEach((c) => {
      const x = X(gun(c.tarih));
      if (c.fiyat == null) { if (acik) y += `H${x}`; acik = false; } else { y += acik ? `H${x}V${Y(c.fiyat)}` : `M${x} ${Y(c.fiyat)}`; acik = true; }
    });
    return acik ? `${y}H${X(t1)}` : y;
  });
  const sn = sec != null ? nk[sec] : null;
  const yaklas = (e) => {
    const x = e.clientX - e.currentTarget.getBoundingClientRect().left;
    setSec(nk.reduce((a, n, i) => (Math.abs(n.x - x) < Math.abs(nk[a].x - x) ? i : a), 0));
  };
  const orta = t0 + (t1 - t0) / 2;
  const isoGun = (t) => new Date(t).toISOString().slice(0, 10);
  return (
    <div ref={kutu} style={{ position: 'relative', width: '100%', minHeight: boy }}>
      {en > 0 && <svg width={en} height={boy} role="img" aria-label={`Fiyat çizelgesi: ${tKisa(cizgi[0].tarih)} ${fmt(f[0])} ₺, şu an ${fmt(son.fiyat)} ₺`}
        style={{ display: 'block', touchAction: 'pan-y' }} onPointerMove={yaklas} onPointerDown={yaklas} onPointerLeave={(e) => { if (e.pointerType === 'mouse') setSec(null); }}>
        {[...new Set([enAz, enCok])].map((v) => <g key={v}>
          <line x1={sol} x2={en - sag} y1={Y(v)} y2={Y(v)} stroke={R.cizgi} strokeWidth="1" />
          <text x={sol - 6} y={Y(v) + 4} textAnchor="end" fontSize="11" fill={R.not}>{fmt(v)}</text></g>)}
        {[[t0, 'start'], [orta, 'middle'], [t1, 'end']].map(([t, a]) => <text key={a} x={X(t)} y={boy - 6} textAnchor={a} fontSize="11" fill={R.not}>{a === 'end' ? 'bugün' : tKisa(isoGun(t))}</text>)}
        {sn && <line x1={sn.x} x2={sn.x} y1={ust - 6} y2={boy - alt} stroke={R.not} strokeWidth="1" />}
        {yollar.map((y, i) => <path key={seriler[i].ad} d={y} fill="none" stroke={renkler[i % 4]} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />)}
        {nk.map((n, i) => <circle key={`${n.s}${n.tarih}`} cx={n.x} cy={n.y} r={sec === i ? 6 : 4.5} fill={renkler[n.s % 4]} stroke="var(--pi-paper)" strokeWidth="2" />)}
      </svg>}
      {seriler.length > 1 && <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', fontSize: 12 }}>
        {seriler.map((s, i) => { const d = s.cizgi.filter((c) => c.fiyat != null); const a = d[0]?.fiyat; const z = d[d.length - 1]?.fiyat; const yz = a && z !== a ? Math.round(((z - a) * 1000) / a) / 10 : 0;
          return <span key={s.ad} style={{ display: 'inline-flex', gap: 5, alignItems: 'center' }}><span style={{ width: 14, height: 3, borderRadius: 2, background: renkler[i % 4] }} />{s.ad} <b style={num}>{fmt(z)} ₺</b>
            {yz ? <b style={{ color: yz > 0 ? R.kirmizi : R.yesil }}>{yz > 0 ? '▲ +' : '▼ '}{yz}%</b> : null}</span>; })}</div>}
      {sn && <div style={{ position: 'absolute', top: 0, left: Math.min(Math.max(0, sn.x - 80), Math.max(0, en - 170)), width: 170, pointerEvents: 'none', background: 'var(--pi-paper)', border: `1px solid ${R.cizgi}`, borderRadius: 8, padding: '4px 8px', fontSize: 11.5, boxShadow: '0 2px 8px rgba(0,0,0,.12)', zIndex: 1 }}>
        <b style={num}>{fmt(sn.fiyat)} ₺</b> / {birim || 'adet'}<br /><span style={{ color: R.not }}>{tKisa(sn.tarih)} · {sn.seri}</span></div>}
    </div>
  );
}

// 📈 FİYAT İZİ (adım 169 · sahip 14 Ara "ürüne tıkladığımda iz mantığında göreyim tarihleriyle, ne kadarlık artış"):
// sunucu her günün geçerli fiyatını TEK kuralla (fiyat_bilgi) hesaplar; ekran yalnız gösterir. Artış kırmızı, düşüş yeşil.
export function FiyatIzi({ uid, birim, onToast }) {   // export: yalnız _inceleme_adim182/t2_js testi için
  const [v, setV] = useState(null);
  const [fatura, setFatura] = useState(null);   // adım 182: {tid, baslik} — fiyatın geldiği teslimin faturası
  const [hata, setHata] = useState('');
  const [ham, setHam] = useState(false);
  useEffect(() => {
    let canli = true;
    setV(null); setHata('');
    api(`/evvel-yeni/toptanci/fiyat/${encodeURIComponent(uid)}/gecmis`).then((r) => { if (canli) setV(r); }).catch((e) => { if (canli) setHata(e?.message || 'okunamadı'); });
    return () => { canli = false; };
  }, [uid]);
  if (hata) return <div style={{ fontSize: 12.5, color: R.kirmizi }}>Fiyat izi okunamadı: {hata}</div>;
  if (!v) return <div style={{ fontSize: 12.5, color: R.not }}>Fiyat izi yükleniyor…</div>;
  const d = v.degisimler || [];
  const cizgi = v.cizgi || []; const doluC = cizgi.filter((c) => c.fiyat != null); const ilk = doluC[0]; const son = cizgi[cizgi.length - 1];
  const cokTop = (v.seriler || []).length > 1;   // iki toptancı: tek çizgi zikzak yapar, olmayan zam gösterir → her biri kendi çizgisi
  const belgeGorur = v.belge_gorur !== false;   // Codex P1-1: fatura uçları ayrı izin (toptanci.liste) — sunucu söyler
  const iptal = (v.satirlar || []).filter((s) => s.iptal).length;
  return (
    <div style={{ display: 'grid', gap: 6, fontSize: 13 }}>
      <div style={{ display: 'flex', gap: 8, alignItems: 'baseline', flexWrap: 'wrap' }}>
        <b>📈 Fiyat izi</b>
        {v.guncel != null && <span style={{ color: R.not }}>şu an {fmt(v.guncel)} ₺ ({v.guncel_kaynak}{v.guncel_tarih ? ` · ${tKisa(v.guncel_tarih)}` : ''})</span>}
      </div>
      {!cokTop && ilk && son?.fiyat != null && ilk.fiyat !== son.fiyat && (() => {
        const y = Math.round(((son.fiyat - ilk.fiyat) * 1000) / ilk.fiyat) / 10; const artti = son.fiyat > ilk.fiyat;
        return <div style={{ ...num, fontSize: 15 }}>{fmt(ilk.fiyat)} ₺ → <b>{fmt(son.fiyat)} ₺</b> <b style={{ color: artti ? R.kirmizi : R.yesil }}>{artti ? '▲ +' : '▼ '}{y}%</b>
          <span style={{ fontSize: 12, color: R.not }}> · {tKisa(ilk.tarih)} tarihinden beri toplam{ilk.seri === 'elle' ? ' (ilk fiyat elle girilmişti)' : ''}</span></div>;
      })()}
      {doluC.length > 0 && <FiyatCizelgesi seriler={cokTop ? v.seriler : [{ ad: 'geçerli fiyat', cizgi }]} bugun={v.bugun} birim={birim} />}
      {!d.length && <div style={{ color: R.not }}>Bu ürünün tarihli fiyat geçmişi yok.</div>}
      <div style={{ display: 'grid', gap: 3, maxHeight: 240, overflowY: 'auto' }}>
        {[...d].reverse().map((x, i) => {
          const renk = x.yuzde > 0 ? R.kirmizi : x.yuzde < 0 ? R.yesil : R.not;
          return (
            <div key={i} style={{ display: 'flex', gap: 8, alignItems: 'baseline', flexWrap: 'wrap', borderBottom: `1px solid ${R.cizgi}`, padding: '3px 0' }}>
              <span style={{ ...num, minWidth: 74, color: R.not }}>{tKisa(x.tarih)}</span>
              <span style={num}>{x.onceki != null ? <>{fmt(x.onceki)} → </> : null}<b>{fmt(x.yeni)} ₺</b></span>
              {x.yuzde != null
                ? <span style={{ ...num, color: renk, fontWeight: 800 }}>{x.yuzde > 0 ? '▲ +' : x.yuzde < 0 ? '▼ ' : '= '}{x.yuzde}% <span style={{ fontWeight: 400 }}>({x.fark > 0 ? '+' : ''}{fmt(x.fark)} ₺)</span></span>
                : <span style={{ color: R.not }}>ilk fiyat</span>}
              <span style={{ color: R.not, fontSize: 11.5, flex: 1, textAlign: 'right' }}>{x.seri}{String(x.kaynak || '').startsWith('fatura') ? ' · ' : x.kaynak && x.kaynak !== 'elle' ? ' · tutardan' : ''}
                {String(x.kaynak || '').startsWith('fatura') && !(x.belge_sayi > 0 && belgeGorur) && <span title={x.belge_sayi > 0 ? 'Faturayı görme iznin yok (Toptancılar)' : 'Faturanın fotoğrafı eklenmemiş'}>🧾 fatura</span>}</span>
              {x.belge_sayi > 0 && belgeGorur && <Dugme kucuk title="Faturayı göster" onClick={() => setFatura({ tid: x.teslim_id, baslik: `${x.seri} · ${tKisa(x.tarih)}` })}>🧾 faturayı gör</Dugme>}
            </div>);
        })}
      </div>
      <div style={{ fontSize: 11.5, color: R.not }}>Artış / azalış aynı toptancının bir önceki fiyatına göre; toptancının ilk fiyatı, elle girilen ve elle girişten sonraki fatura, o güne kadar geçerli fiyatla kıyaslanır.</div>
      {(v.toptancilar || []).length > 1 && <div style={{ fontSize: 12, color: R.not }}>Toptancıya göre son fiyat: {v.toptancilar.map((t) => `${t.toptanci} ${fmt(t.birim)} ₺ (${tKisa(t.tarih)})`).join(' · ')}</div>}
      {(v.satirlar || []).length > 0 && <div><Dugme kucuk onClick={() => setHam((x) => !x)}>{ham ? 'Kayıtları gizle' : `Bütün kayıtlar (${v.satirlar.length}${iptal ? ` · ${iptal} iptal` : ''})`}</Dugme></div>}
      {ham && <div style={{ display: 'grid', gap: 2, fontSize: 11.5, color: R.metin2, maxHeight: 180, overflowY: 'auto' }}>
        {v.satirlar.map((s, i) => <div key={i} style={{ textDecoration: s.iptal ? 'line-through' : 'none', opacity: s.iptal ? 0.6 : 1 }}>
          {tKisa(s.tarih)} · {s.birim != null ? `${fmt(s.birim)} ₺ / ${birim || 'adet'}` : 'elle fiyat kaldırıldı'} · {s.toptanci || s.tur}{s.kaynak ? ` · ${s.kaynak}` : ''}{s.girilen ? ` · ${s.girilen}` : ''} · yazıldı {s.zaman}{s.iptal ? ` · İPTAL: ${s.iptal}` : ''}
          {s.belge_sayi > 0 && belgeGorur && <> · <a href="#fatura" onClick={(e) => { e.preventDefault(); setFatura({ tid: s.teslim_id, baslik: `${s.toptanci || s.tur} · ${tKisa(s.tarih)}` }); }}>🧾 faturayı gör</a></>}</div>)}
      </div>}
      {fatura && <Pencere baslik={<>🧾 Fatura · {fatura.baslik}</>} onKapat={() => setFatura(null)} genislik={1000} kapatDugmesi>
        <FaturaGorsel tid={fatura.tid} onToast={onToast} />
      </Pencere>}
    </div>
  );
}

function FaturaIste({ t, mesgul, gonder }) {
  const f = t.fatura_iste;
  if (!f.wa_no) return <Dugme kucuk disabled title="Tanımlar › Toptancılar'da telefon yok">📲 Fatura iste ({f.sayi}) — telefon yok</Dugme>;
  return (
    <Dugme kucuk disabled={mesgul} title={f.istendi ? `Son istek ${f.istendi}${f.isteyen ? ` · ${f.isteyen}` : ''}` : '7+ gündür faturası gelmeyen teslimler'}
      onClick={() => {
        const url = `https://wa.me/${f.wa_no}?text=${encodeURIComponent(f.wa_metin)}`;
        const uzun = url.length > 1800;   // L6-111 ile aynı: uzun mesaj panoya
        if (uzun) { try { navigator.clipboard?.writeText(f.wa_metin)?.catch?.(() => {}); } catch { /* pano yok */ } }
        window.open(uzun ? `https://wa.me/${f.wa_no}` : url, '_blank', 'noopener');
        gonder('/evvel-yeni/toptanci/fatura-iste', { toptanci_id: t.id });
      }}>📲 Fatura iste ({f.sayi}){f.istendi ? ` · istendi ${f.istendi}` : ''}</Dugme>
  );
}

function Pencere({ genis, ...p }) {   // ortak Pencere'nin Toptancı ayarı (T4-06): kendi Vazgeç düğmesi olan formlar
  return <OrtakPencere genislik={genis ? 920 : 440} kapatDugmesi={false} aralik={12} {...p} />;   // çağıran verdiyse o geçer (Fable D5-B2)
}
function Butonlar({ mesgul, onVazgec, onKaydet }) {
  return (
    <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
      <Dugme kucuk onClick={onVazgec} disabled={mesgul}>Vazgeç</Dugme>
      <Dugme ana onClick={onKaydet} disabled={mesgul}>{mesgul ? 'Kaydediliyor…' : 'Kaydet'}</Dugme>
    </div>
  );
}

// ── 📈 ZAM TAKİBİ (adım 185 · sahip 23 Ara "izlerde ürün artışlarını takip edebilmeliyiz"): bütün ürünlerin fiyat değişimleri tek listede.
// Hesap sunucuda (ürün iziyle AYNI _degisimler); ekran yalnız süzer ve dizer.
const CINS = { zam: null, indirim: null, ilk_fatura: 'önceki fiyat elle girilmişti', toptanci_farki: 'önceki fiyat başka toptancıdan', elle: 'elle girildi', elle_kaldirildi: 'elle fiyat kaldırıldı' };
const ayAd = (a) => new Date(`${a}-15T12:00:00`).toLocaleDateString('tr-TR', { month: 'long', year: 'numeric' });
export function ZamTakibi({ onToast }) {
  const [v, setV] = useState(null);
  const [hata, setHata] = useState('');
  const [yon, setYon] = useState('artis');   // artis · dusus · hepsi
  const [ara, setAra] = useState('');
  const [iz, setIz] = useState(null);
  const [fatura, setFatura] = useState(null);
  const [gir, setGir] = useState(null);
  const [bekHepsi, setBekHepsi] = useState(false);
  const yukle = useCallback(() => api('/evvel-yeni/toptanci/fiyat-degisimleri').then((r) => { setV(r); setHata(''); }).catch((e) => setHata(e?.message || 'okunamadı')), []);
  useEffect(() => { yukle(); }, [yukle]);
  if (hata && !v) return <div style={{ ...kart, padding: 16, color: R.kirmizi }}>Zam takibi okunamadı: {hata} <Dugme kucuk onClick={yukle}>Tekrar dene</Dugme></div>;
  if (!v) return <div style={{ color: R.not }}>Fiyat değişimleri hazırlanıyor…</div>;
  const q = ara.trim().toLocaleLowerCase('tr');
  const liste = v.degisimler.filter((d) => (yon === 'hepsi' || (yon === 'artis' ? d.fark > 0 : d.fark < 0)) && (!q || `${d.ad} ${d.seri} ${d.kategori}`.toLocaleLowerCase('tr').includes(q)));
  const aylar = [...new Set(liste.map((d) => d.tarih.slice(0, 7)))];
  const bek = v.bekleyen || [];
  return (
    <div style={{ display: 'grid', gap: 14 }}>
      {bek.length > 0 && (
        <div style={{ ...kart, padding: 12, display: 'grid', gap: 6, border: `1px solid ${R.amber}` }}>
          <b>⚠ Fiyatı girilmemiş faturalar ({bek.length})</b>
          <span style={{ fontSize: 12.5, color: R.not }}>Fatura tutarı ile sistemin hesabı farklı ya da kalemin fiyatı yok. Zam gelmiş, tutar veya adet yanlış yazılmış olabilir. Fiyatlar girilene kadar sistem eski fiyatla hesaplar.</span>
          {(bekHepsi ? bek : bek.filter((x) => x.neden !== 'kucuk')).map(({ h, t, neden }) => (
            <div key={h.id} style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', borderTop: `1px solid ${R.cizgi}`, paddingTop: 6, fontSize: 13 }}>
              <span style={{ ...num, color: R.not, minWidth: 74 }}>{tKisa(h.tarih)}</span>
              <span style={{ flex: '1 1 240px', minWidth: 0 }}><b>{t.ad}</b> · {h.sube}<br /><span style={{ fontSize: 11.5, color: R.not }}>{(h.kalemler || []).map((k) => `${k.ad} ×${k.adet}`).join(' · ')}</span></span>
              {neden === 'fiyatsiz' ? <span style={num}><b>{fmt(h.kesin)} ₺</b> <b style={{ color: R.kirmizi }}>{h.fiyat_eksik} kalemin fiyatı yok</b></span>
                : <span style={num}>tahmin {fmt(h.tahmini)} → <b>{fmt(h.kesin)} ₺</b> <b style={{ color: h.kesin > h.tahmini ? R.kirmizi : R.yesil }}>{h.kesin > h.tahmini ? '▲ +' : '▼ '}{h.sapma || (Math.round((h.kesin - h.tahmini) * 1000 / h.tahmini) / 10)}%</b></span>}
              {izinVar('toptanci.fiyat.islem') && <Dugme kucuk onClick={() => setGir({ h, t })}>🧾 fiyatları gir</Dugme>}
            </div>))}
          {!bekHepsi && bek.some((x) => x.neden === 'kucuk') && <span><Dugme kucuk onClick={() => setBekHepsi(true)}>Farkı %5'in altında {bek.filter((x) => x.neden === 'kucuk').length} teslim daha</Dugme></span>}
        </div>)}
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
        {[['artis', '▲ Artanlar'], ['dusus', '▼ Düşenler'], ['hepsi', 'Hepsi']].map(([k, ad]) => <Dugme key={k} kucuk ana={yon === k} onClick={() => setYon(k)}>{ad}</Dugme>)}
        <input value={ara} onChange={(e) => setAra(e.target.value)} placeholder="ürün ya da toptancı ara" style={{ ...ALAN, marginLeft: 'auto', width: 220 }} />
      </div>
      {!liste.length && <div style={{ color: R.not, fontSize: 13 }}>Bu süzgeçte fiyat değişimi yok.</div>}
      {aylar.map((a) => {
        const s = liste.filter((d) => d.tarih.startsWith(a));
        const etki = s.reduce((x, d) => x + (d.cins === 'zam' || d.cins === 'indirim' ? d.etki || 0 : 0), 0);   // yalnız aynı toptancının iki faturası
        return (
          <div key={a} style={{ ...kart, padding: 12, display: 'grid', gap: 2 }}>
            <div style={{ display: 'flex', gap: 8, alignItems: 'baseline', flexWrap: 'wrap', paddingBottom: 4 }}>
              <b style={{ textTransform: 'capitalize' }}>{ayAd(a)}</b><span style={{ color: R.not, fontSize: 12.5 }}>{s.length} değişim</span>
              {Math.abs(etki) >= 1 && <span style={{ ...num, marginLeft: 'auto', fontSize: 12.5, color: R.not }}>aynı toptancının fiyat değişiminden <b style={{ color: etki > 0 ? R.kirmizi : R.yesil }}>{etki > 0 ? '+' : ''}{fmt(Math.round(etki * 100) / 100)} ₺</b></span>}
            </div>
            {s.map((d, i) => (
              <div key={`${d.urun_id}${d.tarih}${i}`} style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', borderTop: `1px solid ${R.cizgi}`, padding: '6px 0', fontSize: 13 }}>
                <span style={{ ...num, color: R.not, minWidth: 74 }}>{tKisa(d.tarih)}</span>
                <span style={{ flex: '1 1 200px', minWidth: 0 }}>
                  <button type="button" title="Fiyat izini aç" onClick={() => setIz(d)} style={{ border: 'none', background: 'none', padding: 0, font: 'inherit', fontWeight: 700, color: 'var(--pi-accent)', cursor: 'pointer', textAlign: 'left' }}>{d.ad}</button>
                  <br /><span style={{ fontSize: 11.5, color: R.not }}>{d.seri}{CINS[d.cins] && CINS[d.cins] !== 'elle girildi' ? ` · ${CINS[d.cins]}` : ''}</span></span>
                <span style={{ ...num, minWidth: 170 }}>{fmt(d.onceki)} → <b>{fmt(d.yeni)} ₺</b><span style={{ color: R.not, fontSize: 11.5 }}> / {d.birim}</span></span>
                <b style={{ ...num, minWidth: 74, color: d.fark > 0 ? R.kirmizi : R.yesil }}>{d.fark > 0 ? '▲ +' : '▼ '}{d.yuzde}%</b>
                <span style={{ ...num, minWidth: 130, color: R.not, fontSize: 12 }}>{d.etki != null ? `${d.adet} ${d.birim}: ${d.etki > 0 ? '+' : ''}${fmt(d.etki)} ₺` : ''}</span>
                {d.belge_sayi > 0 && v.belge_gorur && <Dugme kucuk title="Faturayı göster" onClick={() => setFatura({ tid: d.teslim_id, baslik: `${d.seri} · ${tKisa(d.tarih)}` })}>🧾 fatura</Dugme>}
              </div>))}
          </div>);
      })}
      <div style={{ fontSize: 11.5, color: R.not }}>Fiyatlar KDV dahil. Artış, aynı toptancının bir önceki fiyatına göredir. «Önceki fiyat elle girilmişti» yazanlarda fark zam da olabilir, eski kaydın yanlışlığı da.</div>
      {iz && <Pencere baslik={<>📈 {iz.ad}</>} onKapat={() => setIz(null)} genislik={620} kapatDugmesi><FiyatIzi uid={iz.urun_id} birim={iz.birim} onToast={onToast} /></Pencere>}
      {fatura && <Pencere baslik={<>🧾 Fatura · {fatura.baslik}</>} onKapat={() => setFatura(null)} genislik={1000} kapatDugmesi><FaturaGorsel tid={fatura.tid} onToast={onToast} /></Pencere>}
      {gir && <KalemFiyatPencere h={gir.h} t={gir.t} onKapat={() => setGir(null)} onToast={onToast} yenile={yukle} />}
    </div>
  );
}

// ── 🏷️ ÜRÜN FİYATLARI — sahip (2026-10-16): "paneldeki kategori şekliyle ürün fiyatlarını kur, benzer olsun;
//    fiyatı olmayan ürünleri manuel girebilelim" ──
const KAYNAK_RENK = { elle: 'var(--pi-accent)', 'son alış': R.yesil, katalog: R.amber, 'toptancı': R.yesil };
export function UrunFiyatlari({ onToast }) {
  const [v, setV] = useState(null);
  const [hata, setHata] = useState(null);
  const [kat, setKat] = useState(null);
  const [sadeceEksik, setSadeceEksik] = useState(false);
  const [gorunum, setGorunum] = useState('fiyat');   // adım 185: fiyat · zam
  const [duz, setDuz] = useState(null);   // {u, deger}
  const [mesgul, setMesgul] = useState(false);
  const [evren, setEvrenS] = useState(() => { try { return localStorage.getItem('ey_fiyat_evren') || ''; } catch { return ''; } });
  const setEvren = (x) => { try { localStorage.setItem('ey_fiyat_evren', x); } catch { /* yok */ } setEvrenS(x); setV(null); setKat(null); };
  const yukle = useCallback(async () => {
    try {
      const r = await api('/evvel-yeni/toptanci/fiyatlar' + (evren ? `?evren=${evren}` : ''));
      if (r.varsayilan_evren === 'yeni' && evren) {   // 1 Kasım'dan sonra eski seçim yapışık kalmasın
        try { localStorage.removeItem('ey_fiyat_evren'); } catch { /* yok */ }
        setEvrenS(''); return;
      }
      setV(r); setHata(null);
      const q = new window.URLSearchParams(window.location.search);
      const hedef = q.get('urun');
      const hk = hedef && r.kategoriler.find((k) => k.urunler.some((u) => u.id === hedef));
      if (hk) {
        const u = hk.urunler.find((x) => x.id === hedef);
        setKat(hk.id); setDuz({ u, deger: '', tarih: '' });
      } else {
        if (q.get('eksik')) { setSadeceEksik(true); setKat((k) => k || (r.kategoriler.find((x) => x.eksik) || r.kategoriler[0])?.id); }
        else setKat((k) => k || r.kategoriler[0]?.id);
      }
      if (hedef || q.get('eksik')) window.history.replaceState({}, '', window.location.pathname);
    }
    catch (e) { setHata(e?.message || 'okunamadı'); }
  }, [evren]);
  useEffect(() => { yukle(); }, [yukle]);
  const kaydet = async (birim) => {
    setMesgul(true);
    try { const r = await api('/evvel-yeni/toptanci/fiyat', { method: 'POST', body: { urun_id: duz.u.id, birim, tarih: duz.tarih || null } }); onToast?.(r.mesaj); setDuz(null); yukle(); }
    catch (e) { onToast?.(e?.message || 'Kaydedilemedi'); } finally { setMesgul(false); }
  };
  if (hata && !v) return <div className="pi"><style>{PI_CSS}</style><div style={{ ...kart, padding: 16, color: R.kirmizi }}>Fiyatlar okunamadı: {hata} <Dugme kucuk onClick={yukle}>Tekrar dene</Dugme></div></div>;
  if (!v) return <div className="pi"><style>{PI_CSS}</style><div style={{ color: R.not }}>Fiyatlar hazırlanıyor…</div></div>;
  const secili = v.kategoriler.find((k) => k.id === kat) || v.kategoriler[0];
  const urunler = (secili?.urunler || []).filter((u) => !sadeceEksik || u.gecerli == null);
  return (
    <div className="pi" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <style>{PI_CSS}</style>
      <div style={{ display: 'flex', alignItems: 'flex-end', gap: 10, flexWrap: 'wrap' }}>
        <div><div className="pi-eyebrow">Evvel Yeni · Tedarik</div><h1 style={{ fontSize: 30 }}>Ürün fiyatları</h1></div>
        <span style={{ marginLeft: 'auto', display: 'flex', gap: 8, alignItems: 'center' }}>
          {v.eksik > 0 && <Cip tur="kirmizi">{v.eksik} / {v.toplam} ürünün fiyatı yok</Cip>}
          {gorunum === 'fiyat' && <label style={{ fontSize: 13, display: 'flex', gap: 5, alignItems: 'center' }}><input type="checkbox" checked={sadeceEksik} onChange={(e) => setSadeceEksik(e.target.checked)} />yalnız fiyatı olmayanlar</label>}
        </span>
      </div>
      {v.evren === 'yeni' && <div style={{ display: 'flex', gap: 6 }}>
        <Dugme ana={gorunum === 'fiyat'} onClick={() => { setGorunum('fiyat'); yukle(); }}>🏷️ Fiyatlar</Dugme>
        <Dugme ana={gorunum === 'zam'} onClick={() => setGorunum('zam')}>📈 Zam takibi</Dugme>
      </div>}
      {gorunum === 'zam' && v.evren === 'yeni' ? <ZamTakibi onToast={onToast} /> : <>
      <div style={{ ...kart, padding: '8px 12px', display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', fontSize: 13 }}>
        <span style={{ color: R.not }}>Katalog:</span>
        <b style={{ color: v.evren === 'yeni' ? R.yesil : R.not }}>{v.evren === 'yeni' ? '🆕 Yeni katalog (Evvel Yeni)' : '🔁 Geçiş — eski katalog'}</b>
        <span style={{ flex: 1 }} />
        {v.varsayilan_evren !== 'yeni' && <Dugme kucuk onClick={() => setEvren(v.evren === 'yeni' ? 'eski' : 'yeni')}>{v.evren === 'yeni' ? 'Eski kataloğa dön' : 'Yeni kataloğa geç'}</Dugme>}
      </div>
      <div style={{ fontSize: 12.5, color: R.not }}>{v.not}</div>
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
        {v.kategoriler.map((k) => (
          <button key={k.id} type="button" onClick={() => setKat(k.id)} style={{
            font: 'inherit', fontWeight: 700, fontSize: 14, padding: '9px 14px', borderRadius: 12, cursor: 'pointer',
            border: `1px solid ${secili?.id === k.id ? 'var(--pi-accent)' : 'var(--pi-line)'}`,
            background: secili?.id === k.id ? 'var(--pi-accent)' : 'var(--pi-paper)', color: secili?.id === k.id ? 'var(--pi-on-accent)' : 'var(--pi-ink)',
          }}>{k.emoji ? `${k.emoji} ` : ''}{k.ad}{k.eksik ? <span style={{ marginLeft: 6, background: R.kirmizi, color: '#fff', borderRadius: 99, padding: '0 7px', fontSize: 11.5 }}>{k.eksik}</span> : null}</button>
        ))}
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(170px, 1fr))', gap: 10 }}>
        {urunler.map((u) => (
          <button key={u.id} type="button" onClick={() => setDuz({ u, deger: '', tarih: '' })} style={{
            ...kart, textAlign: 'left', cursor: 'pointer', font: 'inherit', color: 'var(--pi-ink)', padding: 12, minHeight: 92,
            display: 'flex', flexDirection: 'column', gap: 4, border: u.gecerli == null ? `2px solid ${R.kirmizi}` : kart.border,
          }}>
            <b style={{ fontSize: 14, lineHeight: 1.2 }}>{u.ad}</b>
            {u.gecerli != null
              ? <span style={{ ...num, fontSize: 20, fontWeight: 800 }}>{fmt(u.gecerli)} ₺<span style={{ fontSize: 12, fontWeight: 600, color: R.not }}> / {u.birim || 'adet'}</span></span>
              : <span style={{ color: R.kirmizi, fontWeight: 700 }}>fiyat yok — gir</span>}
            {u.koli && u.gecerli != null && <span style={{ fontSize: 11.5, color: R.not }}>1 koli ({u.koli} adet) = {fmt(u.gecerli * u.koli)} ₺</span>}
            {u.kaynak && <span style={{ fontSize: 11.5, color: KAYNAK_RENK[u.kaynak] }}>{u.kaynak}{u.kaynak === 'son alış' && u.son_alis?.kdv_yok ? ' (KDV oranı yok)' : ''}</span>}
            {u.son_degisim && <span style={{ fontSize: 12, fontWeight: 700, color: u.son_degisim.yuzde > 0 ? R.kirmizi : R.yesil }}>
              {u.son_degisim.yuzde > 0 ? '▲ +' : '▼ '}{u.son_degisim.yuzde}% <span style={{ fontWeight: 400, color: R.not }}>· {tKisa(u.son_degisim.tarih)} (önce {fmt(u.son_degisim.onceki)})</span></span>}
            {u.toptanci.length > 0 && <span style={{ fontSize: 11, color: R.not }}>{u.toptanci.map((t) => `${t.toptanci}: ${fmt(t.birim)}`).join(' · ')}</span>}
            {v.evren === 'yeni' && <span style={{ fontSize: 11, color: 'var(--pi-accent)' }}>📈 fiyat izi için tıkla</span>}
          </button>
        ))}
        {urunler.length === 0 && <div style={{ color: R.not, fontSize: 13 }}>{sadeceEksik ? 'Bu kategoride fiyatı olmayan ürün yok ✓' : 'Ürün yok.'}</div>}
      </div>
      </>}
      {duz && (
        <Pencere baslik={<>🏷️ {duz.u.ad}</>} onKapat={() => setDuz(null)} genislik={520} kapatDugmesi={false} mesgul={mesgul} aralik={10}>   {/* ortak Pencere (T4-06) */}
            {v.evren === 'yeni' && <FiyatIzi uid={duz.u.id} birim={duz.u.birim} onToast={onToast} />}
            <div style={{ fontSize: 13, color: R.not, display: 'flex', flexDirection: 'column', gap: 2 }}>
              <span>Son alış: {duz.u.son_alis ? `${fmt(duz.u.son_alis.birim)} ₺${duz.u.son_alis.tarih ? ` (${tKisa(duz.u.son_alis.tarih)})` : ''}` : 'yok'}</span>
              <span>Katalog: {duz.u.katalog != null ? `${fmt(duz.u.katalog)} ₺` : 'yok'}</span>
              {duz.u.elle != null && <span>Elle girilen: {fmt(duz.u.elle)} ₺{duz.u.elle_kim ? ` · ${duz.u.elle_kim}` : ''}</span>}
            </div>
            <label style={{ display: 'flex', flexDirection: 'column', gap: 5, fontSize: 13, fontWeight: 600 }}>1 {(duz.u.birim || 'adet').toUpperCase()} fiyatı ₺ (KDV dahil){duz.u.koli ? ` — kolide ${duz.u.koli} adet var, koli fiyatını ${duz.u.koli}'e böl` : ''}
              <input autoFocus inputMode="decimal" value={duz.deger} placeholder={duz.u.gecerli != null ? `şu an ${fmt(duz.u.gecerli)}` : ''} onChange={(e) => setDuz({ ...duz, deger: e.target.value })}
                style={{ padding: '10px 12px', borderRadius: 10, border: '1px solid var(--pi-line)', background: 'var(--pi-bg)', color: 'var(--pi-ink)', font: 'inherit', fontSize: 18 }} /></label>
            {v.evren === 'yeni' && <label style={{ display: 'flex', flexDirection: 'column', gap: 5, fontSize: 13, fontWeight: 600 }}>Hangi günden geçerli?
              <input type="date" value={duz.tarih || ''} max={gunStr(new Date())} onChange={(e) => setDuz({ ...duz, tarih: e.target.value })} style={{ ...ALAN, width: 170 }} />
              <span style={{ fontSize: 11.5, fontWeight: 400, color: R.not }}>{duz.u.gecerli == null ? 'Boş bırakırsan 1 Kasım: bu ürünün ilk fiyatı, geçmiş tüketim de bununla hesaplanır.' : 'Boş bırakırsan bugün.'}</span></label>}
            <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', flexWrap: 'wrap' }}>
              {duz.u.elle != null && <Dugme kucuk disabled={mesgul} onClick={() => kaydet(null)}>Elle fiyatı kaldır</Dugme>}
              <Dugme kucuk disabled={mesgul} onClick={() => setDuz(null)}>Vazgeç</Dugme>
              <Dugme ana disabled={mesgul} onClick={async () => {
                const n = sayiTR(duz.deger, null);
                if (!(n > 0)) { onToast?.('Fiyat yaz'); return; }
                const g = duz.u.gecerli; const y = g ? Math.round(((n - g) * 1000) / g) / 10 : 0;
                if (g && (y <= -15 || y >= 50) && !(await sor({ soru: `${duz.u.ad}: şu an ${fmt(g)} ₺, sen ${fmt(n)} ₺ yazdın (${y > 0 ? '+' : ''}${y}%). Doğru mu?`,
                  ipucu: `Fiyat 1 ${duz.u.birim || 'adet'} için, KDV dahil. Koli ya da tane fiyatı yazılmış olmasın.`, tamam: 'Evet, doğru' }))) return;
                kaydet(n);
              }}>{mesgul ? 'Kaydediliyor…' : 'Kaydet'}</Dugme>
            </div>
        </Pencere>
      )}
    </div>
  );
}
