/**
 * Tutorial side panel. It overlays the current page, so the query and result stay exactly where they were.
 * All content is rendered as text (never HTML), and only https links are made clickable.
 */
import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Link } from 'react-router-dom';
import { AlertTriangle, Check, Clipboard, ExternalLink, Info, Lightbulb, Loader2, RotateCcw, X } from 'lucide-react';
import { useAuth } from '../../context/authContext';
import { useFocusTrap } from '../../hooks/useFocusTrap';
import { cachedTutorial, fetchTutorial, offlineTutorial, tutorialKey } from '../../services/tutorial.service';
import { copyText } from '../../utils/clipboard';
import { familiarityLabel, familiarityOf } from '../../utils/familiarity';
import type { Familiarity, Tutorial, TutorialItem, TutorialSection, TutorialSubject } from '../../types';

const CLOSE_MS = 180;
const https = (url: string | null | undefined) => (url && url.startsWith('https://') ? url : null);
const BASIS_NOTE: Record<TutorialSection['basis'], string> = {
  model: 'From this model\u2019s record', general: 'General guidance', mixed: 'Guidance based on this record',
};
const LEVEL_DEPTH: Record<Familiarity, { steps: number; name: string }> = {
  beginner: { steps: 3, name: 'Full walkthrough' }, intermediate: { steps: 2, name: 'Practical guide' }, proficient: { steps: 1, name: 'Quick reference' },
};
/** Short names for the jump bar. A section without one uses its own title. */
const SHORT_TITLE: Record<string, string> = {
  what: 'What it is', overview: 'Overview', distinct: 'Highlights', can_help: 'Can help with', capabilities: 'Capabilities', when: 'When to use', best_for: 'Best for',
  start: 'Get started', access: 'Access', task_warning: 'Check first', current_task: 'Your task', task_prompt: 'Your prompt', task_privacy: 'Privacy', prompt: 'Writing requests',
  compare: 'Before and after', context: 'Background', better: 'Better results', followups: 'Follow-ups', avoid: 'Avoid', limits: 'Limits', model_tips: 'Model tips',
  techniques: 'Techniques', usage: 'Usage', examples: 'Prompts', refine: 'Refine', verify: 'Check results', words: 'Glossary', general: 'General', known: 'About', sources: 'Sources',
};
const JUMP_FROM = 6;

/** Highlights [placeholders] the reader must replace. The copied text stays exactly the template. */
function Template({ text }: { text: string }) {
  return <pre>{text.split(/(\[[^[\]\n]{1,90}\])/g).map((part, i) => (i % 2 ? <mark key={i}>{part}</mark> : part))}</pre>;
}

function SourceLink({ url }: { url?: string }) {
  const link = https(url);
  return link ? <a href={link} target="_blank" rel="noopener noreferrer">source</a> : null;
}

/** `shared`: every item has the same source, which is then stated once for the section; items keep only their own link. */
function ItemText({ item, shared }: { item: TutorialItem; shared?: boolean }) {
  const link = https(item.url);
  return (
    <>
      <span>{item.text}</span>
      {item.source && !shared ? <small className="tut-item-source">{item.source}{link ? <> · <SourceLink url={link} /></> : null}</small> : null}
      {shared && link ? <small className="tut-item-link"><SourceLink url={link} /></small> : null}
      {item.details?.length ? (
        <dl className="tut-details">{item.details.map((row) => <div key={row.label}><dt>{row.label}</dt><dd>{row.value}</dd></div>)}</dl>
      ) : null}
    </>
  );
}

function CopyButton({ text, label }: { text: string; label: string }) {
  const [state, setState] = useState<'idle' | 'copied' | 'failed'>('idle');
  const copy = async () => {
    setState((await copyText(text)) ? 'copied' : 'failed');
    window.setTimeout(() => setState('idle'), 2200);
  };
  return (
    <button type="button" className="tut-copy" data-state={state} onClick={() => void copy()} aria-label={`Copy ${label}`}>
      {state === 'copied' ? <Check aria-hidden="true" /> : <Clipboard aria-hidden="true" />}
      <span aria-live="polite">{state === 'copied' ? 'Copied' : state === 'failed' ? 'Copy failed' : 'Copy'}</span>
    </button>
  );
}

type ExampleData = NonNullable<TutorialSection['examples']>[number];

function Example({ example }: { example: ExampleData }) {
  return (
    <figure className="tut-example">
      <figcaption>
        <span className="tut-example-title">{example.title}{example.variant ? <em>{example.variant}</em> : null}</span>
        <CopyButton text={example.prompt} label={`prompt: ${example.title}${example.variant ? `, ${example.variant}` : ''}`} />
      </figcaption>
      <Template text={example.prompt} />
      {example.note ? <p className="tut-why"><Lightbulb aria-hidden="true" /><span><strong>Why this works.</strong> {example.note}</span></p> : null}
    </figure>
  );
}

function Compare({ pair }: { pair: NonNullable<TutorialSection['pairs']>[number] }) {
  return (
    <div className="tut-compare">
      <div data-side="weak"><h4><X aria-hidden="true" />Instead of</h4><p>{pair.weak}</p></div>
      <div data-side="better">
        <h4><Check aria-hidden="true" />Try</h4>
        <Template text={pair.better} />
        <CopyButton text={pair.better} label="the better version" />
      </div>
      <p className="tut-why"><Lightbulb aria-hidden="true" /><span><strong>Why it is better.</strong> {pair.why}</span></p>
    </div>
  );
}

function Section({ section, anchor }: { section: TutorialSection; anchor: string }) {
  const items = section.items ?? [];
  const sources = items.map((item) => item.source);
  const shared = items.length > 1 && sources[0] !== undefined && sources.every((source) => source === sources[0]);
  const list = items.map((item, i) => <li key={i}><ItemText item={item} shared={shared} /></li>);
  return (
    <section className="tut-section" id={anchor} data-tone={section.tone} data-section={section.id} data-kind={section.kind} tabIndex={-1}>
      <div className="tut-section-head">
        <h3>{section.tone === 'warning' ? <AlertTriangle aria-hidden="true" /> : null}{section.title}</h3>
        {section.tone ? null : <span className="tut-basis" data-basis={section.basis}>{BASIS_NOTE[section.basis]}</span>}
      </div>
      {section.body ? <p>{section.body}</p> : null}
      {shared ? <p className="tut-shared-source">Source for each item: {sources[0]}</p> : null}
      {section.kind === 'steps' ? <ol className="tut-steps">{list}</ol> : null}
      {section.kind === 'bullets' ? <ul className="tut-list">{list}</ul> : null}
      {section.kind === 'tags' ? <ul className="tut-tags">{list}</ul> : null}
      {section.kind === 'text' && items.length ? <div className="tut-quoted">{items.map((item, i) => <p key={i}><ItemText item={item} /></p>)}</div> : null}
      {section.kind === 'examples' ? (section.examples ?? []).map((example, i) => <Example key={i} example={example} />) : null}
      {section.kind === 'compare' ? (section.pairs ?? []).map((pair, i) => <Compare key={i} pair={pair} />) : null}
    </section>
  );
}

export function TutorialDrawer({ subject, onClose }: { subject: TutorialSubject; onClose: () => void }) {
  const { user } = useAuth();
  const level = familiarityOf(user);
  const chosen = Boolean(user?.familiarity_set);
  const key = tutorialKey(user?.user_id ?? '', level, chosen, subject);
  const titleId = useId();
  const panelRef = useRef<HTMLDivElement>(null);
  const [closing, setClosing] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<{ key: string; attempt: number; tutorial: Tutorial } | null>(null);
  const subjectRef = useRef(subject);
  useEffect(() => { subjectRef.current = subject; }, [subject]);

  const close = useCallback(() => {
    setClosing(true);
    window.setTimeout(onClose, CLOSE_MS);
  }, [onClose]);
  useFocusTrap(true, panelRef, close);

  useEffect(() => {
    const controller = new AbortController();
    fetchTutorial(key, subjectRef.current, controller.signal)
      .then((tutorial) => { if (!controller.signal.aborted) setState({ key, attempt, tutorial }); })
      .catch(() => { if (!controller.signal.aborted) setState({ key, attempt, tutorial: offlineTutorial(subjectRef.current, level) }); });
    return () => controller.abort();
  }, [key, attempt, level]);

  const tutorial = cachedTutorial(key) ?? (state && state.key === key && state.attempt === attempt ? state.tutorial : null);
  const model = tutorial?.model;
  const url = https(model?.url) ?? https(subject.url);
  const bodyRef = useRef<HTMLDivElement>(null);
  const jump = (anchor: string) => {
    const body = bodyRef.current;
    const target = body?.querySelector<HTMLElement>(`#${CSS.escape(anchor)}`);
    if (!body || !target) return;
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches || document.documentElement.dataset.reducedMotion === 'true';
    body.scrollTo({ top: body.scrollTop + target.getBoundingClientRect().top - body.getBoundingClientRect().top - 8, behavior: reduce ? 'auto' : 'smooth' });
    target.focus({ preventScroll: true });
  };
  const anchorOf = (id: string) => `${titleId}-${id}`;

  return createPortal(
    <div className="tut-backdrop" data-closing={closing || undefined} onMouseDown={(event) => { if (event.target === event.currentTarget) close(); }}>
      <div ref={panelRef} className="tut-panel" role="dialog" aria-modal="true" aria-labelledby={titleId} tabIndex={-1} data-level={level}>
        <header className="tut-head">
          <div>
            <p className="tut-kicker">
              <span className="tut-meter" aria-hidden="true">{[1, 2, 3].map((n) => <i key={n} data-on={n <= LEVEL_DEPTH[level].steps} />)}</span>
              {familiarityLabel(level)} tutorial · {tutorial?.completeness === 'fallback' ? 'General guide' : LEVEL_DEPTH[level].name}{chosen ? '' : ' · default level'}
            </p>
            <h2 id={titleId}>{model?.name ?? subject.name}</h2>
            <p className="tut-meta">
              {[model?.developer ?? model?.provider ?? subject.provider, model?.kind && model.kind !== 'model' ? model.kind : null].filter(Boolean).join(' · ')}
              {model?.family && model.family !== model.name ? ` · ${model.family} family` : ''}
              {model?.endpoint_id ? <> · <code>{model.endpoint_id}</code></> : null}
            </p>
            {model && model.input_types.length ? <p className="tut-meta">Accepts: {model.input_types.join(', ')} <small>({model.input_types_basis})</small></p> : null}
          </div>
          <button type="button" className="tut-close" onClick={close} aria-label="Close tutorial"><X aria-hidden="true" /></button>
        </header>
        {tutorial && tutorial.sections.length >= JUMP_FROM ? (
          <nav className="tut-jump" aria-label="Jump to a section">
            {tutorial.sections.map((section) => (
              <button key={section.id} type="button" data-tone={section.tone} onClick={() => jump(anchorOf(section.id))}>{section.title === 'At a glance' ? section.title : SHORT_TITLE[section.id] ?? section.title}</button>
            ))}
          </nav>
        ) : null}
        <div ref={bodyRef} className="tut-body" aria-busy={!tutorial}>
          {!tutorial ? (
            <div className="tut-loading" role="status"><Loader2 className="spin" aria-hidden="true" />Preparing your tutorial…</div>
          ) : (
            <>
              {model?.retired ? <p className="tut-banner" data-tone="warning" role="note"><AlertTriangle aria-hidden="true" />This entry is retired by its provider.</p> : null}
              {model?.deprecated ? <p className="tut-banner" data-tone="warning" role="note"><AlertTriangle aria-hidden="true" />The provider has deprecated this model.</p> : null}
              {tutorial.completeness_note ? (
                <div className="tut-banner" role="note">
                  <Info aria-hidden="true" /><span>{tutorial.completeness_note}</span>
                  {tutorial.completeness === 'fallback' ? <button type="button" className="tut-retry" onClick={() => setAttempt((a) => a + 1)}><RotateCcw aria-hidden="true" />Try again</button> : null}
                </div>
              ) : null}
              {tutorial.sections.map((section) => <Section key={section.id} section={section} anchor={anchorOf(section.id)} />)}
              {tutorial.sources.length ? (
                <section className="tut-section" data-section="sources">
                  <div className="tut-section-head"><h3>Sources</h3></div>
                  <ul className="tut-list">{tutorial.sources.filter((s) => https(s.url)).map((s) => <li key={s.url}><a href={s.url} target="_blank" rel="noopener noreferrer">{s.label}</a></li>)}</ul>
                </section>
              ) : null}
              <p className="tut-foot">
                {tutorial.completeness === 'fallback' ? 'General guidance only.' : <>Built from AI Compass&rsquo;s stored model records, not written by an AI.</>} Provider products change: check the provider&rsquo;s current documentation.
              </p>
            </>
          )}
        </div>
        <footer className="tut-actions">
          <Link to="/profile" className="tut-level-link" onClick={onClose}>Change familiarity in Profile</Link>
          {url && !model?.retired ? <a className="btn" data-variant="primary" href={url} target="_blank" rel="noopener noreferrer">{model?.url_label ?? 'Official page'} <ExternalLink aria-hidden="true" /></a> : null}
        </footer>
      </div>
    </div>,
    document.body,
  );
}
