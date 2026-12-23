// 🏦 KREDİLER — tak-çıkar modül (sunucu: evvel_yeni_kredi_api.py). Sahip (2026-10-17): "Krediler içinde kredi takvimi" —
// kredi × 12 ay (kira takvimi gibi). Borç = taksit; ödeme Ödeme ekranından (kredi seçilerek) → takvimde "ödendi".
import React, { useState } from 'react';
import { api } from '../../utils/api';
import { ALAN, Dugme, fmt, num, PI_CSS, R, sayfayaGit, sayiTR, tKisa, useSonIstek } from './KasaModulu';
import { ayTR } from '../../utils/trTarih';
import { AY_UZUN, AyIzgara, DURUM, Lejant, Pencere, YilSecici, tutarYaz } from './AyTakvim';

export const KREDI_SAYFALAR = [{ id: 'kredi_takvimi', ad: 'Kredi takvimi', alt: 'Kredi × ay · taksitler' }];
const alan = { ...ALAN, minWidth: 0, width: '100%' };   // temel stil KasaModulu ALAN (T4-15)
const ayBugun = ayTR;   // C-T4-02: UTC değil TR (gece 00–03 arası önceki aya kaymasın)

export default function KrediModulu({ onToast, onSekme }) {
  const [yil, setYil] = useState(() => new Date().getFullYear());
  const [v, setV] = useState(null);
  const [hata, setHata] = useState(null);
  const [sec, setSec] = useState(null);
  const [form, setForm] = useState(null);   // {id?, ad, tur, aylik_taksit, odeme_gunu, ilk_ay, taksit_sayisi, aktif} + planlı alanlar
  const [onizleme, setOnizleme] = useState(null);   // "Planı göster" sonucu (yazmaz)
  const yukle = useSonIstek(`/evvel-yeni/kredi/takvim?yil=${yil}`, setV, setHata, true);   // ortak 'son istek kazanır' (T4-09)

  const ode = (k, a) => {   // takvimden → Ödeme formu hazır (kredi + ay + kalan)
    try { window.sessionStorage.setItem('ey_odeme_on', JSON.stringify({ konu: 'kredi', kredi_id: k.id, kredi_ad: k.ad, ait_ay: a.ay, tutar: a.kalan })); } catch { /* yut */ }
    onSekme?.('odemeler');
  };
  // L6: planı bulunamayan kredide takvimde tıklanacak hücre KALMIYOR (bütün aylar "yok") — sahip ekranda kilitlenmesin
  const planYenidenYaz = (k) => {
    setOnizleme(null);
    setForm({ id: k.id, ad: k.ad, tur: k.tur, aktif: true, planli: true, planli_kayit: true, plan_adet: k.plan_adet,
      ilk_vade: '', adet: '', tutar: '', ilk_farkli: false, son_farkli: false });
  };
  const kullanimGeldi = (k) => {   // IS 5ds parça 3: kredi kullanımı (para bankaya geldi) TEK kapıdan — kredi seçili
    try { window.sessionStorage.setItem('ey_giris_on', JSON.stringify({ konu: 'kredi', kredi_id: k.id })); } catch { /* yut */ }
    onSekme?.('para_girisi');
  };
  // 📋 TAKSİT PLANI (adım 166): taksitleri her ay aynı olmayan kredi (ödemesiz dönem faizi + yuvarlama kalanı) — 7 alan,
  // satırları sunucu üretir. Önizleme de kayıt da AYNI uçtan (iki hesap olmasın).
  const planGovdesi = () => ({
    ilk_vade: form.ilk_vade, adet: Number(form.adet) || 0, tutar: sayiTR(form.tutar),
    ilk_adet: form.ilk_farkli ? Number(form.ilk_adet) || 0 : null,
    ilk_tutar: form.ilk_farkli ? sayiTR(form.ilk_tutar) : null,
    son_tutar: form.son_farkli ? sayiTR(form.son_tutar) : null,
  });
  const onizle = async () => {
    try {
      setOnizleme(null);
      const r = await api('/evvel-yeni/kredi/plan/onizleme', { method: 'POST', body: planGovdesi() });
      setOnizleme(r);
    } catch (e) { onToast?.(e?.message || 'Plan hesaplanamadı'); }
  };
  const kaydet = async () => {
    try {
      let govde;
      if (form.planli) {
        const p = planGovdesi();
        // L6: boş kutu sayiTR ile 0 dönüyordu → sunucudan "0 olamaz" diyordu; sahip hiçbir şey yazmamışken şaşırıyordu
        const bos = (x) => String(x ?? '').trim() === '';
        if (!p.ilk_vade) { onToast?.('İlk taksit tarihini seç'); return; }
        if (bos(form.tutar) || Number.isNaN(p.tutar)) { onToast?.('Taksit tutarını yaz (ör. 207.602,55)'); return; }
        if (!p.adet) { onToast?.('Toplam taksit sayısını yaz'); return; }
        if (form.ilk_farkli && (bos(form.ilk_adet) || bos(form.ilk_tutar) || Number.isNaN(p.ilk_tutar))) { onToast?.('İlk taksitlerin kaç tane olduğunu ve tutarını yaz'); return; }
        if (form.son_farkli && (bos(form.son_tutar) || Number.isNaN(p.son_tutar))) { onToast?.('Son taksit tutarını yaz'); return; }
        govde = { ad: form.ad, tur: form.tur, aktif: form.aktif, plan: p };
      } else {
        const tk = sayiTR(form.aylik_taksit);
        if (Number.isNaN(tk)) { onToast?.('Taksiti sayı olarak yaz (ör. 12.500,00)'); return; }
        govde = { ad: form.ad, tur: form.tur, aktif: form.aktif, gecerli_ay: form.id ? form.gecerli_ay || null : undefined, aylik_taksit: tk, ilk_ay: form.ilk_ay,
          odeme_gunu: Number(form.odeme_gunu) || 0, taksit_sayisi: form.taksit_sayisi ? Number(form.taksit_sayisi) : null };
      }
      const r = await api(form.id ? `/evvel-yeni/kredi/${form.id}` : '/evvel-yeni/kredi', { method: 'POST', body: form.id ? govde : { ...govde, istek_id: form.istek_id } });
      onToast?.(r.mesaj); setForm(null); setOnizleme(null); yukle();
    } catch (e) { onToast?.(e?.message || 'Kaydedilemedi'); }
  };

  const satirlar = (v?.krediler || []).map((k) => ({
    id: k.id, baslik: k.ad, k,
    // planlı kredide TEK "₺/ay" yazılmaz (Codex) — tutarlar sırayla: "148.750 → 207.602,55 → 207.602,16 ₺"
    // L6: planlı kredide ödeme günü YAZILMAZ (kısa aylarda vade 28/30'a çekilir, "31'i" yanlış özetler); ay ham ISO değil Türkçe
    alt: k.plan_bozuk ? '⚠ taksit planı bulunamadı — aşağıdan planı yeniden yaz'
      : k.plan_var ? `${(k.plan_ozet || []).map((g) => fmt(g.tutar)).join(' → ')} ₺ · ${k.plan_adet || (k.plan_ozet || []).reduce((t, g) => t + g.adet, 0)} taksit · son ${ayYaz(k.son_ay)}`
        : `${fmt(k.taksit)} ₺/ay · ${k.odeme_gunu}'i${k.son_ay ? ` · son ${ayYaz(k.son_ay)}` : ''}`,
    aylar: k.aylar.map((a) => ({ ...a, ust: a.odenen > 0 ? fmt(a.odenen) : a.durum === 'once' ? '·' : fmt(a.beklenen), alt: a.iki_yerde ? '⚠ iki sistemde' : (a.durum === 'kismi' || (a.odenen > 0 && a.kalan > 0)) ? `kalan ${fmt(a.kalan)}` : null })),
    sag: fmt(k.yil_odenen), sagAlt: `/ ${fmt(k.yil_beklenen)}`,
  }));
  return (
    <div className="pi" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <style>{PI_CSS}</style>
      <div style={{ display: 'flex', alignItems: 'flex-end', gap: 10, flexWrap: 'wrap' }}>
        <div><div className="pi-eyebrow">Evvel Yeni · Krediler</div><h1 style={{ fontSize: 30 }}>Kredi takvimi</h1></div>
        <Dugme kucuk ana onClick={() => setForm({ ad: '', tur: 'Kredi', aylik_taksit: '', odeme_gunu: '', ilk_ay: ayBugun(), taksit_sayisi: '', aktif: true, istek_id: `k-${Date.now()}-${Math.random().toString(36).slice(2, 10)}` })}>+ Kredi ekle</Dugme>
        <YilSecici yil={yil} setYil={setYil} />
      </div>
      <Lejant />
      {hata && <div style={{ color: R.kirmizi }}>{hata}</div>}
      {!v && !hata && <div style={{ color: R.not }}>Takvim hazırlanıyor…</div>}
      {v && v.krediler.length === 0 && <div style={{ color: R.not }}>Tanımlı kredi yok. "+ Kredi ekle" ile ekle.</div>}
      {v && v.krediler.length > 0 && <>
        <AyIzgara satirlar={satirlar} onHucre={(s, a, i) => setSec({ k: s.k, a, i })} />
        <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', fontSize: 12.5, color: R.metin2 }}>
          {v.ay_toplam.map((t, i) => <span key={t.ay}>{AY_UZUN[i].slice(0, 3)}: <b style={num}>{fmt(t.beklenen)}</b></span>)}
        </div>
        <div style={{ fontSize: 12, color: R.not }}>Bir aya tıkla: taksiti öde ya da krediyi düzelt. {v.baslangic} öncesi aylar "·" (Evvel Yeni öncesi, kayıt yok).</div>
      </>}
      {/* B67: krediye bağlanmamış taksit ödemesi takvimde görünmez — kaybolmasın, tek yol Ödeme defteri › Düzelt */}
      {v && v.bagsiz?.length > 0 && <div style={{ fontSize: 13, color: R.amber }}>⚠ Krediye bağlanmamış {v.bagsiz.length} taksit ödemesi var ({v.bagsiz.map((b) => `${tKisa(b.tarih)} · ${fmt(b.toplam)} ₺`).join(', ')}) — takvimde görünmez. <a href={`/evvel-yeni/odeme_defteri?gun=${v.bagsiz[0].tarih}`} onClick={(e) => { e.preventDefault(); sayfayaGit('odeme_defteri', `?gun=${v.bagsiz[0].tarih}`); }} style={{ color: 'inherit', fontWeight: 700 }}>Ödeme defteri ›</a> Düzelt ile krediyi seç.</div>}
      {/* L6: planı bulunamayan kredinin takvimde tıklanacak hücresi yok (bütün aylar "yok") — tek çıkış yolu burada */}
      {v && (v.krediler || []).some((k) => k.plan_bozuk) && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 13, color: R.kirmizi }}>
          {v.krediler.filter((k) => k.plan_bozuk).map((k) => (
            <div key={k.id}>⚠ <b>{k.ad}</b> — taksit planı bulunamadı, taksitler takvimde görünmüyor (borç yok sayılmadı).{' '}
              <Dugme kucuk onClick={() => planYenidenYaz(k)}>Planı yeniden yaz</Dugme></div>
          ))}
        </div>
      )}
      {/* F3.9 D-1 (sim 26 Eki · Opus + Fable + Codex A): Kasam › Dış giriş "Borç alındı / Kredi çekildi" — geri ödenecek para unutulmasın.
          Kaynak Kasa'nın dış giriş kaydı (tek gerçek); geri ödeme Ödeme › Kredi / borç taksiti › "Ne ödeniyor" ile bu borca bağlanır. */}
      {v && (v.alinan_borclar || []).length > 0 && (() => {
        const acik = v.alinan_borclar.filter((b) => !b.kapandi);
        const kapanan = v.alinan_borclar.length - acik.length;
        return (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <b style={{ fontSize: 15 }}>Alınan borçlar (kişi) · kredi çekişleri</b>
            <table className="pi-tablo" style={{ fontSize: 13 }}>
              <thead><tr><th style={{ textAlign: 'left' }}>Gün</th><th style={{ textAlign: 'left' }}>Kimden</th><th style={{ textAlign: 'left' }}>Nereye girdi</th><th>Alınan</th><th>Geri ödenen</th><th>Kalan</th></tr></thead>
              <tbody>{acik.map((b) => (
                <tr key={b.id}>
                  <td style={{ textAlign: 'left' }}>{tKisa(b.tarih)}</td>
                  <td style={{ textAlign: 'left' }}>{b.alt === 'kredi' ? '🏦 Kredi çekildi' : '🤝'} {b.kimden || '—'}{notKisa(b) ? <span style={{ color: R.not }}> · {notKisa(b)}</span> : null}</td>
                  <td style={{ textAlign: 'left' }}>{b.cep_ad || '—'}</td>
                  <td style={num}>{fmt(b.tutar)}</td>
                  <td style={num}>{b.alt === 'kredi' ? '—' : fmt(b.geri_odenen)}</td>
                  {/* adım 166 (Codex): kredi kullanımı zaten bir krediye bağlıysa "+ Kredi ekle" demek MÜKERRER kredi üretir.
                      L6: bağ YOKSA da (1 Kasım öncesi kayıtlar, kapanmış kredi) "ekle" EMRİ verilmez — kredi zaten tanımlı olabilir. */}
                  <td style={{ ...num, fontWeight: 700, color: b.alt === 'kredi' ? R.not : R.kirmizi }}>{b.alt !== 'kredi' ? `${fmt(b.kalan)} ₺`
                    : (v.krediler || []).some((k) => k.id === b.bag?.id) ? `taksit planı: ${(v.krediler.find((k) => k.id === b.bag?.id) || {}).ad}`
                      : 'taksitleri yukarıdaki takvimde · yoksa + Kredi ekle'}</td>
                </tr>))}</tbody>
            </table>
            <div style={{ fontSize: 12, color: R.not }}>Geri ödeme: Ödeme › Kredi / borç taksiti › "Ne ödeniyor" → bu borç. Kredi çekildiyse taksitleri yukarıdaki takvimde izlemek için + Kredi ekle.{kapanan ? ` · ${kapanan} borç tamamen ödendi` : ''}</div>
          </div>
        );
      })()}
      {sec && (
        <Pencere baslik={`🏦 ${sec.k.ad} · ${AY_UZUN[sec.i]} ${v.yil}`} onKapat={() => setSec(null)}>
          <div>Taksit <b style={num}>{tutarYaz(sec.a.beklenen)}</b> ₺ · ödenen <b style={num}>{fmt(sec.a.odenen)}</b> ₺ · kalan <b style={num}>{fmt(sec.a.kalan)}</b> ₺</div>
          <div style={{ color: R.not, fontSize: 13 }}>Ödeme günü {tKisa(sec.a.vade)} · {DURUM[sec.a.durum]?.ad}</div>
          {sec.a.iki_yerde && <div style={{ color: R.amber, fontSize: 13 }}>⚠ Bu taksit hem eski sistemde hem Evvel Yeni'de ödenmiş görünüyor — biri mükerrer olabilir (toplanmadı).</div>}
          <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-start', flexWrap: 'wrap' }}>
            {sec.a.kalan > 0 && sec.a.durum !== 'once' && <Dugme kucuk ana onClick={() => ode(sec.k, sec.a)}>Bu taksiti öde →</Dugme>}
            <Dugme kucuk onClick={() => kullanimGeldi(sec.k)}>Kredi kullanımı geldi →</Dugme>
            <Dugme kucuk onClick={() => { setForm({ id: sec.k.id, ad: sec.k.ad, tur: sec.k.tur, aylik_taksit: sec.k.taksit == null ? '' : fmt(sec.k.taksit), odeme_gunu: String(sec.k.odeme_gunu), ilk_ay: sec.k.ilk_ay, taksit_sayisi: sec.k.son_ay ? String(monthsBetween(sec.k.ilk_ay, sec.k.son_ay)) : '', aktif: true, gecerli_ay: ayBugun(), eski_taksit: sec.k.taksit, planli_kayit: !!sec.k.plan_var, plan_adet: sec.k.plan_adet }); setSec(null); setOnizleme(null); }}>Krediyi düzelt</Dugme>
          </div>
        </Pencere>
      )}
      {form && (
        <Pencere baslik={form.id ? 'Krediyi düzelt' : 'Yeni kredi'} onKapat={() => { setForm(null); setOnizleme(null); }}>
          <Alan k="ad" a="Adı (banka · hesap no)" form={form} setForm={setForm} />
          {!form.id && <label style={{ fontSize: 13 }}><input type="checkbox" checked={!!form.planli}
            onChange={(e) => { setForm((f) => ({ ...f, planli: e.target.checked })); setOnizleme(null); }} /> Taksitler her ay aynı değil (banka ödeme planı var)</label>}
          {!form.planli && !form.planli_kayit && [['aylik_taksit', 'Aylık taksit (₺)'], ['odeme_gunu', 'Ödeme günü (1–31)'], ['ilk_ay', 'İlk taksit ayı (YYYY-AA)'], ['taksit_sayisi', 'Taksit sayısı (bilmiyorsan boş)']].map(([k, a]) => (
            <Alan key={k} k={k} a={a} form={form} setForm={setForm} />
          ))}
          {form.id && !form.planli && !form.planli_kayit && sayiTR(form.aylik_taksit) !== form.eski_taksit &&
            <Alan k="gecerli_ay" a="Yeni taksit hangi aydan geçerli (öncesi eski tutarla kalır)" form={form} setForm={setForm} />}
          {form.planli && <>
            <Alan k="ilk_vade" a="İlk taksitin tarihi" form={form} setForm={setForm} temizle={() => setOnizleme(null)} />
            <Alan k="adet" a="Toplam taksit sayısı" form={form} setForm={setForm} temizle={() => setOnizleme(null)} />
            <Alan k="tutar" a="Taksit tutarı (₺)" form={form} setForm={setForm} temizle={() => setOnizleme(null)} />
            <label style={{ fontSize: 13 }}><input type="checkbox" checked={!!form.ilk_farkli}
              onChange={(e) => { setForm((f) => ({ ...f, ilk_farkli: e.target.checked })); setOnizleme(null); }} /> İlk taksitler farklı (anapara ödemesiz dönem)</label>
            {form.ilk_farkli && <>
              <Alan k="ilk_adet" a="İlk kaç taksit?" form={form} setForm={setForm} temizle={() => setOnizleme(null)} />
              <Alan k="ilk_tutar" a="Bu taksitlerin tutarı (₺)" form={form} setForm={setForm} temizle={() => setOnizleme(null)} />
            </>}
            <label style={{ fontSize: 13 }}><input type="checkbox" checked={!!form.son_farkli}
              onChange={(e) => { setForm((f) => ({ ...f, son_farkli: e.target.checked })); setOnizleme(null); }} /> Son taksit farklı (kuruş kalanı)</label>
            {form.son_farkli && <Alan k="son_tutar" a="Son taksit tutarı (₺)" form={form} setForm={setForm} temizle={() => setOnizleme(null)} />}
            <div><Dugme kucuk onClick={onizle}>Planı göster</Dugme></div>
            {onizleme && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 13 }}>
                {onizleme.gruplar.map((g, i) => (
                  <div key={i}>{g.adet} taksit × <b style={num}>{fmt(g.tutar)}</b> ₺ · {gunYil(g.ilk)}{g.adet > 1 ? ` – ${gunYil(g.son)}` : ''}</div>
                ))}
                <div>Toplam geri ödeme <b style={num}>{fmt(onizleme.toplam)}</b> ₺ · {onizleme.adet} taksit · son taksit {gunYil(onizleme.son_vade)}</div>
                <div style={{ color: R.not, fontSize: 12 }}>Kaydetmek para hareketi yazmaz — çekilen para Gelir › Para girişi › "Kredi kullanımı"ndan girilir.</div>
              </div>
            )}
          </>}
          {/* L6: "yeniden yazılması gerekir" diyordu ama yazacak düğme yoktu — çıkmaz sokaktı */}
          {form.id && form.planli_kayit && !form.planli && <div style={{ fontSize: 13, color: R.not, display: 'flex', flexDirection: 'column', gap: 6 }}>
            <span>Taksit tutarları {form.plan_adet ? `${form.plan_adet} satırlık ` : ''}banka planından okunuyor — burada tek tek değiştirilmez.</span>
            <div><Dugme kucuk onClick={() => { setForm((f) => ({ ...f, planli: true, ilk_vade: '', adet: '', tutar: '', ilk_farkli: false, son_farkli: false })); setOnizleme(null); }}>Planı yeniden yaz</Dugme></div>
            <span style={{ fontSize: 12 }}>Bu krediye ödeme girilmişse plan değiştirilemez — geçmiş ayların beklenen tutarı kayar.</span>
          </div>}
          {form.id && <label style={{ fontSize: 13 }}><input type="checkbox" checked={!form.aktif} onChange={(e) => setForm((f) => ({ ...f, aktif: !e.target.checked }))} /> Kredi bitti / kapandı (takvimden kalksın)</label>}
          <div><Dugme ana onClick={kaydet}>Kaydet</Dugme></div>
        </Pencere>
      )}
    </div>
  );
}

// "2030-11" ham ISO sahibe bir şey söylemez — "Kasım 2030" (L6 ekran bulgusu: aynı ekranda iki tarih dili vardı)
function ayYaz(ay) {
  if (!ay) return '—';
  return `${AY_UZUN[Number(ay.slice(5, 7)) - 1]} ${ay.slice(0, 4)}`;
}

// Kredi kullanımında not = "<kredi adı> · kredi kullanımı" — kimden zaten o ad, aynı ad iki kez yazılmaz (sim 13 Ara ekran bulgusu)
function notKisa(b) {
  const n = b.not || '';
  return b.kimden && n.startsWith(`${b.kimden} · `) ? n.slice(b.kimden.length + 3) : n;
}

// Plan önizlemesinde YIL şart: 48 taksit 4 yıla yayılıyor, "12 Kas" hangi yıl belli olmaz (sim 13 Ara ekran bulgusu)
function gunYil(iso) {
  return iso ? `${iso.slice(8, 10)}.${iso.slice(5, 7)}.${iso.slice(0, 4)}` : '—';
}

function Alan({ k, a, form, setForm, temizle }) {
  const sayi = ['aylik_taksit', 'odeme_gunu', 'taksit_sayisi', 'adet', 'tutar', 'ilk_adet', 'ilk_tutar', 'son_tutar'].includes(k);
  return (
    <label style={{ display: 'grid', gap: 4, fontSize: 13 }}>{a}
      <input style={alan} type={k === 'ilk_ay' || k === 'gecerli_ay' ? 'month' : k === 'ilk_vade' ? 'date' : 'text'} inputMode={sayi ? 'decimal' : undefined}
        value={form[k] ?? ''} onChange={(e) => { setForm((f) => ({ ...f, [k]: e.target.value })); temizle?.(); }} /></label>
  );
}

function monthsBetween(a, b) {
  return (Number(b.slice(0, 4)) - Number(a.slice(0, 4))) * 12 + (Number(b.slice(5, 7)) - Number(a.slice(5, 7))) + 1;
}
