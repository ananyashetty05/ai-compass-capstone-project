/** The recorded facts about the selected model: the same record the Model Pool shows. Separate from the evidence that ranked this query. */
import { MetricList } from './MetricList';
import type { ModelMetrics } from '../../types';

export function ModelFacts({ metrics }: { metrics: ModelMetrics }) {
  return (
    <details className="mx-facts">
      <summary>All recorded metrics for this model ({metrics.available} of six have a value)</summary>
      <p className="mx-summary">Facts about the model itself, as on the Model Pool. The panel above shows which of these could rank your query.</p>
      <MetricList metrics={metrics} />
    </details>
  );
}
