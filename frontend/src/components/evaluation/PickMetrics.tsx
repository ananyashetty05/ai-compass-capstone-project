/** Recorded metrics of each strategy's pick, from the same record as the Model Pool. Not scores from this comparison. */
import { useAsync } from '../../hooks/useAsync';
import { listModels } from '../../services/models.service';
import { MetricCell } from '../metrics/Metrics';
import { priceSummary } from '../../utils/metrics';
import type { OfflineStrategyResult } from '../../types';
import { strategyShort } from './strategies';

const ROWS = [['access', 'Access and plan'], ['task_success', 'Task success'], ['operational_success', 'Operational success'], ['context_window', 'Context window'],
  ['capabilities', 'Capability support'], ['instruction_following', 'Instruction following'], ['safety', 'Safety benchmark']] as const;

export function PickMetrics({ results }: { results: OfflineStrategyResult[] }) {
  const models = useAsync((signal) => listModels(signal), []);
  const picks = results.filter((r) => r.status === 'selected').map((r) => ({ r, model: (models.data ?? []).find((m) => m.model_id === r.selected_model_id) }));
  if (!picks.length || !models.data) return null;
  return (
    <section className="xc" aria-labelledby="pm-title">
      <header className="xc-head"><div><h3 id="pm-title">Recorded metrics of each pick</h3><p>The same facts the Model Pool shows. They are not produced by this comparison.</p></div></header>
      <div className="xai-table-wrap xb-wrap" role="region" aria-label="Recorded metrics of each pick" tabIndex={0}>
        <table className="xb-matrix">
          <thead><tr><th scope="col" className="xb-corner">Metric</th>{picks.map(({ r }) => <th scope="col" key={r.strategy}><b>{r.selected_model}</b><small> {strategyShort(r.strategy)}</small></th>)}</tr></thead>
          <tbody>
            <tr><th scope="row"><b>Price per 1K</b></th>{picks.map(({ r, model }) => <td key={r.strategy} title={priceSummary(model?.metrics).title}>{priceSummary(model?.metrics).text}</td>)}</tr>
            {ROWS.map(([key, label]) => <tr key={key}><th scope="row"><b>{label}</b></th>{picks.map(({ r, model }) => <td key={r.strategy}><MetricCell metrics={model?.metrics} k={key} /></td>)}</tr>)}
          </tbody>
        </table>
      </div>
    </section>
  );
}
