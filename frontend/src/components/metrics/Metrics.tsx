/**
 * The one way a model's metrics are shown. Every value, unit, source, date, status and reason comes from the backend's metric record; nothing here is
 * calculated or filled in. A metric without a value says why, and never looks like a zero or a score.
 */
import { PRICING_CLASS, hasValue, shortText } from '../../utils/metrics';
import type { ModelMetrics, MetricOffering } from '../../types';

export function MetricCell({ metrics, k }: { metrics: ModelMetrics | null | undefined; k: string }) {
  const m = metrics?.metrics[k];
  if (!m) return <span className="mx-none">Not loaded</span>;
  const title = [m.note, m.source ? `Source: ${m.source}` : null, m.verified_at ? `Verified ${m.verified_at}` : null].filter(Boolean).join(' · ');
  return (
    <span className="mx-cell" data-status={m.status} title={title || undefined}>
      <span className={hasValue(m) ? 'mx-cell-value' : 'mx-none'}>{shortText(m)}</span>
      {m.status === 'stale' ? <em className="mx-tag" data-status="stale">Out of date</em> : null}
    </span>
  );
}

const money = (v: number | null) => (v === null ? '—' : `$${v.toFixed(7).replace(/\.?0+$/, '')}`);

/** Every provider offering's own price. A price belongs to its provider and is never merged into one universal figure. */
export function OfferingTable({ offerings }: { offerings: MetricOffering[] }) {
  if (!offerings.length) return null;
  return (
    <div className="mx-tw mx-table-wrap" role="region" aria-label="Prices by provider offering" tabIndex={0}>
      <table className="mx-t mx-t--offer mx-table">
        <caption>Every provider offering, in US dollars per 1K tokens</caption>
        <thead><tr><th scope="col">Provider offering</th><th scope="col" className="num">Input</th><th scope="col" className="num">Output</th><th scope="col" className="num">Cache read</th><th scope="col" className="num">Cache write</th><th scope="col">Verified</th></tr></thead>
        <tbody>
          {offerings.map((o) => (
            <tr key={`${o.source}-${o.route_id ?? 'family'}-${o.route_kind}`}>
              <th scope="row">{o.label}<small>{PRICING_CLASS[o.pricing_class]} · {o.route_id ?? o.basis}{o.route_kind !== 'standard' ? ` · ${o.route_kind} route` : ''}{o.note ? ` · ${o.note}` : ''}</small></th>
              <td className="num" data-label="Input">{money(o.input_per_1k)}</td><td className="num" data-label="Output">{money(o.output_per_1k)}</td><td className="num" data-label="Cache read">{money(o.cached_input_per_1k)}</td><td className="num" data-label="Cache write">{money(o.cache_write_per_1k ?? null)}</td>
              <td data-label="Verified">{o.verified_at ?? 'No date'}{o.freshness === 'stale' ? <em className="mx-tag" data-status="stale">Out of date</em> : null}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
