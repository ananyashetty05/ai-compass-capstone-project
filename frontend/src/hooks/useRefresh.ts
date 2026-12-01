import { useEffect, useRef } from 'react';

/** Re-reads a view every `everyMs` and when the tab regains focus. This re-reads the stored catalogue; it does not make the data live. */
export function useRefresh(reload: () => void, everyMs = 300_000) {
  const latest = useRef(reload);
  useEffect(() => { latest.current = reload; });
  useEffect(() => {
    let last = Date.now();
    const run = () => { if (document.visibilityState === 'visible') { last = Date.now(); latest.current(); } };
    const timer = window.setInterval(run, everyMs);
    const focus = () => { if (Date.now() - last > 60_000) run(); };
    window.addEventListener('focus', focus);
    return () => { window.clearInterval(timer); window.removeEventListener('focus', focus); };
  }, [everyMs]);
}
