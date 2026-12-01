/**
 * The six ER-PCR objectives for one candidate, exactly as the backend decided them.
 *
 * Nothing is calculated here. A bar is drawn only when the backend sent a normalised utility, and its width is that utility. An unknown, unverified,
 * conflicting or invalid value gets a dashed empty track and a plain-words state, so it can never be read as 0% or 100%.
 */
import { ExternalLink } from 'lucide-react';
import { humanizeToken } from '../../utils/format';
import { METRIC_ORDER, METRIC_NAME, evidenceState, rawValueText } from '../../utils/evidence';
import type { EngineCandidate } from '../../types';

/** Cost and latency are not shown here: this panel presents the evidence behind quality, fit, reliability and risk. */
const SHOWN = METRIC_ORDER.filter((k) => k !== 'cost' && k !== 'latency');
const safeUrl = (u: string | null | undefined) => (u && /^https:\/\//i.test(u) ? u : null);

export function MetricEvidencePanel({ candidate, rankingObjectives }: { candidate: EngineCandidate; rankingObjectives: Record<string, number> }) {
  const gaps = (candidate.evidence_gaps ?? []).filter((g) => g !== 'cost' && g !== 'latency');
  const ranked = SHOWN.filter((k) => candidate.evidence[k]?.used_in_ranking).length;
  return (
    <section className="mev" aria-label={`Evidence behind the metrics for ${candidate.model_name}`}>
      <div className="mev-hero">
        <div className="mev-score" aria-label={`Evidence-supported score ${(candidate.robust_score * 100).toFixed(1)} out of 100`}>
          <span className="mev-score-label">Evidence-supported score</span>
          <strong>{(candidate.robust_score * 100).toFixed(1)}</strong>
          <span className="mev-score-scale">out of 100</span>
        </div>
        <dl className="mev-stats">
          <div><dt>Metrics that ranked this query</dt><dd>{ranked} of {SHOWN.length}</dd></div>
          <div><dt>Ranking evidence coverage</dt><dd>{Math.round(candidate.confidence * 100)}%</dd></div>
          {typeof candidate.score_upper === 'number' ? <div title="What the score could be if every unverified ranking objective turned out perfect. It never ranks candidates."><dt>Best-case bound</dt><dd>{(candidate.score_upper * 100).toFixed(1)}</dd></div> : null}
          {gaps.length ? <div><dt>Not verified</dt><dd className="mev-gaps">{gaps.map((g) => METRIC_NAME[g] ?? humanizeToken(g)).join(', ')}</dd></div> : null}
        </dl>
      </div>
      <ul className="mev-grid">
        {SHOWN.map((key) => {
          const e = candidate.evidence[key];
          if (!e) return null;
          const state = evidenceState(e);
          const utility = typeof e.utility === 'number' ? e.utility : null;
          const weight = rankingObjectives[key];
          const raw = rawValueText(e);
          const link = safeUrl(e.url) ?? safeUrl(e.source);
          return (
            <li key={key} className="mev-item" data-tone={state.tone} data-missing={utility === null || undefined}>
              <div className="mev-head">
                <span className="mev-name">{METRIC_NAME[key]}</span>
                <span className="mev-badge">{state.label}</span>
              </div>
              <div className="mev-reading">
                <strong className="mev-value">{utility === null ? state.empty : `${Math.round(utility * 100)}`}</strong>
                {utility === null ? null : <span className="mev-scale">/ 100</span>}
              </div>
              <span
                className="mev-track"
                role={utility === null ? undefined : 'meter'}
                aria-label={utility === null ? undefined : `${METRIC_NAME[key]} utility, higher is better`}
                aria-valuemin={utility === null ? undefined : 0}
                aria-valuemax={utility === null ? undefined : 100}
                aria-valuenow={utility === null ? undefined : Math.round(utility * 100)}
                aria-hidden={utility === null || undefined}
              >
                {utility === null ? null : <span className="mev-fill" style={{ width: `${utility * 100}%` }} />}
              </span>
              {e.basis && e.basis.kind !== 'none' ? <p className="mev-basis" title={e.basis.explanation}>{e.basis.label}</p> : null}
              <p className="mev-raw">{raw ?? ''}</p>
              <p className="mev-role" data-use={e.use?.state}>
                {e.use?.label ?? (e.used_in_ranking ? 'Ranks this query' : 'Not ranked in this request')}
                {weight !== undefined ? e.used_in_ranking ? ` · ${Math.round(weight * 100)}% weight` : ` · you prioritised this (${Math.round(weight * 100)}%), but it cannot be verified` : ''}
              </p>
              <details className="mev-why">
                <summary>Source and method</summary>
                <dl>
                  {e.basis ? <><dt>Kind of cost</dt><dd>{e.basis.label}. {e.basis.explanation}</dd></> : null}
                  {e.note ? <><dt>{utility === null ? 'Why' : 'Note'}</dt><dd>{e.note}</dd></> : null}
                  {e.method ? <><dt>Method</dt><dd>{e.method}</dd></> : null}
                  {e.source ? <><dt>Source</dt><dd>{link ? <a href={link} target="_blank" rel="noopener noreferrer">{e.source.startsWith('http') ? 'Open source page' : e.source}<ExternalLink aria-hidden="true" /></a> : e.source}</dd></> : null}
                  {e.status !== 'unknown' ? <><dt>Verified</dt><dd>{e.date ? e.date.slice(0, 10) : 'No date recorded'}{e.freshness === 'stale' ? ' (out of date)' : ''}</dd></> : null}
                </dl>
              </details>
            </li>
          );
        })}
      </ul>

      <p className="mev-note">Each bar is a utility from 0 to 100 where higher is always better (for risk and privacy, safer). A missing value is left missing: it is never counted as 0, an average or perfect.</p>
    </section>
  );
}
