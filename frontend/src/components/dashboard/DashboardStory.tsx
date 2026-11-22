import { useEffect, useRef, useState } from 'react';

interface Chapter { label: string; }

const REDUCED = '(prefers-reduced-motion: reduce)';

/**
 * Scroll-driven background for the dashboard ("scrollytelling").
 *
 * Purely decorative and behind the content: a drifting aurora that shifts
 * colour from chapter to chapter, a routing path that draws itself with a
 * travelling node as you scroll, and a slim chapter rail. One passive scroll
 * listener feeds a single rAF loop that eases toward the target position and
 * only writes CSS variables / SVG attributes — no React re-render per frame.
 * Reduced-motion users get the static layer and a working chapter rail.
 */
export function DashboardStory() {
  const layerRef = useRef<HTMLDivElement>(null);
  const pathRef = useRef<SVGPathElement>(null);
  const trailRef = useRef<SVGPathElement>(null);
  const dotRef = useRef<SVGGElement>(null);
  const glowRef = useRef<SVGPathElement>(null);
  const rebuildRef = useRef<(() => void) | undefined>(undefined);
  const tailPathRef = useRef<SVGPathElement>(null);
  const wpRef = useRef<SVGGElement>(null);
  const railFillRef = useRef<HTMLSpanElement>(null);
  const [chapters, setChapters] = useState<Chapter[]>([]);
  const [active, setActive] = useState(0);

  useEffect(() => {
    const layer = layerRef.current;
    const host = layer?.parentElement;
    if (!layer || !host) return;
    const reduced = window.matchMedia(REDUCED).matches || document.documentElement.dataset.reducedMotion === 'true';

    const getChapters = () => Array.from(host.children).filter((n): n is HTMLElement => n instanceof HTMLElement && !n.hasAttribute('data-story-skip'));
    let els = getChapters();
    const labelOf = (el: HTMLElement) => {
      const h = el.querySelector('h1, h2, h3');
      return (h?.textContent ?? '').trim();
    };
    const syncChapters = () => {
      els = getChapters();
      setChapters(els.map((el, i) => ({ label: labelOf(el) || `Section ${i + 1}` })));
    };
    syncChapters();
    const mo = new MutationObserver(syncChapters);
    mo.observe(host, { childList: true });

    let w = window.innerWidth;
    let h = window.innerHeight;
    let len = 0;
    let wp: number[] = [];
    const buildPath = () => {
      w = window.innerWidth; h = window.innerHeight;
      const d = `M ${w * 0.05} -30 C ${w * 0.5} ${h * 0.06}, ${w * 0.98} ${h * 0.1}, ${w * 0.78} ${h * 0.27} S ${w * 0.02} ${h * 0.34}, ${w * 0.2} ${h * 0.5} S ${w * 0.96} ${h * 0.56}, ${w * 0.72} ${h * 0.72} S ${w * 0.1} ${h * 0.8}, ${w * 0.46} ${h * 0.92} S ${w * 0.92} ${h * 1.0}, ${w * 0.95} ${h + 30}`;
      for (const r of [pathRef, trailRef, glowRef, tailPathRef]) r.current?.setAttribute('d', d);
      len = pathRef.current?.getTotalLength() ?? 0;
      for (const r of [trailRef, glowRef]) if (r.current) r.current.style.strokeDasharray = `${len}`;
      wp = [];
      const g = wpRef.current;
      if (g && len) {
        const n = g.children.length;
        for (let i = 0; i < n; i += 1) {
          const f = n === 1 ? 0 : i / (n - 1);
          wp.push(f);
          const pt = pathRef.current!.getPointAtLength(len * Math.min(0.985, Math.max(0.015, f)));
          g.children[i].setAttribute('transform', `translate(${pt.x.toFixed(1)} ${pt.y.toFixed(1)})`);
        }
      }
      lastOn = -1;
    };
    let lastOn = -1;
    buildPath();
    rebuildRef.current = buildPath;

    let target = 0;   // 0..1 page progress
    let cur = 0;      // eased value
    let targetY = 0; let curY = 0;
    let raf = 0;
    let lastActive = -1;

    const readScroll = () => {
      const se = document.scrollingElement ?? document.documentElement;
      const max = Math.max(1, se.scrollHeight - window.innerHeight);
      targetY = se.scrollTop;
      target = Math.min(1, Math.max(0, targetY / max));
    };

    let vel = 0;
    const paint = () => {
      layer.style.setProperty('--p', cur.toFixed(4));
      layer.style.setProperty('--y', curY.toFixed(1));
      host.style.setProperty('--v', vel.toFixed(3));
      if (railFillRef.current) railFillRef.current.style.transform = `scaleY(${cur.toFixed(4)})`;
      if (len) {
        const pos = len * cur;
        const off = `${len * (1 - cur)}`;
        if (trailRef.current) trailRef.current.style.strokeDashoffset = off;
        if (glowRef.current) glowRef.current.style.strokeDashoffset = off;
        const pt = pathRef.current!.getPointAtLength(pos);
        const tf = `translate(${pt.x.toFixed(1)} ${pt.y.toFixed(1)})`;
        dotRef.current?.setAttribute('transform', tf);
        // comet tail: a bright segment ending at the node, stretching with scroll speed
        const tail = Math.min(pos, 90 + vel * 520);
        const tp = tailPathRef.current;
        if (tp) { tp.style.strokeDasharray = `${tail} ${len + 400}`; tp.style.strokeDashoffset = `${tail - pos}`; }
        // waypoints light up as the node passes them
        let on = -1;
        for (let i = 0; i < wp.length; i += 1) if (cur >= wp[i] - 0.004) on = i;
        if (on !== lastOn && wpRef.current) {
          lastOn = on;
          for (let i = 0; i < wpRef.current.children.length; i += 1) wpRef.current.children[i].toggleAttribute('data-on', i <= on);
        }
      }
      // active chapter: last section whose top has crossed 38% of the viewport
      let idx = 0;
      const line = h * 0.38;
      for (let i = 0; i < els.length; i += 1) { if (els[i].getBoundingClientRect().top <= line) idx = i; }
      if (idx !== lastActive) {
        lastActive = idx;
        layer.dataset.ch = String(idx % 4);
        setActive(idx);
      }
    };

    const tick = () => {
      const k = 0.17;
      const prev = cur;
      cur += (target - cur) * k; curY += (targetY - curY) * k;
      // smoothed scroll speed (0..1) — drives tail length and glow
      vel += (Math.min(1, Math.abs(cur - prev) * 90) - vel) * 0.18;
      const settled = Math.abs(target - cur) < 0.0004 && Math.abs(targetY - curY) < 0.4 && vel < 0.01;
      if (settled) { cur = target; curY = targetY; vel = 0; }
      paint();
      raf = settled ? 0 : requestAnimationFrame(tick);
    };
    const kick = () => { readScroll(); if (reduced) { cur = target; curY = targetY; paint(); return; } if (!raf) raf = requestAnimationFrame(tick); };
    const onResize = () => { buildPath(); kick(); };

    kick();
    window.addEventListener('scroll', kick, { passive: true });
    window.addEventListener('resize', onResize, { passive: true });
    return () => {
      window.removeEventListener('scroll', kick);
      window.removeEventListener('resize', onResize);
      mo.disconnect();
      if (raf) cancelAnimationFrame(raf);
    };
  }, []);

  useEffect(() => {
    rebuildRef.current?.();
    window.dispatchEvent(new Event('scroll'));
  }, [chapters.length]);

  const jump = (i: number) => {
    const host = layerRef.current?.parentElement;
    const kids = host ? Array.from(host.children).filter((n) => !n.hasAttribute('data-story-skip')) : [];
    kids[i]?.scrollIntoView({ behavior: window.matchMedia(REDUCED).matches ? 'auto' : 'smooth', block: 'start' });
  };

  return (
    <>
      <div className="dsty-layer" ref={layerRef} data-ch="0" data-story-skip="" aria-hidden="true">
        <i className="dsty-blob dsty-blob--a" />
        <i className="dsty-blob dsty-blob--b" />
        <i className="dsty-blob dsty-blob--c" />
        <i className="dsty-grid" />
        <svg className="dsty-route" width="100%" height="100%">
          <defs>
            <linearGradient id="dsty-grad" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="0" y2="100%">
              <stop offset="0" style={{ stopColor: 'var(--sc1)' }} />
              <stop offset="0.55" style={{ stopColor: 'var(--sc2)' }} />
              <stop offset="1" style={{ stopColor: 'var(--sc1)' }} />
            </linearGradient>
          </defs>
          <path ref={pathRef} className="dsty-route-base" fill="none" />
          <path ref={glowRef} className="dsty-route-glow" fill="none" />
          <path ref={trailRef} className="dsty-route-trail" fill="none" />
          <g ref={wpRef} className="dsty-wps">
            {chapters.map((c, i) => (
              <g key={`${i}-${c.label}`} className="dsty-wp"><circle className="dsty-wp-ring" r="11" /><circle className="dsty-wp-core" r="4" /></g>
            ))}
          </g>
        </svg>
      </div>
      <svg className="dsty-comet" data-story-skip="" aria-hidden="true" width="100%" height="100%">
        <path ref={tailPathRef} className="dsty-comet-tail" fill="none" />
        <g ref={dotRef}>
          <circle className="dsty-dot-pulse" r="12" />
          <circle className="dsty-dot-halo" r="14" />
          <circle className="dsty-dot" r="4.5" />
        </g>
      </svg>
      {chapters.length > 1 ? (
        <nav className="dsty-rail" data-story-skip="" aria-label="Dashboard sections">
          <span className="dsty-rail-line"><span ref={railFillRef} /></span>
          {chapters.map((c, i) => (
            <button key={`${i}-${c.label}`} type="button" className="dsty-rail-dot" data-active={i === active ? 'true' : undefined} aria-label={`Jump to ${c.label}`} aria-current={i === active ? 'true' : undefined} onClick={() => jump(i)}>
              <span className="dsty-rail-tip">{c.label}</span>
            </button>
          ))}
        </nav>
      ) : null}
    </>
  );
}
