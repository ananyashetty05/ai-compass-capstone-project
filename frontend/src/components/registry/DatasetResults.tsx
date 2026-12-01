/**
 * Research-benchmark results for one model, exactly as the backend recorded them. Every figure is historical: a dataset's price is not today's price, its
 * timing is not a live latency, and a blank means the dataset did not record it. Status words come from the backend.
 */
import { humanizeToken } from '../../utils/format';
import type { DatasetResult, DatasetRow } from '../../types';

const NAMES: Record<string, string> = { llmrouterbench: 'LLMRouterBench', routerbench: 'RouterBench', xroutebench: 'xRouteBench' };
const IDENTITY: Record<string, string> = {
  exact: 'same provider model ID', verified_alias: 'same ID ignoring letter case', ambiguous: 'identity ambiguous',
  version_mismatch: 'a different served version', unmatched: 'no matching catalogue ID',
};
const percent = (v: number | null) => (v === null ? '—' : `${(v * 100).toFixed(1)}%`);
const dollars = (v: number | null) => (v === null ? '—' : `$${Number(v.toPrecision(3))}`);
const whole = (v: number | null) => (v === null ? '—' : String(Math.round(v)));
const tokens = (r: DatasetRow) => (r.input_tokens === null && r.output_tokens === null ? '—' : `${whole(r.input_tokens)} / ${whole(r.output_tokens)}`);
const run = (r: DatasetRow) => (r.run_to === null ? 'Not published' : r.run_from === r.run_to ? r.run_to : `${r.run_from} to ${r.run_to}`);

function Block({ result }: { result: DatasetResult }) {
  const name = NAMES[result.dataset] ?? humanizeToken(result.dataset);
  return (
    <section className="dsr-block" aria-label={`${name} results`}>
      <p className="dsr-head">
        <strong><a href={result.url} target="_blank" rel="noopener noreferrer">{name}</a></strong> ({result.year}, arXiv:{result.arxiv})
        {' · '}benchmarked as <code>{result.dataset_model}</code> · {IDENTITY[result.identity] ?? humanizeToken(result.identity)}
        {result.offering_id ? <> (<code>{result.offering_id}</code>)</> : null}
      </p>
      <p className="dsr-meta">
        Version {result.revision.slice(0, 12)} · retrieved {result.retrieved_at} · data licence: {result.licence}
        {result.note ? ` · ${result.note}` : ''}
        {result.similar_ids_not_attached.length ? ` · similar IDs, deliberately not attached: ${result.similar_ids_not_attached.join(', ')}` : ''}
      </p>
      <div className="dsr-scroll" tabIndex={0} role="region" aria-label={`${name} table, scrolls sideways`}>
        <table className="dsr-table">
          <thead>
            <tr>
              <th scope="col">Benchmark</th><th scope="col">Score</th><th scope="col">Questions</th><th scope="col">Cost per question then</th>
              <th scope="col">Tokens in / out</th><th scope="col">Time then</th><th scope="col">Run</th><th scope="col">Status</th>
            </tr>
          </thead>
          <tbody>
            {result.rows.map((r) => (
              <tr key={`${r.config}-${r.benchmark}`}>
                <th scope="row">{r.benchmark}{r.task_scope ? <small>{r.task_scope}</small> : null}</th>
                <td>{percent(r.score)}{r.evidence ? <small>router value {percent(r.evidence.value)} on {r.evidence.sample_size}</small> : null}</td>
                <td>{r.n}</td>
                <td>{dollars(r.cost_usd)}</td>
                <td>{tokens(r)}</td>
                <td>{r.latency_s === null ? '—' : `${r.latency_s.toFixed(2)} s`}</td>
                <td>{run(r)}</td>
                <td>
                  <span className="dsr-status" data-status={r.status}>{r.status_label}</span>
                  <details>
                    <summary>Why<span className="sr-only"> for {r.benchmark}</span></summary>
                    <p>{r.status_note}{r.empty_rate ? ` Empty answers: ${percent(r.empty_rate)}.` : ''}</p>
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

export function DatasetResults({ results }: { results: DatasetResult[] }) {
  return (
    <div className="dsr">
      {results.map((r) => <Block key={`${r.dataset}-${r.dataset_model}`} result={r} />)}
      <p className="dsr-note">Score is the share of the benchmark solved over every question in the file, under that study&apos;s own prompts, scoring and settings. The router value uses only the questions set aside for evidence. Costs and times are what the study recorded then. A dash means it was not recorded.</p>
    </div>
  );
}
