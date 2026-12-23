// ─────────────────────────────────────────────────────────────────────────────
// 🌱 EVVEL YENİ — KENDİ ADRESİNDE, AYRI UYGULAMA (/evvel-yeni)
//
// Sahip (2026-10-15): "Bunu kadife tasarımda değil, başka bir alanda ayrı olarak yap;
// sonra (eskiyi) tamamen kaldırsak."
// adım 185: eski Evvel tamamen kaldırıldı; bütün ekran bu uygulamadır.
// Adresler: /evvel-yeni · /evvel-yeni/<sayfa>
// ─────────────────────────────────────────────────────────────────────────────
import React, { useEffect, useRef, useState } from 'react';
import { api } from '../../utils/api';
import { MODULLER, TUM_SAYFALAR } from './moduller';
import { kabukDegiskenleri } from './tema';   // renkler TEK kaynak (T4-16)
import { IS_GRUPLARI, SorKatmani, soruOnay } from './KasaModulu';
import { izinAyarla, sayfaGorunur } from './yetki';   // 🔐 izin TEK kaynak

const OTURUM_ANAHTAR = 'evvel_oturum';   // Evvel ile aynı jeton

// Sahip: "evvel yeni yapalım" → uygulamanın adı EVVEL YENİ, adresi /evvel-yeni.
// Eski /para-izi adresi buraya yönlenir. Sol menü BÖLÜM BÖLÜM büyüyecek (Para · Tedarik · İşletme).
export const TABAN = '/evvel-yeni';
// Sahip: "kasa ve gelir ayrı; sol alanda FARKLI isimlerde olmalı" → her bölüm kendi başlığı. Liste: moduller.jsx (tek yer).

const sekmeAdresten = () => {
  const p = (window.location.pathname || '').replace(/\/+$/, '');
  if (/^\/cep(\/|$)/.test(p)) return 'cep_ana';   // F7: /cep = telefon ana sayfası (eski CepApp kalktı)
  const son = p.replace(/^\/evvel-yeni/, '').split('/').filter(Boolean).pop() || '';
  if (TUM_SAYFALAR.some((x) => x.id === son)) return son;
  // 4e (sahip 23 Eki: '/siparis' Kasam'a düşüyordu): modül adıyla gelen adres o modülün İLK sayfasına (ör. /evvel-yeni/siparis → Sipariş yönlendirme)
  const m = MODULLER.find((b) => b.mod === son);
  const ilk = m && m.sayfalar[0] && m.sayfalar[0].id;
  if (ilk) { try { window.history.replaceState(null, '', `${TABAN}/${ilk}`); } catch { /* yok */ } return ilk; }   // Opus 4e-7: adres de doğru sayfa
  return 'kasam';
};

const KABUK_CSS = `
.piapp{${kabukDegiskenleri('acik')};
  min-height:100vh;background:var(--bg);color:var(--ink);font-family:'Instrument Sans',system-ui,-apple-system,'Segoe UI',sans-serif}
@media (prefers-color-scheme: dark){.piapp{${kabukDegiskenleri('koyu')}}}
.piapp-duzen{display:grid;grid-template-columns:220px minmax(0,1fr);min-height:100vh}
.piapp-sol{background:var(--paper);border-right:1px solid var(--line);padding:18px 12px;display:flex;flex-direction:column;gap:4px;position:sticky;top:0;height:100vh;overflow:auto}
.piapp-logo{font-family:'Fraunces',Georgia,serif;font-weight:600;font-size:22px;padding:0 10px 4px}
.piapp-alt{font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--ink3);font-weight:600;padding:12px 10px 4px}
.piapp-baslik{display:flex;align-items:center;gap:10px;width:100%;border:1px solid var(--line);background:var(--bg);cursor:pointer;font:inherit;text-align:left;
  font-size:14.5px;letter-spacing:.04em;text-transform:uppercase;color:var(--ink);font-weight:800;padding:12px 12px;border-radius:11px;margin-top:8px;border-left:4px solid var(--line)}
.piapp-baslik:hover{border-color:var(--accent)}
.piapp-baslik[data-aktif="1"]{border-left-color:var(--accent);background:var(--paper)}
.piapp-baslik[aria-current="page"]{background:var(--accent);color:var(--on);border-color:var(--accent)}
.piapp-baslik[aria-expanded="true"]{border-left-color:var(--accent)}
.piapp-baslik .ikon{font-size:17px;letter-spacing:0}
.piapp-baslik .ok{display:inline-block;transition:transform .15s;font-size:11px;color:var(--ink3)}
.piapp-baslik[aria-expanded="true"] .ok{transform:rotate(90deg)}
.piapp-baslik .nokta{width:8px;height:8px;border-radius:50%;background:var(--accent)}
.piapp-sol a{display:flex;justify-content:space-between;align-items:center;gap:8px;padding:9px 10px;border-radius:9px;color:var(--ink);text-decoration:none;font-weight:600;font-size:14px}
.piapp-sol a:hover{background:var(--bg)}
.piapp-sol a[aria-current="page"]{background:var(--accent);color:var(--on)}
.piapp-sol small{display:block;font-weight:400;font-size:11.5px;color:var(--ink3)}
.piapp-sol a[aria-current="page"] small{color:var(--on);opacity:.8}
.piapp-cikis{margin-top:auto;border:0;background:none;font:inherit;font-size:13px;color:var(--ink3);text-align:left;padding:14px 10px 4px;cursor:pointer}
.piapp-cikis:hover{color:var(--ink);text-decoration:underline}
.piapp-ic{padding:12px 18px 40px;min-width:0}
/* Dar ekran (sahip: "menü bütün sayfayı kaplıyor"): üstte ☰ Menü çubuğu; menü üstte açılan katman, sayfa seçince kapanır */
.piapp-ust{display:none}
@media (max-width:820px){
  .piapp-duzen{grid-template-columns:1fr}
  .piapp-ust{display:flex;align-items:center;gap:10px;position:sticky;top:0;z-index:30;background:var(--paper);border-bottom:1px solid var(--line);padding:10px 14px}
  .piapp-ust button{font:inherit;font-weight:700;font-size:15px;padding:8px 14px;border-radius:10px;border:1px solid var(--line);background:var(--bg);color:var(--ink);cursor:pointer}
  .piapp-sol{display:none;position:fixed;inset:56px 0 0 0;z-index:40;height:auto;border-right:0;box-shadow:0 10px 30px rgba(0,0,0,.25)}
  .piapp-sol[data-acik="1"]{display:flex}
  .piapp-sol .piapp-logo{display:none}
  .piapp-ic{padding:16px !important}
}
.piapp-giris{max-width:360px;margin:12vh auto 0;background:var(--paper);border:1px solid var(--line);border-radius:14px;padding:24px;display:flex;flex-direction:column;gap:12px}
.piapp-giris h1{font-family:'Fraunces',Georgia,serif;font-weight:600;margin:0;font-size:28px}
.piapp-giris input{font:inherit;padding:10px 12px;border-radius:9px;border:1px solid var(--line);background:var(--bg);color:var(--ink)}
.piapp-giris button{font:inherit;font-weight:700;padding:11px;border-radius:9px;border:1px solid var(--accent);background:var(--accent);color:var(--on);cursor:pointer}
.piapp-toast{position:fixed;left:50%;bottom:20px;transform:translateX(-50%);background:var(--ink);color:var(--bg);padding:10px 16px;border-radius:10px;font-size:14px;z-index:200;max-width:90vw}
`;

function Giris({ onTamam }) {
  const [kadi, setKadi] = useState('');
  const [sifre, setSifre] = useState('');
  const [hata, setHata] = useState('');
  const [mesgul, setMesgul] = useState(false);
  const gir = async (e) => {
    e.preventDefault();
    setHata(''); setMesgul(true);
    try {
      const { jeton } = await api('/evvel-yeni/oturum/giris', { method: 'POST', body: { kullanici_adi: kadi.trim() || null, sifre } });
      if (!jeton) throw new Error('Giriş yapılamadı');
      try { localStorage.setItem(OTURUM_ANAHTAR, jeton); } catch { /* yut */ }
      onTamam();
    } catch (er) { setHata(er?.message || 'Giriş yapılamadı'); } finally { setMesgul(false); }
  };
  return (
    <form className="piapp-giris" onSubmit={gir}>
      <h1>Evvel Yeni</h1>
      <div style={{ color: 'var(--ink3)', fontSize: 13 }}>Evvel kullanıcı adın ve şifrenle gir.</div>
      <input id="pi-kadi" aria-label="Kullanıcı adı" placeholder="Kullanıcı adı (ortak şifreyle girişte boş bırak)" value={kadi} onChange={(e) => setKadi(e.target.value)} autoComplete="username" />
      <input id="pi-sifre" aria-label="Şifre" type="password" placeholder="Şifre" value={sifre} onChange={(e) => setSifre(e.target.value)} autoComplete="current-password" />
      {hata && <div style={{ color: 'var(--bad)', fontSize: 13 }}>{hata}</div>}
      <button type="submit" disabled={mesgul || !sifre}>{mesgul ? '…' : 'Giriş yap'}</button>
    </form>
  );
}

export default function EvvelYeniApp() {
  const [durum, setDurum] = useState('soruluyor');   // soruluyor | giris | tamam
  const [sekme, setSekme] = useState(sekmeAdresten);
  const [toast, setToast] = useState('');
  const [rozet, setRozet] = useState({});
  // 🧩 sunucuda yüklenen modüller (kapatılan / bozulan menüden kalkar). Okunamazsa hepsi gösterilir.
  const [acikMod, setAcikMod] = useState(null);
  useEffect(() => {
    if (durum !== 'tamam') return undefined;
    api('/evvel-yeni/moduller').then((d) => setAcikMod(new Set((d?.moduller || []).filter((m) => m.durum === 'yuklendi').map((m) => m.kod))))
      .catch(() => setAcikMod(null));
    return undefined;
  }, [durum]);
  // 🔐 İzin (sahip 30 Eki): /yetki/ben → menü / sayfa / düğme. Okunamazsa ekran KAPANMAZ (Codex L6: gözlemde davranış aynı kalmalı);
  // asıl engel SUNUCUDA — uygulama kipinde izinsiz istek orada 403 / 503 alır.
  const [yetki, setYetki] = useState(null);   // null = soruluyor · sunucu yanıtı
  useEffect(() => {
    if (durum !== 'tamam') return undefined;
    api('/evvel-yeni/yetki/ben').then((d) => { izinAyarla(d); setYetki(d); })
      .catch((e) => {
        if (e?.status === 403 || e?.status === 401) { izinAyarla({ hepsi: false }); setYetki({ hepsi: false, red: e.message }); return; }   // hesap kapalı / oturum yok
        izinAyarla({ hepsi: true }); setYetki({ hepsi: true, okunamadi: true });   // geçici okuma hatası: ekran kapanmaz, engel sunucuda
      });
    return undefined;
  }, [durum]);
  const GORUNUR = acikMod ? MODULLER.filter((b) => b.mod === 'kasa' || b.her_zaman || acikMod.has(b.mod)) : MODULLER;
  // 'bolum' taşıyan modülün sayfaları ana bölümün altına eklenir (her sayfa kendi modülünü bilir → kapanınca o da kalkar)
  // Codex (IS 5c): ana bölümü görünmüyorsa (ör. Tanımlar kapalı) 'bolum' taşıyan modül KENDİ başlığıyla çıkar — Sistem durumu kaybolmasın
  const anaVar = (e) => GORUNUR.some((b) => !b.bolum && b.mod === e.bolum);
  const BOLUMLER = GORUNUR.filter((b) => b.menude !== false && (!b.bolum || !anaVar(b))).map((b) => ({
    ...b, sayfalar: [...b.sayfalar.filter((x) => !x.mod || !acikMod || [].concat(x.mod).some((m) => acikMod.has(m))),
      ...(b.bolum ? [] : GORUNUR.filter((e) => e.bolum === b.mod).flatMap((e) => e.sayfalar))].filter((x) => sayfaGorunur(x.id)),
  })).filter((b) => b.sayfalar.length > 0);   // 🔐 izinsiz sayfa menüde yok; hiç sayfası kalmayan başlık da yok
  // girişte: izin varsa Kasam, yoksa Bekleyen işler, yoksa ilk izinli sayfa
  const ILK_SAYFA = ['kasam', ...IS_GRUPLARI.map((g) => g.id)].find((id) => BOLUMLER.some((b) => b.sayfalar.some((x) => x.id === id)))
    || (BOLUMLER[0] || {}).sayfalar?.[0]?.id;
  const sayfaKapali = !!yetki && !sayfaGorunur(sekme);
  useEffect(() => {   // 🔐 doğrudan adresle izinsiz sayfa → ilk izinli sayfa (Fable: yan etki render'da değil)
    if (sayfaKapali && ILK_SAYFA && ILK_SAYFA !== sekme) sekmeDegis(ILK_SAYFA);
  });   // eslint-disable-line react-hooks/exhaustive-deps
  // 🔴 ROZET (ROZET_GENELGESI.md §6 · parça 1): menü her sayfada /kasa/rozetler'den okur (Bekleyen işler ile TEK defter, aynı budama) —
  // 60 sn'de bir + sekmeye dönünce + bir işlem bitince (Kasa'nın onVeri'si). İş, YAPILDIĞI sayfada yanar; o sayfa menüde yoksa
  // (izin / modül kapalı) kendi Bekleyen işler sekmesinde. Bilgi / uyarı (açık fark dahil — sahip S3) rozet yakmaz.
  const menuSayfalari = new Set(BOLUMLER.flatMap((b) => b.sayfalar.map((x) => x.id)));
  const rozetSon = useRef(0);   // son okuma zamanı (Fable L6: art arda onVeri'de 5 sn'de bir okur)
  const rozetYukle = () => { rozetSon.current = Date.now(); return api('/evvel-yeni/kasa/rozetler').then((d) => {
    const r = {};
    (d?.rozetler || []).forEach((x) => {
      const grupSayfa = (IS_GRUPLARI.find((g) => g.grup === x.grup) || IS_GRUPLARI[0]).id;
      const hedef = x.sayfa && menuSayfalari.has(x.sayfa) ? x.sayfa : grupSayfa;
      const o = r[hedef] || { n: 0, kirmizi: false };
      r[hedef] = { n: o.n + (x.adet || 1), kirmizi: o.kirmizi || x.renk === 'kirmizi' };
    });
    setRozet(r);
  }).catch(() => { /* okunamazsa eski rozet kalır (hata ≠ 0 — R5) */ }); };
  const rozetRef = useRef(rozetYukle);
  rozetRef.current = rozetYukle;   // aralık her zaman GÜNCEL menüyü (izin değişince) kullanır — Fable L6 bayat kapanış
  // Kasa'da işlem / yenileme bitti → rozet tazelenir. 5 sn içinde ikinci işlem (art arda teslim onayı) ATLANMAZ, 5 sn dolunca
  // bir kez okunur (Fable L6 2. tur: atlanınca rozet 60 sn bayat kalıyordu — R2 "iş kapanınca rozet hemen düşer")
  const rozetBekleyen = useRef(null);
  const veriGeldi = () => {
    const kalan = 5000 - (Date.now() - rozetSon.current);
    if (kalan <= 0) rozetYukle();
    else if (!rozetBekleyen.current) rozetBekleyen.current = setTimeout(() => { rozetBekleyen.current = null; rozetRef.current(); }, kalan);
  };
  useEffect(() => {
    if (durum !== 'tamam' || !yetki) return undefined;
    rozetRef.current();
    const t = setInterval(() => { if (document.visibilityState !== 'hidden') rozetRef.current(); }, 60000);   // gizli sekmede okumaz
    const gor = () => { if (document.visibilityState === 'visible') rozetRef.current(); };
    document.addEventListener('visibilitychange', gor);
    return () => { clearInterval(t); clearTimeout(rozetBekleyen.current); rozetBekleyen.current = null; document.removeEventListener('visibilitychange', gor); };
  }, [durum, yetki]);
  const rozetStil = (kirmizi, buyuk) => ({ background: kirmizi ? 'var(--bad)' : 'var(--warn)', color: 'var(--on)', borderRadius: 999,
    padding: buyuk ? '0 8px' : '0 7px', fontSize: buyuk ? 12 : 11.5, fontWeight: 700, letterSpacing: 0 });

  useEffect(() => {
    document.title = 'Evvel Yeni';
    let jeton = null;
    try { jeton = localStorage.getItem(OTURUM_ANAHTAR); } catch { /* yut */ }
    if (!jeton) { setDurum('giris'); return; }
    api('/evvel-yeni/oturum/durum')
      .then((d) => setDurum(d?.gecerli ? 'tamam' : 'giris'))
      .catch(() => setDurum('ulasilamadi'));   // bağlantı hatası ≠ oturum bitti: şifre istenmez
  }, []);
  useEffect(() => {
    const f = () => setSekme(sekmeAdresten());
    window.addEventListener('popstate', f);
    return () => window.removeEventListener('popstate', f);
  }, []);
  useEffect(() => {
    if (!toast) return undefined;
    const t = setTimeout(() => setToast(''), 3500);
    return () => clearTimeout(t);
  }, [toast]);

  const [menuAcik, setMenuAcik] = useState(false);   // dar ekranda menü katmanı
  const [acik, setAcik] = useState(() => { try { return JSON.parse(localStorage.getItem('evvel_yeni_menu_acik') || '[]').slice(0, 1); } catch { return []; } });
  // Sahip (2026-10-16): "bir başlığı açınca diğeri kapansın" → aynı anda TEK başlık açık
  const bolumAc = (ad) => setAcik((a) => {
    const y = a.includes(ad) ? [] : [ad];
    try { localStorage.setItem('evvel_yeni_menu_acik', JSON.stringify(y)); } catch { /* yut */ }
    return y;
  });

  const cikis = async () => {
    if (!(await soruOnay('Bu bilgisayardan çıkış yapılsın mı?', 'Evet, çık'))) return;
    try { localStorage.removeItem(OTURUM_ANAHTAR); } catch { /* yut */ }
    window.location.assign(TABAN);
  };

  const sekmeDegis = (k) => {
    const yol = k === 'kasam' ? TABAN : `${TABAN}/${k}`;
    if (window.location.pathname !== yol) window.history.pushState(null, '', yol);
    setSekme(k);
  };

  return (
    <div className="piapp">
      <style>{KABUK_CSS}</style>
      <SorKatmani />
      {durum === 'soruluyor' && <div style={{ padding: 40, color: 'var(--ink3)' }}>Evvel Yeni açılıyor…</div>}
      {durum === 'ulasilamadi' && <div style={{ padding: 40 }}>Sunucuya ulaşılamadı. <button type="button" onClick={() => window.location.reload()}>Yeniden dene</button></div>}
      {durum === 'giris' && <Giris onTamam={() => setDurum('tamam')} />}
      {durum === 'tamam' && (
        <div className="piapp-duzen">
          <div className="piapp-ust">
            <button type="button" onClick={() => setMenuAcik((x) => !x)} aria-expanded={menuAcik}>{menuAcik ? '✕ Kapat' : '☰ Menü'}</button>
            <b style={{ fontFamily: "'Fraunces',Georgia,serif", fontSize: 18 }}>Evvel Yeni</b>
            <span style={{ marginLeft: 'auto', fontSize: 13, color: 'var(--ink3)' }}>{(TUM_SAYFALAR.find((x) => x.id === sekme) || {}).ad}</span>
          </div>
          {/* SOL MENÜ — sahip: "solda bulunan alanlarda rahatlıkla kurgu yapabileceğiz".
              Yeni konu = yeni satır; bir sayfaya sıkıştırılmaz. Yalnız ÇALIŞAN alanlar listelenir. */}
          <nav className="piapp-sol" data-acik={menuAcik ? '1' : '0'} aria-label="Evvel Yeni bölümleri">
            <div className="piapp-logo">Evvel Yeni</div>

            {BOLUMLER.map((b) => {
              // Sahip (2026-10-16): "ana başlıklar açılır kapanır; tıklayınca aşağı doğru açılsın, basmadıkça kapalı dursun"
              const ac = acik.includes(b.ad);
              const aktif = b.sayfalar.some((m) => m.id === sekme);
              // başlık = alt sayfalarının toplamı, gecikme baskın. R7: aynı iş iki başlıkta SAYILMAZ — kendi sayfası olan iş yalnız orada
              // yanar, Bekleyen işler sekmesine düşmez (rozetYukle tek hedef); böylece Bekleyen işler başlığı yalnız sayfası olmayan
              // işleri (Kasa kapanış onayı gibi) toplar — kapalı menüde de görünür, gözden kaçmaz (sim 2 Kas)
              const rozetTop = b.sayfalar.reduce((t, m) => t + ((rozet[m.id] || {}).n || 0), 0);
              const rozetKirmizi = b.sayfalar.some((m) => (rozet[m.id] || {}).kirmizi);
              return (<React.Fragment key={b.ad}>
              {/* Sahip: "altında başka başlık yoksa (Şube kazancı gibi) basınca alta açmak yerine DİREKT açılsın" */}
              <button type="button" className="piapp-baslik" aria-expanded={b.sayfalar.length > 1 ? ac : undefined} data-aktif={aktif ? '1' : '0'}
                aria-current={b.sayfalar.length === 1 && aktif ? 'page' : undefined}
                onClick={() => {
                  if (b.sayfalar.length === 1) { sekmeDegis(b.sayfalar[0].id); setMenuAcik(false); setAcik([]); }
                  else bolumAc(b.ad);
                }}>
                <span className="ikon" aria-hidden="true">{b.ikon}</span><span style={{ flex: 1 }}>{b.ad}</span>{b.sayfalar.length > 1 && <span className="ok">▶</span>}
                {aktif && !ac && b.sayfalar.length > 1 && <span className="nokta" title="Açık sayfa bu bölümde" />}
                {!ac && rozetTop > 0 && <span style={rozetStil(rozetKirmizi)} title={rozetKirmizi ? 'gecikmiş iş var' : 'bekleyen iş'}>{rozetKirmizi ? '! ' : ''}{rozetTop}</span>}
              </button>
              {ac && b.sayfalar.length > 1 && b.sayfalar.map((m) => (
              <a key={m.id} href={m.id === 'kasam' ? TABAN : `${TABAN}/${m.id}`} aria-current={sekme === m.id ? 'page' : undefined}
                onClick={(e) => { e.preventDefault(); sekmeDegis(m.id); setMenuAcik(false); }}>
                <span>{m.ad}<small>{m.alt}</small></span>
                {(rozet[m.id] || {}).n ? <span style={rozetStil(rozet[m.id].kirmizi, true)} title={rozet[m.id].kirmizi ? 'gecikmiş iş var' : 'bekleyen iş'}>{rozet[m.id].kirmizi ? '! ' : ''}{rozet[m.id].n}</span> : null}
              </a>
            ))}</React.Fragment>);
            })}
            <button type="button" className="piapp-cikis" onClick={cikis}>Çıkış yap</button>
          </nav>
          <main className="piapp-ic">
            {(() => {
              if (!yetki) return <div style={{ padding: 24, color: 'var(--ink3)' }}>İzinler okunuyor…</div>;
              if (sayfaKapali) {
                if (ILK_SAYFA && ILK_SAYFA !== sekme) return null;   // yönlendirme etkide
                return <div style={{ padding: 24, fontSize: 15 }}>🔐 {yetki.red || 'Bu hesaba açılmış ekran yok'} — merkeze sor.</div>;
              }
              const sy = TUM_SAYFALAR.find((x) => x.id === sekme);
              const mb = sy && GORUNUR.find((b) => b.mod === sy.mod);
              if (sy && !mb && MODULLER.some((b) => b.mod === sy.mod)) {   // B59: kapalı modülün adresi — iskelet/teknik hata yerine açık söz
                const ad = (MODULLER.find((b) => b.mod === sy.mod) || {}).ad || sy.ad;
                return <div style={{ padding: 24, fontSize: 15 }}>🔌 <b>{ad}</b> modülü şu an kapalı — bu sayfa kullanılamaz.</div>;
              }
              return (mb || MODULLER[0]).g(sekme, { onToast: setToast, onSekme: sekmeDegis, onVeri: veriGeldi });
            })()}
          </main>
        </div>
      )}
      {toast && <div className="piapp-toast" role="status">{toast}</div>}
    </div>
  );
}
