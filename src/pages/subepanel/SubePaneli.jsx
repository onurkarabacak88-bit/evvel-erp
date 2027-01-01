// 🧾 ŞUBE PANELİ — ÇERÇEVE (PANEL_YENIDEN_KURULUM.md: eski sube_panel.html AYNEN, yalnız QR sistemi yeni) · sunucu: evvel_yeni_panel_api.py
// Basamak 1: üst bar · sol menü (STOK İŞLEMLERİ / GÜN SONU (HIZLI ERİŞİM: X raporu · geri bildirim · puan sahip 21 Eki kaldırdı)) · ana sayfa (AnaSayfa.jsx) · sağ (Kasa devri / Günü kapat) · alt bar ·
// açılış öncesi QR kapısı · sayı tuş takımı. Ekranlar (açılış, kapanış, devir, ürün aç, fire, ara teslim…) kendi basamaklarında yeniden kurulur;
// o güne dek aşağıdaki mevcut modallar AYNEN çalışır. Panel 1 Kasım'a kadar DENEME (kaydetmez).
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../../utils/api';
import { cihazId } from '../../utils/cihazImza';
import AcilisSihirbazi from './AcilisSihirbazi';
import AnaSayfa from './AnaSayfa';
import KapanisSihirbazi from './KapanisSihirbazi';
import KasaDevri, { DEVIR_ACIK, devirEtiket } from './KasaDevri';
import TedarikciTeslim from './TedarikciTeslim';
import DepodanGelen from './DepodanGelen';
import AnlikGider, { AvansTeslim } from './AnlikGider';
import MerkezNotu from './MerkezNotu';
import OyunKahvesi from './OyunKahvesi';
import { Gonderilecek, SiparisTakip, SiparisVer } from './SiparisEkranlari';
import UrunAc from './UrunAc';
import Fire from './Fire';
import AraSayim from './AraSayim';
import UrunSayim from './UrunSayim';   // 📦 merkez ürün sayımı istedi (adım 154)
import { C, CSS, cihazTuruOku, cihazTuruYaz, KisiPin, Modal, panelHata, qrBoyut, SayiTusTakimi, sor, SorKatmani, TabletQR, taslakKaldir, taslakOku, taslakTemizle, taslakYaz, tutar, tutarNum, yeniIstek, panelYaz, panelOku } from './ortak';
import { gunKaydir, tarihNokta } from '../../utils/trTarih';

export default function SubePaneli({ subeId }) {
  const [d, setD] = useState(null);
  const [hata, setHata] = useState('');
  const [hataYetki, setHataYetki] = useState(false);   // Fable K6 (okuma imzası): 403 = bu PC bu şubeye bağlı değil — 'ulaşılamıyor' yazıp arıza sandırmasın
  const [hataAg, setHataAg] = useState(false);   // Fable (S-B6 denetimi): bant metni — bağlantı mı yok, sunucu mu reddetti
  const [kisi, setKisi] = useState('');
  const [sekme, setSekme] = useState('ana');
  const [acSecim, setAcSecim] = useState(0);   // Ürün Aç: onaylanmamış seçim sayısı (sol menü rozeti, eski solUrunAcBadge)
  useEffect(() => { setAcSecim(0); }, [d?.gun]);   // Fable: gün değişince rozet donmasın
  const sekmeyeGec = async (x) => {   // eski panel: Ürün Aç'ta onaylanmamış seçim varken başka sekmeye geçmeden sor (K-1: panel penceresi)
    if (sekme === 'ac' && x !== 'ac' && acSecim > 0
      && !(await sor({ soru: `Ürün Aç'ta ${acSecim} kalem seçili ama onaylanmadı`, alt: 'Çıkarsan seçimler durur ama ürünler AÇILMAZ (gönderilmez).',
        tamam: 'Onaylamadan çık', iptal: 'Ürün Aç\'ta kal' }))) return false;
    setSekme(x);
    return true;
  };
  const [modal, setModal] = useState(null);
  const [mesaj, setMesaj] = useState(null);
  const [cihaz, setCihaz] = useState(cihazTuruOku);   // 👆 dokunmatik / ⌨️ klavye (sahip 23 Eki — seçilebilir)
  useEffect(() => {   // G18 (sahip ekran denemesi 23 Eki): başarı mesajı 15 dk sonra hâlâ duruyordu → hata değilse 6 sn
    if (!mesaj || mesaj.tur === 'hata') return undefined;
    const t = window.setTimeout(() => setMesaj(null), 6000);
    return () => window.clearTimeout(t);
  }, [mesaj]);
  const [giderAcik, setGiderAcik] = useState(false);   // 💸 anlık gider penceresi
  const [notAcik, setNotAcik] = useState(false);   // 📝 merkez notu penceresi
  const [oyunAcik, setOyunAcik] = useState(false);   // 🎁 oyun kahvesi penceresi
  const [avansT, setAvansT] = useState(null);           // 🤝 elden verilecek avans (teslim penceresi)
  const [mesgul, setMesgul] = useState(false);
  const [istek, setIstek] = useState(yeniIstek);
  // form durumları
  const [adet, setAdet] = useState({});
  const [sebep, setSebep] = useState('');
  const [sayim, setSayim] = useState({});
  const [f, setF] = useState({});
  const [pin, setPin] = useState('');   // sık işlem PIN'i — YALNIZ bellekte; taslak / kuyruk / deneme kaydına girmez
  const [anladim, setAnladim] = useState(null);     // tam ekran hata kartı (D6): işlem yapılmadı → personel görmeden geçemez
  const [kuyrukSay, setKuyrukSay] = useState(0);
  // 📱 Yoklama (QR telefon): tablet bu tarayıcıda kayıtlıysa köşede küçük QR (dokununca büyür); kapı açıkken büyük QR
  const [qrBuyuk, setQrBuyuk] = useState(false);
  const tabletVar = !!cihazId('tablet');
  const yok = d?.yoklama || { var: false, qr_gerekli: false, girenler: [], son_okutanlar: [], tablet_kayitli: false, devir: null, kapanis_sorumlusu: null };
  const qrGorunur = tabletVar && qrBuyuk;
  // 💵 Kasa devri çift onay (D5, §B8): panel formu kurar (hazir) → devreden telefonundan 'Devrediyorum' → devralan 'Kabul ediyorum' / 'Tutmuyor'
  const devir = yok.var ? yok.devir : null;
  const devirBekliyor = !!devir && DEVIR_ACIK.includes(devir.durum);

  // 💾 TASLAK (D6): açık formun her değişikliği tablete — pencere kapansa / sayfa yenilense geri gelir (iş günü boyunca)
  const [formGun, setFormGun] = useState(null);   // Codex: açık formun günü, açıldığı an sabitlenir
  const tKey = (m, g) => `sp_taslak:${subeId}:${g || formGun || d?.gun || ''}:${m}`;
  const taslakSil = (m) => { taslakKaldir(tKey(m)); };
  useEffect(() => {
    if (!modal || modal === 'kapanis' || !d) return;
    // Codex: istek kimliği de taslakta (yanıt kaybolsa da tekrar = aynı kayıt); müşteri ad/tel ORTAK tablete yazılmaz
    const { mAd, mTel, ...fGuvenli } = f;   // eslint-disable-line no-unused-vars
    taslakYaz(tKey(modal), { adet, sebep, sayim, f: fGuvenli, istek });
  }, [modal, adet, sebep, sayim, f, istek]);   // eslint-disable-line react-hooks/exhaustive-deps

  // 🔁 KUYRUK (D6): internet yoksa gönderim tablette bekler, gelince kendiliğinden gider (istek_id → ikinci kez yazılmaz)
  const qKey = `sp_kuyruk:${subeId}`;
  const kuyrukOku = () => { try { return JSON.parse(localStorage.getItem(qKey) || '[]'); } catch { return []; } };
  const kuyrukYaz = (q) => { try { localStorage.setItem(qKey, JSON.stringify(q)); } catch { /* yok say */ } setKuyrukSay(q.length); };
  const gonderiyor = useRef(false);
  const kuyrukCikar = (id) => kuyrukYaz(kuyrukOku().filter((x) => x.govde.istek_id !== id));   // Codex: her seferinde TAZE okunur
  const kuyruguGonder = useCallback(async () => {
    if (gonderiyor.current) return;   // tek gönderici
    gonderiyor.current = true;
    try {
      const q = kuyrukOku();
      setKuyrukSay(q.length);
      for (const it of q) {
        try {
          await api(`/evvel-yeni/panel/${encodeURIComponent(subeId)}/${it.yol}`, { method: 'POST', body: it.govde });
          kuyrukCikar(it.govde.istek_id);
        } catch (e) {
          if (e instanceof TypeError) break;               // hâlâ internet yok → kalsın
          if (!e?.status || e.status >= 500 || e.status === 429) break;   // sunucu geçici → kalsın (Codex: 5xx'te silinmez)
          kuyrukCikar(it.govde.istek_id);   // 4xx: sunucu reddi deneme defterine yazdı (açılış/kapanış dahil) → merkez Bekleyen işler'de görür
          setAnladim((o) => o || `Bekleyen kayıt gönderilemedi (${it.ad || it.yol}): ${e?.message || 'hata'} — merkeze iletildi`);
        }
      }
    } finally { gonderiyor.current = false; }
  }, [subeId]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    kuyruguGonder();
    const t = window.setInterval(kuyruguGonder, 20000);
    window.addEventListener('online', kuyruguGonder);
    return () => { window.clearInterval(t); window.removeEventListener('online', kuyruguGonder); };
  }, [kuyruguGonder]);

  const yukle = useCallback(() => panelOku(`/evvel-yeni/panel/${encodeURIComponent(subeId)}/durum`)
    .then((x) => { setD(x); setHata(''); taslakTemizle(subeId, x.gun, x.depo_acik ? (x.depo_yolda || []).map((p) => p.parti_id) : null); })   // F#53: eski taslak birikmesin
    .catch((e) => { setHataAg(e instanceof TypeError); setHataYetki(e?.status === 403); setHata(e?.message || 'Panel açılamadı'); }), [subeId]);
  const [kapiGecildi, setKapiGecildi] = useState(false);   // yalnız DENEME'de "QR'sız geç" (saklanmaz — her yüklemede kapı yine görünür)
  const [sihirbazElle, setSihirbazElle] = useState(false);
  const [denemeKapandi, setDenemeKapandi] = useState(false);
  const [sihirbazBasari, setSihirbazBasari] = useState(false);   // başarı ekranı 1,9 sn tam görünsün (açılış düşünce erken kapanmasın)   // yalnız DENEME: kapat / deneme açılışı sonrası tekrar açılmasın (saklanmaz)
  const iceride = (yok.girenler || []).some((g) => g.acik);
  const sihirbazAcik = sihirbazBasari || !!d && !d.acilis_var && !d.kapanis_var && !(d.kuru && denemeKapandi)
    && (sihirbazElle || iceride || (d.kuru && kapiGecildi));
  const sihirbazOnceki = useRef(false);
  useEffect(() => {
    if (d?.acilis_var && sihirbazOnceki.current) setSihirbazBasari(true);   // Codex: açık sihirbaz açılış gelince hemen kaybolmasın
    sihirbazOnceki.current = !!(sihirbazAcik && d && !d.acilis_var);   // yalnız geçişte bir kez (sonra false)
  });
  useEffect(() => { if (tabletVar) { try { window.navigator.storage?.persist?.(); } catch { /* yok */ } } }, [tabletVar]);   // bağ silinmesin
  // kapanış formu açıkken (gece 02:00'de gün değişse de) giriş kapısı üstüne binmez — rakamlar yarım kalıyordu
  const kapiAcik = modal !== 'kapanis' && !!d && yok.var && !d.acilis_var && !d.kapanis_var && !(d.kuru && kapiGecildi) && !(yok.girenler || []).some((g) => g.acik);
  useEffect(() => {   // eski panel: 15 sn (POLL_MS), sekme gizliyken durur, öne gelince hemen çeker; kapı / QR / devir beklerken 5 sn
    yukle();
    const t = window.setInterval(() => { if (!document.hidden) yukle(); }, kapiAcik || qrGorunur || devirBekliyor || d?.ara_sayim || d?.urun_sayim ? 5000 : 15000);   // ⏱ ara sayım bekliyorken de 5 sn
    const gor = () => { if (!document.hidden) yukle(); };
    document.addEventListener('visibilitychange', gor);
    return () => { window.clearInterval(t); document.removeEventListener('visibilitychange', gor); };
  }, [yukle, kapiAcik, qrGorunur, devirBekliyor, !!d?.ara_sayim, !!d?.urun_sayim]);   // eslint-disable-line react-hooks/exhaustive-deps
  const [saat, setSaat] = useState(() => new Date());
  useEffect(() => { const t = window.setInterval(() => setSaat(new Date()), 10000); return () => window.clearInterval(t); }, []);
  const [molaQr, setMolaQr] = useState(false);
  const kokRef = useRef(null);

  const temizle = () => { setAdet({}); setSebep(''); setSayim({}); setF({}); setPin(''); setIstek(yeniIstek()); };
  const ac = async (m) => {
    if (m === 'acilis') { setDenemeKapandi(false); setSihirbazElle(true); return; }
    if (m === 'ac') { setSekme('ac'); return; }   // Basamak 5: Ürün Aç eski panel gibi orta alanda SEKME
    if (m === 'fire') { sekmeyeGec('fire'); return; }   // Basamak 6: Fire 3 adımlı sihirbaz (orta alanda SEKME; eski tek pencere kalktı)
    if (m === 'teslim') { sekmeyeGec('teslim'); return; }   // Basamak 8: Tedarikçiden teslim al (orta alanda sekme)
    if (m === 'depo') { sekmeyeGec('depo'); return; }
    if (m === 'gider') { setGiderAcik(true); return; }   // 💸 anlık gider (alt bar + ana sayfa kartı aynı pencere)
    if (m === 'oyun') { setOyunAcik(true); return; }   // 🎁 müşterinin hediye kahve kodu
    if (m === 'not') { setNotAcik(true); return; }   // 📝 merkez notu (alt bar + ana sayfa kartı; gün kapalıyken de yazılabilir)
    if (['siparis', 'siparisTakip', 'gonderilecek'].includes(m)) { sekmeyeGec(m); return; }   // S5 sipariş (orta alanda sekme)       // Basamak 5 S3: Depodan gelen (orta alanda sekme; gün kapalıyken de açık)
    if (m === 'kapanis') {   // Codex: gece yarısından sonra sayfa yenilense de dünün GÖNDERİLMEMİŞ kapanışı kaybolmasın
      const dun = gunKaydir(d.gun, -1);   // Dalga 5 (F#56)
      let var_ = false;
      try { var_ = !!localStorage.getItem(`sp_taslak:${subeId}:${dun}:kapanis_sihirbaz`); } catch { var_ = false; }
      // K-1 (L4b üç görüş): iki anlamlı soru Tamam/İptal'e yüklenmez — iki adlandırılmış seçim, Vazgeç hiçbir form açmaz
      const g = !var_ ? d.gun : d.kapanis_var ? dun : await sor({ soru: `${tarihNokta(dun)} gününün kapanış formu GÖNDERİLMEDİ`,
        secenekler: [{ deger: dun, yazi: `📨 ${tarihNokta(dun)} kapanışını bitir ve gönder`, ana: true }, { deger: d.gun, yazi: `🌙 Bugünün (${tarihNokta(d.gun)}) kapanışına geç` }] });
      if (!g) return;
      setFormGun(g); setModal('kapanis'); return;
    }
    temizle();
    const adaylar = (yok.girenler || []).filter((g) => g.acik).map((g) => g.personel_id);
    setKisi(adaylar.length === 1 ? adaylar[0] : '');
    setFormGun(d.gun);
    let t = null;
    t = m !== 'kapanis' ? taslakOku(tKey(m, d.gun)) : null;
    if (t) {
      const { mAd, mTel, ...fGuvenli } = t.f || {};   // eslint-disable-line no-unused-vars
      setAdet(t.adet || {}); setSebep(t.sebep || ''); setSayim(t.sayim || {}); setF(fGuvenli); if (t.istek) setIstek(t.istek);
    }
    setModal(m);
  };
  // ekran işi bitti → mesaj + yenile — TEK yol (Dalga 5, F#66: 8 ekranın 'bitti' kopyası)
  const bittiGoster = (metin, kuru) => { setMesaj({ tur: kuru ? 'deneme' : 'tamam', metin }); yukle(); };
  const gonder = async (yol, govde, sonra) => {
    if (mesgul) return;
    if (!kisi) { setAnladim('Önce "Kim yapıyor?" kısmından adını seç'); return; }
    if (!(yok.girenler || []).some((g) => g.acik && g.personel_id === kisi)) {   // Codex: pencere açıkken çıkış yapan kişi
      setKisi(''); setAnladim('Seçili kişi artık içeride görünmüyor — adını yeniden seç'); return;
    }
    const pinli = ['urun-ac', 'fire', 'ara-teslim'].includes(yol);
    if (pinli && !/^\d{4}$/.test(pin)) { setAnladim('4 haneli PIN\'ini gir'); return; }
    setMesgul(true);
    const body = { ...govde, istek_id: istek, istemci_gunu: formGun || d.gun, ...(pinli ? { pin } : {}) };
    try {
      const r = await api(`/evvel-yeni/panel/${encodeURIComponent(subeId)}/${yol}`, { method: 'POST', body });
      // devir (yoklama açıkken): sunucu "Devir hazır — X telefonundan 'Devrediyorum'…" der; olay yazılmaz, onaylar telefonda (D5)
      setMesaj({ tur: r.kuru || r.tekrar ? 'deneme' : 'tamam', metin: r.kuru ? (/^DENEME/.test(r.mesaj || '') ? r.mesaj : `DENEME — ${r.mesaj || 'kaydedilmedi'}`) : (r.devir_id || yol === 'ara-teslim') && r.mesaj ? r.mesaj : (r.tekrar ? 'Bu kayıt daha önce alınmıştı — ikinci kez yazılmadı' : 'Kaydedildi ✓') });   // G33
      taslakSil(modal); setModal(null); temizle(); sonra?.(); yukle();
    } catch (e) {
      if (e instanceof TypeError && pinli) {   // PIN tablete yazılmaz → PIN'li işlem kuyruğa girmez; form açık kalır
        setAnladim('İnternet yok — bağlantı gelince yeniden gönder (form duruyor)');
      } else if (e instanceof TypeError) {   // internet yok → kuyruğa (aynı istek_id: sonra ikinci kez yazılmaz)
        kuyrukYaz([...kuyrukOku(), { yol, govde: body, ad: modal }]);
        setMesaj({ tur: 'deneme', metin: 'İnternet yok — kayıt tablette bekliyor, bağlantı gelince kendiliğinden gönderilecek' });
        taslakSil(modal); setModal(null); temizle();
      } else {
        // Codex: devir formu sunucudakinden eskiyse (409) aynı kimlikle tekrar gönderim hep reddedilir → yeni kimlik + güncel durum
        if (e?.status === 409 && yol === 'devir') { setIstek(yeniIstek()); yukle(); }
        // TEK hata kuralı (Dalga 5, F#54): PIN → kutu boşalır · 409 'zaten' (farklı içerik) → yeni istek kimliği, form durur
        panelHata(e, { setHata: (m) => setAnladim(m && m.length < 400 ? m : 'Kaydedilemedi — tekrar deneyin'),
          pinSifirla: pinli ? () => setPin('') : undefined, yeniIstekVer: () => setIstek(yeniIstek()) });
      }
    }
    setMesgul(false);
  };

  // Devri iptal: yalnız devreden henüz onaylamadıysa (hazir); onayladıysa form kilitli → merkez kapatır
  const devirIptal = async () => {
    if (mesgul) return;
    setMesgul(true);
    try {
      const r = await panelYaz(`/evvel-yeni/panel/${encodeURIComponent(subeId)}/devir-iptal`, 'POST', {});
      setMesaj({ tur: 'tamam', metin: r.mesaj || 'Devir iptal edildi' }); yukle();
    } catch (e) {
      setMesaj({ tur: 'hata', metin: e instanceof TypeError ? 'İnternet yok — tekrar dene' : (e?.message || 'İptal edilemedi') });
    }
    setMesgul(false);
  };

  // S-B6: kısa kesintide ekranın tamamı gitmesin — elde veri varsa ekran kalır, üstte bant (aşağıda); tam sayfa yalnız ilk açılışta
  if (hata && !d) return <div className="sp" style={{ padding: 24 }}><style>{CSS}</style><h2>Panel açılamadı</h2><p>{hataYetki ? `🔒 ${hata}` : `${hataAg ? 'İnternet bağlantısı yok.' : 'Sisteme şu an ulaşılamıyor.'} Birkaç saniye içinde kendiliğinden yeniden denenecek.`}</p><button className="sp-btn" onClick={yukle}>Tekrar dene</button></div>;
  if (!d) return <div className="sp" style={{ padding: 24 }}><style>{CSS}</style>Yükleniyor…</div>;
  // sahip: PIN/kişi seçilen her yerde YALNIZ QR ile girmiş (şu an içeride) personel — tüm personel listesi yedeği YOK
  const kisiAdaylari = (yok.girenler || []).filter((g) => g.acik).map((g) => ({ id: g.personel_id, ad: g.ad }));
  // ortak Kişi + PIN parçası (Dalga 5, F#48 — burada ayrı 'kimSec' kopyası vardı); gönder düğmesi formun kendisinde
  const kimSec = (baslik = 'Kim yapıyor?', pinIste = false) => (
    <div style={{ display: 'grid', gap: 6 }}>
      <KisiPin adaylar={kisiAdaylari} kisi={kisi} setKisi={setKisi} pin={pin} setPin={setPin} soru={baslik} pinIste={pinIste} />
    </div>
  );
  // Codex: bugün mühürlense de DÜNÜN gönderilmemiş kapanış formu kurtarılabilsin (Günü Kapat açık kalır → yalnız o form)
  const dunTaslak = (() => {
    try {
      const dun = gunKaydir(d.gun, -1);   // Dalga 5 (F#56)
      return !!localStorage.getItem(`sp_taslak:${subeId}:${dun}:kapanis_sihirbaz`);
    } catch { return false; }
  })();
  const kapali = !!d.kapanis_var;   // D7: kapanıştan sonra yalnız Ana / Depodan gelen / Sipariş takip

  const yakinda = (m) => setMesaj({ tur: 'deneme', metin: m });
  // Ürün Aç hatırlatma bandı (eski: 12:00–12:59 · 16:00–16:59 · 20:00–20:59, o gün ürün aç kaydı yoksa; 4 saat susturulur)
  const bandSaat = [12, 16, 20].includes(saat.getHours());
  const urunAcVar = d.bugun.some((o) => o.tur === 'urun_ac' && !o.iptal);
  let bandSus = 0;
  try { bandSus = Number(localStorage.getItem('sp_urunac_bant:' + subeId) || 0); } catch { bandSus = 0; }
  const urunBandi = d.acilis_var && !kapali && bandSaat && !urunAcVar && Date.now() > bandSus;
  // 📢 GEÇİŞ UYARISI (sahip 27 Eki · Fable): deneme dönemindeki şubede "bu panel {gün}'de aktif olacak" — kapatınca 1 saat susar
  // (aynı tarayıcının sekmeleri paylaşır). Başka bir pencere açıkken ÇIKMAZ; QR kapısı / açılış sihirbazı üstüne biner (altındaki form
  // silinmez — denemedeki şubede bu ekranlar hep açık, yoksa uyarı hiç görünmezdi). 🧪 pilot şubede hiç çıkmaz.
  const gecisAnahtar = 'sp_gecis_modal:' + subeId + ':yeni';
  let gecisSus = 0;
  try { gecisSus = Number(localStorage.getItem(gecisAnahtar) || 0); } catch { gecisSus = 0; }
  const gecisGun = d.panel_baslangic ? new Date(`${d.panel_baslangic}T12:00:00`).toLocaleDateString('tr-TR', { day: 'numeric', month: 'long' }) : '1 Kasım';
  const gecisModali = d.kuru && !modal && !giderAcik && !notAcik && !oyunAcik && !avansT && !anladim && !mesgul && !qrBuyuk
    && saat.getTime() - gecisSus > 3600000;
  const gecisKapat = () => { try { localStorage.setItem(gecisAnahtar, String(Date.now())); } catch { /* gizli pencere — her yüklemede çıkar */ } setSaat(new Date()); };
  const SOL = [
    { b: 'STOK İŞLEMLERİ' },
    { k: 'teslim', i: '📦', ad: 'Tedarikçiden Gelen — Teslim Al' },
    { k: 'depo', i: '🚚', ad: 'Depodan Gelen — Teslim Al', acikKapali: true, rozet: (d.depo_yolda || []).length },
    { k: 'siparis', i: '🛒', ad: 'Sipariş Ver' },
    { k: 'siparisTakip', i: '📊', ad: 'Sipariş Takip', acikKapali: true },
    { k: 'ac', i: '🔓', ad: 'Ürün Aç' },
    { k: 'fire', i: '🔥', ad: 'Fire Bildirimi' },
    ...(d.sube.depo ? [{ k: 'gonderilecek', i: '📤', ad: 'Gönderilecek siparişler', acikKapali: true, rozet: d.gonderilecek_sayi || 0 }] : []),   // D1 (sim 24 Eki): depocu barda iken işi görsün
    { b: 'GÜN SONU' },
    { k: 'araTeslim', i: '💵', ad: 'Ara Teslim' },
    { k: 'devir', i: '🔄', ad: 'Kasa Devri' },
    { k: 'kapanis', i: '🌙', ad: 'Günü Kapat', kapanisKarti: true },
  ];

  return (
    <div className="sp" ref={kokRef} style={tabletVar && yok.var && !kapiAcik ? { paddingBottom: 150 } : undefined}>{/* B89: sabit QR kutusu son satırların üstüne binmesin — kaydırınca açığa çıkar */}
      <style>{CSS}</style>
      <SorKatmani />
      {gecisModali && (   // QR kapısı (z 70–80) ve sihirbazın da ÜSTÜNDE — ortak Modal (z 50) altında kalırdı
        <div role="dialog" aria-modal="true" onClick={gecisKapat} style={{ position: 'fixed', inset: 0, zIndex: 150, background: 'rgba(0,0,0,.72)',
          display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16 }}>
          <div onClick={(e) => e.stopPropagation()} className="sp-kart" style={{ width: 'min(560px,100%)', padding: 22, border: `2px solid ${C.sari}` }}>
            <b style={{ fontSize: 22 }}>📢 Bu panel {gecisGun}'da aktif olacak</b>
            <div style={{ fontSize: 18, lineHeight: 1.5, margin: '12px 0 18px' }}>
              Şu an <b>deneme</b>: burada yaptıkların <b>kaydedilmez</b>. Gerçek işler {gecisGun}'a kadar <b>eski panelden</b> yapılır.
              {' '}{gecisGun}'dan itibaren tüm işler bu panelde.
            </div>
            <button className="sp-btn" style={{ width: '100%', minHeight: 72, fontSize: 20 }} onClick={gecisKapat}>Anladım</button>
          </div>
        </div>
      )}
      {hata && <div role="alert" style={{ background: '#b3261e', color: '#fff', padding: '10px 14px', fontWeight: 600, fontSize: 15 }}>
        ⚠ {hataAg ? 'Bağlantı yok' : 'Sistem şu an yanıt vermiyor'} — ekrandaki bilgi son alınan hâli. Kendiliğinden yeniden deneniyor… <button className="sp-btn sp-orta" style={{ marginLeft: 8 }} onClick={yukle}>Tekrar dene</button></div>}
      {d.sayim_haber && <div style={{ background: 'rgba(245,158,11,.15)', color: C.sari, padding: '10px 14px', fontWeight: 700, textAlign: 'center' }}>{d.sayim_haber}</div>}
      {/* ÜST BAR (eski 52px): EVVEL · şube · tarih saat */}
      <div className="sp-ust">
        <span className="sp-logo">EVVEL</span>
        <b style={{ fontSize: 18, flex: 1, textAlign: 'center' }}>{d.sube.ad}</b>
        {d.kuru && <span style={{ background: 'rgba(245,158,11,.15)', color: C.sari, padding: '4px 10px', borderRadius: 8, fontWeight: 700, fontSize: 12 }}>DENEME — kaydedilmez · panel {new Date(d.panel_baslangic + 'T12:00').toLocaleDateString('tr-TR', { day: 'numeric', month: 'long' })} sabahı açılır</span>}
        <span style={{ color: C.soluk, fontVariantNumeric: 'tabular-nums' }}>{saat.toLocaleDateString('tr-TR')} · {saat.toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' })}</span>
        <button type="button" className="sp-btn sp-ikincil" style={{ marginLeft: 8 }}
          title="Bu bilgisayarın türü — dokunmatik ekranda sayı tuş takımı açılır, laptopta klavyeden yazılır"
          onClick={() => { const y = cihaz === 'dokunmatik' ? 'klavye' : 'dokunmatik'; cihazTuruYaz(y); setCihaz(y); setMesaj({ tur: 'tamam', metin: y === 'dokunmatik' ? '👆 Dokunmatik ekran — sayılar için ekran tuş takımı açılır' : '⌨️ Klavye — sayıları klavyeden yaz, Tab ile sonraki kutuya geç' }); }}>
          {cihaz === 'dokunmatik' ? '👆 Dokunmatik' : '⌨️ Klavye'}</button>
      </div>
      {urunBandi && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '10px 14px', background: 'rgba(59,130,246,.12)', borderBottom: `1px solid ${C.cizgi}` }}>
          <span style={{ flex: 1, fontWeight: 700 }}>🔓 Bugün henüz Ürün Aç kaydı yok. Saat {String(saat.getHours()).padStart(2, '0')}:00 oldu — açtığın ürünleri kaydet.</span>
          <button className="sp-btn sp-orta" style={{ padding: '4px 12px' }} onClick={() => { try { localStorage.setItem('sp_urunac_bant:' + subeId, String(Date.now() + 4 * 3600 * 1000)); } catch { /* yok */ } setSaat(new Date()); }}>Kapat</button>
        </div>
      )}
      {mesaj && (
        <div role="status" onClick={() => setMesaj(null)} style={{ position: 'fixed', top: 58, left: '50%', transform: 'translateX(-50%)', zIndex: 85,
          width: 'min(640px, calc(100% - 24px))', boxShadow: '0 10px 30px rgba(0,0,0,.45)', backdropFilter: 'blur(6px)',
          padding: '14px 16px', borderRadius: 12, fontWeight: 700, fontSize: 16, cursor: 'pointer',
          background: mesaj.tur === 'hata' ? 'rgba(239,68,68,.15)' : mesaj.tur === 'deneme' ? 'rgba(245,158,11,.15)' : 'rgba(34,197,94,.15)',
          color: mesaj.tur === 'hata' ? C.kirmizi : mesaj.tur === 'deneme' ? C.sari : C.yesil }}>{mesaj.metin}</div>
      )}
      {kuyrukSay > 0 && <div className="sp-kart" style={{ margin: '10px 12px 0', color: C.sari, fontWeight: 700 }}>⏳ {kuyrukSay} kayıt internet bekliyor</div>}

      <div className="sp-govde">
        {/* SOL MENÜ — eski sıra ve başlıklar */}
        <div className="sp-sol-kolon">
          <button className={'sp-sol' + (sekme === 'ana' ? ' akt' : '')} onClick={() => sekmeyeGec('ana')}><span style={{ fontSize: 18, width: 24 }}>🏠</span>Ana Sayfa</button>
          {SOL.map((m, i) => (m.b ? <div key={i} className="sp-sol-baslik">{m.b}</div> : (
            <button key={m.k} className={'sp-sol' + (m.k === sekme ? ' akt' : '')} disabled={m.kapanisKarti ? (kapali && !dunTaslak) : kapali && !m.acikKapali && ['ac', 'teslim', 'fire', 'araTeslim', 'devir', 'siparis'].includes(m.k)} title={m.yakinda ? 'Kendi basamağında açılacak' : ''}
              onClick={() => (m.yakinda ? yakinda(`${m.ad} — kendi basamağında açılacak`) : ac(m.k))}>
              <span style={{ fontSize: 18, width: 24 }}>{m.i}</span><span style={{ flex: 1 }}>{m.ad}</span>{m.yakinda && <small style={{ opacity: 0.7 }}>yakında</small>}
              {m.rozet > 0 && <span className="sp-rozet" style={{ background: C.yesil }} title={m.k === 'gonderilecek' ? `${m.rozet} kalem hazırlanıp gönderilecek` : `${m.rozet} paket kabul bekliyor`}>{m.rozet}</span>}
              {m.k === 'ac' && acSecim > 0 && <span className="sp-rozet" style={{ background: C.sari }} title={`${acSecim} kalem seçili — PIN onayı bekleniyor`}>{acSecim}</span>}
            </button>
          )))}
        </div>

        {/* ORTA: ANA SAYFA */}
        {sekme === 'siparis' ? (
          <SiparisVer key={d.gun} d={d} subeId={subeId} adaylar={kisiAdaylari} kapali={kapali}
            bitti={bittiGoster} />
        ) : sekme === 'siparisTakip' ? (
          <SiparisTakip key={d.gun} d={d} subeId={subeId} adaylar={kisiAdaylari}
            bitti={bittiGoster} />
        ) : sekme === 'gonderilecek' ? (
          <Gonderilecek key={d.gun} d={d} subeId={subeId} adaylar={kisiAdaylari}
            bitti={bittiGoster} />
        ) : sekme === 'depo' ? (
          <DepodanGelen key={d.gun} d={d} subeId={subeId} adaylar={kisiAdaylari}
            bitti={bittiGoster} />
        ) : sekme === 'teslim' ? (
          <TedarikciTeslim key={d.gun} d={d} subeId={subeId} adaylar={kisiAdaylari} kapali={kapali} tabletVar={tabletVar}
            bitti={bittiGoster} />
        ) : sekme === 'fire' ? (
          <Fire key={d.gun} d={d} subeId={subeId} adaylar={kisiAdaylari} kapali={kapali} bitti={bittiGoster} />
        ) : sekme === 'ac' ? (
          <UrunAc key={d.gun} d={d} subeId={subeId} adaylar={kisiAdaylari} kapali={kapali} secimBildir={setAcSecim}
            bitti={bittiGoster} />
        ) : (
          <AnaSayfa d={d} yok={yok} tabletVar={tabletVar} kapali={kapali} ac={ac} setQrBuyuk={setQrBuyuk} setMolaQr={setMolaQr} avansTeslim={setAvansT} />
        )}

        {/* SAĞ: GÜN SONU kartları (eski: 💵 Kasa Devri · 🌙 Günü Kapat, durum çipleriyle) */}
        <div className="sp-sag-kolon" style={{ display: 'grid', gap: 10, alignContent: 'start' }}>
          {d.kuru && (d.acilis_var || denemeKapandi) && !d.kapanis_var && !d.ara_sayim && (   /* Fable D-A B1: denemede açılış kalıcı değil */   /* ⏱ yalnız DENEME: provada ara sayımı hemen iste (A4) */
            <button className="sp-btn sp-orta" onClick={async () => { try { await api(`/evvel-yeni/panel/${encodeURIComponent(subeId)}/ara-sayim-deneme`, { method: 'POST', body: {} }); yukle(); } catch (e) { setAnladim(e?.message || 'Başlatılamadı'); } }}>⏱ Deneme: ara sayım iste</button>)}
          <button className="sp-kart" disabled={kapali} onClick={() => ac('devir')} style={{ textAlign: 'left', cursor: kapali ? 'default' : 'pointer', minHeight: 78, opacity: kapali ? 0.6 : 1, color: C.yazi, font: 'inherit', display: 'grid', gap: 4 }}>
            <b style={{ fontSize: 16 }}>💵 Kasa Devri</b><span style={{ color: C.soluk, fontSize: 12 }}>Vardiya nakit teslim & devir</span>
            <span style={{ fontSize: 12, fontWeight: 700, color: devirEtiket(devir, !!d?.kapanis_var).renk }}>{devirEtiket(devir, !!d?.kapanis_var).metin}</span>
          </button>
          <button className="sp-kart" disabled={d.kapanis_var && !dunTaslak} onClick={async () => { if (d.kapanis_merkezde && !(await sor({ soru: `Bu günün kapanışı ${d.kapanis_merkezde}'de merkeze gönderildi — merkez işleyecek`, alt: 'Yeniden doldurursan merkez yeni formu görür.', tamam: 'Yeniden doldur', iptal: 'Gerek yok' }))) return; ac('kapanis'); }} style={{ textAlign: 'left', cursor: d.kapanis_var && !dunTaslak ? 'default' : 'pointer', minHeight: 78, opacity: d.kapanis_var && !dunTaslak ? 0.6 : 1, color: C.yazi, font: 'inherit', display: 'grid', gap: 4,
            background: 'linear-gradient(135deg,rgba(76,29,149,.5),rgba(124,58,237,.35))' }}>
            <b style={{ fontSize: 16 }}>🌙 Günü Kapat</b><span style={{ color: C.soluk, fontSize: 12 }}>Ciro, stok & kapanış protokolü</span>
            <span style={{ fontSize: 12, fontWeight: 700, color: d.kapanis_var ? C.yesil : d.kapanis_merkezde ? C.mavi : C.soluk }}>
              {d.kapanis_var && dunTaslak ? '📨 Dünün kapanış formu gönderilmedi — aç' : d.kapanis_var ? '🔒 Mühürlendi' : d.kapanis_merkezde ? `📨 Merkeze gönderildi · ${d.kapanis_merkezde}` : '● 5 adım'}</span>
          </button>
        </div>
      </div>

      {/* ALT BAR (eski 58px): Ana · Gider · Not · Mesaj */}
      <div className="sp-alt">
        <button onClick={() => sekmeyeGec('ana')} style={sekme === 'ana' ? { color: C.mavi } : undefined}><span style={{ fontSize: 20, display: 'block' }}>🏠</span><span style={{ fontSize: 11 }}>Ana</span></button>
        <button onClick={() => setGiderAcik(true)}><span style={{ fontSize: 20, display: 'block' }}>💸</span><span style={{ fontSize: 11 }}>Gider</span></button>
        <button onClick={() => ac('not')}><span style={{ fontSize: 20, display: 'block' }}>📝</span><span style={{ fontSize: 11 }}>Not</span></button>
        <button onClick={() => yakinda('Mesajlar kendi basamağında açılacak')}><span style={{ fontSize: 20, display: 'block' }}>📩</span><span style={{ fontSize: 11 }}>Mesaj</span></button>
        {/* Ü-2: < 1024'te yüzen QR yerine (CSS .sp-alt-qr) — aynı büyük QR penceresi */}
        <button className="sp-alt-qr" disabled={!tabletVar || !yok.var} onClick={() => setQrBuyuk(true)}><span style={{ fontSize: 20, display: 'block' }}>📱</span><span style={{ fontSize: 11 }}>{kapali ? 'QR · yalnız çıkış' : 'QR'}</span></button>
      </div>

      {avansT && (
        <AvansTeslim t={avansT} d={d} subeId={subeId} adaylar={kisiAdaylari} kapat={() => setAvansT(null)}
          bitti={(metin, kuru) => { setAvansT(null); bittiGoster(metin, kuru); }} />
      )}
      {oyunAcik && (
        <OyunKahvesi d={d} subeId={subeId} adaylar={kisiAdaylari} kapat={() => setOyunAcik(false)}
          bitti={(metin, kuru) => { setOyunAcik(false); bittiGoster(metin, kuru); }} />
      )}
      {notAcik && (
        <MerkezNotu d={d} subeId={subeId} adaylar={kisiAdaylari} kapat={() => setNotAcik(false)}
          bitti={(metin, kuru) => { setNotAcik(false); bittiGoster(metin, kuru); }} />
      )}
      {giderAcik && (
        <AnlikGider d={d} subeId={subeId} adaylar={kisiAdaylari} kapali={kapali} kapat={() => setGiderAcik(false)}
          bitti={(metin, kuru) => { setGiderAcik(false); bittiGoster(metin, kuru); }} />
      )}

      {/* ⏱ ARA SAYIM — tam ekran (z 75), sunucu görev açınca */}
      {d.ara_sayim && <AraSayim key={d.ara_sayim.onay_id} subeId={subeId} a={d.ara_sayim} tabletVar={tabletVar} yenile={yukle} />}
      {/* 📦 MERKEZ ÜRÜN SAYIMI — tam ekran (z 75), sayılana kadar; ara sayım öncelikli; giriş kapısı (QR) önce — onay için içeride kişi gerekir */}
      {d.urun_sayim && !d.ara_sayim && !kapiAcik && !sihirbazBasari && <UrunSayim key={d.urun_sayim.onay_id} subeId={subeId} u={d.urun_sayim} tabletVar={tabletVar} yenile={yukle} />}
      {/* 🔑 AÇILIŞ ÖNCESİ KAPI (eski §1a "Personel Girişi Gerekli" — eski QR + kasa kilidi PIN'i KALKTI, yerine yeni dönen QR) */}
      {kapiAcik && (
        <div style={{ position: 'fixed', inset: 0, zIndex: 70, background: 'rgba(5,8,15,.96)', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16 }}>
          <div className="sp-kart" style={{ maxWidth: 520, width: '100%', display: 'grid', justifyItems: 'center', gap: 14, textAlign: 'center' }}>
            {tabletVar ? (<>
              <div style={{ fontSize: 40 }}>📱</div>
              <b style={{ fontSize: 22 }}>Personel Girişi Gerekli</b>
              <div style={{ color: C.soluk }}>Kasa açılışından önce bir personelin bu QR'ı kendi telefonuyla okutması gerekiyor. Personel okutunca bu ekran kendiliğinden geçer.</div>
              <TabletQR boyut={qrBoyut(320, 220, 120)} />
              <span style={{ color: C.soluk }}>⏳ Bekleniyor… · QR 60 saniyede bir değişir</span>
            </>) : (<>
              <div style={{ fontSize: 40 }}>🖥️</div>
              <b style={{ fontSize: 22 }}>Bu bilgisayar kayıtlı değil</b>
              {yok.tablet_kayitli ? (
                <div style={{ color: C.soluk, display: 'grid', gap: 8, textAlign: 'left' }}>
                  <div style={{ color: C.sari, fontWeight: 700 }}>Bu şubenin bağlı bir panel bilgisayarı VAR — ama bu tarayıcı onu tanımıyor.</div>
                  <div>Bağlantı bir kez yapılır ve <b>bağlandığı tarayıcıda</b> durur. Kontrol et:</div>
                  <div>• Dün bağladığın <b>aynı tarayıcı</b> mı (Chrome / Edge)? Aynı kullanıcı profili mi?</div>
                  <div>• <b>Gizli pencere</b> değil mi? (gizli pencere kapanınca bağlantıyı unutur)</div>
                  <div>• Adres aynı mı: <b>{window.location.host}</b></div>
                  <div>• Tarayıcıda "kapatınca verileri temizle" açık mı?</div>
                  <div>Hiçbiri değilse merkez yeni bağlantı linki üretsin (eskisi kendiliğinden geçersiz olur).</div>
                </div>
              ) : (
                <div style={{ color: C.soluk }}>QR bu bilgisayarda çıkmıyor. Merkez Personel › Telefonlar'dan bu şube için bağlantı linki üretsin; link BU tarayıcıda açılınca QR gelir.</div>
              )}
            </>)}
            {dunTaslak && <button className="sp-btn sp-ana" style={{ width: '100%' }} onClick={() => ac('kapanis')}>📨 Dünün kapanış formu gönderilmedi — bitir ve gönder</button>}
            {d.kuru && <button className="sp-btn" style={{ width: '100%' }} onClick={() => setKapiGecildi(true)}>Deneme: QR'sız geç</button>}
          </div>
        </div>
      )}

      {tabletVar && yok.var && !qrBuyuk && !kapiAcik && sekme !== 'ana' && (   /* G4: ana sayfada tek QR (kartta) */
        <div className="sp-qr-yuzen" style={{ position: 'fixed', right: 12, bottom: 70, zIndex: 40, padding: 6, borderRadius: 14, background: C.bg1, border: `1px solid ${C.cizgi}` }}>
          <TabletQR boyut={110} onClick={() => setQrBuyuk(true)} />
        </div>
      )}
      {(qrBuyuk || molaQr) && (
        <Modal baslik={molaQr ? '🍽️ Yemek Molası' : '📱 Giriş / çıkış QR'} kapat={() => { setQrBuyuk(false); setMolaQr(false); }}>
          <div style={{ display: 'grid', justifyItems: 'center', gap: 10, textAlign: 'center' }}>
            {tabletVar ? <TabletQR boyut={qrBoyut(420, 240, 80)} /> : <b>Bu bilgisayar kayıtlı değil — merkezden bağlantı iste</b>}
            <span style={{ color: C.soluk }}>{molaQr ? 'Telefonundan okut → "Yemek molası başlat" ya da "Molayı bitir". Konum doğrulamalı — şube dışından mola açılamaz.' : 'Telefonundan okut — 60 saniyede bir değişir'}</span>
          </div>
        </Modal>
      )}
      <SayiTusTakimi kapsam={kokRef} etkin={cihaz === 'dokunmatik'} />
      {anladim && (
        <div style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,.85)', zIndex: 80, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16 }}>
          <div className="sp-kart" style={{ maxWidth: 520, display: 'grid', gap: 16, textAlign: 'center', borderColor: C.kirmizi }}>
            <div style={{ fontSize: 44 }}>⛔</div>
            <b style={{ fontSize: 22 }}>{anladim}</b>
            <div style={{ color: C.soluk }}>Bu işlem kaydedilmedi.</div>
            <button className="sp-btn sp-ana" onClick={() => setAnladim(null)}>ANLADIM</button>
          </div>
        </div>
      )}
      {/* ── MODALLAR ── */}
      {sihirbazAcik && (sihirbazBasari || !kapiAcik) && (sihirbazBasari || !d.urun_sayim || d.urun_sayim.oto) && (   /* 📦 merkez sayımı açılıştan ÖNCE (Fable L4b); başlamış açılış bozulmaz */
        <AcilisSihirbazi key={d.gun} d={d} subeId={subeId} tabletVar={tabletVar} kapatilabilir={!!d.kuru}
          kapat={() => { setSihirbazElle(false); setDenemeKapandi(true); }}
          basladi={() => setSihirbazBasari(true)}
          bitti={async () => { setSihirbazElle(false); if (d.kuru) setDenemeKapandi(true); await yukle(); setSihirbazBasari(false); }} />
      )}
      {modal === 'araTeslim' && (
        <Modal baslik="💵 Ara Teslim" kapat={() => setModal(null)}>
          <b>Kime?</b>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3,1fr)', gap: 8 }}>
            {d.teslim_alanlar.map((a) => <button key={a.id} className={'sp-btn' + (f.alan === a.id ? ' sp-ana' : '')} onClick={() => setF({ ...f, alan: a.id })}>{a.ad}</button>)}
          </div>
          <label style={{ display: 'grid', gap: 6 }}><b>Tutar</b>
            <input className="sp-in" inputMode="decimal" value={f.tutar ?? ''} onChange={(e) => setF({ ...f, tutar: tutar(e.target.value) })} placeholder="0,00" /></label>
          <label style={{ display: 'grid', gap: 6 }}><b>Açıklama <span style={{ color: C.soluk, fontWeight: 400 }}>(isteğe bağlı)</span></b>
            <input className="sp-in" value={f.aciklama ?? ''} maxLength={120} onChange={(e) => setF({ ...f, aciklama: e.target.value })} placeholder="Açıklama (isteğe bağlı)" /></label>
          {/* Fable (21 Eki): 'sigara aldım' gibi harcamalar teslim yazılıyordu — kapıyı göster (kasa derinliği vermez) */}
          <div style={{ color: C.soluk, fontSize: 12 }}>Çekmeceden harcama yaptıysan <b>Anlık gider</b>'i kullan.</div>
          {kimSec('Teslim eden', true)}{/* T-1 (sim 25 Eki): kişi + PIN en üstteydi — sahip kuralı "onay işlem SONUNDA" (Ürün Aç / Fire / Gider ile aynı sıra) */}
          <button className="sp-btn sp-yesil" disabled={mesgul || !f.alan || !tutarNum(f.tutar)}
            onClick={() => gonder('ara-teslim', { personel_id: kisi, alan: f.alan, tutar: tutarNum(f.tutar), aciklama: (f.aciklama || '').trim() || null })}>✔ Teslimi Kaydet</button>
        </Modal>
      )}
      {modal === 'devir' && (
        <KasaDevri devir={devir} tabletVar={tabletVar} kapali={kapali} kapat={() => setModal(null)} yukle={yukle} iptal={devirIptal} mesgulDis={mesgul} />
      )}
      {modal === 'kapanis' && (
        <KapanisSihirbazi key={formGun || d.gun} gun={formGun || d.gun} d={d} subeId={subeId} tabletVar={tabletVar} kapat={() => setModal(null)}
          urunAcaGit={() => { setModal(null); setSekme('ac'); }}
          bitti={async () => { setModal(null); await yukle(); }} />
      )}
    </div>
  );
}
