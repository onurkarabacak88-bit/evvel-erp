// ─────────────────────────────────────────────────────────────────────────────
// 💳 EVVEL YENİ · KARTLAR — sade: tek rakam KULLANILABİLİR LİMİT
//
// Sahip (2026-10-16): "Evvel'de sürekli hesaplama yapmak için çok çabalıyordu; ödeme alanından
// kartların limitlerinde hareketi arttırması yeterli — daha basit bir mantıkta kuralım."
// Son teyit (bankada yazan rakam) + Ödeme formunda kartla ödenenler (−) + kart borcu ödemeleri (+).
// Taksit / faiz / asgari yok. Bütün rakamlar /api/evvel-yeni/kart'tan; ekran yalnız dizer.
// ─────────────────────────────────────────────────────────────────────────────
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../../utils/api';
import { sayiTR } from '../../utils/trSayi';
import { ALAN, Cip, Dugme, dugmeSade, Etiket, fmt, kart, num, OzetKutusu, PI_CSS, R, sayfayaGit, soruOnay, tKisa, tUzun, useSonIstek } from './KasaModulu';
import { AY_UZUN, AyIzgara, DURUM, Lejant, Pencere, tutarYaz, YilSecici } from './AyTakvim';
import { bugunTR } from '../../utils/trTarih';

export const KART_SAYFALAR = [
  { id: 'kartlar', ad: 'Kartlar', alt: 'Kullanılabilir limit · son ödeme' },
  { id: 'kart_takvimi', ad: 'Kart ödeme takvimi', alt: 'Kart × ay · son ödemeler' },
];

const alan = { ...ALAN, width: '100%', padding: '10px 12px', fontSize: 15, minWidth: 0 };   // temel stil KasaModulu ALAN (T4-15)
const sayi = (x) => sayiTR(x, null);   // tek kaynak utils/trSayi
const gunBugun = bugunTR;   // Dalga 5 (C-T4-02): tarih tek kaynaktan

export default function KartModulu({ onToast }) {
  const [v, setV] = useState(null);
  const [hata, setHata] = useState(null);
  const [teyit, setTeyit] = useState(null);   // {kart, kullanilabilir, ekstre_borc, asgari, son_odeme, tarih, not_}
  const [acik, setAcik] = useState(null);
  const [mesgul, setMesgul] = useState(false);
  const no = useRef(0);
  const yukle = useCallback(async () => {
    const n = ++no.current;
    try { const r = await api('/evvel-yeni/kart/ozet'); if (n === no.current) { setV(r); setHata(null); } } catch (e) { if (n === no.current) setHata(e?.message || 'okunamadı'); }
  }, []);
  useEffect(() => { yukle(); }, [yukle]);

  const kaydet = async () => {
    const k = sayi(teyit.kullanilabilir); const e = sayi(teyit.ekstre_borc); const a = sayi(teyit.asgari);
    if (k == null || Number.isNaN(k)) { onToast?.('Bankada yazan kullanılabilir limiti yaz'); return; }
    if (Number.isNaN(e)) { onToast?.('Ekstre borcu: sayı yaz'); return; }
    if (Number.isNaN(a)) { onToast?.('Asgari: sayı yaz'); return; }
    setMesgul(true);
    try {
      const r = await api(`/evvel-yeni/kart/${teyit.kart.id}/teyit`, { method: 'POST', body: { kullanilabilir: k, ekstre_borc: e, asgari: a, son_odeme: teyit.son_odeme || null, tarih: teyit.tarih || null, not_: (teyit.not_ || '').trim() || null } });
      onToast?.(r.mesaj); setTeyit(null); yukle();
    } catch (x) { onToast?.(x?.message || 'Kaydedilemedi'); } finally { setMesgul(false); }
  };

  // Sahip: "kartları silmek de olsun" — her yerden kalkar (liste, ödeme formu, toplam); geçmiş ödemelerde adı kalır
  const sil = async (k) => {
    if (!(await soruOnay(`"${k.ad.trim()}" kartı silinsin mi?

Kartlar ekranından ve ödeme formundan kalkar. Geçmiş ödemelerde adı kalır. Tanımlar → Kartlar'dan geri açılabilir.`))) return;
    try { await api(`/evvel-yeni/tanim/kart/${encodeURIComponent(k.id)}`, { method: 'POST', body: { aktif: false } }); onToast?.('Kart silindi'); yukle(); }
    catch (x) { onToast?.(x?.message || 'Silinemedi'); }
  };

  if (hata && !v) return <div className="pi"><style>{PI_CSS}</style><div style={{ ...kart, padding: 16, color: R.kirmizi }}>Kartlar okunamadı: {hata} <Dugme kucuk onClick={yukle}>Tekrar dene</Dugme></div></div>;
  if (!v) return <div className="pi"><style>{PI_CSS}</style><div style={{ color: R.not }}>Kartlar hazırlanıyor…</div></div>;

  // ortak limitli kartlar tek kutuda
  const gruplar = [];
  for (const k of v.kartlar) {
    const g = k.grup ? gruplar.find((x) => x.grup && x.grup.ad === k.grup.ad) : null;
    if (g) g.kartlar.push(k); else gruplar.push({ grup: k.grup || null, kartlar: [k] });
  }

  return (
    <div className="pi" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <style>{PI_CSS}</style>
      <div><div className="pi-eyebrow">Evvel Yeni · Kartlar</div><h1 style={{ fontSize: 30 }}>Kartlar</h1></div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))', gap: 10 }}>
        <Kutu ad="Toplam limit" deger={fmt(v.toplam.limit)} />
        <Kutu ad="Kullanılabilir" deger={fmt(v.toplam.kullanilabilir)} renk={R.yesil} />
        {/* F3.13 (sim 26 Eki): ölü sayıydı → hangi kartın hangi ay ödeneceği Kart takviminde */}
        <button type="button" onClick={() => sayfayaGit('kart_takvimi')} title="Kart takvimi" style={{ ...dugmeSade, display: 'block' }}>
          <Kutu ad="7 gün içinde ödenecek ›" deger={fmt(v.toplam.son_odeme_kalan)} renk={v.toplam.son_odeme_kalan > 0 ? R.kirmizi : undefined} />
        </button>
      </div>
      {v.yaklasan.length > 0 && (
        <div style={{ ...kart, padding: 12, borderLeft: `5px solid ${R.kirmizi}`, display: 'flex', flexDirection: 'column', gap: 6 }}>
          <b>⏰ Son ödemesi yaklaşan</b>
          {v.yaklasan.map((y) => (
            <div key={y.id} style={{ fontSize: 13.5 }}><b>{y.ad}</b> · {tUzun(y.tarih)} ({y.gun_kaldi === 0 ? 'BUGÜN' : `${y.gun_kaldi} gün`})
              {y.kalan != null ? <> · kalan <b style={num}>{fmt(y.kalan)}</b> ₺ <span style={{ color: R.not }}>(ekstre {fmt(y.ekstre)}, ödenen {fmt(y.odenen)})</span></> : <span style={{ color: R.not }}> · ekstre tutarı girilmedi</span>}</div>
          ))}
          <div style={{ fontSize: 12, color: R.not }}>Ödeyince Ödeme bölümünden "Kart borcu" olarak gir — buradan kendiliğinden düşer.</div>
        </div>
      )}
      <div style={{ fontSize: 12.5, color: R.not }}>{v.not}</div>

      {gruplar.map((g) => {
        const k0 = g.kartlar[0];
        const lim = k0.limit; const kul = k0.kullanilabilir;
        const oran = lim && kul != null ? Math.max(0, Math.min(1, (lim - kul) / lim)) : null;
        // 29 Eki fikir taraması 5by-b (Codex): doluluk ≥%75 amber · ≥%90 kırmızı — çubuk, rozet ve rakam TEK eşik (limit girilmiş kartta; ortak limitte grup)
        const dolu = oran == null ? null : oran >= 0.9 ? 'kirmizi' : oran >= 0.75 ? 'sari' : null;
        return (
          <div key={g.grup ? `g:${g.grup.ad}` : k0.id} style={{ ...kart, padding: 14, display: 'flex', flexDirection: 'column', gap: 10 }}>
            {g.grup && <Cip>ortak limit · {g.grup.ad} — {g.kartlar.length} kart aynı limiti kullanır</Cip>}
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 14, alignItems: 'flex-end' }}>
              <div style={{ flex: '1 1 220px', minWidth: 0 }}>
                <div style={{ fontWeight: 800, fontSize: 17 }}>{g.kartlar.map((k) => k.ad.trim()).join(' + ')}</div>
                <div style={{ fontSize: 12.5, color: R.not }}>{[k0.banka, k0.kimin].filter(Boolean).join(' · ')}{k0.kesim_gunu ? ` · kesim her ayın ${k0.kesim_gunu}'i` : ''}{k0.son_odeme_gunu ? ` · son ödeme ${k0.son_odeme_gunu}'i` : ''}</div>
              </div>
              <div style={{ textAlign: 'right' }}>
                <div style={{ fontSize: 12, color: R.not }}>Kullanılabilir</div>
                <div style={{ ...num, fontSize: 26, fontWeight: 800, color: (kul != null && kul < 0) || dolu === 'kirmizi' ? R.kirmizi : dolu === 'sari' ? R.amber : R.yesil }}>{kul != null ? fmt(kul) : '—'} ₺</div>
                {dolu && <Cip tur={dolu}>limit doluluğu %{Math.floor(oran * 100)}</Cip>}
                <div style={{ fontSize: 12, color: R.not }}>limit {lim != null ? fmt(lim) : '—'}{k0.kullanilan != null ? ` · kullanılan ${fmt(k0.kullanilan)}` : ''}</div>
              </div>
            </div>
            {/* sahip 1 Kas (Fable L4b): kart borcu ayrı ayrı — bu dönem harcaması (formdan) + önceki dönemlerden devreden (ekstre kalanı + taksitler) */}
            {k0.borc_dagilim && (
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 14px', fontSize: 13 }}>
                <span>Kart borcu: önceki dönemlerden devreden <b style={num}>{fmt(k0.borc_dagilim.devreden)}</b> ₺ <span style={{ color: R.not }}>(ekstre kalanı + taksitler)</span></span>
                <span>· bu dönem harcaması <b style={num}>{fmt(k0.borc_dagilim.bu_donem)}</b> ₺ <span style={{ color: R.not }}>(son ekstreden beri, ödeme formundan)</span></span>
                {k0.borc_dagilim.tutmuyor && <span style={{ color: R.amber }}>· bu dönem harcaması kullanılandan {fmt(k0.borc_dagilim.fark)} ₺ fazla görünüyor — bankadaki rakamı gir (Teyit)</span>}
                {g.kartlar.filter((k) => k.acilis_borc).map((k) => <span key={k.id} style={{ color: R.not }}>· {g.kartlar.length > 1 ? `${k.ad.trim()}: ` : ''}açılışta devreden (Tanımlar, dönem başı) {fmt(k.acilis_borc)} ₺</span>)}
              </div>
            )}
            {oran != null && <div style={{ height: 8, borderRadius: 99, background: 'var(--pi-line)', overflow: 'hidden' }}><div style={{ width: `${oran * 100}%`, height: '100%', background: dolu === 'kirmizi' ? R.kirmizi : dolu === 'sari' ? R.amber : 'var(--pi-accent)' }} /></div>}
            {g.kartlar.map((k) => (
              <div key={k.id} style={{ display: 'flex', flexDirection: 'column', gap: 6, borderTop: g.kartlar.length > 1 ? '1px solid var(--pi-line)' : 'none', paddingTop: g.kartlar.length > 1 ? 8 : 0 }}>
                {g.kartlar.length > 1 && <b style={{ fontSize: 14 }}>{k.ad}</b>}
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center', fontSize: 13 }}>
                  {k.cipa ? <span>Son teyit <b>{tKisa(k.cipa.tarih)}</b> ({k.teyit_gun_once} gün önce): {fmt(k.cipa.kullanilabilir)} ₺
                    {k.cipa.kaynak === 'eski_sistem' && <span style={{ color: R.amber }}> · {k.cipa.not}</span>}
                    {k.cipa.fark != null && (Math.abs(k.cipa.fark) < 1 ? <span style={{ color: R.yesil }}> · sistemle tuttu ✓</span>
                      : <span style={{ color: R.kirmizi }}> · bankayla fark {k.cipa.fark > 0 ? '+' : ''}{fmt(k.cipa.fark)}</span>)}</span>
                    : <span style={{ color: R.kirmizi }}>Hiç teyit yok — bankada yazan kullanılabilir limiti gir</span>}
                  {k.teyit_gun_once != null && k.teyit_gun_once > 35 && <Cip tur="sari">teyit eski</Cip>}
                  <span style={{ marginLeft: 'auto', display: 'flex', gap: 6 }}>
                    {k.hareketler.length > 0 && <Dugme kucuk onClick={() => setAcik(acik === k.id ? null : k.id)}>{acik === k.id ? 'Gizle' : `${k.hareketler.length} hareket`}</Dugme>}
                    <Dugme ana kucuk onClick={() => setTeyit({ kart: k, kullanilabilir: '', ekstre_borc: '', asgari: '', son_odeme: '', tarih: gunBugun(), not_: '' })}>Bankadaki rakamı gir</Dugme>
                    <Dugme kucuk onClick={() => sil(k)}>🗑 Sil</Dugme>
                  </span>
                </div>
                {k.son_odeme && <div style={{ fontSize: 13 }}>Son ödeme <b>{tUzun(k.son_odeme.tarih)}</b> ({k.son_odeme.gun_kaldi === 0 ? 'BUGÜN' : `${k.son_odeme.gun_kaldi} gün`})
                  {/* F3.13 (sim 26 Eki): ekstredeki tarih tanımdaki günden farklıysa söylensin ("15'i" yazıp 12 Kasım göstermek kafa karıştırıyordu) */}
                  {k.son_odeme_gunu && Number(String(k.son_odeme.tarih).slice(8, 10)) !== k.son_odeme_gunu && <span style={{ color: R.not }}> · ekstredeki tarih (tanımda ayın {k.son_odeme_gunu}. günü)</span>}
                  {k.son_odeme.eski ? <span style={{ color: R.not }}> · eski sistemden ekstre {fmt(k.son_odeme.ekstre)} — yeni ekstreyi girince takip başlar</span>
                    : k.son_odeme.asgari_odendi ? <> · ekstre {fmt(k.son_odeme.ekstre)} − ödenen {fmt(k.son_odeme.odenen)} · <b style={{ color: R.yesil }}>asgari ({fmt(k.son_odeme.asgari)}) ödendi</b> · kalan <b style={num}>{fmt(k.son_odeme.kalan)}</b> ₺ devreder</>
                    : k.son_odeme.kalan != null ? <> · ekstre {fmt(k.son_odeme.ekstre)} − ödenen {fmt(k.son_odeme.odenen)} = kalan <b style={{ ...num, color: k.son_odeme.kalan > 0 ? R.kirmizi : R.yesil }}>{fmt(k.son_odeme.kalan)}</b> ₺{k.son_odeme.asgari ? <span style={{ color: R.not }}> · asgari {fmt(k.son_odeme.asgari)}</span> : null}</> : <span style={{ color: k.son_odeme.teyit_gerekli ? R.amber : R.not }}> · {k.son_odeme.teyit_gerekli ? `${k.son_odeme.asgari_odenmisti ? 'asgari ödenmişti, kalan devretti · ' : ''}önceki ekstrenin son günü geçti — yeni ekstreyi gir (Bankadaki rakamı gir)` : 'ekstre tutarı girilmedi'}</span>}</div>}
                {acik === k.id && (
                  <table style={{ borderCollapse: 'collapse', fontSize: 12.5, width: '100%' }}><tbody>
                    {k.hareketler.map((h, i) => (
                      <tr key={`${h.id}${i}`} style={{ borderTop: '1px solid var(--pi-line)' }}>
                        <td style={{ padding: '5px 6px', whiteSpace: 'nowrap' }}>{tKisa(h.gun)}</td>
                        <td style={{ padding: '5px 6px' }}>{h.tur === 'harcama' ? '💳 harcama' : '✅ borç ödemesi'} · {h.aciklama}</td>
                        <td style={{ padding: '5px 6px', textAlign: 'right', ...num, color: h.tutar < 0 ? R.kirmizi : R.yesil }}>{h.tutar > 0 ? '+' : ''}{fmt(h.tutar)}</td>
                      </tr>
                    ))}
                  </tbody></table>
                )}
              </div>
            ))}
          </div>
        );
      })}

      {teyit && (
        <Pencere baslik={<>🏦 {teyit.kart.ad} — bankadaki rakam</>} onKapat={() => setTeyit(null)} genislik={440} kapatDugmesi={false} mesgul={mesgul} aralik={12}>   {/* ortak Pencere (T4-06) */}
            <div style={{ fontSize: 12.5, color: R.not }}>Bankanın uygulamasında yazanı gir. Sistem beklediğiyle karşılaştırır; fark varsa forma girilmemiş harcama/ödeme vardır. Bundan sonra bu rakamdan devam eder.</div>
            <Etiket ad="Kullanılabilir limit ₺ *"><input style={alan} inputMode="decimal" value={teyit.kullanilabilir} onChange={(e) => setTeyit({ ...teyit, kullanilabilir: e.target.value })} autoFocus /></Etiket>
            <Etiket ad="Ekstre borcu ₺ (ekstre geldiyse)"><input style={alan} inputMode="decimal" value={teyit.ekstre_borc} onChange={(e) => setTeyit({ ...teyit, ekstre_borc: e.target.value })} /></Etiket>
            <Etiket ad="Asgari ödeme ₺ (ekstrede yazıyorsa)"><input style={alan} inputMode="decimal" value={teyit.asgari} onChange={(e) => setTeyit({ ...teyit, asgari: e.target.value })} /></Etiket>
            <Etiket ad="Ekstrenin son ödeme tarihi"><input style={alan} type="date" value={teyit.son_odeme} onChange={(e) => setTeyit({ ...teyit, son_odeme: e.target.value })} /></Etiket>
            <Etiket ad="Bu rakam hangi günün"><input style={alan} type="date" value={teyit.tarih} max={gunBugun()} onChange={(e) => setTeyit({ ...teyit, tarih: e.target.value })} /></Etiket>
            <Etiket ad="Not (fark varsa nedeni — ör. eskiden devreden taksit)"><input style={alan} maxLength={200} value={teyit.not_} onChange={(e) => setTeyit({ ...teyit, not_: e.target.value })} /></Etiket>
            <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
              <Dugme kucuk onClick={() => setTeyit(null)} disabled={mesgul}>Vazgeç</Dugme>
              <Dugme ana onClick={kaydet} disabled={mesgul}>{mesgul ? 'Kaydediliyor…' : 'Kaydet'}</Dugme>
            </div>
        </Pencere>
      )}
    </div>
  );
}

const Kutu = ({ ad, deger, renk }) => <OzetKutusu etiket={ad} deger={deger} renk={renk} birim="₺" buyuk />;   // ortak (T4-11)



// 💳 KART ÖDEME TAKVİMİ — sahip (2026-10-17): "kredi kartı ödemeleri için de kira takvimi gibi". Kart × 12 ay:
// son ödeme günü · ekstre (girilen teyitten; yoksa eski planın tutarı) · ödenen (Ödeme → Kart borcu) · durum.
export function KartTakvim({ onSekme }) {
  const [yil, setYil] = useState(() => new Date().getFullYear());
  const [v, setV] = useState(null);
  const [hata, setHata] = useState(null);
  const [sec, setSec] = useState(null);
  useSonIstek(`/evvel-yeni/kart/takvim?yil=${yil}`, setV, setHata, true);   // ortak 'son istek kazanır' (T4-09)
  const ode = (k, a) => {
    try { window.sessionStorage.setItem('ey_odeme_on', JSON.stringify({ konu: 'kart_borcu', kimin: k.id, ait_ay: a.ay, tutar: a.kalan || 0 })); } catch { /* yut */ }
    onSekme?.('odemeler');
  };
  const satirlar = (v?.kartlar || []).map((k) => ({
    id: k.id, baslik: k.ad, alt: k.son_odeme_gunu ? `son ödeme ${k.son_odeme_gunu}'i` : 'son ödeme günü tanımsız', k,
    aylar: k.aylar.map((a) => ({ ...a, ust: a.odenen > 0 ? fmt(a.odenen) : a.ekstre != null ? fmt(a.ekstre) : a.durum === 'once' ? '·' : '?',
      alt: a.iki_yerde ? '⚠ iki sistemde' : a.durum === 'asgari_odendi' ? `kalan ${fmt(a.kalan)} devretti` : (a.durum === 'kismi' || (a.odenen > 0 && a.kalan > 0)) ? `kalan ${fmt(a.kalan)}` : (a.ekstre == null && !['once', 'odendi'].includes(a.durum) ? 'ekstre yok' : null) })),
    sag: fmt(k.yil_odenen), sagAlt: 'ödenen',
  }));
  return (
    <div className="pi" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <style>{PI_CSS}</style>
      <div style={{ display: 'flex', alignItems: 'flex-end', gap: 10, flexWrap: 'wrap' }}>
        <div><div className="pi-eyebrow">Evvel Yeni · Kartlar</div><h1 style={{ fontSize: 30 }}>Kart ödeme takvimi</h1></div>
        <YilSecici yil={yil} setYil={setYil} />
      </div>
      <Lejant durumlar={['odendi', 'asgari_odendi', 'kismi', 'gecikti', 'yaklasiyor', 'gelecek']} />
      {hata && <div style={{ color: R.kirmizi }}>{hata}</div>}
      {!v && !hata && <div style={{ color: R.not }}>Takvim hazırlanıyor…</div>}
      {v && <AyIzgara satirlar={satirlar} onHucre={(s, a, i) => setSec({ k: s.k, a, i })} />}
      {v && <div style={{ fontSize: 12, color: R.not }}>"?" = o ayın ekstre tutarı girilmedi (Kartlar → teyit). {v.baslangic} öncesi aylar "·".</div>}
      {sec && (
        <Pencere baslik={`💳 ${sec.k.ad} · ${AY_UZUN[sec.i]} ${v.yil}`} onKapat={() => setSec(null)}>
          <div>Ekstre <b style={num}>{tutarYaz(sec.a.ekstre)}</b> ₺{sec.a.ekstre_kaynak === 'eski' && <span style={{ color: R.not }}> (eski sistemin tutarı)</span>}
            {' '}· ödenen <b style={num}>{fmt(sec.a.odenen)}</b> ₺{sec.a.kalan != null && <> · kalan <b style={num}>{fmt(sec.a.kalan)}</b> ₺</>}{sec.a.asgari != null && <> · asgari <b style={num}>{fmt(sec.a.asgari)}</b> ₺</>}</div>
          {sec.a.durum === 'asgari_odendi' && <div style={{ fontSize: 12.5, color: R.not }}>Bankanın asgarisi ödendi — vade karşılandı. Kalan bir sonraki ekstreye devretti; yeni ekstreyi girince oradan görünür.</div>}
          <div style={{ color: R.not, fontSize: 13 }}>{sec.a.son_odeme ? `Son ödeme ${tKisa(sec.a.son_odeme)}` : 'Son ödeme günü tanımsız'} · {DURUM[sec.a.durum]?.ad}</div>
          {sec.a.iki_yerde && <div style={{ fontSize: 12.5, color: R.amber }}>⚠ Hem eski sistemde hem Evvel Yeni'de ödeme var — biri mükerrer olabilir (toplanmadı).</div>}
          {sec.a.durum === 'ekstre_yok' && <div style={{ fontSize: 12.5, color: R.not }}>Bu ayın ekstresi girilmemiş — borç var mı bilinmiyor. Kartlar'da teyit edince burada görünür.</div>}
          {sec.a.durum === 'odeme_var' && <div style={{ fontSize: 12.5, color: R.amber }}>Ödeme var ama bu ayın ekstre tutarı girilmedi — borcun kapandığı bilinmiyor (Kartlar → teyit).</div>}
          {sec.a.durum !== 'odendi' && sec.a.durum !== 'once' && sec.a.durum !== 'ekstre_yok' && <div><Dugme kucuk ana onClick={() => ode(sec.k, sec.a)}>Kart borcunu öde →</Dugme></div>}
        </Pencere>
      )}
    </div>
  );
}
