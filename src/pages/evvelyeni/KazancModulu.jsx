// ─────────────────────────────────────────────────────────────────────────────
// 📈 EVVEL YENİ · ŞUBE KAZANCI — gelir − şubenin KENDİ gideri; kim kimi taşıyor
//
// Sahip (2026-10-15): "Para şubenin ama bende duruyor." · "Şubeler sanki hiç borcu yokmuş
// gibi." · "Zarar eden şubenin yükü hangi kâr eden şubenin üstünde, bunu anlamalıyım."
// Bütün rakamlar /api/evvel-yeni/kazanc'tan; ekran yalnız dizer.
// ─────────────────────────────────────────────────────────────────────────────
import React, { useState } from 'react';
import { api } from '../../utils/api';
import { AySecici, Cekmece, Cip, Dugme, dugmeSade, etiketStil, fmt, kart, num, PI_CSS, R, sayfayaGit, tl, tUzun, useSonIstek } from './KasaModulu';
import { ayTR } from '../../utils/trTarih';

export const KAZANC_SAYFALAR = [
  { id: 'kazanc', ad: 'Şube kazancı', alt: 'Gelir − gider · kim kimi taşıyor' },
];

const ISARETLER = [['tek', 'Bir kerelik'], ['olagan', 'Her ay olur'], ['disi', 'İşletme gideri değil']];

export default function KazancModulu({ onToast }) {
  const [ay, setAy] = useState(ayTR);
  const [v, setV] = useState(null);
  const [hata, setHata] = useState(null);
  const [ck, setCk] = useState(null);
  const [mesgul, setMesgul] = useState(false);
  const yukle = useSonIstek(`/evvel-yeni/kazanc/ozet?ay=${ay}`, setV, setHata, true);   // ay değişince eski ayın rakamı ekranda kalmasın (Codex) · ortak 'son istek kazanır' (T4-09)

  if (hata && !v) return <div className="pi"><style>{PI_CSS}</style><div style={{ ...kart, padding: 16, color: R.kirmizi }}>Kazanç okunamadı: {hata} <Dugme kucuk onClick={yukle}>Tekrar dene</Dugme></div></div>;
  if (!v) return <div className="pi"><style>{PI_CSS}</style><div style={{ color: R.not }}>Kazanç hesaplanıyor…</div></div>;

  const isaretle = async (refler, ad, nitelik) => {
    setMesgul(true);
    try {
      for (const ref of refler) await api('/evvel-yeni/gider/nitelik', { method: 'POST', body: { kaynak_ref: ref, nitelik } });
      onToast?.(`${ad}: ${ISARETLER.find(([k]) => k === nitelik)[1].toLocaleLowerCase('tr')}`);
    } catch (e) { onToast?.(e.message); }
    try { const y = await api(`/evvel-yeni/kazanc/ozet?ay=${v.ay}`); setV((o) => (o && o.ay === y.ay ? y : o)); } catch { yukle(); }   // sayfa boşalmadan yenile
    setMesgul(false);
  };
  const ayAd = tUzun(v.ay_basi).split(' ')[1];
  const renk = (x) => (x >= 0 ? R.yesil : R.kirmizi);
  const yz = (p) => (p == null ? '' : ` · %${p}`);
  // sahip 2 Kas "KDV düşülmesi gerekiyor · bunu da göstermeli" (Fable L4b): büyük rakam KDV düşülmüş (≈ FAVÖK); hareketsiz ayda KDV dahile düşer
  const kdvli = !(v.katman && v.katman.net_satis > 0);
  const ana = kdvli ? v.isletme_kazanci : v.katman.favok;
  const kk = (s) => (s.kazanc_kdvsiz != null ? s.kazanc_kdvsiz : s.kazanc);
  const mj = (s) => (s.kazanc_kdvsiz != null && s.katman?.net_satis ? Math.round((s.kazanc_kdvsiz * 1000) / s.katman.net_satis) / 10 : s.marj_yuzde);
  const enBuyuk = Math.max(1, ...v.subeler.map((s) => Math.max(s.gelir, s.gider)));

  const ac = (s) => setCk({
    tip: 'ŞUBE KAZANCI', baslik: `${s.ad} · ${ayAd}`,
    alt: 'Gelir − şubenin kendi gideri − tahmini ödenecek KDV. Kredi, ev taksiti, patron şahsi dahil değil.',
    kpi: [{ etiket: 'Olağan kazanç ≈', deger: tl(s.olagan), renk: renk(s.olagan) }, { etiket: 'Bir kerelikler dahil ≈', deger: tl(kk(s)), renk: renk(kk(s)) }, ...(kk(s) !== s.kazanc ? [{ etiket: 'KDV dahil', deger: tl(s.kazanc) }] : []), { etiket: 'Gelir', deger: tl(s.gelir) }, { etiket: 'Gider', deger: tl(s.gider) },
      ...(s.tasidigi_yuk ? [{ etiket: 'Taşıdığı yük', deger: tl(s.tasidigi_yuk) }, { etiket: 'Yükten sonra', deger: tl(s.katman ? s.katman.favok : s.yuk_sonrasi), renk: renk(s.katman ? s.katman.favok : s.yuk_sonrasi) }] : [])],
    not: s.uyarilar.length ? '⚠ ' + s.uyarilar.join(' · ') : null,
    listeBaslik: 'Kalem kalem',
    satirlar: [
      ...(s.tek_gider ? [{ ad: 'Bir kerelik giderler toplamı (aşağıdaki kalemlerin içinde)', tutar: tl(s.tek_gider), detay: 'yaptırılan iş, anlık, dükkân kasası — olağan kazançtan düşülmez' }] : []),
      { ad: 'Gelir · nakit', tutar: tl(s.gelir_kirilim.nakit) }, { ad: 'Gelir · POS', tutar: tl(s.gelir_kirilim.pos) }, { ad: 'Gelir · online', tutar: tl(s.gelir_kirilim.online) },
      ...Object.entries(s.gider_kirilim).filter(([, t]) => t).map(([k, t]) => ({ ad: `Gider · ${v.turler[k] || k}${k === 'kira' && s.kira_tam_ay ? ` (ay içi: ${v.ay_ici.gecen_gun}/${v.ay_ici.ay_gun} gün · tam ay ${tl(s.kira_tam_ay)})` : ''}${k === 'sgk' && s.sgk_tahmini ? ' (TAHMİN — kayıt yok)' : ''}`, tutar: `− ${tl(t)}` })),
      ...s.tasidiklari.map((x) => ({ ad: `Taşıdığı · ${x.ad}`, tutar: `− ${tl(x.tutar)}`, detay: 'cirosu oranında payına düşen' })),
      // 📐 MARJ KATMANLARI (KDV'siz, tahmini — sahip 2 Kas · Fable + Codex): kazanç rakamını değiştirmez, yan bilgi
      ...(s.katman ? [
        { ad: '📐 Net satış (KDV hariç)', tutar: tl(s.katman.net_satis), detay: `ciro ÷ 1,10 · içindeki satış KDV'si ${tl(s.katman.satis_kdv)}` },
        { ad: `📐 Brüt marj${yz(s.katman.brut_yuzde)}`, tutar: tl(s.katman.brut), detay: 'net satış − mal (KDV hariç)' + (s.katman.kdv_varsayilan ? ` · ${s.katman.kdv_varsayilan} kalemde KDV oranı yok, %10 varsayıldı` : '') },
        { ad: `📐 Katkı payı${yz(s.katman.katki_yuzde)}`, tutar: tl(s.katman.katki), detay: 'brüt − komisyon − dükkân − anlık' },
        { ad: `📐 FAVÖK (yaklaşık)${yz(s.katman.favok_yuzde)}`, tutar: tl(s.katman.favok), detay: 'katkı − kira − personel − SGK − fatura − diğer − ortak pay (ortak pay KDV dahil)' },
        { ad: s.katman.odenecek_kdv < 0 ? '🧾 Devreden KDV (tahmini) — indirilecek KDV satıştan fazla, kazanca eklendi' : '🧾 Ödenecek KDV (tahmini) — yukarıdaki KDV düşülmüş kazançtan düşüldü', tutar: tl(Math.abs(s.katman.odenecek_kdv)), detay: 'satış KDV − mal KDV − fatura KDV · kesin rakam muhasebeciden' },
      ] : []),
    ],
  });

  return (
    <div className="pi" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <style>{PI_CSS}</style>
      <div style={{ display: 'flex', alignItems: 'flex-end', gap: 12, flexWrap: 'wrap' }}>
        <div><div className="pi-eyebrow">Evvel Yeni · Kazanç</div><h1 style={{ fontSize: 30 }}>Şube kazancı</h1></div>
        <label style={{ marginLeft: 'auto', display: 'flex', gap: 6, alignItems: 'center', fontSize: 13 }}>Ay
          <AySecici ay={ay} setAy={setAy}
            style={{ font: 'inherit', padding: '6px 9px', borderRadius: 9, border: '1px solid var(--pi-line)', background: 'var(--pi-paper)', color: 'var(--pi-ink)' }} />
        </label>
      </div>

      {v.okunamadi?.length > 0 && <div role="alert" style={{ ...kart, padding: 14, borderLeft: `5px solid ${R.kirmizi}`, color: R.kirmizi }}><b>Kazanç şu an güvenilir değil:</b> {v.okunamadi.join(', ')} okunamadı, 0 sayıldı. <Dugme kucuk onClick={yukle}>Tekrar dene</Dugme></div>}
      {v.yoklama_yok && <div style={{ fontSize: 12.5, color: R.not }}>⚠ QR yoklaması okunamadı — personel, sabit kadroyla bölündü.</div>}

      <div style={{ ...kart, padding: '16px 20px', background: 'var(--pi-accent-soft)', display: 'flex', gap: 24, flexWrap: 'wrap', alignItems: 'flex-end' }}>
        <div>
          <div style={etiketStil}>{ayAd} olağan kazanç{v.ay_bitti ? '' : ` · düne kadar${v.ay_ici ? ` (${v.ay_ici.gecen_gun}/${v.ay_ici.ay_gun} gün)` : ''}`}</div>
          <div title="Bir kerelik işler düşülmeden — işletme normalde ne kazandırıyor" style={{ ...num, fontSize: 40, fontWeight: 700, color: renk(v.olagan), lineHeight: 1.05 }}>{tl(v.olagan)}</div>
          <div style={{ fontSize: 12.5, color: R.not, marginTop: 3 }}>bir kerelik işler hariç{v.sgk_tahmin ? ' · SGK tahmini' : ''}</div>
        </div>
        <div>
          <div style={etiketStil}>Bu ayın kazancı · bir kerelikler dahil</div>
          <div title={v.katman_notu} style={{ ...num, fontSize: 28, fontWeight: 700, color: renk(ana), lineHeight: 1.05 }}>{tl(ana)}</div>
          {!kdvli && <div style={{ fontSize: 12.5, color: R.not, marginTop: 3 }}>KDV dahil <b style={num}>{fmt(v.isletme_kazanci)}</b> · ödenecek KDV ≈ <b style={num}>{fmt(v.katman.odenecek_kdv)}</b> (tahmini — kesin rakam muhasebeciden)</div>}
        </div>
        <div style={{ display: 'flex', gap: 20, flexWrap: 'wrap' }}>
          {/* F3.13 (sim 26 Eki): rakamlar tıklanmıyordu (ölü sayı) → kaynağı olan ekran (o ekran kendi ay seçicisiyle açılır) */}
          {[['Gelir', v.gelir, 'gelirler'], ['Şube giderleri', -v.sube_gideri, 'giderler'], ['Ortak giderler', -v.ortak_gider, 'giderler'], ['Bir kerelik (bunların içinde)', -v.tek_toplam, 'giderler']].map(([a, t, s]) => (
            <button key={a} type="button" onClick={() => sayfayaGit(s)} title={s === 'gelirler' ? 'Gelirlerim' : 'Giderlerim'} style={dugmeSade}>
              <div style={etiketStil}>{a} ›</div><div style={{ ...num, fontSize: 17 }}>{fmt(t)}</div>
            </button>
          ))}
        </div>
        {v.cekis_toplam > 0 && <div style={{ marginLeft: 'auto', fontSize: 12.5, color: R.not }}>Patron çekişi {fmt(v.cekis_toplam)} ₺ (kazançtan ayrı)</div>}
      </div>

      {(v.isaret_bekleyen?.length > 0 || v.kucuk_dukkan?.length > 0) && (
        <div style={{ ...kart, padding: 14, borderLeft: '5px solid var(--pi-warn)' }}>
          <b>Bu giderler her ay olur mu?</b> <span style={{ color: R.not, fontSize: 12.5 }}>seçilene kadar bir kerelik sayılır · "İşletme gideri değil" (kredi masrafı, hisse alımı gibi) kazançtan tamamen çıkar</span>
          {v.isaret_bekleyen.map((x) => (
            <div key={x.kaynak_ref} style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', padding: '8px 0', borderBottom: '1px solid var(--pi-line)', fontSize: 13.5 }}>
              <span style={{ flex: '1 1 240px' }}><b>{x.sube}</b> · {x.gun.slice(8, 10)}.{x.gun.slice(5, 7)} · {x.aciklama}</span>
              <b style={num}>{tl(x.tutar)}</b>
              <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>{ISARETLER.map(([k, ad]) => <Dugme key={k} kucuk disabled={mesgul} onClick={() => isaretle([x.kaynak_ref], x.aciklama, k)}>{ad}</Dugme>)}</span>
            </div>
          ))}
          {v.kucuk_dukkan.map((x) => (
            <div key={x.sube} style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', padding: '8px 0', borderBottom: '1px solid var(--pi-line)', fontSize: 13.5 }}>
              <span style={{ flex: '1 1 240px' }}><b>{x.sube}</b> · dükkân kasasından {x.adet} küçük gider</span>
              <b style={num}>{tl(x.toplam)}</b>
              <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>{ISARETLER.slice(0, 2).map(([k, ad]) => <Dugme key={k} kucuk disabled={mesgul} onClick={() => isaretle(x.refler, `${x.sube} küçük giderler`, k)}>{k === 'tek' ? 'Hepsi bir kerelik' : 'Hepsi her ay olur'}</Dugme>)}</span>
            </div>
          ))}
        </div>
      )}

      {v.katman && v.katman.net_satis > 0 && (   /* 📐 dünya usulü KDV'siz katmanlar — sahip 2 Kas · tahmini, açıklaması title'da */
        <div title={v.katman_notu} style={{ ...kart, padding: '10px 16px', display: 'flex', gap: 18, flexWrap: 'wrap', alignItems: 'baseline', fontSize: 13 }}>
          <b style={{ fontSize: 12, letterSpacing: '.04em', color: R.not }}>KDV'SİZ MARJ (TAHMİNİ)</b>
          {[['Net satış', v.katman.net_satis, null], ['Brüt marj', v.katman.brut, v.katman.brut_yuzde], ['Katkı payı', v.katman.katki, v.katman.katki_yuzde]]   /* FAVÖK = ana rakam (KDV düşülmüş) — iki yerde aynı rakam olmasın (Fable L4b) */.map(([a, t, p]) => (
            <span key={a}>{a} <b style={{ ...num, color: t < 0 ? R.kirmizi : undefined }}>{fmt(t)}</b>{p != null && <span style={{ color: R.not }}> %{p}</span>}</span>
          ))}
          <span style={{ marginLeft: 'auto', color: R.not }}>🧾 Ödenecek KDV ≈ <b style={num}>{fmt(v.katman.odenecek_kdv)}</b> ₺ · vergi, amortisman, kredi faizi dahil değil</span>
        </div>
      )}

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 12 }}>
        {v.subeler.map((s) => (
          <button key={s.cep} type="button" onClick={() => ac(s)} style={{
            ...kart, textAlign: 'left', cursor: 'pointer', font: 'inherit', color: R.krem, padding: '14px 16px',
            borderLeft: `5px solid ${s.olagan_sonra < 0 ? R.kirmizi : s.katman && s.katman.favok < 0 ? 'var(--pi-warn)' : R.yesil}`, display: 'flex', flexDirection: 'column', gap: 7,
          }}>
            <span style={etiketStil}>{!s.gelir && !s.gider ? 'Hareket yok' : s.olagan_sonra < 0 ? 'Normalde de zarar ediyor' : s.katman && s.katman.favok < 0 ? 'Normalde kârda · bu ay zararda' : 'Kâr ediyor'}</span>
            <b style={{ fontSize: 15 }}>{s.ad}</b>
            <span style={{ fontSize: 12, color: R.metin2 }}>Olağan kazanç</span>
            <span style={{ ...num, fontSize: 26, fontWeight: 700, color: renk(s.olagan), marginTop: -6 }}>{tl(s.olagan)}</span>
            <span style={{ fontSize: 12.5 }}>Bir kerelikler dahil <b style={{ ...num, color: renk(kk(s)) }}>{fmt(kk(s))}</b>{s.tek_gider > 0 && <span style={{ color: R.not }}> (− {fmt(s.tek_gider)})</span>}</span>
            <span style={{ fontSize: 11.5, color: R.not, marginTop: -4 }}>ortak paydan önce · KDV düşülmüş ≈</span>
            {[['Gelir', s.gelir, 'var(--pi-good)'], ['Gider', s.gider, 'var(--pi-bad)']].map(([a, t, c]) => (
              <div key={a} style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12 }}>
                <span style={{ width: 38, color: R.metin2 }}>{a}</span>
                <span style={{ flex: 1, height: 8, background: 'var(--pi-bg)', borderRadius: 999, overflow: 'hidden' }}><span style={{ display: 'block', height: '100%', width: `${(t * 100) / enBuyuk}%`, background: c }} /></span>
                <span style={{ ...num, width: 70, textAlign: 'right' }}>{fmt(t)}</span>
              </div>
            ))}
            {s.tasidigi_yuk > 0 && <span style={{ fontSize: 12.5 }}>🏋️ Ortak pay <b style={num}>{fmt(s.tasidigi_yuk)}</b> → kalan olağan <b style={{ ...num, color: renk(s.olagan_sonra) }}>{fmt(s.olagan_sonra)}</b> · bu ay <b style={{ ...num, color: renk(s.katman ? s.katman.favok : s.yuk_sonrasi) }}>{fmt(s.katman ? s.katman.favok : s.yuk_sonrasi)}</b></span>}
            <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
              {mj(s) != null && <Cip>marj %{mj(s)}</Cip>}   {/* KDV düşülmüş kazanç ÷ KDV'siz net satış — büyük rakamla aynı dil */}
              {s.depo_sayildi && <Cip tur="yesil">depo sayımı onaylandı</Cip>}
              {s.uyarilar.length > 0 && <Cip tur="sari">{s.uyarilar.length} uyarı</Cip>}
              <span style={{ marginLeft: 'auto', color: 'var(--pi-accent)', fontWeight: 700 }}>›</span>
            </span>
          </button>
        ))}
      </div>

      {v.ortak_gider > 0 && (   /* Fable L6 (5db): zarar devri yok — başlık yalnız ortak gider varken */
        <div style={{ ...kart, padding: 14 }}>
          <b>Kim kimi taşıyor?</b> <span style={{ color: R.not, fontSize: 12.5 }}>ortak giderler (ortak personel dahil) her şubeye cirosu oranında · zarar eden açığı kimseye devredilmez</span>
          {v.subeler.filter((s) => s.tasidiklari.length).map((s) => (
            <div key={s.cep} style={{ padding: '8px 0', borderBottom: '1px solid var(--pi-line)', fontSize: 13.5 }}>
              <b>{s.ad}</b> taşıyor: {s.tasidiklari.map((x) => `${x.ad} ${fmt(x.tutar)} ₺`).join(' · ')}
            </div>
          ))}
        </div>
      )}
      {[['Bu ay fiilen çıkan para', v.para_cikisi, 'kasa ve bankalardan çıkan — kazanç hesabı değildir: raftaki mal, geçen ayın maaşı, borç ödemesi de içindedir; kartla harcama kart borcu ödenince görünür'],
        ['İşletme gideri sayılmayanlar', v.isletme_disi, 'kazanca girmez']].filter(([, x]) => x?.toplam > 0).map(([ad, x, alt]) => (
        <div key={ad} style={{ ...kart, padding: 14, fontSize: 13.5 }}>
          <b>{ad}: <span style={num}>{tl(x.toplam)}</span></b> <span style={{ color: R.not, fontSize: 12.5 }}>{alt}</span>
          <div style={{ color: R.metin2, marginTop: 6 }}>{x.satirlar.map((y) => `${y.ad || y.aciklama} ${fmt(y.tutar)}`).join(' · ')}</div>
        </div>
      ))}
      <div style={{ fontSize: 12.5, color: R.not }}>{v.not}</div>
      <Cekmece v={ck} onKapat={() => setCk(null)} />
    </div>
  );
}
