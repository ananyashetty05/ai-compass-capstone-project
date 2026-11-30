import { useEffect, useRef, useState } from 'react';
import { ArrowRight, Clock3, Layers, SlidersHorizontal, Trophy, Zap } from 'lucide-react';
import { Link } from 'react-router-dom';
import { timeAgo } from './insights';
import { groupLabel } from '../../utils/domain';
import type { RoutingHistoryEntry, RoutingPreferences } from '../../types';

/** Counts a number up once it is first available (visual only; instant when motion is reduced). */
function CountUp({ value }: { value: number | null }) {
  const [shown, setShown] = useState(0);
  const from = useRef(0);
  useEffect(() => {
    if (value === null) return;
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches
      || document.documentElement.dataset.reducedMotion === 'true';
    if (reduce) { setShown(value); return; }
    const start = performance.now();
    const base = from.current;
    let raf = 0;
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / 900);
      const eased = 1 - Math.pow(1 - t, 4);
      setShown(Math.round(base + (value - base) * eased));
      if (t < 1) raf = requestAnimationFrame(tick); else from.current = value;
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value]);
  return <>{value === null ? '—' : shown}</>;
}

const OBJECTIVES: { key: keyof RoutingPreferences; label: string }[] = [
  { key: 'quality', label: 'Quality' },
  { key: 'cost', label: 'Cost' },
  { key: 'latency', label: 'Latency' },
  { key: 'reliability', label: 'Reliability' },
  { key: 'risk', label: 'Risk / Privacy' },
];

export interface WelcomeInsightsProps {
  group: string | undefined;
  preferences: RoutingPreferences | undefined;
  familiarity?: string;
  customized: boolean;
  entries: RoutingHistoryEntry[];
  historyKnown: boolean;
  sessionQuery: { query: string; model: string } | null;
  models: number | null;
  comparisonReady: number | null;
  providersReady: number | null;
  providersTotal: number | null;
}

export function WelcomeInsights(props: WelcomeInsightsProps) {
  const { familiarity, group, preferences, customized, entries, historyKnown, sessionQuery, models, comparisonReady, providersReady, providersTotal } = props;

  const total = preferences ? OBJECTIVES.reduce((sum, o) => sum + (preferences[o.key] ?? 0), 0) : 0;
  const weights = OBJECTIVES.map((o) => ({ ...o, pct: total > 0 && preferences ? Math.round(((preferences[o.key] ?? 0) / total) * 100) : 0 }));
  const top = weights.length ? weights.reduce((a, b) => (b.pct > a.pct ? b : a)) : null;

  const readyPct = models && comparisonReady !== null ? Math.round((comparisonReady / models) * 100) : null;
  const last = entries[0];
  const counts = new Map<string, number>();
  entries.forEach((e) => counts.set(e.final_model_name, (counts.get(e.final_model_name) ?? 0) + 1));
  const favourite = [...counts.entries()].sort((a, b) => b[1] - a[1])[0];
  const routeCount = historyKnown ? entries.length : sessionQuery ? 1 : null;

  return (
    <div className="dw-insights">
      <article className="dw-card dw-card--prefs">
        <header><span className="dw-ico"><SlidersHorizontal aria-hidden="true" /></span><h3>Your routing priorities</h3>
          <Link to="/profile" className="dw-more" aria-label="Edit routing priorities">Edit <ArrowRight aria-hidden="true" /></Link></header>
        <ul className="dw-bars">
          {weights.map((w, i) => (
            <li key={w.key} style={{ ['--i' as string]: i, ['--w' as string]: `${w.pct}%` }} data-top={top?.key === w.key && total > 0 ? 'true' : undefined}>
              <span>{w.label}</span><i aria-hidden="true"><b /></i><em>{w.pct}%</em>
            </li>
          ))}
        </ul>
        <p className="dw-foot">{groupLabel(group)} · {customized ? 'Custom priorities' : 'Group defaults'}{top && total > 0 ? ` · leads with ${top.label.toLowerCase()}` : ''}{familiarity ? ` · familiarity: ${familiarity}` : ''}</p>
      </article>

      <article className="dw-card dw-card--activity">
        <header><span className="dw-ico"><Zap aria-hidden="true" /></span><h3>Your routing activity</h3></header>
        <div className="dw-metrics">
          <div><strong><CountUp value={routeCount} /></strong><span>{historyKnown ? 'Routes recorded' : 'This session'}</span></div>
          <div><strong className="dw-fav" title={favourite?.[0]}>{favourite ? favourite[0] : '—'}</strong><span><Trophy aria-hidden="true" /> {favourite && entries.length > 1 ? `Most routed · ${favourite[1]}×` : 'Most routed'}</span></div>
        </div>
        {last ? (
          <div className="dw-last"><Clock3 aria-hidden="true" /><span><strong>{last.query_summary}</strong><small>{last.final_model_name} · {timeAgo(last.timestamp) ?? 'recently'}</small></span></div>
        ) : sessionQuery ? (
          <Link to="/explanation" className="dw-last dw-last--link"><Clock3 aria-hidden="true" /><span><strong>{sessionQuery.query}</strong><small>{sessionQuery.model} · this session</small></span><ArrowRight aria-hidden="true" /></Link>
        ) : (
          <Link to="/route" className="dw-last dw-last--link"><Clock3 aria-hidden="true" /><span><strong>No routing yet</strong><small>Run your first query to see it here</small></span><ArrowRight aria-hidden="true" /></Link>
        )}
      </article>

      <article className="dw-card dw-card--eco">
        <header><span className="dw-ico"><Layers aria-hidden="true" /></span><h3>Model pool snapshot</h3>
          <Link to="/models" className="dw-more" aria-label="Open the model pool">Open <ArrowRight aria-hidden="true" /></Link></header>
        {readyPct !== null ? (
          <div className="dw-ready" style={{ ['--w' as string]: `${readyPct}%` }}>
            <span><strong><CountUp value={readyPct} />%</strong> of the pool can be compared right now</span>
            <i aria-hidden="true"><b /></i>
          </div>
        ) : null}
        <div className="dw-stats">
          <div><strong><CountUp value={models} /></strong><span>Registered</span></div>
          <div><strong><CountUp value={comparisonReady} /></strong><span>Comparison-ready</span></div>
          <div><strong><CountUp value={providersReady} />{providersTotal ? <small>/{providersTotal}</small> : null}</strong><span>Providers ready</span></div>
        </div>
      </article>
    </div>
  );
}
