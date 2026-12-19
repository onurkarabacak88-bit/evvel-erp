// ⎋ ESC YIĞINI (adım 182 · Codex P2-2): açık pencere / çekmeceler AÇILIŞ sırasıyla tek yığında; Esc yalnız EN SON açılanı kapatır.
// DOM sırası görsel sırayı göstermiyordu (Çekmece z 96, Pencere z 60): çekmeceden açılan pencerede Esc ikisini birden kapatıyordu.
// sor() katmanı (KasaModulu SorKatmani) yakalama evresinde durdurur — o her zaman önce kapanır; bu yığına girmez.
import { useEffect, useRef } from 'react';

const yigin = [];

export function useEscKapat(acik, kapat) {
  const son = useRef(kapat);
  son.current = kapat;
  useEffect(() => {
    if (!acik) return undefined;
    const kimlik = {};
    yigin.push(kimlik);
    const f = (e) => { if (e.key === 'Escape' && yigin[yigin.length - 1] === kimlik) son.current?.(); };
    window.addEventListener('keydown', f);
    return () => {
      window.removeEventListener('keydown', f);
      const i = yigin.indexOf(kimlik);
      if (i >= 0) yigin.splice(i, 1);
    };
  }, [acik]);
}

export const escYiginBoyu = () => yigin.length;   // yalnız test
