// ─────────────────────────────────────────────────────────────────────────────
// ⚙️ EVVEL YENİ · TANIMLAR — şube · personel · banka · kart · toptancı ekle / düzelt
//
// Sahip (2026-10-16): "Eski sistem tamamen kaldırılacak; ekleme buraya yazılsın." · "Personel
// eklerken maaş/yemek bilgisi de girilsin." Hiçbir şey SİLİNMEZ — pasif yapılır.
// ─────────────────────────────────────────────────────────────────────────────
import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../../utils/api';
import { sayiTR } from '../../utils/trSayi';
import { ayAdi, tarihNokta } from '../../utils/trTarih';
import { ALAN, Cip, Dugme, fmt, kart, num, PI_CSS, R, sor, soruOnay, soruTarih } from './KasaModulu';

export const TANIM_SAYFALAR = [
  { id: 'tanim_sube', ad: 'Şubeler', alt: 'Ekle · komisyon oranı' },
  { id: 'tanim_personel', ad: 'Personel', alt: 'Ekle · maaş · yemek' },
  { id: 'tanim_banka', ad: 'Bankalar', alt: 'Hesap ekle' },
  { id: 'tanim_kart', ad: 'Kartlar', alt: 'Kart ekle · açılış borcu' },
  { id: 'tanim_toptanci', ad: 'Toptancılar', alt: 'Ekle · açılış bakiyesi' },
];

const alan = { ...ALAN, width: '100%', padding: '9px 11px', fontSize: 14.5, minWidth: 0 };   // temel stil KasaModulu ALAN (T4-15)
const sayi = (x) => sayiTR(x, null);   // tek kaynak utils/trSayi

// Her tanımın alanları — tek bileşen hepsini çizer
const YAPI = {
  tanim_sube: {
    tur: 'sube', liste: 'subeler', baslik: 'Şubeler', tekil: 'şube',
    not: 'Şube eklenince Kasa\'da "dükkân nakdi" ve "bankası" cepleri kendiliğinden açılır.',
    alanlar: [{ k: 'ad', ad: 'Şube adı', zorunlu: true }, { k: 'pos_oran', ad: 'POS komisyonu %', sayi: true }, { k: 'online_oran', ad: 'Online komisyonu %', sayi: true },
      { k: 'pos_cihaz_ucreti', ad: 'POS cihaz ücreti (aylık ₺, banka keser — her ay otomatik gider)', sayi: true },   // sahip 2 Kas
      { k: 'kira', ad: 'Aylık kira ₺', sayi: true }, { k: 'kira_ay', ad: 'Kira hangi aydan geçerli', tip: 'month' },
      { k: 'kira_odeme_gunu', ad: 'Kira ödeme günü (1–31)', sayi: true }, { k: 'kira_artis_ayi', ad: 'Kira artış ayı (1–12, ör. 6 = Haziran)', sayi: true },
      { k: 'kira_yok', ad: 'Kira yok — mülk bizim', secim: 'evet_hayir' },
      // B36: telefon yoklamasının konum kontrolü — Google Haritalar'da şubeye sağ tık → üstteki sayıları kopyala
      { k: 'konum', ad: 'Konum (Google Haritalar: enlem, boylam)' }, { k: 'yaricap_m', ad: 'Konum yarıçapı (metre, ör. 150)', sayi: true }],
    kolon: (x) => [x.ad, `POS %${fmt(x.pos_oran)} · online %${fmt(x.online_oran)}${x.pos_cihaz_ucreti ? ` · cihaz ${fmt(x.pos_cihaz_ucreti)} ₺/ay` : ''}`,
      x.kira_yok ? 'mülk bizim — kira yok' : x.kira != null ? `kira ${fmt(x.kira)} ₺${x.kira_odeme_gunu ? ` · her ayın ${x.kira_odeme_gunu}'i` : ''}${x.kira_artis_ayi ? ` · artış ${['Ocak','Şubat','Mart','Nisan','Mayıs','Haziran','Temmuz','Ağustos','Eylül','Ekim','Kasım','Aralık'][x.kira_artis_ayi - 1]}` : ''}` : 'kira tanımsız', x.konum ? `📍 ${x.yaricap_m || 150} m` : '📍 konum yok'],
  },
  tanim_personel: {
    tur: 'personel', liste: 'personel', baslik: 'Personel', tekil: 'personel',
    not: 'Maaş ve yemek ücreti Ödeme formunda kendiliğinden kullanılır. Değişiklik "hangi aydan itibaren" geçerli olur — eski aylar bozulmaz.',
    alanlar: [{ k: 'ad', ad: 'Ad soyad', zorunlu: true }, { k: 'sube_id', ad: 'Şube', secim: 'sube' }, { k: 'gorev', ad: 'Görev' },
      { k: 'calisma_turu', ad: 'Çalışma türü', secim: 'calisma' }, { k: 'giris', ad: 'İşe giriş', tip: 'date', zorunluYeni: true, yeniDeger: 'bugun' }, { k: 'cikis', ad: 'Ayrılış (varsa)', tip: 'date' },
      { k: 'maas', ad: 'Aylık maaş ₺ (tam zamanlı)', sayi: true, zorunluYeni: true }, { k: 'saatlik', ad: 'Saatlik ücret ₺ (yarı zamanlı)', sayi: true },
      { k: 'yemek', ad: 'Aylık yemek ₺', sayi: true }, { k: 'yol', ad: 'Aylık yol ₺', sayi: true },
      { k: 'ucret_ay', ad: 'Ücret / çalışma türü hangi aydan itibaren', tip: 'month', duzeltmede: true },
      // B7: müdür AYRI işaret değil — görev "MÜDÜR" yazılınca maaş her durumda tam (Maaş + Yoklama aynı kuralı okur)
      { k: 'erken_acilis', ad: 'Erken açılış izni (07:00 öncesi)', secim: 'erken' },
      // Panel PIN'i: sık işlemlerde (ürün aç, fire, ara teslim…) ad + PIN. Boş bırakılırsa değişmez; PIN ekrana asla geri gelmez.
      { k: 'pin', ad: 'Panel PIN (4 hane) — değiştirmek için yaz', adYeni: 'Panel PIN (4 hane)', tip: 'password' },
      { k: 'yetki_geri_alma', ad: 'Hatalı teslimi geri alabilir (yetki)', secim: 'evet_yetki' }],
    kolon: (x) => [x.ad, <>{`${x.sube_ad}${x.gorev ? ` · ${x.gorev}` : ''} · ${x.calisma_turu === 'yari' ? 'yarı zamanlı' : 'tam zamanlı'}${x.cikis ? ` · ayrıldı ${tarihNokta(x.cikis)}` : ''}${x.erken_acilis ? ' · erken açılış izni' : ''}${x.pin_var ? '' : ' · PIN yok'}${x.yetki_geri_alma ? ' · geri alma yetkisi' : ''}`}</>,
      x.calisma_turu === 'yari' ? `saatlik ${fmt(x.saatlik)}${x.saatlik_otomatik ? ' (otomatik: asgari ÷ 285)' : ''} · yemek ${fmt(x.yemek)}` : `maaş ${fmt(x.maas)} · yemek ${fmt(x.yemek)}${x.yol ? ` · yol ${fmt(x.yol)}` : ''}`, x.ucret_eski ? <Cip tur="sari">ücret eski sistemden — kontrol et</Cip> : null],
  },
  tanim_banka: {
    tur: 'banka', liste: 'bankalar', baslik: 'Bankalar', tekil: 'banka hesabı',
    not: 'Şubelerin bankası şube eklenince kendiliğinden açılır. Buradan patron hesapları ya da ek hesaplar eklenir. "Geçiş hesabı" = Fethi hesabı gibi para toplanıp dağıtılan hesap.',
    alanlar: [{ k: 'ad', ad: 'Hesap adı (ör. Ziraat Onur)', zorunlu: true }, { k: 'tur', ad: 'Türü', secim: 'banka_tur', yalnizYeni: true }, { k: 'sube_id', ad: 'Şubenin mi? (boş = patron)', secim: 'sube', yalnizYeni: true }],
    kolon: (x) => [x.ad, x.tur === 'hesap' ? 'geçiş hesabı' : x.sube_ad ? `${x.sube_ad} şubesi` : 'patron / ortak'],
  },
  tanim_kart: {
    tur: 'kart', liste: 'kartlar', baslik: 'Kartlar', tekil: 'kart',
    not: 'Kartın bankadaki kullanılabilir limiti Kartlar bölümünden teyit edilir. Aynı limiti paylaşan kartlara aynı "ortak limit" adını yaz.',
    alanlar: [{ k: 'ad', ad: 'Kart adı (ör. Garanti Onur 3018)', zorunlu: true }, { k: 'banka', ad: 'Banka' }, { k: 'kimin', ad: 'Kimin kartı' },
      { k: 'limit_tutar', ad: 'Kart limiti ₺', sayi: true }, { k: 'kesim_gunu', ad: 'Hesap kesim günü (1–31)', sayi: true }, { k: 'son_odeme_gunu', ad: 'Son ödeme günü (1–31)', sayi: true },
      { k: 'limit_grup', ad: 'Ortak limit adı (varsa)', bosGonder: true }],   // boşaltılınca '' gider = gruptan çıkar (KB-6, Fable L6)
    kolon: (x) => [x.ad, [x.banka, x.kimin].filter(Boolean).join(' · ') || '—', `limit ${x.limit_tutar != null ? fmt(x.limit_tutar) : '—'} · kesim ${x.kesim_gunu || '—'} · son ödeme ${x.son_odeme_gunu || '—'}${x.limit_grup ? ` · ortak: ${x.limit_grup}` : ''}`],
  },
  tanim_toptanci: {
    tur: 'toptanci', liste: 'toptancilar', baslik: 'Toptancılar', tekil: 'toptancı',
    not: 'Açılış bakiyesi: yeni dönem başında bu toptancıya olan borç. Toptancı bakiyesi bundan başlar.',
    alanlar: [{ k: 'ad', ad: 'Toptancı adı', zorunlu: true }, { k: 'kategori', ad: 'Ne satıyor' }, { k: 'telefon', ad: 'Telefon' }, { k: 'acilis_bakiye', ad: 'Açılış borcumuz ₺', sayi: true },
      { k: 'vade_gun', ad: 'Vade (teslimden kaç gün sonra ödenir)', sayi: true }],
    kolon: (x) => [x.ad, x.kategori || '—', `açılış ${fmt(x.acilis_bakiye)} · vade ${x.vade_gun != null ? `${x.vade_gun} gün` : 'tanımsız'}`],
  },
};

export default function TanimModulu({ gorunum, onToast }) {
  const y = YAPI[gorunum] || YAPI.tanim_sube;
  const [v, setV] = useState(null);
  const [hata, setHata] = useState('');
  const [form, setForm] = useState(null);   // {id?: düzeltme, ...alanlar}
  const [mesgul, setMesgul] = useState(false);
  const [pasifGoster, setPasifGoster] = useState(false);
  const yukle = useCallback(() => api('/evvel-yeni/tanim/liste').then((r) => { setV(r); setHata(''); }).catch((e) => setHata(e?.message || 'okunamadı')), []);
  useEffect(() => { yukle(); }, [yukle]);
  useEffect(() => { setForm(null); }, [gorunum]);

  if (!v) return <div className="pi"><style>{PI_CSS}</style><div style={{ color: hata ? R.kirmizi : R.not }}>{hata || 'Tanımlar okunuyor…'}</div></div>;

  const satirlar = (v[y.liste] || []).filter((x) => pasifGoster || x.aktif !== false);
  const pasifSay = (v[y.liste] || []).filter((x) => x.aktif === false).length;
  const yeni = form && !form.id;
  const secimler = {
    sube: [{ id: '', ad: y.tur === 'banka' ? '— patron / ortak —' : 'Ortak (şubesiz)' }, ...v.subeler.filter((s) => s.aktif).map((s) => ({ id: s.id, ad: s.ad }))],
    banka_tur: [{ id: 'banka', ad: 'Banka hesabı' }, { id: 'hesap', ad: 'Geçiş hesabı (para toplanıp dağıtılan)' }],
    evet_hayir: [{ id: '', ad: '— değiştirme —' }, { id: '0', ad: 'Hayır (kira ödeniyor)' }, { id: '1', ad: 'Evet — mülk bizim' }],
    calisma: [{ id: 'tam', ad: 'Tam zamanlı (aylık maaş)' }, { id: 'yari', ad: 'Yarı zamanlı (saatlik)' }],
    erken: [{ id: '', ad: '— değiştirme —' }, { id: '0', ad: 'Yok (07:00\'dan önce açamaz)' }, { id: '1', ad: 'Var — 07:00 öncesi açabilir' }],
    evet_yetki: [{ id: '', ad: '— değiştirme —' }, { id: '0', ad: 'Yok' }, { id: '1', ad: 'Var' }],
  };

  const kaydet = async (ek = {}) => {
    setMesgul(true); setHata('');
    try {
      const body = { ...ek };
      for (const a of y.alanlar) {
        if (!(a.k in form) || (a.yalnizYeni && !yeni)) continue;
        if (a.sayi) { const n = sayi(form[a.k]); if (Number.isNaN(n)) throw new Error(`${a.ad}: sayı yaz`); if (n != null) body[a.k] = n; }
        else if (a.secim === 'sube') body[a.k] = form[a.k] || (yeni ? null : 'ortak');
        else if (a.secim === 'evet_hayir' || a.secim === 'erken' || a.secim === 'evet_yetki') body[a.k] = form[a.k] === '1' ? true : form[a.k] === '0' ? false : null;
        else if (a.bosGonder) body[a.k] = form[a.k] ?? '';
        else body[a.k] = form[a.k] || null;
      }
      if (y.tur === 'personel' && !yeni && !form.cikis && (v.personel.find((p) => p.id === form.id) || {}).cikis) {
        if (!(await soruOnay('Ayrılış günü silinsin mi?\nKişi hiç ayrılmamış sayılır, maaşı aradaki günler için de hesaplanır.', 'Sil'))) { setMesgul(false); return; }
        body.cikis_sil = true;
      }
      const r = await api(`/evvel-yeni/tanim/${y.tur}${form.id ? `/${encodeURIComponent(form.id)}` : ''}`, { method: 'POST', body });
      onToast?.(r.mesaj); setForm(null); yukle();
    } catch (e) { setHata(e?.message || 'Kaydedilemedi'); } finally { setMesgul(false); }
  };
  const aktiflik = async (x) => {
    const soru = y.tur === 'kart' ? `"${x.ad}" kartı silinsin mi?\nListelerden ve Kartlar ekranından kalkar; geçmiş ödemelerde adı kalır.` : `"${x.ad}" pasif yapılsın mı?\nSilinmez; listelerde çıkmaz, geçmiş kayıtlarda adı kalır.${['banka', 'toptanci'].includes(y.tur) ? '\nParası / borcu sıfır değilse pasif yapılamaz.' : ''}`;
    const govde = { aktif: !x.aktif };
    if (y.tur === 'personel' && x.aktif && !x.cikis) {
      govde.cikis = await soruTarih(`${x.ad} — son çalıştığı gün?\nPasife alınır, maaşı o güne kadar hesaplanır.`, bugunIso(), 'Pasif yap');
      if (!govde.cikis) return;
    } else if (y.tur === 'personel' && !x.aktif && x.cikis) {
      const secim = await sor({ soru: `${x.ad} ${tarihNokta(x.cikis)} günü ayrılmış görünüyor.`, secenekler: [{ deger: 'yanlis', ad: 'Ayrılış yanlış girilmiş, sil' }, { deger: 'dondu', ad: 'İşe geri döndü' }] });
      if (!secim) return;
      if (secim === 'dondu') {   // eski dönemi ve maaşları bozulmasın: yeni işe giriş = yeni kayıt
        setForm({ ad: x.ad, sube_id: x.sube_id || '', gorev: x.gorev || '', calisma_turu: x.calisma_turu, giris: bugunIso(), maas: String(x.maas ?? ''), yemek: String(x.yemek ?? ''), yol: String(x.yol ?? '') });
        onToast?.('Yeni işe girişi için bilgileri kontrol edip kaydet — eski dönemi olduğu gibi kalır');
        return;
      }
      govde.cikis_sil = true;
    } else if (x.aktif && !(await soruOnay(soru))) return;
    try { const r = await api(`/evvel-yeni/tanim/${y.tur}/${encodeURIComponent(x.id)}`, { method: 'POST', body: govde }); onToast?.(x.aktif ? (y.tur === 'kart' ? 'Kart silindi' : 'Pasif yapıldı') : 'Yeniden aktif'); yukle(); void r; }
    catch (e) { onToast?.(e?.message || 'Olmadı'); }
  };
  const duzeltAc = (x) => {
    const f = { id: x.id };
    for (const a of y.alanlar) if (!a.yalnizYeni) f[a.k] = a.k === 'ucret_ay' ? v.ay : a.sayi && typeof x[a.k] === 'number' ? String(x[a.k]).replace('.', ',') : String(x[a.k] ?? '');   // 2.875 oranı '2.875' yazılınca 2875 okunuyordu
    setForm(f);
  };

  return (
    <div className="pi" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <style>{PI_CSS}</style>
      <div style={{ display: 'flex', alignItems: 'flex-end', gap: 12, flexWrap: 'wrap' }}>
        <div><div className="pi-eyebrow">Evvel Yeni · Tanımlar</div><h1 style={{ fontSize: 30 }}>{y.baslik}</h1></div>
        <div style={{ marginLeft: 'auto', display: 'flex', gap: 8 }}>
          {pasifSay > 0 && <Dugme kucuk onClick={() => setPasifGoster((p) => !p)}>{pasifGoster ? 'Pasifleri gizle' : `Pasifler (${pasifSay})`}</Dugme>}
          {!yeni && <Dugme onClick={() => setForm(Object.fromEntries(y.alanlar.filter((a) => a.yeniDeger === 'bugun').map((a) => [a.k, new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10)])))}>+ {y.tekil[0].toUpperCase() + y.tekil.slice(1)} ekle</Dugme>}
        </div>
      </div>
      <div style={{ fontSize: 13, color: R.not }}>{y.not}</div>

      {y.tur === 'personel' && (v.saatlik_taban || []).length > 0 && <SaatlikTaban v={v} onToast={onToast} yukle={yukle} />}

      {form && (
        <div style={{ ...kart, padding: 16, display: 'flex', flexDirection: 'column', gap: 12, borderLeft: '5px solid var(--pi-accent)' }}>
          <b>{yeni ? `Yeni ${y.tekil}` : `Düzelt · ${(v[y.liste].find((x) => x.id === form.id) || {}).ad}`}</b>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 10 }}>
            {y.alanlar.filter((a) => !(a.yalnizYeni && !yeni) && !(a.duzeltmede && yeni)).map((a) => (
              <label key={a.k} style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 13, fontWeight: 600, color: R.metin2 }}>
                {(yeni && a.adYeni) || a.ad}{(a.zorunlu || (a.zorunluYeni && yeni && !(a.k === 'maas' && form.calisma_turu === 'yari')) ) && ' *'}{a.k === 'saatlik' && form.calisma_turu === 'yari' && <span style={{ fontWeight: 400, fontSize: 12 }}> — Kasım'dan otomatik (asgari ÷ 285), boş bırakılabilir</span>}
                {a.secim ? (
                  <select style={alan} value={form[a.k] ?? (a.secim === 'banka_tur' ? '' : '')} onChange={(e) => setForm((f) => ({ ...f, [a.k]: e.target.value }))}>
                    {a.secim === 'banka_tur' && <option value="">Seç…</option>}
                    {secimler[a.secim].map((o) => <option key={o.id} value={o.id}>{yeni && o.id === '' && ['erken', 'evet_yetki', 'evet_hayir'].includes(a.secim) ? (a.secim === 'evet_hayir' ? '— Hayır (varsayılan) —' : '— Yok (varsayılan) —') : o.ad}</option>)}
                  </select>
                ) : (
                  <input style={alan} type={a.tip || 'text'} inputMode={a.sayi ? 'decimal' : undefined} value={form[a.k] ?? ''}
                    onChange={(e) => setForm((f) => ({ ...f, [a.k]: e.target.value }))} />
                )}
              </label>
            ))}
          </div>
          {hata && <div style={{ color: R.kirmizi, fontWeight: 600 }}>{hata}</div>}
          <div style={{ display: 'flex', gap: 8 }}>
            <Dugme onClick={() => kaydet()} disabled={mesgul}>{mesgul ? 'Kaydediliyor…' : 'Kaydet'}</Dugme>
            <Dugme kucuk onClick={() => { setForm(null); setHata(''); }}>Vazgeç</Dugme>
          </div>
        </div>
      )}

      <div style={{ ...kart, overflow: 'hidden' }}>
        {satirlar.map((x) => (
          <div key={x.id} style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', padding: '10px 14px', borderBottom: '1px solid var(--pi-line)', opacity: x.aktif === false ? 0.5 : 1 }}>
            {y.kolon(x).map((h, i) => h == null ? null : <span key={i} style={i === 0 ? { fontWeight: 700, minWidth: 160 } : { fontSize: 13, color: R.metin2, ...(typeof h === 'string' && /\d/.test(h) ? num : {}) }}>{h}</span>)}
            {x.aktif === false && <Cip>pasif</Cip>}
            {y.tur === 'personel' && x.aktif === false && !x.cikis && <Cip tur="kirmizi">ayrılış günü yok — maaşı işliyor</Cip>}
            <span style={{ marginLeft: 'auto', display: 'flex', gap: 6 }}>
              {(x.aktif !== false || y.tur === 'sube' || y.tur === 'personel') && <Dugme kucuk onClick={() => duzeltAc(x)}>Düzelt</Dugme>}   {/* sahip 23 Kas: pasif şubenin POS cihaz ücreti 0 yapılabilsin (cihaz iade) */}
              <Dugme kucuk onClick={() => aktiflik(x)}>{x.aktif === false ? (y.tur === 'kart' ? 'Geri getir' : 'Aktif yap') : (y.tur === 'kart' ? '🗑 Sil' : 'Pasif yap')}</Dugme>
            </span>
          </div>
        ))}
        {!satirlar.length && <div style={{ padding: 16, color: R.not }}>Henüz kayıt yok.</div>}
      </div>
    </div>
  );
}

const bugunIso = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);

// 🕘 Yarı zamanlının saatliği = tam zamanlı asgari aylık ÷ 285. Asgari ücret değişince yeni tutar buraya, geçerli olduğu ayla yazılır.
function SaatlikTaban({ v, onToast, yukle }) {
  const son = v.saatlik_taban[v.saatlik_taban.length - 1];
  const [ac, setAc] = useState(false);
  const [f, setF] = useState({ ay: `${Number(v.ay.slice(0, 4)) + 1}-01`, tutar: '' });
  const [hata, setHata] = useState('');
  const kaydet = async () => {
    const n = sayi(f.tutar);
    if (!n) { setHata('Aylık tutarı yaz'); return; }
    try { const r = await api('/evvel-yeni/tanim/saatlik-taban', { method: 'POST', body: { ay: f.ay, tutar: n } }); onToast?.(r.mesaj); setAc(false); setHata(''); yukle(); }
    catch (e) { setHata(e?.message || 'Kaydedilemedi'); }
  };
  return (
    <div style={{ ...kart, padding: '10px 14px', display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', fontSize: 13.5 }}>
      <span>Yarı zamanlı saatliği: <b style={num}>{fmt(son.saatlik)} ₺</b> <span style={{ color: R.not }}>({ayAdi(son.ay)} ayından beri · asgari aylık {fmt(son.tutar)} ÷ 285)</span></span>
      {!ac && <Dugme kucuk onClick={() => setAc(true)}>Asgari ücret değişti</Dugme>}
      {ac && <>
        <label>Hangi aydan <input type="month" value={f.ay} onChange={(e) => setF((x) => ({ ...x, ay: e.target.value }))} style={{ ...alan, width: 'auto' }} /></label>
        <label>Yeni aylık ₺ <input value={f.tutar} inputMode="decimal" onChange={(e) => setF((x) => ({ ...x, tutar: e.target.value }))} style={{ ...alan, width: 120 }} /></label>
        <Dugme kucuk ana onClick={kaydet}>Kaydet</Dugme><Dugme kucuk onClick={() => { setAc(false); setHata(''); }}>Vazgeç</Dugme>
      </>}
      {hata && <span style={{ color: R.kirmizi }}>{hata}</span>}
    </div>
  );
}
