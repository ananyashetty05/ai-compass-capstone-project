/**
 * The metrics window of one model: a six-tile overview, then one aligned table per kind of evidence, then every gap with its reason in one place.
 * Presentation only. Values, units, sources, dates, statuses and reasons come from the backend's metric record; a missing value is never drawn as zero.
 */
import { Check, ExternalLink, HelpCircle, X } from 'lucide-react';
import { humanizeToken } from '../../utils/format';
import { FACT_LABEL, USE_LABEL, capabilityLabel, hasValue, overviewOf, planColumns, planRows, sourceName } from '../../utils/metrics';
import type { ModelMetric, ModelMetrics, TaskResult } from '../../types';
import { OfferingTable } from './Metrics';

const safeUrl = (u: string | null | undefined) => (u && /^https:\/\//i.test(u) ? u : null);

function UseTag({ use }: { use: string }) {
  return <span className="mx-tag" data-use={use}>{USE_LABEL[use] ?? use}</span>;
}

function Source({ text, url }: { text: string | null; url: string | null }) {
  const link = safeUrl(url) ?? safeUrl(text);
  const name = sourceName(text, url);
  return link ? <a href={link} target="_blank" rel="noopener noreferrer">{name}<ExternalLink aria-hidden="true" /></a> : <>{name}</>;
}

const dated = (m: ModelMetric) => (m.verified_at ? `Verified ${m.verified_at}` : m.source === 'AI Compass telemetry' ? 'Live measurement window'
  : m.note?.match(/Catalogue record updated \d{4}-\d{2}-\d{2}/)?.[0] ?? 'No verification date');

function Section({ title, objective, children }: { title: string; objective: string; children: React.ReactNode }) {
  return (
    <section className="mx-sec" aria-label={title}>
      <header className="mx-sec-head"><h3>{title}</h3><span>Router objective: {objective}</span></header>
      {children}
    </section>
  );
}

function Overview({ metrics }: { metrics: ModelMetrics }) {
  return (
    <ul className="mx-over" aria-label="Six metrics at a glance">
      {overviewOf(metrics).map((t) => (
        <li key={t.key} data-empty={t.empty || undefined}>
          <p className="mx-over-name">{t.label}</p>
          <div className="mx-over-lines">{t.lines.map((l) => <p key={`${l.name ?? ''}-${l.text}`}>{l.name ? <span>{l.name}</span> : null}<strong>{l.text}</strong></p>)}</div>
          {t.sub ? <p className="mx-over-sub">{t.sub}</p> : null}
          <UseTag use={t.use} />
        </li>
      ))}
    </ul>
  );
}

/** One row per measure: what it is, the value, where it came from, and how the router may use it. */
function MeasureTable({ items, label }: { items: ModelMetric[]; label: string }) {
  return (
    <div className="mx-tw">
      <table className="mx-t mx-t--measure" aria-label={label}>
        <thead><tr><th scope="col">Measure</th><th scope="col">Value</th><th scope="col">Source</th><th scope="col">Router use</th></tr></thead>
        <tbody>
          {items.map((m) => (
            <tr key={m.key} data-metric={m.key}>
              <th scope="row">
                {m.label}
                {m.note || m.method ? (
                  <details className="mx-more"><summary>What this means<span className="sr-only"> for {m.label}</span></summary>{m.note ? <p>{m.note}</p> : null}{m.method ? <p>Method: {m.method}</p> : null}</details>
                ) : null}
              </th>
              <td data-label="Value" className="mx-t-value">{m.key === 'access' ? m.display.split(/(?::|\.) /)[0] : m.display}</td>
              <td data-label="Source"><span><Source text={m.offering ?? m.source} url={m.url} /></span><small>{dated(m)}</small></td>
              <td data-label="Router use"><UseTag use={m.use} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function TaskTable({ results }: { results: TaskResult[] }) {
  return (
    <>
      <div className="mx-tw">
        <table className="mx-t mx-t--task" aria-label="Task success rate by benchmark">
          <thead><tr><th scope="col">Task</th><th scope="col">Success rate</th><th scope="col">Benchmark</th><th scope="col">Test details</th><th scope="col">Router use</th></tr></thead>
          <tbody>
            {results.map((r) => (
              <tr key={`${r.scope}-${r.source}-${r.setting}-${r.value}-${r.verified_at}`}>
                <th scope="row">{humanizeToken(r.scope)}</th>
                <td data-label="Success rate">
                  <span className="mx-rate"><strong>{r.display}</strong>{r.value === null ? null : <span className="mx-bar" aria-hidden="true"><span style={{ width: `${r.value * 100}%` }} /></span>}</span>
                </td>
                <td data-label="Benchmark"><span><Source text={r.source} url={r.url} /></span></td>
                <td data-label="Test details"><span>{r.verified_at ? `Tested ${r.verified_at}` : 'No test date'}</span><small>{[r.sample_size ? `${r.sample_size} tasks` : null, r.setting ? `reasoning setting: ${r.setting}` : null].filter(Boolean).join(' · ')}</small></td>
                <td data-label="Router use"><UseTag use={r.use} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <details className="mx-more mx-notes">
        <summary>About these results (why each can or cannot rank)</summary>
        <ul>{results.map((r) => <li key={`${r.scope}-${r.source}-${r.setting}-${r.value}-${r.verified_at}`}><strong>{humanizeToken(r.scope)} {r.display}{r.setting ? ` (${r.setting})` : ''}:</strong> {r.note}</li>)}</ul>
        <p>Each result counts only for its own task type. Results are never averaged together.</p>
      </details>
    </>
  );
}

const STATE_ICON = { supported: Check, unsupported: X, unknown: HelpCircle } as const;

function Capabilities({ m }: { m: ModelMetric }) {
  return (
    <div className="mx-box">
      <div className="mx-box-head"><p><strong>Capability support</strong><small><Source text={m.source} url={m.url} /> · {dated(m)}</small></p><UseTag use={m.use} /></div>
      <ul className="mx-states">
        {(m.states ?? []).map((x) => {
          const Icon = STATE_ICON[x.state];
          return <li key={x.label} data-state={x.state}><Icon aria-hidden="true" /><span>{capabilityLabel(x.label)}</span><span className="mx-state-word">{humanizeToken(x.state)}</span></li>;
        })}
      </ul>
      {m.note ? <p className="mx-box-note">{m.note}</p> : null}
    </div>
  );
}

function PlanTable({ metrics }: { metrics: ModelMetrics }) {
  const fact = metrics.facts?.find((f) => f.field === 'plans');
  if (!fact) return null;
  const { rows, remarks } = planRows(fact.text);
  return (
    <div className="mx-tw">
      <table className="mx-t mx-t--plan" aria-label="Plans and prices">
        <thead><tr><th scope="col">Plan</th><th scope="col">Price{remarks ? ` (${remarks})` : ''}</th></tr></thead>
        <tbody>
          {rows.map((row) => {
            const { plan, price } = planColumns(row);
            return price ? <tr key={row}><th scope="row">{plan}</th><td>{price}</td></tr> : <tr key={row}><th scope="row" colSpan={2}>{plan}</th></tr>;
          })}
        </tbody>
      </table>
    </div>
  );
}

function OfficialFacts({ facts }: { facts: ModelMetrics['facts'] }) {
  if (!facts?.length) return null;
  return (
    <section className="mx-sec mx-official" aria-label="From the official pages">
      <header className="mx-sec-head"><h3>From the official pages</h3><span>{facts.length} statement{facts.length === 1 ? '' : 's'}</span></header>
      <div className="mx-tw">
        <table className="mx-t mx-t--facts">
          <thead><tr><th scope="col">Topic</th><th scope="col">What the page says</th><th scope="col">Proof</th></tr></thead>
          <tbody>
            {facts.map((f) => (
              <tr key={`${f.field}-${f.text}`}>
                <th scope="row">{FACT_LABEL[f.field] ?? humanizeToken(f.field)}</th>
                <td data-label="What the page says">{f.text}</td>
                <td data-label="Proof">
                  <details className="mx-more">
                    <summary>Exact wording<span className="sr-only"> for {FACT_LABEL[f.field] ?? f.field}</span></summary>
                    <p>“{f.quote}”</p>
                    <p>Read {f.retrieved}. {safeUrl(f.url) ? <a href={f.url} target="_blank" rel="noopener noreferrer">Official page<ExternalLink aria-hidden="true" /></a> : null}</p>
                  </details>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Gaps({ metrics }: { metrics: ModelMetrics }) {
  // Metrics missing for the same reason share a row, so a reason is written once.
  const rows = new Map<string, { names: string[]; status: string; why: string }>();
  for (const key of metrics.dimensions.flatMap((d) => d.keys)) {
    const m = metrics.metrics[key];
    if (!m || hasValue(m)) continue;
    const why = m.note ?? 'Not recorded.';
    const row = rows.get(`${m.status}|${why}`) ?? { names: [], status: m.status, why };
    row.names.push(m.label);
    rows.set(`${m.status}|${why}`, row);
  }
  if (!rows.size) return null;
  return (
    <section className="mx-sec" aria-label="Not measured">
      <header className="mx-sec-head"><h3>Not measured</h3><span>Left empty on purpose. A gap is never counted as zero.</span></header>
      <div className="mx-tw">
        <table className="mx-t mx-t--gaps">
          <thead><tr><th scope="col">Metric</th><th scope="col">Status</th><th scope="col">Why</th></tr></thead>
          <tbody>
            {[...rows.values()].map((r) => (
              <tr key={r.names.join()}>
                <th scope="row">{r.names.join(', ')}</th>
                <td data-label="Status"><UseTag use={r.status === 'not_applicable' ? 'not_applicable' : 'unavailable'} /></td>
                <td data-label="Why">{r.why}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function MetricList({ metrics }: { metrics: ModelMetrics }) {
  const known = (keys: string[]) => keys.flatMap((k) => (metrics.metrics[k] && hasValue(metrics.metrics[k]) ? [metrics.metrics[k]] : []));
  const task = metrics.metrics.task_success;
  const cost = known(['price_input', 'price_output', 'price_cached', 'price_cache_write', 'request_cost', 'access']);
  const [context] = known(['context_window']);
  const [capabilities] = known(['capabilities']);
  const reliability = known(['operational_success']);
  const behaviour = known(['instruction_following', 'safety']);
  return (
    <div className="mx-win" data-no-motion>
      <Overview metrics={metrics} />
      {task?.results?.length ? <Section title="Task success" objective="quality"><TaskTable results={task.results} /></Section> : null}
      {reliability.length ? <Section title="Operational success" objective="reliability"><MeasureTable items={reliability} label="Operational success" /></Section> : null}
      {cost.length || metrics.offerings.length ? (
        <Section title="Cost" objective="cost">
          <PlanTable metrics={metrics} />
          {cost.length ? <MeasureTable items={cost} label="Cost measures" /> : null}
          <OfferingTable offerings={metrics.offerings} />
        </Section>
      ) : null}
      {context || capabilities ? (
        <Section title="Context and capabilities" objective="task fit">
          {context ? <MeasureTable items={[context]} label="Context window" /> : null}
          {capabilities ? <Capabilities m={capabilities} /> : null}
        </Section>
      ) : null}
      {behaviour.length ? <Section title="Instruction following and safety" objective="quality / risk"><MeasureTable items={behaviour} label="Instruction following and safety" /></Section> : null}
      <OfficialFacts facts={metrics.facts} />
      <Gaps metrics={metrics} />
    </div>
  );
}
