/**
 * Prompt Optimizer: rebuilds the prompt for the kind of task it is, measures the improvement, and shows exactly what is still missing.
 *
 * The original is read-only and always one click away. The score is a transparent rubric (every row below it is a pass/fail you can read), applied identically
 * to the original and the optimized text; it is a measure of how complete the PROMPT is, not a prediction of answer quality, and it says so.
 */
import { AlertTriangle, ArrowRight, Check, CheckCircle2, Circle, Clipboard, FileText, Lightbulb, ListChecks, Loader2, PenLine, Plus, RotateCcw, ShieldCheck, Sparkles, Type, UserRound, Wand2, XCircle } from 'lucide-react';
import { useRef } from 'react';
import type { ReactNode } from 'react';
import { humanizeToken } from '../../utils/format';
import type { OptimizationMode, OptimizePromptResponse, SubmitPrompt } from '../../types';

export const OPTIMIZATION_MODES: { value: OptimizationMode; label: string; hint: string }[] = [
  { value: 'disabled', label: 'Off', hint: 'Use your prompt exactly as written.' },
  { value: 'conservative', label: 'Light', hint: 'Tidy spacing, capitalisation and punctuation only. Your wording is untouched.' },
  { value: 'standard', label: 'Standard', hint: 'Rebuilds the prompt for this kind of task: your details, how to respond, output format, what to do if something is missing, and a self-check.' },
  { value: 'advanced', label: 'Advanced', hint: 'Everything in Standard, plus a working role, a suggested structure, and pasted code or quotes isolated as data so hidden instructions cannot hijack the task.' },
];

interface Props {
  original: string;
  mode: OptimizationMode;
  onModeChange: (m: OptimizationMode) => void;
  result: OptimizePromptResponse | null;
  prompt: string;
  onPromptChange: (v: string) => void;
  onAddDetail: (template: string) => void;
  submit: SubmitPrompt;
  onSubmitChange: (v: SubmitPrompt) => void;
  stale: boolean;
  busy: boolean;
  error: string | null;
  copied: boolean;
  onOptimize: () => void;
  onRestore: () => void;
  onCopy: () => void;
}

const CHANGE_ICON: Record<string, ReactNode> = {
  capitalisation: <Type />, punctuation: <Type />, whitespace: <Type />,
  requirements: <ListChecks />, instructions: <Lightbulb />, output_format: <FileText />, unknowns: <AlertTriangle />,
  self_check: <CheckCircle2 />, role: <UserRound />, isolation: <ShieldCheck />, structure: <ListChecks />,
};
const CHANGE_TITLE: Record<string, string> = {
  capitalisation: 'Capitalised', punctuation: 'Punctuation', whitespace: 'Tidied spacing', requirements: 'Your details, gathered', instructions: 'How to respond',
  output_format: 'Output format', unknowns: 'Missing information', self_check: 'Self-check', role: 'Working role', isolation: 'Data isolated', structure: 'Suggested structure',
  already_structured: 'Already structured', fallback: 'Kept your wording',
};

const pct = (n: number | undefined) => Math.round(Math.max(0, Math.min(100, n ?? 0)));

function ScoreMeter({ before, after, potential }: { before: number; after: number; potential: number }) {
  const gain = after - before;
  return (
    <div className="po-score" data-trend={gain > 0.5 ? 'up' : 'flat'} aria-label={`Prompt completeness ${pct(before)} before, ${pct(after)} after, up to ${pct(potential)} with your details`}>
      <div className="po-score-nums">
        <span className="po-score-before">{pct(before)}</span>
        <ArrowRight aria-hidden="true" />
        <strong className="po-score-after">{pct(after)}</strong>
        <span className="po-score-unit">/ 100</span>
        {gain > 0.5 && <span className="po-score-gain">+{pct(gain)}</span>}
      </div>
      <div className="po-score-track" aria-hidden="true">
        <i className="po-score-potential" style={{ width: `${pct(potential)}%` }} />
        <i className="po-score-before-fill" style={{ width: `${pct(before)}%` }} />
        <i className="po-score-after-fill" style={{ width: `${pct(after)}%` }} />
      </div>
      <p className="po-score-caption">Prompt completeness, measured the same way before and after. {pct(potential) > pct(after) ? <>Up to <strong>{pct(potential)}</strong> once you add the details below.</> : 'Nothing further to add.'}</p>
    </div>
  );
}

export function PromptOptimizerPanel(p: Props) {
  const r = p.result;
  const areaRef = useRef<HTMLTextAreaElement | null>(null);
  const edited = !!r && p.prompt !== r.optimized_prompt;
  const tokens = p.prompt.trim() ? Math.ceil(p.prompt.trim().length / 4) : 0;
  const modeHint = OPTIMIZATION_MODES.find((m) => m.value === p.mode)?.hint;
  const changes = (r?.changes ?? []).filter((c) => c.kind !== 'none');
  const adaptation = r?.model_adaptation ?? [];
  const warnings = r?.warnings ?? [];
  const missing = r?.missing_details ?? [];
  const detected = r?.detected ?? [];
  const rubric = r?.rubric ?? [];
  const hasScore = r?.score_before != null && r?.score_after != null;
  const unchanged = !!r && r.applied === false && r.mode !== 'disabled';

  const addDetail = (template: string) => {
    p.onAddDetail(template);
    requestAnimationFrame(() => {
      const el = areaRef.current;
      if (!el) return;
      el.focus();
      el.setSelectionRange(el.value.length, el.value.length);
      el.scrollTop = el.scrollHeight;
    });
  };

  return (
    <section className="po-card" aria-labelledby="optimized-prompt-title">
      <header className="po-head">
        <span className="po-head-icon" aria-hidden="true"><Wand2 /></span>
        <div className="po-head-text">
          <h3 id="optimized-prompt-title">Prompt Optimizer</h3>
          <p>Rebuilds your prompt for the kind of task it is, shows what changed and what is still missing. Your original is never overwritten.</p>
        </div>
        <span className="po-badge" data-ready={!!r} title={r ? 'The kind of task the optimizer recognised' : undefined}>{r?.family_label ?? 'Not run yet'}</span>
      </header>

      <div className="po-section">
        <div className="po-modes" role="radiogroup" aria-label="Optimization mode">
          {OPTIMIZATION_MODES.map((m) => (
            <button key={m.value} type="button" role="radio" aria-checked={p.mode === m.value} data-on={p.mode === m.value}
              title={m.hint} onClick={() => p.onModeChange(m.value)} disabled={p.busy}>{m.label}</button>
          ))}
        </div>
        <p className="po-mode-hint" key={p.mode}>{modeHint}</p>
      </div>

      {p.stale && <p className="po-alert" data-tone="warn" role="status"><AlertTriangle aria-hidden="true" /> The query or mode changed since this prompt was generated. Re-optimize to sync it.</p>}

      {r && hasScore && <ScoreMeter before={r.score_before ?? 0} after={r.score_after ?? 0} potential={r.score_potential ?? r.score_after ?? 0} />}

      <div className="po-panes">
        <div className="po-pane">
          <div className="po-pane-head"><span className="po-label">Original</span><span className="po-tag">Read-only</span></div>
          <div className="po-pane-body po-original">{p.original || <span className="po-placeholder">Enter a query above to begin.</span>}</div>
        </div>
        <div className="po-pane" data-edited={edited}>
          <div className="po-pane-head">
            <label className="po-label" htmlFor="rq-optimized-prompt">Optimized</label>
            {edited ? <span className="po-tag" data-tone="accent">Edited by you</span> : <span className="po-tag">Editable</span>}
          </div>
          <textarea id="rq-optimized-prompt" ref={areaRef} className="po-pane-body po-textarea" value={p.prompt} rows={12}
            onChange={(e) => p.onPromptChange(e.target.value)} placeholder="Click Optimize to rebuild this prompt for its task." aria-label="Editable optimized prompt" />
        </div>
      </div>

      {unchanged && <p className="po-alert" data-tone="warn" role="status"><AlertTriangle aria-hidden="true" /> The prompt came back unchanged. {warnings[0] ?? 'There was nothing safe to add without inventing intent.'}</p>}

      {missing.length > 0 && (
        <div className="po-section po-missing">
          <div className="po-section-head">
            <h4>Add what only you know</h4>
            <span className="po-hint-inline">Tap to add a fill-in line to the optimized prompt. The optimizer never guesses these for you.</span>
          </div>
          <div className="po-detail-chips">
            {missing.map((m) => {
              const present = p.prompt.includes(m.template);
              return (
                <button key={m.key} type="button" className="po-detail-chip" data-added={present} onClick={() => addDetail(m.template)} disabled={present || p.busy} title={m.why}>
                  {present ? <Check aria-hidden="true" /> : <Plus aria-hidden="true" />}
                  <span className="po-detail-name">{m.label}</span>
                  <span className="po-detail-why">{m.why}</span>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {r && (
        <div className="po-section po-report">
          <div className="po-section-head">
            <h4>Optimization report</h4>
            <div className="po-chips">
              <span data-tone={r.intent_preserved ? 'ok' : 'bad'} title="Checks that your words, numbers, quoted text and code blocks all survived the rewrite"><ShieldCheck aria-hidden="true" /> Intent {r.intent_preserved ? 'preserved' : 'NOT verified'}</span>
              {!!r.isolated_untrusted_blocks && <span>{r.isolated_untrusted_blocks} block(s) isolated as data</span>}
              {r.tokens_before != null && r.tokens_after != null && <span title="Rough estimate: about four characters per token">≈ {r.tokens_before} → {r.tokens_after} tokens</span>}
            </div>
          </div>

          {detected.length > 0 && (
            <div className="po-found">
              <span className="po-found-label"><PenLine aria-hidden="true" /> Found in your prompt</span>
              {detected.map((d) => <span key={d.key} className="po-found-chip"><em>{humanizeToken(d.label)}</em> {d.value}</span>)}
            </div>
          )}

          {rubric.length > 0 && (
            <ul className="po-rubric" aria-label="What a complete prompt contains">
              {rubric.map((row) => {
                const state = row.after ? (row.before ? 'kept' : 'gained') : 'open';
                return (
                  <li key={row.key} data-state={state}>
                    <span className="po-rubric-mark" aria-hidden="true">{row.after ? <CheckCircle2 /> : <Circle />}</span>
                    <span className="po-rubric-label">{row.label}</span>
                    <span className="po-rubric-note">
                      {state === 'gained' ? 'added' : state === 'kept' ? 'already there' : row.needs_you ? 'needs your input' : 'not covered'}
                    </span>
                  </li>
                );
              })}
            </ul>
          )}

          {(changes.length > 0 || adaptation.length > 0 || warnings.length > 0 || (r.ambiguities ?? []).length > 0) && (
            <div className="po-boxes">
              {changes.map((c, i) => (
                <article key={`c${i}`} className="po-box">
                  <h5><span className="po-box-icon" aria-hidden="true">{CHANGE_ICON[c.kind] ?? <Sparkles />}</span>{CHANGE_TITLE[c.kind] ?? humanizeToken(c.kind)}</h5>
                  <p>{c.description}</p>
                </article>
              ))}
              {adaptation.map((a, i) => (
                <article key={`a${i}`} className="po-box">
                  <h5><span className="po-box-icon" aria-hidden="true"><Sparkles /></span>Model adaptation</h5>
                  <p>{a}</p>
                </article>
              ))}
              {warnings.map((a, i) => (
                <article key={`w${i}`} className="po-box" data-tone="warn">
                  <h5><span className="po-box-icon" aria-hidden="true"><AlertTriangle /></span>Heads up</h5>
                  <p>{a}</p>
                </article>
              ))}
            </div>
          )}
          <p className="po-footnote">The score measures how complete the prompt is, using the rubric above. It is not a prediction of answer quality.</p>
        </div>
      )}
      {p.error && <p className="po-alert" data-tone="bad" role="alert"><XCircle aria-hidden="true" /> {p.error}</p>}

      <fieldset className="ps-choice">
        <legend>Prompt to submit</legend>
        <div className="ps-options">
          <label className="ps-option" data-on={p.submit === 'optimized'}>
            <input type="radio" name="submit-prompt" checked={p.submit === 'optimized'} onChange={() => p.onSubmitChange('optimized')} />
            <span className="ps-icon" aria-hidden="true"><Sparkles /></span>
            <span className="ps-text">
              <span className="ps-title">Optimized{edited ? ' · your edits' : ''}</span>
              <span className="ps-hint">{r ? 'Sends the improved prompt shown above' : 'Sends the optimized version once it is ready'}</span>
            </span>
            <span className="ps-check" aria-hidden="true"><Check /></span>
          </label>
          <label className="ps-option" data-on={p.submit === 'original'}>
            <input type="radio" name="submit-prompt" checked={p.submit === 'original'} onChange={() => p.onSubmitChange('original')} />
            <span className="ps-icon" aria-hidden="true"><FileText /></span>
            <span className="ps-text">
              <span className="ps-title">Original</span>
              <span className="ps-hint">Sends exactly what you wrote</span>
            </span>
            <span className="ps-check" aria-hidden="true"><Check /></span>
          </label>
        </div>
      </fieldset>

      <footer className="po-footer">
        <span className="po-tokens">≈ {tokens} tokens (estimate)</span>
        <div className="po-actions">
          <button type="button" className="po-btn" onClick={p.onRestore} disabled={!p.original || p.busy}><RotateCcw aria-hidden="true" /> Restore original</button>
          <button type="button" className="po-btn" onClick={p.onOptimize} disabled={!p.original || p.busy || p.mode === 'disabled'}>
            {p.busy ? <Loader2 className="spin" aria-hidden="true" /> : <Wand2 aria-hidden="true" />}{p.busy ? 'Optimizing…' : r ? 'Re-optimize' : 'Optimize'}
          </button>
          <button type="button" className="po-btn po-btn--primary" data-copied={p.copied} onClick={p.onCopy} disabled={!p.prompt.trim()} aria-live="polite">
            <span className="po-btn-swap" aria-hidden="true"><Clipboard /><Check /></span>{p.copied ? 'Copied!' : 'Copy prompt'}
          </button>
        </div>
      </footer>
    </section>
  );
}
