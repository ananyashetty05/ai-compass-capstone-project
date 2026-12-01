/**
 * Explanation.
 *
 * Reads the current session's routing result and shows how the decision
 * was reached: the query characteristics, the weights the router
 * applied, the per-model score breakdown, and the models that were
 * eliminated. Every value is taken from the payload the backend
 * returned — no score is recomputed here.
 *
 * Ordered by the questions a reader actually asks: what was decided and
 * why, what the query looked like, how the candidates compared, and
 * only then the arithmetic behind the winner.
 */
import { useMemo } from 'react';
import { Link } from 'react-router-dom';
import { BarChart3, BookOpen, Compass, FileSearch, Scale, Target, Workflow } from 'lucide-react';
import { PageHeader } from '../components/layout/PageHeader';
import { DecisionHero } from '../components/explanation/DecisionHero';
import { ButtonLink } from '../components/ui/Button';
import { ProvenanceTag, Status } from '../components/ui/Badge';
import { Card, CardBody, CardHeader } from '../components/ui/Card';
import { DataTable } from '../components/ui/DataTable';
import type { ColumnDef } from '../components/ui/DataTable';
import { MetadataEntry, MetadataRow } from '../components/ui/Metadata';
import { Panel, PanelBody, PanelHeader } from '../components/ui/Panel';
import { Stat, StatStrip } from '../components/ui/MetricTile';
import { WeightChart } from '../components/charts/WeightChart';
import { QueryProfileChart } from '../components/charts/QueryProfileChart';
import { CandidateRankingChart } from '../components/charts/CandidateRankingChart';
import { EmptyState, Notice } from '../components/ui/EmptyState';
import { PIPELINE_STAGES, OBJECTIVE_KEYS, groupLabel } from '../utils/domain';
import { ModelFacts } from '../components/metrics/ModelFacts';
import { MetricEvidencePanel } from '../components/evidence/MetricEvidencePanel';
import { formatDuration, formatInteger, formatNumber, formatPercent, truncate } from '../utils/format';
import { useRouteResult } from '../context/routeResultContext';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import type { ModelScore } from '../types';

/** A candidate sub-score is a normalised utility, or nothing: an unverified objective reads "No data", never 0%. */
const scoreText = (v: number | null) => (v === null ? 'No data' : formatPercent(v, 3));

/**
 * The candidate table is the comparison; sorting it is more useful than
 * a fixed ranking, since the reader usually wants to sort by whichever
 * objective they care about. Every column is a pure function of the
 * score, so the set is built once at module scope.
 *
 * `secondary` columns are hidden on narrow viewports, keeping model,
 * quality and the overall winner visible.
 */
const SCORE_COLUMNS: ColumnDef<ModelScore>[] = [
  {
    id: 'model',
    header: 'Model',
    cell: (score) => <span className="cell-primary mono">{score.model_id}</span>,
    sortValue: (score) => score.model_id,
  },
  {
    id: 'quality',
    header: 'Quality',
    numeric: true,
    cell: (score) => <span className="text-numeric">{scoreText(score.quality_score)}</span>,
    sortValue: (score) => score.quality_score,
  },
  {
    id: 'cost',
    header: 'Cost',
    numeric: true,
    cell: (score) => <span className="text-numeric">{scoreText(score.cost_score)}</span>,
    sortValue: (score) => score.cost_score,
    secondary: true,
  },
  {
    id: 'latency',
    header: 'Latency',
    numeric: true,
    cell: (score) => <span className="text-numeric">{scoreText(score.latency_score)}</span>,
    sortValue: (score) => score.latency_score,
    secondary: true,
  },
  {
    id: 'reliability',
    header: 'Reliability',
    numeric: true,
    cell: (score) => <span className="text-numeric">{scoreText(score.reliability_score)}</span>,
    sortValue: (score) => score.reliability_score,
    secondary: true,
  },
  {
    id: 'risk',
    header: 'Risk suitability',
    numeric: true,
    // The router already exposes risk suitability: higher is safer.
    cell: (score) => <span className="text-numeric">{scoreText(score.risk_score)}</span>,
    sortValue: (score) => score.risk_score,
    secondary: true,
  },
  {
    id: 'alignment',
    header: 'Task-fit proxy',
    numeric: true,
    cell: (score) => <span className="text-numeric">{scoreText(score.preference_alignment)}</span>,
    sortValue: (score) => score.preference_alignment,
    secondary: true,
  },
  {
    id: 'overall',
    header: 'Overall',
    numeric: true,
    cell: (score) => <strong className="text-numeric">{formatPercent(score.overall_score, 3)}</strong>,
    sortValue: (score) => score.overall_score,
  },
];

export function Explanation() {
  useDocumentTitle('Explanation · AI Compass');
  const { result } = useRouteResult();

  const ranked = useMemo(() => {
    if (!result) return [];
    return [...result.model_scores].sort((a, b) => b.overall_score - a.overall_score);
  }, [result]);

  if (!result) {
    return (
      <div className="explanation-page">
        <PageHeader
          eyebrow="Decision"
          title="How the router decided"
          description="The full reasoning behind the current routing decision."
        />
        <Card>
          <CardBody>
            <EmptyState
              icon={<FileSearch />}
              title="No routing result to explain"
              description="Explanations are built from a completed routing run. Route a request first and the reasoning will appear here."
              action={
                <ButtonLink to="/route" variant="primary">
                  Route a request
                </ButtonLink>
              }
            />
          </CardBody>
        </Card>
      </div>
    );
  }

  const explanation = result.routing_explanation;
  const weights: Record<string, number> = explanation.applied_weights ?? {};
  const reasons = explanation.routing_reason ?? [];
  const selectedScore = result.model_scores.find((score) => score.model_id === result.selected_model_id) ?? null;
  const selectedEvidence = result.engine?.candidates.find((c) => c.model_id === result.selected_model_id) ?? null;
  const weightTotal = OBJECTIVE_KEYS.reduce(
    (sum, key) => sum + (typeof weights[key] === 'number' ? weights[key] : 0),
    0,
  );

  const columns: ColumnDef<ModelScore>[] = SCORE_COLUMNS;

  return (
    <div className="explanation-page">
      <PageHeader
        eyebrow="Decision"
        title="How the router decided"
        description={`Routing run for ${groupLabel(result.profile)}: ${truncate(result.query, 140)}`}
        actions={
          <ButtonLink to="/route" variant="secondary" size="sm">
            Route another query
          </ButtonLink>
        }
      />

      <div className="page-body">
        <DecisionHero
          ranked={ranked}
          selectedId={result.selected_model_id}
          selectedName={result.selected_model_name}
          finalName={result.final_model_name}
          escalated={result.escalation_info.escalated}
          profile={groupLabel(result.profile)}
          tied={result.engine?.selection.score_margin === 0 && result.engine.selection.decision_status !== 'qualified'}
          tutorial={{
            modelId: result.final_model_id, provider: result.recommended_destination.provider, name: result.final_model_name,
            url: result.recommended_destination.official_url, query: result.query, taskTypeHint: result.engine?.profile.user_hint_applied ?? null,
          }}
        />

        {/* 1. The decision itself, in the engine's own words */}
        {explanation.narrative ? (
          <Panel>
            <PanelHeader eyebrow="Summary" title="Why this model was selected" />
            <PanelBody>
              <p className="response-text explanation-narrative">{explanation.narrative}</p>
            </PanelBody>
          </Panel>
        ) : null}

        {/* 2. The run at a glance */}
        <StatStrip label="Routing run">
          <Stat
            label="Selected"
            value={result.selected_model_name}
            source={result.selected_model_id}
          />
          <Stat
            label={result.escalation_info.escalated ? 'Final (escalated)' : 'Final model'}
            value={result.final_model_name}
            source={result.final_model_id}
          />
          <Stat
            label="Routing"
            value={formatDuration(result.performance_metrics.routing_latency_ms)}
            source="router time"
          />
          <Stat
            label="Total latency"
            value={formatDuration(result.performance_metrics.total_latency_ms)}
            source="end to end"
          />
          <Stat
            label="Scored"
            value={formatNumber(result.performance_metrics.candidates_scored ?? result.performance_metrics.candidates_evaluated ?? ranked.length, 0)}
            source="candidates"
          />
          <Stat
            label="Eliminated"
            value={formatNumber(result.performance_metrics.models_filtered ?? result.filtered_models.length, 0)}
            source="filtered out"
          />
        </StatStrip>

        {/* 3. What the query looked like, and the weights applied */}
        <div className="split">
          <Card>
            <CardHeader
              title="Applied weights"
              compact
              description={
                weightTotal > 0
                  ? 'The normalised weights the router scored with, derived from your saved preferences.'
                  : 'The router did not report applied weights for this run.'
              }
              icon={<Scale />}
              actions={<ProvenanceTag kind="estimated" label="Normalised by the router" />}
            />
            <CardBody>
              {Object.keys(weights).length > 0 ? (
                <WeightChart weights={weights} height={220} />
              ) : (
                <EmptyState
                  align="start"
                  icon={<Scale />}
                  title="Weights unavailable"
                  description="Your saved priorities were still applied server-side, but this payload did not include the resulting weight vector."
                />
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              title="Query characteristics"
              compact
              description="Derived from your query text, before any model was considered."
              icon={<Target />}
              actions={<ProvenanceTag kind="estimated" label={result.query_analysis.analysis_method} />}
            />
            <CardBody>
              <QueryProfileChart profile={result.query_analysis} height={220} />
            </CardBody>
          </Card>
        </div>

        {/* 4. The comparison, as a sortable table rather than a chart */}
        <section className="page-section">
          <div className="section-header">
            <div>
              <h3 className="section-title">Candidate scores</h3>
              <p className="section-subtitle">
                Every model the router scored. Risk suitability is already higher when the candidate is safer; overall
                is the weighted score, not an average of the columns.
              </p>
            </div>
          </div>

          <div className="table-surface">
            <div className="table-toolbar">
              <span className="toolbar-label">Ranked by overall score</span>
              <p className="toolbar-count">{formatInteger(ranked.length)} candidates</p>
            </div>
            <DataTable
              flush
              caption="Every candidate model with each sub-score and its overall routing score"
              columns={columns}
              rows={ranked}
              rowKey={(score) => score.model_id}
              initialSort={{ columnId: 'overall', direction: 'desc' }}
              highlight={(score) => score.model_id === result.selected_model_id}
              renderCard={(score) => (
                <div>
                  <div className="record-head">
                    <div>
                      <p className="record-title mono">{score.model_id}</p>
                      <p className="record-subtitle">
                        Overall {formatPercent(score.overall_score, 3)}
                      </p>
                    </div>
                    {score.model_id === result.selected_model_id ? (
                      <Status name="selected">Selected</Status>
                    ) : score.model_id === result.escalation_info.fallback_model_id ? (
                      <Status name="escalated">Escalation target</Status>
                    ) : null}
                  </div>
                  <dl className="record-metrics">
                    <div className="record-metric">
                      <dt className="record-metric-label">Quality</dt>
                      <dd className="record-metric-value">{scoreText(score.quality_score)}</dd>
                    </div>
                    <div className="record-metric">
                      <dt className="record-metric-label">Cost</dt>
                      <dd className="record-metric-value">{scoreText(score.cost_score)}</dd>
                    </div>
                    <div className="record-metric">
                      <dt className="record-metric-label">Latency</dt>
                      <dd className="record-metric-value">{scoreText(score.latency_score)}</dd>
                    </div>
                    <div className="record-metric">
                      <dt className="record-metric-label">Reliability</dt>
                      <dd className="record-metric-value">{scoreText(score.reliability_score)}</dd>
                    </div>
                    <div className="record-metric">
                      <dt className="record-metric-label">Risk suitability</dt>
                      <dd className="record-metric-value">{scoreText(score.risk_score)}</dd>
                    </div>
                    <div className="record-metric">
                      <dt className="record-metric-label">Task-fit proxy</dt>
                      <dd className="record-metric-value">{scoreText(score.preference_alignment)}</dd>
                    </div>
                  </dl>
                </div>
              )}
              emptyState={
                <EmptyState
                  title="No candidate scores were returned"
                  description="The routing payload did not include a score row for any model, so there is nothing to compare."
                />
              }
            />
          </div>

          <details className="disclosure">
            <summary>
              <BarChart3 aria-hidden="true" />
              Ranking chart
            </summary>
            <div className="disclosure-body">
              <CandidateRankingChart
                scores={result.model_scores}
                selectedModelId={result.selected_model_id}
                height={280}
              />
            </div>
          </details>
        </section>

        {/* 5. The arithmetic behind the selected model */}
        <div className="split">
          <div className="xp-col">
            {selectedScore ? (
              <Card>
                <CardHeader
                  title="Score detail"
                  compact
                  description={`The sub-scores and weighted total for ${result.selected_model_name}.`}
                  icon={<BookOpen />}
                />
                <CardBody>
                  {selectedEvidence ? <MetricEvidencePanel candidate={selectedEvidence} rankingObjectives={selectedEvidence.score_weights ?? {}} /> : null}
                  {result.engine?.model_metrics?.[result.selected_model_id] ? <ModelFacts metrics={result.engine.model_metrics[result.selected_model_id]} /> : null}
                  <p className="panel-note">
                    Task fit compares documented capabilities with your request. It does not measure how well a model performs the task.
                  </p>
                  {selectedScore.score_breakdown ? (
                    <details className="disclosure">
                      <summary>
                        <FileSearch aria-hidden="true" />
                        Full score breakdown
                      </summary>
                      <div className="disclosure-body">
                        <MetadataRow label="Full score breakdown" columns="2">
                          {Object.entries(selectedScore.score_breakdown).map(([key, value]) => (
                            <MetadataEntry key={key} label={key.replace(/_/g, ' ')} value={value === null ? 'No data' : formatPercent(value, 3)} />
                          ))}
                        </MetadataRow>
                      </div>
                    </details>
                  ) : null}
                </CardBody>
              </Card>
            ) : null}

          {/* 6. The engine's stated reasons */}
          {reasons.length > 0 ? (
            <Card>
              <CardHeader
                title="Why this model"
                compact
                description="The reasons the router reported for its selection."
              />
              <CardBody>
                <ol className="reason-list">
                  {reasons.map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ol>
              </CardBody>
            </Card>
          ) : null}

          {/* 7. The pipeline, collapsed — reference rather than narrative */}
          <details className="disclosure">
            <summary>
              <Workflow aria-hidden="true" />
              Pipeline executed
            </summary>
            <div className="disclosure-body">
              <ol className="pipeline pipeline-compact">
                {PIPELINE_STAGES.map((stage) => (
                  <li key={stage.id} className="pipeline-step" data-state="done">
                    <span className="pipeline-marker" aria-hidden="true" />
                    <span className="pipeline-title">{stage.label}</span>
                    <span className="pipeline-detail">{stage.detail}</span>
                  </li>
                ))}
              </ol>
            </div>
          </details>
          </div>

          <Card>
            <CardHeader
              title="Eliminated candidates"
              compact
              description={`${formatNumber(result.filtered_models.length, 0)} model${
                result.filtered_models.length === 1 ? '' : 's'
              } removed before scoring.`}
            />
            <CardBody>
              {result.filtered_models.length > 0 ? (
                <ul className="elimination-list" tabIndex={0} aria-label="Eliminated candidates and reasons">
                  {result.filtered_models.map((filtered) => (
                    <li key={filtered.model_id} className="elimination-item">
                      <span className="elimination-model mono">{filtered.model_id}</span>
                      <span className="elimination-reason">{filtered.reason}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <EmptyState
                  align="start"
                  title="Nothing was eliminated"
                  description="Every active model in the registry was eligible, so no model was removed by filtering."
                />
              )}
            </CardBody>
          </Card>
        </div>

        <Notice tone="info" title="How to read this">
          Scores count only verified evidence for task fit and the objectives you prioritised; nothing is run or benchmarked here, and a
          missing value is left missing. A higher overall score means the model fit your saved priorities better <em>for this query</em>, not that it is better in general. The same weights
          will produce a different ranking for a different query.
        </Notice>

        <div className="row row-wrap">
          <ButtonLink to="/evaluation" variant="secondary" size="sm" leadingIcon={<Compass />}>
            Compare routing strategies
          </ButtonLink>
          <ButtonLink to="/models" variant="ghost" size="sm">
            Inspect the registry
          </ButtonLink>
          <Link to="/profile" className="text-link">
            Change your priorities
          </Link>
        </div>
      </div>
    </div>
  );
}
