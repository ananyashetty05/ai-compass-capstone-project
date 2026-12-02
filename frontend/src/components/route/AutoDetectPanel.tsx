import { Loader2, ScanSearch, TriangleAlert } from 'lucide-react';
import type { QueryAnalysisState } from '../../hooks/useQueryAnalysis';
import { humanizeToken } from '../../utils/format';

interface Props {
  state: QueryAnalysisState;
  /** The task type the user selected, or null for Auto-detect. */
  taskTypeHint: string | null;
}

const pct = (x: number) => `${Math.round(x * 100)}%`;

/**
 * What the backend understood about the text as typed. Every value comes from the analysis response; nothing is inferred here.
 * Shown for Auto-detect and also when a task type is selected (then it says that the selection is being used).
 */
export function AutoDetectPanel({ state, taskTypeHint }: Props) {
  const { analysis: p, pending, error } = state;
  if (!p && !pending && !error) return null;
  return (
    <section className="rq-detect" aria-live="polite" aria-label="Detected from your request">
      <header className="rq-detect-head">
        <ScanSearch aria-hidden="true" />
        <strong>{taskTypeHint ? 'How this request was read (your task type is used)' : 'Auto-detected from your request'}</strong>
        {pending && <span className="rq-detect-busy"><Loader2 className="spin" aria-hidden="true" />Analysing…</span>}
      </header>
      {error && <p className="rq-detect-error" role="alert">{error}</p>}
      {p && (
        <>
          <dl className="rq-detect-grid">
            <div><dt>Detected task</dt><dd>{humanizeToken(p.primary_intent)}{p.secondary_intents.length > 0 && <small> + {p.secondary_intents.map((i) => humanizeToken(i.name)).join(', ')}</small>}</dd></div>
            <div><dt>Category</dt><dd>{p.category?.label ?? '—'}</dd></div>
            <div><dt>Domain</dt><dd>{humanizeToken(p.domain)}</dd></div>
            <div><dt>Complexity</dt><dd>{humanizeToken(p.complexity.category)}</dd></div>
            <div><dt>Output</dt><dd>{(p.output_modality ?? []).map(humanizeToken).join(', ') || 'Text'}</dd></div>
            <div><dt>Confidence</dt><dd title={p.classification_method}>{p.classification_confidence !== undefined ? pct(p.classification_confidence) : '—'}<small> heuristic</small></dd></div>
          </dl>
          {(p.keywords?.length ?? 0) > 0 && (
            <p className="cx-chips" aria-label="Detected keywords">{p.keywords!.map((k) => <span key={k}>{k}</span>)}</p>
          )}
          {(p.required_capabilities.length > 0 || p.explicit_requirements.length > 0) && (
            <p className="cx-chips" aria-label="Detected requirements">
              {p.required_capabilities.map((c) => <span key={c} data-kind="capability">Needs · {humanizeToken(c)}</span>)}
              {p.explicit_requirements.map((r, i) => <span key={`${r.kind}${i}`} title="Stated in your request">{humanizeToken(r.kind)}: {r.value}</span>)}
            </p>
          )}
          {p.category_votes && (
            <p className="cx-note" title={Object.entries(p.category_votes.voters).map(([k, v]) => `${k}: ${v ?? 'no signal'}`).join(' · ')}>
              Read by {p.category_votes.configuration === 'with_semantic' ? 'phrase rules, a learned classifier and a semantic model' : 'phrase rules and a learned classifier'}: {p.category_votes.agreement} agree on {p.category?.label ?? p.category_votes.category}.
            </p>
          )}
          {p.normalized_query && <p className="cx-note">Read with spelling corrected: “{p.normalized_query}”.</p>}
          {p.ambiguities.length > 0 && (
            <ul className="rq-detect-warn">
              {p.ambiguities.map((a, i) => (
                <li key={i}><TriangleAlert aria-hidden="true" /> <span><strong>{a.severity === 'major' ? 'Needs clarification' : 'Note'}:</strong> {a.message}{a.clarifying_question ? ` ${a.clarifying_question}` : ''}</span></li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  );
}
