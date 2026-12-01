/**
 * Models discovered by the external sources, inside the Model Pool. Everything shown comes from the backend as recorded: each source's price is listed
 * separately, a missing value reads as missing, and "listed", "verified", "executable" and "routing candidate" are four separate statements.
 */
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useRefresh } from '../../hooks/useRefresh';
import { MetricCell } from '../metrics/Metrics';
import { datasetEvidence } from '../../utils/datasets';
import { PRICING_CLASS, USE_LABEL, hasValue } from '../../utils/metrics';
import { useAsync } from '../../hooks/useAsync';
import { getDiscoveredModels } from '../../services/models.service';
import { humanizeToken } from '../../utils/format';
import type { DiscoveredModel, DiscoveredPrice } from '../../types';

const PAGE_SIZE = 12;
const SHOWN = [['operational_success', 'Operational success'], ['instruction_following', 'Instruction following'], ['safety', 'Safety benchmark']] as const;
const SOURCE_LABEL: Record<string, string> = { openrouter: 'OpenRouter', artificial_analysis: 'Artificial Analysis', huggingface: 'Hugging Face', research_dataset: 'Research dataset', official_docs: 'Developer docs', curated: 'Curated', epoch_ai: 'Epoch AI', apimodels: 'APIMODELS' };
const money = (v: number | null) => (v === null ? '—' : `$${Number(v.toFixed(4))}`);
const safeUrl = (u: string) => (/^https:\/\//i.test(u) ? u : undefined);

const standardPrices = (m: DiscoveredModel) => m.prices.filter((p) => p.route_kind === 'standard');

function PriceLine({ price }: { price: DiscoveredPrice }) {
  return (
    <li>
      <span>{price.source === 'artificial_analysis' ? 'AA reference' : price.label}</span>
      <strong>{money(price.input_per_million)} in · {money(price.output_per_million)} out</strong>
      <small>{price.retrieved_at ? `Retrieved ${price.retrieved_at}` : 'No retrieval date'}{price.note ? ` · ${price.note}` : ''}</small>
    </li>
  );
}

function Card({ model }: { model: DiscoveredModel }) {
  const shown = standardPrices(model);
  const task = model.metrics.metrics.task_success;
  const capabilities = model.metrics.metrics.capabilities;
  const recorded = SHOWN.filter(([k]) => hasValue(model.metrics.metrics[k]));
  const unrecorded = [...(task.results?.length ? [] : ['Task success']), ...(model.context_window ? [] : ['Context window']), ...(hasValue(capabilities) ? [] : ['Capabilities']),
    ...SHOWN.filter(([k]) => !hasValue(model.metrics.metrics[k])).map(([, label]) => label)];
  const evidence = datasetEvidence(model.dataset_results ?? []);
  const resultCount = (model.dataset_results ?? []).reduce((n, r) => n + r.rows.length, 0);
  return (
    <li className="dm-card" data-unverified={model.publication !== 'published' || undefined}>
      <div className="dm-top">
        <div>
          <h3>{model.name}</h3>
          <p className="dm-dev">{model.developer}</p>
        </div>
        <p className="dm-updated">{model.updated_at ? `Updated ${model.updated_at}` : 'No update date'}</p>
      </div>
      <ul className="dm-badges" aria-label="Sources and status">
        {model.sources.map((s) => <li key={s} data-tone="source">{SOURCE_LABEL[s] ?? humanizeToken(s)}</li>)}
        {model.corroborated ? <li data-tone="good" title="Listed by two or more external sources. This is not a quality or safety check.">Listed by 2+ sources</li> : null}
        {model.publication === 'unpublished' ? <li data-tone="warn" title="Not yet published in the catalogue, so no part of routing uses it">Not published</li> : null}
        <li data-tone={model.publication === 'published' ? 'good' : 'warn'} title="How well the catalogue has confirmed that this model exists. It is not a check of quality or safety.">{model.publication === 'retired' ? 'Retired' : model.verification}</li>
        {model.aa_match === 'price_only' ? <li data-tone="warn" title={model.match_basis ?? undefined}>AA: price only</li> : null}
        {model.deprecated ? <li data-tone="warn">Deprecated</li> : null}
        {model.availability === 'unavailable' ? <li data-tone="warn">Unavailable</li> : null}
        {model.execution_verified
          ? <li data-tone="good" title="A request to this model has succeeded through AI Compass">Execution verified</li>
          : <li data-tone="none" title="Adapter support and a configured server key do not prove a request will succeed. No test call is made, so account limits are not checked.">{model.executable ? 'Adapter and key set up, run not verified' : model.adapter_supported ? 'Adapter, no server key' : 'No adapter'}</li>}
        <li data-tone={model.routing_candidate ? 'good' : 'none'} title={model.routing_note}>{model.routing_candidate ? 'Routing candidate' : 'Not a routing candidate'}</li>
      </ul>
      {task.results?.length ? (
        <div>
          <p className="dm-label">Task success rate</p>
          <ul className="dm-research">{task.results.map((r) => (
            <li key={`${r.scope}-${r.source}-${r.setting}-${r.value}-${r.verified_at}`} title={`${r.source} · ${r.note}`}>
              <span>{humanizeToken(r.scope)} · {r.source.split(' (')[0]}{r.verified_at ? ` · ${r.verified_at}` : ''} <em className="mx-tag" data-use={r.use}>{USE_LABEL[r.use] ?? r.use}</em></span><strong>{r.display}</strong>
            </li>))}</ul>
        </div>
      ) : null}
      <dl className="dm-facts dm-facts--two">
        {model.context_window ? <div><dt>Context window</dt><dd>{model.context_window.toLocaleString()} tokens</dd></div> : null}
        {hasValue(capabilities) ? <div><dt>Supported</dt><dd>{capabilities.display}</dd></div> : null}
      </dl>
      <div>
        <p className="dm-label">Price per million tokens{model.metrics.pricing_classes.map((c) => <em className="dm-class" data-class={c} key={c}>{PRICING_CLASS[c]}</em>)}{model.price_conflict ? <em className="dm-conflict">Sources differ</em> : null}</p>
        {shown.length ? <ul className="dm-prices">{shown.slice(0, 2).map((p) => <PriceLine key={`${p.source}-${p.route_id ?? 'family'}`} price={p} />)}</ul> : <p className="dm-none">No published price</p>}
      </div>
      {recorded.length ? (
        <dl className="dm-perf">
          {recorded.map(([k, label]) => <div key={k}><dt>{label}</dt><dd><MetricCell metrics={model.metrics} k={k} /></dd></div>)}
        </dl>
      ) : null}
      {resultCount ? (
        <div>
          <p className="dm-label">Research benchmarks (historical)</p>
          {evidence.length ? (
            <ul className="dm-research">{evidence.map((e) => <li key={`${e.scope}-${e.benchmark}`}><span>{humanizeToken(e.scope)} · {e.benchmark}</span><strong>{(e.value * 100).toFixed(1)}%</strong></li>)}</ul>
          ) : <p className="dm-none">{resultCount} result{resultCount === 1 ? '' : 's'}, shown for reference only</p>}
        </div>
      ) : null}
      {unrecorded.length ? <p className="dm-missing"><span>No verified data:</span> {unrecorded.join(', ')}</p> : null}
      <Link className="dm-inspect" to={`/models/inspect?key=${encodeURIComponent(model.key)}`}>{resultCount ? `All metrics and ${resultCount} benchmark results` : 'All metrics'}<span className="sr-only"> for {model.name}</span></Link>
      <details className="dm-more">
        <summary>Details and provenance<span className="sr-only"> for {model.name}</span></summary>
        <dl>
          {model.description ? <><dt>Description</dt><dd>{model.description}</dd></> : null}
          <dt>Source identifiers</dt>
          <dd>{model.model_ids.length ? <ul>{model.model_ids.map((i) => <li key={`${i.provider}-${i.id}`}><code>{i.id}</code> · {i.provider}{i.route_kind !== 'standard' ? ` · ${i.route_kind} route` : ''}{i.listed ? '' : ' · no longer listed'}</li>)}</ul> : 'None recorded'}</dd>
          <dt>Identity match</dt><dd>{model.match_basis ?? (model.kind === 'catalogue' ? 'No Artificial Analysis listing is linked to this model.' : 'Unmatched')}</dd>
          <dt>All recorded prices</dt>
          <dd>{model.prices.length ? <ul>{model.prices.map((p) => (
            <li key={`${p.source}-${p.route_id ?? 'family'}-${p.route_kind}`}>
              {p.label}{p.route_kind !== 'standard' ? ` (${p.route_kind})` : ''}: {money(p.input_per_million)} / {money(p.output_per_million)}
              {p.cache_read_per_million !== null ? ` · cached input ${money(p.cache_read_per_million)}` : ''}{p.cache_write_per_million !== null ? ` · cache write ${money(p.cache_write_per_million)}` : ''}
              {p.basis ? ` · ${p.basis}` : ''}{p.raw && p.raw_unit ? <span className="dm-raw"> As received ({p.raw_unit}): {Object.entries(p.raw).map(([k, v]) => `${k} ${String(v)}`).join(', ')}</span> : null}
            </li>))}</ul> : 'None recorded'}</dd>
          {model.supported_parameters.length ? <><dt>Supported parameters</dt><dd>{model.supported_parameters.join(', ')}</dd></> : null}
          {model.capabilities.length ? <><dt>Listed capabilities</dt><dd>{model.capabilities.map(humanizeToken).join(', ')}</dd></> : null}
          {model.max_output_tokens ? <><dt>Maximum output</dt><dd>{model.max_output_tokens.toLocaleString()} tokens</dd></> : null}
          {model.expires_at ? <><dt>Expires</dt><dd>{model.expires_at}</dd></> : null}
          {model.released_at ? <><dt>Released</dt><dd>{model.released_at.slice(0, 10)}{model.released_at_kind && model.released_at_kind !== 'unknown' ? ` (${model.released_at_kind.replace(/_/g, ' ')})` : ''}</dd></> : null}
          <dt>Routing</dt><dd>{model.routing_note}</dd>
          {model.model_ids.find((i) => i.provider === 'OpenRouter') && safeUrl(`https://openrouter.ai/${model.model_ids.find((i) => i.provider === 'OpenRouter')!.id}`)
            ? <><dt>Source page</dt><dd><a href={`https://openrouter.ai/${model.model_ids.find((i) => i.provider === 'OpenRouter')!.id}`} target="_blank" rel="noopener noreferrer">View on OpenRouter</a></dd></> : null}
        </dl>
      </details>
    </li>
  );
}

export function DiscoveredModels() {
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState('');
  const [query, setQuery] = useState({ search: '', source: 'all', status: 'all', pricing: 'all', sort: 'name', page: 1 });
  useEffect(() => {
    const t = window.setTimeout(() => setQuery((q) => (q.search === typed ? q : { ...q, search: typed, page: 1 })), 250);
    return () => window.clearTimeout(t);
  }, [typed]);
  const result = useAsync((signal) => getDiscoveredModels({ ...query, page_size: PAGE_SIZE }, signal), [query.search, query.source, query.status, query.pricing, query.sort, query.page]);
  useRefresh(result.reload);
  const data = result.data;
  const counts = data?.counts;
  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;
  const set = (key: 'source' | 'status' | 'pricing' | 'sort') => (e: { target: { value: string } }) => setQuery((q) => ({ ...q, [key]: e.target.value, page: 1 }));

  return (
    <section className="rpl" aria-labelledby="dm-title">
      <header className="rpl-head">
        <div>
          <p className="ds-kicker">Model registry</p>
          <h2 id="dm-title">Discovered models</h2>
        </div>
        <p className="rpl-sub">API models from OpenRouter, Artificial Analysis, Epoch AI and official pages, with six evaluation metrics. Being listed here does not make a model verified, runnable or recommended.</p>
      </header>
      {result.error && !data ? <p className="rpl-empty">Discovered models could not be loaded.</p> : !data ? <p className="rpl-empty">Loading…</p> : !data.available || !counts ? <p className="rpl-empty">{data.reason}</p> : (
        <>
          <dl className="dm-counts">
            <div><dt>Discovered</dt><dd>{counts.discovered}</dd></div>
            <div><dt>OpenRouter</dt><dd>{counts.openrouter}</dd></div>
            <div><dt>Artificial Analysis</dt><dd>{counts.artificial_analysis}</dd></div>
            <div><dt>Both</dt><dd>{counts.both}</dd></div>
            <div><dt>With a price</dt><dd>{counts.priced}</dd></div>
            <div title="Adapter support and a configured server key; no test call is made"><dt>Adapter and key</dt><dd>{counts.executable}</dd></div>
            <div title="A request has succeeded through AI Compass"><dt>Execution verified</dt><dd>{counts.execution_verified}</dd></div>
            <div><dt>Routing candidates</dt><dd>{counts.routing_candidates}</dd></div>
          </dl>
          <button type="button" className="rpl-more" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? 'Hide the list' : `Browse ${counts.discovered} discovered models`}</button>
          {open ? (
            <>
              <div className="rpl-controls">
                <input type="search" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="Search name, developer or model ID" aria-label="Search discovered models" maxLength={100} />
                <select value={query.source} onChange={set('source')} aria-label="Filter by source">
                  <option value="all">All sources</option>
                  <option value="artificial_analysis">Artificial Analysis</option>
                  <option value="openrouter">OpenRouter</option>
                  <option value="both">Both AA and OpenRouter</option>
                  <option value="curated">Curated</option>
                  <option value="research">With research benchmark results ({counts.research_models})</option>
                  <option value="unmatched_research">Unmatched research dataset models ({counts.research_unmatched})</option>
                  <option value="unmatched_sources">Unmatched benchmark source models ({counts.sources_unmatched})</option>
                  <option value="unmatched">Unmatched AA listings ({counts.aa_unmatched + counts.aa_ambiguous})</option>
                  <option value="unmatched_openrouter">Unmatched OpenRouter listings ({counts.openrouter_unmatched})</option>
                </select>
                <select value={query.status} onChange={set('status')} aria-label="Filter by status">
                  <option value="all">Any status</option>
                  <option value="published">Published</option>
                  <option value="unverified">Not published or unmatched</option>
                  <option value="executable">Adapter and key set up</option>
                  <option value="verified_execution">Execution verified</option>
                  <option value="routing">Routing candidates</option>
                  <option value="deprecated">Deprecated, unavailable or retired</option>
                </select>
                <select value={query.pricing} onChange={set('pricing')} aria-label="Filter by pricing">
                  <option value="all">Any pricing</option>
                  <option value="free">Free offering ({counts.pricing_free})</option>
                  <option value="paid">Paid offering ({counts.pricing_paid})</option>
                  <option value="unknown">Price unknown ({counts.pricing_unknown})</option>
                </select>
                <select value={query.sort} onChange={set('sort')} aria-label="Sort discovered models">
                  <option value="name">Developer and name</option>
                  <option value="input">Input price (low first)</option>
                  <option value="output">Output price (low first)</option>
                  <option value="updated">Recently updated</option>
                </select>
              </div>
              <p className="rpl-sub" role="status">{data.total} model{data.total === 1 ? '' : 's'}{result.isLoading ? ' · loading…' : ''}</p>
              {data.items.length ? <ul className="dm-grid">{data.items.map((m) => <Card key={m.key} model={m} />)}</ul> : <p className="rpl-empty">No model matches these filters.</p>}
              {pages > 1 ? (
                <nav className="dm-pages" aria-label="Discovered model pages">
                  <button type="button" className="rpl-more" disabled={query.page <= 1} onClick={() => setQuery((q) => ({ ...q, page: q.page - 1 }))}>Previous</button>
                  <span>Page {query.page} of {pages}</span>
                  <button type="button" className="rpl-more" disabled={query.page >= pages} onClick={() => setQuery((q) => ({ ...q, page: q.page + 1 }))}>Next</button>
                </nav>
              ) : null}
            </>
          ) : null}
          {data.sources?.length ? (
            <ul className="dm-sources" aria-label="Last successful refresh by source">
              {data.sources.map((s) => <li key={s.source} data-overdue={s.overdue || undefined}><strong>{s.label}</strong> {s.last_success_at ? `refreshed ${s.last_success_at.slice(0, 16).replace('T', ' ')} UTC` : 'never refreshed'}{s.overdue ? ' · overdue' : ''}{s.consecutive_failures ? ' · last attempt failed' : ''}</li>)}
              <li>Scheduled daily refresh; these are not live readings. This view re-reads every 5 minutes.</li>
            </ul>
          ) : null}
          <p className="rpl-note">Data from <a href="https://artificialanalysis.ai" target="_blank" rel="noopener noreferrer">Artificial Analysis</a>, <a href="https://openrouter.ai" target="_blank" rel="noopener noreferrer">OpenRouter</a> and <a href="https://epoch.ai/benchmarks" target="_blank" rel="noopener noreferrer">Epoch AI</a> (benchmark results, <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener noreferrer">CC BY 4.0</a>). A free offering is one its source lists at zero; the router does not treat an aggregator&apos;s zero as a verified cost. Prices are each source&apos;s own figures and are never averaged. A dash means nothing was published.</p>
        </>
      )}
    </section>
  );
}
