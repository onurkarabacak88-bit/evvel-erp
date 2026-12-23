import { useCallback, useEffect, useRef, useState } from 'react';

/** Yarım kalan form bu tarayıcıda durur (sayfa yenilense / kapansa da). Kaydedince temizle() çağrılır.
 *  const [deger, setDeger, temizle] = useTaslak('depo_sayim', {}); — en çok 24 saat saklanır. */
export function useTaslak(anahtar, bos, saat = 24) {
  const k = `ey_taslak:${anahtar}`;
  const bosRef = useRef(bos);
  const oku = useCallback(() => {
    try {
      const x = JSON.parse(window.localStorage.getItem(k) || 'null');
      return x && Date.now() - x.t < saat * 3600e3 ? x.v : bosRef.current;
    } catch { return bosRef.current; }
  }, [k, saat]);
  const [v, setV] = useState(oku);
  useEffect(() => {
    try {
      const dolu = v && (typeof v === 'object' ? Object.keys(v).length : String(v).trim());
      if (dolu) window.localStorage.setItem(k, JSON.stringify({ t: Date.now(), v })); else window.localStorage.removeItem(k);
    } catch { /* gizli pencere: taslaksız çalışır */ }
  }, [k, v]);
  const temizle = useCallback(() => setV(bosRef.current), []);
  return [v, setV, temizle];
}
