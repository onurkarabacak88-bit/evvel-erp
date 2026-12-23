// 📦 MERKEZ ÜRÜN SAYIMI İSTEDİ — tam ekran (sahip 10 Kas "her kırmızı yanan yere sayım iste … panelde bütün işlem kilitlense … panelin
// ortasında bu gözükse" · Fable L4b + Codex: kırmızı (birkaç ürün) PANELDE — adım 154; bütün ürünler telefonda — adım 156). Ara kasa sayımı örüntüsü:
// ürünler KÖR sayılır (beklenen / fark ASLA gösterilmez) → 'Sayımı gönder' → ekranda QR → sayan kişi KENDİ telefonuyla onaylar.
// Süre YOK (sayılana kadar); merkez isteği iptal edebilir. Sunucu: evvel_yeni_panel_api urun_sayim_* · kilit _sayim_kilidi (409).
import React, { useEffect, useState } from 'react';
import { BirimCipi, C, olagandisiSor, panelHata, panelYaz, qrBoyut, TabletQR, taslakOku, taslakYaz } from './ortak';
import MiktarGir from '../../components/MiktarGir';
import { parcalar, toplamGoster, gecersizMi } from '../../utils/miktar';
// adım 181: değer = {birim_kodu: '3'} (birimli); eski taslak / sunucu sayısı (düz sayı) sayım biriminde açılır
const birimliYap = (x, v) => (v != null && typeof v === 'object' && !Array.isArray(v) ? v
  : v === '' || v == null ? {} : { [x?.birim || 'adet']: String(v) });

// 📋 BÜTÜN ÜRÜNLER (adım 156 · Codex karar A): sayım personelin TELEFONUNDA — panel yalnız kilit perdesi + ilerleme (form yok, rakam yok).
function TamSayimPerde({ u, kapat }) {
  const oran = u.toplam ? Math.round((u.dolu / u.toplam) * 100) : 0;
  return (
    <div className="sp-perde" style={{ position: 'fixed', inset: 0, zIndex: 75, background: 'rgba(5,8,15,.97)', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16 }}>
      <div className="sp-kart" style={{ width: 'min(600px,100%)', display: 'grid', gap: 14, textAlign: 'center', borderColor: C.sari }}>
        <div style={{ fontSize: 44 }}>📋</div>
        <b style={{ fontSize: 24 }}>{u.oto ? OTO_AD[u.oto] || 'Depo sayımı' : 'Merkez bütün ürünlerin sayımını istiyor'} · {u.yer}</b>
        {u.not && <div style={{ color: C.sari, fontWeight: 700 }}>📝 {u.not}</div>}
        <div style={{ color: C.soluk }}>{u.oto ? 'Sayım sürerken panel normal çalışır.' : u.basladi ? 'Gelen malı ve açtığın ürünü yine panele yaz; açılış / kapanış sayım bitince.' : 'Sayım başlayana kadar panel kilitli.'} Sayım <b style={{ color: C.yazi }}>telefondan</b> yapılır: içerideki biri telefonunda <b style={{ color: C.yazi }}>“📋 SAY”</b> kartına dokunsun.</div>
        <div style={{ height: 14, borderRadius: 999, background: C.bg3, overflow: 'hidden' }}>
          <div style={{ width: `${oran}%`, height: '100%', background: C.yesil, transition: 'width .3s' }} />
        </div>
        <b style={{ fontSize: 30 }}>{u.dolu} / {u.toplam}</b>
        <div style={{ fontWeight: 700, color: u.ustlenen ? C.yesil : C.sari }}>
          {u.ustlenen ? `${u.ustlenen} sayıyor${u.dk != null ? ` · son hareket ${u.dk} dk önce` : ''}` : 'Henüz kimse başlamadı'}
        </div>
        {u.durum === 'isleniyor' && <div style={{ color: C.sari, fontWeight: 700 }}>Sayım kaydediliyor…</div>}
        {u.durum === 'hata' && u.mesaj && <div style={{ color: C.kirmizi, fontWeight: 700 }}>Kaydedilemedi: {u.mesaj} — telefondan yeniden “Bitir”</div>}
        <div style={{ color: C.soluk, fontSize: 12.5 }}>Telefonu olmayan: telefonu bağlı bir arkadaş saysın ya da merkeze haber ver — merkez isteği iptal edebilir.</div>
        <Kucult u={u} kapat={kapat} />
      </div>
    </div>
  );
}

// 📋 OTOMATİK istek (ay sonu / haftalık / ikinci kontrol) hiçbir işlemi bekletmez, perde küçültülür. Merkezin elle istediği tam sayımda
// perde, sayım başlayınca küçültülebilir (gelen mal / açılan ürün yazılsın).
const OTO_AD = { ay: 'Ay sonu depo sayımı', hafta: 'Haftalık depo kontrolü', ikinci: 'İkinci kontrol sayımı' };
function OtoSerit({ u, ac }) {
  return (
    <button type="button" className="sp-btn sp-orta" onClick={ac} style={{ position: 'fixed', left: 12, bottom: 70, width: 'min(620px, calc(100% - 24px))', maxWidth: 'max(260px, calc(100% - 330px))', zIndex: 60, whiteSpace: 'normal', borderColor: C.sari }}>
      📋 {OTO_AD[u.oto] || 'Depo sayımı'} bekliyor — saymak için dokun{u.dolu ? ` (${u.dolu}/${u.toplam})` : ''}
    </button>);
}
const Kucult = ({ u, kapat }) => ((u.oto || (u.kapsam === 'tam' && u.basladi)) && u.durum !== 'isleniyor'
  ? <button type="button" className="sp-btn sp-orta" onClick={kapat}>Şimdi değil — panele dön</button> : null);

export default function UrunSayim(props) {
  const [kucuk, setKucuk] = useState(false);
  if (kucuk && (props.u?.oto || (props.u?.kapsam === 'tam' && props.u?.basladi))) return <OtoSerit u={props.u} ac={() => setKucuk(false)} />;
  return <Icerik {...props} kapat={() => setKucuk(true)} />;
}

function Icerik(props) {
  return props.u?.kapsam === 'tam' ? <TamSayimPerde u={props.u} kapat={props.kapat} /> : <KirmiziSayim {...props} />;
}

function KirmiziSayim({ subeId, u, tabletVar, yenile, kapat }) {
  const anahtar = `sp_taslak:${subeId}:urun_sayim:${u.onay_id}`;
  const [say, setSay] = useState(() => {   // 'hata'da sunucudaki sayılar geri gelir
    const ham = { ...(taslakOku(anahtar) || {}), ...(u.sayilan || {}) };
    return Object.fromEntries(Object.entries(ham).map(([k, v]) => [k, birimliYap((u.urunler || []).find((x) => x.id === k), v)]));
  });
  const [gonderildi, setGonderildi] = useState(!!u.gonderildi && u.durum !== 'hata');
  const [mesgul, setMesgul] = useState(false);
  const [hata, setHata] = useState('');
  useEffect(() => { taslakYaz(anahtar, say); }, [say, anahtar]);
  useEffect(() => {   // Codex L6: telefon onayı olmadıysa form sunucudaki sayılarla açılır (hata mesajı formda görünür)
    if (u.durum !== 'hata') return;
    if (u.sayilan) setSay((o) => ({ ...o, ...Object.fromEntries(Object.entries(u.sayilan).map(([k, v]) => [k, birimliYap((u.urunler || []).find((x) => x.id === k), v)])) }));
  }, [u.durum, u.mesaj]);   // eslint-disable-line react-hooks/exhaustive-deps
  const formAcik = !gonderildi || u.durum === 'hata';   // Codex L6 2. tur: görünürlük DURUMDAN (hata → bekliyor → hata yarışı kaçmasın)
  const urunler = u.urunler || [];
  const dolu = urunler.filter((x) => parcalar(x, say[x.id])).length;

  const gonder = async () => {
    if (mesgul) return;
    if (dolu < urunler.length) { setHata(`${urunler.length - dolu} ürün boş — elde yoksa 0 yaz`); return; }
    // adım 167: paket birimli üründe TANE yazılmış olabilir (Depodan Gelen ile aynı soru, eşik sunucudan)
    const bozuk = urunler.filter((x) => gecersizMi(x, say[x.id]));
    if (bozuk.length) { setHata(`${bozuk.map((x) => x.ad).join(', ')}: yalnız tam sayı yaz`); return; }
    const tamDegil = urunler.filter((x) => !toplamGoster(x, say[x.id])?.tam);
    if (tamDegil.length) { setHata(`${tamDegil.map((x) => x.ad).join(', ')}: tam ${tamDegil[0].birim} etmiyor — ${tamDegil[0].birim} sayısını yaz`); return; }
    // yalnız SAYIM BİRİMİ kutusuna yazılan sayı tane olabilir (tane kutusu varsa o zaten çevrilir)
    const supheli = urunler.filter((x) => x.paket_esik && Number(say[x.id]?.[x.birim || 'adet'] || 0) >= x.paket_esik).map((x) => [x, Number(say[x.id][x.birim || 'adet'])]);
    if (supheli.length && !(await olagandisiSor(supheli, 'saydın', false))) return;
    setMesgul(true); setHata('');
    try {
      await panelYaz(`/evvel-yeni/panel/${encodeURIComponent(subeId)}/urun-sayim`, 'POST',
        { sayilan: Object.fromEntries(urunler.map((x) => [x.id, parcalar(x, say[x.id])])) });   // adım 181: birimli, sunucu çevirir
      setGonderildi(true);
      yenile?.();   // durum hemen 'bekliyor'a döner (hata ekranı beklemesin)
    } catch (e) { panelHata(e, { setHata: (m) => setHata(m || 'Gönderilemedi — tekrar dene') }); }
    setMesgul(false);
  };
  // 'Düzelt' sunucudaki sayıları SİLER — telefonda açık eski QR eski sayıları onaylayamaz (ara sayımla aynı kural)
  const duzelt = async () => {
    if (mesgul) return;
    setMesgul(true); setHata('');
    try {
      await panelYaz(`/evvel-yeni/panel/${encodeURIComponent(subeId)}/urun-sayim-duzelt`, 'POST', {});
      setGonderildi(false);
      yenile?.();
    } catch (e) { panelHata(e, { setHata: (m) => setHata(m || 'Düzeltilemedi — tekrar dene') }); }
    setMesgul(false);
  };

  return (
    <div className="sp-perde" style={{ position: 'fixed', inset: 0, zIndex: 75, background: 'rgba(5,8,15,.97)', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16 }}>
      <div className="sp-kart" style={{ width: 'min(640px,100%)', maxHeight: '94vh', overflowY: 'auto', display: 'grid', gap: 12, borderColor: C.sari }}>
        <div style={{ textAlign: 'center', display: 'grid', gap: 4 }}>
          <div style={{ fontSize: 40 }}>📦</div>
          <b style={{ fontSize: 24 }}>{u.oto ? OTO_AD[u.oto] || 'Depo sayımı' : 'Merkez ürün sayımı istiyor'} · {u.yer}</b>
          {u.not && <div style={{ color: C.sari, fontWeight: 700 }}>📝 {u.not}</div>}
          <div style={{ color: C.soluk }}>{u.oto ? '' : 'Panel sayım bitene kadar kilitli. '}Aşağıdaki ürünleri <b style={{ color: C.yazi }}>tek tek say</b> ve yaz — elde yoksa 0.</div>
        </div>
        {formAcik ? (<>
          {u.durum === 'hata' && u.mesaj && <div style={{ color: C.kirmizi, fontWeight: 700, textAlign: 'center' }}>Telefon onayı olmadı: {u.mesaj} — kontrol et, yeniden gönder</div>}
          <div style={{ color: C.soluk, fontSize: 13, textAlign: 'center' }}>{dolu} / {urunler.length} ürün yazıldı</div>
          {urunler.map((x) => (
            <div key={x.id} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: 8, borderRadius: 10, flexWrap: 'wrap', background: parcalar(x, say[x.id]) ? 'rgba(34,197,94,.1)' : C.bg2 }}>
              <span style={{ flex: 1, minWidth: 140, fontWeight: 700, fontSize: 16 }}>{x.ad} <BirimCipi u={x} /></span>
              <MiktarGir u={x} deger={say[x.id]} degis={(d) => setSay((o) => ({ ...o, [x.id]: d }))} sinif="sp-in" yer="?"
                stil={{ width: 90, textAlign: 'center', fontSize: 26, fontWeight: 800, padding: '4px 6px' }} />
            </div>
          ))}
          {hata && <div style={{ color: C.kirmizi, fontWeight: 700, textAlign: 'center' }}>{hata}</div>}
          <button className="sp-btn sp-yesil" disabled={mesgul || dolu < urunler.length} onClick={gonder}>{mesgul ? 'Gönderiliyor…' : 'Sayımı gönder → QR'}</button>
        </>) : (<div style={{ display: 'grid', gap: 12, textAlign: 'center' }}>
          <div style={{ fontWeight: 700 }}>Sayan kişi KENDİ telefonuyla bu QR'ı okutup onaylasın</div>
          <div style={{ justifySelf: 'center' }}>{tabletVar ? <TabletQR boyut={qrBoyut(320, 200, 80)} onay={u.onay_id} />
            : <div style={{ color: C.sari, fontWeight: 700 }}>Bu bilgisayar tablet olarak bağlı değil — QR gösterilemiyor, merkeze haber ver</div>}</div>
          <div style={{ color: C.soluk, fontSize: 13 }}>Onaylanınca ekran kendiliğinden açılır.</div>
          {u.durum === 'hata' && u.mesaj && <div style={{ color: C.kirmizi, fontWeight: 700 }}>Telefon onayı olmadı: {u.mesaj} — QR'ı yeniden okut</div>}
          {u.durum === 'isleniyor' && <div style={{ color: C.sari, fontWeight: 700 }}>Telefondan onaylanıyor…</div>}
          {hata && <div style={{ color: C.kirmizi, fontWeight: 700 }}>{hata}</div>}
          <button className="sp-btn sp-orta" disabled={mesgul || u.durum === 'isleniyor'} onClick={duzelt}>« Düzelt (yeniden say)</button>
        </div>)}
        <div style={{ color: C.soluk, fontSize: 12.5, textAlign: 'center' }}>Telefonu olmayan: telefonu bağlı bir arkadaş onaylasın ya da merkeze haber ver — merkez isteği iptal edebilir.</div>
        <Kucult u={u} kapat={kapat} />
      </div>
    </div>
  );
}
